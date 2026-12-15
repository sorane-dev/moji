
const el=id=>document.getElementById(id);
const tag=(name,text)=>{const n=document.createElement(name);if(text!==undefined)n.textContent=text;return n};
const icon=(name,attrs={})=>{
  const n=document.createElementNS("http://www.w3.org/2000/svg",name);
  for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);
  return n;
};
const active=(btn,b)=>btn.setAttribute("aria-pressed",String(b));
const fillGroup=(id,key,value)=>{for(const t of el(id).querySelectorAll("button"))active(t,t.dataset[key]===String(value))};
const show=(id,v)=>{el(id).textContent=v};
const chooseBy=(id,key,fn)=>el(id).addEventListener("click",e=>{
  const b=e.target.closest("button");if(b&&b.dataset[key]!=null)run(()=>fn(b.dataset[key]));
});
const group=(cls,...items)=>{const d=tag("div");d.className=cls;d.append(...items);return d};
function action(label,doIt,style){
  const n=tag("button",label);
  if(style)n.className=style;
  n.onclick=()=>run(doIt);return n;
}
function options(items,selected,change,id){
  const n=tag("select");
  for(const [k,v] of items)n.add(new Option(v,k));
  n.id=id;n.value=selected;n.onchange=()=>run(()=>change(n.value));return n;
}
function download(file,content,type="application/octet-stream"){
  const a=tag("a");
  a.download=file;
  a.href=URL.createObjectURL(content instanceof Blob?content:new Blob([content],{type}));
  document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(a.href),18000);
}
function message(text,problem=false){
  el("notice").classList.toggle("problem",problem);show("notice",text);
}
function complain(e){
  const msg=e instanceof Error?e.message:String(e);
  if(el("handModal").open)show("handMessage",msg);
  else if(el("fileModal").open)show("exportInfo",msg);
  else message(msg,true);
}
function run(fn){
  try{
    const v=fn();
    if(v&&typeof v.then==="function")return v.catch(complain);
    return v;
  }catch(e){complain(e)}
}
const labels=["BIZ UD ゴシック 太字","BIZ UD ゴシック","BIZ UD 明朝 太字","BIZ UD 明朝"];
let studio,edition,baseEdition,reference,planState,mode="form",scope="all",letter="さ",section="h",
  direction="row",contact=0,knot=0,version=0,renderTicket=0,peek=null,drag=null,printed=null;
