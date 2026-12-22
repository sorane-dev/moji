/**
 * Interactive SVG force-directed Variant Relationship Graph for moji.
 * Mirrors gjs's variant-graph component with zero external runtime dependencies,
 * strict CSP compliance (no inline styles or scripts), drag-and-drop nodes,
 * directed arrowheads, edge tooltips/legend, and Bunsen Mincho WOFF2 glyphs.
 */

import { loadBunsenGlyphs } from "./bunsen-font.mjs";

const SVG_NS = "http://www.w3.org/2000/svg";

export const EDGE_META = Object.freeze({
  japanese_new_form: { label: "日本語の新旧字体" },
  semantic_variant: { label: "意味上の異体" },
  specialized_semantic_variant: { label: "特定用途の異体" },
  traditional_variant: { label: "繁体字" },
  simplified_variant: { label: "簡体字" },
  compatibility_variant: { label: "互換漢字" },
  variant_equivalent: { label: "異体字対応" },
  gj_substitution: { label: "GJ 代替変換（異体字）" },
  gj_approximation: { label: "GJ 代替変換（近似字）" },
  mj_substitution: { label: "MJ 代替変換（異体字）" },
  mj_approximation: { label: "MJ 代替変換（近似字）" },
  shrink: { label: "縮退先" },
});

const SOURCE_LABELS = Object.freeze({
  joyo: "常用漢字表",
  "unicode-unihan": "Unihan",
  "unicode-ivd": "Unicode IVD",
  "mj-shrink": "IPA MJ 縮退マップ",
  "mj-list": "IPA MJ 文字情報一覧表",
  "gj-repertoire": "行政事務標準文字図形一覧",
  "gj-reference-font": "参照フォント同梱表",
  "gj-substitute-map": "デジタル庁 代替マップ（GJ）",
  "gj-substitute-map-mj": "デジタル庁 代替マップ（MJ）",
  "mozc-variants": "Mozc 異体字ルール",
  "opencc-variants": "OpenCC 日本語新字体辞書",
  "nijl-variants": "国書データベース異体字リスト",
  "gjs-v2n": "gjs 旧注釈",
});

export function edgeKindClass(kind) {
  return Object.prototype.hasOwnProperty.call(EDGE_META, kind) ? kind : "default";
}

export function edgeKindLabel(kind) {
  return EDGE_META[kind]?.label ?? kind;
}

export function sourceLabel(sourceKey) {
  return SOURCE_LABELS[sourceKey] ?? sourceKey;
}

/**
 * Computes a deterministic spring-repulsion force layout for graph nodes.
 */
export function runForceLayout(nodes, edges, width = 760, height = 420, iterations = 120) {
  const n = nodes.length;
  if (n === 0) return [];
  const cx = width / 2;
  const cy = height / 2;
  const radius = Math.min(width, height) * 0.34;
  const pad = 36;

  const state = nodes.map((node, i) => {
    if (node.hop === 0) {
      return { ...node, x: cx, y: cy, vx: 0, vy: 0 };
    }
    const angle = (2 * Math.PI * i) / Math.max(1, n);
    const ring = node.hop === 1 ? radius * 0.65 : radius;
    return {
      ...node,
      x: cx + Math.cos(angle) * ring,
      y: cy + Math.sin(angle) * ring,
      vx: 0,
      vy: 0,
    };
  });

  const byId = new Map(state.map((node) => [node.id, node]));
  const linkList = edges
    .map((e) => ({ source: byId.get(e.from), target: byId.get(e.to) }))
    .filter((l) => l.source && l.target && l.source !== l.target);

  const repulsion = Math.min(4800, 1400 + n * 40);
  const idealLen = Math.max(66, Math.min(115, 220 / Math.sqrt(Math.max(1, n / 6))));
  const minDist = 48;

  for (let step = 0; step < iterations; step++) {
    const damping = 0.84 - 0.14 * (step / iterations);

    for (let i = 0; i < n; i++) {
      const a = state[i];
      for (let j = i + 1; j < n; j++) {
        const b = state[j];
        let dx = b.x - a.x;
        let dy = b.y - a.y;
        let dist2 = dx * dx + dy * dy;
        if (dist2 < 1) {
          dx = (i % 2 === 0 ? 1 : -1) * 0.7;
          dy = (j % 2 === 0 ? -1 : 1) * 0.7;
          dist2 = dx * dx + dy * dy;
        }
        const dist = Math.sqrt(dist2);
        const force = repulsion / dist2 + (dist < minDist ? (minDist - dist) * 0.25 : 0);
        const fx = (dx / dist) * force;
        const fy = (dy / dist) * force;
        a.vx -= fx;
        a.vy -= fy;
        b.vx += fx;
        b.vy += fy;
      }
    }

    for (const l of linkList) {
      const dx = l.target.x - l.source.x;
      const dy = l.target.y - l.source.y;
      const dist = Math.sqrt(dx * dx + dy * dy) || 1;
      const force = (dist - idealLen) * 0.045;
      const fx = (dx / dist) * force;
      const fy = (dy / dist) * force;
      l.source.vx += fx;
      l.source.vy += fy;
      l.target.vx -= fx;
      l.target.vy -= fy;
    }

    for (const node of state) {
      const pull = node.hop === 0 ? 0.08 : 0.015;
      node.vx = (node.vx + (cx - node.x) * pull) * damping;
      node.vy = (node.vy + (cy - node.y) * pull) * damping;
      node.x = Math.max(pad, Math.min(width - pad, node.x + node.vx));
      node.y = Math.max(pad, Math.min(height - pad, node.y + node.vy));
    }
  }

  return state;
}

