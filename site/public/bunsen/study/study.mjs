import { categories, code, createCatalog, defaultTrial, inkMargins, origins, readState, reviewFlags, revisions, specimens, writeState } from "./catalog.mjs";
import { pixelView } from "./pixels.mjs";

const $ = id => document.getElementById(id);
const all = selector => document.querySelectorAll(selector);
function node(tag, cls, text) {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text !== undefined) el.textContent = text;
  return el;
}
function button(label, fn, cls) {
  const el = node("button", cls, label);
  el.type = "button";
  el.addEventListener("click", fn);
  return el;
}
const status = (el, text) => {
  el.textContent = text;
  el.hidden = !text;
};
const number = n => n.toLocaleString("ja-JP");
const fragment = () => ["#notes", "#choose", "#compare"].includes(location.hash) ? "" : location.hash;
let state = readState(fragment());
let catalog, complete, results = [], generation = 0;
const pageLengths = { small: 24, normal: 12, large: 6 };
let pageSize = pageLengths.normal, detailIndex = 0, superpose = false, pixels = false;
const sheets = new Map();
const svgNS = "http://www.w3.org/2000/svg";

async function fetchData(name) {
  const res = await fetch("data/" + name);
  if (!res.ok) throw new Error(name + " (" + res.status + ")");
  return res;
}
async function loadIndex(file) {
  const data = await (await fetchData(file)).json();
  if (data.version !== "0.004" || !data.size) throw new Error("Index version");
  if (file === "index.json") {
    for (const [group, [, version]] of Object.entries(revisions)) {
      if (data[group + "Version"] !== version || !data[group]?.length) {
        throw new Error("Missing corrections for " + version);
      }
    }
  }
  return createCatalog(data);
}
function fullCatalog() {
  if (!complete) complete = loadIndex("index.json").catch(error => {
    complete = null;
    throw error;
  });
  return complete;
}
async function loadSheet(page) {
  const res = await fetchData(page + ".svg");
  const doc = new DOMParser().parseFromString(await res.text(), "image/svg+xml");
  if (doc.documentElement.localName !== "svg") throw new Error("Invalid sheet");
  // Only copy the generated path geometry. Never inject markup into the page.
  return Array.from(doc.documentElement.children, row =>
    Array.from(row.querySelectorAll("path"), p => [p.getAttribute("d"), p.getAttribute("transform")]));
}
async function specimen(id, prefix = "") {
  const { size } = catalog.data;
  const page = prefix + Math.floor(id / size);
  if (!sheets.has(page)) {
    const pending = loadSheet(page).catch(error => {
      sheets.delete(page);
      throw error;
    });
    sheets.set(page, pending);
    if (sheets.size > 32) sheets.delete(sheets.keys().next().value);
  }
  const paths = (await sheets.get(page))[id % size];
  if (!paths || (prefix ? paths.length !== 1 : paths.length < 3)) throw new Error("Missing specimen");
  return paths;
}

function markTips(svg, tips) {
  for (const [x, y] of tips) {
    const circle = document.createElementNS(svgNS, "circle");
    circle.setAttribute("cx", x * 4.096);
    circle.setAttribute("cy", y * 4.096);
    circle.setAttribute("r", 326);
    circle.setAttribute("class", "tip");
    svg.append(circle);
  }
}

function revisionNote(edit) {
  if (!edit) return "変更なし";
  const { tips, parts } = edit;
  const bar = parts[0] === "横画";
  const sweeps = tips.length - (parts.length && !bar ? 1 : 0);
  const summary = [];
  if (sweeps) summary.push("左払い" + sweeps + "か所");
  if (bar) summary.push("横画");
  else if (parts.length) summary.push("Noto「" + parts.join("・") + "」");
  return summary.join("＋");
}

function draw(paths, col, overlay, ref) {
  const svg = document.createElementNS(svgNS, "svg");
  svg.setAttribute("viewBox", "0 0 4096 4096");
  svg.setAttribute("aria-hidden", "true");
  const ink = (i, cls) => {
    const [d, transform] = paths[i];
    const p = document.createElementNS(svgNS, "path");
    p.setAttribute("d", d);
    p.setAttribute("transform", transform);
    p.setAttribute("class", cls);
    svg.append(p);
  };
  if (overlay && col) {
    ink(ref, "before");
    ink(col, "after");
  } else ink(col || ref, "ink");
  return svg;
}

