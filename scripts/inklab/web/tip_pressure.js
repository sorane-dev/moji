"use strict";
// An adopted draft belongs to one hand and one source character. Undo
// records keep only keys. Invalidating a source also drops its selection.
const pressDrawings=new WeakMap();
let stockRequest=null;
const pressureId=(h,c)=>h.id+"/"+c;
const appliedTo=(h,c)=>state.weighted?.[pressureId(h,c)]||0;
const allowedWeight=[100,70];
function verifyMass(m){
  if(m===undefined)return;
  if(!Array.isArray(m)||m.length!==5||m.some((x,j)=>!Number.isFinite(x)||x<=0||x>(j<2?30:1)))
    throw Error("太さと黒みの記録を確認してください。");
}
function massCondition(h){
  verifyMass(h.mass);
  const [v,w,...tones]=h.mass;
  const [dv,dh]=h.sans?[7.785839234,6.345980187]:[5.91662,3.026825];
  return [(v*100/64-dv)/6.5,(w*100/64-dh)/4.8,v/5-1,w/4-1,
    ...tones.map(t=>t*4-1),Number(h.sans)];
}
function pressurePacket(){
  if(!tipsData.pressure)throw Error("この版では太さを調整できません。");
  if(!stockRequest)stockRequest=(async()=>{
    const data=await tipPacket(tipsData.pressure);
    if(data.version!==1||data.parent!==tipsData.practice.sha)throw Error("線と筆端のモデルの版が違います。");
    const module=decode64(data.wasm);
    if(crypto.subtle&&bytesHex(new Uint8Array(await crypto.subtle.digest("SHA-256",module)))!==data.program)
      throw Error("線を引くプログラムを確認してください。");
    return {...data,module};
  })().catch(e=>{stockRequest=null;throw e});
  return stockRequest;
}
async function pressureWorker(module,net,card,files,extent){
  const entry=tipsData.pressure;
  const src=entry.worker?new URL(entry.worker,document.baseURI):
    URL.createObjectURL(new Blob([await unpress(entry.script)],{type:"text/javascript"}));
  let worker,timer;
  try{
    worker=new Worker(src);
    return await new Promise((resolve,reject)=>{
      timer=setTimeout(()=>reject(Error("太さの計算が長いため中断しました。文字を減らしてお試しください。")),10000+files.length*1100);
      worker.onerror=e=>{e.preventDefault();reject(Error("線の計算を開始できません。"))};
      worker.onmessage=e=>e.data.error?reject(Error(e.data.error)):resolve(e.data.output);
      worker.postMessage({module,net,card,files,extent:extent/100});
    });
  }finally{
    worker?.terminate();clearTimeout(timer);
    if(!entry.worker)URL.revokeObjectURL(src);
  }
}
function pressureEntry(h,c,level,files=personal){
  if(!level)return null;
  const memo=pressDrawings.get(h)?.get(level);
  if(!memo)return null;
  const collection=files.has(c)?memo.personal.get(files.get(c)):memo.letters;
  return collection?.get(c)||null;
}
function adoptedDraft(h,c){
  const level=appliedTo(h,c);
  if(!level)return null;
  const value=pressureEntry(h,c,level);
  if(!value)throw Error("太さの原稿をもう一度用意してください。");
  return value;
}
async function preparePress(h,chars,level,files=personal){
  if(!allowedWeight.includes(level)||chars.length>64)throw Error("一度に引き直せる字は64字です。");
  if(chars.some(c=>files.get(c)?.type==="outline"))throw Error("輪郭原稿では各画が分かれていないため、太さを保ちます。");
  if(h.id==="local"&&!h.mass)throw Error("太さのない手本です。16字のそろったフォントから手本を開き直してください。");
  const [pack,guide]=await Promise.all([pressurePacket(),ensurePractice()]);
  const card=h.id==="local"?massCondition(h):pack.card[h.id];
  if(!card||card[7]!==Number(h.sans))throw Error("太さの手本を見つけられません。");
  let store=pressDrawings.get(h);
  if(!store){store=new Map();pressDrawings.set(h,store)}
  if(!store.has(level))store.set(level,{letters:new Map(),personal:new WeakMap(),tool:null});
  const memo=store.get(level);
  const missing=Array.from(new Set(chars)).filter(c=>!pressureEntry(h,c,level,files));
  const proofs=memo.tool?[]:Array.from(tipsData.practice.letters.slice(0,16));
  await Promise.all([book.need(proofs),needForEdits(missing,files)]);
  // A local replacement of a practice letter never changes the common panel.
  const requests=proofs.map(c=>[c,pack.samples[c],book.get(c,h.sans)]);
  for(const c of missing){
    const text=files.get(c)?.text??pack.samples[c],raw=editingRaw(c,h.sans,files);
    if(typeof text!=="string"||!raw)throw Error("骨格を読み取れません。");
    requests.push([c,text,raw]);
  }
  if(requests.length){
    const output=await pressureWorker(pack.module,pack.net,card,requests,level);
    if(proofs.length)memo.tool=guide.atWidth(h,output.slice(0,proofs.length).map(([c,r])=>[c,r.row]));
    for(const [c,r] of output.slice(proofs.length)){
      const saved=files.get(c);
      if(saved&&!memo.personal.has(saved))memo.personal.set(saved,new Map());
      const collection=saved?memo.personal.get(saved):memo.letters;
      collection.set(c,{...r,tool:memo.tool});
    }
  }
  return chars.map(c=>pressureEntry(h,c,level,files));
}
function resetStockLetter(c){
  if(!state.weighted)return;
  for(const key of Object.keys(state.weighted))if(key.endsWith("/"+c))delete state.weighted[key];
}
function weightRecord(h){
  return Object.entries(state.weighted||{}).filter(([id])=>id.startsWith(h.id+"/"))
    .map(([id,level])=>[id.slice(h.id.length+1),level]);
}
function saveWeights(file){
  const rows=weightRecord(hand());
  if(!rows.length)return;
  file.schema="moji-nibs-edit-4";
  file.press={model:tipsData.pressure.sha,worker:tipsData.pressure.parser,frame:tipsData.pressure.frame,rows};
}
async function restorePress(record,h,files){
  if(!tipsData.pressure||record?.model!==tipsData.pressure.sha||record?.worker!==tipsData.pressure.parser||
     record?.frame!==tipsData.pressure.frame||!Array.isArray(record?.rows)||record.rows.length>64||!record.rows.length)
    throw Error("原稿の太さの記録かモデルの版が違います。");
  const state={};
  for(const v of record.rows){
    if(!Array.isArray(v)||v.length!==2||!hasGlyph(v[0],files)||!allowedWeight.includes(v[1])||
       state[pressureId(h,v[0])])throw Error("引き直した字の記録を確認してください。");
    state[pressureId(h,v[0])]=v[1];
  }
  for(const level of allowedWeight){
    const chars=record.rows.filter(t=>t[1]===level).map(t=>t[0]);
    if(chars.length)await preparePress(h,chars,level,files);
  }
  return state;
}

