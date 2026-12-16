"use strict";
(() => {
const spec = /*SPEC*/;
let local = /*INLINE*/;
const $ = (id) => document.getElementById(id);
const decode = new TextDecoder(), encode = new TextEncoder();
const NS = "http://www.w3.org/2000/svg";
const cuts = {Light: "細字", Regular: "標準", Medium: "中太"};
const forms = {ttf: "TTF", otf: "CFF"};
const variants = {Original:"従来のまま", Book:"筆端", BookFrame:"囲みの足", BookCombined:"筆端と囲みの足"};
const scales = {letter: "全体", detail: "細部", micro: "さらに拡大"};
const modes = {outside:"外まで測る", pair:"二点間を測る"};
const special = {
  u91cf: ["量　右下の足と鱗", "「里」の右足と、その下の横画の鱗が近づくところ。足の出方を変えると、間の白はどう変わるでしょう。"],
  u8f29: ["輩　左下の白", "「車」の左足を見ます。外から入る白が、足元をくぐって縦画まで届くかを比べてください。"],
  u571b: ["圛　外枠の中の通り道", "外の囲みは閉じたままです。内側の二点を結んで比べます。中太に切り替えると、標準で開いた道が閉じます。"],
  u2752b: ["画の先が、ほとんど接する字", "印字の警告は標準で消えました。右の囲みの中で、鱗と縦画の間を測ります。先の丸みが変わっても、通れる幅は同じです。"],
  u93a7: ["鎧　右下の囲み", "「豆」の左足と、その下の点の間を測ります。足と筆端の両方が変わる中太も比べてください。"],
  u21215: ["同じ字の二つの印", "囲みの中の二か所。通り道が変わると、幅を決める位置も左右に移動します。印を切り替えて比べてください。"],
};
const topPicks = ["u91cf","u8f29","u571b","u2752b","u93a7"];
let proof, probe, current, start, end, activePoint, pending=false;
const first = () => ({key:"u91cf", cut:"Regular", fmt:"ttf", index:0, zoom:"detail", marks:true});
const get = () => proof.cases[current.key];
const site = () => get().sites[current.index];
const label = () => current.cut + "/" + current.fmt;
const thumb = (name) => proof.cases[name].paths["Regular/ttf"][1];
const cp = (key) => "U+"+key.slice(1).toUpperCase();
const button = (name, action) => {
  const el = document.createElement("button");
  el.type="button";
  el.textContent=name;
  el.addEventListener("click",action);
  return el;
};
function svg(tag, attrs={}, parent=null) {
  const el=document.createElementNS(NS,tag);
  for (const [k,v] of Object.entries(attrs)) el.setAttribute(k,v);
  if(parent) parent.append(el);
  return el;
}
function layer(parent, [em,asc,d]) {
  const s=1000/em;
  svg("path",{d, transform:"matrix("+[s,0,0,-s,0,asc*s].join(" ")+")"},parent);
}
function preview(glyph) {
  const g=svg("svg",{viewBox:"-20 -20 1040 1040","aria-hidden":"true"});
  layer(g,glyph);
  return g;
}
function makeSet(el, values, fn) {
  el.replaceChildren();
  for(const [key,title] of Object.entries(values)){
    const b=button(title,()=>fn(key));
    b.dataset.value=key;
    el.append(b);
  }
}
function select(el,val) {
  for(const b of el.children) b.setAttribute("aria-pressed",String(b.dataset.value===String(val)));
}
function setPoint(index) {
  current.index=index;
  start=site().start.slice();
  end=site().end?.slice()||null;
  activePoint="start"; pending=false;
}
function choose(key,index=0) {
  current.key=key;
  setPoint(index);
  const row=get();
  $("glyph").value=key;
  const info=special[key]||[row.character+"　画の間の白", "上のボタンで太さや輪郭の形式を切り替え、白の通り道が同じように残るかを比べてください。"];
  $("topic").textContent=info[0];
  $("tip").textContent=info[1];
  $("unicode").textContent=cp(key);
  $("name").textContent=row.name;
  select($("picks"),key);
  select($("all"),key);
  const points=row.sites.map((_,i)=>"印 "+(i+1));
  $("points").hidden=points.length<2;
  makeSet($("points"),points,(i)=>{setPoint(+i);draw()});
}
function validPoint(a) {
  return a.length===2&&a.every(x=>Number.isFinite(x)&&x>=-100&&x<=1100);
}
function parse() {
  const hash=location.hash.slice(1).split("/");
  if(hash[0]&&!Object.hasOwn(proof.cases,hash[0])) return false;
  current=first();
  if(hash[0]) current.key=hash[0];
  if(Object.hasOwn(cuts,hash[1])) current.cut=hash[1];
  if(Object.hasOwn(forms,hash[2])) current.fmt=hash[2];
  const n=Number(hash[3]||1);
  if(Number.isInteger(n)&&get().sites[n-1]) current.index=n-1;
  if(Object.hasOwn(scales,hash[4])) current.zoom=hash[4];
  current.marks=hash[5]!=="off";
  choose(current.key,current.index);
  if(hash[6]){
    const a=hash[6].split(",").map(Number);
    if((a.length===2||a.length===4)&&validPoint(a.slice(0,2))&&(a.length===2||validPoint(a.slice(2,4)))) {
      start=a.slice(0,2); end=a.length===4?a.slice(2):null;
    }
  }
  return true;
}
const same = (a,b) => JSON.stringify(a)===JSON.stringify(b);
function custom() {return !same(start,site().start)||!same(end,site().end)}
function targetUrl() {
  const {key,cut,fmt,index,zoom,marks}=current;
  const items=[key,cut,fmt,index+1,zoom,marks?"on":"off"];
  if(custom()) items.push(start.concat(end||[]).join(","));
  return "#"+items.join("/");
}
async function asset(key){
  let bytes;
  if(local) bytes=Uint8Array.from(atob(local[key]),c=>c.charCodeAt(0));
  else {
    const response=await fetch(spec[key].file,{credentials:"omit",cache:"no-cache"});
    if(!response.ok)throw Error("データの取得に失敗しました。");
    bytes=new Uint8Array(await response.arrayBuffer());
  }
  if(bytes.length!==spec[key].size) throw Error("ファイルの大きさが一致しません。");
  if(crypto.subtle) {
    const digest=await crypto.subtle.digest("SHA-256",bytes);
    const sum=Array.from(new Uint8Array(digest),v=>v.toString(16).padStart(2,"0")).join("");
    if(sum!==spec[key].hash) throw Error("ファイルの内容が異なります。再読み込みしてください。");
  }
  return bytes;
}
function measure([units,ascent,d]){
  const entry={paths:[d],units,ascent,start,end,tolerance:proof.tolerance,maximum:proof.maximum};
  const bytes=encode.encode(JSON.stringify(entry));
  const ptr=probe.prepare(bytes.length);
  if(!ptr) throw Error("輪郭データが大きすぎます。");
  new Uint8Array(probe.memory.buffer,ptr,bytes.length).set(bytes);
  const n=probe.run();
  const out=JSON.parse(decode.decode(new Uint8Array(probe.memory.buffer,probe.output(),n)));
  if(out.error) throw Error("測定の上限を超えました。別の点をお試しください。");
  return out;
}
const isNeck=v=>v.limit==="neck"&&v.diameter>proof.tolerance*2;
const measured=v=>isNeck(v)||v.limit==="separated";
const display=v=>{
  if(v.limit==="ink")return "墨の中";
  if(v.limit==="neck"&&!isNeck(v))return "接触付近";
  return (v.limit==="at_least"?"≥ ":"")+v.diameter.toFixed(2);
};
const centroid=([a,b])=>[(a[0]+b[0])/2,(a[1]+b[1])/2];
function where(v){
  if(isNeck(v))return centroid(v.witness);
  if(v.limit==="start"||v.limit==="end")return v.witness[0];
  return null;
}
function framing(results) {
  const actual=results.map(where);
  const reference = site().volumes["Regular/ttf"];
  const focus=actual[1]||actual[0]||(!custom()&&where(reference[1]))||start;
  if(current.zoom==="letter")return results.map(()=>[-30,-30,1060,1060]);
  const width=current.zoom==="detail"?238:72;
  const distance=actual[0]&&actual[1]?Math.hypot(...actual[1].map((x,i)=>x-actual[0][i])):0;
  const centre=distance>0?centroid(actual):focus;
  return results.map((v,i)=>{
    const [x,y]=distance>width*.53?actual[i]:centre;
    return [x-width/2,y-width*.37,width,width*.74];
  });
}
function point(g,p,r,to=false){
  if(!p)return;
  const [cx,cy]=p;
  svg("circle",{cx,cy,r,"class":"point"+(to?" to":""),"stroke-width":r*.23},g);
}
function renderPlate(el,glyph,result,frame){
  const [x,y,w,h]=frame, line=w/330;
  const zoom=current.zoom!=="letter";
  const canvas=svg("svg",{viewBox:frame.join(" "),role:"img","aria-label":"輪郭。"+display(result)});
  layer(canvas,glyph);
  if(current.marks){
    const p=where(result);
    if(p){
      const [cx,cy]=p;
      const [a,b]=result.witness;
      svg("circle",{cx,cy,r:result.diameter/2,"class":"target","stroke-width":Math.min(result.diameter*.13,line)},canvas);
      if(isNeck(result)){
        svg("line",{x1:a[0],y1:a[1],x2:b[0],y2:b[1],"class":"ridge","stroke-width":Math.min(result.diameter*.16,1.4*line)},canvas);
        for(const [cx,cy] of [a,b])svg("circle",{cx,cy,r:Math.min(result.diameter*.125,2*line),"class":"dot"},canvas);
      }
      if(!zoom||result.diameter<w*.046){
        svg("circle",{cx,cy,r:Math.max(8*line,result.diameter/2+4*line),"class":"locator","stroke-width":line,"stroke-dasharray":[3*line,1.7*line].join(" ")},canvas);
      }
    }
    point(canvas,start,w*.012);
    point(canvas,end,w*.012,true);
  }
  canvas.addEventListener("click",e=>{
    const loc=new DOMPoint(e.clientX,e.clientY).matrixTransform(canvas.getScreenCTM().inverse());
    const p=[loc.x,loc.y].map(v=>Number(v.toFixed(3)));
    if(!validPoint(p)){say("全角の枠内で測ってください。");return}
    updatePoint(p);
  });
  el.replaceChildren(canvas);
  if(zoom&&current.marks){
    const inset=button("",()=>{current.zoom="letter";draw()});
    inset.className="map";
    inset.setAttribute("aria-label","字全体に戻す");
    const small=preview(glyph);
    point(small,start,31);
    point(small,end,31,true);
    svg("rect",{x,y,width:w,height:h,"class":"locator","stroke-width":17},small);
    inset.append(small);
    el.append(inset);
  }
}

function say(message) { $("msg").textContent=message }
function explanation(v) {
  if (v.limit==="neck"&&!isNeck(v))return "近似の誤差と区別できません";
  return {
    ink:"どちらの輪郭でも白い場所を選んでください",
    separated:"円の大きさをゼロにしても通れません",
    neck:current.marks?"幅を決める二つの縁を線で結びました":"この位置で円の直径が決まります",
    start:"始点で円の大きさが決まります",
    end:"終点で円の大きさが決まります",
    at_least:"探索できる範囲を超えました",
  }[v.limit];
}
function notes(results,frames) {
  const prefix=end?"二点の間":"始点から外まで";
  const diff=results[1].diameter-results[0].diameter;
  let note;
  if(results.some(v=>v.limit==="ink")) note="点が墨に重なっています。";
  else if(!results.every(measured)) note="この位置では通り幅を比較できません。";
  else if(Math.abs(diff)<.02)note="直径の差は 0.02 未満です。";
  else note="通れる円の直径が "+Math.abs(diff).toFixed(2)+(diff>0?" 広がります。":" 狭まります。");
  if(!same(frames[0],frames[1]))note+=" 幅を決める位置が違うため、別々の場所を拡大しています。";
  $("delta").textContent=prefix+"　／　"+note;
  for(const [i,target] of ["old","new"].entries()){
    const v=results[i];
    $(target+"Caption").textContent=i?variants[get().decisions[current.cut]]:"描き分け前";
    $(target+"Val").textContent=display(v);
    $(target+"Unit").textContent=measured(v)?"全角 1,000\n128px換算 "+(v.diameter*.128).toFixed(2)+" px":"";
    $(target+"Note").textContent=explanation(v);
    renderPlate($(target),get().paths[label()][i],v,frames[i]);
  }
}
function fillMatrix(values){
  for(const el of $("matrix").children){
    const cut=el.dataset.value;
    const pair=values[cut];
    el.querySelector("em").textContent=variants[get().decisions[cut]];
    el.querySelector("small").textContent=forms[current.fmt];
    el.querySelector("strong").textContent=pair.map(display).join(" → ");
  }
  select($("matrix"),current.cut);
}
function readOut(){
  for(const [name,p] of [["s",start],["e",end]]){
    $(name+"x").value=p?String(p[0]):"";
    $(name+"y").value=p?String(p[1]):"";
  }
  for (const el of document.querySelectorAll(".positions .end"))el.hidden=!end;
  select($("modes"),end||pending?"pair":"outside");
  let hint="青い点が始点です。白いところを押すと、そこから字の外まで測ります。";
  if(pending)hint="二点を測ります。青い始点に続き、白いところを押して紫の終点を置いてください。";
  if(end)hint="青が始点、紫が終点です。白いところを押すと、"+(activePoint==="start"?"始点":"終点")+"が動きます。二点は交互に動かせます。";
  $("hint").textContent=(current.marks?hint:"印を隠しています。白を押すと、印を表示して測り直します。")+" 座標は左上が原点、全角が1,000です。";
}
function draw(sync=true){
  say("");
  select($("cuts"),current.cut);
  select($("forms"),current.fmt);
  select($("points"),current.index);
  select($("scales"),current.zoom);
  $("overlay").setAttribute("aria-pressed",String(current.marks));
  $("overlay").textContent=current.marks?"印を隠す":"印を表示";
  readOut();
  try{
    const row=get();
    const values={};
    for(const cut of Object.keys(cuts)){
      const key=cut+"/"+current.fmt;
      const actual=row.paths[key].map(measure);
      if(!custom()){
        const expected=site().volumes[key];
        if(actual.some((v,i)=>v.limit!==expected[i].limit||Math.abs(v.diameter-expected[i].diameter)>1e-7))
          throw Error("この端末で計測した値と記録した値が一致しません。");
      }
      values[cut]=actual;
    }
    const results=values[current.cut];
    notes(results,framing(results));
    fillMatrix(values);
    $("matrix").hidden=false;
    if(pending) $("delta").textContent="終点を選ぶまで、字の外までの値を表示しています。";
    if(sync){
      try{history.replaceState(null,"",targetUrl())}
      catch{say("この位置は「リンクをコピー」で共有できます。")}
    }
  } catch(error){
    $("matrix").hidden=true;
    for(const id of ["old","new"]){
      $(id).replaceChildren();
      for(const tail of ["Val","Unit","Caption","Note"])$(id+tail).textContent="";
    }
    $("delta").textContent=error.message;
    say("最初の印に戻すと測り直せます。");
  }
}
function updatePoint(p){
  current.marks=true;
  if(pending||activePoint==="end"){
    end=p;activePoint="start";pending=false;
  }else{
    start=p;
    activePoint=end?"end":"start";
  }
  if(current.zoom!=="letter")current.zoom="letter";
  draw();
}
function changeCut(v){current.cut=v;draw()}
function build() {
  const rows=Object.entries(proof.cases);
  for(const [key,row] of rows){
    const title=row.character+" "+cp(key);
    $("glyph").add(new Option(title,key));
    for(const group of (topPicks.includes(key)?["all","picks"]:["all"])){
      const b=button("",()=>{
        choose(key);draw();
        if(group==="all"){
          $("glyph").focus({preventScroll:true});
          $("instrument").scrollIntoView();
        }
      });
      b.title=title;
      b.setAttribute("aria-label",title);
      b.dataset.value=key;
      b.append(preview(thumb(key)));
      $(group).append(b);
    }
  }
  for(const key of topPicks)$("picks").append($("picks").querySelector('[data-value="'+key+'"]'));
  $("glyph").addEventListener("change",e=>{choose(e.target.value);draw()});
  makeSet($("cuts"),cuts,changeCut);
  makeSet($("forms"),forms,v=>{current.fmt=v;draw()});
  for(const [cut,name] of Object.entries(cuts)){
    const b=button("",()=>{changeCut(cut);$("view").scrollIntoView()});
    b.dataset.value=cut;
    for(const tag of ["b","em","small","strong"])b.append(document.createElement(tag));
    b.firstChild.textContent=name;
    $("matrix").append(b);
  }
  makeSet($("scales"),scales,v=>{current.zoom=v;draw()});
  makeSet($("modes"),modes,v=>{
    current.marks=true;
    current.zoom="letter";
    if(v==="outside"){
      end=null;activePoint="start";pending=false;
    }else{
      if(!end&&site().end&&same(start,site().start))end=site().end.slice();
      activePoint="end"; pending=!end;
    }
    draw();
  });
  $("reset").onclick=()=>{setPoint(current.index);current.marks=true;current.zoom="detail";draw()};
  $("overlay").onclick=()=>{current.marks=!current.marks;draw()};
  $("apply").onclick=()=>{
    const p=(key)=>["x","y"].map(d=>$(key+d).valueAsNumber);
    const a=p("s"), b=end?p("e"):null;
    if(!validPoint(a)||(b&&!validPoint(b))){say("座標は −100 から 1,100 で指定してください。");return}
    start=a;end=b;current.marks=true;activePoint=pending?"end":"start";draw();
  };
  $("share").onclick=async()=>{
    const url=new URL(location.href);url.hash=targetUrl();
    try{
      await navigator.clipboard.writeText(url.href);
      say(location.protocol==="file:"?"同じHTMLファイルで開けるリンクをコピーしました。":"この位置のリンクをコピーしました。");
    } catch {say("この位置のリンク　"+url.href)}
  };
  const tally=proof.both;
  $("counts").textContent="標準の128pxで警告が消えた71字、74か所を選びました。TTF・CFFの両方で幅が0.02以上増えたのは標準で"+tally.Regular+"か所、細字で"+tally.Light+"か所、中太で"+tally.Medium+"か所です。3ウェイトに共通するのは"+tally.all+"か所です。";
  $("license").textContent=spec.licenses;
  window.addEventListener("hashchange",()=>{if(location.hash&&parse()){draw(false);$("instrument").scrollIntoView()}});
}
async function load(){
  const [wasm,packed]=await Promise.all([asset("engine"),asset("marks")]);
  local=null;
  const stream=new Blob([packed]).stream().pipeThrough(new DecompressionStream("gzip"));
  proof=JSON.parse(await new Response(stream).text());
  if(proof.format!==1||Object.keys(proof.cases).length!==71)throw Error("計測した字形が不足しています。");
  probe=(await WebAssembly.instantiate(wasm,{})).instance.exports;
  build();
  const anchor=location.hash.slice(1);
  if(!parse()){current=first();choose(current.key)}
  $("loading").hidden=true;
  $("ready").hidden=false;
  draw(false);
  if(["list","about"].includes(anchor))$(anchor).scrollIntoView();
}
load().catch(e=>{$("loading").textContent="計測器を開けません。"+e.message;console.error(e)});
})();
