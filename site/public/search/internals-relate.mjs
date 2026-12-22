/**
 * Browser Relate Cypher playground wired to `/internals`.
 * Validates read-only Cypher via `assertReadOnlyCypher` from `relate-client.mjs`,
 * loads subgraphs from `/api/v1/graph/variants` or local `export-relate` JSON slices,
 * uses the Relate Web Worker when `@relate/relate-wasm` is available, and falls back
 * to a deterministic in-memory read-only slice evaluator for standard MATCH queries.
 */

import { RelateGraphClient, assertReadOnlyCypher } from "./relate-client.mjs";

export const SAMPLE_QUERIES = Object.freeze({
  edges: "MATCH (a:Character)-[r:VARIANT_OF]-(b:Character) RETURN a.value, r.kind, r.src, b.value LIMIT 25",
  sources: "MATCH ()-[r:VARIANT_OF]-() RETURN r.src, COUNT(*) AS edges ORDER BY edges DESC LIMIT 20",
});

/**
 * Converts `/api/v1/graph/variants` JSON into the `export-relate` slice schema.
 */
export function buildSliceFromGraphApi(graph) {
  const nodes = (graph?.nodes ?? []).map((n) => ({
    value: n.id,
    hex: String(n.id).replace(/^U\+/, ""),
    ns: n.namespace || "unicode",
    ch: n.char_text || "",
    hop: n.hop ?? 0,
  }));
  const variant_edges = (graph?.edges ?? []).map((e) => ({
    from: e.from,
    to: e.to,
    kind: e.kind,
    src: e.source_key,
    claim_id: e.claim_id,
    directed: e.directed ?? 0,
  }));
  return {
    publication_key: graph?.publication_key || "",
    center: graph?.center || "",
    nodes,
    variant_edges,
  };
}

/**
 * Deterministic in-browser evaluator for common read-only Cypher queries over a
 * loaded slice when the optional `@relate/relate-wasm` bundle is not hosted locally.
 */
export function executeSliceCypher(slice, cypher) {
  assertReadOnlyCypher(cypher);
  const limitMatch = /\bLIMIT\s+(\d+)\b/i.exec(cypher);
  const limit = limitMatch ? Math.max(1, Math.min(200, Number(limitMatch[1]))) : 50;
  const nodes = slice?.nodes ?? [];
  const edges = slice?.variant_edges ?? slice?.edges ?? [];

  // Source aggregation pattern: RETURN r.src, COUNT(*)
  if (/COUNT\s*\(\s*\*\s*\)/i.test(cypher) && /\br\.src\b/i.test(cypher)) {
    const counts = new Map();
    for (const e of edges) {
      const src = e.src ?? e.source_key ?? "unknown";
      counts.set(src, (counts.get(src) ?? 0) + 1);
    }
    const rows = [...counts.entries()]
      .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
      .slice(0, limit)
      .map(([src, count]) => ({ "r.src": src, edges: count }));
    return { engine: "slice-fallback", rowCount: rows.length, rows };
  }

  // Edge pattern: MATCH (...)-[r:VARIANT_OF]-(...)
  if (/VARIANT_OF/i.test(cypher)) {
    const kindMatch = /r\.kind\s*=\s*['"]([^'"]+)['"]/i.exec(cypher);
    const srcMatch = /r\.src\s*=\s*['"]([^'"]+)['"]/i.exec(cypher);
    let filtered = edges;
    if (kindMatch) {
      filtered = filtered.filter((e) => e.kind === kindMatch[1]);
    }
    if (srcMatch) {
      filtered = filtered.filter((e) => (e.src ?? e.source_key) === srcMatch[1]);
    }
    const rows = filtered.slice(0, limit).map((e) => ({
      "a.value": e.from,
      "r.kind": e.kind,
      "r.src": e.src ?? e.source_key ?? "",
      "b.value": e.to,
      "r.claim_id": e.claim_id ?? null,
    }));
    return { engine: "slice-fallback", rowCount: rows.length, rows };
  }

  // Node listing fallback
  const rows = nodes.slice(0, limit).map((n) => ({
    value: n.value ?? n.id,
    hex: n.hex ?? "",
    ch: n.ch ?? n.char_text ?? "",
    ns: n.ns ?? n.namespace ?? "",
  }));
  return { engine: "slice-fallback", rowCount: rows.length, rows };
}