const rollback=[],forward=[];
const firstState=()=>({profile:2,set:"both",custom:null,config:defaults(),imported:null});
const currentSet=state=>state.custom??studio.preset(state.profile,packed.samples[state.set]);
const isBody=c=>packed.kana.includes(c)||packed.extra.includes(c);
const applicable=c=>packed.kana.includes(c)||"ゐゑヰヱ".includes(c);
const focusState=()=>planState.config;
const localPlan=()=>focusState().pinned[letter]??focusState();
const shown=()=>edition.get(letter);
const freeze=row=>{const cfg=focusState();cfg.manual[letter]=row.k;cfg.locks[letter]=freezeRow(row)};
function getStyle(cfg){
  return {design:cfg.design.slice(),guard:cfg.guard,white:cfg.white,adjust:cfg.adjust,amount:cfg.amount,kind:cfg.kind};
}
function usePlan(){
  const cfg=focusState();
  if(scope==="all")return cfg;
  if(!cfg.pinned[letter])cfg.pinned[letter]=getStyle(cfg);
  return cfg.pinned[letter];
}
function context(){
  return {state:planState,letter,section,contact,scope,mode,line:el("line").value};
}
function historyButtons(){
  el("undo").disabled=!rollback.length;el("redo").disabled=!forward.length;
}
function keep(save){
  rollback.push(save);if(rollback.length>48)rollback.shift();forward.length=0;historyButtons();
}
function install(state,refresh=false){
  const samples=refresh?currentSet(state):reference.samples;
  const hand=refresh?prepareHand(packed,studio,samples):reference.hand;
  const page=generatePage(packed,studio,hand,state.config,state.imported);
  let row=page.get(letter);
  if(!row){letter="さ";section="h";row=page.get(letter)}
  if(refresh){
    reference={samples,hand};
    baseEdition=generatePage(packed,studio,hand,defaults());
  }
  edition=page;planState=state;version++;printed=null;
  if(!applicable(letter)&&mode!=="form")mode="form";
  if(!isBody(letter))scope="all";
  if(contact>=(row.tips?.length??0))contact=0;
  if(knot>=row.x.length/6)knot=0;
}
// Preserve large imported sheets and masks by reference. Only editable
// curve instructions are deep-copied on each undoable operation.
function revisePage(fn,msg="",refresh=false,commit=true){
  const old=context();
  planState={...planState,config:structuredClone(planState.config)};
  try{fn(planState,planState.config);install(planState,refresh)}
  catch(e){planState=old.state;letter=old.letter;throw e}
  if(commit)keep(old);
  render(refresh);
  if(msg)message(msg);
}
function restore(a,b){
  if(!a.length)return;
  b.push(context());
  const row=a.pop();
  ({letter,section,contact,scope,mode}=row);
  el("line").value=row.line;
  install(row.state,true);render(true);historyButtons();
  message(a===rollback?"前の状態に戻しました。":"変更をやり直しました。");
}
function switchTo(c,scroll=false){
  if(!c||typeof c!=="string"||c===" "||c==="　"||!edition.get(c)){
    el("focus").value=letter;throw Error("その文字は原稿にありません。漢字は「漢字を加える」から取り込めます。");
  }
  const next=edition.get(c);
  letter=c;contact=knot=0;
  if(!applicable(c)||next.locked)mode=next.locked?"edit":"form";
  if(!isBody(c))scope="all";
  section=groupFor(c);
  render(false);
  if(scroll&&el("stage").getBoundingClientRect().top<0)el("desk").scrollIntoView({block:"start"});
}
function groupFor(c){
  if(edition.other.has(c))return "han";
  const u=c.codePointAt(0);
  return u>=0x3041&&u<=0x3096?"h":u>=0x30a1&&u<=0x30fa?"k":"plus";
}
function lettersIn(group){
  if(group==="han")return Array.from(edition.other.keys());
  return Array.from(packed.font.cmap).filter(c=>groupFor(c)===group&&!"　\u3099\u309a".includes(c));
}
function stepLetter(sign){
  const list=lettersIn(groupFor(letter));
  switchTo(list[(list.indexOf(letter)+list.length+sign)%list.length]);
}
function glyph(row,box="0 0 128 128"){
  const svg=icon("svg",{viewBox:box,"aria-hidden":"true"});
  svg.append(icon("path",{d:cubicD(row),fill:"currentColor"}));
  return svg;
}
function sampleCanvas(alpha,accent=false){
  const canvas=tag("canvas");canvas.width=canvas.height=128;
  const ctx=canvas.getContext("2d"),pixels=ctx.createImageData(128,128);
  for(let i=0;i<alpha.length;i++){
    pixels.data.set(accent?[188,72,37,alpha[i]]:[25,42,44,alpha[i]],i*4);
  }
  ctx.putImageData(pixels,0,0);return canvas;
}
function paintMask(container,samples,fn,pick=""){
  const list=[];
  for(const [c,a] of Object.entries(samples)){
    const b=action("",()=>fn(c));
    b.setAttribute("aria-label",c+" の手本");b.title=c;b.append(sampleCanvas(a));
    if(pick)active(b,c===pick);
    list.push(b);
  }
  el(container).replaceChildren(...list);
}


