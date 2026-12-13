import { raster, sample } from "./brush.js";
const $=id=>document.getElementById(id);
const labels={draft:"下書き",pending:"検査待ち",approved:"承認済み",needs_review:"差し戻し",abstain:"保留"};
const plain=()=>document.createElement("canvas");
const buffer=plain();
buffer.width=buffer.height=256;
const ctx=buffer.getContext("2d",{willReadFrequently:true});
const surface=$("surface"), view=surface.getContext("2d");
let user, rows=[], row, brush, base, ref, undo=[], drag, busy=false, stale=false;
const path=()=>brush.paths[+$("path").value];
const index=()=>+$("part").value;
const changed=()=>JSON.stringify(brush)!==JSON.stringify(base);
const unsaved=()=>row && (changed() || $("note").value.trim());
const notice=s=>$("notice").textContent=s;
const message=e=>notice(e.message);
function guard() {return !unsaved() || confirm("保存していない変更とコメントを破棄しますか？")}
window.addEventListener("beforeunload",e=>{if(unsaved()){e.preventDefault();e.returnValue=true}});

async function api(query="",data) {
  const r=await fetch("/api/reviews/"+query,data ? {
    method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({...data,actor:user.id})
  }:{cache:"no-store"});
  if (r.status===401) throw Error("共同検査でログインしてからこのページを開いてください。");
  if (r.status===409) {
    stale=true;
    throw Error("別の版が保存されたか、ログインが変わりました。編集内容はこの画面に残っています。筆跡データを控えてから更新してください。");
  }
  if (!r.ok) throw Error("処理できませんでした。入力と接続を確認してください。");
  return r.json();
}
function paint(canvas,ink,diff=false) {
  const image=ctx.createImageData(256,256);
  let union=0,intersection=0;
  for (let i=0;i<ink.length;i++){
    const a=ink[i],b=ref[i];
    union+=a>=128||b>=128;
    intersection+=a>=128&&b>=128;
    const common=diff?Math.min(a,b):a, extra=diff?Math.abs(a-b):0;
    const tint=a>b?[196,65,28]:[19,95,196];
    for (let j=0;j<3;j++) image.data[4*i+j]=255-common*(231-j*9)/255-extra*(255-tint[j])/255;
    image.data[4*i+3]=255;
  }
  ctx.putImageData(image,0,0);
  canvas.getContext("2d").drawImage(buffer,0,0,canvas.width,canvas.height);
  return intersection/union;
}
function points(){
  const p=path(), i=index(), c=p.curves[i];
  return [i?p.curves[i-1].end:p.start,c.c1,c.c2,c.end];
}
function draw(){
  const iou=paint(surface,raster(brush),$("diff").checked);
  $("score").textContent="編集中のIoU "+iou.toFixed(4)+"　初期案 "+row.score.toFixed(4);
  $("state").textContent=changed()?"未保存の変更あり":"保存済みの第"+row.revision+"版";
  $("data").textContent=row.source.fallback+"\n\n"+JSON.stringify(brush,null,2);
  if ($("line").checked) {
    view.save();
    view.scale(3.2,3.2);
    view.lineWidth=.65;
    for (const p of brush.paths) {
      view.beginPath(); view.moveTo(p.start.x,p.start.y);
      for (const c of p.curves) view.bezierCurveTo(c.c1.x,c.c1.y,c.c2.x,c.c2.y,c.end.x,c.end.y);
      view.strokeStyle=p===path()?"#f5b52d":"#76b5ae";view.stroke();
    }
    const [a,b,c,d]=points();
    view.beginPath();view.moveTo(a.x,a.y);view.lineTo(b.x,b.y);view.moveTo(c.x,c.y);view.lineTo(d.x,d.y);
    view.strokeStyle="#ae571c";view.stroke();
    for(const p of [b,c,a,d]){
      view.beginPath();
      if(p===a||p===d) view.arc(p.x,p.y,2.6,0,2*Math.PI);
      else view.rect(p.x-2,p.y-2,4,4);
      view.fillStyle=p===a||p===d?"#ffc54d":"#fff";view.fill();view.stroke();
    }
    view.restore();
  }
  controls();
}
function controls(){
  $("undo").disabled=!undo.length;
  $("reset").disabled=!changed();
  $("prev").disabled=$("glyph").selectedIndex<=0;
  $("next").disabled=$("glyph").selectedIndex+1>=$("glyph").options.length;
  for(const b of document.querySelectorAll("[data-action]")){
    const k=b.dataset.action;
    b.disabled=busy||stale||(k==="draft"?!changed():k==="pending"?(!changed()&&row.status!=="draft"):changed()||row.status!=="pending");
  }
}
function checkpoint(){
  undo.push(structuredClone(brush));
  if (undo.length>50) undo.shift();
}
function widths(){
  const p=path(),i=index(),c=p.curves[i];
  $("widths").replaceChildren();
  for (const [name,obj,k] of [["始点",i?p.curves[i-1]:p,i?"end_radius":"radius"],["中間",c,"mid_radius"],["終点",c,"end_radius"]]){
    const label=document.createElement("label"), slider=document.createElement("input"),value=document.createElement("output");
    slider.type="range";slider.min=.2;slider.max=64;slider.step=.1;slider.value=2*obj[k];
    value.textContent=(2*obj[k]).toFixed(1);
    let tracking=false;
    slider.oninput=()=>{
      if(!tracking) checkpoint();
      tracking=true;obj[k]=Number(slider.value)/2;value.textContent=(2*obj[k]).toFixed(1);draw();
    };
    slider.onchange=()=>tracking=false;
    label.append(name,slider,value);$("widths").append(label);
  }
  draw();
}
function parts(i=0){
  $("part").replaceChildren(...path().curves.map((_,k)=>new Option(k+1,k)));
  $("part").value=i;widths();
}
$("path").onchange=()=>parts();
$("part").onchange=widths;
$("diff").onchange=$("line").onchange=draw;
$("undo").onclick=()=>{brush=undo.pop();widths()};
$("reset").onclick=()=>{checkpoint();brush=structuredClone(base);widths()};
function coords(e){
  const box=surface.getBoundingClientRect();
  return {x:200*(e.clientX-box.left)/box.width,y:200*(e.clientY-box.top)/box.height};
}
surface.onpointerdown=e=>{
  if(drag||busy||!$("line").checked)return;
  const pos=coords(e), dist=p=>Math.hypot(p.x-pos.x,p.y-pos.y);
  const hit=points().sort((a,b)=>dist(a)-dist(b))[0];
  if(dist(hit)<6){
    checkpoint();drag={hit,pos,id:e.pointerId,x:hit.x,y:hit.y};
    surface.setPointerCapture(e.pointerId);return;
  }
  let best=12;
  brush.paths.forEach((p,i)=>{
    let start=p.start;
    p.curves.forEach((c,j)=>{
      for(let k=0;k<=32;k++){
        const d=dist(sample(start,c,k/32));
        if(d<best){best=d;$("path").value=i;$("part").dataset.target=j}
      }
      start=c.end;
    });
  });
  if(best<12)parts(Number($("part").dataset.target));
};
surface.onpointermove=e=>{
  if(e.pointerId!==drag?.id)return;
  const pos=coords(e);
  for(const k of ["x","y"])drag.hit[k]=Math.max(0,Math.min(200,Math.round((drag[k]+pos[k]-drag.pos[k])*10)/10));
  draw();
};
surface.onlostpointercapture=()=>{drag=null};

