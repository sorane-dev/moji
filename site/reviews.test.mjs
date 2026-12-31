import assert from "node:assert/strict";
import { test } from "node:test";
import { DatabaseSync } from "node:sqlite";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import worker from "./worker.mjs";

const origin = "https://moji.sorane.dev";
const sha = s => createHash("sha256").update(s).digest("hex");
const fixture = () => ({
  id: "GJ008905", kage: "1:0:0:10:10:50:50", base_kage: "1:0:0:10:10:55:55",
  catalog_version: "fixture", style: "Mincho", reviewer_status: "needs_review",
  note: "点を確認", dependencies: {}, event_id: crypto.randomUUID(),
});

function setup(evaluate) {
  const db = new DatabaseSync(":memory:");
  db.exec(readFileSync(new URL("migrations/0001_reviews.sql", import.meta.url), "utf8"));
  db.exec(readFileSync(new URL("migrations/0002_reinspections.sql", import.meta.url), "utf8"));
  db.exec(readFileSync(new URL("migrations/0003_cursive.sql", import.meta.url), "utf8"));
  // Run the actual migration and Worker SQL, adapting only D1's result envelope.
  const KAGE_REVIEWS = {
    prepare(sql) {
      const stmt = db.prepare(sql);
      return { bind: (...args) => ({
        first: () => stmt.get(...args),
        all: () => {
          const results = stmt.all(...args);
          return { results, meta: db.prepare("SELECT changes() AS changes").get() };
        },
        run: () => stmt.run(...args),
      }) };
    },
    batch: statements => statements.map(s => s.all()),
  };
  for (const [id, team, admin] of [["a","one",1], ["b","one",0], ["c","two",0]]) {
    db.prepare("INSERT INTO members VALUES (?,?,?,?,1)").run(id, team, id, admin);
    db.prepare("INSERT INTO credentials(digest,member,kind,expires) VALUES (?,?,'session',unixepoch()+3600)").run(sha(id.repeat(64)), id);
  }
  function send(id, path, data, headers = {}) {
    return worker.fetch(new Request(origin + (path === "/mcp" ? path : "/api/reviews/" + path), {
      method: data ? "POST" : "GET",
      headers: { Origin: origin, "Content-Type": "application/json",
        Cookie: id ? "__Host-moji-review=" + id.repeat(64) : "", ...headers },
      body: data && JSON.stringify(path === "/mcp" ? data : { actor: id, ...data }),
    }), { KAGE_REVIEWS }, evaluate);
  }
  return { send, db, KAGE_REVIEWS };
}

test("reviews persist by reviewer and style, with idempotent retries and isolated histories", async () => {
  const { send } = setup();
  const review = { ...fixture(), reviewer: "fake", reviewed_at: "fake" };
  const save = (id, r) => send(id, "save", { review: r });
  assert.equal((await save("a", review)).status, 201);
  assert.equal((await save("a", review)).status, 200);
  assert.equal((await save("a", { ...review, note: "changed" })).status, 409);
  await save("b", review);
  await save("c", review);
  await save("a", { ...fixture(), style: "Gothic" });
  await save("a", { ...fixture(), reviewer_status: "approved" });
  const latest = await (await send("b", "list?status=needs_review")).json();
  assert.deepEqual(latest.rows.map(r => [r.reviewer, r.style]), [["a","Gothic"],["b","Mincho"]]);
  assert.notEqual(latest.rows[0].reviewed_at, "fake");
  const { rows, next_before } = await (await send("a", "list?mode=history&limit=2")).json();
  assert.equal(rows.length, 2);
  const next = await (await send("a", "list?mode=history&before=" + next_before)).json();
  assert.deepEqual(next.rows.map(r => r.reviewer), ["b","a"]);
  assert.equal(next.next_before, null);
  assert.equal((await (await send("c", "list")).json()).rows.length, 1);
  assert.equal((await send("a", "list?limit=-1")).status, 400);
  assert.equal((await save("a", { ...fixture(), note: "x".repeat(4001) })).status, 400);
  assert.equal((await save("a", { ...fixture(), reviewer_status: "published" })).status, 400);
});

