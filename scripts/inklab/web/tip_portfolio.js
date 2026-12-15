"use strict";
// The gallery is separate from the user's stencil and edit cache.
// Use the full editor decision (including adjacent terminals) even
// though the figure changes a single terminal for easier comparison.
let portfolioTask=null;
async function portfolio(){
  if(!portfolioTask)portfolioTask=(async()=>{
    const [set,base,tool]=await Promise.all([jsonPack(tipsData.portfolio),twoLetters(),ensureTransfer()]);
    if(set.profiles[0]!==tipsData.weights||set.profiles[1]!==tipsData.transfer.sha)throw Error("見本とモデルの版が異なります。");
    return {records:set.records,base:base.nib,tool};
  })().catch(e=>{portfolioTask=null;throw e});
  return portfolioTask;
}
let practiceGalleryTask=null;
async function practiceGallery(){
  if(!practiceGalleryTask)practiceGalleryTask=(async()=>{
    const [pack,alt,guide,exchange]=await Promise.all([
      tipPacket(tipsData.studies),ensureTransfer(),ensurePractice(),twoLetters()
    ]);
    if(pack.profiles[0]!==tipsData.transfer.sha||pack.profiles[1]!==tipsData.practice.sha)
      throw Error("試し書きと見本の版が違います。");
    return {...pack,base:alt,tool:guide,hands:exchange.nib.hands};
  })().catch(e=>{practiceGalleryTask=null;throw e});
  return practiceGalleryTask;
}
async function galleryHand(key){
  if(pen.hands.has(key))return true;
  if(!tipsData.portfolio)return false;
  const {nib}=await twoLetters(),h=nib.hands.get(key);
  if(!h)return false;
  if(!pen.hands.has(key)){
    pen.hands.set(key,h);
    $("style").append(new Option(h.name,key));
  }
  return true;
}
async function actualCuts(record){
  const practice=!!record.detail;
  const {base,tool,hands,sources}=await (practice?practiceGallery():portfolio());
  const {c,face,layer,role}=record;
  const h=(hands||base.hands).get(face);
  if(!practice)await book.need([c]);
  const raw=practice?sources[c][+h.sans]:book.get(c,h.sans);
  const parts=contours(raw);
  const original={parts,layer,end:parts[layer].end};
  const target=contours([record.master]);
  const goal={parts:target,layer:record.part,end:target[record.part].end};
  function drawing(nib,expect){
    const threshold=intrinsicallySmooth(h)?1.01:.57;
    const d=designSlots(nib,h,raw,[],threshold);
    keepContacts(d,nib,h,raw,{threshold});
    const slot=d.cuts.findIndex(t=>t.layer===layer&&t.kind===role);
    if(slot<0)throw Error("筆端を対応付けられません。");
    const t=d.cuts[slot];
    const action=t.reason||(t.ok?"center":"guard");
    if(action!==expect)throw Error("作字時の処理が記録と違います。");
    return {parts,layer,end:t.ok?t.alt:t.end,slot,action};
  }
  const draft=drawing(base,record.previous);
  const move=drawing(tool,record.current);
  return {record,items:[original,draft,move,goal],h,slot:move.slot,practice};
}
function cardSet(group,ink){
  const {items,record:r,h}=group;
  const heads=group.practice?["元のKAGE","手本を移す","試し書きで補正","実際の活字"]:
    ["元のKAGE","原稿になじませる","手本を移す","実際の活字"];
  const note={aimed:"位置を補正",redrawn:"再生成",contact:"元に戻した",guard:"元に戻した",center:""};
  const box=frame(bounds(items.map(t=>registerTwin(t.end)),10),1.65);
  const cards=items.map((t,j)=>{
    const end=t.end,paint=ink?"var(--red)":"currentColor";
    const paths=t.parts.map((part,i)=>joined(part.main,i===t.layer?end:part.end));
    const full=svgBox(inkPath(paths)+(ink?inkPath([end],paint):""));
    const tip=svgBox(inkPath([registerTwin(end)],paint),box);
    const value=j===3?"比較の基準":"ずれ　"+r.scores[j].toFixed(1);
    const size=group.practice?'<div class="printSize">'+svgBox(inkPath(paths))+'</div>':"";
    const feature=["高さ","先端の位置","先端の位置","張り出し"][r.role];
    const amt=group.practice?'<div class="measure">'+feature+'　'+r.detail[j].toFixed(1)+'</div>':"";
    return '<figure><figcaption>'+heads[j]+'</figcaption><div class="actual">'+full+
      '</div><div class="terminal">'+tip+'</div>'+size+'<div class="cost"><span>'+value+
      '</span><small>'+(note[t.action]||"")+'</small></div>'+amt+'</figure>';
  }).join("");
  const kind=h.sans&&r.role===0?"横画の端":KINDS[r.role];
  const title='<div class="sampleHead"><b>'+r.font+'　「'+r.c+'」の'+kind+'</b><span>全'+r.total.toLocaleString("ja-JP")+
    'か所のうち、小さい方から'+r.rank.toLocaleString("ja-JP")+'番目</span></div>';
  return title+'<div class="sampleArt">'+cards+'</div>';
}
function reviseStudy(){
  const panel=document.querySelector("#study .metrics");
  const cells=[...panel.querySelectorAll("tr")];
  ["手本を移す","14.25","17.16","15.59","15.39","15.60"].forEach((s,i)=>{
    const row=cells[i];
    if(!i){row.cells[2].textContent="設定選択";row.cells[3].innerHTML="<span>なじませる</span><span>復元</span>"}
    const cell=document.createElement(i===0?"th":"td");
    if(i===0)cell.innerHTML="<span>手本を移す</span><span>転写</span>";else cell.textContent=s;
    row.append(cell);
  });
  panel.querySelector(".fine").textContent="全角1,000。切り口から先を曲線化前の97点で測った値です。設定選択はKAGEの129通りから手本16字で決めました。画の接触と曲線を調整し、整数に丸めた後の4種平均は「原稿になじませる」（復元）が18.33、「手本を移す」（転写）が16.05です。";
  const text=document.querySelectorAll("#study .story p");
  text[0].textContent="先端を消して同じ書体に戻す練習と、別の書体の同じ画に描き替える練習を比べました。どちらもKAGEの原稿に、手本16字から新しい筆端を描きます。";
  text[1].textContent="学習に使わなかった633字と6種類の手本から、615字、延べ10,692か所で対応が取れました。手本を移す練習では、特にはねの輪郭が近づきました。横画では、鱗の高さだけを比べると以前より外すこともあります。";
}
function startPortfolio(){
  reviseStudy();
  $("examples").hidden=$("gotoExamples").hidden=false;
  const choose=$("exampleFamily"),role=$("exampleKind"),rank=$("exampleRank");
  const start=$("exampleStart"),panel=$("examplePane"),area=$("exampleContent"),open=$("exampleOpen");
  const msg=$("exampleMessage"),ink=$("exampleInk");
  const study=$("practiceStart"),buttons=[start,study];
  study.hidden=$("gotoPractice").hidden=!tipsData.studies;
  $("practiceSummary").hidden=!tipsData.practice;
  let data,current,ticket=0,view=null,target=null;
  function redraw(){
    if(!current)return;
    area.innerHTML=cardSet(current,ink.checked);
    open.hidden=personal.has(current.record.c);
    const r=current.record,detail=$("exampleDetail");
    detail.hidden=!current.practice;
    if(current.practice){
      const change=r.scores[1]-r.scores[2];
      const direction=Math.abs(change)<.05?"変化は0.1未満です。":
        "実物とのずれが"+Math.abs(change).toFixed(1)+(change>0?"減りました。":"増えました。");
      const units=["高さは横画の上縁から上への張り出しです。","先端の位置は切り口の中心を通る左下向きの軸からのずれで、左上が正です。","先端の位置は切り口の中心を通る右下向きの軸からのずれで、左下が正です。","張り出しは縦画の左縁から左への距離です。"];
      detail.textContent="「手本を移す」と比べて、"+direction+units[r.role]+" 小さな字は24pxでの見え方です。";
    }
  }
  function currentIndex(){
    return data.findIndex(e=>e.face===choose.value&&e.role===+role.value&&e.quantile===+rank.value);
  }
  async function draw(index=currentIndex()){
    const num=++ticket;
    const r=data[index];
    if(!r)return;
    choose.value=r.face;role.value=String(r.role);rank.value=String(r.quantile);
    open.hidden=true;current=null;
    msg.textContent="見本を準備しています…";
    try{
      const example=await actualCuts(r);
      if(num!==ticket)return;
      current=example;msg.textContent="";redraw();
    }catch(e){if(num===ticket){area.replaceChildren();msg.textContent=e.message}}
  }
  async function launch(practice=false){
    const button=buttons[+practice],text=button.textContent;
    target=practice;const id=++ticket;
    buttons.forEach(b=>b.disabled=true);button.textContent="準備中…";
    try{
      const {records}=await (practice?practiceGallery():portfolio());
      if(id!==ticket)return;
      view=practice;
      $("exampleHelp").textContent=(practice?
        "試し書きで直した結果を「手本を移す」と比べます。追加の漢字とBIZ UDの4書体、48,674か所が対象です。":
        "「手本を移す」と「原稿になじませる」を比べます。最初の試験の6書体、10,692か所が対象です。")+
        "画種と書体ごとに、改善の小さい方から10%、50%、90%の例を選びました。生成案は対象の筆端だけを差し替えています。";
      press(buttons,b=>b===button);
      data=records;
      choose.replaceChildren();role.replaceChildren();
      for(const [f,label] of new Map(data.map(g=>[g.face,g.font])))choose.append(new Option(label,f));
      ["横画の右端",...KINDS.slice(1)].forEach((v,i)=>role.append(new Option(v,String(i))));
      panel.hidden=false;
      await draw(data.findIndex(r=>r.face==="BIZUDMincho-Bold"&&r.role===(practice?3:2)&&r.quantile===50));
      if(["#examples","#practice"].includes(location.hash))$("examples").scrollIntoView({block:"start"});
      else panel.scrollIntoView({block:"nearest"});
    }catch(e){msg.textContent=e.message;panel.hidden=false;notice(e.message)}
    finally{
      button.textContent=text;buttons.forEach(b=>b.disabled=false);
      if(target!==practice)launch(target);
    }
  }
  open.onclick=async()=>{
    const u=current;
    if(!u||personal.has(u.record.c))return;
    const {record:r}=u;
    try{await Promise.all([galleryHand(r.face),book.need(r.c)])}catch(e){msg.textContent=e.message;return}
    if(current!==u||personal.has(r.c))return;
    remember();
    state.key=r.face;state.c=r.c;state.transfer=true;state.practice=u.practice;
    selected=u.slot;
    const changed=state.weighted?.[entryId()];
    if(changed)delete state.weighted[entryId()];
    notice((changed?"見本と同じ太さに戻しました。「一つ戻す」で採用前の状態に戻せます。":"")+
      (state.edit[entryId()]?"保存中の編集を保ったまま、この字を開きました。":""));
    sync();$("editor").scrollIntoView({block:"start"});
  };
  start.onclick=()=>launch(false);
  study.onclick=()=>launch(true);
  for(const el of [choose,role,rank])el.onchange=()=>{if(data)draw()};
  ink.onchange=redraw;
  $("exampleBack").onclick=()=>draw((currentIndex()+data.length-1)%data.length);
  $("exampleNext").onclick=()=>draw((currentIndex()+1)%data.length);
  function visit(){
    if(location.hash!=="#examples"&&(location.hash!=="#practice"||!tipsData.studies))return;
    target=location.hash==="#practice";
    if(!start.disabled&&view!==target)launch(target);
  }
  addEventListener("hashchange",visit);requestAnimationFrame(visit);
}