function readout(row){
  if(!row.r.length)return;
  try{
    const {traits,ink}=shapeMask(studio.ops,row);
    const v=studio.ops.study(0,ink.map(x=>clampValue(nearest(x*255),0,255)));
    const [a,h,white]=v.slice(-3),bad=row.b!=null&&(row.b!==a||row.holes!==h);
    const pc=x=>(100*x).toFixed(1)+"%";
    show("mass",pc(Math.exp(traits[0])));
    show("center",traits.slice(1,3).map(x=>x*100).reduce((s,x)=>s+(s?" / ":"")+x.toFixed(1),""));
    show("area",h+"穴 "+pc(white/16384));
    show("used",row.tips?row.used.length+" / "+row.tips.length:"—");
    const flag=bad?"128角で接触・途切れを確認":row.clipped?"調整幅を制限":row.mark?.stage?"濁点の位置を再調整":"";
    show("stageFlag",flag);el("stageFlag").hidden=!flag;
  }catch{
    for(const id of ["mass","center","area","used"])show(id,"—");
    show("stageFlag","印面を確認してください");el("stageFlag").hidden=false;
  }
}
function updateStage(row=shown()){
  const cfg=focusState(),locked=!!cfg.locks[letter],hasHand=reference.samples[letter];
  el("focus").value=letter;show("unicode",codeName(letter));show("lock",locked?"固定を解く":"形を固定");
  el("lock").disabled=!isBody(letter);
  show("stateBadge",locked?"固定中":row.imported?"漢字":cfg.pinned[letter]?"個別設定":
    cfg.manual[letter]!=null?"別形を指定":row.derived?"派生":"");
  el("ink").setAttribute("d",cubicD(row));
  const outline=el("skeleton").checked||mode==="edit";
  el("ink").setAttribute("fill",outline?"#dce9e5":"#182527");
  el("ink").setAttribute("stroke",outline?"#174e48":"none");
  el("ink").setAttribute("stroke-width",.32);
  el("gridLines").style.display=el("grid").checked?"":"none";
  el("sample").disabled=!hasHand;
  el("sampleImage").style.display=hasHand&&el("sample").checked?"":"none";
  if(hasHand&&el("sample").checked)el("sampleImage").setAttribute("href",sampleCanvas(hasHand,true).toDataURL());
  el("sampleImage").removeAttribute("hidden");
  const before=el("prior").checked&&!row.imported?(mode==="tip"&&row.original?row.original:baseEdition.get(letter)):null;
  el("ghost").setAttribute("d",cubicD(before));
  el("ink").setAttribute("opacity",before||hasHand&&el("sample").checked?".80":"1");
  el("editLayer").replaceChildren();el("accentLayer").replaceChildren();
  el("stage").classList.toggle("editable",mode==="edit"||mode==="tip");
  if(mode==="tip")tipOverlay(row);
  if(mode==="edit")handleOverlay(row);
  readout(row);
}
function render(reset=false){
  if(reset){
    fillGroup("profiles","profile",planState.custom?-1:planState.profile);
    show("handName",planState.custom?"自分の手本":labels[planState.profile]);
    el("set").value=planState.custom?"own":planState.set;
    show("count",Object.keys(reference.samples).length+"字");
    paintMask("masks",reference.samples,openHand);
  }
  fillGroup("scope","scope",scope);fillGroup("tabs","mode",mode);
  const row=shown();
  el("tabs").querySelector("[data-mode=tip]").disabled=!applicable(letter)||!!row.locked;
  el("tabs").querySelector("[data-mode=edit]").disabled=!isBody(letter);
  el("scope").querySelector("[data-scope=one]").disabled=!isBody(letter);
  updateStage(row);renderAxes();renderInspector();renderLine();renderShelf();
}
function welcome(){
  message("手本の「き」から「さ」を推定しました。右の候補で、線のつなぎ方を選べます。");
}
async function boot(){
  try{
    studio=await createStudio(packed);
    install(firstState(),true);
    const key=new URL(location.href).searchParams;
    const initial=key.get("char");
    if(initial&&initial.length===1&&isBody(initial)){letter=initial;section=groupFor(letter)}
    if(key.has("tips")&&applicable(letter))mode="tip";
    bind();el("desk").hidden=false;el("loading").hidden=true;
    render(true);historyButtons();
    if(letter==="さ")welcome();else message("手本の黒みと線の抑揚を、かなの設計に反映しています。");
    document.body.id="ready";
  }catch(e){
    show("loading","読み込みに失敗しました。"+e.message+"　WebAssembly と圧縮データの展開に対応するブラウザで開いてください。");
    throw e;
  }
}
addEventListener("load",boot);
