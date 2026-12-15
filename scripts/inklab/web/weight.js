"use strict";
(()=>{
const $=id=>document.getElementById(id),all=key=>Array.from(document.querySelectorAll(key));
const profiles=JSON.parse($("weight-data").textContent);
const url=new URLSearchParams(location.search);
const names={mincho:"明朝",gothic:"ゴシック","ud-mincho":"UD 明朝","ud-gothic":"UD ゴシック",klee:"楷書風"};
const sets=["森の木々と小径　春の朝、光と雪。","雪の中を歩く　東の山の月","春夏秋冬　朝の光と雨の音","白い雲のかたち　あいうえお","明朝活字と印刷　漢字と仮名","杜林森　木村松　雪雲響鬱","わをん　つれゆく　うつろい"];
const states={};
let book,key,edits,font,name,letter="森",selected=-1,mode="diff",active="current",drag=null;
let nextFont=0,serial=0,rebuild=0,fromText=0,busy=true,pointList=[],history=[],redo=[],generation=0;
const ns="http://www.w3.org/2000/svg";
const isKana=c=>/^[ぁ-ゖァ-ヺーゝゞヽヾ]$/u.test(c);
const pressed=(node,yes)=>node.setAttribute("aria-pressed",String(yes));
function status(t,bad=false){
  $("status").textContent=String(t);
  $("status").classList.toggle("bad",bad);
}
const note=()=>status(synopsis());
function synopsis(){
  const n=Object.keys(edits).length;
  return book.title+"　"+[...book.order].length+"字　／　"+(n?n+"字を手で調整済み。保存は ZIP で。":"太さと隙間の2軸。手元で動きます。");
}
function lock(x){
  busy=x;$("bench").setAttribute("aria-busy",String(x));
  $("bench").inert=$("print").inert=x;
  $("open").disabled=$("download").disabled=x;
}
function add(tag,props,parent){
  const node=document.createElementNS(ns,tag);
  for(const [k,v] of Object.entries(props))node.setAttribute(k,v);
  parent.appendChild(node);
  return node;
}
function save(target,blob){
  const u=URL.createObjectURL(blob),a=document.createElement("a");
  a.href=u;a.download=target;document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(u),30000);
}
function cp(c){return "U+"+c.codePointAt(0).toString(16).toUpperCase().padStart(4,"0")}
const ratio=()=>Number($("weight").value)/Math.abs(book.end-400);
const guard=()=>Number($("gaps").value);
const level=()=>Math.round(400+(book.end-400)*ratio());
const raw=()=>book.data[letter];
const endpoint=()=>Number($("weight").max);
function coordinates(row,what="current",t=ratio(),g=guard()){
  if(what==="initial")return row.a;
  if(what==="body")return row.a.map((x,i)=>x+row.g[i]);
  const edit=edits[letter]||{};
  return row.a.map((x,i)=>x+t*(row.b[i]+row.c[i]*(1-g/100)+(edit[i]||0)));
}
function outline(row,what="current",t=ratio(),g=guard()){
  if(what==="comparison")return row.comparison;
  const x=coordinates(row,what,t,g);
  let i=0,d="";
  for(const k of row.ops){
    d+=k;
    for(let j=0;j<(k==="Z"?0:k==="C"?3:1);j++){
      if(j)d+=" ";
      d+=Math.round(x[i++]*1000)/1000+" "+Math.round(x[i++]*1000)/1000;
    }
  }
  return d;
}
function currentSVG(){
  return '<svg xmlns="'+ns+'" viewBox="0 0 1000 1000"><path d="'+outline(raw())+'"/></svg>\n';
}
function controls(row){
  const points=[];
  let i=0,last=0,first=0;
  for(const k of row.ops){
    if(k==="Z"){
      if(row.a[last]===row.a[first]&&row.a[last+1]===row.a[first+1]){
        points[last/2].mate=first;points[first/2].mate=last;
      }
      continue;
    }
    if(k==="M")first=i;
    const end=i+(k==="C"?4:0);
    if(k==="C"){
      points.push({i,owner:last},{i:i+2,owner:end});i+=4;
    }
    points.push({i,owner:null});last=i;i+=2;
  }
  return points;
}
function group(index){
  if(index<0)return [];
  const node=pointList[index/2];
  const ids=[index];
  if(node.mate!=null)ids.push(node.mate);
  if($("handles").checked&&node.owner===null){
    for(const item of pointList)if(ids.includes(item.owner))ids.push(item.i);
  }
  return ids;
}
function knots(v){
  const root=$("nodes");
  root.replaceChildren();
  const f=document.createDocumentFragment();
  const mark=group(selected);
  for(const p of pointList){
    if(p.owner==null)continue;
    add("line",{x1:v[p.i],y1:v[p.i+1],x2:v[p.owner],y2:v[p.owner+1],stroke:"#61777c","stroke-width":2.1},f);
  }
  for(const p of pointList){
    const color=mark.includes(p.i)?"#b84218":p.owner==null?"#006456":"#aa7620";
    add("circle",{cx:v[p.i],cy:v[p.i+1],r:mark.includes(p.i)?12:p.owner==null?7:6,
      fill:mark.includes(p.i)?color:"#fff","stroke-width":3.4,stroke:color},f);
  }
  root.append(f);
  $("clear").disabled=selected<0;
  $("picked").textContent=selected<0?"点を選び、ドラッグか矢印キーで調整。Shift と矢印で10単位。角括弧 [ ] で前後の点へ。":
    (pointList[selected/2].owner===null?"節点":"制御点")+" "+(selected/2+1)+"　横 "+Math.round(v[selected])+"　縦 "+Math.round(v[selected+1]);
}
function render(){
  const row=raw(),base=$("base"),ink=$("current");
  const view=mode==="answer"?"comparison":"initial",single=active!=="current";
  const over=!single&&(mode==="answer"||mode==="diff");
  const ref=mode==="answer";
  $("canvas").classList.toggle("edit",mode==="edit");
  $("grid").style.display=$("showGrid").checked?"":"none";
  base.setAttribute("d",over?outline(row,view):"");base.setAttribute("fill","#e07248");
  ink.setAttribute("d",outline(row,active));ink.setAttribute("fill",over?"#249a91":mode==="edit"?"#d5ebe5":"#152527");
  if(mode==="edit")knots(coordinates(row));else $("nodes").replaceChildren();
  $("refine").hidden=mode!=="edit";
  $("legend").textContent=single?
    ({initial:"標準の輪郭。学習前の線を示します。",body:"縦・横の太りと移動、伸縮だけを当て、辺の向きを保った対照案です。",comparison:"別に作られた実物の輪郭。推定したフォントには入りません。"})[active]:
    over?("濃い部分は重なり、青緑は今の案。朱は"+(ref?"実物だけにある線。":"標準だけにある線。")):
    mode==="edit"?"緑は節点、黄は制御点。推定側の端を調整します。標準の位置は変わりません。":"現在の推定と手直しを合わせた字形です。";
  for(const b of all("[data-mode]"))pressed(b,!single&&b.dataset.mode===mode);
  for(const b of all("[data-stage]"))pressed(b,b.dataset.stage===active);
  $("reset").disabled=!edits[letter];
  $("undo").disabled=!history.length;$("redo").disabled=!redo.length;
}
function stages(){
  const name={initial:"標準",body:"縦横だけ",current:"今の案",comparison:"実物"};
  const root=$("stages");
  root.replaceChildren();
  for(const key of Object.keys(name)){
    const button=document.createElement("button");
    button.dataset.stage=key;
    const svg=add("svg",{viewBox:"-30 -30 1060 1060","aria-hidden":true},button);
    add("path",{d:outline(raw(),key),fill:"#1b2928"},svg);
    button.append(document.createTextNode(name[key]));
    button.onclick=()=>{active=key;mode="ink";selected=-1;render()};
    root.append(button);
  }
}
function activeText(){
  const t=$("specimen"),box=$("proof");
  const input=$("text").value;
  const missing=[...new Set([...input].filter(c=>!book.order.includes(c)&&!c.match(/\s/)))];
  $("missing").textContent=missing.length?"未収録の文字を空きにしました　"+missing.join(" "):"組み見本には今の可変フォントを使用。文中の文字を押すと一字を開けます。";
  $("missing").classList.toggle("caution",missing.length>0);
  t.replaceChildren();
  for(const c of input){
    const valid=book.order.includes(c);
    if(!valid){t.append(document.createTextNode(c===" "?" ":"　"));continue}
    const s=document.createElement("span");s.textContent=c;s.dataset.letter=c;
    s.onclick=()=>show(c);t.append(s);
  }
  t.style.fontFamily='"'+name+'",serif';
  t.style.fontSize=$("pt").value+"px";
  $("px").textContent=$("pt").value+" px";
  t.style.fontVariationSettings='"wght" '+level()+', "CNTR" '+guard();
  box.classList.toggle("tate",$("tate").checked);box.classList.toggle("night",$("night").checked);
}
function measure(){
  $("amount").textContent=level();$("gapout").textContent=guard();
  const near=ratio()===0;
  $("explain").textContent=near?"標準の位置では隙間の調整は働きません。":"残ると予測した隙間を守ります。値を下げると、閉じそうな所だけをさらに詰めます。";
  const v=coordinates(raw()),a=raw().a;
  const delta=v.map((n,i)=>Math.abs(n-a[i]));
  const open=coordinates(raw(),"current",1,100),close=coordinates(raw(),"current",1,0);
  const change=Math.max(...open.map((x,i)=>Math.abs(x-close[i])));
  $("difference").textContent="標準からの最大変位 "+Math.max(...delta).toFixed(1)+"　／　隙間の軸だけで最大 "+change+"（太さ "+book.end+"、全角1,000単位）";
  stages();render();activeText();
}
function show(c){
  if(!book.order.includes(c)||[...c].length!==1){status("この見本には「"+c+"」がありません。文字一覧から選んでください。",true);return}
  letter=c;selected=-1;pointList=controls(raw());
  $("letter").value=c;$("mark").textContent=c;$("code").textContent=cp(c);
  const flag=book.seen.includes(c),held=book.held.includes(c);
  $("category").textContent=(isKana(c)?"かな":"漢字など")+"　／　"+(flag?"太さを測った手本の一字":held?"字も書体も学習から外した条件":"手本以外の一字");
  const rule=book.settings[isKana(c)?"kana":"kanji"];
  $("reference").textContent=rule.letters;
  $("vertical").textContent=(rule.width[0]/.128).toFixed(1);
  $("horizontal").textContent=(rule.width[1]/.128).toFixed(1);
  for(const b of all("#choices button")){
    const yes=b.textContent===c;pressed(b,yes);
    if(yes){
      const z=$("choices"),top=b.getBoundingClientRect().top-z.getBoundingClientRect().top;
      if(top<0||top+b.offsetHeight>z.clientHeight)z.scrollTop+=top-z.clientHeight/2+b.offsetHeight/2;
    }
  }
  measure();note();
}

function stage(k){
  active="current";mode=k;
  if(mode==="edit")$("weight").value=endpoint();
  selected=-1;measure();
}
async function remake(attach=true){
  const current=++generation;
  const built=WeightFont.build(book,edits);
  const tag="WeightProof"+(++nextFont);
  const face=new FontFace(tag,built.bytes,{weight:"1 1000"});
  await face.load();
  if(current!==generation)return;
  if(font)document.fonts.delete(font);
  document.fonts.add(face);font=face;name=tag;
  if(attach){activeText();note()}
}
function flush(){
  clearTimeout(rebuild);generation++;
  rebuild=setTimeout(()=>remake().catch(e=>status(e,true)),70);
}
function assignDraft(c,values){
  const map=Object.fromEntries(Object.entries(values).filter(([_,x])=>x!==0));
  if(Object.keys(map).length)edits[c]=map;else delete edits[c];
}
function changed(before){
  const after={...edits[letter]};
  const keys=new Set([...Object.keys(before),...Object.keys(after)]);
  if(![...keys].some(k=>(before[k]||0)!==(after[k]||0))){render();return}
  history.push({letter,before,after});
  if(history.length>140)history.shift();
  redo.length=0;measure();flush();
}
function step(back){
  const stack=back?history:redo;
  if(!stack.length)return;
  const edit=stack.pop();
  (back?redo:history).push(edit);
  assignDraft(edit.letter,back?edit.before:edit.after);
  active="current";show(edit.letter);flush();
}
function move(before,ids,x,y){
  const m={...before};
  for(const i of ids){
    for(const j of [0,1])m[i+j]=Math.max(-240,Math.min(240,(before[i+j]||0)+(j===0?x:y)));
  }
  assignDraft(letter,m);
}
function cursor(e){
  return new DOMPoint(e.clientX,e.clientY).matrixTransform($("canvas").getScreenCTM().inverse());
}
function begin(e){
  if(busy||mode!=="edit"||active!=="current"||e.button!==0||drag)return;
  const a=$("canvas"),pos=cursor(e),v=coordinates(raw());
  let best=(e.pointerType==="touch"?21:14)/a.getScreenCTM().a;
  selected=-1;
  for(const {i} of pointList){
    const r=Math.hypot(v[i]-pos.x,v[i+1]-pos.y);
    if(r<best){best=r;selected=i}
  }
  e.preventDefault();a.focus({preventScroll:true});
  if(selected>=0){
    drag={id:e.pointerId,ids:group(selected),pos,before:{...edits[letter]}};
    a.setPointerCapture(e.pointerId);a.classList.add("drag");
  }
  render();
}
function motion(e){
  if(!drag||drag.id!==e.pointerId)return;
  const p=cursor(e);
  move(drag.before,drag.ids,Math.round(p.x-drag.pos.x),Math.round(p.y-drag.pos.y));
  render();
}
function finish(e){
  if(!drag||drag.id!==e.pointerId)return;
  const d=drag;drag=null;
  $("canvas").classList.remove("drag");
  if(e.type==="pointercancel")assignDraft(letter,d.before);
  changed(d.before);
}
function keypress(e){
  if(e.target.matches("input,select,textarea")||busy||drag)return;
  if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==="z"){
    e.preventDefault();step(!e.shiftKey);return;
  }
  if(mode!=="edit"||e.target!==$("canvas"))return;
  if(e.key==="Escape"){selected=-1;render();return}
  if(e.key==="["||e.key==="]"){
    e.preventDefault();
    const n=pointList.length;
    selected=selected<0?0:((selected/2+(e.key==="]"?1:-1)+n)%n)*2;
    render();return;
  }
  const m={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key];
  if(!m||selected<0)return;
  e.preventDefault();
  const before={...edits[letter]},size=e.shiftKey?10:1;
  move(before,group(selected),m[0]*size,m[1]*size);changed(before);
}
function fix(){
  if(selected<0)return;
  const before={...edits[letter]},after={...before};
  for(const i of group(selected)){delete after[i];delete after[i+1]}
  assignDraft(letter,after);changed(before);
}
function record(){
  return {format:"ink-lab-weight/1",stamp:profiles[key].id,key,letter,edits,
    weight:level(),gaps:guard(),text:$("text").value,pt:Number($("pt").value),tate:$("tate").checked,night:$("night").checked};
}
function exportFile(){
  if(busy||drag)return;
  try{
    const v=WeightFont.build(book,edits);
    const files={...book.credits};
    files["InkLabWeight"+v.id+".otf"]=v.bytes;
    files["edit.json"]=JSON.stringify(record(),null,2)+"\n";
    files[cp(letter)+".svg"]=currentSVG();
    files["README.txt"]="作字実験室　太さを作る\n"+book.title+"　"+[...book.order].length+"字\n\n"+
      "標準は wght 400、推定した端は "+book.end+" です。CNTR 100 は隙間を保護、0 は一部の合流を許します。\n"+
      "保存した SVG は wght "+level()+"、CNTR "+guard()+" の「"+letter+"」です。\n"+
      "編集を再開するには同じ版の weight.html で edit.json を開いてください。\n"+
      "元の書体と手本　"+book.family.join("、")+"\n"+book.notice+"\n利用条件は Sources フォルダにあります。\n";
    save("InkLabWeight-"+v.id+".zip",formZip(files));
    status("可変フォント・編集記録・SVG・出典を一式にしました。");
  }catch(e){status(e,true)}
}
function validate(doc,val){
  function check(x){if(!x)throw Error("編集記録の条件か座標に誤りがあります。")}
  function object(x){return x!==null&&typeof x==="object"&&!Array.isArray(x)}
  check(val.format==="ink-lab-weight/1"&&doc.profile===val.key&&profiles[val.key].id===val.stamp);
  check(typeof val.letter==="string"&&[...val.letter].length===1&&Object.hasOwn(doc.data,val.letter));
  check(typeof val.text==="string"&&val.text.length<=240);
  check(Number.isInteger(val.weight)&&(val.weight-400)*(val.weight-doc.end)<=0);
  check(Number.isInteger(val.gaps)&&val.gaps>=0&&val.gaps<=100);
  check(Number.isInteger(val.pt)&&val.pt>=12&&val.pt<=144&&typeof val.night==="boolean"&&typeof val.tate==="boolean");
  check(object(val.edits));
  const out={};
  for(const [c,values] of Object.entries(val.edits)){
    check(Object.hasOwn(doc.data,c)&&object(values));
    const row=doc.data[c],ed={};
    for(const [i,x] of Object.entries(values)){
      check(Number.isInteger(+i)&&String(+i)===i&&+i>=0&&+i<row.a.length&&Number.isInteger(x)&&Math.abs(x)<=240);
      if(x)ed[i]=x;
    }
    for(const p of controls(row)){
      if(p.mate!=null){
        for(const j of [0,1])check((ed[p.i+j]||0)===(ed[p.mate+j]||0));
      }
    }
    if(Object.keys(ed).length)out[c]=ed;
  }
  return out;
}
function buildShelf(){
  const choices=$("choices");choices.replaceChildren();
  const first="森木林杜雪書響鬱雨雲東風重細余白印刷日朝あきおそねはれわアネヨ";
  for(const c of new Set(first+book.order)){
    if(!book.order.includes(c))continue;
    const b=document.createElement("button");
    b.textContent=c;b.onclick=()=>show(c);
    choices.append(b);
  }
  const fine=book.end<400;
  $("weight").max=Math.abs(book.end-400);$("weight").min=0;$("weight").step=1;
  $("to").textContent=fine?"細く":"太く";
  $("count").textContent=profiles[key].n+"字";
  $("profile").value=key;
  for(const b of all("#faces button"))pressed(b,b.dataset.profile===key);
  $("unit").textContent="実物 "+book.end;
  $("about").textContent=book.family.join(" → ")+"。漢字とかなで別々に手本を取り、標準の輪郭の点を動かしています。縦画と横画の数値は印面の差から推定した片側の幅です。個々の線の実測値とは異なります。";
  $("details").textContent=book.notice+"\n\n"+JSON.stringify(book.names,null,2)+"\n\n"+Object.values(book.credits).join("\n\n");
}
async function use(k,preset=null){
  if(!Object.hasOwn(profiles,k))throw Error("見本の種類が異なります。");
  const rev=++serial;
  lock(true);
  status("曲線を読み込んでいます…");
  try{
    const data=await WeightFont.decode(profiles[k]);
    if(rev!==serial)return;
    const loaded=preset?validate(data,preset):null;
    if(key)states[key]={edits,history,redo};
    const existing=states[k];
    clearTimeout(rebuild);generation++;
    book=data;key=k;drag=null;
    if(loaded){
      edits=loaded;history=[];redo=[];
      $("text").value=preset.text;$("pt").value=preset.pt;
      $("night").checked=preset.night;$("tate").checked=preset.tate;
    }else{
      edits=existing?.edits||{};history=existing?.history||[];redo=existing?.redo||[];
    }
    if(rev===1&&url.has("text"))$("text").value=url.get("text").slice(0,240);
    buildShelf();
    $("weight").value=preset?Math.abs(preset.weight-400):endpoint();
    $("gaps").value=preset?preset.gaps:100;
    await remake(false);
    if(rev!==serial)return;
    mode="diff";active="current";
    const c=preset?preset.letter:rev===1?url.get("char"):letter;
    show(c&&Object.hasOwn(book.data,c)?c:"森");
  }finally{
    if(rev===serial){lock(false);$("profile").value=key||k}
  }
}
async function load(){
  const file=$("file").files[0];$("file").value="";
  if(!file||busy)return;
  try{
    if(file.size>7500000)throw Error();
    const data=JSON.parse(await file.text());
    if(!Object.hasOwn(profiles,data.key)||data.format!=="ink-lab-weight/1")throw Error();
    await use(data.key,data);
  }catch(e){status("読み込めませんでした。この版の edit.json を選んでください。",true)}
}
function attach(){
  for(const k of Object.keys(profiles)){
    const entry=profiles[k],suffix=k==="klee"?" 中太":k.startsWith("fine-")?"":" 太字";
    $("profile").add(new Option(entry.title+suffix,k));
  }
  function select(k){if(!busy)use(k).catch(e=>status(e,true))}
  $("profile").onchange=e=>select(e.target.value);
  for(const [k,title] of Object.entries(names)){
    const b=document.createElement("button");b.textContent=title;
    b.dataset.profile=k;b.onclick=()=>select(k);$("faces").appendChild(b);
  }
  for(const b of all("[data-mode]"))b.onclick=()=>stage(b.dataset.mode);
  for(const b of all("[data-ratio]"))b.onclick=()=>{$("weight").value=endpoint()*Number(b.dataset.ratio);stage("diff")};
  for(const b of all("[data-guard]"))b.onclick=()=>{active="current";$("gaps").value=b.dataset.guard;measure()};
  for(const id of ["weight","gaps"])$(id).oninput=()=>{
    active="current";if(mode==="edit"&&ratio()<1){mode="ink";selected=-1}measure();
  };
  $("showGrid").onchange=$("handles").onchange=render;
  $("choose").onclick=()=>show($("letter").value.trim());
  $("letter").onkeydown=e=>{if(!e.isComposing&&e.key==="Enter")$("choose").click()};
  for(const [id,step] of [["prev",-1],["next",1]])$(id).onclick=()=>{
    const letters=all("#choices button").map(b=>b.textContent);
    show(letters[(letters.indexOf(letter)+step+letters.length)%letters.length]);
  };
  for(const id of ["night","pt","text","tate"])$(id).oninput=activeText;
  $("examples").onclick=()=>{$("text").value=sets[++fromText%sets.length];activeText()};
  const canvas=$("canvas");
  canvas.onpointerdown=begin;canvas.onpointermove=motion;
  canvas.onpointerup=canvas.onpointercancel=canvas.onlostpointercapture=finish;
  document.addEventListener("keydown",keypress);
  $("undo").onclick=()=>step(true);$("redo").onclick=()=>step(false);
  $("clear").onclick=fix;
  $("reset").onclick=()=>{const before={...edits[letter]};delete edits[letter];changed(before)};
  $("saveSVG").onclick=()=>save("InkLabWeight-"+cp(letter)+".svg",new Blob([currentSVG()],{type:"image/svg+xml"}));
  $("open").onclick=()=>$("file").click();$("file").onchange=load;
  $("download").onclick=exportFile;
  use(Object.hasOwn(profiles,url.get("profile"))?url.get("profile"):"mincho").catch(e=>status(e,true));
}
attach();
})();
