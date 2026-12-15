"use strict";
// An adopted draft belongs to one hand and one source character. Undo
// records keep only keys. Invalidating a source also drops its selection.
const pressDrawings=new WeakMap();
let stockRequest=null;
const pressureId=(h,c)=>h.id+"/"+c;
const pressSetting=(level,edge)=>edge==="craft"?"craft/"+level:edge?"edge/"+level:level;
const savedPress=(h,c)=>state.weighted?.[pressureId(h,c)]||0;
const hasEdge=(h,c)=>typeof savedPress(h,c)==="string";
const hasCraft=(h,c)=>savedPress(h,c)==="craft/100";
const appliedTo=(h,c)=>hasEdge(h,c)?Number(savedPress(h,c).split("/")[1]):savedPress(h,c);
let detailRequest=null;
async function detailPacket(){
  if(!tipsData.edge)throw Error("詳しい試し書きのデータがありません。");
  if(!detailRequest)detailRequest=tipPacket(tipsData.edge).catch(e=>{detailRequest=null;throw e});
  return detailRequest;
}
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
async function runPressWorker(entry,params,ms,transfer=[]){
  const src=entry.worker?new URL(entry.worker,document.baseURI):
    URL.createObjectURL(new Blob([await unpress(entry.script)],{type:"text/javascript"}));
  let worker,timer;
  try{
    worker=new Worker(src);
    return await new Promise((resolve,reject)=>{
      timer=setTimeout(()=>reject(Error("計算時間の上限を超えました。字数や手本を変えてお試しください。")),ms);
      worker.onerror=e=>{e.preventDefault();reject(Error("線の計算を開始できません。"))};
      worker.onmessage=e=>e.data.error?reject(Error(e.data.error)):resolve(e.data);
      worker.postMessage(params,transfer);
    });
  }finally{
    worker?.terminate();clearTimeout(timer);
    if(!entry.worker)URL.revokeObjectURL(src);
  }
}
async function pressureWorker(module,net,card,files,extent,brush=null){
  const entry=brush?tipsData.craft:tipsData.pressure;
  const params={module,net,card,files,extent:extent/100,brush};
  const {output}=await runPressWorker(entry,params,10000+files.length*(brush?2400:1100));
  return output;
}
function pressureEntry(h,c,level,files=personal){
  if(!level)return null;
  const memo=pressDrawings.get(h)?.get(level);
  if(!memo)return null;
  const collection=files.has(c)?memo.personal.get(files.get(c)):memo.letters;
  return collection?.get(c)||null;
}
function adoptedDraft(h,c){
  const level=savedPress(h,c);
  if(!level)return null;
  const value=pressureEntry(h,c,level);
  if(!value)throw Error("太さの原稿をもう一度用意してください。");
  return value;
}
async function preparePress(h,chars,level,files=personal,extra=false){
  if(!allowedWeight.includes(level)||chars.length>64)throw Error("一度に引き直せる字は64字です。");
  if(chars.some(c=>files.get(c)?.type==="outline"))throw Error("輪郭原稿では各画が分かれていないため、太さを保ちます。");
  if(h.id==="local"&&!h.mass)throw Error("太さのない手本です。16字のそろったフォントから手本を開き直してください。");
  if(extra==="craft"&&level!==100)throw Error("細部の仕上げには手本の太さを使います。");
  const [pack,guide,ends,brush]=await Promise.all([pressurePacket(),ensurePractice(),
    extra?detailPacket():null,extra==="craft"?craftBrush(h):null]);
  const key=pressSetting(level,extra);
  const card=h.id==="local"?massCondition(h):pack.card[h.id];
  if(!card||card[7]!==Number(h.sans))throw Error("太さの手本を見つけられません。");
  let store=pressDrawings.get(h);
  if(!store){store=new Map();pressDrawings.set(h,store)}
  if(!store.has(key))store.set(key,{letters:new Map(),personal:new WeakMap(),tool:null});
  const memo=store.get(key);
  const missing=Array.from(new Set(chars)).filter(c=>!pressureEntry(h,c,key,files));
  const proofs=memo.tool?[]:Array.from(tipsData.practice.letters.slice(0,extra?32:16));
  await Promise.all([book.need(proofs),needForEdits(missing,files)]);
  // A local replacement of a practice letter never changes the common panel.
  const requests=proofs.map(c=>[c,pack.samples[c],book.get(c,h.sans)]);
  for(const c of missing){
    const text=files.get(c)?.text??pack.samples[c],raw=editingRaw(c,h.sans,files);
    if(typeof text!=="string"||!raw)throw Error("骨格を読み取れません。");
    requests.push([c,text,raw]);
  }
  if(requests.length){
    const output=await pressureWorker(pack.module,pack.net,card,requests,level,brush);
    if(proofs.length){
      const controls=output.slice(0,proofs.length).map(([c,r])=>[c,r.row]);
      memo.tool=extra?edgePractice(ends,guide,h,controls):guide.atWidth(h,controls);
    }
    for(const [c,r] of output.slice(proofs.length)){
      if(r.variants)r.row.variants=r.variants;
      const saved=files.get(c);
      if(saved&&!memo.personal.has(saved))memo.personal.set(saved,new Map());
      const collection=saved?memo.personal.get(saved):memo.letters;
      collection.set(c,{...r,tool:memo.tool});
    }
  }
  return chars.map(c=>pressureEntry(h,c,key,files));
}
function resetStockLetter(c){
  if(!state.weighted)return;
  for(const key of Object.keys(state.weighted))if(key.endsWith("/"+c))delete state.weighted[key];
}
function weightRecord(h){
  return Object.entries(state.weighted||{}).filter(([id])=>id.startsWith(h.id+"/"))
    .map(([id])=>{
      const c=id.slice(h.id.length+1),v=[c,appliedTo(h,c)];
      if(hasEdge(h,c))v.push(hasCraft(h,c)?"craft":"edge");
      return v;
    });
}
function saveWeights(file){
  const rows=weightRecord(hand());
  if(!rows.length)return;
  const details=rows.some(r=>r.length===3);
  const finished=rows.some(r=>r[2]==="craft");
  file.schema=finished?"moji-nibs-edit-6":details?"moji-nibs-edit-5":"moji-nibs-edit-4";
  file.press={model:tipsData.pressure.sha,worker:tipsData.pressure.parser,frame:tipsData.pressure.frame,rows};
  if(details)file.press.edge=tipsData.edge.sha;
  if(finished)file.press.craft={model:tipsData.craft.sha,worker:tipsData.craft.parser};
}
async function restorePress(record,h,files,details=false,finished=false){
  if(finished?(!tipsData.craft||record?.craft?.model!==tipsData.craft.sha||
    record?.craft?.worker!==tipsData.craft.parser):record?.craft!==undefined)
    throw Error("細部の仕上げの版が違います。");
  if(details?(!tipsData.edge||record?.edge!==tipsData.edge.sha):record?.edge!==undefined)
    throw Error("筆端の補正モデルの版が違います。");
  if(!tipsData.pressure||record?.model!==tipsData.pressure.sha||record?.worker!==tipsData.pressure.parser||
     record?.frame!==tipsData.pressure.frame||!Array.isArray(record?.rows)||record.rows.length>64||!record.rows.length)
    throw Error("原稿の太さの記録かモデルの版が違います。");
  const state={};
  for(const v of record.rows){
    if(!Array.isArray(v)||(v.length!==2&&!(details&&v.length===3&&(v[2]==="edge"||(finished&&v[2]==="craft"&&v[1]===100))))||
       !hasGlyph(v[0],files)||!allowedWeight.includes(v[1])||
       state[pressureId(h,v[0])])throw Error("引き直した字の記録を確認してください。");
    state[pressureId(h,v[0])]=pressSetting(v[1],v[2]);
  }
  if(details&&!record.rows.some(t=>t.length===3))throw Error("詳しい試し書きの記録がありません。");
  if(finished&&!record.rows.some(t=>t[2]==="craft"))throw Error("仕上げた字がありません。");
  for(const level of allowedWeight)for(const extra of [undefined,"edge","craft"]){
    const chars=record.rows.filter(t=>t[1]===level&&t[2]===extra).map(t=>t[0]);
    if(chars.length)await preparePress(h,chars,level,files,extra);
  }
  return state;
}

