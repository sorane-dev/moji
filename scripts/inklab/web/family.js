"use strict";
const $=id=>document.getElementById(id);
const node=(tag,text,cl)=>{
  const e=document.createElement(tag);
  if(text!==undefined)e.textContent=text;
  if(cl)e.className=cl;
  return e;
};
const nS="http://www.w3.org/2000/svg";
const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
const signed=n=>(n>0?"+":"")+n;
const cpName=c=>"U+"+c.codePointAt(0).toString(16).toUpperCase().padStart(4,"0");
const styleName=s=>s==="mincho"?"明朝":"ゴシック";
const maxUnique=256,limit=200;
const on=(id,key,action)=>$(id).addEventListener(key,event=>attempt(()=>action(event)));
function message(text,bad=false){
  $("status").textContent=text;$("status").dataset.error=String(bad);
}
function explainError(e){message(e.message||String(e),true)}
function attempt(f){try{const t=f();if(t?.catch)t.catch(explainError)}catch(e){explainError(e)}}
function button(text,action,hint){
  const e=node("button",text);e.type="button";
  if(hint){e.title=hint;e.setAttribute("aria-label",hint)}
  e.addEventListener("click",()=>attempt(action));return e;
}
function pressed(e,value){e.setAttribute("aria-pressed",String(Boolean(value)))}
function canvas(n,m=n){const e=node("canvas");e.width=n;e.height=m;return e}
function context(c){return c.getContext("2d",{willReadFrequently:true})}
function download(name,data,type){
  const a=node("a");a.download=name;
  a.href=URL.createObjectURL(data instanceof Blob?data:new Blob([data],{type}));
  document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),10000);
}
function bytes64(data){
  let s="";
  for(let i=0;i<data.length;i+=4096)s+=String.fromCharCode(...data.subarray(i,i+4096));
  return btoa(s);
}
let engine,mode="mincho",state,active,artView="diff",selected=0,drag=null,drawInk=null;
let deferred=0,penFile="",batch=null;
const pages=new Map(),histories=new Map();
const chosen=()=>state.focus;
const host=(s=state)=>s.style==="mincho"?1:0;
const letter=c=>engine.letter(state.style,c,state.imports);
const lookup=(s,c)=>s.imports.has(c)||engine.library[s.style].has(c);
const plateName=s=>"BIZUD"+(host(s)?"Mincho":"Gothic")+(s.profile==="regular"?"-Regular":"-Bold");
const reference=s=>s.profile==="own"?s.own:s.profile==="none"?engine.charts[engine.info.anchors[host(s)]]:engine.charts[plateName(s)];
const codeText=s=>distinct(s.line);
function newState(style){
  return {style,focus:"口",line:"口杜松桜樺石語申州我長手青",profile:"none",enabled:Array(16).fill(false),mix:100,scope:"all",
    hints:[],locals:[],own:null,imports:new Map()};
}
function snapshot(s=state){
  return {...s,enabled:s.enabled.slice(),hints:s.hints.map(v=>v.slice()),locals:s.locals.map(v=>v.slice())};
}
function historyFor(){
  if(!histories.has(mode))histories.set(mode,[[],[]]);
  return histories.get(mode);
}
function remember(s=snapshot()){
  const [past,future]=historyFor();past.push(s);if(past.length>45)past.shift();future.length=0;
  buttons();
}
function buttons(){
  const [past,future]=historyFor();
  $("undo").disabled=!past.length;$("redo").disabled=!future.length;
  $("reset").disabled=!state.hints.length&&!state.locals.length;
}
function undo(way){
  const h=historyFor();if(!h[way].length)return;
  h[1-way].push(snapshot());state=h[way].pop();pages.set(mode,state);
  selected=0;drag=null;batch=null;refresh(true);
  message(way?"変更をやり直しました。":"ひとつ前の指定に戻しました。");
}
function verifyLine(s,line){
  if(typeof line!=="string"||[...line].length>512)throw Error("組み見本は512文字までです。");
  const list=distinct(line);
  if(!list.length||list.length>maxUnique)throw Error("組み見本に1〜256種類の文字を入れてください。");
  const unknown=list.filter(c=>!lookup(s,c));
  if(unknown.length)throw Error("原稿にない字　"+unknown.slice(0,16).join("")+"　「収録字を探す」から選べます。");
  return line.replace(/\s/gu,"");
}
function identify(c){
  if(state.imports.has(c)){
    const k=currentProposal(state,c);
    if(k>=0)return "選び直し　"+reviewLabels(mode,c,k)+"　"+cpName(c);
    return "持ち込み　"+cpName(c);
  }
  const book=engine.book,i=[...book.query].indexOf(c);
  if(i<0)return (book.ref.includes(c)?"手本にもある字":"既存字")+"　Noto CJK";
  const prefix=book.chosen[i]?"他の字の中から復元":book.styles[mode].traced.includes(i)?"予測した墨から輪郭化":"部品から合成";
  return prefix+"　"+book.labels[i];
}
function knownWord(c){
  return c.codePointAt(0)>=0xe000&&c.codePointAt(0)<=0xf8ff?cpName(c):c;
}
function refresh(full=false){
  if(full){
    const goal=reference(state),enabled=state.enabled;
    active={design:engine.fit(mode,goal,enabled)};
    $("line").value=state.line;
    $("profile").querySelector('option[value="own"]').disabled=!state.own;
    $("profile").value=state.profile;$("scope").value=state.scope;
    $("mix").value=state.mix;
    pressed($("mincho"),mode==="mincho");pressed($("gothic"),mode==="gothic");
    refreshChart();listChars();loadTile();
  }
  const effects=editsFor(state,letter,active.design,engine.info.fit);
  Object.assign(active,effects,{drafts:new Map()});
  $("focus").value=chosen();
  $("origin").textContent=identify(chosen());
  $("ratio").textContent=state.mix+"%";$("mix").disabled=!state.enabled.some(Boolean);
  $("explain").textContent={
    all:"30通りの変化を使い、周りの線や余白に合わせて動かします。",
    basic:"6通りの変化だけを使い、縦横の太さ・位置・大きさを調整します。",
    detail:"手本の中で全体の太さ、位置、大きさと重なる変化を抑えます。"
  }[state.scope];
  buttons();rulerValues();instructionList();paintArt();peerList();proofSoon();showReview();
}
function begin(style){
  if(state)pages.set(mode,state);
  mode=style;
  state=pages.get(mode)||newState(mode);
  if(!pages.has(mode)){
    state.hints=measures("initial");
    pages.set(mode,state);
  }
  selected=0;drag=null;batch=null;refresh(true);
}
function focusOn(c){
  if(!c||[...c].length!==1||!lookup(state,c))throw Error("「収録字を探す」から一字を選んでください。");
  state.focus=c;selected=0;
  $("focus").value=c;$("origin").textContent=identify(c);
  paintArt();peerList();proofSoon();showReview();
}
function draft(c){
  if(!active.drafts.has(c)){
    const shape=letter(c);
    const raw={coords:Array.from(shape.x),on:shape.on,ends:shape.ends,hidden:[]};
    const made=shape.draw(active.theta,state.locals);
    const original=shape.draw(active.before);
    const p=made.parts[0];
    active.drafts.set(c,{raw,made,original:original.parts[0],p,
      start:new Path2D(pairPath(raw)),end:new Path2D(pairPath(p))});
  }
  return active.drafts.get(c);
}
function readMeasured(c,axis){
  if(state.imports.has(c)&&c==="口")return null;
  const body=letter(c),side=body.handles(axis);
  if(side.length!==4)return null;
  return side;
}
function measures(which){
  const style=host();
  // From family_hints.crossings, measured once from the bold proof at
  // 512 px. No other letter is consulted to create these two presets.
  const values=style?[[127,271,720,866],[185,277,727,823]]:[[108,218,783,893],[117,214,752,852]];
  const body=letter("口"),list=[];
  for(const axis of [0,1]){
    const side=readMeasured("口",axis);
    if(!side)throw Error("持ち込んだ口には定規を使えません。");
    const before=which==="initial"?body.x:draft("口").original.coords;
    const n=side.map((i,j)=>clamp(values[axis][j]-before[2*i+axis],-limit,limit));
    if(which==="eight")side.forEach((p,j)=>list.push(["口",p,axis,n[j],null]));
    else list.push(["口",side[1],axis,which==="two"?clamp(n[1]-n[0],-limit,limit):axis===0?32:18,side[0]]);
  }
  return list;
}
function rulerValues(){
  for(const [axis,k,label] of [[0,"left","vAmount"],[1,"topBar","hAmount"]]){
    const side=readMeasured("口",axis);
    const row=state.hints.find(h=>h[0]==="口"&&h[2]===axis&&h[4]!==null);
    $(k).disabled=!side;
    if(!side){$(label).textContent="—";continue}
    const v=row?row[3]:0,p=draft("口"),a=2*side[0]+axis,b=2*side[1]+axis;
    const width=r=>r.coords[b]-r.coords[a];
    $(label).textContent=signed(v)+"　実測 "+width(p.original)+" → "+width(p.p);
    $(k).min=Math.min(axis===0?-60:-40,v);$(k).max=Math.max(axis===0?110:90,v);$(k).value=v;
  }
  for(const id of ["two","eight"])$(id).disabled=state.imports.has("口");
}
function putHint(c,index,axis,amount,other=null,local=false){
  const list=local?state.locals:state.hints;
  const i=list.findIndex(h=>h[0]===c&&h[1]===index&&h[2]===axis&&h[4]===other);
  if(i>=0)list.splice(i,1);
  if(amount!==0){
    if(list.length>=512)throw Error("一度に残せる指示は512件までです。");
    list.push([c,index,axis,clamp(nearest(amount),-limit,limit),other]);
  }
}
function instructionList(){
  const block=$("hints");
  block.replaceChildren();
  $("count").textContent=(state.hints.length+state.locals.length)+"件";
  for(const name of ["hints","locals"]){
    for(const [j,h] of state[name].entries()){
      const [c,k,axis,amt,b]=h;
      const row=node("div",undefined,"row space");
      const pick=button(knownWord(c)+"  "+(k+1),()=>{
        focusOn(c);selected=k;artView="nodes";paintArt();
      });
      const label=(b!==null?"幅 "+(b+1)+"–"+(k+1)+"　":"")+(axis===0?"横":"縦")+" "+signed(amt)+(name==="locals"?"　個別":"");
      row.append(pick,node("small",label),button("外す",()=>{remember();state[name].splice(j,1);refresh()}));
      block.append(row);
    }
  }
}


