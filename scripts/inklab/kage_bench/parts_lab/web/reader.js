(() => {
"use strict";
const spec = /*SPEC*/;
let local = /*INLINE*/;
const $ = id => document.getElementById(id);
const all = q => Array.from(document.querySelectorAll(q));
const text = (el,s) => { (typeof el==="string"?$(el):el).textContent=s; };
const show = (el,active) => { (typeof el==="string"?$(el):el).hidden=!active; };
const pressed = (id,value) => $(id).setAttribute("aria-pressed",String(value));
const make = (el,c) => { const node=document.createElement(el); if(c)node.className=c; return node; };
const add = (sel,value,label) => { const el=new Option(label,String(value)); sel.add(el);return el; };
const clone = x => JSON.parse(JSON.stringify(x));
const hex = c => "u"+c.toString(16);
const glyph = name => String.fromCodePoint(parseInt(name.substring(1).split(/[-@]/)[0],16));
const format = q => Math.round(1000*q)/10+"%";
const color = ["#a03e22","#146168"];
const labels = [["左","右"],["上","下"]];
const shapes = ["鱗","左払い","右払い","はね","囲みの左足","囲みの右足"];
const limit = (x,low,high) => Math.max(low,Math.min(high,x));
let ready=false, working=false, source, scan, proof, current, zoom=null, split=true, diff=false;
let undo=[], trial=0, latest=0, resultVersion=0, assignment, assigns=[], brush=0;
const controls=[];
let worker,serial=0;
const pending = new Map();
const rpc = (op,data) => new Promise((resolve,reject)=>{
  const id=++serial;
  pending.set(id,{resolve,reject});
  try {worker.postMessage({id,op,data});} catch(e) {pending.delete(id);reject(e);}
});
function problem(e){
  const s=e?.message || String(e||"");
  show("error",!!s);
  text("error",s);
}
function enable(){
  for(const b of all("#examples button,#pick,#file,#print,#hand,#axis,#ranking,#reread,#replay,#label select")) b.disabled=working||!ready;
  for(const b of all("#results button,#results select,#parts button,#parts input,#parts select")) b.disabled=working||!scan;
  for(const b of all("#draft button,#draft select")) b.disabled=working||!proof;
  for(const b of all("#contacts button,#recovery button,#placements button,#attention button,#alternatives button")) b.disabled=working||!proof||!!b.closest(".position.selected");
  show("reread",$("ranking").value!=="12");
  $("undo").disabled=working||!undo.length;
  $("useSplit").disabled=working||!assigns.length;
  $("backSplit").disabled=working||!assigns.length;
  $("lens").disabled=working||!proof?.marks.length;
  show("studio",!!proof&&!working&&$("studio").hasAttribute("href"));
  document.body.classList.toggle("wait",working);
  $("results").setAttribute("aria-busy",String(working));
}
async function task(message,op){
  if(working)return;
  working=true;
  problem("");
  text("state",message);
  text("feedback","");
  enable();
  try{
    const info=await op();
    text("state",info||"端末内で処理しました");
  }catch(e){
    problem(e);
    text("state","操作を確認してください");
  }finally{
    working=false;
    enable();
  }
}
const typed = (w=128) => {const c=make("canvas");c.width=c.height=w;return c;};
const get2 = el => el.getContext("2d",{willReadFrequently:true});
function drawPixels(el,ink,mask,focus){
  if(!ink)return;
  const map=typed();
  const ctx=get2(map);
  const frame=ctx.createImageData(128,128);
  for(let i=0;i<ink.length;i++){
    const tint=mask ? (mask[i] ? [160,62,34] : [20,97,104]) : [16,36,39];
    const k=i*4;
    frame.data[k]=tint[0];frame.data[k+1]=tint[1];frame.data[k+2]=tint[2];frame.data[k+3]=ink[i];
  }
  ctx.putImageData(frame,0,0);
  const out=get2(el);
  const [x,y,w]=focus||[0,0,200];
  out.clearRect(0,0,el.width,el.height);
  out.imageSmoothingEnabled=!focus;
  out.drawImage(map,x*.64,y*.64,w*.64,w*.64,0,0,el.width,el.height);
}
const svg = (tag,attrs,parent)=>{
  const el=document.createElementNS("http://www.w3.org/2000/svg",tag);
  for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v));
  if(parent)parent.append(el);
  return el;
};
const inkPath=(parent,d,fill,extra={})=>svg("path",{d,fill,...extra},parent);
const black="#102427";
function drawGlyphs(){
  const [x,y,w]=zoom||[0,0,200];
  $("tiles").classList.toggle("zoom",!!zoom);
  show("resetView",!!zoom);
  drawPixels($("input"),source?.ink,split&&scan?.ink,zoom);
  const pages=["base","proposed","gothic"].map($);
  for(const el of pages){el.replaceChildren();el.setAttribute("viewBox",[x,y,w,w].join(" "));}
  if(!proof)return;
  const [base,alt,sans]=proof.paths;
  if(split)proof.components.forEach((d,i)=>inkPath(pages[0],d,color[i]));
  else inkPath(pages[0],base,black);
  if(diff){
    const clip=svg("clipPath",{id:"both"},svg("defs",{},pages[1]));
    inkPath(clip,base,black);
    inkPath(pages[1],base,color[1]);inkPath(pages[1],alt,color[0]);
    inkPath(pages[1],alt,black,{"clip-path":"url(#both)"});
  }else inkPath(pages[1],alt,black);
  inkPath(pages[2],sans,black);
  const note=$("guide"); note.replaceChildren();
  const tag=s=>{const b=make("b");text(b,s);return b;};
  if(diff)note.append("生成案の差分　",tag("朱は足した墨"),"、",tag("青は引いた墨"),"。");
  else if(split){
    const [a,b]=labels[scan.axis];
    note.append("印字と組み直し　",tag("朱は"+a+"の部品"),"、",tag("青は"+b+"の部品"),"。");
  }
  note.append(zoom?" 同じ場所を拡大中です。もう一度押すと全体に戻ります。":" 気になる場所を押すと、四つの字を同時に拡大します。");
}
function markMenu(){
  const lens=$("lens"),before=lens.value;
  lens.replaceChildren();
  add(lens,"","筆端を拡大");
  const count=new Map();
  const changed=m=>Number(m.decision==="Changed");
  for(const m of [...proof.marks].sort((a,b)=>changed(b)-changed(a))){
    const name=shapes[m.kind]||"画の端";
    if(m.decision==="Changed")count.set(name,1+(count.get(name)||0));
    add(lens,m.index+"-"+m.kind,"第"+(m.index+1)+"画　"+name+(m.decision==="Changed"?"":"（保留）"));
  }
  if(before && Array.from(lens.options).some(q=>q.value===before)) lens.value=before;
  text("marks",Array.from(count,([n,k])=>n.replace("囲みの","")+" "+k).join("　")||"変更なし");
}
function focus(x,y){
  zoom=x==null?null:[limit(x-31,0,138),limit(y-31,0,138),62];
  drawGlyphs();
}
function inspect(){
  for(const b of all("[data-tile]"))b.addEventListener("click",e=>{
    const q=b.getBoundingClientRect();
    $("lens").value="";
    if(zoom){focus();return;}
    if(!e.detail){focus(100,100);return;}
    focus((e.clientX-q.left)/q.width*200,(e.clientY-q.top)/q.height*200);
  });
  $("lens").onchange=()=>{
    const key=$("lens").value;
    if(!key){focus();return;}
    const point=proof.points[Number(key.split("-")[0])];
    focus(...point);
  };
  $("resetView").onclick=()=>{$("lens").value="";focus();};
  $("split").onclick=()=>{split=!split;pressed("split",split);drawGlyphs();};
  $("diff").onclick=()=>{diff=!diff;pressed("diff",diff);drawGlyphs();};
  $("weight").onchange=()=>refresh();
  $("view").onchange=()=>links();
}
function file(name,mime,content){
  const link=make("a");
  const url=URL.createObjectURL(new Blob([content],{type:mime}));
  link.download=name;link.href=url;
  document.body.append(link);link.click();link.remove();
  setTimeout(()=>URL.revokeObjectURL(url),30000);
}
const enc=new TextEncoder();
function b64(s){
  const buf=enc.encode(s);
  let ascii="";
  for(let i=0;i<buf.length;i+=4096)ascii+=String.fromCharCode(...buf.subarray(i,i+4096));
  return btoa(ascii).replace(/\+/g,"-").replace(/\//g,"_").replace(/=+$/,"");
}
let saved;
function links(){
  $("studio").removeAttribute("href");
  if(!proof){show("studio",false);return;}
  const style=$("view").value==="2"?"gothic":"mincho";
  const id=saved?.kage===proof.root&&saved.style===style?saved.id:
    "read-"+Array.from(crypto.getRandomValues(new Uint8Array(8)),x=>x.toString(16).padStart(2,"0")).join("");
  saved={v:1,id,style,kage:proof.root,deps:proof.dependencies};
  const data=b64(JSON.stringify(saved));
  if (data.length<64000) {
    $("studio").href=spec.studio+"#import="+data;
    show("studio",!working);
  }else{
    show("studio",false);
    text("feedback","部品のデータが大きいので、JSONに保存してください。");
  }
}
function exporting(){
  $("json").onclick=()=>{
    if(!proof)return;
    file(saved.id+".json","application/json",JSON.stringify({...saved,
      review_only:true,reader:{version:1,model:spec.pack.hash,engine:spec.wasm.hash,layout:scan.axis?"tb":"lr",
        placements:current,view:$("view").selectedOptions[0].textContent,weight:saved.style==="gothic"?400:400+100*Number($("weight").value)}
    },null,2)+"\n");
  };
  $("svg").onclick=()=>{
    if(!proof)return;
    const kind=Number($("view").value);
    const out=svg("svg",{width:1000,height:1000,viewBox:"0 0 200 200"});
    const title=svg("title",{},out);
    text(title,$("view").selectedOptions[0].textContent+"・作字案");
    inkPath(out,proof.paths[kind],"#000");
    file(saved.id+"-"+["mincho","proof","gothic"][kind]+".svg","image/svg+xml",new XMLSerializer().serializeToString(out));
  };
  $("copy").onclick=async()=>{
    if(!proof)return;
    try {await navigator.clipboard.writeText(proof.root);text("feedback","原稿をコピーしました。部品の定義も必要なら、JSONに保存できます。");}
    catch{
      const range=document.createRange();
      range.selectNodeContents($("root"));
      getSelection().removeAllRanges();getSelection().addRange(range);
      text("feedback","選択した定義をコピーしてください。");
    }
  };
  $("notices").onclick=()=>file("moji-licenses.txt","text/plain;charset=utf-8",spec.licenses);
}

function closeChoices(){
  if(/^#u[\da-f]{4,6}\/[12]$/.test(location.hash)){
    try{history.replaceState(null,"",location.hash.split("/")[0]);}catch{}
  }
  show("alternatives",false);show("contrast",false);
  $("otherPrints").classList.remove("pooled","expanded");
  $("otherPrints").replaceChildren();
  for(const el of all("[aria-controls=alternatives]"))el.setAttribute("aria-expanded","false");
}

function compareButton(j,short){
  const b=make("button");
  const side=labels[scan.axis][j];
  text(b,side+"の候補を比べる");
  b.setAttribute("aria-controls","alternatives");
  b.setAttribute("aria-expanded","false");
  if(short)b.setAttribute("aria-label","編集欄から"+side+"の候補を比べる");
  b.onclick=()=>task("別の部品を組んで試し刷りしています",()=>compareNames(j,b));
  return b;
}
function inspectReadout(){
  const pane=$("attention");
  pane.replaceChildren();show(pane,false);
  const flags=trial===0&&!scan.byHand&&scan.inspection?.check;
  if(!flags||!flags.some(Boolean))return false;
  const both=flags.every(Boolean);
  const title=make("strong");
  const idx=flags[0]?0:1;
  const side=labels[scan.axis][idx];
  const char=glyph(current[idx].name);
  text(title,both?(scan.axis?"上下":"左右")+"の分け方を確認":side+"の「"+char+"」を確認");
  const note=make("span");
  text(note,both?"二つの部品に読み違いの可能性があります。":"読み違いが起きやすい組み合わせです。");
  pane.append(title,note);
  if(both){
    const btn=make("button");
    text(btn,"分け方を見る");
    btn.onclick=()=>{
      $("divide").open=true;
      $("divide").querySelector("summary").focus();
      $("divide").scrollIntoView({block:"start"});
    };
    pane.append(btn);
  }
  for(let i=0;i<2;i++)if(flags[i])pane.append(compareButton(i,false));
  show(pane,true);
  return true;
}

function reportMethod(){
  const r=scan?.recovery;
  show("recovery",!!r);show("poolHint",!!r);
  if(!r)return;
  const q=r[trial];
  const methods={model:"学習した境界",rule:"墨の少ない直線",seam:"墨を避けた曲線"};
  const name=k=>methods[k]||"別の境界";
  const label=labels[scan.axis];
  const s=!q?"枠か部品を編集中です。":q.entries[0]===q.entries[1]?
   (trial+1)+"案目は"+name(q.methods[0])+"で分け、両方の部品を読みました。":
   label[0]+"は"+name(q.methods[0])+"、"+label[1]+"は"+name(q.methods[1])+"で別々に読んで組み直しました。";
  text("method",s+" 塗り分けは第一案の"+label[0]+"を読むときの区切りです。");
}
// Only highlights disagreement for inspection. Never enters ranking.
function inkMap(d){
  const c=typed(256),ctx=get2(c);
  ctx.scale(256/200,256/200);ctx.fill(new Path2D(d));
  const frame=ctx.getImageData(0,0,256,256).data;
  const a=new Uint8Array(256*256);
  for(let i=0;i<a.length;i++)a[i]=frame[4*i+3];
  return a;
}
function differences(maps){
  const picked=[],n=256;
  // Erode the residual by proximity to ink in the opposing impression.
  // A displaced hairline otherwise dominates a small missing stroke.
  function apart(a,b){
    const out=new Float64Array(n*n);
    for(let i=0;i<out.length;i++){
      if(a[i]<100||b[i]>80)continue;
      let near=0;
      const x=i%n,y=i>>8;
      for(let v=Math.max(y-2,0);v<=Math.min(y+2,n-1);v++)
       for(let u=Math.max(x-2,0);u<=Math.min(x+2,n-1);u++)near=Math.max(near,b[v*n+u]);
      out[i]=(a[i]-b[i])*(1-.87*near/255);
    }
    return out;
  }
  function peaks(other,idx){
    const a=apart(maps[0],other),b=apart(other,maps[0]),z=n+1;
    const integral=new Float64Array(z*z);
    for(let y=0;y<n;y++)for(let x=0;x<n;x++){
      const i=y*n+x,k=(y+1)*z+x+1;
      integral[k]=a[i]+b[i]+integral[k-z]+integral[k-1]-integral[k-z-1];
    }
    const groups=[];
    for(let cy=16;cy<n-16;cy+=4)for(let cx=16;cx<n-16;cx+=4){
      const i=(cy-16)*z+(cx-16),s=integral[i]+integral[i+32*z+32]-integral[i+32*z]-integral[i+32];
      if(s>0)groups.push({s,cx,cy,idx});
    }
    groups.sort((a,b)=>b.s-a.s);
    const q=groups[0];
    if(q){
      picked.push(q);
      const p=groups.find(v=>Math.hypot(q.cx-v.cx,q.cy-v.cy)>62);
      if(p)picked.push(p);
    }
  }
  for(let i=1;i<maps.length;i++)peaks(maps[i],i);
  return picked.sort((a,b)=>a.idx-b.idx||b.s-a.s);
}
function differenceTile(parent,map,other,overlay){
  parent.replaceChildren();
  if(!overlay){inkPath(parent,map,black);return;}
  // Draw the intersection and each exclusive area using the actual
  // vector paths. Raster samples are used solely to suggest an area.
  inkPath(parent,other,color[0]);
  inkPath(parent,map,color[1]);
  const id="review-clip-"+(++serial);
  const clip=svg("clipPath",{id},svg("defs",{},parent));
  inkPath(clip,other,"#000");
  inkPath(parent,map,black,{"clip-path":"url(#"+id+")"});
}
async function compareReadings(){
  const token=JSON.stringify(current);
  const weight=+$("weight").value;
  if(!scan?.recovery||!proof)return "先に分け方を選んでください。";
  const entries=[];
  async function storePair(t,title,id){
     if(entries.some(m=>m.t.kage===t.kage))return;
     const p=t.kage===proof.root?proof:await rpc(2,{parts:t.draft.parts,weight});
     if(p.root!==t.kage)throw Error("候補とは別の原稿です。");
     entries.push({t,p,title,id});
  }
  for(const [i,t] of scan.trials.entries())await storePair(t,"第"+(i+1)+"案",i);
  let prior=null;
  try{prior=await rpc(13)}catch{/* No printable baseline. */}
  if(prior)await storePair(prior,"一度の分割",-1);
  if(!proof||token!==JSON.stringify(current)||weight!==+$("weight").value)return "表示中の原稿が変わりました。";
  closePlacements();closeChoices();
  const trigger=$("inspectReadings");
  trigger.setAttribute("aria-expanded","true");
  const pane=$("otherPrints");
  pane.classList.add("pooled");pane.classList.toggle("expanded",entries.length===4);
  const tags=[];
  let focusBox=null,overlay=false,which=-1;
  const maps=entries.map(e=>inkMap(e.p.paths[0]));
  const locations=differences(maps);
  text("alternateTitle","分け方と部品を一緒に見直す");
  function showFocus(box){
    focusBox=box;
    drawPixels(image,source.ink,null,box);
    for(const el of tags)el.setAttribute("viewBox",box?[...box,box[2]].join(" "):"0 0 200 200");
    show("otherReset",!!box);
  }
  function colorProofs(){
    pressed("paintMismatch",overlay);
    tags.forEach((el,i)=>differenceTile(el,entries[i].p.paths[0],entries[0].p.paths[0],overlay&&i!==0));
  }
  function cell(title,label){
    const el=make("div","alternate"),h=make("strong"),note=make("small");
    text(h,title);text(note,label);note.dataset.name="";
    const b=make("button","inspectPart");
    b.setAttribute("aria-label",title+"の拡大を切り替える");
    b.onclick=e=>{
      const rect=b.getBoundingClientRect();
      const xy=e.detail===0?[100,100]:[(e.clientX-rect.left)/rect.width*200,(e.clientY-rect.top)/rect.height*200];
      showFocus(focusBox?null:[...xy.map(v=>limit(Math.round(v)-36,0,128)),72]);
    };
    el.append(h,note,b);pane.append(el);return [el,b];
  }
  const [,first]=cell("見本の印字","入力した一字");
  const image=typed(512);first.append(image);
  for(const e of entries){
    const names=e.t.draft.parts.map(v=>v.name),label=names.map(glyph).join("＋");
    const [slot,b]=cell(e.title+"　"+label,names.join(" ／ "));
    const pic=svg("svg",{viewBox:"0 0 200 200","aria-hidden":"true"},b);
    tags.push(pic);
    if(e.p.root===proof.root){
      const tag=make("span","using");text(tag,"この案を使用中");slot.append(tag);
    }else{
      const apply=make("button","applyPart");
      text(apply,e.title+"を使う");
      apply.onclick=()=>task("選んだ二部品の原稿を開いています",async()=>{
        if(!proof||token!==JSON.stringify(current))return "もう一度候補を比べてください。";
        remember();trial=e.id;current=clone(e.t.draft.parts);sync();
        await refresh();
        if(proof?.root!==e.t.kage)throw Error("原稿と試し刷りが異なります。");
        $("readout").scrollIntoView({block:"nearest"});
        return label+"を選びました。「一つ戻す」で変更を取り消せます。";
      });
      slot.append(apply);
    }
  }
  colorProofs();showFocus(null);
  show("contrast",tags.length>1);show("jumpMismatch",locations.length>0);
  text("jumpMismatch","差が大きい場所へ");
  $("jumpMismatch").onclick=()=>{
    which=(which+1)%locations.length;
    const d=locations[which];
    overlay=true;colorProofs();
    showFocus([...[d.cx,d.cy].map(v=>limit(Math.round(v*200/256)-36,0,128)),72]);
    text("jumpMismatch","次の差へ　"+(which+1)+"/"+locations.length);
    text("otherNote","第一案と"+entries[d.idx].title+"で墨の違いが大きい箇所です。見本の点や横画の有無と比べてください。");
  };
  $("paintMismatch").onclick=()=>{overlay=!overlay;colorProofs()};
  const guidance="第一案と同じ向きで組めた候補です。"+(prior?"一度の分割による案が同じ原稿なら重ねて表示しません。":"一度の分割では原稿を作れませんでした。")+" クリックで同じ位置を拡大します。";
  text("otherNote",guidance);
  $("otherReset").onclick=()=>{showFocus(null);text("otherNote",guidance)};
  $("closeChoices").onclick=()=>{closeChoices();trigger.focus()};
  show("alternatives",true);
  $("alternatives").scrollIntoView({block:"start"});
  return "複数の分け方から選んだ原稿を比較中です";
}

async function compareNames(j,trigger){
  const original=clone(current), weight=+$("weight").value;
  const key=JSON.stringify(original);
  const pane=$("otherPrints"), label=labels[scan.axis][j];
  const entries=[{parts:original,print:proof}];
  const seen=new Set([glyph(original[j].name)]);
  for(const alt of scan.parts[j]){
    const name=glyph(alt.placement.name);
    if(seen.has(name))continue;
    const parts=clone(original);
    parts[j]=clone(alt.placement);
    // A candidate may fail to expand, for instance when it contains the
    // forbidden parent. Only show pairs actually printed by the worker.
    let fit, print;
    try{
      fit=await rpc(7,{parts,weight:0});
      print=await rpc(2,{parts:fit.draft.parts,weight});
    }catch{continue;}
    if(fit.draft.parts.some((p,i)=>p.name!==parts[i].name)||fit.kage!==print.root)throw Error("違う部品が含まれます。");
    entries.push({parts:fit.draft.parts,print});seen.add(name);
    if(entries.length>=3)break;
  }
  if(!proof||!current||key!==JSON.stringify(current)||weight!==+$("weight").value)return "組み合わせが変わりました。";
  closePlacements();closeChoices();
  trigger.setAttribute("aria-expanded","true");
  text("alternateTitle",label+"の部品を見比べる");
  const pictures=[];
  let focusBox=null;
  function showFocus(box){
    focusBox=box;
    for(const el of pictures){
      if(el.tagName==="CANVAS")drawPixels(el,source.ink,null,box);
      else el.setAttribute("viewBox",box?[...box,box[2]].join(" "):"0 0 200 200");
    }
    show("otherReset",!!box);
  }
  function makeChoice(caption,note){
    const cell=make("div","alternate");
    const h=make("strong"), small=make("small");
    text(h,caption);text(small,note);
    const button=make("button","inspectPart");
    button.setAttribute("aria-label",caption+"を拡大または縮小");
    button.onclick=e=>{
      const b=button.getBoundingClientRect();
      const center=scan.axis?[[100,55],[100,145]]:[[55,100],[145,100]];
      const xy=e.detail===0?center[j]:[(e.clientX-b.left)/b.width*200,(e.clientY-b.top)/b.height*200];
      showFocus(focusBox?null:[...xy.map(v=>limit(Math.round(v)-36,0,128)),72]);
    };
    cell.append(h,small,button);pane.append(cell);
    return [cell,button];
  }
  const [,button]=makeChoice("見本の印字","入力画像");
  const image=typed(512);button.append(image);pictures.push(image);
  for(const [i,entry] of entries.entries()){
    const p=entry.parts[j], symbol=glyph(p.name);
    const [cell,tile]=makeChoice((i?"別案":"現在")+"　"+symbol,p.name);
    const preview=svg("svg",{viewBox:"0 0 200 200","aria-hidden":"true"},tile);
    for(const index of [1-j,j])inkPath(preview,entry.print.components[index],index===j?color[j]:"#838f88");
    pictures.push(preview);
    if(i===0){
      const tag=make("span");text(tag,"この案を使用中");cell.append(tag);
    }else{
      const apply=make("button","applyPart");
      text(apply,"「"+symbol+"」を使う");
      apply.onclick=()=>task("選んだ部品で組み直しています",async()=>{
        if(!proof||key!==JSON.stringify(current))return "もう一度候補を比べてください。";
        remember();trial=-1;current=clone(entry.parts);sync();
        await refresh();
        if(proof?.root!==entry.print.root)throw Error("比較した原稿と異なります。");
        $("readout").scrollIntoView({block:"nearest"});
        return label+"を「"+symbol+"」に替えました。「一つ戻す」で戻せます。";
      });
      cell.append(apply);
    }
  }
  showFocus(null);
  text("otherNote",entries.length===1?"他の種類の候補がありません。編集欄の辞書も使えます。":
    "色のついた部品が比較する側です。もう一方は同じ部品を使い、両方の位置と大きさを合わせ直しました。別案が正しいとは限りません。");
  $("otherReset").onclick=()=>showFocus(null);
  $("closeChoices").onclick=()=>{closeChoices();trigger.focus();};
  show("alternatives",true);
  const shareable=source.sample&&trial===0&&scan.inspection&&weight===0;
  if(shareable){
    try{history.replaceState(null,"","#"+hex(source.exclude)+"/"+(j+1));}catch{}
  }
  const section=shareable&&innerWidth>740?$("readout"):$("alternatives");
  section.scrollIntoView({block:"start"});
  return "印字と部品を比較中です";
}

function closePlacements(){
  show("placements",false);
  $("positions").replaceChildren();
  pressed("inspectGap",false);
}
async function comparePlaces(){
  closeChoices();
  const parts=clone(current), origin=trial, weight=+$("weight").value;
  const pane=$("positions");
  const cards=[{label:"いまの配置",parts,draw:proof,origin}];
  for(const [op,label] of [[9,"つながりを推定"],[3,"すき間を優先"]]){
    const fit=await rpc(op,{parts,weight:0});
    const draw=await rpc(2,{parts:fit.draft.parts,weight});
    if(fit.draft.parts.some((v,i)=>v.name!==parts[i].name))throw Error("選んだ部品と異なる候補です。");
    cards.push({label,draw,parts:fit.draft.parts,origin:-1});
  }
  closePlacements();
  if(!scan||!proof||JSON.stringify(parts)!==JSON.stringify(current))return "配置が変わったので再度比べてください。";
  const marker=cards.flatMap(s=>[s.draw.review[0],s.draw.review[2]]).find(c=>c.near)?.near;
  function highlight(){
    for(const [i,s] of cards.entries()){
      const on=proof?.root===s.draw.root;
      const cell=pane.children[i],button=cell.querySelector("button");
      cell.classList.toggle("selected",on);
      button.disabled=on;
      text(button,on?"この配置を使用中":"この配置を使う");
    }
  }
  for(const [index,entry] of cards.entries()){
    const card=make("div","position");
    const title=make("h3");
    const prefix=make("span");
    text(prefix,"0"+(index+1));
    const equal=cards.slice(0,index).findIndex(q=>q.draw.root===entry.draw.root);
    title.append(prefix,entry.label);
    if(equal>=0){const match=make("small");text(match,"0"+(equal+1)+"と同じ");title.append(match);}
    card.append(title);
    const pair=make("div","duet");
    for(const j of [0,2]){
      const block=make("div");
      const preview=svg("svg",{viewBox:"0 0 200 200","aria-hidden":"true"},block);
      if(j===0)entry.draw.components.forEach((d,i)=>inkPath(preview,d,color[i]));
      else inkPath(preview,entry.draw.paths[j],black);
      const detail=make("span"),review=entry.draw.review[j];
      const alarm=review.hidden?"部品が見えない":review.outside?"枠外に墨":review.overlap?"重なり":review.adjacent?"隣接":"すき間";
      text(detail,(j===0?"明朝":"ゴシック")+"　"+alarm);
      if(review.hidden||review.outside||review.near)detail.className="notice";
      block.append(detail);pair.append(block);
    }
    const apply=make("button");apply.setAttribute("aria-label",entry.label+"を使う");
    apply.onclick=()=>task("選んだ案を反映中",async()=>{
      remember();trial=entry.origin;current=clone(entry.parts);sync();
      await refresh(true);if(proof)highlight();
      return entry.label+"に切り替えました";
    });
    card.append(pair,apply);pane.append(card);
  }
  const anchor=$("inspectGap");
  show(anchor,!!marker);
  anchor.onclick=()=>{
    if(!marker)return;
    const enlarge=anchor.getAttribute("aria-pressed")!=="true";
    const [x,y]=marker;
    for(const v of all("#positions svg")){
      v.setAttribute("viewBox",enlarge?[limit(x-32,0,136),limit(y-32,0,136),64,64].join(" "):"0 0 200 200");
    }
    text(anchor,enlarge?"字全体に戻す":"境目を拡大");pressed("inspectGap",enlarge);
  };
  text(anchor,"境目を拡大");
  text("placementTitle",parts.map(p=>"「"+glyph(p.name)+"」").join("と")+"をどこまで寄せるか");
  const comparing=source.sample?.char;
  const examples={
    "排":"手偏の横画と「非」の左端を比べます。元のKAGEで接していても、ここでは離したほうが読みやすいかもしれません。",
    "鮮":"左の魚と右の羊の境目を比べます。推定した案では明朝の画が近づき、元のKAGEにはなかった隣接が生まれます。"
  };
  text("placementNote",(origin===0&&$("ranking").value==="1"&&weight===0&&examples[comparing])||"重なりと隣接を確かめ、意図したつながりを残す案を選びます。");
  $("closePlacements").onclick=()=>{closePlacements();$("comparePlaces")?.focus();};
  highlight();
  show("placements",true);
  $("placements").scrollIntoView({block:"nearest"});
  return "配置を比較中です";
}

function connections(){
  const pane=$("contacts");
  pane.replaceChildren();
  const titles=["明朝","生成案","ゴシック"];
  const lead=make("strong");
  lead.textContent="部品の境界";
  pane.append(lead);
  let near=0,risk=0;
  proof.review.forEach((check,j)=>{
    if(check.hidden||check.outside){
      const issue=make("span","alert");
      issue.textContent=titles[j]+(check.hidden?"　見えない部品":"　枠の外に墨");
      pane.append(issue);
      risk++;
    }
    if(!check.near)return;
    const b=make("button");
    b.textContent=titles[j]+(check.overlap?"　重なり":"　隣接")+"を拡大";
    b.onclick=()=>{$("lens").value="";focus(...check.near);$("results").scrollIntoView({block:"start"});};
    pane.append(b);near++;
  });
  const note=make("span");
  note.textContent=near?"二部品が接する場所です。意図したつながりかを見てください。":risk?"枠や縮尺を確認してください。":"三つの描画で、二部品の墨にすき間があります。";
  const compare=make("button");compare.id="comparePlaces";text(compare,"配置を比べる");compare.setAttribute("aria-controls","placements");
  compare.onclick=()=>task("同じ二部品で画間を比較中",comparePlaces);
  pane.append(note,compare);show("contacts",true);
}
function describe(){
  reportMethod();connections();
  const [a,b]=current.map(q=>glyph(q.name));
  const parts=(scan.axis?"上下":"左右")+"　"+a+" ＋ "+b;
  text("partsTitle",parts);
  const t=scan.trials[trial];
  const warn=t&&t.fitted.iou<.6;
  const flagged=inspectReadout();
  $("readout").dataset.kind=(warn||flagged)?"check":"read";
  const manual=scan.byHand?"手動分割。":"";
  const fit=t?"明朝の標準で印字との重なりは"+format(t.fitted.iou)+"。":"配置を編集中です。";
  let hint=warn?"分割と部品を確認してください。":"重なりだけで部品の正しさは決まりません。";
  if(source.sample?.note&&t)hint=source.sample.note;
  text("summary",manual+fit+hint);
  text("assembly",a+" ＋ "+b+"　"+(scan.axis?"上下":"左右"));
  text("mode",scan.byHand?"塗り直し":scan.axis?"上下":"左右");
  text("strokes",proof.strokes+"画　／　参照定義 "+Object.keys(proof.dependencies).length+"件");
  text("root",proof.root.replace("$","$\n"));
  show("reveal",!!source.sample);
  if(source.sample){
    const expected=source.sample.parts;
    const right=source.sample.axis===scan.axis;
    const exact=right&&current.every((p,i)=>p.name===expected[i]);
    const broad=right&&current.every((p,i)=>glyph(p.name)===glyph(expected[i]));
    const info=exact?"部品名まで同じです。位置や寸法は推定しています。":broad?"種類と並びは同じです。枝番または参照の版が違います。":"種類または並びが違います。";
    text("expected","グリフウィキの定義は"+(source.sample.axis?"上下":"左右")+"に "+expected.join(" ＋ ")+"。"+info+" この照合に使う名前は推定器に渡しません。");
  }
}
function thumbnails(){
  for(const [i,c] of controls.entries()){
    c.svg.replaceChildren();
    inkPath(c.svg,proof.components[1-i],"#c8d0c9");
    inkPath(c.svg,proof.components[i],color[i]);
  }
}
function forgetPrint(){
  closePlacements();closeChoices();show("attention",false);show("recovery",false);
  proof=null;saved=null;latest++;
  $("studio").removeAttribute("href");
  $("root").replaceChildren();
  show("draft",false);text("feedback","");
  enable();
}
async function refresh(keepComparison=false){
  closeChoices();show("attention",false);
  if(!keepComparison)closePlacements();
  const n=++latest;
  const req={parts:clone(current),weight:+$("weight").value};
  proof=null;enable();
  $("studio").removeAttribute("href");
  try{
    const candidate=await rpc(2,req);
    if(n!==latest)return;
    proof=candidate;
    markMenu();describe();drawGlyphs();thumbnails();links();
    show("draft",true);show("readout",true);
    text("feedback","");problem("");
    resultVersion++;
    $("draft").dataset.revision=String(resultVersion);
  }catch(e){
    if(n!==latest)return;
    forgetPrint();drawGlyphs();show("readout",false);show("contacts",false);
    problem(e);
  }finally{enable();}
}
function within(rect,j,desired){
  // KAGE may put the placement frame outside the visible em.
  const opposite=rect[(j+2)%4];
  const low=Math.max(-160,opposite+(j<2?-420:12));
  const high=Math.min(360,opposite+(j<2?-12:420));
  return limit(Math.round(desired),low,high);
}
function remember(){
  if(!current)return;
  const old=undo.at(-1);
  if(old&&old.trial===trial&&JSON.stringify(old.parts)===JSON.stringify(current))return;
  undo.push({trial,parts:clone(current)});
  if(undo.length>60)undo.shift();
  enable();
}
function setTrial(index){
  trial=index;
  current=clone(scan.trials[index].draft.parts);
  sync();
  return refresh();
}
function sync(){
  $("trial").value=String(trial);
  controls.forEach((c,i)=>{
    const value=current[i];
    if(!Array.from(c.sel.options).some(o=>o.value===value.name)){
      add(c.sel,value.name,glyph(value.name)+"　"+value.name);
      c.placements.set(value.name,clone(value));
    }
    c.sel.value=value.name;
    const title=labels[scan.axis][i]+"の部品";
    text(c.name,title+"　"+glyph(value.name));
    c.sel.setAttribute("aria-label",title+"を選ぶ");
    c.sel.parentElement.querySelector("[aria-controls=alternatives]")?.remove();
    c.sel.after(compareButton(i,true));
    c.svg.setAttribute("aria-label",title+"を移動する");
    c.query.setAttribute("aria-label",title+"を辞書で探す");
    c.fields.forEach(([range,num],j)=>{
      range.value=num.value=String(value.rect[j]);
      for(const field of [range,num])field.setAttribute("aria-label",title+"の"+["左","上","右","下"][j]+"端"+(field===num?"の数値":""));
    });
  });
}
function updateBox(i,box){
  if(!scan)return;
  trial=-1;current[i].rect=box;
  sync();
  queueRefresh();
}
let frame=0;
function queueRefresh(){
  if(frame)return;
  frame=requestAnimationFrame(()=>{frame=0;if(scan&&current)refresh();});
}
function moving(el,start,move,end){
  let pid=null;
  const at=e=>{
    const r=el.getBoundingClientRect();
    return [limit((e.clientX-r.left)/r.width,0,1),limit((e.clientY-r.top)/r.height,0,1)];
  };
  el.onpointerdown=e=>{
    if(working||pid!==null||e.button!==0)return;
    e.preventDefault();el.setPointerCapture(e.pointerId);pid=e.pointerId;
    start(at(e));
  };
  el.onpointermove=e=>{if(pid===e.pointerId)move(at(e));};
  el.onlostpointercapture=el.onpointercancel=el.onpointerup=e=>{
    if(pid===e.pointerId){pid=null;end();}
  };
}
function translate(rect,dx,dy){
  const [l,t,r,b]=rect;
  const x=limit(Math.round(dx),-160-l,360-r);
  const y=limit(Math.round(dy),-160-t,360-b);
  return [l+x,t+y,r+x,b+y];
}
function swap(i,place){
  remember();trial=-1;
  current[i]=clone(place);
  sync();
  return refresh();
}
function manualLookup(i,c){
  if(working||!scan)return;
  const val=c.query.value.trim().toLowerCase();
  const code=/^u[0-9a-f]{4,6}(?:-[a-z0-9-]+)?(?:@[1-9][0-9]*)?$/.test(val)?parseInt(val.slice(1).split(/[-@]/)[0],16):
    Array.from(val).length===1?val.codePointAt(0):0;
  if(!code||code>0x10ffff){text(c.notice,"部品一字か、u5fc4-01 のような名前を指定してください。");return;}
  task("辞書を検索中",async()=>{
    try{
      const items=await rpc(4,{slot:i,scalar:code});
      for(const item of items){
        if(c.placements.has(item.name))continue;
        add(c.sel,item.name,glyph(item.name)+"　"+item.name);
        c.placements.set(item.name,item);
      }
      const place=/^u[0-9a-f]/.test(val)?items.find(t=>t.name===val):items[0];
      if(!place){text(c.notice,"その部品名や版は辞書にありません。原稿はそのままです。");return "部品名を確認してください";}
      await swap(i,place);
      text(c.notice,"辞書に"+items.length+"件。ほかの形や版は選択欄の末尾にもあります。");
    }catch(e){text(c.notice,e.message);}
  });
}
function createEditor(){
  for(const [i,el] of all(".chooser").entries()){
    const bar=make("div","formbar"), name=make("b",i?"second":"first"), sel=make("select");
    bar.append(name,sel);
    const body=make("div","partbody");
    const diagram=svg("svg",{class:"component",viewBox:"0 0 200 200",tabindex:"0",role:"group"},body);
    const coords=make("div","coords");
    const fields=["左","上","右","下"].map((title,j)=>{
      const label=make("label"),rs=make("input"),num=make("input");
      rs.type="range";num.type="number";
      for(const f of [rs,num]){f.min="-160";f.max="360";f.step="1";}
      label.append(title,rs,num);coords.append(label);
      rs.onpointerdown=rs.onkeydown=()=>remember();
      const change=target=>{
        const val=target.valueAsNumber;
        if(!Number.isFinite(val)){sync();return;}
        const b=current[i].rect.slice();
        b[j]=within(b,j,val);
        updateBox(i,b);
      };
      rs.oninput=()=>change(rs);
      num.onchange=()=>{remember();change(num);};
      return [rs,num];
    });
    body.append(coords);
    const help=make("small");
    text(help,"図をドラッグするか矢印キーで動かせます。");
    const own=make("div","own"),query=make("input"),find=make("button"),notice=make("small");
    query.placeholder=i?"例　口":"例　忄";query.autocomplete="off";query.spellcheck=false;query.maxLength=128;
    text(find,"辞書から選ぶ");notice.setAttribute("role","status");
    own.append(query,find,notice);
    el.append(bar,body,help,own);
    const c={name,sel,svg:diagram,fields,query,notice,placements:new Map()};
    controls.push(c);
    sel.onchange=()=>swap(i,c.placements.get(sel.value));
    find.onclick=()=>manualLookup(i,c);
    query.onkeydown=e=>{if(e.key==="Enter"&&!e.isComposing)manualLookup(i,c);};
    let origin=null;
    moving(diagram,p=>{if(scan){remember();origin=[p,current[i].rect.slice()];}},
      p=>{if(origin&&!working)updateBox(i,translate(origin[1],(p[0]-origin[0][0])*200,(p[1]-origin[0][1])*200));},
      ()=>{origin=null;});
    diagram.onkeydown=e=>{
      const xy={ArrowUp:[0,-1],ArrowDown:[0,1],ArrowLeft:[-1,0],ArrowRight:[1,0]}[e.key];
      if(!xy||!scan||working)return;
      e.preventDefault();remember();
      updateBox(i,translate(current[i].rect,...xy.map(v=>v*(e.shiftKey?5:1))));
    };
  }
  $("trial").onchange=()=>{const i=Number($("trial").value);if(i>=0){remember();setTrial(i);}};
  $("reset").onclick=()=>{remember();setTrial(0);};
  $("undo").onclick=()=>{const t=undo.pop();if(t){trial=t.trial;current=t.parts;sync();refresh();}};
  $("fit").onclick=()=>task("二部品の配置を調整中",async()=>{
    const fitted=await rpc(+$("criteria").value,{parts:current,weight:0});
    remember();trial=-1;current=clone(fitted.draft.parts);sync();
    await refresh();
    const advice=fitted.strength==null?"":fitted.strength<1?"つながりを残しやすい配置。":"すき間を取りやすい配置。";
    return advice+"標準の重なり　"+format(fitted.initial.iou)+" → "+format(fitted.fitted.iou);
  });
}

function keyPen(){
  const el=$("pen"),ctx=get2(el);
  const erase=()=>ctx.clearRect(0,0,512,512);
  $("clear").onclick=erase;
  ctx.strokeStyle="#102427";ctx.lineWidth=23;ctx.lineCap=ctx.lineJoin="round";
  let last;
  const paint=p=>{
    ctx.beginPath();ctx.moveTo(last[0]*512,last[1]*512);
    ctx.lineTo(p[0]*512,p[1]*512);ctx.stroke();last=p;
  };
  moving(el,p=>{last=p;paint([p[0]+.0001,p[1]]);},paint,()=>{});
  $("hand").onclick=()=>read({ink:toInk(el),label:"手書き",exclude:0},true);
}
function recolor(){
  const el=$("assign");
  const select=i=>{
    brush=i;pressed("toA",i===0);pressed("toB",i===1);
  };
  $("toA").onclick=()=>select(0);$("toB").onclick=()=>select(1);
  let last=null;
  const redraw=()=>drawPixels(el,source.ink,assignment);
  const paint=p=>{
    if(!scan||!last||working)return;
    const r=+$("brush").value;
    const m=limit(Math.ceil(Math.hypot(last[0]-p[0],last[1]-p[1])*128),1,182);
    for(let j=0;j<=m;j++){
      const x=(last[0]+(p[0]-last[0])*j/m)*128, y=(last[1]+(p[1]-last[1])*j/m)*128;
      for(let b=Math.max(0,Math.floor(y-r));b<Math.min(128,y+r);b++){
        for(let a=Math.max(0,Math.floor(x-r));a<Math.min(128,x+r);a++){
          if((b+.5-y)**2+(a+.5-x)**2>r*r)continue;
          const k=b*128+a;assignment[k]=brush?0:source.ink[k];
        }
      }
    }
    last=p;redraw();
  };
  moving(el,p=>{
    if(!scan||working)return;
    assigns.push(assignment.slice());if(assigns.length>40)assigns.shift();
    last=p;paint(p);enable();
  },paint,()=>{last=null;});
  $("backSplit").onclick=()=>{if(assigns.length){assignment=assigns.pop();redraw();enable();}};
  $("clearSplit").onclick=()=>{assignment=Uint8Array.from(scan.ink);assigns=[];redraw();enable();};
  $("useSplit").onclick=()=>task("塗り直した部品を照合中",async()=>{
    const res=await rpc(5,{pixels:assignment});
    res.byHand=true;
    await install(res);$("ranking").value="1";
    return "指定した分割で組み直しました";
  });
}
function toInk(pic){
  const c=typed(128),ctx=get2(c);
  ctx.fillStyle="#fff";ctx.fillRect(0,0,128,128);
  const n=Math.max(pic.width,pic.height);
  const w=pic.width*128/n,h=pic.height*128/n;
  ctx.imageSmoothingEnabled=true;ctx.imageSmoothingQuality="high";
  ctx.drawImage(pic,(128-w)/2,(128-h)/2,w,h);
  const data=ctx.getImageData(0,0,128,128).data;
  const ink=new Uint8Array(16384);
  for(let j=0;j<ink.length;j++){
    const at=4*j;
    ink[j]=255-Math.round(.299*data[at]+.587*data[at+1]+.114*data[at+2]);
  }
  return ink;
}
function useLetter(){
  const char=$("letter").value.trim();
  if(Array.from(char).length!==1 || !/\p{Script=Han}/u.test(char)){problem("漢字を一字だけ入れてください。");return;}
  const layer=typed(512),ctx=get2(layer);
  const fonts=getComputedStyle(document.documentElement).getPropertyValue($("type").value==="sans"?"--sans":"--serif");
  ctx.font="480px "+fonts;
  ctx.textBaseline="alphabetic";ctx.textAlign="left";
  const m=ctx.measureText(char);
  ctx.fillStyle="#000";
  ctx.fillText(char,(512+m.actualBoundingBoxLeft-m.actualBoundingBoxRight)/2,(512+m.actualBoundingBoxAscent-m.actualBoundingBoxDescent)/2);
  read({ink:toInk(layer),label:"端末の「"+char+"」",exclude:char.codePointAt(0)},true);
}
function useImage(file){
  if(working||!file||!ready)return;
  task("画像を確認中",async()=>{
    if(!["image/png","image/jpeg","image/webp"].includes(file.type)||file.size>12*1024*1024)
      throw Error("12MB以内のPNG・JPEG・WebP画像を選んでください。");
    let pic;
    try{pic=await createImageBitmap(file);}
    catch{throw Error("画像を開けません。別のファイルを試してください。");}
    let ink;
    try{
      if(Math.min(pic.width,pic.height)<32||pic.width*pic.height>24000000)
        throw Error("縦横とも32px以上、合計2,400万画素以下の画像にしてください。");
      ink=toInk(pic);
    }finally{pic.close();}
    return process({ink,label:"読み込んだ画像",exclude:0},true);
  });
}
function handoff(){
  $("choose").setAttribute("aria-controls","custom");
  $("choose").setAttribute("aria-expanded","false");
  $("choose").onclick=()=>{
    const open=$("custom").hidden;
    show("custom",open);
    $("choose").setAttribute("aria-expanded",String(open));
    text($("choose").querySelector("span"),open?"−":"＋");
  };
  $("print").onclick=useLetter;
  $("letter").onkeydown=e=>{if(e.key==="Enter"&&!e.isComposing)useLetter();};
  $("pick").onclick=()=>$("file").click();
  $("file").onchange=e=>{useImage(e.target.files[0]);e.target.value="";};
  const zone=$("drop");
  zone.ondragover=e=>{e.preventDefault();zone.classList.add("over");};
  zone.ondragleave=()=>zone.classList.remove("over");
  zone.ondrop=e=>{e.preventDefault();zone.classList.remove("over");useImage(e.dataTransfer.files[0]);};
  window.addEventListener("dragover",e=>{if(e.dataTransfer?.types.includes("Files"))e.preventDefault();});
  window.addEventListener("drop",e=>{if(e.dataTransfer?.types.includes("Files"))e.preventDefault();});
  keyPen();recolor();
}
function example(sample){
  return {ink:Uint8Array.from(atob(sample.ink),c=>c.charCodeAt(0)),label:"見本「"+sample.char+"」",sample,exclude:sample.char.codePointAt(0)};
}
async function install(data){
  scan=data;zoom=null;assigns=[];undo=[];assignment=Uint8Array.from(scan.ink);
  $("lens").value="";
  $("reveal").open=false;$("divide").open=false;
  const selector=$("trial");selector.replaceChildren();
  scan.trials.forEach((q,i)=>{
    const names=q.draft.parts.map(p=>glyph(p.name)).join("・");
    add(selector,i,(i===0?"第一案":String(i+1)+"案")+"　"+names+"　"+format(q.fitted.iou));
  });
  add(selector,-1,"手直し中").disabled=true;
  for(const [i,c] of controls.entries()){
    c.sel.replaceChildren();c.query.value="";c.placements.clear();text(c.notice,"");
    const title=labels[scan.axis][i]+"の部品";
    text(i?"toB":"toA",title);
    for(const v of scan.parts[i]){
      const name=v.placement.name;
      add(c.sel,name,glyph(name)+"　"+name);
      c.placements.set(name,v.placement);
    }
  }
  drawPixels($("assign"),source.ink,assignment);
  show("parts",true);
  await setTrial(0);
}
async function process(input,newImage){
  if(newImage)$("axis").value="0";
  source=input;
  if(frame){cancelAnimationFrame(frame);frame=0;}
  undo=[];assigns=[];scan=null;current=null;zoom=null;
  forgetPrint();show("readout",false);show("contacts",false);show("parts",false);show("replay",false);
  $("lens").value="";
  text("label",input.label);text("mode","分割前");
  text("sourceCaption",input.sample?"しっぽり明朝":input.label);
  text("marks","同じ原稿を使う");text("assembly","二つの部品");
  text("guide","入力の画像は外部へ送られません。");
  for(const b of all("#examples button"))b.setAttribute("aria-pressed",String(input.sample?.char===b.textContent));
  const target=input.sample?"#"+hex(input.exclude)+($("ranking").value==="12"?"/pool":""):"#top";
  try{history.replaceState(null,"",target);}catch{/* Local-file browsing may disallow changing the hash. */}
  drawGlyphs();
  const t=performance.now();
  try{
    const data=await rpc(Number($("ranking").value),{pixels:input.ink,layout:Number($("axis").value),exclude:input.exclude});
    await install(data);
  }catch(e){show("replay",true);throw e;}
  return "端末内で推定　"+((performance.now()-t)/1000).toFixed(2)+"秒　／　"+spec.count.toLocaleString("ja-JP")+"部品";
}
function read(input,newImage=false){
  if(!ready||!input)return;
  return task("印字を分け、部品を試し刷りしています",()=>process(input,newImage));
}
async function start(){
  const [hash,side]=location.hash.slice(1).toLowerCase().split("/");
  const first=spec.samples.find(m=>hex(m.char.codePointAt(0))===hash)||spec.samples[0];
  if(side==="pool")$("ranking").value="12";
  for(const sample of spec.samples){
    const b=make("button");text(b,sample.char);b.setAttribute("aria-label","見本の"+sample.char);
    b.setAttribute("aria-pressed",String(first===sample));
    b.onclick=()=>read(example(sample),true);
    $("examples").append(b);
  }
  inspect();createEditor();handoff();exporting();enable();
  if(spec.extras){
    text("variantsHelp","部品を一字で検索すると、同じ部品の別の形も選べます。u5203-g02 や u8a01-01@3 のように枝番や版を指定できます。細い部品が枠に収まらないときは外側の端を保って縮めます。追加の形は"+spec.extras.toLocaleString("ja-JP")+"件。版の指定がある"+spec.revisions.toLocaleString("ja-JP")+"件を含みます。");
    show("variantsHelp",true);
  }
  $("inspectReadings").onclick=()=>task("同じ印字から一字ずつ組んでいます",compareReadings);
  $("reread").onclick=()=>task("分け方を変えて、もう一度組んでいます",async()=>{
    $("ranking").value="12";await process(source,false);
    if(proof)return compareReadings();
  });
  $("axis").onchange=$("ranking").onchange=$("replay").onclick=()=>read(source);
  source=example(first);text("label",source.label);drawGlyphs();
  const mega=Math.ceil(spec.pack.size/1e6);
  await task("描画エンジンと約"+mega+"MBの部品辞書を確認中",async()=>{
    let blob;
    if(local)blob=URL.createObjectURL(new Blob([local.worker],{type:"text/javascript"}));
    worker=new Worker(blob||spec.worker,{name:"moji-reader"});
    worker.onmessage=e=>{
      const {id,error,result}=e.data,q=pending.get(id);
      if(!q)return;
      pending.delete(id);
      if(error)q.reject(new Error(error));else q.resolve(result);
    };
    worker.onerror=()=>{
      for(const q of pending.values())q.reject(new Error("推定器を起動できません。新しいブラウザでお試しください。"));
      pending.clear();ready=false;
    };
    try {
      const {wasm,pack,count,bytes,extras}=spec;
      await rpc(0,{spec:{wasm,pack,count,bytes,extras},local:local?{wasm:local.wasm,pack:local.pack}:null});
      ready=true;
    } finally{
      if(blob)URL.revokeObjectURL(blob);
      local=null;
    }
    text("state","印字を分け、部品を試し刷りしています");
    return process(source,true);
  });
  if(proof&&first.char===source.sample?.char&&hash===hex(source.exclude)&&side==="pool"&&scan.recovery){
    await task("一字の候補を組んでいます",compareReadings);
  }
  if(proof&&first.char===source.sample?.char&&hash===hex(source.exclude)&&/^[12]$/.test(side)){
    const j=Number(side)-1;
    const button=controls[j].sel.parentElement.querySelector("[aria-controls=alternatives]");
    await task("別の部品を組んで試し刷りしています",()=>compareNames(j,button));
  }
}
start().catch(problem);
})();