function sheetNote(tool){
  const sheet=tool.sheet;
  if(!sheet||!sheet.usable.some(Boolean))return "対応する筆端が足りないため、前の描き方を保ちます。";
  const n=sheet.count.reduce((t,c,k)=>t+(sheet.usable[k]?c:0),0);
  return "手本で照合した"+n+"か所から筆端を再調整。";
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
  if(hasCraft(h,c))$("sourceTitle").textContent="手本で仕上げた原稿";
  if(row&&state.practice)$("generationNote").textContent=(hasCraft(h,c)?craftSummary(row.stats):hasEdge(h,c)?sheetNote(row.tool):"調整後の太さで横画を試し書き。")+describeWidth(row)+frameCaption(design);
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
function edgeLesson(item,cut){
  const panel=$("fitLesson"),title=$("fitLessonTitle"),caption=$("fitLessonNote"),gallery=$("fitPractice");
  const sheet=item.frame.tool.sheet,r=sheet?.programs?.[cut.kind];
  gallery.replaceChildren();panel.hidden=false;
  const n=sheet?.count[cut.kind]||0;
  if(!r||!cut.ok||!cut.ordered){
    title.textContent="この筆端の描き方";
    caption.textContent=!cut.ok?"この部分は原稿の輪郭を残しました。":!sheet?.usable[cut.kind]?
      "手本が不足したため前の生成案を使いました。":!r?
      "角が少ない書体や、共通する並びが見つからない画種では、角の数を固定せずに輪郭を生成します。":
      "角を指定した案を見送り、別の曲線で補いました。";
    return;
  }
  const sign=r.signature,rows=r.observed;
  title.textContent=sign.length+"つの角を学んだ手本　"+rows.length+" / "+n+"か所";
  caption.textContent="この画種で角の数と曲がる向きがそろった例です。手本の輪郭は圧縮した特徴から復元し、角の位置は元の活字から測りました。朱は外に張る角、青は内に折れる角です。";
  const local=putBack([0,cut.kind,[0,0]]);
  const paths=rows.map(row=>{
    const p=row.goal;
    return transformArc(p[0].concat(...p.slice(1).map(v=>[1,...v])),local);
  });
  const view=frame(bounds(paths,13),1.45);
  const pins=(pts,radius)=>pts.map(([x,y],i)=>dot(x,y,radius,sign[i]==="+"?"#16749a":"var(--red)")).join("");
  const indices=rows.map((_,i)=>i).sort((i,j)=>rows[i].letter-rows[j].letter||
    rows[i].g[1]-rows[j].g[1]||rows[i].g[0]-rows[j].g[0]);
  for(const i of indices){
    const row=rows[i],plate=document.createElement("figure"),tag=document.createElement("figcaption");
    const knots=row.joint.turns.map(([,x,y])=>local(x,y));
    plate.innerHTML=svgBox(inkPath([paths[i]])+pins(knots,7),view);
    const same=rows.filter(r=>r.letter===row.letter).sort((a,b)=>a.g[1]-b.g[1]||a.g[0]-b.g[0]);
    const number=same.length>1?"　"+(same.indexOf(row)+1)+"/"+same.length:"";
    tag.textContent=tipsData.practice.letters[row.letter]+number;
    plate.append(tag);gallery.append(plate);
  }
  if(panel.open){
    const scale=item.fitted.placement||[1,0,0];
    const framePoints=cut.points.map(([x,y])=>[x*scale[0]+scale[1],y*scale[0]+scale[2]]);
    const svg=$("fitAfter").querySelector("svg");
    svg.insertAdjacentHTML("beforeend",pins(framePoints,7));
  }
}
function pressDialog(example=false,extended=false,lesson=false){
  const pressed=extended?"同じ太さで筆端を比べる":"手本の太さで引き直す";
  modal(pressed,`<section id="widthSheet">
  <p class="fine" id="fitExplain"></p>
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
    <label class="tick" id="fitEdgeOption"><input id="fitEdge" type="checkbox">32字で筆端を再調整</label>
  </div>
  <div id="fitNote" role="status" class="fine"></div>
  <div id="fitView" hidden>
    <div id="fitProofs" aria-label="拡大する字を選択"></div>
    <div id="fitZoom" aria-label="拡大する筆端" hidden></div>
    <div class="fitTriple" id="fitCompare">
     <figure><figcaption>KAGE 原稿</figcaption><div id="fitBefore"></div></figure>
     <figure><figcaption>筆端だけ</figcaption><div id="fitCaps"></div></figure>
     <figure class="fitResult"><figcaption>太さと筆端</figcaption><div id="fitAfter"></div></figure>
     <figure id="fitGoal" hidden><figcaption>実際の活字</figcaption><div id="fitMaster"></div></figure>
    </div>
    <div class="row spread fitDetails"><label class="tick"><input type="checkbox" id="fitColor">生成した筆端を朱で表示</label>
     <span class="fine" id="fitDetail"></span></div>
    <details id="fitLesson" hidden>
      <summary id="fitLessonTitle"></summary>
      <p class="fine" id="fitLessonNote"></p>
      <div id="fitPractice" aria-label="角の並びに使った手本"></div>
    </details>
    <div id="fitSamples" aria-label="小さなサイズでの比較"></div>
    <p id="fitCredit" class="fine" hidden></p>
    <p class="fine">比較は各方式の標準案です。採用するとこの手本に切り替え、試し書きと接触の確認を有効にします。既存の筆端の編集は残ります。「一つ戻す」で採用前に戻せます。</p>
    <div class="row fitApply"><button id="fitOne">この一字を採用</button><button id="fitAll" class="solid">この行を採用</button><button id="fitDrop" class="textbutton">この行の太さを戻す</button></div>
  </div>
  <p class="fine">収録漢字と持ち込んだKAGE原稿が対象です。同じ手本で調整できるのは64字まで。つながった輪郭の原稿は元の太さで筆端だけを描けます。</p>
  </section>`);
  const menu=$("fitHand"),input=$("fitText"),run=$("fitRun"),note=$("fitNote"),board=$("fitView"),soft=$("fitSoften");
  const details=$("fitEdge");
  $("fitLesson").ontoggle=()=>{if(items.length)paint()};
  details.checked=!!tipsData.edge&&(extended||(!example&&hasEdge(hand(),state.c)));
  $("fitEdgeOption").hidden=!tipsData.edge;
  function explain(){
    const advanced=details.checked;
    $("popupTitle").textContent=advanced?"同じ太さで筆端を比べる":"手本の太さで引き直す";
    $("fitExplain").textContent=advanced?
      "同じ原稿で筆端だけを描き替えます。番号を選ぶと、拡大図の下から角の並びに使った手本を確認できます。":
      "同じ骨格で、筆端だけを描いた字と、線の太さ・位置から調整した字を見比べます。隣の画との空きを確保し、枠を越える字は移動や縮小で収めます。";
  }
  for(const option of $("style").options)menu.add(new Option(option.textContent,option.value));
  for(const [id,label] of [["BIZUDMincho-Bold","BIZ UD明朝 太字"],["BIZUDGothic-Bold","BIZ UDゴシック 太字"],["SawarabiMincho-Regular","さわらび明朝"]]){
    if(!Array.from(menu.options).some(o=>o.value===id))menu.add(new Option(label,id));
  }
  menu.value=state.key;input.value=state.c;soft.checked=appliedTo(hand(),state.c)===70;
  let ticket=0,items=[],focus=0,target,level,line,masters={},advanced=false,zoom=-1;
  function lens(){
    const bar=$("fitZoom"),cuts=items[focus].fitted.cuts;
    bar.hidden=!advanced||!cuts.length;
    bar.replaceChildren();
    if(bar.hidden)return;
    const labels=target.sans?["横画",...KINDS.slice(1)]:KINDS;
    for(let n=-1;n<cuts.length;n++){
      const b=document.createElement("button");
      b.textContent=n<0?"全体":(n+1)+" "+labels[cuts[n].kind];
      b.onclick=()=>{zoom=n;paint()};
      bar.append(b);
    }
  }
  function paint(){
    const item=items[focus],color=$("fitColor").checked;
    const names=advanced?["太さを調整","前の生成案","新しい生成案"]:["KAGE 原稿","筆端だけ","太さと筆端"];
    $("fitCompare").querySelectorAll("figcaption").forEach((el,k)=>{if(k<3)el.textContent=names[k]});
    $("fitBefore").innerHTML=pressPainting(advanced?item.stock:item.prior,false);
    $("fitCaps").innerHTML=pressPainting(advanced?item.first:item.prior,true,color);
    $("fitAfter").innerHTML=pressPainting(item.fitted,true,color);
    const master=masters[item.c];
    $("fitGoal").hidden=!master;
    $("fitMaster").innerHTML=master?printedProof(master):"";
    $("fitCompare").classList.toggle("withPrint",!!master);
    Array.from($("fitZoom").children).forEach((b,i)=>b.setAttribute("aria-pressed",String(i===zoom+1)));
    let detail=advanced?sheetNote(item.frame.tool):"";
    if(item.fitted.priorPlacement)detail="枠内で画の重なりを保つため、再調整前の案を使いました。";
    if(item.fitted.checkPlacement)detail="枠内に収めた後の画の重なりをご確認ください。";
    $("fitLesson").hidden=true;
    if(advanced&&zoom>=0){
      const list=[item.stock,item.first,item.fitted];
      const view=frame(bounds(list.map((v,j)=>{
        const c=v.cuts[zoom];
        return inFrame(v,j&&c.ok?c.alt:c.end);
      }),62));
      $("fitCompare").querySelectorAll("svg").forEach(svg=>svg.setAttribute("viewBox",view));
      const cut=item.fitted.cuts[zoom];
      edgeLesson(item,cut);
      if(!cut.ok)detail="この筆端は画の接触などを保つため原稿に戻しました。";
      else if(!item.frame.tool.sheet?.usable[cut.kind])detail="この画種は手本が足りず、前の描き方を保っています。";
    }
    $("fitDetail").textContent=detail+describeWidth(item.frame)+frameCaption(item.fitted);
    Array.from($("fitProofs").children).forEach((el,i)=>el.setAttribute("aria-pressed",String(i===focus)));
    $("fitOne").textContent="「"+item.c+"」を採用";
  }
  function show(){
    const buttons=$("fitProofs");buttons.replaceChildren();
    for(const [i,r] of items.entries()){
      const button=document.createElement("button");
      button.setAttribute("aria-label",r.c+"を見比べる");
      button.innerHTML=pressPainting(r.fitted,true);
      button.onclick=()=>{focus=i;zoom=-1;lens();paint()};buttons.append(button);
    }
    const samples=$("fitSamples");samples.replaceChildren();
    const byChar=new Map(items.map(t=>[t.c,t]));
    const lines=advanced?[["太さを調整","stock"],["前の生成案","first"],["新しい生成案","fitted"]]:
      [["筆端だけ","prior"],["太さと筆端","fitted"]];
    for(const [label,key] of lines){
      const row=document.createElement("div"),name=document.createElement("b"),type=document.createElement("div");
      name.textContent=label;row.append(name,type);
      for(const c of line){
        if(byChar.has(c))type.insertAdjacentHTML("beforeend",pressPainting(byChar.get(c)[key],key!=="stock"));
        else type.append(document.createElement("span"));
      }
      samples.append(row);
    }
    $("fitDrop").hidden=!items.some(r=>appliedTo(target,r.c));
    $("fitAll").textContent=items.length>1?items.length+"字をまとめて採用":"試し刷りの行も差し替える";
    masters={};$("fitCredit").hidden=true;
    focus=0;zoom=-1;
    if(lesson&&advanced&&items[0].c==="木"){
      zoom=items[0].fitted.cuts.findIndex(t=>t.kind===0);
      $("fitLesson").open=true;
    }
    lesson=false;
    board.hidden=false;lens();paint();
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
    invalidate();explain();const token=ticket,refine=details.checked;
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
      const h=pen.hands.get(style),frames=await preparePress(h,chars,amount,personal,refine);
      if(token!==ticket||!note.isConnected||!$("popup").open)return;
      target=h;level=amount;advanced=refine;
      items=chars.map((c,i)=>{
        const frame=frames[i],fitted=setPrintFrame(pressDefault(frame.tool,h,frame.row));
        if(!refine)return {c,frame,prior:pressDefault(practiceTool,h,editingRaw(c,h.sans)),fitted};
        const first=pressDefault(frame.tool.firstProof||frame.tool,h,frame.row);
        // Use the proposal's placement for all three views. Only the ends change.
        first.placement=fitted.placement;
        return {c,frame,stock:first,first,fitted};
      });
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
      if(reset)delete width[id];else width[id]=pressSetting(level,advanced);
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
  menu.onchange=soft.onchange=details.onchange=run.onclick=prove;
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
  if(tipsData.edge){
    if(tipsData.edgeResults){
      const labels=["横画の立ち上がり","横画の先端の面積","左払いの太さの変化","右払いの太さの変化","はねの出幅","輪郭のずれ・4種平均"];
      for(const [i,label] of labels.entries()){
        const row=$("edgeRows").insertRow();
        const th=document.createElement("th");th.textContent=label;row.append(th);
        for(const v of tipsData.edgeResults)row.insertCell().textContent=v[i].toFixed(2);
      }
      $("edgeSummary").hidden=false;
      $("tryEdge").onclick=()=>pressDialog(true,true,true);
    }
    $("edgeBlind").hidden=$("edgeBlindInfo").hidden=false;
    $("edgeBlind").onclick=()=>introPreferences();
    $("edgeDemo").hidden=false;
    $("edgeDemo").onclick=()=>pressDialog(true,true);
  }
  function visit(){
    if($("popup").open||$("blind").open)return;
    if(location.hash==="#taste"&&tipsData.edge)introPreferences();
    if(location.hash==="#weight")pressDialog(true);
    if(location.hash==="#edge"&&tipsData.edge)pressDialog(true,true);
    if(location.hash==="#serif"&&tipsData.edge)pressDialog(true,true,true);
  }
  addEventListener("hashchange",visit);requestAnimationFrame(visit);
}
