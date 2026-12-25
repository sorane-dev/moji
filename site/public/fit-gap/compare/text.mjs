// Place complete masks on an integer, full-width grid. Do not resample
// small text from a larger strike, or use an installed fallback font.
import {pair, names, compact} from "./study.mjs";

const before = "戸籍の氏名「";
const after = "」と住民票を照合する。";
const chars = [...before,...after];
const prepared = new Map();
let position;
let ticket = 0;

function page(study, slot) {
  if (!position) {
    const ids = new Map(chars.map(c=>[c.codePointAt(0).toString(16).toUpperCase(),c]));
    position = new Map();
    for (const row of study.rows) {
      if (!row[0] && row[1] && row[2]) {
        for (const key of row[4]) if (ids.has(key)) position.set(ids.get(key),row);
      }
    }
  }
  if (!prepared.has(slot)) {
    const next=Promise.all(chars.map(c=>study.glyph(position.get(c),[slot])));
    prepared.set(slot,next.catch(e=>{ prepared.delete(slot); throw e; }));
  }
  return prepared.get(slot);
}

function line(slot, letters, target, px, w) {
  const size=px;
  const cells=letters.map(get=>get(slot,w,px));
  cells.splice(before.length,0,target);
  const canvas=document.createElement("canvas");
  const pad=Math.ceil(size/6);
  canvas.width=cells.length*size+2*pad;
  canvas.height=size+2*pad;
  const density=window.devicePixelRatio||1;
  canvas.style.width=canvas.width/density+"px";
  canvas.style.height=canvas.height/density+"px";
  const ctx=canvas.getContext("2d");
  const img=ctx.createImageData(canvas.width,canvas.height);
  const pixels=img.data;
  pixels.fill(255);
  for (const [i,m] of cells.entries()) {
    const dx=pad+size*i+m.x,dy=pad+m.y;
    for(let y=0;y<m.h;y++) for(let x=0;x<m.w;x++) {
      const u=dx+x, v=dy+y;
      if (u<0 || v<0 || u>=canvas.width || v>=canvas.height) continue;
      const k=4*(u+v*canvas.width);
      const tone=Math.min(pixels[k],255-m.data[x+y*m.w]);
      pixels[k]=pixels[k+1]=pixels[k+2]=tone;
    }
  }
  ctx.putImageData(img,0,0);
  return canvas;
}

export async function showText(study,row,draw,{px,w,version}) {
  const key=++ticket;
  const panel=document.getElementById("runningText");
  const size=px===128 ? 24 : px;
  const slots=pair(row,version);
  const labels=slots.map((s,i)=>(i?"B　":"A　")+(!compact && row[0] && i===0 ? "現行" : names[s]));
  const output=document.getElementById("textRows");
  const note=document.getElementById("textSize");
  panel.hidden=false;
  panel.setAttribute("aria-busy","true");
  note.textContent="本文を読み込んでいます…";
  try {
    const lines=await Promise.all(slots.map(s=>page(study,s)));
    if (key!==ticket) return;
    const body=document.createDocumentFragment();
    for (const [i,s] of slots.entries()) {
      const label=document.createElement("span");
      label.textContent=labels[i];
      const current=draw(s,w,size);
      const content=current ? line(s,lines[i],current,size,w) : document.createTextNode("対応なし");
      body.append(label,content);
    }
    output.replaceChildren(body);
    note.textContent="本文の見え方　"+size+"実ピクセル・wght "+w+"　等幅、差分色なし";
  } catch(e) {
    if (key!==ticket) return;
    output.replaceChildren();
    note.textContent="本文を描画できません。"+e.message;
    console.error(e);
  } finally {
    if (key===ticket) panel.setAttribute("aria-busy","false");
  }
}
