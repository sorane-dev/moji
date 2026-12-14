"use strict";
const $ = id => document.getElementById(id);
const all = selector => Array.from(document.querySelectorAll(selector));
const put = (id, value) => { $(id).textContent = value; };
const profiles = JSON.parse($("profiles").textContent);
const versions = JSON.parse($("ids").textContent);
const names = {
  NotoSerifCJK: "Noto Serif CJK JP", NotoSansCJK: "Noto Sans CJK JP",
  ZenKakuGothicNew: "Zen 角ゴシック New", ZenOldMincho: "Zen オールド明朝",
  ShipporiMincho: "しっぽり明朝", MPLUS1p: "M PLUS 1p",
  BIZUDGothic: "BIZ UDゴシック", BIZUDMincho: "BIZ UD明朝"
};
const weights = {Light: "Light　細", Regular: "Regular　標準", Medium: "Medium　中", SemiBold: "SemiBold　中太", Bold: "Bold　太"};
const pressureIds = ["entry","middle","exit"];
const defaults = ["horizontal","vertical","aperture","terminals","size"];
const starter = () => ({horizontal:1, vertical:1, aperture:0, terminals:1, size:1, seed:0, protect:true, overrides:[], pressure:[], offsets:[], examples:[]});
const styles = ["NotoSansCJK-Regular", "NotoSerifCJK-Regular"];
let face = styles[1], controls = starter(), mode = "lr", source = "", selection = -1;
let balance = 0, compare = false, vertical = false, active = null, ready = false;
let generation = 0, renderTimer, proofTimer, cached = null, warning = -1, localId = 0;
const custom = new Map(), preferences=new Map();
const pending = new Map();
let serial = 0, worker;

