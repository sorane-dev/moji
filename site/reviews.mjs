import { cursiveHistory, cursiveList, revise } from "./cursive.mjs";
import { answer, listRequests } from "./reinspections.mjs";
import { mcp } from "./review-mcp.mjs";
import { listReviews, saveReview } from "./review-store.mjs";

const cookie = "__Host-moji-review";
const day = 86400;

function response(data, status = 200, extra = {}) {
  return Response.json(data, { status, headers: {
    "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff", ...extra,
  } });
}

function session(value, age) {
  return { "Set-Cookie": `${cookie}=${value}; Max-Age=${age}; Path=/; Secure; HttpOnly; SameSite=Strict` };
}

export async function digest(value) {
  const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return Array.from(new Uint8Array(bytes), b => b.toString(16).padStart(2, "0")).join("");
}

function secret() {
  return Array.from(crypto.getRandomValues(new Uint8Array(32)), b => b.toString(16).padStart(2, "0")).join("");
}

async function login(db, code) {
  if (typeof code !== "string" || !/^[a-f0-9]{64}$/.test(code)) return response({ error: "invite" }, 401);
  const token = secret();
  // Redeeming the code and replacing its digest is one atomic operation.
  const row = await db.prepare(`UPDATE credentials SET kind='session', digest=?, expires=unixepoch()+?
    WHERE digest=? AND kind='invite' AND expires>unixepoch()
    AND member IN (SELECT id FROM members WHERE active=1) RETURNING member`)
    .bind(await digest(token), 30 * day, await digest(code)).first();
  return row ? response({ ok: true }, 200, session(token, 30 * day)) : response({ error: "invite" }, 401);
}

async function identify(request, db, agent) {
  const token = agent
    ? request.headers.get("Authorization")?.match(/^Bearer ([a-f0-9]{64})$/i)?.[1]
    : request.headers.get("Cookie")?.split(/;\s*/).find(s => s.startsWith(cookie + "="))?.slice(cookie.length + 1);
  if (!token || !/^[a-f0-9]{64}$/.test(token)) return null;
  return db.prepare(`SELECT m.id, m.name, m.team, m.admin, c.digest,
    EXISTS(SELECT 1 FROM proposal_grants g WHERE g.digest=c.digest) AS can_propose FROM credentials c
    JOIN members m ON m.id=c.member WHERE c.digest=? AND c.kind=? AND c.expires>unixepoch() AND m.active=1`)
    .bind(await digest(token), agent ? "mcp" : "session").first();
}

async function issue(db, id, kind, propose = false) {
  const token = secret();
  const lifetime = kind === "invite" ? day : 90 * day;
  const hash = await digest(token);
  await db.batch([
    db.prepare("DELETE FROM credentials WHERE member=? AND (kind=? OR expires<=unixepoch())").bind(id, kind),
    db.prepare("INSERT INTO credentials(digest,member,kind,expires) VALUES (?, ?, ?, unixepoch()+?)").bind(hash, id, kind, lifetime),
    ...(propose ? [db.prepare("INSERT INTO proposal_grants VALUES (?)").bind(hash)] : []),
  ]);
  return response({ token });
}