test("invitation is single-use, admin-only, scoped, expiring and revocable", async () => {
  const { send, db } = setup();
  assert.equal((await send("", "list")).status, 401);
  assert.equal((await send("a", "save", { actor: "b", review: fixture() })).status, 409);
  assert.equal((await send("a", "key", {}, { Origin: "https://example.com" })).status, 403);
  assert.equal((await send("b", "invite", { name: "new" })).status, 403);
  assert.equal((await send("a", "disable", { id: "c" })).status, 404);
  const { token } = await (await send("a", "invite", { name: "new" })).json();
  const login = await send("", "login", { code: token });
  assert.equal(login.status, 200);
  const Cookie = login.headers.get("Set-Cookie");
  assert.match(Cookie, /Secure; HttpOnly; SameSite=Strict/);
  assert.equal((await send("", "login", { code: token })).status, 401);
  const me = await (await send("", "me", null, { Cookie })).json();
  assert.equal(me.name, "new");
  await send("a", "disable", { id: me.id });
  assert.equal((await send("", "me", null, { Cookie })).status, 401);
  db.exec("UPDATE credentials SET expires=0");
  assert.equal((await send("a", "me")).status, 401);
});

test("MCP verifies origin, separates browser and read-only access, rejects unknown tools and revoked keys", async () => {
  const { send } = setup();
  const review = fixture();
  await send("a", "save", { review });
  assert.equal((await send("b", "/mcp", {})).status, 401);
  const { token } = await (await send("b", "key", {})).json();
  const headers = { Authorization: "Bearer " + token };
  const call = (method, params, id = 1) => send("", "/mcp", { jsonrpc: "2.0", method, params, id }, headers);
  assert.equal((await send("", "save", { review }, headers)).status, 401);
  assert.equal((await send("", "/mcp", {}, { ...headers, Origin: "null" })).status, 403);
  assert.equal((await send("", "/mcp", null, headers)).status, 405);
  assert.equal((await (await call("initialize", { protocolVersion: "2025-11-25" })).json()).result.protocolVersion, "2025-11-25");
  assert.equal((await send("", "/mcp", { jsonrpc: "2.0", method: "notifications/initialized" }, headers)).status, 202);
  const tools = (await (await call("tools/list")).json()).result.tools;
  assert.equal(tools.length, 4);
  for (const tool of tools) {
    assert.equal(tool.annotations.readOnlyHint, true);
    if (["list_kage_reinspections","list_cursive_reviews"].includes(tool.name)) continue;
    const result = await (await call("tools/call", { name: tool.name, arguments: { id: review.id } })).json();
    assert.equal(result.result.structuredContent.rows[0].base_kage, review.base_kage);
    assert.equal(JSON.parse(result.result.content[0].text).rows[0].note, review.note);
  }
  for (const name of ["save", "get_kage_review_history"]) {
    assert.equal((await (await call("tools/call", { name })).json()).error.code, -32602);
  }
  await send("b", "revoke", {});
  assert.equal((await call("tools/list")).status, 401);
});