function status(message, busy = false) {
  put("status", message);
  $("status").classList.toggle("busy",busy);
}
function error(message) {
  $("error").hidden = !message;
  put("error",message);
}
function rpc(method, ...args) {
  const id = serial++;
  return new Promise((resolve,reject) => {
    pending.set(id,{resolve,reject});
    worker.postMessage({id,method,args});
  });
}
function startWorker() {
  const url = URL.createObjectURL(new Blob([$("worker").textContent],{type:"text/javascript"}));
  worker = new Worker(url);
  worker.onmessage = ({data}) => {
    const p = pending.get(data.id);
    pending.delete(data.id);
    if (data.error) p.reject(new Error(data.error));
    else p.resolve(data.result);
  };
  worker.onerror = e => {
    const problem = new Error(e.message || "計算処理を開始できません");
    for (const p of pending.values()) p.reject(problem);
    pending.clear();
  };
  const loading = rpc("init",JSON.parse($("assets").textContent));
  $("assets").remove();
  return loading.finally(() => URL.revokeObjectURL(url));
}
function svg(tag, attrs={}) {
  const el = document.createElementNS("http://www.w3.org/2000/svg",tag);
  for (const [name,value] of Object.entries(attrs)) el.setAttribute(name,value);
  return el;
}
const pressed = (el,value) => el.setAttribute("aria-pressed",String(value));
function options(el, pairs, selected) {
  el.replaceChildren(...pairs.map(([value,label])=>new Option(label,value,false,value === selected)));
}
function profile() { return custom.get(face)?.profile || profiles[face]; }
function showStyle() {
  const p = profile();
  $("actual-wrap").hidden=!custom.get(face)?.file;
  const family = custom.has(face) ? face : face.split("-")[0];
  const families = Object.entries(names).filter(([name]) => profiles[name+"-Regular"].mincho === p.mincho);
  for (const [id, local] of custom) {
    if (local.profile.mincho === p.mincho) families.push([id,local.name]);
  }
  options($("family"), families, family);
  if (custom.has(face)) {
    options($("weight"),[[face,"採寸した書体"]],face);
  } else {
    const list = Object.entries(weights).map(([w,label])=>[family+"-"+w,label]).filter(([id])=>profiles[id]);
    options($("weight"),list,face);
  }
  $("weight").disabled = custom.has(face);
  $("class").value = String(p.mincho);
  for (const button of all("[data-mincho]")) pressed(button,button.dataset.mincho === String(p.mincho));
  for (const [id,width,text] of [["nominal-h",p.horizontal,"横画"],["nominal-v",p.vertical,"縦画"]]) {
    put(id,text+" "+width.toFixed(1));
    $(id).style.setProperty("--stroke",Math.max(1,width*.31)+"px");
  }
  put("term-label",p.mincho?"うろこ・はね":"はね");
  styles[Number(p.mincho)] = face;
}
function setStyle(id) {
  preferences.set(face,controls.examples??[]);
  if (id!==face) delete controls.fitting;
  face = id;
  controls.examples=preferences.get(face)??[];
  showStyle();
  schedule(0);
}
function addProfile(p,name,file=null,index=0) {
  const id = "local"+(++localId);
  custom.set(id,{profile:p,name,file,index});
  return id;
}
function showSources() {
  const single = mode === "single";
  const raw = mode === "raw";
  for (const button of all("[data-mode]")) pressed(button,button.dataset.mode === mode);
  $("parts").hidden = raw;
  $("raw").hidden = !raw;
  $("swap").hidden = $("second-wrap").hidden = single;
  $("balance-wrap").hidden = raw || single;
  put("first-label",single?"漢字":mode === "lr"?"左":"上");
  put("second-label",mode === "lr"?"右":"下");
  for (const input of [$("first"), $("second")]) {
    const count=Array.from(input.value).length;
    input.classList.toggle("compound",count>1);
    input.title=count>1?input.value:"";
  }
  for (const b of all("[data-example]")) b.classList.toggle("chosen",b.dataset.example === query().text);
}
function query() {
  const a = $("first").value.trim(), b = $("second").value.trim();
  let text = a, kind = "char";
  if (mode === "raw") { kind = "kage"; text = source; }
  else if (mode === "lr" || mode === "tb") { kind = "parts"; text = (mode === "lr"?"⿰":"⿱")+a+b; }
  return {kind,text,profile:profile(),controls,balance};
}
function setSource(text) {
  const chars = Array.from(text);
  if (chars.length >= 3 && "⿰⿱".includes(chars[0])) {
    let remaining=1, split=1;
    while (remaining>0 && split<chars.length) {
      remaining+="⿰⿱".includes(chars[split])?1:-1;
      ++split;
    }
    mode = chars[0]==="⿰" ? "lr" : "tb";
    $("first").value = chars.slice(1,split).join("");
    $("second").value = chars.slice(split).join("");
  } else {
    mode = "single"; $("first").value = text;
  }
}
function changedSource() {
  controls.overrides = []; controls.pressure=[]; controls.offsets=[]; delete controls.fitting;
  balance = 0; selection = -1;
  showSources(); showSliders(); schedule(15);
}
function valueOf(id) {
  if (id==="balance") return balance;
  if (pressureIds.includes(id)) return controls.pressure?.[selection]?.[pressureIds.indexOf(id)]??1;
  if (id==="thickness") return controls.overrides[selection] ?? 1;
  return controls[id];
}
function showSlider(id) {
  const input = $(id), value = Math.round(valueOf(id)*100);
  input.value = value;
  input.style.setProperty("--fill",((value - input.min) / (input.max-input.min)*100)+"%");
  const output = input.parentNode.querySelector("output");
  output.classList.toggle("edited", value !== Number(input.defaultValue));
  if (id === "aperture" || id === "balance") output.textContent = value===0?"標準":(value>0?"+":"")+value;
  else output.textContent = value+"%";
  if (id === "thickness" && selection<0) output.textContent = "—";
}
function showSliders() {
  [...defaults,"balance","thickness"].forEach(showSlider);
  $("protect").checked = controls.protect;
}
function schedule(delay = 45) {
  clearTimeout(renderTimer); clearTimeout(proofTimer);
  const ticket = ++generation;
  $("size-proof").disabled=true; $("fit-line").disabled=true;
  $("export").disabled = true; $("teach").disabled=true;
  $("paper").setAttribute("aria-busy","true");
  $("edit-source").disabled = active===null && !ready;
  if (!ready) return;
  status("作字中",true);
  renderTimer = setTimeout(async () => {
    const q = JSON.stringify(query());
    try {
      const [char,p] = await rpc("draw",q);
      if (ticket!==generation) return;
      commit(char,p,q);
    } catch(e) {
      if (ticket!==generation) return;
      $("loading").hidden = true;
      status("要確認",true);
      error(e.message+(active?"。直前に作字できた結果を表示しています。":""));
    }
  },delay);
}
function commit(char,p,q) {
  if (q!==sizeUndo?.key) sizeUndo=null;
  active = {char,p,q};
  error(""); status("端末内で生成");
  $("paper").setAttribute("aria-busy","false");
  $("size-proof").disabled=false;
  $("clear-fit").hidden=!p.controls.fitting;
  $("fit-line").hidden=Boolean(p.controls.fitting);
  $("export").disabled = false;
  $("edit-source").disabled = false;
  $("loading").hidden = true;
  if (selection>=p.strokes.length) selection=-1;
  warning=-1;
  updateStroke();
  drawPaper(); measures();
  contextLine();
}
const f = n => n.toFixed(1);
const cp = c => "U+"+c.codePointAt(0).toString(16).padStart(4,"0").toUpperCase();
function measures() {
  const {char,p} = active, m=p.measured;
  put("codepoint",cp(char));
  put("key",p.source==="custom"?"入力した骨格":p.clearance!=null?"合成字・最小の空き "+p.clearance:p.source);
  put("number",p.controls.seed?"別案 "+p.controls.seed:"初案");
  $("original").hidden = !p.controls.seed;
  put("ink",f(m.ink)+"%");
  put("center",m.center.map(f).join(", "));
  put("span",m.span.map(Math.round).join(" × "));
  put("gap",m.gap.map(v=> v>0?f(v):"—").join(" / "));
  for (const id of ["ink","center","span","gap"]) {
    const fmt = value => Array.isArray(value)?value.map(f).join(", "):f(value)+"%";
    $(id).title = "標準 "+fmt(p.standard[id])+"　モデルの目標 "+fmt(p.plan.target[id]);
  }
  const audit=$("audit"), parts=[];
  parts.push("墨の塊 "+p.topology[0]+"　閉じた白 "+p.topology[1]);
  if (p.controls.fitting) parts.push((p.controls.fitting.vertical?"縦組":"横組")+"の字間を調整");
  if (p.plan.fit<.999) parts.push("枠内に "+(100*p.plan.fit).toFixed(1)+"% 縮小");
  if (p.plan.applied_offsets.some((pair,i)=>pair.some((v,j)=>Math.abs(v-p.controls.offsets[i][j])>.01))) parts.push("枠内で移動を制限");
  if (p.clearance!=null && p.clearance<4) parts.push("部品間の空きを要確認");
  const box=document.createElement("span");
  box.textContent=parts.join("　");
  audit.replaceChildren(box);
  if (p.contact_risks.length) {
    const next = document.createElement("button");
    next.textContent="接触を確認　"+p.contact_risks.length+"組 →";
    next.onclick = () => {
      warning=(warning+1)%p.contact_risks.length;
      const pair=p.contact_risks[warning];
      next.textContent="第"+(pair[0]+1)+"・"+(pair[1]+1)+"画　"+(warning+1)+"/"+p.contact_risks.length+" →";
      selection=pair[0]; updateStroke(); drawPaper();
    };
    audit.append(next);
  }
}
function strokeName(s,i) {
  const kinds={Straight:"直線",Curve:"曲線",Bend:"折れ",Otsu:"乙線",Cubic:"複曲線",VertCurve:"縦払い"};
  const a=s.points[0], b=s.points.at(-1);
  let label=kinds[s.kind] || "曲線";
  if (s.kind==="Straight") {
    if (Math.abs(a.y-b.y)<1) label="横画";
    else if (Math.abs(a.x-b.x)<1) label="縦画";
  }
  const tail={4:"はね",5:"はね",7:"払い",8:"点",13:"左下角",23:"右下角",24:"右下角"}[s.tail%100];
  return "第"+(i+1)+"画　"+label+(tail?"・"+tail:"");
}
const positionOf = i => controls.offsets?.[i] || [0,0];
const clampOffset = n => Math.max(-16,Math.min(16,Math.round(n*2)/2));
function showPosition(x,y) {
  $("offset-x").value=x;
  $("offset-y").value=y;
  $("center-stroke").disabled=!(x||y);
}
function moveStroke(pair) {
  if (!active || selection<0 || !pair.every(Number.isFinite)) return;
  if (!controls.offsets?.length) controls.offsets=active.p.strokes.map(()=>[0,0]);
  controls.offsets[selection]=pair.map(clampOffset);
  showPosition(...positionOf(selection));
  schedule(0);
}
function positionEvents() {
  const sheet=$("draft");
  let drag=null, dragged=false;
  $("center-stroke").onclick=()=>moveStroke([0,0]);
  for (const id of ["offset-x","offset-y"]) $(id).onchange=()=>{
    moveStroke([Number($("offset-x").value),Number($("offset-y").value)]);
  };
  sheet.onkeydown=e=>{
    if (e.key==="Escape") return choose(-1);
    const dir={ArrowUp:[0,-1],ArrowDown:[0,1],ArrowLeft:[-1,0],ArrowRight:[1,0]}[e.key];
    if (selection<0 || !dir) return;
    e.preventDefault();
    moveStroke(positionOf(selection).map((n,i)=>n+(e.shiftKey?4:1)*dir[i]));
  };
  sheet.onpointerdown=e=>{
    if(!e.isPrimary || e.button!==0) return;
    dragged=false;
    const i=Number(e.target.dataset.index);
    if (!Number.isInteger(i) || !active || $("export").disabled) return;
    if (e.pointerType==="touch" && selection!==i) return;
    const scale=sheet.getScreenCTM()?.a;
    if (!scale) return;
    drag={i, ticket:generation, id:e.pointerId, x:e.clientX, y:e.clientY,
          scale, origin:positionOf(i)};
  };
  sheet.onpointermove=e=>{
    if (!drag || drag.id!==e.pointerId) return;
    if (drag.ticket!==generation || !e.buttons) {drag=null; return;}
    const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
    if (!dragged) {
      if (Math.hypot(dx,dy)<3) return;
      dragged=true;
      sheet.setPointerCapture(e.pointerId);
      choose(drag.i);
    }
    const [x,y]=drag.origin;
    drag.final=[clampOffset(x+dx/drag.scale),clampOffset(y+dy/drag.scale)];
    showPosition(...drag.final);
    const deltas=drag.final.map((n,k)=>n-drag.origin[k]);
    for (const path of all('#draft [data-index="'+drag.i+'"]')) path.setAttribute("transform","translate("+deltas.join(" ")+")");
  };
  const end=e=>{
    if (!drag || drag.id!==e.pointerId) return;
    const previous=drag;
    drag=null;
    if (!previous.final || previous.ticket!==generation) return;
    if (e.type==="pointerup") moveStroke(previous.final);
    else choose(previous.i);
  };
  sheet.onpointerup=sheet.onpointercancel=sheet.onlostpointercapture=end;
  sheet.onpointerleave=e=>{if (!dragged) end(e);};
  sheet.onclick=e=>{
    if (dragged) {dragged=false; return;}
    const id=e.target.dataset.index;
    const value=id===undefined?-1:Number(id);
    choose(selection===value?-1:value);
  };
}
function updateStroke() {
  const {p}=active;
  put("count", p.strokes.length+"画");
  const edited=i=> (controls.overrides[i]??1)!==1 || controls.pressure?.[i]?.some(x=>x!==1) || positionOf(i).some(n=>n!==0);
  const values=[["-1","文字上の画を選択"],...p.strokes.map((s,i)=>[String(i),strokeName(s,i)+(edited(i)?"  *":"")])];
  options($("stroke"),values,String(selection));
  $("thickness").disabled = selection<0;
  $("nudge").hidden=selection<0;
  showPosition(...positionOf(selection));
  const ratios=p.plan.pressure[selection];
  $("pressure").hidden=!ratios;
  if (ratios) {
    pressureIds.forEach(showSlider);
    const points=ratios.map((v,i)=>[12+52*i,35-16*v]);
    const graph=$("pressure-graph");
    graph.replaceChildren(svg("path",{d:"M4 19h120",stroke:"#b9bcb5","stroke-dasharray":"2 2"}),
      svg("polyline",{points:points.map(x=>x.join(",")).join(" "),stroke:"#b53621","stroke-width":1.7,fill:"none"}));
    for (const [cx,cy] of points) graph.append(svg("circle",{cx,cy,r:2.7,fill:"#b53621"}));
    const title=svg("title"); title.textContent="補正倍率　"+ratios.map(v=>v.toFixed(2)).join(" / "); graph.append(title);
  }
  $("clear").hidden = selection<0;
  const changed=selection>=0 && (valueOf("thickness")!==1 || pressureIds.some(id=>valueOf(id)!==1));
  $("teach").hidden= !changed;
  $("teach").disabled=$("export").disabled;
  const count=controls.examples?.length||0;
  $("preference").hidden=!count;
  put("learned","手本に反映中　"+count+" / 16 件");
  showSlider("thickness");
  if (selection<0) return put("nib","画を選んでドラッグで移動できます");
  const s=p.strokes[selection], r=p.plan.relief[selection];
  const edit=p.plan.adaptations?.[selection];
  const learned=edit?.some(x=>Math.abs(x-1)>.003);
  put("nib",learned?"似た画から反映　"+Math.round(edit[0]*100)+"%":"始筆 "+s.head+"　終筆 "+s.tail+(r<.995?"　自動補正 "+Math.round(r*100)+"%":""));
}
function choose(i) {
  if (!active) return;
  selection=i; warning=-1;
  updateStroke(); drawPaper();
}
function guides(canvas) {
  const group=svg("g",{fill:"none",stroke:"currentColor","stroke-width":".34","pointer-events":"none"});
  group.append(svg("path",{d:"M0 0H200V200H0Z",opacity:".23"}));
  group.append(svg("path",{d:"M100 0V200M0 100H200M10 10H190V190H10Z","stroke-dasharray":"1.6 1.8",opacity:".2"}));
  for (const x of [0,200]) for (const y of [0,200]) {
    group.append(svg("path",{d:"M"+(x-2.4)+" "+y+"h4.8M"+x+" "+(y-2.4)+"v4.8",opacity:".7"}));
  }
  canvas.append(group);
}
function drawPaper() {
  if (!active) return;
  const {p}=active, canvas=$("draft"), base=$("prior");
  $("prior-plate").hidden=$("new-label").hidden=!compare;
  canvas.replaceChildren(); base.replaceChildren();
  if ($("grid").checked) { guides(canvas); guides(base); }
  if (compare) base.append(svg("path",{d:p.baseline}));
  $("mini").replaceChildren(svg("path",{d:p.paths.join("")}));
  const selected = new Set(warning>=0 ? p.contact_risks[warning] : [selection]);
  p.paths.forEach((d,i) => {
    const path=svg("path",{d,"data-index":i});
    if (selected.has(i)) path.classList.add("selected-path");
    const title=svg("title");
    title.textContent=strokeName(p.strokes[i],i); path.append(title);
    canvas.append(path);
  });
  const skeleton=$("bones").checked;
  p.skeleton.forEach((d,i)=>{
    const path=svg("path",{d,fill:"none",stroke:skeleton?"#e87550":"transparent","stroke-width":skeleton?"1.05":"5","pointer-events":"stroke","data-index":i});
    if (selection===i) path.classList.add("handle");
    if (skeleton && selected.has(i)) path.setAttribute("stroke","#ffd9a1");
    canvas.append(path);
  });
}

