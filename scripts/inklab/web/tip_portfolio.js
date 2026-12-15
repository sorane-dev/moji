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
  const {base,tool}=await portfolio();
  const {c,face,layer,role}=record;
  const h=base.hands.get(face);
  await book.need([c]);
  const raw=book.get(c,h.sans);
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
  return {record,items:[original,draft,move,goal],h,slot:move.slot};
}
function cardSet(group,ink){
  const {items,record:r,h}=group;
  const heads=["元のKAGE","原稿になじませる","手本を移す","実際の活字"];
  const note={aimed:"位置を補正",redrawn:"再生成",contact:"元に戻した",guard:"元に戻した",center:""};
  const box=frame(bounds(items.map(t=>registerTwin(t.end)),10),1.65);
  const cards=items.map((t,j)=>{
    const end=t.end,paint=ink?"var(--red)":"currentColor";
    const paths=t.parts.map((part,i)=>joined(part.main,i===t.layer?end:part.end));
    const full=svgBox(inkPath(paths)+(ink?inkPath([end],paint):""));
    const tip=svgBox(inkPath([registerTwin(end)],paint),box);
    const value=j===3?"比較の基準":"ずれ　"+r.scores[j].toFixed(1);
    return '<figure><figcaption>'+heads[j]+'</figcaption><div class="actual">'+full+
      '</div><div class="terminal">'+tip+'</div><div class="cost"><span>'+value+
      '</span><small>'+(note[t.action]||"")+'</small></div></figure>';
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
  let data,current,ticket=0;
  function redraw(){
    if(!current)return;
    area.innerHTML=cardSet(current,ink.checked);
    open.hidden=personal.has(current.record.c);
  }
  function currentIndex(){
    return data.findIndex(e=>e.face===choose.value&&e.role===+role.value&&e.quantile===+rank.value);
  }
  async function draw(index=currentIndex()){
    const num=++ticket;
    const r=data[index];
    choose.value=r.face;role.value=String(r.role);rank.value=String(r.quantile);
    open.hidden=true;current=null;
    msg.textContent="見本を準備しています…";
    try{
      const example=await actualCuts(r);
      if(num!==ticket)return;
      current=example;msg.textContent="";redraw();
    }catch(e){if(num===ticket){area.replaceChildren();msg.textContent=e.message}}
  }
  async function launch(){
    start.disabled=true;start.textContent="生成器を読み込んでいます…";
    try{
      const {records}=await portfolio();
      data=records;
      choose.replaceChildren();role.replaceChildren();
      for(const [f,label] of new Map(data.map(g=>[g.face,g.font])))choose.append(new Option(label,f));
      ["横画の右端",...KINDS.slice(1)].forEach((v,i)=>role.append(new Option(v,String(i))));
      panel.hidden=false;start.hidden=true;
      await draw(data.findIndex(r=>r.face==="BIZUDMincho-Bold"&&r.role===2&&r.quantile===50));
      if(location.hash==="#examples")$("examples").scrollIntoView({block:"start"});
      else panel.scrollIntoView({block:"nearest"});
    }catch(e){start.textContent="もう一度開く";notice(e.message)}
    finally{start.disabled=false}
  }
  open.onclick=async()=>{
    const u=current;
    if(!u||personal.has(u.record.c))return;
    const {record:r}=u;
    await galleryHand(r.face);
    if(current!==u||personal.has(r.c))return;
    remember();
    state.key=r.face;state.c=r.c;state.transfer=true;
    selected=u.slot;
    notice(state.edit[entryId()]?"保存中の編集を保ったまま、この字を開きました。":"");
    sync();$("editor").scrollIntoView({block:"start"});
  };
  start.onclick=launch;
  for(const el of [choose,role,rank])el.onchange=()=>draw();
  ink.onchange=redraw;
  $("exampleBack").onclick=()=>draw((currentIndex()+data.length-1)%data.length);
  $("exampleNext").onclick=()=>draw((currentIndex()+1)%data.length);
  function visit(){
    if(location.hash==="#examples"&&!start.disabled&&!start.hidden)launch();
  }
  addEventListener("hashchange",visit);requestAnimationFrame(visit);
}