test("agent trial → request → human return → retry → approval, scoped by key and team", async () => {
  const evaluate = async (row, kage) => ({
    changed: row.kage !== kage, kage: kage || "1:0:0:12:10:50:50",
    images: { before: "old", after: "new" }, before: { iou: 0.82, landmarks: {} },
    after: { iou: 0.91, landmarks: {} }, added_dependencies: { left: "1:0:0:30:20:30:170" },
  });
  const { send, KAGE_REVIEWS } = setup(evaluate);
  const review = fixture();
  const { seq } = await (await send("a", "save", { review })).json();
  const call = async (token, name, args) => (await send("", "/mcp", {
    jsonrpc: "2.0", id: 1, method: "tools/call", params: { name, arguments: args },
  }, { Authorization: "Bearer " + token })).json();
  const key = async (member, propose) => (await (await send(member, "key", { propose })).json()).token;
  const tune = "tune_kage", submit = "request_kage_reinspection";
  const input = { source_seq: seq, parameters: { max_rounds: 2 } };
  const read = await key("a", false);
  assert.equal((await call(read, tune, input)).error.code, -32602);
  const token = await key("b", true);
  assert.equal((await call(await key("c",true), tune, input)).result.isError, true);
  assert.equal((await call(token, tune, { ...input, parameters: { max_rounds: 99 } })).error.code, -32602);
  const trial = (await call(token, tune, input)).result.structuredContent;
  const pending = async id => (await (await send(id, "requests?status=pending")).json()).rows;
  assert.equal((await pending("a")).length, 0);
  const args = { ...input, kage: trial.kage, model: trial.model, rationale: "端点を調整" };
  assert.equal((await call(read, submit, args)).error.code, -32602);
  assert.equal((await call(token, submit, { ...args, kage: review.kage })).result.isError, true);
  assert.equal((await call(token, submit, args)).result.structuredContent.source_seq, seq);
  assert.equal((await call(token, submit, args)).result.structuredContent.source_seq, seq);
  assert.equal((await pending("c")).length, 0);
  assert.equal((await pending("a"))[0].images.after, "new");
  const vote = { source_seq: seq, status: "needs_review", note: "もう少し右", kage: "forged" };
  assert.equal((await send("c","answer",vote)).status, 409);
  assert.equal((await send("a","answer",{ ...vote, note: "" })).status, 400);
  const next = (await (await send("a","answer",vote)).json()).seq;
  assert.ok(next > seq);
  assert.equal((await send("b","answer",vote)).status, 409);
  assert.equal((await pending("a")).length, 0);
  const latest = (await (await send("b","list")).json()).rows[0];
  assert.equal(latest.kage, trial.kage);
  assert.equal(latest.quality.iou, 0.91);
  assert.equal(latest.dependencies.left, "1:0:0:30:20:30:170");
  assert.equal(latest.responds_to, seq);
  const results = (await call(token, "list_kage_reinspections", { source_seq: seq })).result.structuredContent;
  assert.equal(results.rows[0].response_note, vote.note);
  assert.equal(results.rows[0].response_seq, next);
  assert.ok(!results.rows[0].images);
  const second = { ...args, source_seq: next, kage: "1:0:0:15:10:50:50" };
  assert.ok((await call(token, submit, second)).result.structuredContent);
  const approved = (await (await send("a","answer",{ source_seq: next, status: "approved", note: "" })).json()).seq;
  assert.equal((await call(token, submit, { ...args, source_seq: approved })).result.isError, true);
  assert.equal((await pending("b")).length, 0);
  assert.equal((await (await send("b","list?mode=history")).json()).rows.length, 3);
  const { approvedPairs } = await import("./reinspections.mjs");
  const pairs = await approvedPairs(KAGE_REVIEWS, "one", { ...review, id: "GJ000007" }, evaluate);
  assert.deepEqual(pairs.map(([a,b]) => [a.iou,b.iou]), [[.91,.82]]);
});

test("replacing human feedback supersedes pending requests", async () => {
  const { send } = setup((row,kage) => ({ changed: true, kage }));
  const { seq } = await (await send("a","save",{ review: fixture() })).json();
  const { token } = await (await send("b","key",{ propose: true })).json();
  await send("", "/mcp", { jsonrpc: "2.0", id: 1, method: "tools/call", params: {
    name: "request_kage_reinspection", arguments: { source_seq: seq, model: "v1", parameters: {},
      kage: "1:0:0:15:10:50:50", rationale: "位置を調整" },
  } }, { Authorization: "Bearer " + token });
  await send("a","save",{ review: fixture() });
  assert.equal((await (await send("b","requests")).json()).rows[0].status, "superseded");
  assert.equal((await send("b","answer",{ source_seq: seq, status: "approved", note: "" })).status, 409);
});