function lineText() {
  const text = $("line").value.trim().replace(/\s/gu,"");
  if (!text.includes("□")) throw new Error("試作を置く場所に □ を入れてください。");
  if (Array.from(text).length>32) throw new Error("組み見本は32字までです。");
  return text;
}
function realContext() {
  return $("actual").checked && Boolean(custom.get(face)?.file);
}
// The closest quarter of the scan lines through a character pair.
// Fullwidth advance stays fixed. A blank scan line is capped at half an em.
function edgeProfiles(items) {
  const canvas=document.createElement("canvas");
  canvas.width=canvas.height=200;
  const ctx=canvas.getContext("2d",{willReadFrequently:true});
  const memo=new Map();
  return items.map(({d})=>{
    if (memo.has(d)) return memo.get(d);
    ctx.clearRect(0,0,200,200);
    ctx.fill(new Path2D(d));
    const data=ctx.getImageData(0,0,200,200).data;
    const start=new Uint8Array(200).fill(100), end=start.slice();
    for (let i=0;i<200;++i) {
      const offset=vertical?4*i+3:800*i+3, stride=vertical?800:4;
      for (let j=0;j<100;++j) {
        if (data[offset+stride*j]>=128) {start[i]=j;break;}
      }
      for (let j=0;j<100;++j) {
        if (data[offset+stride*(199-j)]>=128) {end[i]=j;break;}
      }
    }
    const edges={start,end};
    memo.set(d,edges);
    return edges;
  });
}
function seam(a,b) {
  const rows=a.end.map((n,i)=>Math.min(100,n+b.start[i]));
  return rows.sort().slice(0,50).reduce((s,n)=>s+n,0)/50;
}
function showInk(items) {
  const box=$("ink-strip");
  box.replaceChildren();
  $("ink-row").hidden=!$("show-ink").checked;
  if ($("ink-row").hidden) return;
  const edges=edgeProfiles(items);
  let total=0;
  for(const [i,{c,ink,slot}] of items.entries()) {
    const column=document.createElement("div");
    column.className=slot?"current":"";
    const bar=document.createElement("i");
    bar.style.height=(ink*.85)+"px";
    const letter=document.createElement("span");
    letter.textContent=c;
    const value=document.createElement("small");
    value.textContent=ink.toFixed(1)+"%";
    column.append(bar,letter,value);
    if (i>0) {
      const gap=document.createElement("small");
      gap.className="pair-gap";
      const width=seam(edges[i-1],edges[i]);
      gap.title=items[i-1].c+" と "+c+" の間の白　"+width.toFixed(1);
      gap.textContent=width===100?"100+":width.toFixed(1);
      gap.setAttribute("aria-label",gap.title);
      column.append(gap);
    }
    box.append(column);
    total+=ink;
  }
  put("ink-label","行の平均 "+(total/items.length).toFixed(1)+"%　朱色は試作。"+(items.length>1?
    "下段は"+(vertical?"上下":"左右")+"の字間の白（全角200）。狭い側の4分の1を平均し、各測線は半角を上限にしています。":""));
}
let fitContext=null, fitChange=null;
function arrangeFit(items) {
  const i=items.findIndex(v=>v.slot);
  const applied=controls.fitting;
  fitContext=null;
  if (applied) {
    put("fit-hint",(applied.vertical?"縦":"横")+"組で調整済み。組方向や文を変えても、この字の調整は固定です。");
  } else if (i>0 && i<items.length-1 && items.filter(v=>v.slot).length===1) {
    fitContext=items.slice(i-1,i+2);
    put("fit-hint","組み見本の "+(vertical?"上下":"左右")+"各一字から、試作の余白を調整します。");
  } else {
    put("fit-hint","前後に一字ずつ置き、試作を一か所だけ入れてください。");
  }
  $("fit-line").disabled=!fitContext;
}
function fitStrip(title,items,middle,measure,ink) {
  const row=document.createElement("figure");
  const caption=document.createElement("figcaption");
  caption.textContent=title;
  const picture=svg("svg",{role:"img","aria-label":title+"　"+items.map(v=>v.c).join(""),viewBox:vertical?"0 0 200 600":"0 0 600 200"});
  items.forEach((item,k)=>{
    const path=svg("path",{d:k===1?middle:item.d,
      transform:"translate("+(vertical?0:k*200)+" "+(vertical?k*200:0)+")"});
    picture.append(path);
  });
  const labels=document.createElement("dl");
  for(const [i,term] of (vertical?["上の白","下の白","黒み"]:["左の白","右の白","黒み"]).entries()){
    const dt=document.createElement("dt"), dd=document.createElement("dd");
    dt.textContent=term;
    dd.textContent=i===2?ink.toFixed(1)+"%":measure[i].toFixed(1);
    labels.append(dt,dd);
  }
  row.append(caption,picture,labels);
  $("fit-pair").append(row);
}
function fitEvents() {
  const dialog=$("fit-dialog");
  $("fit-details").ontoggle=e=>{
    if (e.target.open) e.target.scrollIntoView({block:"nearest"});
  };
  $("fit-line").onclick=async()=>{
    if (!fitContext||!active) return;
    const items=fitContext, original=active;
    fitChange=null;
    $("apply-fit").hidden=true;
    $("fit-details").open=false;
    $("fit-details").hidden=true;
    $("fit-pair").replaceChildren();
    $("fit-pair").classList.toggle("vertical",vertical);
    put("fit-message","字間を測っています…");
    modal("fit-dialog");
    try {
      const [first,last]=edgeProfiles([items[0],items[2]]);
      const input=new Uint8Array([...first.end,...last.start]);
      const trial=await rpc("fitting",original.q,vertical,input);
      if (!dialog.open||items!==fitContext||original!==active) return;
      fitStrip("現在",items,items[1].d,trial.before,trial.ink[0]);
      if (!trial.change) {
        put("fit-message","この組み合わせでは、調整の条件に合う別案がありません。");
        return;
      }
      const q=JSON.parse(original.q);
      q.controls.fitting=trial.change;
      const [,proposal]=await rpc("draw",JSON.stringify(q));
      if (!dialog.open||items!==fitContext||original!==active) return;
      fitStrip("調整案",items,proposal.paths.join(""),trial.after,trial.ink[1]);
      const note=(proposal.clearance!=null && proposal.clearance<4)?"部品どうしの白が4単位未満です。":"";
      const kana=[items[0].c,items[2].c].some(c=>!/\p{Ideographic}/u.test(c));
      put("fit-message",note+(kana?"漢字以外が隣にあり、学習範囲の外です。":"")+"反映するとこの字の輪郭が変わります。ほかの並びでもご確認ください。");
      const old=items[1].d, next=proposal.paths.join("");
      const clip=svg("clipPath",{id:"fit-clip"});
      clip.append(svg("path",{d:old}));
      $("fit-overlay").replaceChildren(clip,svg("path",{d:old,fill:"#008777"}),
        svg("path",{d:next,fill:"#ce371b"}),svg("path",{d:next,"clip-path":"url(#fit-clip)",fill:"#242622"}));
      $("fit-details").hidden=false;
      fitChange=trial.change;
      $("apply-fit").hidden=false;
    } catch(e) {put("fit-message",e.message);}
  };
  $("apply-fit").onclick=()=>{
    if (!fitChange) return;
    controls.fitting=fitChange;
    dialog.close(); schedule(0);
  };
  $("clear-fit").onclick=()=>{delete controls.fitting; schedule(0);};
}

