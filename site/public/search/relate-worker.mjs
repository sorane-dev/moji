/**
 * Dedicated Web Worker host for `@relate/relate-wasm`.
 * Keeps graph loading and Cypher execution off the UI thread,
 * enforces read-only queries + statement timeout, and reports WASM traps
 * so the client can discard and respawn the worker cleanly.
 *
 * NOTE: `wasm32` builds of `@relate/relate-wasm` decode JSON or Markdown
 * checkpoints only (Parquet checkpoints are unsupported in the browser).
 */

const DEFAULT_TIMEOUT_MS = 5000;
const BATCH_NODES = 1000;
const BATCH_EDGES = 1000;

let api = null;
let db = null;

function chunk(arr, size) {
  const out = [];
  for (let i = 0; i < arr.length; i += size) out.push(arr.slice(i, i + size));
  return out;
}

function execRaw(cypher, params = null, options = null) {
  const raw = db.execute(cypher, params ? JSON.stringify(params) : null, options);
  const parsed = api.parseEnvelope ? api.parseEnvelope(raw) : JSON.parse(raw);
  if (parsed.error) {
    throw new Error(parsed.error);
  }
  return parsed;
}

async function ensureModule(wasmUrl, moduleUrl) {
  if (api) return api;
  const mod = await import(moduleUrl || "@relate/relate-wasm");
  const trapMod = await import(moduleUrl ? moduleUrl.replace(/relate\.js$/, "trap.js") : "@relate/relate-wasm/trap.js");
  const envMod = await import(moduleUrl ? moduleUrl.replace(/relate\.js$/, "envelope.js") : "@relate/relate-wasm/envelope.js");
  await mod.default(wasmUrl);
  api = {
    RelateDb: mod.RelateDb,
    isWasmTrap: trapMod.isWasmTrap,
    parseEnvelope: envMod.parseEnvelope,
  };
  return api;
}

async function handleMessage(msg) {
  const { id, type } = msg;
  try {
    if (type === "init") {
      await ensureModule(msg.wasmUrl, msg.moduleUrl);
      self.postMessage({ id, ok: true });
      return;
    }
    if (type === "loadBundle") {
      const m = await ensureModule(msg.wasmUrl, msg.moduleUrl);
      if (db) db.free();
      db = m.RelateDb.openBundle(new Uint8Array(msg.bytes));
      if (db.setStatementTimeout) db.setStatementTimeout(msg.timeoutMs || DEFAULT_TIMEOUT_MS);
      self.postMessage({ id, ok: true, mode: "bundle" });
      return;
    }
    if (type === "loadSlice") {
      const m = await ensureModule(msg.wasmUrl, msg.moduleUrl);
      if (db) db.free();
      db = new m.RelateDb(false);
      if (db.setStatementTimeout) db.setStatementTimeout(msg.timeoutMs || DEFAULT_TIMEOUT_MS);
      const data = msg.data;
      execRaw("CREATE INDEX ON :Character(cid)");
      execRaw("CREATE INDEX ON :Character(hex)");
      if (data.readings?.length) {
        execRaw("CREATE INDEX ON :Reading(key)");
      }
      db.begin();
      for (const batch of chunk(data.nodes || [], BATCH_NODES)) {
        execRaw(
          "UNWIND $rows AS r CREATE (:Character {cid: r.id, value: r.value, hex: r.hex, ch: r.ch, stroke: r.stroke, rad: r.rad, freq: r.freq, mask: r.mask, cluster: r.cluster})",
          { rows: batch }
        );
      }
      for (const batch of chunk(data.readings || [], BATCH_NODES)) {
        execRaw(
          "UNWIND $rows AS r CREATE (:Reading {key: r.key, type: r.reading_type, val: r.val, norm: r.norm})",
          { rows: batch }
        );
      }
      for (const batch of chunk(data.reading_edges || [], BATCH_EDGES)) {
        execRaw(
          "UNWIND $rows AS r MATCH (c:Character {cid: r.cid}), (rd:Reading {key: r.rkey}) CREATE (c)-[:HAS_READING]->(rd)",
          { rows: batch }
        );
      }
      for (const batch of chunk(data.variant_edges || [], BATCH_EDGES)) {
        execRaw(
          "UNWIND $rows AS r MATCH (a:Character {cid: r.s}), (b:Character {cid: r.t}) CREATE (a)-[:VARIANT_OF {kind: r.kind, directed: r.directed, src: r.src, claim_id: r.claim_id, license_layer: r.license_layer}]->(b)",
          { rows: batch }
        );
      }
      db.commit();
      self.postMessage({
        id,
        ok: true,
        mode: "slice",
        nodes: data.nodes?.length || 0,
        variantEdges: data.variant_edges?.length || 0,
      });
      return;
    }
    if (type === "query") {
      if (!db) throw new Error("Relate database is not loaded");
      const result = execRaw(msg.cypher, msg.params || null, { readOnly: true });
      self.postMessage({ id, ok: true, result });
      return;
    }
    throw new Error(`Unknown worker message type: ${type}`);
  } catch (err) {
    const trapped = api?.isWasmTrap ? api.isWasmTrap(err) : false;
    if (trapped) {
      db = null;
      self.postMessage({ id, ok: false, trap: true, error: String(err) });
      return;
    }
    self.postMessage({ id, ok: false, trap: false, error: err instanceof Error ? err.message : String(err) });
  }
}

self.addEventListener("message", (event) => {
  handleMessage(event.data);
});