test("automatic trial selection preserves each topology category and can abstain", async () => {
  const { selectTrial } = await import("./reinspections.mjs");
  const before = { iou: .8, stroke_count: 12, topology: { missing_marks: 1, new_counters: 0 } };
  const run = (first, second) => selectTrial({ kage: "original" }, async (row, _, config) => {
    const initial = config.max_rounds === 1;
    assert.equal(row.kage, initial ? "original" : "one");
    return { before, kage: initial ? "one" : "two", changed: true,
      after: { ...before, ...(initial ? first : second) } };
  });
  const regression = { iou: .95, topology: { missing_marks: 0, new_counters: 1 } };
  const safe = { iou: .85 };
  assert.equal((await run(safe, regression)).kage, "one");
  assert.equal((await run(regression, safe)).parameters.passes.length, 2);
  assert.equal((await run({ ...safe, stroke_count: 11 }, regression)).changed, false);
  assert.equal((await run({ iou: .7 }, { iou: .79 })).kage, "original");
});

test("team learning re-renders manual corrections and excludes same glyph, other teams and superseded approvals", async () => {
  const { approvedPairs } = await import("./reinspections.mjs");
  const { send, KAGE_REVIEWS } = setup();
  const save = async (id, glyph, overrides = {}) => {
    const review = { ...fixture(), id: glyph, reviewer_status: "approved", quality: { iou: 1 }, ...overrides };
    assert.equal((await send(id, "save", { review })).status, 201);
  };
  await save("a", "GJ000101");
  await save("b", "GJ000101");
  await save("a", "GJ008905");
  await save("a", "GJ000102");
  await save("a", "GJ000102", { reviewer_status: "needs_review" });
  await save("b", "GJ000103", { style: "Gothic" });
  await save("b", "GJ000104", { catalog_version: "old" });
  await save("c", "GJ000105");
  await save("a", "GJ000106", { reviewer_status: "abstain" });
  await save("a", "GJ000107", { base_kage: fixture().kage });
  const before = { iou: .75, landmarks: {} }, after = { iou: .8, landmarks: {} };
  const pairs = await approvedPairs(KAGE_REVIEWS, "one", fixture(), async (row, candidate) => {
    assert.equal(row.id, "GJ000101");
    assert.equal(row.kage, fixture().base_kage);
    assert.equal(candidate, fixture().kage);
    return { changed: true, before, after };
  });
  assert.deepEqual(pairs, [[after,before]]);
});

test("structural pass accepts a changed count only within baseline error bounds", async () => {
  const { selectTrial } = await import("./reinspections.mjs");
  const before = { iou: .8, stroke_count: 12, topology: { opened_counters: 2 }, landmarks: { crossings: 4 }, connectivity: { breaks: 1, joins: 1 } };
  const run = patch => selectTrial({ kage: "original" }, async (row, _, config, pairs) => {
    if (!config.reconstruct) return { kage: "seed", before, after: { ...before, iou: .82 } };
    assert.equal(row.kage, "seed");
    assert.equal(pairs.length, 1);
    return { kage: "new", changed: true, after: { ...before, stroke_count: 14, iou: .84, ...patch } };
  }, [[before,before]]);
  assert.equal((await run({})).kage, "new");
  assert.equal((await run({ landmarks: { crossings: 5 } })).kage, "seed");
  assert.equal((await run({ topology: { opened_counters: 3 } })).kage, "seed");
  assert.equal((await run({ connectivity: { breaks: 2, joins: 0 } })).kage, "seed");
  assert.equal((await run({ connectivity: { breaks: 0, joins: 2 } })).kage, "seed");
  assert.equal((await run({ iou: .81 })).kage, "seed");
});