function info(row) {
  const [cp, , id, exception] = row;
  const [label, serif, sans, initialFlags] = catalog.data.proofs[id];
  const sweep = catalog.edits.get(id), joint = catalog.joins.get(id);
  const { trial } = state;
  const contact = catalog.contacts.get(id), spacing = catalog.spacing.get(id), stroke = catalog.strokes.get(id);
  const flags = reviewFlags(initialFlags, trial, joint, contact, spacing, stroke);
  const gj = label.startsWith("GJ");
  const ref = typeof exception === "string" && !state.target ? 3 : 0;
  const { methods } = catalog.data;
  const pair = catalog.combined.get(cp);
  const annotations = [];
  if (flags & 1) annotations.push("資料に変体仮名と記載");
  if (flags & 2) annotations.push("崩し字候補");
  if (methods[sans] === "gj-cursive") annotations.push("引き直し");
  if (flags & 4) annotations.push("黒の欠落候補");
  if (flags & 8) annotations.push(label === "GJ000407" ? "上の囲みが右に開く" : "囲みの消失候補");
  if (flags & 16) annotations.push("囲みの合流候補");
  if (exception === 1) annotations.push(pair ? "結合文字" : "互換用私用符号");
  if (exception === 2) annotations.push("原字側に異体字列なし");
  if (typeof exception === "string") annotations.push("既定形が異なる");
  const original = ref ? exception : label;
  let source = gj ? "デジタル庁" : "006.01";
  if (exception) source = ref ? "同じ入力 " + original : "対応図形 " + original;
  const edit = { harai: sweep, joins: joint, contacts: contact, spacing, strokes: stroke }[trial];
  const face = gj ? "GJ追加明朝" : "IPAmj明朝";
  const sansNote = origins[methods[sans]].replace("Noto ", "Noto Sans ");
  const v5 = sweep ? revisionNote(sweep) : sansNote;
  const v6 = joint?.note ?? v5;
  const v7 = contact?.note ?? v6;
  const v8 = spacing?.note ?? v7;
  const current = stroke?.note ?? v8;
  let sources = [source, origins[methods[serif]].replace("Noto ", "Noto Serif "), current];
  if (trial === "harai") sources = [source, sansNote, revisionNote(sweep)];
  if (trial === "joins") sources = [source, v5, joint?.note ?? "変更なし"];
  if (trial === "contacts") sources = [source, v6, contact?.note ?? "変更なし"];
  if (trial === "spacing") sources = [source, v7, spacing?.note ?? "変更なし"];
  if (trial === "strokes") sources = [source, v8, stroke?.note ?? "変更なし"];
  return {
    label, flags, ref, original, pair, annotations, edit, sweep, joint, contact, spacing, stroke, sources,
    names: trial ? [face, ...revisions[trial].map(v => "ゴシック " + v)] :
      [face, "文選試作明朝", "文選試作ゴシック"],
  };
}