// Compare solids before and after, without tracing the control polygon.
function paintOutline(el,entry,view,id=null){
  const ctx=context(el),padding=id===null?36:62;
  const side=1000+2*padding;
  ctx.setTransform(el.width/side,0,0,el.width/side,0,0);
  ctx.globalCompositeOperation="source-over";ctx.fillStyle="white";ctx.fillRect(0,0,side,side);
  ctx.translate(padding,padding);
  if(id!==null&&$("grid").checked){
    ctx.lineWidth=1.8;ctx.strokeStyle="#e1e4dc";ctx.strokeRect(0,0,1000,1000);
    ctx.beginPath();
    for(const t of [250,500,750]){ctx.moveTo(t,0);ctx.lineTo(t,1000);ctx.moveTo(0,t);ctx.lineTo(1000,t)}
    ctx.setLineDash([9,7]);ctx.stroke();ctx.setLineDash([]);
  }
  if(view==="diff"){
    ctx.fillStyle="#ca6039";ctx.fill(entry.start);
    ctx.globalCompositeOperation="multiply";ctx.fillStyle="#00897c";ctx.fill(entry.end);
    ctx.globalCompositeOperation="source-over";
  }else{
    ctx.fillStyle=view==="nodes"?"#344044":"#101719";ctx.fill(entry.end);
  }
  if(view==="nodes"){
    const {on,coords:x}=entry.p;
    const mark=(i,r)=>{ctx.beginPath();ctx.arc(x[i*2],x[i*2+1],r,0,2*Math.PI)};
    ctx.strokeStyle="#c48e39";ctx.lineWidth=2;ctx.beginPath();
    for(let i=0;i<on.length;i++)if(!on[i]){
      const j=letter(chosen()).next[i];
      if(on[j]){ctx.moveTo(x[2*i],x[2*i+1]);ctx.lineTo(x[2*j],x[2*j+1])}
      else{ctx.moveTo(x[2*i],x[2*i+1]);ctx.lineTo(x[2*i-2],x[2*i-1])}
    }
    ctx.stroke();
    const r=on.length>350?5:on.length>170?7:9;
    ctx.lineWidth=2;ctx.strokeStyle="#394f4f";
    for(let i=0;i<on.length;i++){
      ctx.fillStyle=on[i]?"#72e3ce":"#f7cb73";
      if(on[i])mark(i,r);
      else{ctx.beginPath();ctx.rect(x[2*i]-r*.8,x[2*i+1]-r*.8,r*1.6,r*1.6)}
      ctx.fill();ctx.stroke();
    }
    mark(id,14);ctx.fillStyle="#bc4923";ctx.fill();ctx.strokeStyle="white";ctx.stroke();
    if(!$("local").checked){
      const target=entry.original.coords.slice(2*id,2*id+2);
      for(const [c,i,axis,v,b] of state.hints)if(c===chosen()&&i===id&&b===null)target[axis]+=v;
      ctx.beginPath();ctx.arc(...target,20,0,Math.PI*2);ctx.strokeStyle="#b64425";ctx.lineWidth=3;ctx.stroke();
    }
  }
}
const swatch=canvas(128);
function measureInk(path){
  const ctx=context(swatch);
  ctx.setTransform(.128,0,0,.128,0,0);ctx.clearRect(0,0,1000,1000);
  ctx.fillStyle="black";ctx.fill(path);
  const pixels=ctx.getImageData(0,0,128,128).data;
  const mask=new Uint8Array(130*130),stack=new Int32Array(mask.length);
  let alpha=0,black=0,voids=0;
  for(let i=0;i<16384;i++){
    const a=pixels[i*4+3];alpha+=a;
    if(a>=128)mask[((i>>7)+1)*130+1+(i&127)]=1;
  }
  const four=[1,-1,130,-130],eight=four.concat([129,131,-129,-131]);
  for(let j=0;j<mask.length;j++){
    const color=mask[j];if(color===2)continue;
    const steps=color?eight:four;
    let n=1,count=0;
    stack[0]=j;mask[j]=2;
    while(n){
      const i=stack[--n];count++;
      for(let k=0;k<steps.length;k++){
        const d=i+steps[k];
        if(mask[d]===color){stack[n++]=d;mask[d]=2}
      }
    }
    if(count>=7&&j>0){if(color)black++;else voids++}
  }
  return {mass:100*alpha/(16384*255),black,voids};
}
function inkDelta(entry){
  if(!entry.stats){
    const a=measureInk(entry.start),b=measureInk(entry.end);
    entry.stats={a,b,warning:a.black!==b.black||a.voids!==b.voids};
  }
  return entry.stats;
}
function paintArt(){
  const c=chosen(),body=letter(c),entry=draft(c);
  selected=clamp(selected,0,body.n-1);
  paintOutline($("art"),entry,artView,selected);
  for(const k of ["ink","diff","nodes"])pressed($(k),artView===k);
  $("control").hidden=artView!=="nodes";
  $("art").classList.toggle("editing",artView==="nodes");
  $("legend").hidden=artView!=="diff";
  $("num").textContent=(selected+1)+"/"+body.n+(body.on[selected]?"　節点":"　制御点");
  const {a,b,warning}=inkDelta(entry);
  $("measure").textContent="黒み "+a.mass.toFixed(1)+" → "+b.mass.toFixed(1)+"%　島 "+a.black+" → "+b.black+"　穴 "+a.voids+" → "+b.voids;
  $("measure").classList.toggle("warning",warning);
}
function locationOn(el,e,width,pad=0){
  const r=el.getBoundingClientRect();
  return [(e.clientX-r.left)*(width+2*pad)/r.width-pad,(e.clientY-r.top)*(width+2*pad)/r.height-pad];
}
function moveHint(p,delta,initial){
  const [c,i,local]=p;
  const ref=draft(c).original.coords;
  for(const axis of [0,1]){
    const ix=i*2+axis;
    if(local){
      const old=initial.locals.find(h=>h[0]===c&&h[1]===i&&h[2]===axis);
      putHint(c,i,axis,(old?.[3]||0)+delta[axis],null,true);
    }else{
      const prev=initial.hints.find(h=>h[0]===c&&h[1]===i&&h[2]===axis&&h[4]===null);
      const a=prev?.[3]??p[3][ix]-ref[ix];
      if(!delta[axis]&&!prev){
        putHint(c,i,axis,0);
      }else putHint(c,i,axis,a+delta[axis]);
    }
  }
  refresh();
}
function pointerStart(e){
  if(artView!=="nodes"||drag||e.button!==0)return;
  const point=locationOn($("art"),e,1000,62),coords=draft(chosen()).p.coords;
  let best=Infinity,hit=0;
  for(let i=0;i<coords.length;i+=2){
    const d=(point[0]-coords[i])**2+(point[1]-coords[i+1])**2;
    if(d<best){hit=i>>1;best=d}
  }
  if(best>68**2)return;
  selected=hit;
  paintArt();
  const c=chosen();
  $("art").focus({preventScroll:true});$("art").setPointerCapture(e.pointerId);
  $("art").classList.add("drag");
  const shared=letter(c).draw(active.theta).parts[0].coords;
  drag={id:e.pointerId,point,data:[c,hit,$("local").checked,shared],saved:snapshot(),moved:false};
  e.preventDefault();
}
function pointerMove(e){
  if(!drag||drag.id!==e.pointerId)return;
  const pos=locationOn($("art"),e,1000,62);
  const shift=pos.map((v,k)=>nearest(v-drag.point[k]));
  if(!drag.moved&&!shift.some(Boolean))return;
  if(!drag.moved){drag.moved=true;remember(drag.saved)}
  moveHint(drag.data,shift,drag.saved);
}
function pointerEnd(e){
  if(!drag||drag.id!==e.pointerId)return;
  drag=null;$("art").classList.remove("drag");proofSoon();
}
function rotatePoint(n){
  const count=letter(chosen()).n;
  selected=(selected+n+count)%count;paintArt();
}
function keyEdit(e){
  if(artView!=="nodes"||e.altKey||e.metaKey||e.ctrlKey)return;
  if(e.key==="["||e.key==="]"){rotatePoint(e.key==="["?-1:1);e.preventDefault();return}
  const shifts={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]};
  if(!Object.hasOwn(shifts,e.key))return;
  e.preventDefault();
  const s=snapshot(),c=chosen();
  if(!e.repeat)remember(s);
  const p=[c,selected,$("local").checked,letter(c).draw(active.theta).parts[0].coords];
  moveHint(p,shifts[e.key].map(v=>v*(e.shiftKey?10:1)),s);
}
function peerList(){
  const peers=distinct(state.line+"杜桜我申語州").filter(c=>c!==chosen()).slice(0,4);
  const box=$("peers");box.replaceChildren();
  let total=0,moved=0;
  for(const c of peers){
    const row=draft(c),el=canvas(198);
    paintOutline(el,row,"diff");
    const b=button("",()=>focusOn(c),knownWord(c)+"を表示");
    b.append(el);box.append(b);
    const base=row.original.coords,now=row.p.coords;
    for(let j=0;j<base.length;j+=2){
      total++;
      if(now[j]!==base[j]||now[j+1]!==base[j+1])moved++;
    }
  }
  $("changed").textContent="手本を反映した後、指示により "+total+" 点中 "+moved+" 点が移動。色は原稿との差です。";
}