function createSvg(tag, attrs = {}) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    el.setAttribute(k, String(v));
  }
  return el;
}

function buildCharHref(id, version) {
  let href = `/char/${encodeURIComponent(id)}`;
  if (version) {
    href += `?version=${encodeURIComponent(version)}`;
  }
  return href;
}

/**
 * Filters a variant subgraph by enabled `source_key` set while keeping the center node
 * and any nodes still connected by at least one retained edge.
 */
export function filterGraphBySources(data, enabledSources) {
  const allNodes = data?.nodes ?? [];
  const allEdges = data?.edges ?? [];
  if (!enabledSources || enabledSources.size === 0) {
    return { ...data, nodes: allNodes, edges: allEdges };
  }
  const keptEdges = allEdges.filter((e) => enabledSources.has(e.source_key));
  const keptIds = new Set();
  if (data?.center) keptIds.add(data.center);
  for (const n of allNodes) {
    if (n.hop === 0) keptIds.add(n.id);
  }
  for (const e of keptEdges) {
    keptIds.add(e.from);
    keptIds.add(e.to);
  }
  const keptNodes = allNodes.filter((n) => keptIds.has(n.id));
  return { ...data, nodes: keptNodes, edges: keptEdges };
}

/**
 * Formats an `/api/v1/graph/path` response into a concise human-readable summary.
 */
export function formatPathExplanation(resp) {
  if (!resp || typeof resp !== "object") {
    return "経路情報を取得できませんでした。";
  }
  if (!resp.connected) {
    if (resp.separated) {
      return `${resp.from} と ${resp.to} は別字として分離されており、異体字経路はありません。`;
    }
    return `${resp.from} と ${resp.to} の間に ${resp.max_hops ?? 4} hop 以内の異体字経路は見つかりませんでした。`;
  }
  if (resp.hops === 0) {
    return `${resp.from} は同一の文字・識別子です。`;
  }
  const steps = (resp.edges ?? []).map(
    (e) => `${e.from} ${e.directed === 1 ? "→" : "↔"} ${e.to}（${edgeKindLabel(e.kind)} · ${sourceLabel(e.source_key)}）`
  );
  const sepNote = resp.separated ? " ※クラスタ上は別字分離対象です。" : "";
  return `最短 ${resp.hops} hop: ${steps.join(" / ")}${sepNote}`;
}

function renderLegend(legendEl, edges) {
  const kinds = [...new Set(edges.map((e) => e.kind))];
  const frag = document.createDocumentFragment();
  for (const kind of kinds) {
    const cls = edgeKindClass(kind);
    const item = document.createElement("span");
    item.className = "variant-graph-legend-item";
    const swatch = document.createElement("span");
    swatch.className = `variant-graph-legend-swatch variant-graph-legend-swatch--${cls}`;
    const label = document.createElement("span");
    label.textContent = edgeKindLabel(kind);
    item.append(swatch, label);
    frag.append(item);
  }
  legendEl.replaceChildren(frag);
}

