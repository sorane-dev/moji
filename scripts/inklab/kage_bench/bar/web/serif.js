"use strict";
(() => {
const spec = /*SPEC*/;
let local = /*INLINE*/;
const $=id=>document.getElementById(id);
const text=(id,v)=>{$(id).textContent=v};
const show=(id,b)=>{$(id).hidden=!b};
const make=(tag,t)=>{const e=document.createElement(tag);if(t!==undefined)e.textContent=t;return e};
const button=(t,fn)=>{const e=make("button",t); e.type="button";e.onclick=fn;return e};
const enc=new TextEncoder(),dec=new TextDecoder();
const faces={Light:"細字",Regular:"標準",Medium:"中太"};
const formats={live:"KAGE",ttf:"TTF",otf:"CFF"};
const scales={all:"全体",near:"囲み",tip:"先端"};
const devices={chromium:"Chrome",firefox:"Firefox",webkit:"WebKit",freetype:"FreeType"};
const labels={ttf:"TTF なし","stem-grid":"TTF ステム整列",otf:"CFF なし",auto:"CFF 自動",default:"TTF 自動補正を許可"};
const roles=["元の描画","太さごとに固定","周囲から学習"];
const keyNames={"jmj-047991":"𧔫","jmj-035172":"𢅒","jgj-001224":"GJ001224","jmj-013151":"日","jmj-013152":"日（異体）","jmj-013478":"曰",bench:"作例を動かす",entry:"原稿を試す"};
const notes={
 "jmj-047991":["鱗の先を離す","右上の「曰」に注目。KAGE は右端を離す指定ですが、字の中で部品が縮むと鱗が縦画に触れそうです。標準の学習案では先端と縦画が離れ、今度は頂点と上の画の間が最も狭くなります。"],
 "jmj-035172":["小さく組んだ「日」の中","囲みの高さをほとんど変えず、白の通りを確保できるかを試します。太さと一緒に動く鱗の頂点に注目してください。"],
 "jgj-001224":["縦画に届いた先を戻す","この GJ 外字は標準の TTF でも白が分断されます。学習案と太さごとの固定案で、先端がどこまで戻るかを比べてください。"],
 "jmj-013151":["右をつなぐ「日」","この原稿は横画の右側もつなぐ指定です。あいだに白を作ると字形を変えてしまうので、両方の案とも元のままです。"],
 "jmj-013152":["開けすぎる「日」","こちらは右端が開く異体字。標準の TTF で学習案の白は 46.39 まで広がり、「曰」の学習案の 43.95 を超えます。違いを読み取るため、元を残した例です。"],
 "jmj-013478":["広い「曰」の内側","この字では、標準の TTF ですでに 43.46 の白が通ります。固定の形を当てると狭まるため、元を残します。「日」の異体字とも比べてみてください。"],
 "jgj-003576":["一つの太さで決めない","標準の TTF で広がっても、別の条件で狭さが残ります。太さと形式を切り替えると、保留した理由が見えてきます。"],
 "jmj-002749":["一字に二か所の鱗","対象が二つある字です。箇所を切り替えると、どちらを測っているのか確認できます。"],
 bench:["同じ横画を、違う囲みへ","囲みの幅や横画の高さを動かしてみてください。太さだけで定まる形と、周囲の白を読んで変わる形を比べられます。"],
 entry:["手元の定義を試す","原稿を貼り付けると、ブラウザ内の KAGE エンジンが三通りに描きます。完成フォントの検査は収録例に限ります。"]
};
const explanations={
 alreadyOpen:"元から十分に開く太さ・形式がある",kept:"提案を戻した条件がある",noSharedRepair:"両形式で同じ解像度の警告を解消できない条件がある",
 stillNarrow:"変更後の幅が7.81に届かない条件がある",local24:"24pxで白のつながりが変わる",multiple:"一字に対象が複数ある",threshold24:"24pxで判定が明暗の境に左右される",white24:"24pxで白い領域の数が減る",
 smallPair:"本文サイズで異体字の差が小さくなる",mincho_confused:"明朝体で異体字との混同の警告が出る",iou128:"128pxで参照字形との重なりが悪くなる",closed:"右端は接続指定"
};
const defaults=()=>({name:"jmj-047991",face:"Regular",format:"ttf",mark:0,zoom:"near",overlay:true,device:"chromium",mode:"ttf",size:10,compare:"original"});
const code=n=>n.slice(1,3).toUpperCase()+n.slice(4);
const weights={Light:-1,Regular:0,Medium:1};
const active=()=>data.cases[state.name];
const custom=()=>!active();
const proposed=()=>data.eligible.includes(state.name);
const closed=()=>state.name==="jmj-013151";
const json=JSON.stringify;
let data,engine,state=defaults(),definition,live,request,editorId,cached,typed;
const knobs=["span","room","cross","gap"];
function example(){
 const [span,room,cross,gap]=knobs.map(k=>Number($(k).value));
 const l=100-Math.floor(span/2),r=l+span,t=100-Math.floor(room/2),b=t+room,y=t+Math.round(room*cross/100);
 const join=$("join").checked;
 $("gap").disabled=join;
 for(const k of knobs)text(k+"Out",k==="gap"&&join?"0":$(k).value+(k==="cross"?"%":""));
 const kage=[[1,12,13,l,t,l,b],[1,2,2,l,t,r,t],[1,22,23,r,t,r,b],[1,2,join?2:0,l,y,join?r:r-gap,y],[1,2,2,l,b,r,b]].map(x=>x.join(":")).join("$");
 return {kage,deps:{}};
}
function fromText(source){
 const src=source.trim();
 if(!src) throw Error("一字の原稿を貼り付けてください。");
 if(!src.startsWith("{"))return {kage:src,deps:{}};
 let input;
 try{input=JSON.parse(src)}catch{throw Error("JSON が読み取れません。")}
 if(!input||typeof input.kage!=="string")throw Error("原稿の kage 欄が必要です。");
 return {kage:input.kage,deps:input.deps??{}};
}
function render(form){
 const bytes=enc.encode(form);
 const ptr=engine.prepare(bytes.length);
 if(!ptr)throw Error("原稿が128 KiBを超えています。");
 new Uint8Array(engine.memory.buffer,ptr,bytes.length).set(bytes);
 const n=engine.run();
 const result=JSON.parse(dec.decode(new Uint8Array(engine.memory.buffer,engine.output(),n)));
 if(result.error)throw Error(result.error);
 return result;
}
function scan(){
 const fresh=active()|| (state.name==="bench"?example():typed);
 if(!fresh) throw Error("原稿を入力して「この原稿で比較」を押してください。");
 const {kage,deps}=fresh;
 const now=json({kage,deps,weight:weights[state.face]});
 if(now===request)return;
 const report=render(now);
 const raw=json({kage,deps});
 if(raw!==cached){
   editorId="bar-"+Array.from(crypto.getRandomValues(new Uint8Array(9)),x=>x.toString(16).padStart(2,"0")).join("");
   cached=raw;
 }
 live=report;request=now;definition={v:1,id:editorId,style:"mincho",kage,deps};
}
const precision=m=>m.limit==="separated"?"0.00":m.limit==="ink"?"墨の中":(m.limit==="at_least"?"≥ ":"")+m.diameter.toFixed(2);
const test=()=>active()?.tests[state.face+"/"+state.format];
const at=()=>live.rooms[state.mark];
function values(){
 const j=state.mark,space=at();
 if(state.format!=="live")return test().measure[space?.index??"control"];
 if(!space)return [null,null,null];
 const tries=live.trials.map(row=>row[j]?.report);
 const old=tries.find(Boolean)?.before;
 return [old,...tries.map(t=>t?.decision==="Changed"?t.after:old)];
}
function svg(name,attrs={},root){
 const n=document.createElementNS("http://www.w3.org/2000/svg",name);
 for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);
 if(root)root.append(n);return n;
}
function outline(parent,[em,asc,d]){
 const s=1000/em;svg("path",{d,transform:"matrix("+[s,0,0,-s,0,asc*s].join(" ")+")"},parent);
}
function engrave(parent,idx){
 if(state.format!=="live"){outline(parent,test().ink[idx]);return;}
 const paths=live.layers.map(layer=>layer.path);
 if(idx)live.trials[idx-1].forEach((t,j)=>{if(t?.report.decision==="Changed")paths[live.rooms[j].index]=t.path});
 for(const d of paths)svg("path",{d,transform:"scale(5)"},parent);
}
function viewport(){
 if(state.zoom==="all")return [0,0,1000,1000];
 if(!at()){
    if(!closed())return [0,0,1000,1000];
    return state.zoom==="tip"?[570,350,270,200]:[75,210,850,620];
 }
 const [l,t,r,b]=at().white;
 const y=at().ink_bottom;
 if(state.zoom==="tip"){
    const w=Math.max(118,Math.min(264,(r-l)*.82,(b-t)*1.28));
    return [r-w*.76,y-w*.5,w,w*.684];
 }
 const w=Math.max(150,Math.max(r-l,(b-t)*1.42)*1.32);
 return [(r+l-w)/2,(b+t-w*.684)/2,w,w*.684];
}
function witness(parent,m,box){
 if(!m?.witness||!state.overlay||m.limit==="ink")return;
 const [[x,y],[u,v]]=m.witness,scale=box[2]/335;
 const dot="#af391c";
 const mark=svg("g",{"data-witness":"",fill:dot,stroke:dot,"stroke-linecap":"round","stroke-width":1.8*scale},parent);
 if(Math.hypot(x-u,y-v)<4*scale){
  svg("circle",{cx:(x+u)/2,cy:(y+v)/2,r:5.1*scale,fill:"none"},mark);
  svg("circle",{cx:x,cy:y,r:.8*scale},mark);
 }else{
  svg("line",{x1:x,y1:y,x2:u,y2:v},mark);
  for(const [cx,cy] of [[x,y],[u,v]])svg("circle",{cx,cy,r:1.7*scale},mark);
 }
}
function whole(box){
 const root=$("whole");root.replaceChildren();engrave(root,0);
 if(state.zoom==="all"||box[2]>=995)return;
 const [x,y,width,height]=box;
 svg("rect",{x,y,width,height,stroke:"#ad381c","stroke-width":11,fill:"#db5523","fill-opacity":.10},root);
}
function bitmap(raw,w,contrast=false){
 const c=make("canvas");c.width=c.height=w;
 const ctx=c.getContext("2d"),image=ctx.createImageData(w,w);
 for(let p=0;p<w*w;p++){
   const v=contrast?Math.min(255,Math.max(-255,raw[p]*4)):raw[p],g=255-Math.abs(v);
   const rgb=contrast?(v<0?[g+Math.round(-v*.69),g+Math.round(-v*.18),g+Math.round(-v*.06)]:[g,g+Math.round(v*.39),g+Math.round(v*.35)]):[g,g,g];
   image.data.set([...rgb,255],4*p);
 }
 ctx.putImageData(image,0,0);return c;
}
function download(name,mime,content){
 const u=URL.createObjectURL(new Blob([content],{type:mime}));
 const a=make("a");a.download=name;a.href=u;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(u),30000);
}
function fileStem(){
 return (custom()?state.name:code(state.name))+"-"+state.face+"-"+state.format;
}
function saveSvg(idx){
 const root=svg("svg",{viewBox:"0 0 1000 1000",width:1000,height:1000,color:"#000"});
 engrave(root,idx);
 const label=["base","fixed","learned"][idx];
 download(fileStem()+"-"+label+".svg","image/svg+xml",new XMLSerializer().serializeToString(root));
}
function drawProofs(){
 const sizes=values(), box=viewport();
 whole(box);
 $("proofs").replaceChildren();
 const zoomed=box[2]!==1000;
 for(const i of [0,1,2]){
    const fig=make("figure"),title=make("figcaption"),m=sizes[i];
    const v=make("output",m?precision(m):"対象外");
    title.append(make("span",roles[i]),v);
    const board=svg("svg",{viewBox:box.join(" "),role:"img","aria-label":roles[i]+" "+v.textContent,"class":zoomed?"detail":"wide"});
    engrave(board,i);
    witness(board,m,box);
    const note=make("div");note.className="more";
    const reason=!i?"基準":!at()?"元を保持":(live.trials[i-1][state.mark]?.report.decision==="Changed"?"変更":"元を保持");
    note.append(make("span",reason));
    if(state.format==="live"){
      const c=bitmap(live.pixels[i],24);
      c.title=roles[i]+"の24px試し刷り";c.setAttribute("aria-label",c.title);note.append(c);
    }
    const save=button("SVG",()=>saveSvg(i));
    save.setAttribute("aria-label",roles[i]+"の一字をSVGで保存");note.append(save);
    fig.append(title,board,note);
    $("proofs").append(fig);
 }
 document.querySelector(".caption i").parentElement.hidden=!state.overlay||!sizes[0];
}