test("cursive edits, stale writes, scoped MCP return and human-only approval", async () => {
  const { send, db } = setup();
  const id = "jmj-090064", source_hash = "a".repeat(64);
  const point = { x: 40, y: 10 };
  const brush = { version: 1, paths: [{ start: point, radius: 3,
    curves: [{ c1: point, c2: point, end: point, mid_radius: 2, end_radius: 1 }] }] };
  db.prepare("INSERT INTO cursive_sources VALUES (?,?,?,?,?,?,?)")
    .run("one",id,source_hash,"U+1B03D",1,0.95,JSON.stringify({ brush }));
  const get = async who => send(who, "cursive?id="+id);
  const save = (actor,revision,status,extra={}) => send(actor,"cursive",
    { id, revision, status, source_hash, note: "feedback", ...extra });
  assert.equal((await get("")).status,401);
  assert.equal((await get("c")).status,404);
  assert.equal((await save("c",0,"approved")).status,409);
  assert.equal((await save("a",0,"pending",{ brush })).status,400);
  brush.paths[0].radius = 4;
  assert.equal((await save("a",0,"draft",{ brush, source_hash:"b".repeat(64) })).status,409);
  assert.equal((await save("a",0,"draft",{ brush })).status,201);
  assert.equal((await save("b",0,"needs_review")).status,409);
  assert.equal((await save("b",1,"approved")).status,409);
  assert.equal((await save("b",1,"pending",{ brush })).status,201);
  assert.equal((await save("a",2,"needs_review",{ brush })).status,400);
  assert.equal((await save("a",2,"needs_review")).status,201);
  const issue = async (who,propose) => (await (await send(who,"key",{ propose })).json()).token;
  const call = async (token,name,args) => (await send("","/mcp",
    { jsonrpc:"2.0", id:1, method:"tools/call", params:{name, arguments:args} },
    { Authorization:"Bearer "+token })).json();
  const read = await issue("b",false), write = await issue("a",true);
  const list = "list_cursive_reviews", ask = "request_cursive_reinspection";
  const history = (await call(read,list,{ id })).result.structuredContent;
  assert.equal(history.events[0].status,"needs_review");
  assert.equal(history.events[0].brush.paths[0].radius,4);
  assert.equal((await call(read,list,{status:"needs_review"})).result.structuredContent.rows.length,1);
  const args = { id, revision:3, source_hash, model:"curve-2", brush, note:"narrowed start" };
  assert.equal((await call(read,ask,args)).error.code,-32602);
  assert.equal((await call(write,ask,args)).result.isError,true);
  brush.paths[0].radius = 0;
  assert.equal((await call(write,ask,args)).result.isError,true);
  brush.paths[0].radius = 2;
  assert.equal((await call(await issue("c",true),ask,args)).result.isError,true);
  assert.equal((await call(write,ask,{...args,status:"approved"})).error.code,-32602);
  assert.equal((await call(write,ask,args)).result.structuredContent.revision,4);
  assert.equal((await call(write,ask,args)).result.isError,true);
  assert.equal((await save("b",4,"approved")).status,201);
  const saved = await (await get("a")).json();
  assert.equal(saved.status,"approved");
  assert.equal(saved.events[0].brush.paths[0].radius,2);
  assert.equal(saved.events[1].model,"curve-2");
  assert.equal(saved.events[1].channel,"agent");
  assert.equal(saved.source.brush.paths[0].radius,3);
  assert.equal((await call(write,ask,{...args,revision:5})).result.isError,true);
});

test("brush preview uses the middle radius and enforces the editable data contract", async () => {
  const { validBrush } = await import("./cursive.mjs");
  const { raster } = await import("./public/reviews/brush.js");
  const curve = { c1:{x:40,y:100}, c2:{x:60,y:100}, end:{x:90,y:100}, mid_radius:2, end_radius:2 };
  const brush = { version:1, paths:[{start:{x:10,y:100},radius:2,curves:[curve]}] };
  assert.ok(validBrush(brush));
  assert.equal(raster(brush,200)[105*200+50],0);
  curve.mid_radius=8;
  assert.equal(raster(brush,200)[105*200+50],255);
  assert.ok(!validBrush({...brush, version:2}));
  assert.ok(!validBrush({...brush, status:"approved"}));
  assert.ok(!validBrush({...brush, paths:[]}));
  assert.ok(!validBrush({...brush, paths:[{...brush.paths[0],curves:Array(129).fill(curve)}]}));
  curve.end.x=Infinity;
  assert.ok(!validBrush(brush));
});