function showLine(text,paths) {
  const {p,char}=active, chars=Array.from(text);
  const items=chars.map(c=>{
    const slot=c==="□" || c===char;
    const [d,ink]=slot?[p.paths.join(""),p.measured.ink]:paths[c];
    return {d,ink,slot,c:slot && char!=="\uE000"?char:c};
  });
  showInk(items);
  arrangeFit(items);
  const lines=$("lines");
  lines.replaceChildren(); lines.classList.toggle("vert",vertical);
  const sizes=vertical?[58,32,19]:[64,32,18];
  for (const size of sizes) {
    const row=document.createElement("div"); row.className="specimen";
    const label=document.createElement("span"); label.textContent=size+" px";
    const w=vertical?1:chars.length, h=vertical?chars.length:1;
    const sheet=svg("svg",{width:w*size,height:h*size,viewBox:"0 0 "+w*200+" "+h*200,role:"img","aria-label":text+"　"+size+"ピクセル"});
    items.forEach(({d},i)=>{
      const g=svg("g",{transform:"translate("+(vertical?0:i*200)+" "+(vertical?i*200:0)+")"});
      g.append(svg("path",{d}));
      sheet.append(g);
    });
    row.append(label,sheet); lines.append(row);
  }
  put("line-note",realContext()?"□ と試作と同じ字以外は、手元の書体の全角文字です。周囲の輪郭は書き出しません。":"□ に試作を入れます。漢字と □ で32字まで指定できます。");
}
let lineTicket=0;
function contextLine() {
  clearTimeout(proofTimer);
  fitContext=null; $("fit-line").disabled=true; put("fit-hint","");
  if (!active) return;
  const last=active, ticket=generation, line=++lineTicket;
  proofTimer=setTimeout(async ()=>{
    const value=$("line").value;
    const current=()=>last===active && ticket===generation && line===lineTicket && value===$("line").value;
    try {
      const text=lineText();
      const q=JSON.parse(last.q);
      q.controls.overrides=[]; q.controls.pressure=[]; q.controls.offsets=[]; delete q.controls.fitting;
      const chars=Array.from(new Set(Array.from(text))).filter(c=>c!=="□"&&c!==last.char).join("");
      const local=realContext()?custom.get(face):null;
      const key=JSON.stringify(local?[chars,face]:[chars,q.profile,q.controls]);
      let paths=cached?.key===key?cached.paths:null;
      if (!paths && local) {
        const bytes=new Uint8Array(await local.file.arrayBuffer());
        if (!current()) return;
        paths=await rpc("surround",bytes,local.index,chars);
      }
      if (!paths) paths=await rpc("line",JSON.stringify(q),chars);
      if (!current()) return;
      cached={key,paths};
      showLine(text,paths);
    } catch(e) {
      if (!current()) return;
      $("ink-row").hidden=true;
      $("lines").replaceChildren(); put("line-note",e.message);
    }
  },75);
}
function modal(id) {
  const feedback=$(id).querySelector(".feedback");
  if (feedback) feedback.textContent="";
  if (id==="save") {
    put("map","収録先　"+cp(active.char)+(active.char==="\uE000"?"（外字用の私用領域）":"　"+active.char));
    document.querySelector('[data-download="line"]').disabled=realContext();
    put("line-export",realContext()?"周囲を手元の書体で表示中のため無効":"周囲の試作漢字も収録");
  }
  $(id).showModal();
}
function edit(text) {
  $("kage").value=text.replaceAll("$","\n");
  $("expand").hidden=!active || text!==active.p.kage;
  modal("editor");
}
function save(data,type,name) {
  const a=document.createElement("a");
  a.href=URL.createObjectURL(new Blob([data],{type})); a.download=name;
  document.body.append(a); a.click(); a.remove();
  setTimeout(()=>URL.revokeObjectURL(a.href),30000);
}
async function download(btn) {
  const feedback=$("save").querySelector(".feedback");
  const {p,q,char}=active;
  const base="moji-"+cp(char).replace("+","")+(p.profile.mincho?"-mincho":"-gothic")+"-"+p.controls.seed;
  const kind=btn.dataset.download;
  btn.disabled=true; feedback.textContent="";
  try {
    if (kind==="svg") {
      const sheet=svg("svg",{xmlns:"http://www.w3.org/2000/svg",width:1000,height:1000,viewBox:"0 0 200 200"});
      const desc=svg("desc"); desc.textContent="Moji Type Lab · "+cp(char)+" · GlyphWiki data © 2009 GlyphWiki Project.";
      sheet.append(desc,...p.paths.map((d,i)=>svg("path",{id:"stroke-"+(i+1),d,fill:"#000000"})));
      save(new XMLSerializer().serializeToString(sheet),"image/svg+xml",base+".svg");
    } else if (kind==="ttf"||kind==="line") {
      const text=kind==="ttf"?"":lineText().replaceAll("□","");
      feedback.textContent="フォントを組み立てています";
      const bytes=await rpc("font",q,text);
      save(bytes,"font/ttf",base+(kind==="line"?"-line":"")+".ttf");
    } else if (kind==="json") {
      const design={format:"moji-type-lab/1",versions,request:JSON.parse(q),proof:p,context:$("line").value};
      save(JSON.stringify(design,null,2),"application/json",base+".json");
    } else if (kind==="kage" || kind==="flat") {
      const raw = kind==="kage"?p.kage:p.flat_kage;
      save(raw+"\n","text/plain",base+(kind==="flat"?"-flat":"")+".kage");
    }
    $("save").close();
  } catch(e) {feedback.textContent=e.message;}
  finally {btn.disabled=false;}
}
async function restore(file) {
  if (!ready || !file) return;
  try {
    if (file.size>3000000) throw new Error("設計ファイルが大きすぎます。");
    const text=await file.text();
    if (!text.trim().startsWith("{")) { edit(text.trim()); return; }
    const data=JSON.parse(text);
    if(data.format!=="moji-type-lab/1" || !data.request) throw new Error("作字室の設計 JSON を選んでください。");
    const q=data.request, notices=[];
    if (versions.optics!==data.versions?.optics && q.controls?.examples?.length) {
      q.controls.examples=[];
      notices.push("画の学習モデルが異なるため、似た画への反映を外しました。");
    }
    let [char,p]=await rpc("draw",JSON.stringify(q));
    if (data.proof?.kage !== p.kage) {
      if (typeof data.proof?.kage!=="string") throw new Error("設計に保存時の骨格がありません。");
      Object.assign(q,{kind:"kage",text:data.proof.kage,balance:0});
      [char,p]=await rpc("draw",JSON.stringify(q));
      notices.push("現在の生成結果が異なるため、保存した骨格を外字として開きました。");
    }
    ++generation; clearTimeout(renderTimer); clearTimeout(proofTimer);
    preferences.set(face,controls.examples??[]);
    face=Object.keys(profiles).find(id=>JSON.stringify(profiles[id])===JSON.stringify(q.profile)) || addProfile(p.profile,"読み込んだ採寸値");
    sizeUndo=null; controls=p.controls; balance=q.balance||0; selection=-1;
    preferences.set(face,controls.examples??[]);
    if (q.kind==="kage"){mode="raw"; source=p.kage;}else setSource(q.text);
    if (typeof data.context==="string") $("line").value=data.context;
    showStyle(); showSources(); showSliders();
    commit(char,p,JSON.stringify(query()));
    if (Object.keys(versions).some(key=>versions[key]!==data.versions?.[key])) {
      notices.push("保存時と異なる版です。再生成した輪郭をご確認ください。");
    }
    if (notices.length) error(notices.join(" "));
  } catch(e) { error(e.message); }
}
function details() {
  if(!active) return;
  const {p}=active;
  const table=$("measurements"), list=$("pressure-list");
  table.replaceChildren(); list.replaceChildren();
  const metrics=[["黒み","ink"],["墨の中心 X","center",0],["墨の中心 Y","center",1],
    ["字面幅","span",0],["字面高","span",1],["墨の広がり X","spread",0],["墨の広がり Y","spread",1],
    ["画間の白 横","gap",0],["画間の白 縦","gap",1]];
  for(const [label,key,index] of metrics){
    const row=table.insertRow();
    row.insertCell().textContent=label;
    for (const item of [p.standard,p.calibrated,p.plan.target,p.measured]) {
      const value = index===undefined?item[key]:item[key][index];
      row.insertCell().textContent = key==="gap" && !value?"—":f(value)+(key==="ink"?"%":"");
    }
  }
  p.strokes.forEach((s,i)=>{
    const row=document.createElement("button"), tag=document.createElement("span");
    const mini=svg("svg",{width:"36",height:"36",viewBox:"0 0 200 200"});
    mini.append(svg("path",{d:p.paths.join(""),fill:"#d4d5cd"}),svg("path",{d:p.paths[i],fill:"#ae3622"}));
    tag.textContent=strokeName(s,i);
    const ratio=p.plan.pressure[i], label=document.createElement("span");
    if(ratio) label.textContent=ratio.map(n=>n.toFixed(2)).join(" / ");
    else if(p.plan.relief[i]<.995) label.textContent="接触補正 "+Math.round(100*p.plan.relief[i])+"%";
    else label.textContent="—";
    row.append(mini,tag,label); row.onclick=()=>{$("analysis").close(); choose(i);};
    list.append(row);
  });
  modal("analysis");
}
let sizeVersion=0, sizeResult=null, sizeUndo=null;
function pixelPreview(item,label,ink) {
  const card=document.createElement("section");
  const title=document.createElement("h3");title.textContent=label;
  const phase=$("phase").selectedIndex, n=item.size, dim=n+1;
  const tile=document.createElement("canvas");tile.width=tile.height=dim;
  const c=tile.getContext("2d");
  const bitmap=c.createImageData(dim,dim);
  item.grids[phase].forEach((a,i)=>{
    bitmap.data.fill(255-a,4*i,4*i+3);
    bitmap.data[4*i+3]=255;
  });
  c.putImageData(bitmap,0,0); title.append(tile);
  const zoom=document.createElement("canvas");zoom.width=zoom.height=dim*20;
  zoom.setAttribute("aria-label",label+" "+n+" ピクセルの拡大図");
  const ctx=zoom.getContext("2d");
  ctx.imageSmoothingEnabled=false;
  ctx.drawImage(tile,0,0,zoom.width,zoom.height);
  if ($("spots").checked) {
    const u=zoom.width/dim;
    for(const [x,y,kind] of item.marks){
      ctx.fillStyle=kind?"#068b90ad":"#e24a21b5";
      ctx.beginPath();
      ctx.arc(((x+.5)*n/200+(phase%2)*.5)*u,((y+.5)*n/200+(phase>>1)*.5)*u,zoom.width*.007,0,Math.PI*2);
      ctx.fill();
    }
  }
  const data=document.createElement("dl");
  const {low,tested}=item.contrast;
  const ratio=i=>tested[i]?(100*low[i]/tested[i]).toFixed(1)+"%":"—";
  for(const [k,v] of [["薄い線",ratio(0)],["狭い白",ratio(1)],["黒み",ink.toFixed(1)+"%"]]){
    const dt=document.createElement("dt"), dd=document.createElement("dd");
    dt.textContent=k;dd.textContent=v;
    data.append(dt,dd);
  }
  card.append(title,zoom,data);
  return card;
}
function renderSize() {
  if (!sizeResult) return;
  const {before,after,ink,chosen}=sizeResult;
  const target=$("sizes");
  target.replaceChildren(pixelPreview(before,"現在",ink[0]));
  $("accept-size").hidden=!chosen;
  if (chosen) {
    target.append(pixelPreview(after,"調整案",ink[1]));
    const changes=[];
    for(const [key,text] of [["horizontal","横画"],["vertical","縦画"],["aperture","ふところ"],["size","字面"]]) {
      if (Math.abs(chosen[key]-active.p.controls[key])<.001) continue;
      const value=Math.round(100*chosen[key]);
      changes.push(text+" "+(key==="aperture"? (value>0?"+":"")+value:value+"%"));
    }
    const fix=mode==="tb"||mode==="lr";
    put("screen-note",changes.join("　")+(fix?"。反映すると現在の部品配置を固定し、KAGE 入力に移ります。":""));
    put("accept-size",fix?"配置を固定して反映":"調整案を反映");
  } else {
    put("screen-note","この条件では線や白を保ちつつ改善する案が見つかりませんでした。");
  }
}
async function inspectSize() {
  if (!active) return;
  const ticket=++sizeVersion, original=active;
  $("sizes").replaceChildren();
  sizeResult=null;
  $("accept-size").hidden=true;
  $("undo-size").hidden=sizeUndo?.key!==active.q;
  put("screen-note","4通りの位置で線と空白を検査しています…");
  try {
    const proof=await rpc("screen",active.q,Number($("screen-size").value));
    if (ticket!==sizeVersion || original!==active) return;
    sizeResult=proof;
    renderSize();
  } catch(e) {if(ticket===sizeVersion) put("screen-note",e.message);}
}
function sizeEvents(){
  $("size-proof").onclick=()=>{modal("screen-proof");inspectSize();};
  $("screen-size").onchange=inspectSize;
  $("phase").onchange=$("spots").onchange=renderSize;
  $("accept-size").onclick=()=>{
    if(!sizeResult?.chosen) return;
    sizeUndo={mode,source,controls,balance,first:$("first").value,second:$("second").value};
    if (mode==="tb"||mode==="lr") {mode="raw";source=active.p.kage;balance=0;}
    controls=sizeResult.chosen;
    sizeUndo.key=JSON.stringify(query());
    $("screen-proof").close();showSources();showSliders();schedule(0);
  };
  $("undo-size").onclick=()=>{
    if (sizeUndo?.key!==active.q) return;
    $("first").value=sizeUndo.first; $("second").value=sizeUndo.second;
    ({mode,source,controls,balance}=sizeUndo);sizeUndo=null;
    $("screen-proof").close();showSources();showSliders();schedule(0);
  };
}