function blind(){
 const key=state.name;
 const action=custom()?"試し刷り":proposed()?"大きな字の候補":closed()?"比較用":"元を残す";
 $("stamp").toggleAttribute("data-hold",!custom()&&!proposed());
 text("stamp",action);
 text("id",custom()?"KAGE  200 × 200":[code(key),active().code.replaceAll("_"," ＋ ")].join("　"));
 const item=notes[key]||["囲みの右端を見る","元の横画は縦画につながらない指定です。太さごとの固定案と、周囲の白に応じた学習案を比べてください。"];
 text("title",item[0]);text("tip",item[1]);
}
function audit(){
 show("changes",!!test());
 if(!test())return;
 const rows=test().audit;
 const table=make("table");
 const head=table.createTHead().insertRow();
 for(const s of ["比較","元","固定","学習"])head.append(make("th",s));
 const body=table.createTBody();
 for(const [size,a] of Object.entries(rows)){
  const r=body.insertRow();
  const title=make("th",size+" px");title.scope="row";r.append(title);
  for(const count of a){
   const c=r.insertCell();c.textContent=count;
   if(count!==a[0]) c.className=count<a[0]?"better":"worse";
  }
 }
 $("grid").replaceChildren(table,make("p","参照と比べた白い領域の警告件数。数字を減らすだけでは採用しません。"));
}
function explain(){
 const e=active();
 let note;
 if(custom()){
  if(at()){
    const c=at().cues;
    note="囲みの内幅 "+c[1].toFixed(1)+"、横画の上の白 "+c[2].toFixed(1)+"、下の白 "+c[3].toFixed(1)+"、画の厚み "+c[4].toFixed(1)+"。画面の数値は周囲の五画から求めたものです。";
    note+=" 24px の試し刷りも各案の下に示します。書き出したフォントや異体字での検査は行っていません。";
  }else note="条件に合う横画がありません。囲みの内側に、左で接し右で離れる指定の横画があり、他の画の干渉が少ない場合に試せます。ここでは三つとも元の形です。";
 }else if(proposed()){
   note="3ウェイトの TTF と CFF で白の幅が7.81以上になり、両形式で印字の警告も減ったので、大きな字の候補に残しました。本文用の判断は下の印字を見てください。";
 }else if(closed()){
   note="両端の接続が指定されています。比較用に、上下の白がつながらない状態も測っています。KAGE では対象の画を変更しません。";
 }else{
   note="3ウェイトを通して元の形を残します。"+e.reasons.map(k=>explanations[k]).join("、")+"。";
 }
 text("reading",note);
 audit();
}
function b64url(v){
 const b=enc.encode(v);
 let bytes="";
 for(let j=0;j<b.length;j+=4096)bytes+=String.fromCharCode(...b.subarray(j,j+4096));
 return btoa(bytes).replaceAll("+","-").replaceAll("/","_").replace(/=+$/,"");
}
function trace(){
 const steps=$("steps");steps.replaceChildren();
 const layer=at()&&live.layers[at().index];
 for(const {field,part} of layer?.route||[]){
    const line=(part?definition.deps[part]:definition.kage).split("$")[field];
    const step=make("li");
    step.append(make("span",(part||"親字")+" の第"+(field+1)+"行　"),make("code",line));
    steps.append(step);
 }
 text("pathway",layer?"展開後の第"+(at().index+1)+"画。始筆 "+layer.head+"、終筆 "+layer.tail+"。上から順に参照をたどると、この横画の原稿に戻れます。":"親字の原稿を示します。");
 text("original",definition.kage.replaceAll("$","$\n"));
 const url=b64url(json(definition));
 show("editor",url.length<64000);
 $("editor").removeAttribute("href");
 if(url.length<64000)$("editor").href=spec.studio+"#import="+url;
 $("save").onclick=()=>download(fileStem()+".json","application/json",JSON.stringify(definition,null,2)+"\n");
 $("copy").onclick=()=>{
  typed={kage:definition.kage,deps:definition.deps};
  $("text").value=JSON.stringify(typed,null,2);choose("entry");
  $("entry").scrollIntoView({block:"center"});$("text").focus({preventScroll:true});
 };
 show("copy",state.name!=="entry");
}
function options(key,items,value){
 const e=$(key);e.replaceChildren();
 for(const [id,txt] of Object.entries(items)) e.add(new Option(txt,id));
 e.value=String(value);
}
const channels=()=>Object.keys(devices).filter(dev=>data.devices[state.face+"-"+dev]);
const series=()=>[state.name,state.face,state.device,state.mode].join("/");
const expand=b=>Array.from(atob(b),s=>s.charCodeAt(0));
const has=(events,q)=>events.some(v=>v[3]===q);
function compareRows(path) {
 const records=data.small[path];
 if(!data.controls||state.compare==="original")return records;
 return records.map(([old,trial],i)=>{
   const [fixed,marks,change]=data.controls[path][i];
   return state.compare==="fixed"?[old,fixed,marks]:[fixed,trial,change];
 });
}
function pixelProbe(from,to,n,events){
 const edges=i=>[64,102,140].filter(v=>(from[i]<v)!==(to[i]<v));
 const important=new Set(events.map(v=>v[0]));
 const targets=from.map((_,i)=>i).filter(i=>edges(i).some(v=>important.has(v)));
 const best=ids=>ids.reduce((i,j)=>Math.abs(to[j]-from[j])>Math.abs(to[i]-from[i])?j:i);
 let picked=targets.length?best(targets):best(from.map((_,i)=>i));
 if(to[picked]===from[picked])picked=Math.floor(n/2)*(n+1);
 let x=picked%n,y=Math.floor(picked/n);
 const marks=[];
 const clamp=i=>Math.max(0,Math.min(n-1,i));
 function explain(){
   const i=y*n+x;
   for(const el of marks){el.setAttribute("x",x);el.setAttribute("y",y)}
   const which=edges(i);
   const extra=which.length?"濃さ "+which.join("・")+" の境をまたぎます。":"濃さの境をまたぎません。";
   text("pinRead","左から"+(x+1)+"、上から"+(y+1)+"画素目　"+from[i]+" → "+to[i]+"　"+extra);
 }
 return (canvas,name)=>{
   const b=button("",e=>{
       if(!e.detail){x=picked%n;y=Math.floor(picked/n)}
       else{
         const r=canvas.getBoundingClientRect();
         x=clamp(Math.floor((e.clientX-r.left)*n/r.width));
         y=clamp(Math.floor((e.clientY-r.top)*n/r.height));
       }
       explain();
   });
   b.className="pin";b.setAttribute("aria-label",name+"。矢印キーで濃さを読む。決定で初期位置に戻る。");
   b.setAttribute("aria-describedby","pinRead");b.append(canvas);
   const lens=svg("svg",{viewBox:"0 0 "+n+" "+n,"aria-hidden":"true"},b);
   for(const [color,width] of [["#fffcf0",.23],["#b83724",.12]])
      marks.push(svg("rect",{width:1,height:1,stroke:color,"stroke-width":width},lens));
   b.onkeydown=e=>{
     const move={ArrowUp:[0,-1],ArrowDown:[0,1],ArrowLeft:[-1,0],ArrowRight:[1,0]}[e.key];
     if(!move)return;
     e.preventDefault();x=clamp(x+move[0]);y=clamp(y+move[1]);explain();
   };
   explain();
   return b;
 };
}
function film(){
 const ready=proposed()&&channels().length>0;
 show("print",ready);
 if(!ready)return;
 if(!channels().includes(state.device))state.device=channels()[0];
 const device=state.device,version=data.devices[state.face+"-"+device].version;
 if(device!=="freetype"&&state.mode==="default")state.mode="ttf";
 options("device",Object.fromEntries(channels().map(k=>[k,devices[k]])),device);
 options("hint",Object.fromEntries(Object.entries(labels).filter(([k])=>k!=="default"||device==="freetype")),state.mode);
 options("size",Object.fromEntries(Array.from({length:10},(_,i)=>[i+9,(i+9)+" px"])),state.size);
 const paired=!!data.controls;
 show("chooser",paired);show("compareNote",paired);show("flip",paired);
 if(!paired)state.compare="original";
 $("compare").value=state.compare;
 const start=state.compare==="against"?"固定案":"元の印字";
 const end=state.compare==="fixed"?"固定案":"学習案";
 if(paired){
   const stats=data.controlCounts[{original:"learnedVsOld",fixed:"fixedVsOld",against:"learnedVsFixed"}[state.compare]];
   text("compareNote","選んだ3字の全"+stats.pairs.toLocaleString("ja-JP")+"条件で"+start+"と"+end+"を比べると、"+end+"で区別が増えたのは"+stats.gain+"条件、減ったのは"+stats.loss+"条件。両方が起こった"+stats.both+"条件をどちらにも含みます。固定案は、同じ太さの手本から採った中央値で鱗を描きます。3字は学習案の成績をもとに先に選んでいます。");
 }
 const sheet=compareRows(series());
 const [a,b,events]=sheet[state.size-9],n=state.size+6;
 const from=expand(a),to=expand(b);
 const pin=pixelProbe(from,to,n,events);
 $("plates").replaceChildren();
 for(const [j,pixels] of [from,to,to.map((v,i)=>v-from[i])].entries()){
    const panel=make("figure"),canvas=bitmap(pixels,n,j===2);
    const title=make("figcaption",[start,end,"増減"][j]);
    const small=bitmap(pixels,n,j===2);small.setAttribute("aria-label",state.size+"ピクセルの印字");
    title.append(small);canvas.className="pixels";canvas.setAttribute("aria-label",title.textContent+"の拡大");
    panel.append(title,pin(canvas,title.textContent));$("plates").append(panel);
 }
 const eventsText=events.map(([level,kind,id,side])=>(kind==="white"?"白":"墨")+"の領域 "+id+"（境 "+level+"）が"+(side==="lost"?"区別できなくなる":"区別できるようになる"));
 text("event",(eventsText.length?eventsText.join("。")+"。":"白や墨が分かれて見えるかの判定は変わりませんでした。")+" 増減は濃さの差を4倍に強調し、朱で墨の減少、緑で増加を示します。");
 $("film").replaceChildren();
 for(const [j,[,sample,marks]] of sheet.entries()){
    const s=j+9;
    const b=button("",()=>{state.size=s;film();remember();$("film").children[j].focus({preventScroll:true})});
    const gained=has(marks,"gained"),lost=has(marks,"lost");
    const label=lost?(gained?"得失あり":"消失"):(gained?"改善":"同じ");
    const note=make("span",label);note.className=lost?"worse":gained?"better":"";
    b.setAttribute("aria-pressed",String(s===state.size));
    b.setAttribute("aria-label",s+"px　"+label);
    b.append(s+"px",bitmap(expand(sample),s+6),note);$("film").append(b);
 }
 const losses=[];
 for(const path of Object.keys(data.small)){
   const [name,face,where,form]=path.split("/");
   if(name!==state.name||face!==state.face)continue;
   compareRows(path).forEach(([, ,changes],i)=>{if(has(changes,"lost"))losses.push({device:where,mode:form,size:i+9})});
 }
 $("loss").disabled=!losses.length;
 $("loss").onclick=()=>{
   const rank=losses.findIndex(v=>v.device===device&&v.mode===state.mode&&v.size===state.size);
   Object.assign(state,losses[(rank+1)%losses.length]); film(); remember();
 };
 text("aboutPrint",devices[device]+" "+version+" の試し刷り。上の10字は"+end+"で、表示は濃さ 64・102・140（255が黒）での領域の区別です。「同じ」は全画素の一致を意味しません。この字・太さでいずれかの領域が消えた条件は計"+losses.length+"件です。端末の倍率は100%を推奨します。");
}
function tabs(id,menu,prop){
 const parent=$(id);
 for(const [v,label] of Object.entries(menu)){
  const b=button(label,()=>{
    state[prop]=v;
    if(prop==="format"&&v!=="live")state.mode=v;
    paint();
  });
  b.dataset.key=v;parent.append(b);
 }
}
function highlight(id,v){
 for(const b of $(id).querySelectorAll("button"))b.setAttribute("aria-pressed",String(b.dataset.key===v));
}
function choose(name){
 const art=["bench","entry"].includes(name);
 const fmt=art?"live":state.format;
 Object.assign(state,{name,format:fmt,mark:0});
 $("route").open=false;paint();
}
function link(){
 const s=state;
 if(s.name==="entry")return "#entry";
 const items=[custom()?"bench":code(s.name),s.face,s.format,s.mark+1,s.zoom,s.overlay?"on":"off"];
 if(s.name==="bench")items.push(knobs.map(k=>$(k).value).concat($("join").checked?"1":"0").join(","));
 if(proposed()){
   items.push(s.device,s.mode,s.size);
   if(s.compare!=="original")items.push(s.compare);
 }
 return "#"+items.join("/");
}
// Dragging and keyboard repeat can exceed WebKit's history rate limit.
// Draw every edit, but write the most recent location at most 6.7/s.
let lastUrl=-Infinity,urlTimer;
function remember(){
 clearTimeout(urlTimer);
 const path=link();if(location.hash===path)return;
 const delay=lastUrl+150-performance.now();
 if(delay>0){urlTimer=setTimeout(remember,Math.ceil(delay));return}
 try{history.replaceState(null,"",path);lastUrl=performance.now()}catch{}
}
function restore(){
 const [key,face,fmt,mark,zoom,overlay,opt,mode,pixels,comparison]=location.hash.slice(1).split("/");
 const n=Object.keys(data.cases).find(n=>code(n)===key);
 if(!n&&key!=="bench"&&key!=="entry")return false;
 state=defaults();
 state.name=n||key;
 const has=Object.hasOwn;
 if(has(faces,face))state.face=face;
 if(has(formats,fmt))state.format=fmt;
 if(!n)state.format="live";
 if(/^[12]$/.test(mark))state.mark=Number(mark)-1;
 if(has(scales,zoom))state.zoom=zoom;
 state.overlay=overlay!=="off";
 if(key==="bench"&&opt&&/^\d{1,3}(,\d{1,3}){3},[01]$/.test(opt)){
   const a=opt.split(",");knobs.forEach((k,i)=>{$(k).value=a[i]});
   $("join").checked=a[4]==="1";
 }else if(proposed()){
   if(has(devices,opt))state.device=opt;
   if(has(labels,mode))state.mode=mode;
   if(data.controls&&["fixed","against"].includes(comparison))state.compare=comparison;
   if(/^(?:9|1[0-8])$/.test(pixels))state.size=Number(pixels);
 }
 return true;
}
function paint(save=true){
 const found=active();
 show("entry",state.name==="entry");show("bench",state.name==="bench");show("font",!!found);
 if(!found)state.format="live";
 for(const [id,value] of [["weight",state.face],["font",state.format],["zoom",state.zoom],["short",state.name],["index",state.name]])highlight(id,value);
 $("overlay").checked=state.overlay;
 blind();
 try{
  scan();show("message",false);
 }catch(e){
  show("trial",false);show("print",false);show("multi",false);
  text("message",e.message);show("message",true);
  if(save)remember();
  return;
 }
 show("trial",true);
 state.mark=Math.max(0,Math.min(state.mark,live.rooms.length-1));
 show("multi",live.rooms.length>1);
 options("mark",Object.fromEntries(live.rooms.map((m,j)=>[j,"第"+(m.index+1)+"画"])),state.mark);
 drawProofs();explain();trace();film();
 if(save)remember();
}
function apply(){
 try{
  typed=fromText($("text").value);
  state.mark=0;paint();
 }catch(e){
  typed=null;
  text("message",e.message);show("message",true);show("trial",false);show("multi",false);
 }
}
function build(){
 $("licenses").textContent=spec.licenses;
 for(const [n,t] of Object.entries(keyNames)){
   const b=button(t,()=>choose(n));b.dataset.key=n;
   if(n.startsWith("jmj-")||n.startsWith("jgj-")){
      const root=svg("svg",{viewBox:"0 0 1000 1000","aria-hidden":"true"});
      outline(root,data.cases[n].tests["Regular/ttf"].ink[0]);
      const label=n==="jmj-013152"?"異体":n==="jmj-047991"?"鱗と縦画":n==="jmj-035172"?"狭い囲み":n==="jgj-001224"?"外字":"";
      b.replaceChildren(root);
      if(label)b.append(label);
      b.title=code(n)+" "+data.cases[n].code;
      b.setAttribute("aria-label",b.title+" "+t);
   }
   $("short").append(b);
 }
 for(const [n,draw] of Object.entries(data.cases)){
   const b=button("",()=>{choose(n);$("desk").scrollIntoView();$("title").focus({preventScroll:true})});
   b.dataset.key=n;
   b.setAttribute("aria-label",code(n)+" "+draw.code);
   if(data.eligible.includes(n))b.className="candidate";
   const root=svg("svg",{viewBox:"0 0 1000 1000","aria-hidden":"true"});
   outline(root,draw.tests["Regular/ttf"].ink[0]);
   b.append(root,code(n));$("index").append(b);
 }
 $("title").tabIndex=-1;
 tabs("weight",faces,"face");tabs("font",formats,"format");tabs("zoom",scales,"zoom");
 $("mark").onchange=()=>{state.mark=Number($("mark").value);paint()};
 $("overlay").onchange=()=>{state.overlay=$("overlay").checked;paint()};
 for(const k of [...knobs,"join"])$(k).oninput=()=>{state.mark=0;paint()};
 $("reset").onclick=()=>{knobs.forEach(k=>{$(k).value=$(k).defaultValue});$("join").checked=false;paint()};
 $("apply").onclick=apply;
 $("text").oninput=()=>{
   typed=null;show("trial",false);show("multi",false);
   text("message","入力後に「この原稿で比較」を押してください。");show("message",true);
 };
 $("sample").onclick=()=>{$("text").value="1:12:13:46:32:46:168$1:2:2:46:32:154:32$1:22:23:154:32:154:168$1:2:0:46:98:150:98$1:2:2:46:168:154:168";apply()};
 $("open").onchange=async()=>{
   const f=$("open").files[0];$("open").value="";
   if(!f)return;
   if(f.size>131072){text("message","128 KiB までの原稿を選んでください。");show("message",true);show("trial",false);return;}
   try{
     const s=await f.text();
     if(state.name!=="entry")return;
     $("text").value=s;apply();
   }catch{
     text("message","原稿を読み取れませんでした。");show("message",true);show("trial",false);
   }
 };
 for(const id of ["device","hint","size","compare"])$(id).onchange=()=>{
   state.compare=$("compare").value;
   state.device=$("device").value;state.mode=$("hint").value;state.size=Number($("size").value);
   film();remember();
 };
 const nav=()=>{
   clearTimeout(urlTimer);
   if(restore()){
     paint();
     if(proposed()&&state.compare!=="original")$("print").scrollIntoView();
     return;
   }
   const section=location.hash.slice(1);
   if(section==="notes"||section==="list"){
     paint(false);$(section).scrollIntoView();
   }else{state=defaults();paint();window.scrollTo(0,0)}
 };
 window.addEventListener("hashchange",nav);
 nav();
}
async function asset(key){
 let bytes;
 if(local)bytes=Uint8Array.from(atob(local[key]),c=>c.charCodeAt(0));
 else{
   const r=await fetch(spec[key].file,{credentials:"omit",cache:"no-cache"});
   if(!r.ok)throw Error("データを取得できません。");
   bytes=new Uint8Array(await r.arrayBuffer());
 }
 if(bytes.length!==spec[key].size)throw Error("データの大きさが異なります。");
 if(crypto.subtle){
   const digest=await crypto.subtle.digest("SHA-256",bytes);
   const sum=Array.from(new Uint8Array(digest),v=>v.toString(16).padStart(2,"0")).join("");
   if(sum!==spec[key].hash)throw Error("データの内容が異なります。再読み込みしてください。");
 }
 return bytes;
}
async function load(){
 const [wasm,packed]=await Promise.all([asset("engine"),asset("marks")]);local=null;
 const stream=new Blob([packed]).stream().pipeThrough(new DecompressionStream("gzip"));
 data=JSON.parse(await new Response(stream).text());
 if(data.format!==1||Object.keys(data.cases).length!==34||data.eligible.length!==3)throw Error("図版が不足しています。");
 engine=(await WebAssembly.instantiate(wasm,{})).instance.exports;
 show("book",true);build();show("waiting",false);
}
load().catch(e=>{show("book",false);text("waiting","比較を始められません。"+e.message);console.error(e)});
})();