test("TTLs are tightened, Sec-Fetch-Site is enforced, OIDC Bearer works, and global headers are set", async () => {
  const { send, KAGE_REVIEWS } = setup();
  const invRes = await send("a", "invite", { name: "shortlived" });
  const invJson = await invRes.json();
  assert.equal(invJson.expires_in, 1800);
  const loginRes = await send("", "login", { code: invJson.token });
  assert.match(loginRes.headers.get("Set-Cookie") ?? "", /Max-Age=86400\b/);
  assert.equal(loginRes.headers.get("X-Frame-Options"), "DENY");
  assert.match(loginRes.headers.get("Strict-Transport-Security") ?? "", /preload/);
  const keyJson = await (await send("b", "key", {})).json();
  assert.equal(keyJson.expires_in, 900);
  assert.equal((await send("a", "save", { review: fixture() }, { "Sec-Fetch-Site": "cross-site" })).status, 403);

  const kp = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]);
  const jwk = { ...(await crypto.subtle.exportKey("jwk", kp.publicKey)), kid: "k1", alg: "ES256", use: "sig" };
  const b64u = bytes => Buffer.from(bytes).toString("base64url");
  const sign = async claims => {
    const inp = `${b64u(JSON.stringify({ alg: "ES256", kid: "k1" }))}.${b64u(JSON.stringify(claims))}`;
    const sig = await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, kp.privateKey, new TextEncoder().encode(inp));
    return `${inp}.${b64u(new Uint8Array(sig))}`;
  };
  const now = Math.floor(Date.now() / 1000);
  const oidcEnv = {
    KAGE_REVIEWS,
    OIDC_ISSUER: "https://auth.mikaki.org",
    OIDC_AUDIENCE: "https://moji.sorane.dev/mcp",
    OIDC_JWKS: JSON.stringify({ keys: [jwk] }),
    DISABLE_STATIC_TOKENS: "true",
  };
  const mcpCall = (auth, body = { jsonrpc: "2.0", id: 1, method: "tools/list", params: {} }) =>
    worker.fetch(new Request(origin + "/mcp", {
      method: "POST",
      headers: { Origin: origin, "Content-Type": "application/json", Authorization: auth },
      body: JSON.stringify(body),
    }), oidcEnv);

  // Static token rejected when DISABLE_STATIC_TOKENS=true.
  assert.equal((await mcpCall("Bearer " + keyJson.token)).status, 401);
  // Long-lived JWT rejected.
  const longJwt = await sign({ iss: oidcEnv.OIDC_ISSUER, aud: oidcEnv.OIDC_AUDIENCE, sub: "b", iat: now, exp: now + 3600, amr: ["webauthn"] });
  assert.equal((await mcpCall("Bearer " + longJwt)).status, 401);
  // Missing phishing-resistant MFA rejected.
  const noMfaJwt = await sign({ iss: oidcEnv.OIDC_ISSUER, aud: oidcEnv.OIDC_AUDIENCE, sub: "b", iat: now, exp: now + 600, amr: ["pwd"] });
  assert.equal((await mcpCall("Bearer " + noMfaJwt)).status, 401);
  // Valid short-lived WebAuthn JWT succeeds.
  const validJwt = await sign({ iss: oidcEnv.OIDC_ISSUER, aud: oidcEnv.OIDC_AUDIENCE, sub: "b", iat: now, exp: now + 600, amr: ["webauthn"], scope: "moji:propose" });
  const ok = await mcpCall("Bearer " + validJwt);
  assert.equal(ok.status, 200);
  const okJson = await ok.json();
  assert.ok(Array.isArray(okJson.result.tools));

  // Global /* security headers block exists in site/public/_headers.
  const headersText = readFileSync(new URL("public/_headers", import.meta.url), "utf8");
  const globalBlock = headersText.split("\n\n")[0];
  assert.ok(globalBlock.startsWith("/*\n"));
  assert.match(globalBlock, /Strict-Transport-Security:.*preload/);
  assert.match(globalBlock, /X-Content-Type-Options:\s*nosniff/);
  assert.match(globalBlock, /Referrer-Policy:\s*no-referrer/);
  assert.match(globalBlock, /Permissions-Policy:/);
  assert.match(globalBlock, /X-Frame-Options:\s*DENY/);
  assert.match(globalBlock, /Content-Security-Policy:/);
  assert.ok(!globalBlock.includes("unsafe-inline"));
});