function preview(entry,size,before){
  const svg=document.createElementNS(nS,"svg");
  for(const [k,v] of Object.entries({width:size,height:size,viewBox:"0 0 1000 1000",fill:"currentColor","aria-hidden":"true"}))svg.setAttribute(k,v);
  const path=document.createElementNS(nS,"path");path.setAttribute("d",pairPath(before?entry.raw:entry.p));
  svg.append(path);return svg;
}
function proofSoon(){
  cancelAnimationFrame(deferred);
  deferred=requestAnimationFrame(()=>attempt(proof));
}
function proof(){
  const px=+$("px").value;
  $("unit").textContent=px+" px";
  const samples=$("samples");
  samples.classList.toggle("vertical",$("vertical").checked);
  samples.classList.toggle("reverse",$("negative").checked);
  samples.replaceChildren();
  for(const before of $("both").checked?[true,false]:[false]){
    const block=node("article"),run=node("div",undefined,"run");
    block.append(node("b",before?"原稿":"補正後"),run);
    for(const c of state.line){
      const row=draft(c),b=button("",()=>focusOn(c),knownWord(c)+" "+(before?"原稿":"補正後"));
      b.append(preview(row,px,before));pressed(b,c===chosen());
      run.append(b);
    }
    samples.append(block);
  }
  const used=codeText(state);
  $("caption").textContent=styleName(mode)+"　"+[...state.line].length+"文字・"+used.length+"字種　保存するのは組み見本の補正後の形です。";
  const box=$("warningsList");box.replaceChildren();
  for(const c of used){
    const row=draft(c),test=inkDelta(row);
    const edge=row.p.coords.some(v=>v<0||v>1000);
    if(!test.warning&&!edge)continue;
    const msg=(test.warning?"島・穴の数":"")+(edge?"　枠外の点":"");
    box.append(button(knownWord(c)+"　"+msg,()=>{focusOn(c);$("board").scrollIntoView({block:"center"})}));
  }
  $("warningTitle").textContent="確認の目安　島・穴の数が変わった字、枠外の点がある字 "+box.childElementCount+" / "+used.length;
}
function lineFromBox(){
  const line=verifyLine(state,$("line").value);
  if(line!==state.line){remember();state.line=line;peerList()}
  $("line").value=state.line;
  proofSoon();showReview();message("組み見本を更新しました。");
}
function exampleText(text){
  if(state.line!==text){remember();state.line=verifyLine(state,text)}
  $("line").value=state.line;peerList();proofSoon();
}
function listChars(){
  const book=engine.book;
  const sets=[
    ["読み込んだ曲線",[...state.imports.keys()]],
    ["手本16字",[...book.ref]],
    ["復元した漢字",[...book.query].filter((c,i)=>book.chosen[i])],
    ["組み合わせた漢字など",[...book.query].filter((c,i)=>!book.chosen[i])],
    ["組版確認用の既存字",[...book.extra].slice(16)]
  ];
  $("coverage").textContent="原稿 "+[...book.chars].length+"字　持ち込み "+state.imports.size+"字";
  if(!$("alphabet").open)return;
  const box=$("sets");box.replaceChildren();
  for(const [title,chars] of sets)if(chars.length){
    box.append(node("h3",title));
    for(const c of chars){
      box.append(button(knownWord(c),()=>{
        focusOn(c);$("board").scrollIntoView({block:"center"});
      },knownWord(c)+"　"+cpName(c)));
    }
  }
}
function bitmap(mask){
  const el=canvas(128),ctx=context(el),image=ctx.createImageData(128,128);
  for(let i=0;i<mask.length;i++){
    const v=255-mask[i];image.data.set([v,v,v,255],4*i);
  }
  ctx.putImageData(image,0,0);return el;
}
function pixels(el,ox=0,oy=0){
  const data=context(el).getImageData(ox,oy,128,128).data;
  const mask=new Uint8Array(16384);
  for(let j=0;j<mask.length;j++){
    const k=4*j;
    mask[j]=nearest((255-(.299*data[k]+.587*data[k+1]+.114*data[k+2]))*data[k+3]/255);
  }
  return mask;
}
const useful=mask=>mask.some(v=>v>=128)&&mask.some(v=>v<128);
function refreshChart(){
  const container=$("faces"),chart=reference(state);container.replaceChildren();
  $("used").textContent=state.enabled.filter(Boolean).length+" / 16 字";
  for(const [i,c] of [...engine.book.ref].entries()){
    const ink=chart[i],has=useful(ink);
    const btn=button("",()=>{
      remember();
      leaveExample();if(state.profile==="none"){state.profile="own";state.own=chart.slice()}
      state.enabled[i]=!state.enabled[i];
      $("tile").value=String(i);
      refresh(true);
    },c+(has?"の手本を切り替える":"の手本は白紙"));
    pressed(btn,state.enabled[i]);
    if(has)btn.append(bitmap(ink));
    else{btn.className="blank";btn.append(node("span",c));btn.disabled=true}
    container.append(btn);
  }
  $("instruction").textContent=state.profile==="none"?
    "今は手本を使いません。上の字を押すと、原稿を手本に加えます。":
    "押した字だけを切り替えます。台紙は左上から横に4字ずつ。使わない枠は白紙にします。";
}
function leaveExample(){
  if(state.profile==="none"&&!state.imports.has("口")&&
     JSON.stringify(state.hints)===JSON.stringify(measures("initial")))state.hints=[];
}
function activateRefs(test){
  remember();leaveExample();
  if(state.profile==="none"){state.own=reference(state).slice();state.profile="own"}
  state.enabled=reference(state).map((mask,i)=>useful(mask)&&test(i));refresh(true);
}
function sheet(){const el=canvas(512);const ctx=context(el);
  reference(state).forEach((mask,i)=>ctx.drawImage(bitmap(mask),i%4*128,(i>>2)*128));return el;
}
function toPNG(el,name){el.toBlob(blob=>blob?download(name,blob):message("画像を保存できません。",true),"image/png")}
async function useSheet(file){
  if(!file)return;
  if(file.size>16777216)throw Error("PNG の容量を16 MB以下にしてください。");
  const header=new DataView(await file.slice(0,24).arrayBuffer());
  if(header.byteLength<24||header.getUint32(0)!==0x89504e47||header.getUint32(4)!==0x0d0a1a0a)
    throw Error("4×4字の PNG を選んでください。");
  const n=header.getUint32(16);
  if(n<256||n>4096||n%4||n!==header.getUint32(20))throw Error("一辺256〜4096画素、4の倍数の正方形で用意してください。");
  const img=await createImageBitmap(file);
  const el=canvas(512),ctx=context(el);ctx.imageSmoothingQuality="high";
  ctx.drawImage(img,0,0,512,512);img.close();
  const data=Array.from({length:16},(_,i)=>pixels(el,(i%4)*128,(i>>2)*128));
  const use=data.map(useful);
  if(!use.some(Boolean))throw Error("手本に黒い線が見つかりません。");
  remember();leaveExample();state.own=data;state.profile="own";state.enabled=use;state.mix=100;
  refresh(true);message("手本を端末内で読み取りました。白紙の枠を除いて反映しました。");
}
function loadTile(){
  if(!state)return;
  const m=reference(state)[+$("tile").value];
  context($("sketch")).drawImage(bitmap(m),0,0,384,384);
  $("pt").value=$("sizeInk").value;
}
function inkLine(e,begin=false){
  const el=$("sketch"),ctx=context(el);
  if(begin){if(e.button!==0)return;el.setPointerCapture(e.pointerId)}
  if(!begin&&drawInk?.id!==e.pointerId)return;
  const pt=locationOn(el,e,384);
  ctx.strokeStyle=$("eraser").checked?"white":"black";
  ctx.lineCap="round";ctx.lineWidth=3*+$("sizeInk").value;
  ctx.beginPath();ctx.moveTo(...(begin?pt:drawInk.pt));ctx.lineTo(...pt);ctx.stroke();
  drawInk={id:e.pointerId,pt};e.preventDefault();
}
function applyTile(){
  const next=reference(state).slice(),i=+$("tile").value;
  const el=canvas(128);context(el).drawImage($("sketch"),0,0,128,128);
  next[i]=pixels(el);
  remember();leaveExample();state.own=next;state.profile="own";state.enabled[i]=useful(next[i]);
  refresh(true);message(engine.book.ref[i]+" の手本を更新しました。");
}