function renderGraphSvg(section, data, version, highlightedPath = null) {
  const canvas = section.querySelector("[data-vg-canvas]");
  const statusEl = section.querySelector("[data-vg-status]");
  const detailEl = section.querySelector("[data-vg-detail]");
  const legendEl = section.querySelector("[data-vg-legend]");
  if (!canvas) return;

  const nodes = data.nodes ?? [];
  const edges = data.edges ?? [];
  if (nodes.length === 0) {
    if (statusEl) statusEl.textContent = "表示できる異体字関係はありません。";
    canvas.replaceChildren();
    if (legendEl) legendEl.replaceChildren();
    return;
  }

  const pathNodeIds = new Set(highlightedPath?.path ?? []);
  const pathEdgeKeys = new Set();
  for (const pe of highlightedPath?.edges ?? []) {
    pathEdgeKeys.add(`${pe.from}|${pe.to}|${pe.kind}`);
    pathEdgeKeys.add(`${pe.to}|${pe.from}|${pe.kind}`);
  }

  const width = Math.max(360, Math.min(920, canvas.clientWidth || 760));
  const minHeight = width < 480 ? 220 : 320;
  const height = Math.min(620, Math.max(minHeight, Math.round(nodes.length * 14 + 160)));

  const positioned = runForceLayout(nodes, edges, width, height);
  const byId = new Map(positioned.map((n) => [n.id, n]));

  const svg = createSvg("svg", {
    viewBox: `0 0 ${width} ${height}`,
    width,
    height,
    class: "variant-graph-svg",
    role: "img",
    "aria-label": `異体字関係グラフ（${nodes.length} ノード・${edges.length} エッジ）`,
  });

  const defs = createSvg("defs");
  const marker = createSvg("marker", {
    id: "vg-arrow",
    viewBox: "0 -5 10 10",
    refX: 28,
    refY: 0,
    markerWidth: 6,
    markerHeight: 6,
    orient: "auto",
  });
  marker.append(createSvg("path", { d: "M0,-5L10,0L0,5", class: "vg-arrow-head" }));
  defs.append(marker);
  svg.append(defs);

  const edgeGroup = createSvg("g", { class: "vg-edges" });
  const nodeGroup = createSvg("g", { class: "vg-nodes" });

  const edgeRefs = [];
  for (const edge of edges) {
    const src = byId.get(edge.from);
    const dst = byId.get(edge.to);
    if (!src || !dst || src === dst) continue;
    const cls = edgeKindClass(edge.kind);
    const onPath = pathEdgeKeys.has(`${edge.from}|${edge.to}|${edge.kind}`);
    const line = createSvg("line", {
      x1: src.x.toFixed(1),
      y1: src.y.toFixed(1),
      x2: dst.x.toFixed(1),
      y2: dst.y.toFixed(1),
      class: `vg-edge vg-edge--${cls}${onPath ? " is-path" : ""}`,
      tabindex: "0",
    });
    if (edge.directed === 1) {
      line.setAttribute("marker-end", "url(#vg-arrow)");
    }
    const summary = `${edgeKindLabel(edge.kind)}（${sourceLabel(edge.source_key)}）: ${edge.from} ${edge.directed === 1 ? "→" : "↔"} ${edge.to}`;
    const title = createSvg("title");
    title.textContent = summary;
    line.append(title);

    const activate = () => {
      line.classList.add("is-active");
      if (detailEl) detailEl.textContent = summary;
    };
    const deactivate = () => {
      line.classList.remove("is-active");
    };
    line.addEventListener("mouseenter", activate);
    line.addEventListener("focus", activate);
    line.addEventListener("mouseleave", deactivate);
    line.addEventListener("blur", deactivate);

    edgeGroup.append(line);
    edgeRefs.push({ line, src, dst });
  }

  let dragState = null;

  for (const node of positioned) {
    const isCenter = node.hop === 0 || node.id === data.center;
    const onPath = pathNodeIds.has(node.id);
    const radius = isCenter ? 24 : 20;
    const nsClass = node.namespace === "gj" ? " vg-node-gj" : node.namespace === "mj" ? " vg-node-mj" : "";
    const group = createSvg("g", {
      class: `vg-node${isCenter ? " vg-node-center" : ""}${nsClass}${onPath ? " is-path" : ""}`,
      transform: `translate(${node.x.toFixed(1)},${node.y.toFixed(1)})`,
      tabindex: "0",
      role: "link",
      "aria-label": `${node.id} の詳細を開く`,
    });

    group.append(createSvg("circle", { r: radius, class: "vg-circle" }));
    const glyphText = node.char_text || node.label || node.id;
    const glyphEl = createSvg("text", { class: "vg-glyph" });
    if (node.char_text) {
      glyphEl.setAttribute("data-bunsen-glyph", node.char_text);
    }
    glyphEl.textContent = glyphText;
    group.append(glyphEl);

    const codeEl = createSvg("text", { dy: radius + 12, class: "vg-code" });
    codeEl.textContent = node.id;
    group.append(codeEl);

    let moved = false;
    group.addEventListener("pointerdown", (ev) => {
      if (ev.button !== 0 && ev.pointerType === "mouse") return;
      moved = false;
      const pt = svg.getBoundingClientRect();
      const scaleX = width / (pt.width || width);
      const scaleY = height / (pt.height || height);
      dragState = {
        node,
        group,
        pointerId: ev.pointerId,
        startX: ev.clientX,
        startY: ev.clientY,
        origX: node.x,
        origY: node.y,
        scaleX,
        scaleY,
      };
      group.setPointerCapture?.(ev.pointerId);
    });
    group.addEventListener("pointermove", (ev) => {
      if (!dragState || dragState.pointerId !== ev.pointerId) return;
      const dx = (ev.clientX - dragState.startX) * dragState.scaleX;
      const dy = (ev.clientY - dragState.startY) * dragState.scaleY;
      if (Math.hypot(dx, dy) > 4) moved = true;
      node.x = Math.max(30, Math.min(width - 30, dragState.origX + dx));
      node.y = Math.max(30, Math.min(height - 30, dragState.origY + dy));
      group.setAttribute("transform", `translate(${node.x.toFixed(1)},${node.y.toFixed(1)})`);
      for (const ref of edgeRefs) {
        if (ref.src === node) {
          ref.line.setAttribute("x1", node.x.toFixed(1));
          ref.line.setAttribute("y1", node.y.toFixed(1));
        }
        if (ref.dst === node) {
          ref.line.setAttribute("x2", node.x.toFixed(1));
          ref.line.setAttribute("y2", node.y.toFixed(1));
        }
      }
    });
    group.addEventListener("pointerup", (ev) => {
      if (dragState && dragState.pointerId === ev.pointerId) {
        dragState = null;
      }
    });
    group.addEventListener("click", () => {
      if (moved) return;
      window.location.assign(buildCharHref(node.id, version));
    });
    group.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        window.location.assign(buildCharHref(node.id, version));
      }
    });

    nodeGroup.append(group);
  }

  svg.append(edgeGroup, nodeGroup);
  canvas.replaceChildren(svg);

  if (statusEl) {
    statusEl.textContent = `${nodes.length} ノード・${edges.length} エッジ（ノードをドラッグして移動、クリックで詳細ページへ移動）`;
  }
  if (detailEl) {
    detailEl.textContent = "エッジにカーソルを合わせると関係種別と出典を表示します。";
  }
  if (legendEl) {
    renderLegend(legendEl, edges);
  }
  void loadBunsenGlyphs(canvas);
}

