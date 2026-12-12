import { parseClusters, relatedMatches } from "./variants.mjs";

const panel = document.querySelector("#handwriting");
if (panel && typeof WebAssembly !== "undefined") install(panel);

function install(panel) {
  const canvas = panel.querySelector("canvas");
  const context = canvas.getContext("2d");
  if (!context) return;

  const search = panel.querySelector("[data-search]");
  const scope = panel.querySelector("[data-scope]");
  const undo = panel.querySelector("[data-undo]");
  const clear = panel.querySelector("[data-clear]");
  const status = panel.querySelector("[role=status]");
  const results = panel.querySelector(".handwriting-results");
  const variantPanel = panel.querySelector("[data-variants]");
  const variantStatus = panel.querySelector("[data-variant-status]");
  const variantResults = panel.querySelector("[data-variant-groups]");
  const kanjivgSource = panel.querySelector("[data-kanjivg-source]");
  const figureSources = panel.querySelector("[data-figure-sources]");
  const cjkSource = panel.querySelector("[data-cjk-sources]");
  const version = document.querySelector("#version");
  const strokes = [];
  let points = 0;
  let pointer = null;
  let revision = 0;
  let busy = false;
  let ids = [];
  let modulePromise;
  const indices = new Map();
  let clusters;
  let figureWorker;
  let figureRequest = 0;
  const pending = new Map();

  context.strokeStyle = context.fillStyle = "#1d2824";
  context.lineWidth = 5;
  context.lineCap = "round";
  panel.hidden = false;

  function controls() {
    const unavailable = strokes.length === 0 || pointer !== null;
    search.disabled = unavailable || busy;
    undo.disabled = clear.disabled = unavailable;
  }

  function coordinate(event) {
    const rect = canvas.getBoundingClientRect();
    const position = (value, origin, length, limit) =>
      Math.round(Math.max(0, Math.min(limit, (value - origin) * limit / length)));
    return [
      position(event.clientX, rect.left, rect.width, canvas.width),
      position(event.clientY, rect.top, rect.height, canvas.height),
    ];
  }

  function paint(from, to) {
    context.beginPath();
    if (to) {
      context.moveTo(...from);
      context.lineTo(...to);
      context.stroke();
    } else {
      context.arc(...from, context.lineWidth / 2, 0, Math.PI * 2);
      context.fill();
    }
  }

  function detailLink(code) {
    const url = new URL(`/char/${encodeURIComponent(code)}`, location.origin);
    if (version.value) url.searchParams.set("version", version.value);
    const link = document.createElement("a");
    link.href = url.pathname + url.search;
    link.title = code;
    return link;
  }

  function unicodeCode(id) {
    return [...id].map(char => `U+${char.codePointAt(0).toString(16).toUpperCase().padStart(4, "0")}`).join(" ");
  }

  function characterList(ids) {
    return ids.map(id => {
      const item = document.createElement("li");
      const link = detailLink(unicodeCode(id));
      link.textContent = id;
      item.append(link);
      return item;
    });
  }

  function shapeList(matches, figures) {
    return matches.map(([id, rows]) => {
      const item = document.createElement("li");
      const code = figures ? id : unicodeCode(id);
      const link = detailLink(code);
      link.className = "handwriting-figure";
      const thumbnail = document.createElement("canvas");
      thumbnail.width = thumbnail.height = rows.length;
      thumbnail.setAttribute("aria-hidden", "true");
      const ink = thumbnail.getContext("2d");
      ink.fillStyle = "#1d2824";
      rows.forEach((row, y) => {
        for (let x = 0; x < rows.length; x++) {
          if ((row >>> x) & 1) ink.fillRect(x, y, 1, 1);
        }
      });
      link.append(thumbnail, code);
      item.append(link);
      return item;
    });
  }

  function showMatches() {
    const figures = scope.value === "figures";
    results.replaceChildren(...(scope.value === "characters" ? characterList(ids) : shapeList(ids, figures)));
    variantPanel.hidden = figures || ids.length === 0;
    if (variantPanel.hidden) {
      variantPanel.open = false;
      variantStatus.textContent = "";
      variantResults.replaceChildren();
    } else if (variantPanel.open) {
      showVariants();
    }
  }

  function loadClusters() {
    clusters ??= fetch(new URL("./variants/clusters.csv", import.meta.url))
      .then(response => {
        if (!response.ok) throw new Error("GJS cluster data unavailable");
        return response.text();
      }).then(parseClusters).catch(error => {
        clusters = undefined;
        throw error;
      });
    return clusters;
  }

  async function showVariants() {
    if (!variantPanel.open || variantPanel.hidden) return;
    const requested = revision;
    const current = () => requested === revision && variantPanel.open && !variantPanel.hidden;
    if (!clusters) variantStatus.textContent = "異体字の対応表を読み込んでいます。";
    try {
      const index = await loadClusters();
      if (!current()) return;
      const groups = relatedMatches(index, scope.value === "cjk" ? ids.map(([id]) => id) : ids);
      variantStatus.textContent = groups.length ? "候補ごとの関連字形" : "関連候補 0 件";
      variantResults.replaceChildren(...groups.map(({ matches, variants }) => {
        const group = document.createElement("section");
        group.className = "handwriting-variant-group";
        const heading = document.createElement("h2");
        heading.textContent = `「${matches.join("・")}」の関連字形`;
        const list = document.createElement("ul");
        list.className = "handwriting-results";
        list.setAttribute("aria-label", heading.textContent);
        list.append(...characterList(variants));
        group.append(heading, list);
        return group;
      }));
    } catch {
      if (current()) variantStatus.textContent = "対応表を読み込めませんでした。閉じてもう一度開いてください。";
    }
  }

  function changed() {
    revision++;
    busy = false;
    ids = [];
    status.textContent = "";
    showMatches();
    controls();
  }

  function append(event) {
    if (event.pointerId !== pointer || points >= 8192) return;
    const stroke = strokes.at(-1);
    const next = coordinate(event);
    const last = stroke.at(-1);
    if (last[0] === next[0] && last[1] === next[1]) return;
    stroke.push(next);
    points++;
    paint(last, next);
  }

  canvas.addEventListener("pointerdown", event => {
    if (event.button !== 0 || pointer !== null) return;
    if (strokes.length >= 128 || points >= 8192) {
      status.textContent = "入力の上限に達しました。一画戻すか、消去して書き直してください。";
      return;
    }
    pointer = event.pointerId;
    canvas.setPointerCapture(pointer);
    const first = coordinate(event);
    strokes.push([first]);
    points++;
    paint(first);
    changed();
  });
  canvas.addEventListener("pointermove", append);
  canvas.addEventListener("pointerup", event => {
    append(event);
    finish(event);
  });
  canvas.addEventListener("pointercancel", finish);
  canvas.addEventListener("lostpointercapture", finish);

  function finish(event) {
    if (event.pointerId === pointer) {
      pointer = null;
      controls();
    }
  }

  undo.addEventListener("click", () => {
    points -= strokes.pop().length;
    context.clearRect(0, 0, canvas.width, canvas.height);
    for (const stroke of strokes) {
      paint(stroke[0]);
      for (let i = 1; i < stroke.length; i++) paint(stroke[i - 1], stroke[i]);
    }
    changed();
  });
  clear.addEventListener("click", () => {
    strokes.length = 0;
    points = 0;
    context.clearRect(0, 0, canvas.width, canvas.height);
    changed();
  });
  version.addEventListener("change", showMatches);
  variantPanel.addEventListener("toggle", showVariants);
  scope.addEventListener("change", () => {
    const figures = scope.value === "figures";
    kanjivgSource.hidden = scope.value !== "characters";
    figureSources.hidden = !figures;
    cjkSource.hidden = scope.value !== "cjk";
    changed();
    if (figures) status.textContent = "初回は参照フォントを読み込みます（約35 MB）。";
  });

  function loadEngine(source) {
    if (indices.has(source)) return indices.get(source);
    modulePromise ??= import("./engine.mjs").then(async module => {
      await module.default();
      return module.HandwritingIndex;
    }).catch(error => {
      modulePromise = undefined;
      throw error;
    });
    const broad = source === "cjk";
    const path = broad ? "./cjk/index.bin.gz" : "./index.bin";
    const loading = Promise.all([
      modulePromise,
      fetch(new URL(path, import.meta.url)),
    ]).then(async ([HandwritingIndex, response]) => {
      if (!response.ok) throw new Error("Handwriting index unavailable");
      const bytes = broad
        ? await new Response(response.body.pipeThrough(new DecompressionStream("gzip"))).arrayBuffer()
        : await response.arrayBuffer();
      return new HandwritingIndex(new Uint8Array(bytes));
    }).catch(error => {
      indices.delete(source);
      throw error;
    });
    indices.set(source, loading);
    return loading;
  }

  function searchFigures(drawing) {
    if (!figureWorker) {
      figureWorker = new Worker(new URL("./figures.worker.mjs", import.meta.url), { type: "module" });
      figureWorker.addEventListener("message", ({ data: { request, matches } }) => {
        const { resolve, reject } = pending.get(request);
        pending.delete(request);
        if (matches) resolve(matches);
        else reject(new Error("Figure search failed"));
      });
      figureWorker.addEventListener("error", () => {
        figureWorker.terminate();
        figureWorker = undefined;
        for (const { reject } of pending.values()) reject(new Error("Figure worker failed"));
        pending.clear();
      });
    }
    const request = ++figureRequest;
    return new Promise((resolve, reject) => {
      pending.set(request, { resolve, reject });
      figureWorker.postMessage({ request, drawing });
    });
  }

  search.addEventListener("click", async () => {
    const requested = revision;
    const drawing = JSON.stringify(strokes);
    const source = scope.value;
    busy = true;
    controls();
    status.textContent = "手書きの候補を探しています。";
    try {
      let hits;
      if (source === "figures") {
        hits = await searchFigures(drawing);
      } else {
        const index = await loadEngine(source);
        if (requested !== revision) return;
        hits = JSON.parse(source === "cjk" ? index.search_shapes(drawing) : index.search(drawing));
      }
      if (requested !== revision) return;
      ids = hits;
      status.textContent = ids.length ? `候補 ${ids.length} 件` : "候補が見つかりませんでした。";
      showMatches();
    } catch {
      if (requested === revision) {
        status.textContent = "手書き検索を読み込めませんでした。もう一度お試しください。";
      }
    } finally {
      if (requested === revision) {
        busy = false;
        controls();
      }
    }
  });
}