function serialize(){
  const imported=[...state.imports].map(([c,t])=>({cp:c.codePointAt(0),points:Array.from(t)}));
  const config={style:mode,focus:state.focus,line:state.line,profile:state.profile,
    enabled:state.enabled,mix:state.mix,scope:state.scope,hints:state.hints,locals:state.locals,
    sheet:state.profile==="own"?state.own.map(bytes64):null,imported};
  return {format:"ink-lab-family/1",stamp:engine.stamp,config,coefficients:Array.from(active.theta),
    positions:codeText(state).map(c=>[c,draft(c).p.coords])};
}
function saveAll(){
  lineFromBox();
  const chars=codeText(state),rows=chars.map(c=>draft(c).made);
  const {ps,bytes}=engine.font(mode,rows);
  const record=serialize();
  const files={...engine.credits,[ps+".otf"]:bytes,"family.json":JSON.stringify(record)+"\n"};
  const log=["Unicode\tChar\tSource\tOriginal ink %\tEdited ink %\tIslands before\tIslands after\tCounters before\tCounters after"];
  for(const c of chars){
    const e=draft(c),{a,b}=inkDelta(e);
    files["svg/"+cpName(c)+".svg"]=pairSVG(e.made);
    const excelValue=/^[=+@-]/.test(c)?"'"+c:c;
    log.push([cpName(c),excelValue,identify(c),a.mass.toFixed(3),b.mass.toFixed(3),a.black,b.black,a.voids,b.voids].join("\t"));
  }
  files["changes.tsv"]=log.join("\n")+"\n";
  files["README.txt"]="作字実験室　一字の直しを全体に\n"+styleName(mode)+"　"+chars.length+"字\n"+
    "全角1,000、横組みの基準は左上から880。編集記録は同版の family.html に読み込めます。\n"+
    "原稿と UD の見本の出所は各 OFL と IDS の記録を参照。派生フォントは SIL OFL 1.1。\n"+
    "実験用の下案です。配布前に権利、文字の同定、線の交差と空きを確認してください。\n"+
    (state.profile==="own"?"family.json は指定した手本の画素を含みます。\n":"")+
    "モデル "+engine.info.files["model.safetensors"]+"\n";
  download(ps+".zip",formZip(files),"application/zip");
  message(chars.length+"字分の OTF、SVG、変化の表、編集記録と出典を保存しました。");
}