export async function initVariantGraph(section, options = {}) {
  if (!section) return null;
  const fetchImpl = options.fetchImpl ?? globalThis.fetch?.bind(globalThis);
  if (typeof fetchImpl !== "function") return null;

  const id = section.getAttribute("data-variant-graph-id");
  const version = section.getAttribute("data-variant-graph-version") || undefined;
  const hopsSelect = section.querySelector("[data-vg-hops]");
  const statusEl = section.querySelector("[data-vg-status]");
  const sourcesEl = section.querySelector("[data-vg-sources]");
  const pathInput = section.querySelector("[data-vg-path-input]");
  const pathBtn = section.querySelector("[data-vg-path-btn]");
  const pathClear = section.querySelector("[data-vg-path-clear]");
  const pathOutput = section.querySelector("[data-vg-path-output]");
  if (!id) return null;

  let currentRawData = null;
  let activeSources = new Set();
  let currentPath = null;

  function redraw() {
    if (!currentRawData) return;
    const filtered = filterGraphBySources(currentRawData, activeSources);
    renderGraphSvg(section, filtered, version, currentPath);
  }

  function renderSourceFilters(data) {
    if (!sourcesEl) return;
    const sources = [...new Set((data?.edges ?? []).map((e) => e.source_key))].sort();
    activeSources = new Set(sources);
    if (sources.length <= 1) {
      sourcesEl.replaceChildren();
      return;
    }
    const frag = document.createDocumentFragment();
    for (const src of sources) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "vg-source-btn is-active";
      btn.setAttribute("aria-pressed", "true");
      btn.textContent = sourceLabel(src);
      btn.addEventListener("click", () => {
        if (activeSources.has(src)) {
          if (activeSources.size > 1) {
            activeSources.delete(src);
            btn.classList.remove("is-active");
            btn.setAttribute("aria-pressed", "false");
          }
        } else {
          activeSources.add(src);
          btn.classList.add("is-active");
          btn.setAttribute("aria-pressed", "true");
        }
        redraw();
      });
      frag.append(btn);
    }
    sourcesEl.replaceChildren(frag);
  }

  async function load(hops) {
    if (statusEl) statusEl.textContent = "グラフを読み込み中…";
    const params = new URLSearchParams({ id, hops: String(hops) });
    if (version) params.set("version", version);
    try {
      const res = await fetchImpl(`/api/v1/graph/variants?${params}`, {
        method: "GET",
        headers: { Accept: "application/json" },
      });
      if (!res.ok) {
        if (statusEl) statusEl.textContent = "グラフを読み込めませんでした。";
        return null;
      }
      const data = await res.json();
      currentRawData = data;
      renderSourceFilters(data);
      redraw();
      return data;
    } catch {
      if (statusEl) statusEl.textContent = "グラフを読み込めませんでした。";
      return null;
    }
  }

  async function findPath() {
    const target = pathInput?.value?.trim();
    if (!target) return;
    if (pathOutput) pathOutput.textContent = "経路を探索中…";
    const params = new URLSearchParams({ from: id, to: target, hops: "4" });
    if (version) params.set("version", version);
    try {
      const res = await fetchImpl(`/api/v1/graph/path?${params}`, {
        method: "GET",
        headers: { Accept: "application/json" },
      });
      if (!res.ok) {
        if (pathOutput) pathOutput.textContent = "指定された比較先を解釈できませんでした。";
        return;
      }
      const data = await res.json();
      currentPath = data.connected ? data : null;
      if (pathOutput) pathOutput.textContent = formatPathExplanation(data);
      if (pathClear) pathClear.hidden = false;
      redraw();
    } catch {
      if (pathOutput) pathOutput.textContent = "経路の取得に失敗しました。";
    }
  }

  if (pathBtn) {
    pathBtn.addEventListener("click", () => {
      void findPath();
    });
  }
  if (pathInput) {
    pathInput.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        void findPath();
      }
    });
  }
  if (pathClear) {
    pathClear.addEventListener("click", () => {
      currentPath = null;
      if (pathOutput) pathOutput.textContent = "";
      if (pathInput) pathInput.value = "";
      pathClear.hidden = true;
      redraw();
    });
  }

  if (hopsSelect) {
    hopsSelect.addEventListener("change", () => {
      const hops = Math.max(1, Math.min(3, Number(hopsSelect.value) || 2));
      void load(hops);
    });
  }

  const initialHops = Math.max(1, Math.min(3, Number(hopsSelect?.value) || 2));
  return load(initialHops);
}

if (typeof window !== "undefined" && typeof document !== "undefined") {
  const section = document.getElementById("variant-graph-section");
  if (section) {
    void initVariantGraph(section);
  }
}