function compare(){
  const k=$("compare").value;
  if(k==="standard"){
    $("caption").textContent="標準KAGE";
    const image=new Image();
    image.onload=()=>{if($("compare").value===k && image.src===row.source.standard){
      const c=$("before").getContext("2d");c.clearRect(0,0,256,256);c.drawImage(image,0,0);
    }};
    image.src=row.source.standard;
    return;
  }
  const target=k==="initial"?row.source.initial_brush:k==="base"?base:k==="seed"?row.source.brush:row.events.find(e=>e.revision===Number(k)).brush;
  paint($("before"),raster(target));
  $("caption").textContent=$("compare").selectedOptions[0].text;
}
$("compare").onchange=compare;
function history(){
  const current=$("compare").value;
  $("compare").replaceChildren(new Option("保存済み","base"),new Option("初期案","seed"),new Option("標準KAGE","standard"));
  if(row.source.initial_brush)$("compare").add(new Option("再探索前","initial"));
  $("history").replaceChildren();
  for(const e of row.events){
    const li=document.createElement("li");
    li.textContent="第"+e.revision+"版　"+labels[e.status]+"　"+e.author+(e.channel==="agent"?" (agent · "+e.model+")":"")+"　"+e.created_at+"\n"+e.note;
    $("history").append(li);
    $("compare").add(new Option("第"+e.revision+"版・"+labels[e.status],e.revision));
  }
  if(current)$("compare").value=current;
  if(!current||!$("compare").value){
    const previous=row.events.find(e=>JSON.stringify(e.brush)!==JSON.stringify(base));
    $("compare").value=previous?previous.revision:row.revision?"seed":row.source.initial_brush?"initial":"base";
  }
  $("older").hidden=!row.next_before;
  compare();
}
async function load(id){
  const record=await api("cursive?id="+encodeURIComponent(id));
  const image=new Image();image.src=record.source.reference;await image.decode();
  ctx.clearRect(0,0,256,256);ctx.drawImage(image,0,0,256,256);
  ref=ctx.getImageData(0,0,256,256).data.filter((_,i)=>i%4===3);
  row=record;stale=false;undo=[];drag=null;
  base=row.events[0]?.brush??row.source.brush;
  brush=structuredClone(base);
  $("glyph").value=id;
  $("reference").src=image.src;
  $("title").textContent=id.replace("jmj-","MJ")+"　"+row.cp;
  $("flags").textContent=row.source.flags?"初期案の確認事項　"+row.source.flags:"";
  $("badge").textContent=labels[row.status]+"　版 "+row.revision;
  $("note").value="";
  $("feedback").textContent=row.events.slice(0,2).map(e=>e.author+(e.channel==="agent"?" (agent)":"")+"　"+labels[e.status]+"　"+e.note).join("\n")||"初期案を検査してください。";
  $("path").replaceChildren(...brush.paths.map((_,i)=>new Option(i+1,i)));
  $("compare").value="";
  $("editor").hidden=false;parts();history();
  location.hash=id;
}
async function refresh(id){
  rows=(await api("cursive")).rows;
  const f=$("filter").value;
  const items=rows.filter(r=>!f||(f==="priority"?r.priority:r.status===f));
  $("glyph").replaceChildren(...items.map(r=>new Option(r.id.replace("jmj-","MJ")+" · "+labels[r.status],r.id)));
  $("picker").hidden=false;
  if(!items.length){
    row=null;$("editor").hidden=true;$("prev").disabled=$("next").disabled=true;
    notice("該当する字形がありません。");return;
  }
  await load(items.find(r=>r.id===id)?.id??items[0].id);
}
async function run(fn){
  if(busy)return;
  busy=true;notice("");$("picker").inert=$("editor").inert=true;
  try {await fn()} catch(e){message(e);if(row)$("glyph").value=row.id}
  finally {busy=false;$("picker").inert=$("editor").inert=false;if(row)controls()}
}
$("older").onclick=()=>run(async()=>{
  const page=await api("cursive?id="+row.id+"&before="+row.next_before);
  row.events.push(...page.events);row.next_before=page.next_before;history();
});
let filter="";
$("filter").onchange=()=>{
  if(!guard()){$("filter").value=filter;return}
  filter=$("filter").value;run(()=>refresh(row?.id));
};
$("glyph").onchange=()=>{
  if(!guard()){$("glyph").value=row.id;return}
  run(()=>load($("glyph").value));
};
$("prev").onclick=()=>{if(guard())run(()=>load($("glyph").options[$("glyph").selectedIndex-1].value))};
$("next").onclick=()=>{if(guard())run(()=>load($("glyph").options[$("glyph").selectedIndex+1].value))};
$("reload").onclick=()=>{if(guard())run(()=>refresh(row?.id))};
for (const b of document.querySelectorAll("[data-action]")) b.onclick=()=>run(async()=>{
  const status=b.dataset.action,note=$("note").value.trim();
  if(!note&&status!=="approved")throw Error("コメントを入力してください。");
  const saved=await api("cursive",{id:row.id,revision:row.revision,source_hash:row.source_hash,
    status,note,...(["draft","pending"].includes(status)?{brush}:{})});
  stale=true;
  await refresh(saved.id);
  notice(saved.id.replace("jmj-","MJ")+" 第"+saved.revision+"版を「"+labels[saved.status]+"」として保存しました。");
});
run(async()=>{
  user=await api("me");$("identity").textContent=user.name;
  await refresh(location.hash.slice(1));
});
