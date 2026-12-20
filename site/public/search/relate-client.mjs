/**
 * Browser client wrapper for `relate-worker.mjs`.
 * Handles request/response multiplexing, read-only Cypher guardrails,
 * and automatic worker respawn after a WASM trap.
 */

const WRITE_CLAUSE_RE = /\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|CALL|LOAD\s+CSV)\b/i;

export function assertReadOnlyCypher(cypher) {
  if (typeof cypher !== "string" || !cypher.trim()) {
    throw new Error("Cypher query must be a non-empty string");
  }
  if (WRITE_CLAUSE_RE.test(cypher)) {
    throw new Error("Only read-only Cypher queries are permitted");
  }
}

export class RelateGraphClient {
  constructor(workerFactory, options = {}) {
    this.workerFactory = workerFactory;
    this.wasmUrl = options.wasmUrl;
    this.moduleUrl = options.moduleUrl;
    this.timeoutMs = options.timeoutMs ?? 5000;
    this.nextId = 1;
    this.pending = new Map();
    this.worker = null;
    this.respawnCount = 0;
  }

  _ensureWorker() {
    if (this.worker) return this.worker;
    const worker = this.workerFactory();
    worker.addEventListener("message", (event) => this._onMessage(event.data));
    this.worker = worker;
    return worker;
  }

  _onMessage(msg) {
    const entry = this.pending.get(msg.id);
    if (!entry) return;
    this.pending.delete(msg.id);
    clearTimeout(entry.timer);
    if (msg.trap) {
      this._terminateWorker(new Error(`WASM trap: ${msg.error}`));
      entry.reject(new Error(`WASM trap: ${msg.error}`));
      return;
    }
    if (!msg.ok) {
      entry.reject(new Error(msg.error || "Relate worker error"));
      return;
    }
    entry.resolve(msg);
  }

  _terminateWorker(reason) {
    if (this.worker) {
      this.worker.terminate();
      this.worker = null;
      this.respawnCount += 1;
    }
    for (const [id, entry] of this.pending.entries()) {
      clearTimeout(entry.timer);
      entry.reject(reason);
      this.pending.delete(id);
    }
  }

  _send(payload) {
    const worker = this._ensureWorker();
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error(`Relate worker timed out after ${this.timeoutMs} ms`));
      }, this.timeoutMs);
      this.pending.set(id, { resolve, reject, timer });
      worker.postMessage({ id, ...payload });
    });
  }

  loadBundle(bytes) {
    return this._send({
      type: "loadBundle",
      bytes,
      wasmUrl: this.wasmUrl,
      moduleUrl: this.moduleUrl,
      timeoutMs: this.timeoutMs,
    });
  }

  loadSlice(data) {
    return this._send({
      type: "loadSlice",
      data,
      wasmUrl: this.wasmUrl,
      moduleUrl: this.moduleUrl,
      timeoutMs: this.timeoutMs,
    });
  }

  async query(cypher, params = null) {
    assertReadOnlyCypher(cypher);
    const res = await this._send({ type: "query", cypher, params });
    return res.result;
  }

  findVariantPath(fromHex, toHex, maxHops = 4) {
    const hops = Math.max(1, Math.min(4, Number(maxHops) || 4));
    return this.query(
      `MATCH p = (a:Character {hex: $from})-[:VARIANT_OF*1..${hops}]-(b:Character {hex: $to}) ` +
        `RETURN length(p) AS hops, [n IN nodes(p) | n.value] AS path, ` +
        `[r IN relationships(p) | {kind: r.kind, src: r.src, claim_id: r.claim_id}] AS edges ` +
        `ORDER BY hops ASC LIMIT 10`,
      { from: String(fromHex).toUpperCase().replace(/^U\+/, ""), to: String(toHex).toUpperCase().replace(/^U\+/, "") }
    );
  }

  getNeighborhood(hex, maxHops = 2) {
    const hops = Math.max(1, Math.min(3, Number(maxHops) || 2));
    return this.query(
      `MATCH p = (a:Character {hex: $hex})-[:VARIANT_OF*1..${hops}]-(b:Character) ` +
        `WHERE a <> b RETURN DISTINCT b.value AS value, b.hex AS hex, b.ch AS ch LIMIT 50`,
      { hex: String(hex).toUpperCase().replace(/^U\+/, "") }
    );
  }

  dispose() {
    this._terminateWorker(new Error("RelateGraphClient disposed"));
  }
}