function validate(record){
  const check=ok=>{if(!ok)throw Error("編集記録の文字・指示・版が一致しません。")};
  check(record?.format==="ink-lab-family/1"&&engine.compatible.includes(record.stamp));
  const cfg=record.config;
  check(["gothic","mincho"].includes(cfg.style));
  const next=newState(cfg.style);
  check(Array.isArray(cfg.imported));
  if(cfg.imported.length)next.imports=parseCurves({format:"ink-lab-curves/1",style:cfg.style,rows:cfg.imported});
  next.line=verifyLine(next,cfg.line);next.focus=cfg.focus;check(lookup(next,next.focus));
  check(["none","regular","bold","own"].includes(cfg.profile));next.profile=cfg.profile;
  if(cfg.profile==="own"){
    check(cfg.sheet?.length===16);
    next.own=cfg.sheet.map(text=>{
      check(typeof text==="string"&&text.length===21848);
      const a=Uint8Array.from(atob(text),c=>c.charCodeAt(0));
      check(a.length===16384);return a;
    });
  }
  const goal=reference(next);
  check(Array.isArray(cfg.enabled)&&cfg.enabled.length===16&&cfg.enabled.every((v,i)=>typeof v==="boolean"&&(!v||cfg.profile!=="none"&&useful(goal[i]))));
  next.enabled=cfg.enabled;
  check(Number.isInteger(cfg.mix)&&cfg.mix>=0&&cfg.mix<=140);
  check(["basic","all","detail"].includes(cfg.scope));
  next.mix=cfg.mix;next.scope=cfg.scope;
  const fetch=c=>engine.letter(cfg.style,c,next.imports);
  for(const tag of ["hints","locals"]){
    const ids=new Set();
    check(Array.isArray(cfg[tag])&&cfg[tag].length<=512);
    for(const hint of cfg[tag]){
      check(Array.isArray(hint)&&hint.length===5);
      const [c,i,axis,v,b]=hint;
      check(lookup(next,c)&&Number.isInteger(v)&&Math.abs(v)<=limit);
      check(b===null||tag==="hints");
      fetch(c).row(i,axis,b);
      const key=JSON.stringify([c,i,axis,b]);
      check(!ids.has(key));ids.add(key);
    }
    next[tag]=cfg[tag];
  }
  const design=engine.fit(next.style,goal,next.enabled);
  const {theta}=editsFor(next,fetch,design,engine.info.fit);
  const chars=codeText(next);
  check(record.coefficients?.length===modes&&theta.every((q,i)=>Math.abs(q-record.coefficients[i])<1e-6));
  check(record.positions?.length===chars.length);
  for(const [i,c] of chars.entries()){
    const [key,coords]=record.positions[i],actual=fetch(c).draw(theta,next.locals).parts[0].coords;
    check(c===key&&actual.length===coords.length&&actual.every((v,j)=>v===coords[j]));
  }
  return next;
}
function replacePage(s){
  const previous=pages.get(s.style)||newState(s.style);
  mode=s.style;state=s;pages.set(mode,state);remember(snapshot(previous));
  batch=null;drag=null;selected=0;refresh(true);
}
async function importFile(file,kind){
  if(!file)return;
  if(file.size>10485760)throw Error("10 MB までの JSON を選んでください。");
  const record=JSON.parse(await file.text());
  if(kind==="restore"){
    const next=validate(record);
    replacePage(next);message("座標と推定値を確認し、編集を再開しました。");
  }else{
    const inputs=parseCurves(record);
    for(const c of inputs.keys())engine.letter(record.style,c,inputs);
    const prev=pages.get(record.style)||newState(record.style),next=snapshot(prev);
    next.imports=new Map([...prev.imports,...inputs]);
    checkImports(next.imports);
    const keep=h=>!inputs.has(h[0]);
    next.hints=next.hints.filter(keep);next.locals=next.locals.filter(keep);
    next.line=verifyLine(next,[...inputs.keys()].join(""));next.focus=[...inputs.keys()][0];
    replacePage(next);message("持ち込みの原稿 "+inputs.size+" 字を開きました。手本と他の字への指示を引き継ぎました。");
  }
}
function printSample(){
  lineFromBox();
  const vertical=$("vertical").checked,neg=$("negative").checked,px=+$("px").value*3;
  const items=[...state.line],n=Math.min(Math.max(1,Math.floor(2650/px)),items.length);
  const rows=Math.ceil(items.length/n);
  const w=(vertical?rows:n)*px,h=(vertical?n:rows)*px;
  if(w*h>20_000_000||w>8192||h>8192)throw Error("字数か表示サイズを小さくして保存してください。");
  const image=canvas(w+px,h+px),ctx=context(image);
  ctx.fillStyle=neg?"#121819":"white";ctx.fillRect(0,0,image.width,image.height);
  ctx.fillStyle=neg?"white":"black";
  for(const [i,c] of items.entries()){
    const band=Math.floor(i/n),x=vertical?rows-1-band:i%n,y=vertical?i%n:band;
    ctx.setTransform(px/1000,0,0,px/1000,(x+.5)*px,(y+.5)*px);
    ctx.fill(draft(c).end);
  }
  toPNG(image,"ink-lab-"+mode+".png");
}
function bind(){
  for(const [i,c] of [...engine.book.ref].entries())$("tile").append(new Option(c,i));
  $("tile").value="4";
  for(const k of ["mincho","gothic"])on(k,"click",()=>{
    if(mode===k)return;
    begin(k);message(styleName(k)+"の原稿に切り替えました。指示は書体ごとに残ります。");
  });
  for(const k of ["ink","diff","nodes"])on(k,"click",()=>{
    artView=k;paintArt();if(k==="nodes")$("art").focus({preventScroll:true});
  });
  on("undo","click",()=>undo(0));on("redo","click",()=>undo(1));
  on("profile","change",()=>{
    remember();leaveExample();state.profile=$("profile").value;
    state.enabled=reference(state).map(v=>state.profile!=="none"&&useful(v));state.mix=100;
    refresh(true);message(state.hints.length||state.locals.length?"手本を変更しました。太さや点の指示は残ります。":"手本を変更しました。太さや点への追加指示はありません。");
  });
  on("four","click",()=>activateRefs(i=>"一三日機".includes(engine.book.ref[i])));
  on("all","click",()=>activateRefs(()=>true));on("clear","click",()=>activateRefs(()=>false));
  on("importSheet","click",()=>$("sheet").click());
  on("template","click",()=>toPNG(sheet(),"ink-lab-4x4.png"));
  on("sheet","change",async()=>{const f=$("sheet").files[0];$("sheet").value="";await useSheet(f)});
  on("tile","change",loadTile);on("revert","click",loadTile);
  on("sizeInk","input",()=>$("pt").value=$("sizeInk").value);
  on("blank","click",()=>{const ctx=context($("sketch"));ctx.fillStyle="white";ctx.fillRect(0,0,384,384)});
  on("sketch","pointerdown",e=>inkLine(e,true));on("sketch","pointermove",e=>inkLine(e));
  for(const t of ["pointerup","pointercancel","lostpointercapture"])on("sketch",t,()=>drawInk=null);
  on("useTile","click",applyTile);
  on("scope","change",()=>{remember();state.scope=$("scope").value;refresh()});
  for(const k of ["mix","left","topBar"]){
    on(k,"input",()=>{
      if(batch!==k){remember();batch=k}
      const v=+$(k).value;
      if(k==="mix")state.mix=v;
      else{
        const a=k==="left"?0:1,side=readMeasured("口",a);
        putHint("口",side[1],a,v,side[0]);
      }
      refresh();
    });
    for(const t of ["change","blur","pointerup"])on(k,t,()=>batch=null);
  }
  on("reset","click",()=>{remember();state.hints=[];state.locals=[];refresh();message("手本は残し、太さと点の指示を消しました。")});
  on("showKuchi","click",()=>focusOn("口"));
  for(const k of ["two","eight"])on(k,"click",()=>{
    remember();state.hints=measures(k);refresh();message("UD 太字の「口」を測った値で共有の指示を置き換えました。手本と個別の直しは残ります。");
  });
  on("go","click",()=>focusOn($("focus").value.trim()));
  on("focus","keydown",e=>{if(e.key==="Enter"&&!e.isComposing)focusOn(e.target.value.trim())});
  on("prior","click",()=>rotatePoint(-1));on("next","click",()=>rotatePoint(1));
  on("local","change",paintArt);on("grid","change",paintArt);
  on("art","pointerdown",pointerStart);on("art","pointermove",pointerMove);
  for(const key of ["pointerup","pointercancel","lostpointercapture"])on("art",key,pointerEnd);
  on("art","keydown",keyEdit);
  on("alphabet","toggle",()=>{if(state)listChars()});
  on("compose","click",lineFromBox);
  on("line","keydown",e=>{if(e.key==="Enter"&&!e.isComposing)lineFromBox()});
  on("add","click",()=>{$("line").value+=chosen();lineFromBox()});
  for(const [t,str] of [
    ["線を比べる","口杜松桜樺石語申州我長手青"],
    ["文で見る","春の山と夕の海。青い空に雲がある。"],
    ["復元した字","我身長州申手弱卵余平歪臺哥"],
    ["かな","あきのそらにふるあめカタカナ"]
  ])$("quick").append(button(t,()=>exampleText(str)));
  for(const id of ["px","negative","vertical","both"])on(id,"input",proofSoon);
  for(const k of ["curves","restore"])on(k,"click",()=>{penFile=k;$("file").click()});
  on("file","change",async()=>{
    const f=$("file").files[0];$("file").value="";await importFile(f,penFile);
  });
  on("save","click",saveAll);on("png","click",printSample);
  on("svg","click",()=>download(cpName(chosen())+".svg",pairSVG(draft(chosen()).made),"image/svg+xml"));
  $("sources").textContent=Object.entries(engine.credits).map(([k,v])=>k+"\n"+v).join("\n\n");
}
const designReady=DesignEngine.open().then(result=>{
  engine=result;bind();installReview();const url=new URLSearchParams(location.search);
  begin(url.get("style")==="gothic"?"gothic":"mincho");
  const c=url.get("char");
  if(c&&lookup(state,c))focusOn(c);
  if(url.has("review")&&engine.review){
    if(["64","128"].includes(url.get("mark")))$("checkColor").value=url.get("mark");
    reviewOpen();
  }
  $("bench").setAttribute("aria-busy","false");
  message("「口」の縦画を32、横画を18太くする指示を試しています。手本は未指定です。");
  return engine;
}).catch(explainError);