function plate(row, index, zoom = false) {
  const { label, flags, ref, original, names, sources, pair, annotations, edit, sweep, joint, contact, spacing, stroke } = info(row);
  const { trial, mark } = state;
  const item = node("article", trial ? "record trial" : "record");
  const meta = node("header", "meta");
  const target = node("a", "label", label);
  target.href = writeState({ ...state, group: "picks", page: 1, query: code(row), pair: false });
  target.title = label + " の比較リンク";
  meta.append(target, node("code", null, code(row)));
  if (pair) meta.append(node("code", "combination", "← " + code(pair)));
  if (!zoom && catalog.siblings(row).length > 1) {
    meta.append(button("異体字を比較", () => select(catalog.siblings(row).map(code).join(" ")), "text-button"));
  }
  if (annotations.length) meta.append(node("span", flags & 28 ? "warning" : "tag", annotations.join("・")));
  const cells = node("div", "cells");
  const places = names.map((name, col) => {
    const cell = node("figure", "cell");
    const title = node("figcaption", "", name);
    const box = zoom ? node("div", "glyph") : button("", () => openDetail(index), "glyph");
    const accessible = (col ? label : original) + " " + name;
    box.setAttribute("aria-label", accessible + (zoom ? "" : " を拡大"));
    if (zoom) box.setAttribute("role", "img");
    box.setAttribute("aria-busy", "true");
    const note = node("small", null, sources[col]);
    cell.append(title, box, note);
    cells.append(cell);
    return box;
  });
  item.append(meta, cells);
  if (typeof row[3] === "string") {
    item.append(node("p", "difference", "同じ入力のIPAmj明朝は " + row[3] + "、文選が参照した図形は " + label + "。"));
  }
  const overlay = zoom ? superpose : state.overlay;
  // Resolve inheritance before fetching. A glyph may occur in multiple revisions.
  const slot = (entry, prefix) => entry && { index: entry.index, prefix };
  const columns = specimens([0, 1, 2, 3], ref, trial,
    slot(sweep, "h"), slot(joint, "j"), slot(contact, "c"), slot(spacing, "s"), slot(stroke, "p"));
  const base = specimen(row[2]);
  const pathsFor = col => typeof col === "number"
    ? base.then(paths => paths[col])
    : specimen(col.index, col.prefix).then(paths => paths[0]);
  Promise.all(columns.map(pathsFor)).then(paths => {
    places.forEach((box, col) => {
      box.removeAttribute("aria-busy");
      const blank = !paths[col][0];
      // In trial mode only the right cell compares the two Gothic versions.
      const compare = trial && col === 2;
      box.append(draw(paths, col, overlay && (!trial || compare), compare ? 1 : 0));
      if (blank) box.append(node("span", "blank", "空白"));
      if (zoom && !blank) {
        const scale = node("div", "scale-row");
        for (const size of [16, 24, 40]) {
          const glyph = draw(paths, col, false, 0);
          glyph.setAttribute("width", size);
          glyph.setAttribute("height", size);
          scale.append(glyph);
        }
        box.parentElement.append(scale);
      }
    });
    // Marks can extend well beyond the em. Keep all three origins aligned
    // and leave enough space for the ink above and below the guide square.
    if (!item.isConnected) return;
    const bounds = places.map(box => box.querySelector("svg").getBBox());
    for (const [name, needed] of Object.entries(inkMargins(bounds))) {
      item.classList.toggle(name, needed);
    }
    if (trial && mark && edit) {
      for (const box of places.slice(1)) markTips(box.querySelector("svg"), edit.tips);
    }
  }).catch(() => {
    cells.replaceChildren(button("見本を読み込めませんでした。再試行", () =>
      item.replaceWith(plate(row, index, zoom)), "retry"));
  });
  return item;
}

function openDetail(index) {
  pixels = false;
  superpose = state.overlay;
  detailIndex = index;
  detail();
  $("zoom").showModal();
}
function detail() {
  const row = results[detailIndex];
  const { label, stroke } = info(row);
  const samples = stroke && (!state.trial || state.trial === "strokes") && catalog.data.strokesPixels;
  if (!samples) pixels = false;
  $("pixels").hidden = !samples;
  $("pixels").textContent = pixels ? "輪郭に戻る" : "画素で比較";
  $("toggle").hidden = pixels;
  $("prior").disabled = detailIndex === 0;
  $("after").disabled = detailIndex === results.length - 1;
  $("toggle").textContent = superpose ? "重ねを解除" : "重ねる";
  $("toggle").setAttribute("aria-pressed", superpose);
  $("detail-title").textContent = label + (pixels ? "　画素" : "　拡大");
  if (pixels) {
    $("enlarged").replaceChildren(pixelView(label, samples, revisions.strokes, detail));
    return;
  }
  const [a, b] = revisions[state.trial] ?? ["原字", "試作"];
  const colors = "朱は" + a + "、緑は" + b + "。 ";
  $("enlarged").replaceChildren(plate(row, detailIndex, true),
    node("p", "caption", (superpose ? colors : "") + "小さな見本は16・24・40ピクセルです。"));
}
function moveDetail(step) {
  if (results[detailIndex + step]) {
    detailIndex += step;
    detail();
  }
}

