"use strict";
(() => {
const {meta, rows, links, tip} = globalThis.ComponentStudy;
const get = id => document.getElementById(id);
const text = (id, s) => { get(id).textContent = s; };
const set = (id, ...items) => get(id).replaceChildren(...items);
const node = (tag, s = "") => {
  const e = document.createElement(tag);
  e.textContent = s;
  return e;
};
function vector(tag, attributes) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attributes)) el.setAttribute(k, v);
  return el;
}
const ink = "#1e302e", left = "#0b7060";
const glyph = (d, fill = ink) => ({d, fill});
function drawing(paths, cropped = false) {
  const svg = vector("svg", {viewBox: cropped ? "1900 -3550 640 760" : "0 0 168 168", "aria-hidden":true});
  const transform = cropped ? "scale(1 -1)" : "translate(4 149) scale(0.0390625 -0.0390625)";
  for (const part of paths) {
    svg.append(vector("path",{d: part.d, fill: part.fill || ink, transform}));
  }
  return svg;
}
function guides(reading) {
  const guide = vector("svg", {viewBox:"0 0 168 168",class:"guide","aria-hidden":true});
  const {bar, stem:[a,b], joint:j} = reading;
  const line = (x1,y1,x2,y2) => vector("line",{x1,y1,x2,y2,stroke:"#dc4b0c","stroke-width":1.25});
  guide.append(line(5,bar,62,bar), line(a,108,a,145), line(b,108,b,145));
  if (j != null) guide.append(vector("rect", {x:b+2, y:j-13, width:18, height:36, fill:"#4a9fda22", stroke:"#0065af"}));
  return guide;
}
function panel(title, body, caption = "", measurement = null) {
  const fig = node("figure"), art = node("div"), info = node("figcaption", title);
  art.className = "art";
  if (typeof body === "string") {
    const image = node("img");
    image.src = body;
    image.alt = title;
    art.append(image);
  } else {
    art.append(body);
  }
  if (measurement) art.append(guides(measurement));
  if (caption) info.append(node("small",caption));
  fig.append(art, info);
  return fig;
}
function delta(title, data) {
  const p = panel(title, data);
  const subtitle = node("small"), minus = node("span","橙が削除"), plus = node("span","青が追加");
  minus.className = "minus"; plus.className = "plus";
  subtitle.append(minus, "　", plus);
  p.lastChild.append(subtitle);
  return p;
}
const methods = {exchange:"偏の交換",upright:"点を縦画に変更",restore:"元の形を復元",hold:"組み立て保留"};
const parts = {left:"偏",right:"残りの部分",head:"頭の点",rest:"点以外",whole:"全体を一つに保持"};
const change = r => ["exchange","upright"].includes(r.action);
const labels = {dot:"点",vertical:"縦画",bars:"横画二本"};
function partName(tree) {
  const {part} = tree.children[0];
  return {"衤":"衣偏（衤）","礻":"示偏（礻）","示":"示偏（示）"}[part];
}
function notation(tree) {
  const {part,head} = tree.children[0];
  return part + "（" + labels[head] + "）";
}
function read(r) {
  const a = r.wanted, b = r.original;
  set("read", panel("IPAmj 明朝",r.reference, a?.label || "判別保留",a),
              panel("文選明朝・入力",drawing(r.pieces),b.label,b));
  let description = "指定した偏と頭の形が一致。";
  if (!a) description = "参照字形の偏は判別保留。";
  else if (a.tree.children[0].part !== b.tree.children[0].part)
    description = "見本は" + partName(a.tree) + "、入力は" + partName(b.tree) + "です。";
  else if (a.label !== b.label) description = partName(a.tree) + "の頭の形が違います。";
  text("meaning", description);
  const evidence = a?.rise != null && b.rise != null ?
    "枝の上がり幅は見本 " + a.rise + " px、入力 " + b.rise + " px。" : "";
  text("evidence", evidence + "見本 GID " + r.ipa + "、入力 GID " + r.gid + "。");
}
function split(r) {
  const [first, second] = r.pieces;
  const piece = (p,color) => panel(parts[p.role], drawing([glyph(p.d, color)]), p.slots.length + " 輪郭");
  const frames = [piece(first, left)];
  if (second) frames.push(piece(second, ink));
  set("split", ...frames);
  const note = {
    left:"偏と残りの部分を、閉じた輪郭のまま切り出せます。",
    head:"左右は切り離さず、独立した頭の点だけを取り出します。",
    whole:"切り離しは保留。左右をまたぐ輪郭や分離が不確かな線をそのまま残します。"
  };
  text("boundary", note[first.role]);
  text("pieces", "元の順に戻すと輪郭データは一致。" +
    (second ? "緑の部品は入力の輪郭 " + first.slots.join("、") + "（0 始まり）。": ""));
}
function write(r) {
  const built = panel("組み立て結果",drawing(r.after ? [glyph(r.after)] : r.pieces),r.built.label,r.built);
  const frames = [built];
  if (r.delta) frames.push(delta("入力との差分",r.delta));
  set("write", ...frames);
  const ok = notation(r.target) === r.built.label && r.action !== "hold";
  text("built", ok ? "再認識すると指定どおりの" + r.built.label + "です。" : "組み立てを保留し、元の形を保持。");
  const verified = {
    restore:"組み立て前と同じ輪郭・順序で復元しました。",
    upright:"変更箇所は点と縦画です。同じ輪郭上にある他の点も座標と順序を保ちます。",
    exchange:"右側の " + (r.pieces[1]?.slots.length || 0) + " 輪郭はすべて元の座標のままです。",
    hold:r.detail.reason
  };
  text("verified",verified[r.action]);
}
function exchange(r) {
  function pick(i) {
    const entry = r.options[i];
    const {score, candidates, gap_512:gap, rank} = entry.detail;
    const shape = drawing(entry.pieces.map((p,k) => glyph(p.d, k ? "#bdc9c5" : left)));
    set("sample", panel("「" + entry.source[0] + "」から抽出",shape, entry.source.slice(1).join(" ")));
    set("trial", panel(i ? "別の候補で試す" : "採用した候補", drawing([glyph(entry.pieces[0].d,left), r.pieces[1]]), "偏を緑で表示"));
    text("picked", "Noto Serif CJK の「" + entry.source[0] + "」　外枠の差が小さい順で " + rank + " / " + candidates);
    text("explain", "外枠の四辺のずれの合計は " + score + " / 4096 em。移動も拡大縮小もせず、右側との距離は " + gap +
      " px（512 ppem）です。" + (r.options.length>1 ? "下の候補で試し置きできます。上の組み立て結果は変わりません。" : ""));
    [...get("options").children].forEach((b,k) => b.setAttribute("aria-pressed",String(i === k)));
  }
  const buttons = r.options.map((p,i) => {
    const b = node("button", p.source[0] + " " + p.source[1] + (i === 0 ? "・採用" : ""));
    b.onclick = () => pick(i);
    return b;
  });
  set("options", ...buttons);
  pick(0);
}
function donation(r) {
  get("donation").hidden = !change(r);
  set("options");
  if (r.action === "exchange") exchange(r);
  if (r.action === "upright") {
    set("sample",panel("「庭」の上部",drawing([glyph(tip,left)],true), "部品の拡大"));
    set("trial",delta("頭の変化",r.delta));
    const [, , ,dot, width, dx] = r.detail.edit;
    text("picked","Noto Serif CJK の「庭」から縦画の先端を取り出します");
    text("explain","入力の点と横画の位置、下の縦画の太さから配置を決めます。庭 JP cid16981 の先端を使い、点の輪郭 " +
      dot + " を除き、横画に縦画をつなぎます。幅 " + width + "、横補正 " + dx + "（1 em を 1000 として換算）。");
  }
}
function comparison(r) {
  get("comparison").hidden = !meta.actual.sha256;
  set("additional");
  if (!meta.actual.sha256) return;
  get("comparison").classList.toggle("highlight", Boolean(r.actual));
  if (!r.actual) {
    text("compare","輪郭・縦横の寸法・160 ppem の描画が、同じ MJ 番号の実物と一致します。");
  } else {
    let note = "組み立て結果と実物に差があります。";
    if (r.final?.label === r.built.label) note += "今回読み取った偏と頭の形は一致します。";
    text("compare",note + "右の差分は、組み立て結果に対して実物で変わった箇所です。");
    set("additional",panel("校正用フォント",r.actual,r.final?.label || "判別保留"),delta("結果からの変更",r.extra));
  }
}
function show(r) {
  text("key",r.id);
  text("sequence",r.sequence);
  const brief = s => "⿰ " + s.tree.children[0].part + "〔" + labels[s.tree.children[0].head] + "〕 ?";
  text("operation",methods[r.action] + "　" + brief(r.original) + (change(r) ? " → " + brief(r.built) : ""));
  document.title = r.id + "　文選明朝　部品の組み立て";
  get("inspect").hidden = !links.site;
  if (links.site) get("inspect").href = links.site + "#scope=admin&q=" + encodeURIComponent(r.id);
  read(r); split(r); write(r); donation(r); comparison(r);
  const clean = r.pieces.map(({role,slots,part}) => ({role,slots,part}));
  text("json", JSON.stringify({id:r.id, input:r.original.tree, reference:r.wanted?.tree,
    target:r.target, pieces:clean, action:r.action, detail:r.detail, output:r.built.tree},null,2));
}
const filters = [
  ["all","全て",() => true],
  ["changes","変更",change],
  ...Object.entries(methods).map(([method,name]) => [method, name, r => r.action === method]),
  ["head","点のみ分離",r => r.pieces[0].role === "head"],
  ["whole","全体を保持",r => r.pieces[0].role === "whole"],
  ["more","校正用との差分あり",r => Boolean(r.actual)]
];
for (const [key,name,predicate] of filters) {
  const n = rows.filter(predicate).length;
  if (n) get("filter").add(new Option(name + "　" + n + " 字形",key));
}
const order = r => ["exchange","hold","upright","restore"].indexOf(r.action);
rows.sort((a,b) => order(a)-order(b));
let index = 0, current = [];
function step(i) {
  const n = current.length;
  get("empty").hidden = n !== 0;
  get("study").hidden = !n;
  get("next").disabled = get("back").disabled = n < 2;
  if (!n) { text("position","0 / 0"); return; }
  index = (i+n)%n;
  text("position",(index+1) + " / " + n);
  const r = current[index];
  show(r);
  try { history.replaceState(null,"","#"+r.id); } catch {}
}
function filter(id) {
  const match = filters.find(f => f[0] === get("filter").value)[2];
  const query = get("query").value.trim().toUpperCase();
  current = rows.filter(r => match(r) && (r.id.includes(query) || r.input === query ||
    r.sequence.includes(query) || r.built.label.includes(query)));
  step(Math.max(0,current.findIndex(r => r.id === id)));
}
function reset() {
  get("filter").value = "all";
  get("query").value = "";
  filter(location.hash.slice(1));
}
get("filter").onchange = () => filter();
get("query").oninput = () => filter();
get("reset").onclick = reset;
get("next").onclick = () => step(index + 1);
get("back").onclick = () => step(index - 1);
get("lines").onchange = () => document.body.classList.toggle("guided",get("lines").checked);
window.addEventListener("hashchange", () => {
  if (location.hash !== "#about") reset();
});
document.addEventListener("keydown",e => {
  if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || /INPUT|SELECT|TEXTAREA/.test(e.target.tagName)) return;
  if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
    e.preventDefault();
    step(index + (e.key === "ArrowRight" ? 1 : -1));
  }
});
text("intro",rows.length + " 字形　／　変更 " + rows.filter(change).length + " 字形\nNoto Serif CJK から分離した偏 " + meta.split + " 例");
text("digest",["入力 " + meta.source, "部品 " + meta.donors, meta.actual.sha256 && "校正用 " + meta.actual.sha256].filter(Boolean).join("\n"));
for (const [id,file] of [["ttf","BunsenComponentStudy-Regular.ttf"],["table","proof.tsv"],["plan","proposed-parts.tsv"]]) {
  get(id).href = links.proof + "/" + file;
}
reset();
})();