function events() {
  fitEvents();
  sizeEvents();
  $("detail").onclick=details;
  $("preview-link").onclick=()=>$("paper").scrollIntoView({block:"center"});
  new IntersectionObserver(([entry])=>{
    document.body.classList.toggle("show-mini",!entry.isIntersecting && entry.boundingClientRect.bottom<=60);
  },{rootMargin:"-60px 0px 0px 0px"}).observe($("paper"));
  for (const b of all("[data-modal]")) b.onclick=()=>modal(b.dataset.modal);
  for (const b of all(".close")) b.onclick=()=>b.closest("dialog").close();
  for (const b of all("[data-download]")) b.onclick=()=>download(b);
  for (const b of all("[data-mode]")) b.onclick=()=>{
    if (mode===b.dataset.mode) return;
    if (mode!=="raw" && mode!=="single" && b.dataset.mode==="single") $("first").value=$("second").value||"永";
    else if (mode==="single" && b.dataset.mode!=="single") {
      $("second").value=$("first").value||"永";
      $("first").value=b.dataset.mode==="lr"?"木":"雨";
    }
    mode=b.dataset.mode; changedSource();
  };
  for (const b of all("[data-example]")) b.onclick=()=>{setSource(b.dataset.example); changedSource();};
  for (const id of ["first","second"]) {
    $(id).onfocus=()=>$(id).select();
    const change=()=>{
      const text=$(id).value.trim(), chars=Array.from(text);
      if (id==="first" && chars.length>=3 && "⿰⿱".includes(chars[0])) setSource(text);
      else if (chars.length===2 && mode!=="single") setSource((mode==="lr"?"⿰":"⿱")+text);
      changedSource();
    };
    $(id).oninput=e=>{if (!e.isComposing) change();};
    $(id).oncompositionend=change;
  }
  $("swap").onclick=()=>{const a=$("first"),b=$("second");[a.value,b.value]=[b.value,a.value];changedSource();};
  for (const b of all("[data-mincho]")) b.onclick=()=>setStyle(styles[Number(b.dataset.mincho==="true")]);
  $("family").onchange=e=>{
    const id=e.target.value;
    if (custom.has(id)) return setStyle(id);
    const preferred=id+"-"+face.split("-")[1];
    setStyle(profiles[preferred]?preferred:id+"-Regular");
  };
  $("weight").onchange=e=>setStyle(e.target.value);
  for (const b of all("[data-view]")) b.onclick=()=>{
    compare=b.dataset.view==="compare";
    for (const item of all("[data-view]")) pressed(item,item===b);
    drawPaper();
  };
  $("grid").onchange=$("bones").onchange=drawPaper;
  $("negative").onclick=()=>pressed($("negative"),$("paper").classList.toggle("dark"));
  for (const input of all('input[type="range"]')) {
    const id=input.id;
    input.oninput=()=>{
      const value=Number(input.value)/100;
      if (id==="balance") balance=value;
      else if (id==="thickness") {
        if (selection<0 || !active) return;
        if (!controls.overrides.length) controls.overrides=active.p.strokes.map(()=>1);
        controls.overrides[selection]=value;
      } else if (pressureIds.includes(id)) {
        if (selection<0 || !active) return;
        if (!controls.pressure?.length) controls.pressure=active.p.strokes.map(()=>[1,1,1]);
        controls.pressure[selection][pressureIds.indexOf(id)]=value;
      } else controls[id]=value;
      showSlider(id); schedule();
    };
    input.ondblclick=()=>{input.value=input.defaultValue; input.oninput();};
  }
  $("protect").onchange=e=>{controls.protect=e.target.checked;schedule(0);};
  positionEvents();
  for (const type of ["pointerover","pointerout"]) $("draft").addEventListener(type,e=>{
    const id=e.target.dataset.index;
    if (id!==undefined && active) $("draft").querySelector("path[data-index='"+id+"']")?.classList.toggle("hovered",type==="pointerover");
  });
  $("stroke").onchange=e=>choose(Number(e.target.value));
  $("clear").onclick=()=>choose(-1);
  $("reset-all").onclick=()=>{controls={...starter(),examples:controls.examples??[]}; selection=-1; balance=0; showSliders(); schedule(0);};
  $("teach").onclick=async ()=>{
    const ticket=generation;
    $("teach").disabled=true;
    try{
      const next=await rpc("teach",active.q,selection);
      if(ticket!==generation) return;
      controls=next;
      preferences.set(face,controls.examples);
      schedule(0);
    }catch(e){error(e.message);$("teach").disabled=false;}
  };
  $("forget").onclick=()=>{
    controls.examples=controls.examples.slice(0,-1);
    preferences.set(face,controls.examples);
    schedule(0);
  };
  $("alternate").onclick=()=>{controls.seed=(controls.seed+1)>>>0; schedule(0);};
  $("original").onclick=()=>{controls.seed=0; schedule(0);};
  $("line").oninput=e=>{if (!e.isComposing) contextLine();};
  $("line").oncompositionend=contextLine;
  $("actual").onchange=contextLine;
  $("show-ink").onchange=contextLine;
  for (const id of ["horiz","vert"]) $(id).onclick=()=>{
    vertical=id==="vert"; pressed($("horiz"),!vertical); pressed($("vert"),vertical); contextLine();
  };
  $("open").onclick=()=>$("file").click();
  $("file").onchange=async e=>{await restore(e.target.files[0]);e.target.value="";};
  $("edit-source").onclick=()=>edit(mode==="raw"?source:active?.p.kage||"");
  $("raw").onclick=()=>edit(source);
  $("expand").onclick=()=>{$("kage").value=active.p.flat_kage.replaceAll("$","\n");$("expand").hidden=true;};
  $("kage").oninput=()=>{$("expand").hidden=true;};
  $("apply").onclick=async ()=>{
    const q={...query(),kind:"kage",text:$("kage").value.trim(),controls:{...controls,overrides:[],pressure:[],offsets:[],fitting:undefined},balance:0};
    try {
      const [char,p]=await rpc("draw",JSON.stringify(q));
      ++generation; clearTimeout(renderTimer);
      sizeUndo=null; $("editor").close(); mode="raw"; source=p.kage; controls=q.controls; balance=0; selection=-1;
      showSources();showSliders();commit(char,p,JSON.stringify(query()));
    } catch(e) { $("editor").querySelector(".feedback").textContent=e.message; }
  };
  $("measure").onclick=async ()=>{
    const file=$("font").files[0], index=Number($("index").value);
    const box=$("upload").querySelector(".feedback");
    $("measure").disabled=true;
    try {
      if(!file || !Number.isInteger(index)||index<0||index>65535) throw new Error("ファイルと収録番号をご確認ください。");
      if(file.size>160*1024*1024) throw new Error("160 MiB までのフォントをお選びください。");
      box.textContent="採寸中";
      const p=await rpc("sample",new Uint8Array(await file.arrayBuffer()),index,$("class").value==="true");
      $("font").value=""; $("upload").close();
      $("actual").checked=true;
      setStyle(addProfile(p,file.name+" · "+index,file,index));
    } catch(e) {box.textContent=e.message;}
    finally {$("measure").disabled=false;}
  };
}
async function init() {
  // Local links from the review select a short literal input and bounded
  // numeric controls. Never load a path, a URL or a serialized program.
  const params = new URLSearchParams(location.hash.slice(1));
  const requested = params.get("glyph"), id=params.get("face");
  if (Object.hasOwn(profiles,id)) face=id;
  if (requested && Array.from(requested).length<=7) setSource(requested);
  for (const key of ["seed",...defaults]) {
    if (!params.has(key)) continue;
    const v = Number(params.get(key));
    if (key==="seed") {
      if (Number.isInteger(v) && v>=0 && v<=0xffffffff) controls.seed=v;
    } else if (Number.isFinite(v) && v*100>=Number($(key).min) && v*100<=Number($(key).max)) {
      controls[key]=Math.round(v*100)/100;
    }
  }
  showStyle();showSources();showSliders();
  put("version","モデル "+versions.optics.slice(0,12)+"　字間 "+versions.rhythm.slice(0,12)+"　配置 "+versions.layout.slice(0,12)+"　辞書 "+versions.dictionary.slice(0,12));
  try {
    await startWorker();
    ready=true; events(); schedule(0);
  } catch(e) {
    status("初期化エラー",true);
    put("loading","読み込めませんでした");
    error("最近の Chrome、Firefox、Safari でお試しください。"+e.message);
  }
}
init();
