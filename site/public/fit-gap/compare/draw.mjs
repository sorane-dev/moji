import {ink, overlap} from "./raster.mjs";
import {pair, label, names, counters, compact} from "./study.mjs";

export const ticks = [300,400,500,600,700];
export const $ = id => document.getElementById(id);
export const score = x => x == null ? "—" : x.toFixed(4);
export const el = (tag, text, css) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (css) node.className = css;
  return node;
};

function bounds(masks, px) {
  let lo=0, hi=px;
  for (const m of masks) if (m) {
    lo = Math.min(lo,m.x,m.y);
    hi = Math.max(hi,m.x+m.w,m.y+m.h);
  }
  const pad = Math.ceil(px/16);
  return {start:lo-pad, side:hi-lo+2*pad};
}

function paint(primary, baseline, box) {
  const canvas = el("canvas");
  const {start, side} = box;
  canvas.width = canvas.height = side;
  if (primary.px<=32) canvas.classList.add("low");
  const ctx = canvas.getContext("2d");
  const img = ctx.createImageData(side,side);
  function at(m,x,y) {
    if (x<m.x || y<m.y || x>=m.x+m.w || y>=m.y+m.h) return 0;
    return m.data[(y-m.y)*m.w+x-m.x];
  }
  for (let y=start,k=0; y<start+side; y++) for (let x=start; x<start+side; x++) {
    const a=at(primary,x,y), b=baseline ? at(baseline,x,y) : a;
    const common=Math.min(a,b), paper=255-Math.max(a,b), red=a-common, blue=b-common;
    img.data[k++] = paper + (20*common+226*red)/255;
    img.data[k++] = paper + (38*common+75*red+134*blue)/255;
    img.data[k++] = paper + (44*common+44*red+186*blue)/255;
    img.data[k++] = 255;
  }
  ctx.putImageData(img,0,0);
  return canvas;
}

const plus = v => v>0 ? "+"+v : String(v);
const percent = m => (100*ink(m)/(255*m.px*m.px)).toFixed(2)+"%";
function card(title, sub, m, baseline, tint, box) {
  const figure = el("section",null,"card");
  const header = el("h3");
  header.append(el("b",title),el("small",sub));
  const btn = el("button",null,"image");
  btn.setAttribute("aria-label",title+"を拡大");
  const stats = el("dl",null,"stats");
  if (m) {
    const canvas = paint(m,tint ? baseline : null,box);
    btn.append(canvas);
    btn.onclick = () => {
      $("largeName").textContent = $("id").textContent+"　"+title+"　"+sub;
      const display = $("large").querySelector("canvas");
      display.className = canvas.className;
      display.width = canvas.width;
      display.height = canvas.height;
      display.getContext("2d").drawImage(canvas,0,0);
      $("large").showModal();
    };
  } else {
    btn.disabled = true;
    btn.textContent = "対応なし";
  }
  const scoreText = score(overlap(m,baseline));
  const count = m && baseline ? counters(m)-counters(baseline) : 0;
  const holes = m ? counters(m)+(count ? " ("+plus(count)+")" : "") : "—";
  for (const [key,v] of [["IoU",scoreText],["黒み",m ? percent(m) : "—"],["内白",holes]]) {
    stats.append(el("dt",key),el("dd",v));
  }
  figure.append(header,btn,stats);
  return figure;
}

export function render(draw,row,{px,w,version,mode,overlay},change) {
  const [a,b] = pair(row, version);
  const raw = draw(0,w,px);
  const left = draw(a,w,px), right = draw(b,w,px);
  const fixed = mode==="own";
  const direct = mode==="pair";
  const refA = fixed ? draw(a,400,px) : raw;
  const refB = fixed ? draw(b,400,px) : raw;
  const samples = [a,b].map(f => ticks.map(weight=>draw(f,weight,px)));
  const box = bounds([left,right,raw,refA,refB,...samples.flat()],px);
  const info = f => (compact ? ["原字","ヒントなし","v0.10.0","ヒント有効"][f] : f===3 ? "v0.9.0" : f===2 ? "KAGE由来" : "v0.10.0")+" · "+w;
  const A = "A　"+ label(row,a), B = "B　"+label(row,b);
  if (direct) {
    $("cards").replaceChildren(
      card(A,info(a),left,null,false,box),
      card(B,info(b),right,null,false,box),
      card("A と B の差","A 基準 · "+w,left && right ? right : null,left,true,box));
  } else {
    $("cards").replaceChildren(
      card(label(row,0),fixed ? "参考 · 原字" : "基準 · 固定",raw,null,false,box),
      card(A,info(a),left,refA,overlay,box),
      card(B,info(b),right,refB,overlay,box));
  }
  $("negative").textContent = direct ? "A 側" : fixed ? "各書体の400側" : "原字側";
  $("positive").textContent = direct ? "B 側" : "選択ウェイト側";
  $("legend").hidden = !direct && !overlay;
  $("overlay").parentElement.hidden = direct;
  const note = direct ? "同じウェイトで比較。右の黒み・内白はBの値で、差はBからAを引いた値です。"
    : fixed ? "各書体の400を基準に、太さによる変化を測ります。"
    : "原字の太さは固定です。400以外の差には、意図した太さの変化も含まれます。";
  $("explanation").textContent = (compact ? ([a,b].includes(3) ? "画面版だけ原版のヒント命令を使います。" : "両版ともヒントなしです。") :
    row[0] ? "現行のGJは両版で同じ字形です。" : "")+note;
  const strip = [];
  for (const [index,f] of [a,b].entries()) {
    strip.push(el("span",(index?"B　":"A　")+(!compact && row[0] && !index ? "現行" : names[f])));
    for (const [i,m] of samples[index].entries()) {
      const btn = el("button");
      if (m) btn.append(paint(m,null,box));
      else btn.disabled = true;
      btn.append(String(ticks[i]));
      btn.setAttribute("aria-pressed",ticks[i]===w);
      btn.setAttribute("aria-label",label(row,f)+"を"+ticks[i]+"で表示");
      btn.onclick = () => change(ticks[i]);
      strip.push(btn);
    }
  }
  $("samples").replaceChildren(...strip);
  $("drawing").setAttribute("aria-busy","false");
  $("loading").textContent = "";
}