export function initRelatePlayground(panel, options = {}) {
  if (!panel) return null;
  const fetchImpl = options.fetchImpl ?? globalThis.fetch?.bind(globalThis);
  const seedInput = panel.querySelector("[data-relate-seed]");
  const hopsSelect = panel.querySelector("[data-relate-hops]");
  const loadBtn = panel.querySelector("[data-relate-load]");
  const fileInput = panel.querySelector("[data-relate-file]");
  const cypherArea = panel.querySelector("[data-relate-cypher]");
  const runBtn = panel.querySelector("[data-relate-run]");
  const statusEl = panel.querySelector("[data-relate-status]");
  const outputEl = panel.querySelector("[data-relate-output]");

  let currentSlice = null;
  let workerClient = null;
  let workerLoaded = false;

  const setStatus = (msg) => {
    if (statusEl) statusEl.textContent = msg;
  };
  const showOutput = (data) => {
    if (!outputEl) return;
    outputEl.hidden = false;
    outputEl.textContent = typeof data === "string" ? data : JSON.stringify(data, null, 2);
  };

  async function tryAttachWorker(slice) {
    workerLoaded = false;
    if (typeof options.workerFactory === "function") {
      try {
        workerClient?.dispose();
        workerClient = new RelateGraphClient(options.workerFactory, { timeoutMs: 4000 });
        await workerClient.loadSlice(slice);
        workerLoaded = true;
      } catch {
        workerLoaded = false;
      }
    }
  }

  async function loadFromApi() {
    if (typeof fetchImpl !== "function") return;
    const seed = seedInput?.value?.trim();
    if (!seed) {
      setStatus("中心文字または符号位置を入力してください。");
      return;
    }
    const hops = Math.max(1, Math.min(3, Number(hopsSelect?.value) || 2));
    setStatus("API からサブグラフを取得中…");
    try {
      const params = new URLSearchParams({ id: seed, hops: String(hops) });
      const res = await fetchImpl(`/api/v1/graph/variants?${params}`, {
        headers: { Accept: "application/json" },
      });
      if (!res.ok) {
        setStatus(`サブグラフを取得できませんでした（HTTP ${res.status}）。`);
        return;
      }
      const graph = await res.json();
      currentSlice = buildSliceFromGraphApi(graph);
      await tryAttachWorker(currentSlice);
      setStatus(
        `読込完了: ${currentSlice.nodes.length} ノード・${currentSlice.variant_edges.length} エッジ（中心: ${currentSlice.center}）`
      );
    } catch (err) {
      setStatus(`取得エラー: ${err?.message ?? err}`);
    }
  }

  async function runCypher() {
    const cypher = cypherArea?.value?.trim() || "";
    try {
      assertReadOnlyCypher(cypher);
    } catch (err) {
      setStatus(`検証エラー: ${err.message}`);
      return;
    }
    if (!currentSlice) {
      await loadFromApi();
      if (!currentSlice) return;
    }
    try {
      if (workerLoaded && workerClient) {
        const res = await workerClient.query(cypher);
        setStatus("Relate Web Worker で実行しました。");
        showOutput(res);
      } else {
        const res = executeSliceCypher(currentSlice, cypher);
        setStatus(`実行完了: ${res.rowCount} 行（ブラウザ内読み取り専用エバリュエータ）`);
        showOutput(res);
      }
    } catch (err) {
      setStatus(`実行エラー: ${err?.message ?? err}`);
    }
  }

  if (loadBtn) loadBtn.addEventListener("click", () => void loadFromApi());
  if (runBtn) runBtn.addEventListener("click", () => void runCypher());

  for (const btn of panel.querySelectorAll("[data-relate-sample]")) {
    btn.addEventListener("click", () => {
      const key = btn.getAttribute("data-relate-sample");
      if (key && SAMPLE_QUERIES[key] && cypherArea) {
        cypherArea.value = SAMPLE_QUERIES[key];
      }
    });
  }

  if (fileInput) {
    fileInput.addEventListener("change", async () => {
      const file = fileInput.files?.[0];
      if (!file) return;
      try {
        const text = await file.text();
        const parsed = JSON.parse(text);
        currentSlice = Array.isArray(parsed.variant_edges)
          ? parsed
          : buildSliceFromGraphApi(parsed);
        await tryAttachWorker(currentSlice);
        const nCount = currentSlice.nodes?.length ?? 0;
        const eCount = currentSlice.variant_edges?.length ?? 0;
        setStatus(`ファイル読込完了: ${file.name}（${nCount} ノード・${eCount} エッジ）`);
      } catch (err) {
        setStatus(`JSON 読込エラー: ${err?.message ?? err}`);
      }
    });
  }

  return { loadFromApi, runCypher };
}

if (typeof window !== "undefined" && typeof document !== "undefined") {
  const panel = document.getElementById("relate-cypher-panel");
  if (panel) {
    initRelatePlayground(panel);
  }
}
