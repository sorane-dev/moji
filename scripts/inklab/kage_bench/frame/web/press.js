(() => {
"use strict";
const $=id=>document.getElementById(id);
const code=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
const tag=(kind,label="",className="")=>{
  const v=document.createElement(kind);v.textContent=label;
  if(className)v.className=className;return v;
};
function svg(parent,name,attr){
  const v=document.createElementNS("http://www.w3.org/2000/svg",name);
  for(const [k,z] of Object.entries(attr))v.setAttribute(k,z);
  parent.append(v);return v;
}
const labels={light:"細字",regular:"標準",medium:"中太",gothic:"ゴシック"};
const formats={ttf:"TTF",grid:"TTF 格子",otf:"CFF 自動",plain:"CFF 無し"};
const env={chromium:"Chrome",firefox:"Firefox",webkit:"WebKit",native:"FreeType",auto:"FreeType 自動"};
const all=selector=>[...document.querySelectorAll(selector)];
let data,key,hand,format,engine,size,lens,overlay;
const state=()=>data.cases[key];
const editor=["https:","http:"].includes(location.protocol)&&location.pathname.startsWith("/ink-lab/press/");
const first="GJ006562";
let pending=0,lastWrite=-1000,addHistory=false;
function load(path=location.hash.slice(1)){
  clearTimeout(pending);
  addHistory=false;
  const [g,h,t,e,n,z,o]=path.split("/");
  key=Object.hasOwn(data.cases,g)?g:first;
  hand=Object.hasOwn(labels,h)?h:(key===first?"medium":"gothic");
  format=Object.hasOwn(formats,t)?t:"ttf";
  engine=Object.hasOwn(env,e)?e:"chromium";
  if(engine==="auto")format="ttf";
  size=Number.isInteger(+n)&&+n>=9&&+n<=18?+n:12;
  lens=z==="full"?"full":"zoom";
  overlay=o==="on"?"on":"off";
  render();
}
function setKey(g){
  load(g);addHistory=true;link();
}
function link(){
  const next="#"+[key,hand,format,engine,size,lens,overlay].join("/");
  // In WebKit a burst of 100 history calls can block later edits.
  // Apply the controls immediately and coalesce only the URL updates.
  clearTimeout(pending);
  const write=()=>{
    if(location.hash!==next){
      try {
        if(addHistory)history.pushState(null,"",next);
        else history.replaceState(null,"",next);
      }catch{ /* URL rewriting can be unavailable for a local file. */ }
      lastWrite=performance.now();
    }
    addHistory=false;
  };
  const wait=150-(performance.now()-lastWrite);
  if(wait<=0)write();
  else pending=setTimeout(write,wait);
}
function active(field,val){
  for(const btn of all("[data-"+field+"]"))btn.setAttribute("aria-pressed",String(btn.dataset[field]===String(val)));
}
function name(j){
  return ["原稿","案 A","案 B"][j];
}
const slot=()=>hand+"/"+format;
function showCurves(){
  const root=$("curves"),s=state(),[x,y,n]=s.focus;
  const area=lens==="full"?"0 0 200 200":[x,y,n,n].join(" ");
  const map=$("map");map.replaceChildren();
  const nav=svg(map,"svg",{viewBox:"0 0 200 200","aria-hidden":"true"});
  const ext=format==="ttf"||format==="grid"?"ttf":"otf";
  svg(nav,"path",{d:data.forms[[key,hand,ext,0].join("/")],fill:"#162e32"});
  svg(nav,"rect",{x,y,width:n,height:n,fill:"#b632161c",stroke:"#ba391c","stroke-width":4});
  root.replaceChildren();root.classList.toggle("pair",s.items.length===2);
  for(const [j,it]of s.items.entries()){
    const b=tag("button","","panel"+(lens==="full"?" out":""));
    const head=tag("span","","head");
    head.append(tag("span",it.label),tag("b",j?name(j):"比較の基準"));
    b.append(head);
    b.setAttribute("aria-label",it.label+"　"+(lens==="full"?"細部へ":"字全体へ"));
    const picture=svg(b,"svg",{class:"big",viewBox:area,"aria-hidden":"true",overflow:"hidden"});
    const fmt=format==="ttf"||format==="grid"?"ttf":"otf";
    const d=data.forms[[key,hand,fmt,j].join("/")];
    if(!d)throw Error("字形がありません。");
    svg(picture,"path",{d,fill:"#112c2e"});
    if(lens==="full")svg(picture,"rect",{x,y,width:n,height:n,stroke:"#ac3a1c","stroke-width":1.35,fill:"none"});
    b.onclick=()=>{
      lens=lens==="zoom"?"full":"zoom";
      active("lens",lens);showCurves();link();
      root.children[j].focus({preventScroll:true});
    };
    root.append(b);
  }
  const ok=s.items.slice(1).every(q=>q.confirmed.includes(hand));
  $("curveText").textContent=(ok?"この書体では8通りの描画で改善を確認しました。":"この書体は副作用を確かめるために並べています。")+"輪郭を押すと"+(lens==="zoom"?"字全体":"細部")+"に切り替わります。";
}
function raster(j){
  const src=data.images[data.aliases[engine]||engine][slot()+"/"+j];
  const index=data.codes.indexOf(parseInt(state().cp.slice(2),16));
  if(!src||index<0)throw Error("試し刷りが見つかりません。");
  const n=size+6;
  let offset=index*n*n;
  for(let s=9;s<size;s++)offset+=(s+6)**2*data.codes.length;
  return code(src).slice(offset,offset+n*n);
}
function tile(raw,base,label,small){
  const c=tag("canvas","",""+(small?"actual":"magnify"));
  const n=size+6;c.width=c.height=n;
  const g=c.getContext("2d");const d=g.createImageData(n,n);
  const diff=base&&!small&&overlay==="on";
  for(let i=0;i<raw.length;i++){
    const ink=raw[i],delta=diff?ink-base[i]:0;
    let v=diff?255-0.18*Math.min(ink,base[i]):255-ink;
    const tone=delta>0?[166,51,23]:[0,98,104];
    const alpha=Math.min(1,Math.abs(delta)/96);
    for(let k=0;k<3;k++)d.data[i*4+k]=v*(1-alpha)+tone[k]*alpha;
    d.data[i*4+3]=255;
  }
  g.putImageData(d,0,0);
  c.setAttribute("role","img");c.setAttribute("aria-label",label+" "+size+"px "+(small?"原寸":diff?"濃度差":"印字の拡大"));
  return c;
}
function current(j){
  if(!j)return [];
  return state().items[j].events[engine].filter(([k,p])=>k===slot()&&p===size);
}
function observations(){
  const keys=[];
  for(const [i,item] of state().items.entries()){
    if(!i)continue;
    for(const [comb,s,t,k,n,action] of item.events[engine]){
      if(action!=="lost")continue;
      if(!keys.some(c=>c[0]===comb&&c[1]===s))keys.push([comb,s]);
    }
  }
  return keys.sort((a,b)=>a[0].localeCompare(b[0])||a[1]-b[1]);
}
function eventButtons(){
  const box=$("events");
  box.replaceChildren();
  const points=observations();
  for(const [j,item]of state().items.entries()){
    if(!j)continue;
    const title=tag("h3",name(j)+"　"+item.label);
    box.append(title);
    const map=new Map();
    for(const [comb,s,t,k,n,change] of item.events[engine]){
      if(change!=="lost")continue;
      if(!map.has(comb))map.set(comb,new Set());
      map.get(comb).add(s);
    }
    if(!map.size)box.append(tag("p","この描画方法では消失警告なし。","good"));
    for(const [comb,values]of map){
      const [h,f]=comb.split("/");
      const line=tag("div","","event");
      const title=labels[h]+" ・ "+formats[f];
      line.append(tag("span",title));
      for(const p of [...values].sort((a,b)=>a-b)){
        const b=tag("button",String(p));
        b.setAttribute("aria-label",name(j)+" "+title+" "+p+"pxで見る");
        b.setAttribute("aria-pressed",String(comb===slot()&&p===size));
        b.onclick=()=>jump(comb,p);
        line.append(b);
      }
      box.append(line);
    }
  }
  $("next").hidden=!points.length;
  $("next").onclick=()=>{
    const i=points.findIndex(([c,n])=>c===slot()&&size===n);
    jump(...points[(i+1)%points.length]);
  };
}
function jump(comb,s){
  [hand,format]=comb.split("/");size=s;
  render();link();$("specimen").scrollIntoView({block:"start"});
  $("scale").querySelector('[aria-pressed="true"]').focus({preventScroll:true});
}
function showPixels(){
  const root=$("pixels"),s=state();
  root.replaceChildren();root.classList.toggle("pair",s.items.length===2);
  const base=raster(0),problems=[];
  for(const [j,info]of s.items.entries()){
    const raw=j?raster(j):base;
    const events=current(j);
    const lost=events.filter(q=>q[5]==="lost");
    const gained=events.length-lost.length;
    const item=tag("div","","panel");
    const head=tag("div","","head");
    const positive=lost.length?"消失 "+lost.length+"件":"消失なし";
    head.append(tag("span",name(j)),tag("b",j?positive:"比較の基準",lost.length?"warn":"good"));
    item.append(head,tile(raw,j?base:null,info.label,false));
    const foot=tag("div","","sample");
    foot.append(tag("span","原寸"),tile(raw,null,info.label,true));
    const total=raw.reduce((v,x,i)=>v+Math.abs(x-base[i]),0);
    foot.append(tag("span",j?"濃度差 "+total.toLocaleString("ja-JP"):size+" px","detail"));
    item.append(foot);
    if(j){
      const changed=events.map(([,p,t,k,n,how])=>
        (k==="ink"?"墨":"白")+n+"（濃度 "+t+"）"+(how==="lost"?"消失":"回復"));
      if(changed.length){
        const notes=tag("details");notes.append(tag("summary","消失 "+lost.length+" ・ 回復 "+gained,"detail"));
        notes.append(tag("div",changed.join("、"),"detail"));item.append(notes);
      }else item.append(tag("p","消失 0 ・ 回復 0","clue"));
      if(lost.length)problems.push(name(j));
    }
    root.append(item);
  }
  const line=$("direction");
  line.replaceChildren();
  if(overlay==="on"){
    line.append(tag("strong","朱は濃くなった画素","red"),"、",tag("strong","青緑は薄くなった画素","blue"),"。差を見やすくするために強調しています。");
  }else line.append("実際の画素を拡大しました。下に原寸を添えています。");
  line.append("濃度差は原稿との絶対差の合計です。");
  $("warning").textContent=env[engine]+"　"+labels[hand]+" ・ "+formats[format]+" ・ "+size+"px　"+(problems.length?problems.join("と")+"で独立した墨や白を見失いました。":"この条件では独立した墨や白の消失は検出されませんでした。");
  eventButtons();
}
function output(v){
  const raw=v.url.split("#import=")[1].replaceAll("-","+").replaceAll("_","/");
  return JSON.parse(new TextDecoder().decode(code(raw)));
}
function save(v){
  const payload={kind:"unapproved-kage-proof",review_only:true,table:data.sha256,
    id:v.id,loss:v.loss,flags:v.flags,studio:output(v),url:v.url};
  const link=tag("a");
  link.download=v.id.slice(0,17)+".json";
  link.href=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)+"\n"],{type:"application/json"}));
  document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(link.href),5000);
}
function edits(){
  const s=state(),root=$("edits");
  root.replaceChildren();
  $("reason").textContent=key===first&&!s.items[1].flags.length&&s.items[2].flags.includes("small")?"8通りの大きな印字だけなら、案Aも案Bも改善します。小さな印字で消失が出なかった案Aを先に確かめます。縦画の先が尖って見える問題は残ります。":"両書体に共通の原稿を変えてよいか、元の資料でも確かめる必要があります。1つでも消失のある表示条件を下の表で数えています。";
  for(const [j,it]of s.items.entries()){
    const row=tag("div","","edit"),keybox=tag("div");
    const line=tag("code"),parts=(j?it.after:s.before).split(":"),old=s.before.split(":");
    for(const [i,text]of parts.entries()){
      if(i)line.append(":");
      line.append(old[i]===text?text:tag("mark",text));
    }
    if(!j){
      keybox.append(tag("strong","元の原稿　第"+(s.entry+1)+"行"),line);
      row.append(keybox);
    }else{
      const path=it.via.length===2?"端点の探索と部品の移植で同じ案":it.via[0]===0?"端点の探索":"部品を参考に変更";
      keybox.append(tag("strong",name(j)+"　"+path),line);
      keybox.append(tag("p","消失条件　FreeType "+it.loss.ft+" / 200　Chrome "+it.loss.chromium+" / 160　Firefox "+it.loss.firefox+" / 160　WebKit "+it.loss.webkit+" / 160","evidence"));
      const tools=tag("div","","tools");
      const dl=tag("button","下書きJSON");
      dl.setAttribute("aria-label",name(j)+" の下書きJSON");dl.onclick=()=>save(it);tools.append(dl);
      if(editor&&it.url.startsWith("/kage-editor/#import=")){
        const a=tag("a",name(j)+" をStudioで開く ↗","open");a.href=it.url;a.target="_blank";a.rel="noopener noreferrer";tools.append(a);
      }
      row.append(keybox,tools);
    }
    root.append(row);
  }
  $("local").textContent="下書きは比較用の別IDです。原稿の変更や承認を自動で行いません。消失条件は同じ設定の複数の警告を1と数えます。";
}
function render(){
  if(!data)return;
  $("key").value=key;$("engine").value=engine;$("format").value=format;
  active("hand",hand);active("lens",lens);active("overlay",overlay);active("size",size);
  const s=state();
  document.title=key+"　外字の試し刷り";
  $("title").textContent=s.title;
  $("note").textContent=s.note;
  $("code").textContent=key+"　"+s.cp+"（仮）　"+(s.items.length-1)+"案";
  const dest=$("source");
  if(dest.dataset.root)dest.href=dest.dataset.root+"#"+key;
  showCurves();showPixels();edits();
}
function events(){
  const nav=$("source");
  if(nav.getAttribute("href").startsWith("../"))nav.dataset.root=nav.getAttribute("href");
  const names={GJ006562:"囲みの左足",GJ006632:"小さな口",GJ006127:"横画の左端",GJ006644:"草冠の縦画",GJ006613:"邑の口",GJ008371:"中央の囲み",GJ003737:"縦画の付け根"};
  for(const k of Object.keys(data.cases)){
    $("key").add(new Option(k+"　"+names[k],k));
  }
  $("map").onclick=()=>{lens=lens==="zoom"?"full":"zoom";active("lens",lens);showCurves();link();};
  for(const a of all('a[href^="#"]')){
    a.addEventListener("click",e=>{
      if(e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;
      const node=$(a.getAttribute("href").slice(1));
      if(node){e.preventDefault();node.tabIndex=-1;node.focus({preventScroll:true});node.scrollIntoView();}
    });
  }
  for(let n=9;n<=18;n++){
    const b=tag("button",String(n));b.dataset.size=n;
    b.setAttribute("aria-label",n+"px");
    b.onclick=()=>{size=n;active("size",n);showPixels();link();};
    $("scale").append(b);
  }
  $("key").onchange=()=>setKey($("key").value);
  $("reset").onclick=()=>setKey(key);
  for(const b of all("[data-hand]"))b.onclick=()=>{hand=b.dataset.hand;render();link();};
  for(const b of all("[data-lens]"))b.onclick=()=>{lens=b.dataset.lens;active("lens",lens);showCurves();link();};
  for(const b of all("[data-overlay]"))b.onclick=()=>{overlay=b.dataset.overlay;active("overlay",overlay);showPixels();link();};
  $("format").onchange=()=>{format=$("format").value;if(engine==="auto"&&format!=="ttf")engine="native";render();link();};
  $("engine").onchange=()=>{engine=$("engine").value;if(engine==="auto")format="ttf";render();link();};
  window.addEventListener("hashchange",()=>{if(!["#review","#methods","#top"].includes(location.hash))load();});
}
async function start(){
  const raw=code("/*PRINTS*/");
  const stream=new Blob([raw]).stream().pipeThrough(new DecompressionStream("gzip"));
  data=await new Response(stream).json();
  events();load();
  const v=data.versions;
  $("versions").textContent="Chrome "+v.chromium+"　Firefox "+v.firefox+"　WebKit "+v.webkit+"　FreeType "+data.ft+"。"+(data.aliases.webkit==="firefox"?"この環境ではFirefoxとWebKitの画素は同じでした。":"");
  $("content").hidden=false;$("progress").hidden=true;
  if(["#review","#methods"].includes(location.hash))$(location.hash.slice(1)).scrollIntoView();
  else link();
}
start().catch(e=>{$("progress").textContent="印字を開けませんでした。新しいブラウザで読み直してください。";console.error(e);});
})();
