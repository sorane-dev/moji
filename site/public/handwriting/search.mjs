import { parseClusters, relatedMatches } from "./variants.mjs";

const panel = document.querySelector("#handwriting");
if (panel && typeof WebAssembly !== "undefined") install(panel);

function install(panel) {
  const canvas = panel.querySelector("canvas");
  const context = canvas.getContext("2d");
  if (!context) return;

  const search = panel.querySelector("[data-search]");
  const undo = panel.querySelector("[data-undo]");
  const clear = panel.querySelector("[data-clear]");
  const status = panel.querySelector("[role=status]");
  const results = panel.querySelector(".handwriting-results");
  const variantPanel = panel.querySelector("[data-variants]");
  const variantStatus = panel.querySelector("[data-variant-status]");
  const variantResults = panel.querySelector("[data-variant-groups]");
  const version = document.querySelector("#version");
  const strokes = [];
  let points = 0;
  let pointer = null;
  let revision = 0;
  let busy = false;
  let ids = [];
  let engine;
  let clusters;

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

  function characterLink(id) {
    const code = [...id].map(char => `U+${char.codePointAt(0).toString(16).toUpperCase().padStart(4, "0")}`).join(" ");
    const url = new URL(`/char/${encodeURIComponent(code)}`, location.origin);
    if (version.value) url.searchParams.set("version", version.value);
    const link = document.createElement("a");
    link.href = url.pathname + url.search;
    link.textContent = id;
    link.title = code;
    return link;
  }

  function characterList(ids) {
    return ids.map(id => {
      const item = document.createElement("li");
      item.append(characterLink(id));
      return item;
    });
  }

  function showMatches() {
    results.replaceChildren(...characterList(ids));
    variantPanel.hidden = ids.length === 0;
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
      const groups = relatedMatches(index, ids);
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

  function loadEngine() {
    engine ??= Promise.all([
      import("./engine.mjs"),
      fetch(new URL("./index.bin", import.meta.url)),
    ]).then(async ([module, response]) => {
      if (!response.ok) throw new Error("Handwriting index unavailable");
      const [, bytes] = await Promise.all([module.default(), response.arrayBuffer()]);
      return new module.HandwritingIndex(new Uint8Array(bytes));
    }).catch(error => {
      engine = undefined;
      throw error;
    });
    return engine;
  }

  search.addEventListener("click", async () => {
    const requested = revision;
    const drawing = JSON.stringify(strokes);
    busy = true;
    controls();
    status.textContent = "手書きの候補を探しています。";
    try {
      const index = await loadEngine();
      if (requested !== revision) return;
      ids = JSON.parse(index.search(drawing));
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