async function handle(request, db, evaluate) {
  const url = new URL(request.url);
  const agent = url.pathname === "/mcp" || url.pathname === "/mcp/reviews";
  const action = url.pathname.slice("/api/reviews/".length);
  const post = request.method === "POST";
  const origin = request.headers.get("Origin");
  if ((origin !== null || (post && !agent)) && origin !== url.origin) return response({ error: "origin" }, 403);
  if (!post && (agent || request.method !== "GET")) return response({ error: "method" }, 405, { Allow: agent ? "POST" : "GET, POST" });
  if (!db) return response({ error: "offline" }, 503);

  const actor = await identify(request, db, agent);
  if (!actor && !(post && action === "login")) {
    return response({ error: "login" }, 401, agent ? { "WWW-Authenticate": 'Bearer realm="moji"' } : {});
  }
  let body;
  if (post) {
    if (request.headers.get("Content-Type")?.split(";")[0].trim() !== "application/json") return response({ error: "json" }, 415);
    const max = (action === "save" || action === "cursive" || agent) ? 131072 : 8192;
    if (Number(request.headers.get("Content-Length")) > max) return response({ error: "size" }, 413);
    const chunks = [];
    let size = 0;
    for await (const part of request.body || []) {
      size += part.byteLength;
      if (size > max) return response({ error: "size" }, 413);
      chunks.push(part);
    }
    try { body = JSON.parse(await new Blob(chunks).text()); }
    catch { return response({ error: "json" }, 400); }
    if (agent) return mcp(request, db, actor, body, response, evaluate);
    if (!body || typeof body !== "object" || Array.isArray(body)) return response({ error: "object" }, 400);
    if (action === "login") return login(db, body.code);
  }
  const { id, name, team, admin } = actor;
  if (!post) {
    if (action === "me") return response({ id, name, admin });
    if (action === "cursive") {
      const q = url.searchParams;
      const result = q.has("id")
        ? await cursiveHistory(db, team, q.get("id"), q.has("before") ? Number(q.get("before")) : null)
        : await cursiveList(db, team, q.get("status"));
      return result ? response(result) : response({ error: "missing" }, 404);
    }
    if (action === "requests") {
      const page = await listRequests(db, team, Object.fromEntries(url.searchParams), true);
      return page ? response(page) : response({ error: "filter" }, 400);
    }
    if (action === "list") {
      const result = await listReviews(db, team, Object.fromEntries(url.searchParams));
      return result ? response(result) : response({ error: "filter" }, 400);
    }
    if (action === "members" && admin) {
      const { results } = await db.prepare("SELECT id,name,admin,active FROM members WHERE team=? ORDER BY name").bind(team).all();
      return response(results);
    }
    return response({ error: "route" }, 404);
  }
  // A second tab may have signed in as someone else.
  if (body.actor !== id) return response({ error: "changed" }, 409);
  switch (action) {
    case "cursive": {
      const saved = await revise(db, actor, body);
      return response(saved, !saved.error ? 201 : ["closed","conflict"].includes(saved.error) ? 409 : 400);
    }
    case "logout":
      await db.prepare("DELETE FROM credentials WHERE digest=?").bind(actor.digest).run();
      return response({ ok: true }, 200, session("", 0));
    case "answer":
      return answer(db, actor, body, response);
    case "save":
      return saveReview(db, actor, body.review, response);
    case "key":
      return issue(db, id, "mcp", body.propose === true);
    case "revoke":
      await db.prepare("DELETE FROM credentials WHERE member=? AND kind='mcp'").bind(id).run();
      return response({ ok: true });
    case "device":
      return issue(db, id, "invite");
    case "invite": {
      if (!admin) return response({ error: "admin" }, 403);
      if (typeof body.name !== "string" || !/^[\p{L}\p{N}_.-]{1,40}$/u.test(body.name)) return response({ error: "name" }, 400);
      const member = await db.prepare(`INSERT INTO members(id,team,name) VALUES (?,?,?)
        ON CONFLICT(team,name) DO NOTHING RETURNING id`).bind(crypto.randomUUID(), team, body.name).first();
      return member ? issue(db, member.id, "invite") : response({ error: "duplicate" }, 409);
    }
    case "reissue":
    case "disable": {
      if (!admin || typeof body.id !== "string") return response({ error: "admin" }, 403);
      const target = await db.prepare("SELECT id FROM members WHERE id=? AND team=? AND admin=0 AND active=1")
        .bind(body.id, team).first();
      if (!target) return response({ error: "member" }, 404);
      if (action === "reissue") return issue(db, target.id, "invite");
      await db.batch([
        db.prepare("UPDATE members SET active=0 WHERE id=?").bind(target.id),
        db.prepare("DELETE FROM credentials WHERE member=?").bind(target.id),
      ]);
      return response({ ok: true });
    }
    default:
      return response({ error: "route" }, 404);
  }
}

export async function reviewEndpoint(request, db, evaluate) {
  try { return await handle(request, db, evaluate); }
  catch { return response({ error: "unavailable" }, 503); }
}
