import { cursiveHistory, cursiveList, revise } from "./cursive.mjs";
import { answer, listRequests } from "./reinspections.mjs";
import { mcp } from "./review-mcp.mjs";
import { listReviews, saveReview } from "./review-store.mjs";

const cookie = "__Host-moji-review";
const day = 86400;
export const SESSION_TTL_SECONDS = day; // 24 hours (SEC-DATA-04)
export const MCP_TOKEN_TTL_SECONDS = 900; // 15 minutes (SEC-SYS-09)
export const INVITE_TTL_SECONDS = 1800; // 30 minutes

const BASE_SECURITY_HEADERS = {
  "Cache-Control": "private, no-store",
  "Strict-Transport-Security": "max-age=63072000; includeSubDomains; preload",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
  "Permissions-Policy": "camera=(), geolocation=(), microphone=(), payment=(), usb=()",
  "X-Frame-Options": "DENY",
};

function response(data, status = 200, extra = {}) {
  return Response.json(data, { status, headers: { ...BASE_SECURITY_HEADERS, ...extra } });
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

function decodeBase64Url(text) {
  const padded = text.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((text.length + 3) % 4);
  const bin = atob(padded);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

async function verifyOidcBearer(token, db, env) {
  if (!env?.OIDC_ISSUER || !env?.OIDC_AUDIENCE || !env?.OIDC_JWKS) return null;
  const parts = token.split(".");
  if (parts.length !== 3) return null;
  let header, claims, jwks;
  try {
    header = JSON.parse(new TextDecoder().decode(decodeBase64Url(parts[0])));
    claims = JSON.parse(new TextDecoder().decode(decodeBase64Url(parts[1])));
    jwks = typeof env.OIDC_JWKS === "string" ? JSON.parse(env.OIDC_JWKS) : env.OIDC_JWKS;
  } catch {
    return null;
  }
  const alg = header?.alg;
  if ((alg !== "ES256" && alg !== "RS256") || header?.crit !== undefined || !Array.isArray(jwks?.keys)) return null;
  const nowSec = Math.floor(Date.now() / 1000);
  if (claims?.iss !== env.OIDC_ISSUER) return null;
  const aud = claims?.aud;
  const audOk = Array.isArray(aud) ? aud.length === 1 && aud[0] === env.OIDC_AUDIENCE : aud === env.OIDC_AUDIENCE;
  if (!audOk || typeof claims?.sub !== "string" || !claims.sub) return null;
  if (typeof claims.exp !== "number" || claims.exp <= nowSec || typeof claims.iat !== "number" || claims.iat > nowSec + 60) {
    return null;
  }
  if (claims.exp - claims.iat <= 0 || claims.exp - claims.iat > MCP_TOKEN_TTL_SECONDS) return null;
  if (env.OIDC_REQUIRE_MFA !== "false") {
    const amr = Array.isArray(claims.amr) ? claims.amr.map(v => String(v).toLowerCase()) : [];
    const acr = typeof claims.acr === "string" ? claims.acr : "";
    const mfaOk = amr.some(m => m === "hwk" || m === "fido" || m === "webauthn")
      || /aal3|phishing[-_ ]?resistant|passkey/i.test(acr);
    if (!mfaOk) return null;
  }
  const candidates = jwks.keys.filter(k =>
    (!header.kid || k.kid === header.kid)
    && (k.use === undefined || k.use === "sig")
    && (alg === "RS256" ? k.kty === "RSA" : k.kty === "EC" && k.crv === "P-256"),
  );
  const sigBytes = decodeBase64Url(parts[2]);
  const dataBytes = new TextEncoder().encode(`${parts[0]}.${parts[1]}`);
  let sigOk = false;
  for (const jwk of candidates) {
    try {
      const key = alg === "RS256"
        ? await crypto.subtle.importKey("jwk", jwk, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"])
        : await crypto.subtle.importKey("jwk", jwk, { name: "ECDSA", namedCurve: "P-256" }, false, ["verify"]);
      const ok = alg === "RS256"
        ? await crypto.subtle.verify({ name: "RSASSA-PKCS1-v1_5" }, key, sigBytes, dataBytes)
        : await crypto.subtle.verify({ name: "ECDSA", hash: "SHA-256" }, key, sigBytes, dataBytes);
      if (ok) { sigOk = true; break; }
    } catch {}
  }
  if (!sigOk) return null;
  const member = await db.prepare("SELECT id, name, team, admin FROM members WHERE id=? AND active=1")
    .bind(claims.sub).first();
  if (!member) return null;
  const scopes = typeof claims.scope === "string" ? claims.scope.split(/\s+/).filter(Boolean) : [];
  return { ...member, digest: null, can_propose: scopes.includes("moji:propose") ? 1 : 0, oidc: true };
}

async function login(db, code) {
  if (typeof code !== "string" || !/^[a-f0-9]{64}$/.test(code)) return response({ error: "invite" }, 401);
  const token = secret();
  // Redeeming the code and replacing its digest is one atomic operation.
  const row = await db.prepare(`UPDATE credentials SET kind='session', digest=?, expires=unixepoch()+?
    WHERE digest=? AND kind='invite' AND expires>unixepoch()
    AND member IN (SELECT id FROM members WHERE active=1) RETURNING member`)
    .bind(await digest(token), SESSION_TTL_SECONDS, await digest(code)).first();
  return row ? response({ ok: true }, 200, session(token, SESSION_TTL_SECONDS)) : response({ error: "invite" }, 401);
}

async function identify(request, db, agent, env) {
  if (agent) {
    const bearer = request.headers.get("Authorization")?.match(/^Bearer (\S+)$/i)?.[1];
    if (!bearer) return null;
    if (bearer.split(".").length === 3) {
      return verifyOidcBearer(bearer, db, env);
    }
    if (env?.DISABLE_STATIC_TOKENS === "true" || !/^[a-f0-9]{64}$/i.test(bearer)) return null;
    return db.prepare(`SELECT m.id, m.name, m.team, m.admin, c.digest,
      EXISTS(SELECT 1 FROM proposal_grants g WHERE g.digest=c.digest) AS can_propose FROM credentials c
      JOIN members m ON m.id=c.member WHERE c.digest=? AND c.kind='mcp' AND c.expires>unixepoch() AND m.active=1`)
      .bind(await digest(bearer)).first();
  }
  if (env?.DISABLE_STATIC_TOKENS === "true") return null;
  const token = request.headers.get("Cookie")?.split(/;\s*/).find(s => s.startsWith(cookie + "="))?.slice(cookie.length + 1);
  if (!token || !/^[a-f0-9]{64}$/.test(token)) return null;
  return db.prepare(`SELECT m.id, m.name, m.team, m.admin, c.digest,
    EXISTS(SELECT 1 FROM proposal_grants g WHERE g.digest=c.digest) AS can_propose FROM credentials c
    JOIN members m ON m.id=c.member WHERE c.digest=? AND c.kind='session' AND c.expires>unixepoch() AND m.active=1`)
    .bind(await digest(token)).first();
}

async function issue(db, id, kind, propose = false) {
  const token = secret();
  const lifetime = kind === "invite" ? INVITE_TTL_SECONDS : MCP_TOKEN_TTL_SECONDS;
  const hash = await digest(token);
  await db.batch([
    db.prepare("DELETE FROM credentials WHERE member=? AND (kind=? OR expires<=unixepoch())").bind(id, kind),
    db.prepare("INSERT INTO credentials(digest,member,kind,expires) VALUES (?, ?, ?, unixepoch()+?)").bind(hash, id, kind, lifetime),
    ...(propose ? [db.prepare("INSERT INTO proposal_grants VALUES (?)").bind(hash)] : []),
  ]);
  return response({ token, expires_in: lifetime });
}

async function handle(request, db, evaluate, env = {}) {
  const url = new URL(request.url);
  const agent = url.pathname === "/mcp" || url.pathname === "/mcp/reviews";
  const action = url.pathname.slice("/api/reviews/".length);
  const post = request.method === "POST";
  const origin = request.headers.get("Origin");
  if ((origin !== null || (post && !agent)) && origin !== url.origin) return response({ error: "origin" }, 403);
  if (request.headers.get("Sec-Fetch-Site") === "cross-site") return response({ error: "origin" }, 403);
  if (!post && (agent || request.method !== "GET")) return response({ error: "method" }, 405, { Allow: agent ? "POST" : "GET, POST" });
  if (!db) return response({ error: "offline" }, 503);

  const staticDisabled = env?.DISABLE_STATIC_TOKENS === "true";
  if (post && action === "login" && staticDisabled) {
    return response({ error: "oidc_required" }, 403);
  }
  const actor = await identify(request, db, agent, env);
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
      return staticDisabled ? response({ error: "oidc_required" }, 403) : issue(db, id, "mcp", body.propose === true);
    case "revoke":
      await db.prepare("DELETE FROM credentials WHERE member=? AND kind='mcp'").bind(id).run();
      return response({ ok: true });
    case "device":
      return staticDisabled ? response({ error: "oidc_required" }, 403) : issue(db, id, "invite");
    case "invite": {
      if (staticDisabled) return response({ error: "oidc_required" }, 403);
      if (!admin) return response({ error: "admin" }, 403);
      if (typeof body.name !== "string" || !/^[\p{L}\p{N}_.-]{1,40}$/u.test(body.name)) return response({ error: "name" }, 400);
      const member = await db.prepare(`INSERT INTO members(id,team,name) VALUES (?,?,?)
        ON CONFLICT(team,name) DO NOTHING RETURNING id`).bind(crypto.randomUUID(), team, body.name).first();
      return member ? issue(db, member.id, "invite") : response({ error: "duplicate" }, 409);
    }
    case "reissue":
    case "disable": {
      if (action === "reissue" && staticDisabled) return response({ error: "oidc_required" }, 403);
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

export async function reviewEndpoint(request, db, evaluate, env = {}) {
  try { return await handle(request, db, evaluate, env); }
  catch { return response({ error: "unavailable" }, 503); }
}
