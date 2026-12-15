"use strict";
const $=id=>document.getElementById(id);
const $$=selector=>Array.from(document.querySelectorAll(selector));
const events=(nodes,fn)=>nodes.forEach(e=>e.onclick=()=>fn(e));
const press=(nodes,test)=>nodes.forEach(e=>e.setAttribute("aria-pressed",String(test(e))));
const randomWord=()=>crypto.getRandomValues(new Uint32Array(1))[0];
const historyPast=[],historyNext=[];
const cache=new Map(),defaults=new Map();
let pen,book,tests,design,selected=0,mode="red",spatial="言",code=0;
let state={key:tipsData.hands[0].id,c:"木",line:$("words").value,edit:{},soft:true,protect:false,transfer:false,practice:false};
const hand=()=>pen.hands.get(state.key);
const roleNames=()=>hand().sans?["横画の端",...KINDS.slice(1)]:KINDS;
const intrinsicallySmooth=h=>h.joins.every((x,j)=>j%4!==3||x===0);
const softMode=()=>state.soft&&intrinsicallySmooth(hand());
const entryId=(c=state.c)=>state.key+"/"+c;
function safeGlyphs(value){
  return Array.from(new Set(Array.from(value).filter(c=>hasGlyph(c))));
}
function notice(msg=""){
  $("warning").textContent=msg;
  $("warning").hidden=!msg;
}
function download(blob,name){
  const url=URL.createObjectURL(blob);
  const link=document.createElement("a");
  link.href=url;link.download=name;
  document.body.append(link);link.click();link.remove();
  setTimeout(()=>URL.revokeObjectURL(url),35000);
}
function modal(title,body){
  $("popupTitle").textContent=title;
  $("popupContent").innerHTML=body;
  if(!$("popup").open)$("popup").showModal();
  $("popup").scrollTop=0;
}
function renderPlan(c,h=hand(),change=state.edit[entryId(c)]||{},soft=softMode()){
  const revised=adoptedDraft(h,c);
  const raw=revised?.row||editingRaw(c,h.sans);
  if(!raw)throw Error("字の情報がありません。");
  const tool=state.practice&&revised?revised.tool:drawingTool();
  const stamp=h.id+"|"+c+"|"+soft+"|"+state.protect+"|"+generationMode()+"|"+savedPress(h,c);
  const key=stamp+"|"+JSON.stringify(change);
  if(cache.has(key))return cache.get(key);
  const threshold=soft?1.01:.57;
  if(!defaults.has(stamp)){
    const center=designSlots(tool,h,raw,[],threshold);
    if(state.protect)keepContacts(center,tool,h,raw,{threshold});
    defaults.set(stamp,center);
    if(defaults.size>168)defaults.delete(defaults.keys().next().value);
  }
  const plan=manualGuides(defaults.get(stamp),h,raw,change,threshold,tool);
  plan.enabled=j=>!change[j]?.off;
  if(revised)setPrintFrame(plan,plan.enabled);
  plan.shapes=placedPaths(plan,plan.enabled);
  plan.glyph=svgBox(inkPath(plan.shapes));
  cache.set(key,plan);
  if(cache.size>256)cache.delete(cache.keys().next().value);
  return plan;
}
function remember(){
  historyPast.push([structuredClone(state),selected]);
  if(historyPast.length>80)historyPast.shift();
  historyNext.length=0;
}
function travel(from,to){
  if(!from.length)return;
  to.push([structuredClone(state),selected]);
  [state,selected]=from.pop();
  notice();sync();
}
function changePart(action){
  if(!design.cuts.length)return;
  remember();
  const id=entryId(),cfg=state.edit[id]||{};
  const old=cfg[selected]||{};
  const b={...old};
  if(action==="off")b.off=!b.off;
  else{b.off=false;b.seed=action==="again"?randomWord()||1:0;delete b.shift}
  state.edit[id]={...cfg,[selected]:b};
  notice();sync();
}
async function chooseGlyph(c){
  if(/^U\+/i.test(c)){
    try{c=assignment(c)}catch(e){notice(e.message);return}
  }
  if(!hasGlyph(c)){
    notice("収録字または持ち込んだ字を1字入力してください。「輪郭から作字」か「骨格を持ち込む」で追加できます。");return;
  }
  const ticket=++code;
  try{
    await needForEdits(c);if(ticket!==code)return;
    state.c=c;selected=0;notice();sync();
  }catch(e){notice(e.message)}
}
function focusView(){
  const cuts=design.cuts;
  const has=cuts.length>0;
  $("slots").replaceChildren();
  $("slots").hidden=$("info").hidden=!has;
  $("noTip").hidden=has;
  $("noTip").textContent=hasCraft(hand(),state.c)?
    "この字に個別編集できる筆端はありません。「手本で仕上げる」で以前の案と見比べられます。":
    adoptedDraft(hand(),state.c)?"太さと位置を調整しました。切り分けられる筆端はありません。":
    "この字には切り分けられる筆端がありません。元の形を保っています。";
  $("sourceInfo").hidden=!design.native;
  if(design.native){
    const raw=personal.get(state.c).row[0];
    $("sourceInfo").textContent=raw[0].length+"本の輪郭で"+raw.scanned+"か所を調べ、"+cuts.length+"か所を選びました。番号は筆順と異なります。";
  }
  if(hasCraft(hand(),state.c)){
    const text=craftSummary(adoptedDraft(hand(),state.c).stats);
    $("sourceInfo").hidden=!text;
    $("sourceInfo").textContent=text+"ここでは切り離せる筆端を編集できます。";
  }
  $("total").textContent=cuts.filter((t,i)=>t.ok&&design.enabled(i)).length+" / "+cuts.length+" か所を生成";
  const parts=cuts.filter((t,i)=>design.enabled(i));
  const n=parts.filter(t=>t.reason==="aimed"||t.reason==="redrawn").length;
  const m=parts.filter(t=>t.reason==="contact").length;
  const warnings=parts.filter(t=>t.warning).length;
  $("contactNote").textContent=warnings?"手で直した"+warnings+"か所で、画の接触や隙間が変わる可能性があります。":
    state.protect?(m||n?[n?"接触を保つため"+n+"か所を再生成。":"",m?m+"か所は元の先端を維持。":""].join(""):"元の画の重なりや隙間に応じて、必要な箇所だけを描き直します。"):
    "画の接触と隙間は手本や周囲の白に応じて変わります。";
  if(!has)return;
  selected=clamp(selected,0,cuts.length-1);
  for(const [j,m] of cuts.entries()){
    const btn=document.createElement("button");
    const title=roleNames()[m.kind],hasChange=state.edit[entryId()]?.[j]?.seed;
    btn.innerHTML="<small>"+(design.native?"候補"+(j+1):(m.stroke+1)+"画")+"</small>"+title+(hasChange?"*":"");
    if(!design.enabled(j))btn.classList.add("disabled");
    btn.setAttribute("aria-pressed",String(j===selected));
    btn.onclick=()=>{selected=j;focusView();$("slots").children[j].focus({preventScroll:true})};
    $("slots").append(btn);
  }
  const active=$("slots").children[selected];
  if(active.offsetTop+active.offsetHeight-$("slots").offsetTop>$("slots").clientHeight)
    $("slots").scrollTop=active.offsetTop-$("slots").offsetTop;
  const t=cuts[selected],on=design.enabled(selected);
  const [orig,now]=focusImage(t,mode,on,$("points").checked);
  $("originalTip").innerHTML=orig;$("newTip").innerHTML=now;
  $("which").textContent=!on||!t.ok?"元の筆端":t.rejected?"直す前の案":t.moved?"位置を調整":t.seed?"別案":t.reason==="serif"?"手本の鱗":t.reason==="return"?"手本のはね":t.reason?"接触を調整":"標準案";
  $("curveCount").textContent=on&&t.ok?"角 "+t.knots.length+"　区間 "+t.segments:"元の形を維持";
  $("original").textContent=on?"元に戻す":"生成案を使う";
  $("standard").disabled=on&&!t.manual;
  $("explain").textContent=t.rejected?"輪郭が交差しそうなため、自動生成時の案を表示しています。":
    t.warning?"手動指定を優先しました。隣の画との接触や隙間を確認してください。":
    on&&t.reason==="boundary"?"字枠に収めると画の重なりが変わるため、外側に伸びる先端を元に戻しました。":
    on&&t.reason==="contact"?"元の画との接触を保てる候補が見つからず、ここは元の先端を残しました。":
    !t.ok?"形が崩れるおそれがあり、元の画を残しました。別案を試せます。":
    !on?"この画は元の形を残しています。":
    t.reason==="placement"?"字を枠に収めた後も画の重なりを保つため、再調整前の筆端を使いました。":
    t.reason==="aimed"?"隣の画との関係を保つように先端の位置を選び、曲線を引き直しました。":
    t.reason==="redrawn"?"隣の画との関係を保てる別案を採用しました。":
    t.moved?"指定した位置に向けて、切り口から先を引き直しました。":
    t.seed?"この別案が試し刷りと保存に反映されます。":
    "拡大図は切り口で閉じています。別案で変わるのは選んだ先端だけです。";
  refreshAim(t,on);
}
function setMode(name){
  mode=name;
  press($$("[data-mode]"),e=>e.dataset.mode===name);
  if(!design)return;
  $("after").innerHTML=hero(design,design.enabled,mode);
  $("legend").innerHTML=mode==="diff"?'<i class="sw blue"></i>削った墨　<i class="sw red"></i>足した墨':
    mode==="red"?'<i class="sw red"></i>描き直した範囲':"同じ大きさ・同じ色で比較";
  focusView();
}
function proofLine(){
  const line=$("line");line.replaceChildren();
  line.style.fontSize=$("size").value+"px";
  $("sizeLabel").textContent=$("size").value+" px";
  for(const c of state.line){
    if(/\s/u.test(c)){
      const space=document.createElement("span");
      space.style.width=".64em";line.append(space);continue;
    }
    const jump=document.createElement("button");
    jump.setAttribute("aria-label",c+"を編集");jump.title=c;
    if(c===state.c)jump.className="active";
    jump.innerHTML=renderPlan(c).glyph;
    jump.onclick=()=>{chooseGlyph(c);$("editor").scrollIntoView({block:"start"})};
    line.append(jump);
  }
}
function sync(){
  $("workspace").hidden=false;
  const custom=personal.has(state.c)&&(!printedSource(state.c)||isPrivate(state.c));
  $("letter").value=custom?codeLabel(state.c):state.c;
  $("letter").classList.toggle("number",custom);
  updateOwn();
  $("style").value=state.key;
  $("words").value=state.line;
  $("back").disabled=!historyPast.length;
  $("forward").disabled=!historyNext.length;
  $("resetGlyph").disabled=!state.edit[entryId()];
  $("smoothing").hidden=!intrinsicallySmooth(hand());
  $("smooth").checked=state.soft;
  $("contactOption").hidden=!tipsData.aim;
  $("protect").checked=state.protect;
  if(tipsData.transfer)reflectTransfer();
  design=renderPlan(state.c);
  $("engine").textContent=design.native?personal.get(state.c).id:hand().sans?"KAGE ゴシック v4":"KAGE 明朝 v6";
  if(tipsData.pressure)reflectPressure();
  $("draftTitle").textContent=hand().name;
  $("before").innerHTML=svgBox(inkPath(placedPaths(design,()=>false)));
  press($$("#picks button"),b=>b.textContent===state.c);
  setMode(mode);proofLine();spaceChooser(spatial);
  $("save").disabled=false;
  $("progress").hidden=true;
}
function spaceChooser(c){
  spatial=c;
  press($$("[data-space]"),e=>e.dataset.space===c);
  const data=tests[c][+hand().sans];
  $("spaceSlide").max=data.frames.length-1;
  $("spaceSlide").value=data.at;
  $("spaceLabel").textContent=c==="小"?"左払いの右への移動量":"横画の中心どうしの間隔";
  $("spaceCaption").textContent=c==="小"?"左払いを右下に動かし、はねの左への張り出しを見ます。縦画の切り口と手本は固定します。":
    "赤い横画の一つ上の画を上下させます。赤い画の太さと位置、手本は固定したままです。";
  spacePaint();
}
function spacePaint(){
  const h=hand(),c=spatial;
  const data=tests[c][+h.sans],raw=book.get(c,h.sans);
  const j=data.focus;
  const mark=raw[1][j];
  const frame1=data.frames[Number($("spaceSlide").value)];
  const [tick,dx,dy]=frame1;
  const views=[data.frames[data.at],frame1].map(v=>({kind:mark[1],f:mark[2],ink:v[3]}));
  const tool=drawingTool();
  const ar=tool.infer(h,views);
  const paths=tool.polish(h,views,ar,softMode()?1.01:.57);
  const parts=contours(raw);
  const tips=paths.map(p=>p.ok?splice(mark,p,parts[mark[0]].main).alt:parts[mark[0]].end);
  const base=[],moved=[];
  for(const [i,part] of parts.entries()){
    const p=joined(part.main,i===mark[0]?tips[1]:part.end);
    if(part.stroke===data.near)moved.push(transformArc(p,(x,y)=>[x+dx,y+dy]));else base.push(p);
  }
  $("moved").innerHTML=svgBox(inkPath(base)+inkPath(moved,"var(--blue)")+inkPath([tips[1]],"var(--red)"));
  $("movingTip").innerHTML=svgBox(inkPath([tips[1]],"var(--red)")+
    '<path d="'+svgPath(tips[0],false)+'" stroke="#69746f" stroke-width="1.8" stroke-dasharray="5 3" fill="none"/>',frame(bounds(tips,24)));
  $("gap").textContent=tick;
  const hook=data.measure==="hook";
  const value=p=>(hook?Math.max(...p.map(q=>q[1])):-Math.min(...p.map(q=>q[1]))).toFixed(1);
  $("height").textContent=paths.every(p=>p.ok)?(hook?"はねの張り出し ":"中心から上端 ")+value(ar[0])+" → "+value(ar[1]):"元の輪郭を表示";
}
function handInfo(){
  const h=hand();
  modal("手本にした先端",'<p id="handName"></p><div class="handset" id="handset"></div><p>「'+tipsData.probes+'」から切り口が取れた箇所です。図は手本の輪郭を学習時と同じ形式で圧縮し、画種ごとに例を一つ復元しました。</p><p class="fine">選んだ手本の書体は、線の先の形を伝えます。字全体のバランスや線の太さはKAGE側に残ります。ゴシック系の手本を選ぶと骨格の描画もゴシックに切り替わります。</p>');
  if(state.practice){
    const counts=practiceTool.coach(h,printedSource(state.c)).fits;
    const summary=document.createElement("p");
    summary.className="fine";
    const labels=roleNames();
    summary.textContent="試し書きで対応した手本　"+counts.map((f,i)=>labels[i]+(f?" "+f.letters+"字・"+f.count+"か所":"は補正なし")).join("、")+"。";
    $("handset").after(summary);
  }
  $("handName").textContent=h.name+"　"+h.counts.reduce((a,b)=>a+b,0)+"か所";
  for(let k=0;k<4;k++){
    const raw=pen.examples(h,k)[0];
    const path=raw[0].concat(...raw.slice(1).map(a=>[1,...a]));
    const cap=transformArc(path,putBack([0,k,[0,0]]));
    $("handset").insertAdjacentHTML("beforeend","<figure>"+svgBox(inkPath([cap]),frame(bounds([cap],14)))+"<figcaption>"+roleNames()[k]+"・"+h.counts[k]+"か所</figcaption></figure>");
  }
}
async function start(){
  state.protect=!!tipsData.aim;
  $("openSource").disabled=true;
  for(const btn of $$("[data-choice]"))btn.disabled=true;
  $("closePopup").onclick=()=>$("popup").close();
  $("blindClose").onclick=()=>$("blind").close();
  $("credits").onclick=showSources;
  [pen,book,tests]=await Promise.all([TipPen.create(tipsData),new TipBook(tipsData).open(),jsonPack(tipsData.interventions)]);
  await book.need(state.line);
  for(const [label,sans] of [["明朝",false],["ゴシック",true]]){
    const group=document.createElement("optgroup");group.label=label;
    for(const [key,h] of pen.hands)if(h.sans===sans)group.append(new Option(h.name,key));
    $("style").append(group);
  }
  for(const c of "木小三水言永寺森"){
    const b=document.createElement("button");b.textContent=c;
    b.onclick=()=>chooseGlyph(c);$("picks").append(b);
  }
  $("style").onchange=()=>{state.key=$("style").value;selected=0;notice();sync()};
  $("lookup").onsubmit=e=>{e.preventDefault();chooseGlyph($("letter").value.trim())};
  $("letter").onfocus=()=>$("letter").select();
  $("handInfo").onclick=handInfo;
  $("smooth").onchange=()=>{remember();state.soft=$("smooth").checked;sync()};
  $("points").onchange=focusView;
  $("protect").onchange=()=>{remember();state.protect=$("protect").checked;sync()};
  if(tipsData.aim)startAim();
  $("variant").onclick=()=>changePart("again");
  $("standard").onclick=()=>changePart("center");
  $("original").onclick=()=>changePart("off");
  $("back").onclick=()=>travel(historyPast,historyNext);
  $("forward").onclick=()=>travel(historyNext,historyPast);
  $("resetGlyph").onclick=()=>{remember();delete state.edit[entryId()];sync()};
  events($$("[data-mode]"),e=>setMode(e.dataset.mode));
  $("reprint").onsubmit=async e=>{
    e.preventDefault();
    const value=$("words").value.trim(),missing=Array.from(new Set(Array.from(value).filter(c=>!hasGlyph(c)&&!/[ 　]/u.test(c))));
    if(!value||missing.length||Array.from(value).length>64){
      notice(missing.length?"収録外の文字があります（"+missing.join("")+"）。漢字と空白だけでお試しください。":"1〜64文字を入力してください。");
      $("lineHelp").textContent=$("warning").textContent;return;
    }
    try{
      await needForEdits(value);remember();state.line=value;notice();sync();
      $("lineHelp").textContent="試し刷りの字を押すと、その字の筆端を編集できます。";
    }catch(err){notice(err.message);$("lineHelp").textContent=err.message}
  };
  $("coverage").textContent="収録 "+[...tipsData.letters].length.toLocaleString("ja-JP")+"字";
  if(tipsData.editable){
    const [a,b]=tipsData.editable.map(x=>x.toLocaleString("ja-JP"));
    $("activeLetters").hidden=false;
    $("activeLetters").textContent="筆端の候補がある字は明朝 "+a+"字、ゴシック "+b+"字。";
  }
  $("size").oninput=proofLine;
  events($$("[data-space]"),e=>spaceChooser(e.dataset.space));
  $("spaceReset").onclick=()=>spaceChooser(spatial);
  $("spaceSlide").oninput=spacePaint;
  $("ownFile").hidden=!tipsData.port;
  $("ownFile").onclick=()=>ownDialog();
  $("ownPrint").hidden=!tipsData.finder;
  $("ownPrint").onclick=paperDialog;
  $("revise").onclick=()=>printedSource(state.c)?removePaper(state.c):ownDialog(state.c);
  $("openSource").disabled=false;
  $("openSource").onclick=readDialog;
  if(tipsData.transfer)connectTransfer();
  if(tipsData.pressure)connectPressure();
  if(tipsData.craft)connectCraft();
  if(tipsData.portfolio)startPortfolio();
  if(tipsData.exchange){$("toTwins").hidden=false;startTwins()}
  $("save").onclick=saveDialog;
  for(const btn of $$("[data-choice]")){btn.disabled=false;btn.onclick=openBlind}
  sync();
}
start().catch(e=>{
  $("progress").textContent="開始できませんでした。WebAssembly と DecompressionStream に対応したブラウザで開いてください。 "+e.message;
  console.error(e);
});
