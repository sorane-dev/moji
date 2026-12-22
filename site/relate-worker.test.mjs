import assert from "node:assert/strict";
import { test } from "node:test";
import { RelateGraphClient, assertReadOnlyCypher } from "./public/search/relate-client.mjs";

class MockWorker {
  constructor(handler) {
    this.handler = handler;
    this.listeners = new Map();
    this.terminated = false;
  }
  addEventListener(type, fn) {
    const list = this.listeners.get(type) || [];
    list.push(fn);
    this.listeners.set(type, list);
  }
  postMessage(msg) {
    queueMicrotask(() => {
      if (this.terminated) return;
      const reply = this.handler(msg);
      if (reply === undefined) return;
      for (const fn of this.listeners.get("message") || []) {
        fn({ data: reply });
      }
    });
  }
  terminate() {
    this.terminated = true;
  }
}

test("assertReadOnlyCypher allows MATCH/RETURN and rejects write clauses", () => {
  assert.doesNotThrow(() => assertReadOnlyCypher("MATCH (c:Character) RETURN c.hex LIMIT 10"));
  assert.throws(() => assertReadOnlyCypher("CREATE (:Character {hex: '4E00'})"), /read-only/i);
  assert.throws(() => assertReadOnlyCypher("MATCH (n) DETACH DELETE n"), /read-only/i);
  assert.throws(() => assertReadOnlyCypher("MERGE (a:Character {hex: '4E00'})"), /read-only/i);
});

test("RelateGraphClient multiplexes requests and builds variant path queries", async () => {
  const seen = [];
  const client = new RelateGraphClient(() => new MockWorker((msg) => {
    seen.push(msg);
    if (msg.type === "loadSlice") return { id: msg.id, ok: true, mode: "slice", nodes: 2, variantEdges: 1 };
    return { id: msg.id, ok: true, result: { rows: [{ hops: 1, path: ["U+58F9", "U+58F1"] }] } };
  }));

  const loaded = await client.loadSlice({ nodes: [], variant_edges: [] });
  assert.equal(loaded.nodes, 2);

  const [r1, r2] = await Promise.all([
    client.findVariantPath("U+58F9", "U+58F1", 4),
    client.getNeighborhood("U+58F9", 2),
  ]);
  assert.equal(r1.rows[0].hops, 1);
  assert.equal(r2.rows[0].hops, 1);
  assert.equal(seen[1].params.from, "58F9");
  assert.equal(seen[1].params.to, "58F1");
  assert.equal(seen[2].params.hex, "58F9");
  client.dispose();
});

test("RelateGraphClient terminates and respawns worker after a WASM trap", async () => {
  let created = 0;
  const workers = [];
  const client = new RelateGraphClient(() => {
    const id = ++created;
    const w = new MockWorker((msg) => {
      if (id === 1 && msg.type === "query") {
        return { id: msg.id, ok: false, trap: true, error: "unreachable" };
      }
      return { id: msg.id, ok: true, result: { rows: [{ ok: 1 }] } };
    });
    workers.push(w);
    return w;
  });

  await assert.rejects(() => client.query("RETURN 1"), /WASM trap/);
  assert.equal(workers[0].terminated, true);
  assert.equal(client.respawnCount, 1);

  const recovered = await client.query("RETURN 1");
  assert.equal(created, 2);
  assert.deepEqual(recovered.rows, [{ ok: 1 }]);
  client.dispose();
});

test("RelateGraphClient times out hung queries cleanly", async () => {
  const client = new RelateGraphClient(() => new MockWorker(() => undefined), { timeoutMs: 25 });
  await assert.rejects(() => client.query("RETURN 1"), /timed out/i);
  client.dispose();
});

test("internals-relate converts graph API responses and executes read-only slice Cypher", async () => {
  const { buildSliceFromGraphApi, executeSliceCypher, SAMPLE_QUERIES } = await import(
    "./public/search/internals-relate.mjs"
  );
  const slice = buildSliceFromGraphApi({
    publication_key: "pub-1",
    center: "U+658E",
    nodes: [
      { id: "U+658E", namespace: "unicode", char_text: "斎", hop: 0 },
      { id: "U+9F4B", namespace: "unicode", char_text: "齋", hop: 1 },
    ],
    edges: [
      { from: "U+9F4B", to: "U+658E", kind: "japanese_new_form", source_key: "joyo", claim_id: 10 },
      { from: "U+9F4B", to: "U+658E", kind: "variant_equivalent", source_key: "nijl-variants", claim_id: 11 },
    ],
  });
  assert.equal(slice.nodes.length, 2);
  assert.equal(slice.variant_edges.length, 2);

  const edgesRes = executeSliceCypher(slice, SAMPLE_QUERIES.edges);
  assert.equal(edgesRes.rowCount, 2);
  assert.equal(edgesRes.rows[0]["r.src"], "joyo");

  const srcRes = executeSliceCypher(slice, SAMPLE_QUERIES.sources);
  assert.equal(srcRes.rowCount, 2);
  assert.equal(srcRes.rows[0].edges, 1);

  assert.throws(() => executeSliceCypher(slice, "CREATE (:Character {hex: '4E00'})"), /read-only/i);
});