function describeWidth(frame){
  const a=frame.stats.strength,s=a.reduce((n,x)=>n+x,0)/(frame.stats.levels*a.length);
  return a.filter(x=>x>0).length+" / "+a.length+"画を調整　・　提案した変化の平均"+Math.round(s*100)+"%"+
    (frame.stats.extrapolated?"　・　学習範囲の32画を超えます":"");
}
function reflectPressure(){
  const c=state.c,h=hand(),row=adoptedDraft(h,c);
  $("matchWidth").hidden=false;
  $("matchWidth").textContent=row?"太さの比較を開く":"手本の太さで引き直す";
  $("restoreWidth").hidden=!row;
  $("sourceTitle").textContent=row?"太さ調整後":"元の字";
  if(row)$("engine").textContent=(h.sans?"ゴシック":"明朝")+"　"+appliedTo(h,c)+"% 適用";
  if(row&&state.practice)$("generationNote").textContent="調整後の太さで横画を試し書き。"+describeWidth(row)+frameCaption(design);
}
function pressDefault(tool,h,raw){
  const threshold=intrinsicallySmooth(h)?1.01:.57;
  const plan=designSlots(tool,h,raw,[],threshold);
  keepContacts(plan,tool,h,raw,{threshold});
  return plan;
}
function pressPainting(plan,changed,withColor=false){
  const paths=placedPaths(plan,()=>changed);
  let ink=inkPath(paths);
  if(withColor&&changed)for(const cut of plan.cuts)if(cut.ok)ink+=inkPath([inFrame(plan,cut.alt)],"var(--red)");
  return svgBox(ink);
}
let proofBook=null;
async function printedProofs(h){
  if(!tipsData.masters||!/^BIZUD(Mincho|Gothic)-(Regular|Bold)$/.test(h.id))return {};
  if(!proofBook)proofBook=tipPacket(tipsData.masters).catch(err=>{proofBook=null;throw err});
  return (await proofBook)[h.id]?.glyphs||{};
}
function printedProof(loops){return svgBox(inkPath(loops.map(openArc)))}
function pressDialog(example=false){
  const pressed="手本の太さで引き直す";
  modal(pressed,`<section id="widthSheet">
  <p class="fine">同じ骨格で、筆端だけを描いた字と、線の太さ・位置から調整した字を見比べます。隣の画との空きを確保し、枠を越える字は移動や縮小で収めます。</p>
  <div class="fitControls">
    <label>手本<select id="fitHand"></select></label>
    <label>漢字<input id="fitText" type="text" maxlength="128" autocomplete="off" spellcheck="false"></label>
    <button id="fitRun" class="solid">試し刷り</button>
  </div>
  <div class="row fitTools"><button class="textbutton" id="fitExample">太字の5字を試す</button>
    <button class="textbutton" id="fitFamiliar">木水寺永林森</button>
    <button class="textbutton" id="fitCurrent">作字中の字</button>
    <button class="textbutton" id="fitLine">試し刷りの行</button>
    <label class="tick"><input id="fitSoften" type="checkbox">変化を7割に抑える</label>
  </div>
  <div id="fitNote" role="status" class="fine"></div>
  <div id="fitView" hidden>
    <div id="fitProofs" aria-label="拡大する字を選択"></div>
    <div class="fitTriple" id="fitCompare">
     <figure><figcaption>KAGE 原稿</figcaption><div id="fitBefore"></div></figure>
     <figure><figcaption>筆端だけ</figcaption><div id="fitCaps"></div></figure>
     <figure class="fitResult"><figcaption>太さと筆端</figcaption><div id="fitAfter"></div></figure>
     <figure id="fitGoal" hidden><figcaption>実際の活字</figcaption><div id="fitMaster"></div></figure>
    </div>
    <div class="row spread fitDetails"><label class="tick"><input type="checkbox" id="fitColor">生成した筆端を朱で表示</label>
     <span class="fine" id="fitDetail"></span></div>
    <div id="fitSamples" aria-label="小さなサイズでの比較"></div>
    <p id="fitCredit" class="fine" hidden></p>
    <p class="fine">比較は各方式の標準案です。採用するとこの手本に切り替え、試し書きと接触の確認を有効にします。既存の筆端の編集は残ります。「一つ戻す」で採用前に戻せます。</p>
    <div class="row fitApply"><button id="fitOne">この一字を採用</button><button id="fitAll" class="solid">この行を採用</button><button id="fitDrop" class="textbutton">この行の太さを戻す</button></div>
  </div>
  <p class="fine">収録漢字と持ち込んだKAGE原稿が対象です。同じ手本で調整できるのは64字まで。つながった輪郭の原稿は元の太さで筆端だけを描けます。</p>
  </section>`);
  const menu=$("fitHand"),input=$("fitText"),run=$("fitRun"),note=$("fitNote"),board=$("fitView"),soft=$("fitSoften");
  for(const option of $("style").options)menu.add(new Option(option.textContent,option.value));
  for(const [id,label] of [["BIZUDMincho-Bold","BIZ UD明朝 太字"],["BIZUDGothic-Bold","BIZ UDゴシック 太字"],["SawarabiMincho-Regular","さわらび明朝"]]){
    if(!Array.from(menu.options).some(o=>o.value===id))menu.add(new Option(label,id));
  }
  menu.value=state.key;input.value=state.c;soft.checked=appliedTo(hand(),state.c)===70;
  let ticket=0,items=[],focus=0,target,level,line,masters={};
  function paint(){
    const item=items[focus],color=$("fitColor").checked;
    $("fitBefore").innerHTML=pressPainting(item.prior,false);
    $("fitCaps").innerHTML=pressPainting(item.prior,true,color);
    $("fitAfter").innerHTML=pressPainting(item.fitted,true,color);
    const master=masters[item.c];
    $("fitGoal").hidden=!master;
    $("fitMaster").innerHTML=master?printedProof(master):"";
    $("fitCompare").classList.toggle("withPrint",!!master);
    $("fitDetail").textContent=describeWidth(item.frame)+frameCaption(item.fitted);
    Array.from($("fitProofs").children).forEach((el,i)=>el.setAttribute("aria-pressed",String(i===focus)));
    $("fitOne").textContent="「"+item.c+"」を採用";
  }
  function show(){
    const buttons=$("fitProofs");buttons.replaceChildren();
    for(const [i,r] of items.entries()){
      const button=document.createElement("button");
      button.setAttribute("aria-label",r.c+"を見比べる");
      button.innerHTML=pressPainting(r.fitted,true);
      button.onclick=()=>{focus=i;paint()};buttons.append(button);
    }
    const samples=$("fitSamples");samples.replaceChildren();
    const byChar=new Map(items.map(t=>[t.c,t]));
    for(const [label,key] of [["筆端だけ","prior"],["太さと筆端","fitted"]]){
      const row=document.createElement("div"),name=document.createElement("b"),type=document.createElement("div");
      name.textContent=label;row.append(name,type);
      for(const c of line){
        if(byChar.has(c))type.insertAdjacentHTML("beforeend",pressPainting(byChar.get(c)[key],true));
        else type.append(document.createElement("span"));
      }
      samples.append(row);
    }
    $("fitDrop").hidden=!items.some(r=>appliedTo(target,r.c));
    $("fitAll").textContent=items.length>1?items.length+"字をまとめて採用":"試し刷りの行も差し替える";
    masters={};$("fitCredit").hidden=true;
    focus=0;board.hidden=false;paint();
  }
  async function reference(token){
    if(!tipsData.masters||!target.id.startsWith("BIZUD"))return;
    const notice=$("fitCredit");
    try{
      const glyphs=await printedProofs(target);
      if(token!==ticket||!notice.isConnected)return;
      masters=glyphs;
      paint();
      if(!items.some(t=>masters[t.c]))return;
      if(items.every(t=>masters[t.c])){
        const row=document.createElement("div"),name=document.createElement("b"),type=document.createElement("div");
        name.textContent="実際の活字";row.append(name,type);
        for(const c of line){
          if(masters[c])type.insertAdjacentHTML("beforeend",printedProof(masters[c]));
          else type.append(document.createElement("span"));
        }
        $("fitSamples").append(row);
      }
      notice.textContent="実際の活字は"+target.name+"です。比較用の91字を収録し、作字した後に表示しています。";
    }catch(e){
      if(token!==ticket||!notice.isConnected)return;
      notice.textContent="比較用の活字を読み込めませんでした。作字は完了しています。";
    }
    notice.hidden=false;
  }
  function invalidate(){
    ticket++;note.textContent="";board.hidden=true;run.disabled=false;
  }
  async function prove(){
    invalidate();const token=ticket;
    line=input.value.trim();
    run.disabled=true;note.textContent="骨格を展開して手本の太さを測っています…";
    try{
      const chars=Array.from(new Set(Array.from(line).filter(c=>!/^[ 　]$/.test(c))));
      if(!chars.length||Array.from(line).length>64)throw Error("漢字を1〜64字で入力してください。");
      const absent=chars.filter(c=>!hasGlyph(c));
      if(absent.length)throw Error("収録外の字です。 "+absent.join(" "));
      const style=menu.value,amount=soft.checked?70:100;
      if(!await galleryHand(style))throw Error("手本がありません。");
      if(token!==ticket)return;
      const h=pen.hands.get(style),frames=await preparePress(h,chars,amount);
      if(token!==ticket||!note.isConnected||!$("popup").open)return;
      target=h;level=amount;items=chars.map((c,i)=>({
        c,frame:frames[i],prior:pressDefault(practiceTool,h,editingRaw(c,h.sans)),
        fitted:setPrintFrame(pressDefault(frames[i].tool,h,frames[i].row))
      }));
      note.textContent=h.name+"　"+items.length+"字　／　下の字を選ぶと拡大できます";
      show();reference(token);
    }catch(err){if(token===ticket&&note.isConnected)note.textContent=err.message}
    finally{if(token===ticket)run.disabled=false}
  }
  function apply(all,reset=false){
    if(board.hidden||!items.length)return;
    const width={...state.weighted};
    for(const r of all?items:[items[focus]]){
      const id=pressureId(target,r.c);
      if(reset)delete width[id];else width[id]=level;
    }
    const count=Object.keys(width).filter(id=>id.startsWith(target.id+"/")).length;
    if(count>64){note.textContent="この手本で調整した字が64字を超えます。先に別の字の太さを戻してください。";return}
    code++;remember();state.key=target.id;state.weighted=width;
    if(!reset){state.practice=true;state.transfer=true;state.protect=true;state.soft=true}
    state.c=items[focus].c;if(all)state.line=line;
    selected=0;notice();sync();$("popup").close();
    $("editor").scrollIntoView({block:"start"});
  }
  function demo(){
    input.value="木藿柗煐擋";menu.value="BIZUDMincho-Bold";soft.checked=false;prove();
  }
  input.oninput=invalidate;input.onkeydown=e=>{if(e.key==="Enter"&&!e.isComposing)prove()};
  menu.onchange=soft.onchange=run.onclick=prove;
  $("fitColor").onchange=paint;$("fitExample").onclick=demo;
  $("fitFamiliar").onclick=()=>{input.value="木水寺永林森";prove()};
  $("fitCurrent").onclick=()=>{input.value=state.c;prove()};
  $("fitLine").onclick=()=>{input.value=state.line;prove()};
  $("fitOne").onclick=()=>apply(false);$("fitAll").onclick=()=>apply(true);
  $("fitDrop").onclick=()=>apply(true,true);
  if(example)demo();else prove();
}
function connectPressure(){
  if(tipsData.pressResults){
    const names=["横画の右端","左払い","右払い","はね","4種平均"];
    for(const [i,label] of names.entries()){
      const row=$("pressRows").insertRow();
      const th=document.createElement("th");th.textContent=label;row.append(th);
      for(const v of tipsData.pressResults)row.insertCell().textContent=v[i].toFixed(2);
    }
    $("weightSummary").hidden=false;
    $("tryPress").onclick=()=>pressDialog(true);
  }
  $("matchWidth").onclick=()=>pressDialog();
  $("restoreWidth").onclick=()=>{remember();delete state.weighted[entryId()];notice();sync()};
  function visit(){if(location.hash==="#weight"&&!$("popup").open)pressDialog(true)}
  addEventListener("hashchange",visit);requestAnimationFrame(visit);
}