const explanations = {
  cursive: "資料に変体仮名とある7字と、形から選んだ154字です。",
  changes: "試作ゴシックでGJ追加明朝の曲線から引き直した9字です。",
  strokes: "GJ000255の横画とGJ000407の車の縦画を先頭に、33字を見直しました。",
  anchors: "月の上と右上の横画、車の七本の横画と縦画の起点に注目してください。",
  ink: "0.008で黒い部分の消失候補だった18字です。GJ006342の短い横画とGJ005501の二つの火の点を見比べてください。",
  counter: "原字と重ねる位置によって囲みの判定が変わった13字です。GJ004967の小さな囲みと右の阝を見比べてください。",
  spacing: "55字で隣の画との間を空け、前回の61字のうち58字で線幅や小さな点、囲みを調整しました。字を押すと小さな見本も並びます。",
  crowded: "横画や点が隣の画とつながっていた55字です。青い丸を表示して原字と見比べられます。",
  dense: "55字のうち、特に接触が多かった20字です。四点や「人」の間の空きに注目してください。",
  smalltype: "0.007を24ピクセルで表示したときに、画や囲みがつぶれた5字です。GJ000495の下の四点と、GJ003537の「目」の下の横画に注目してください。",
  fine: "1ピクセルより細かく表示位置をずらすと、点や囲みがつぶれた16字です。「重ねる」で輪郭の微調整を確認できます。",
  weight: "前回引き直した字のうち37字で、画の間隔を保ちながら、細く見えた払い、点、縦画などを調整しました。",
  contacts: "原字では離れていた点や横画、囲みの内側に注目してください。文字を押すと小さいサイズも見られます。",
  priority: "従来の要確認に入らず、描画の大きさや位置を変えても接触が続いた39字です。",
  check: "試作ゴシック0.009で囲みが消えたり、つながったりした可能性がある58字です。重ねてご確認ください。",
  marks: "符号の右に、元の文字と濁点・半濁点の組を示します。",
  defaults: "同じ入力の字形と、文選に対応する図形を切り替えられます。",
};
function syncControls() {
  if (document.activeElement !== $("q")) $("q").value = state.query;
  for (const el of all("[data-group]")) {
    el.setAttribute("aria-pressed", !state.query && el.dataset.group === state.group);
  }
  $("normal").setAttribute("aria-pressed", !state.pair);
  $("pair").setAttribute("aria-pressed", state.pair);
  const { trial } = state;
  $("comparison").value = trial;
  $("version-note").textContent = trial ? "試作ゴシックの修正前後を並べます。" : "試作明朝0.004とゴシック0.009を並べます。";
  $("mark-choice").hidden = !trial;
  $("mark-label").textContent = trial === "harai" ? "左払いに印" : "修正箇所に印";
  $("mark").checked = state.mark;
  $("grid").checked = state.grid;
  $("overlay").checked = state.overlay;
  $("legend").hidden = !state.overlay;
  const [before, revision] = revisions[trial] ?? ["原字", "試作"];
  $("before").textContent = before;
  $("revision").textContent = revision;
  $("size").value = state.size;
  $("ref").value = state.target ? "figure" : "input";
  document.body.classList.toggle("grid", state.grid);
  $("board").className = state.size + (state.pair ? " paired" : "");
}
function render() {
  const { query, group, pair } = state;
  const found = query ? catalog.search(query) : { results: catalog.groups[group], missing: [] };
  results = found.results;
  const total = results.length;
  pageSize = pageLengths[state.size];
  const pages = Math.max(1, Math.ceil(total / pageSize));
  state.page = Math.min(state.page, pages);
  const begin = (state.page - 1) * pageSize;
  const end = Math.min(begin + pageSize, total);
  const title = query ? "検索結果" : categories[group];
  syncControls();
  $("count").textContent = title + "　" + (total ? number(begin + 1) + "–" + number(end) + " / " : "") + number(total) + "件";
  $("page").value = state.page;
  $("page").max = pages;
  $("pages").textContent = number(pages);
  $("upper").hidden = $("lower").hidden = pages === 1;
  for (const el of all("[data-step]")) el.disabled = Number(el.dataset.step) < 0 ? state.page === 1 : state.page === pages;
  const help = [];
  if (state.trial) {
    const [before, after] = revisions[state.trial];
    const active = state.trial === "harai" ? catalog.edits : catalog[state.trial];
    help.push("原字とゴシックの修正前（" + before + "）・修正後（" + after + "）を並べています。" +
      (state.overlay ? "右欄に新旧を重ねています。" : "「重ねる」で新旧の差を確認できます。"));
    if (!results.slice(begin, end).some(r => active.has(r[2])) && total) {
      help.push("このページの字形は変更していません。");
    }
  } else if (!query && defaultTrial(group)) {
    help.push("比較する書体を切り替えると、修正前と修正後のゴシックを見比べられます。");
  }
  if (!query && explanations[group]) help.push(explanations[group]);
  if (state.trial === "strokes" && results.slice(begin, end).some(r => catalog.strokes.has(r[2]))) {
    help.push("字を押し「画素で比較」を選ぶと、大きさと表示位置を変えられます。");
  }
  if (pair) help.push(total === 1 ? "別の字も入力すると、2字の原字を横に並べられます。" : "入力順に2字ずつ並べています。別の番号同士の対応を示すものではありません。");
  status($("help"), help.join(" "));
  const missing = found.missing;
  status($("error"), missing.length ? "未収録または番号不明　" + missing.slice(0, 12).join("、") +
    (missing.length > 12 ? " ほか" + (missing.length - 12) + "件" : "") : "");
  $("ref-choice").hidden = !results.slice(begin, end).some(r => typeof r[3] === "string");
  const list = document.createDocumentFragment();
  for (let i = begin; i < end; i++) list.append(plate(results[i], i));
  if (!total) list.append(node("p", "empty", "一致する字がありません。文字か番号を確認してください。"));
  $("board").replaceChildren(list);
}
function fillMenu() {
  const options = [new Option("全分類から選ぶ", "")];
  for (const [key, title] of Object.entries(categories)) {
    options.push(new Option(title + "　" + number(catalog.groups[key].length), key));
  }
  $("group").replaceChildren(...options);
  $("group").value = state.query || document.querySelector('[data-group="' + state.group + '"]') ? "" : state.group;
}
async function update(next, { push = true, top = false } = {}) {
  const id = ++generation;
  if ($("zoom").open) $("zoom").close();
  state = next;
  const initial = !catalog && state.group === "picks" && !state.query && !state.trial;
  try {
    const incoming = await (initial ? loadIndex("first.json") : fullCatalog());
    if (generation !== id) return;
    catalog = incoming;
    render();
    if (top) $("compare").scrollIntoView();
    if (push) history.pushState(null, "", location.pathname + location.search + writeState(state));
    if (initial) {
      const full = await fullCatalog();
      if (generation !== id) return;
      catalog = full;
    }
    fillMenu();
  } catch {
    if (generation !== id) return;
    $("count").textContent = "読み込みに失敗しました";
    $("error").hidden = false;
    $("error").replaceChildren(button("索引を読み込めませんでした。再試行", () => update(state), "text-button"));
  }
}
const change = edits => update({ ...state, ...edits });
function select(text) {
  const query = text.trim();
  $("q").value = query;
  change({ query, group: "picks", page: 1, target: false });
}
function turn(page) {
  if (page >= 1 && page <= Number($("page").max)) update({ ...state, page }, { top: true });
  else $("page").value = state.page;
}
$("search").addEventListener("submit", e => {
  e.preventDefault();
  select($("q").value);
});
for (const el of all("[data-example]")) el.onclick = () => select(el.dataset.example);
function chooseGroup(group) {
  change({ group, query: "", page: 1, trial: defaultTrial(group), mark: false });
}
for (const el of all("[data-group]")) el.onclick = () => chooseGroup(el.dataset.group);
for (const el of all("[data-step]")) el.onclick = () => turn(state.page + Number(el.dataset.step));
$("group").onchange = e => {
  if (e.target.value) chooseGroup(e.target.value);
};
$("page").onchange = e => turn(Math.trunc(e.target.valueAsNumber));
$("back").onclick = () => $("compare").scrollIntoView();
$("normal").onclick = () => change({ pair: false });
$("pair").onclick = () => change({ pair: true });
$("ref").onchange = e => change({ target: e.target.value === "figure" });
$("comparison").onchange = e => change({ trial: e.target.value, mark: false });
for (const key of ["overlay", "grid", "mark"]) $(key).onchange = e => change({ [key]: e.target.checked });
$("size").onchange = e => {
  const count = pageLengths[e.target.value];
  change({ size: e.target.value, page: 1 + Math.floor((state.page - 1) * pageSize / count) });
};
let toast;
$("share").onclick = async () => {
  const url = location.origin + location.pathname + writeState(state);
  try {
    await navigator.clipboard.writeText(url);
    $("notice").textContent = "比較リンクをコピーしました";
    clearTimeout(toast);
    toast = setTimeout(() => { $("notice").textContent = ""; }, 2400);
  } catch {
    window.prompt("この比較リンクをコピーしてください", url);
  }
};
for (const link of all('#notes a[href^="#"]')) {
  link.onclick = event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    update(readState(link.hash), { top: true });
  };
}
$("close").onclick = () => $("zoom").close();
$("zoom").onclick = e => { if (e.target === $("zoom")) $("zoom").close(); };
$("prior").onclick = () => moveDetail(-1);
$("after").onclick = () => moveDetail(1);
$("pixels").onclick = () => { pixels = !pixels; detail(); };
$("toggle").onclick = () => { superpose = !superpose; detail(); };
window.addEventListener("keydown", e => {
  if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || e.isComposing ||
      e.target.matches("input,select,textarea") || !["ArrowLeft", "ArrowRight"].includes(e.key)) return;
  const step = e.key === "ArrowLeft" ? -1 : 1;
  if ($("zoom").open) moveDetail(step);
  else turn(state.page + step);
});
window.addEventListener("popstate", () => {
  if (fragment() || !location.hash) update(readState(fragment()), { push: false });
});
update(state, { push: false });
