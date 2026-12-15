"use strict";
// Repetitions come from the demonstrations. Normalized reference
// outlines are used only to estimate their spread, never as output.
let transferTool=null,transferPromise=null;
function measuringFrame(path,depth){
  const w=Math.max(path[0][1]*2,1),d=Math.max(depth,1);
  const p=path.map(([x,y])=>[x*180/d,y*50/w]);
  const measure=[0],out=[];
  for(let i=1;i<p.length;i++)measure.push(measure[i-1]+Math.hypot(p[i][0]-p[i-1][0],p[i][1]-p[i-1][1]));
  let j=0;
  for(let i=0;i<=96;i++){
    const v=i*measure[96]/96;
    while(j<95&&measure[j+1]<=v)j++;
    const f=(v-measure[j])/Math.max(1e-10,measure[j+1]-measure[j]);
    for(let k=0;k<2;k++)out.push(p[j][k]*(1-f)+p[j+1][k]*f);
  }
  return out;
}
function panelDispersion(nib,h,kind){
  const group=[];
  for(let p=0;p<h.refs.length;p+=56)if(h.refs[p+kind]===1){
    const depth=h.refs[p+6]*42+165,width=h.refs[p+7]*34+58;
    const path=nib.path(h.refs.subarray(p+16,p+56),depth,width);
    group.push(measuringFrame(path,depth));
  }
  if(group.length<4)return Infinity;
  const d=[];
  for(let i=0;i<group.length;i++)for(let j=0;j<i;j++){
    let sum=0;
    for(let q=0;q<194;q++)sum+=(group[i][q]-group[j][q])**2;
    d.push(Math.sqrt(sum/97));
  }
  d.sort((a,b)=>a-b);
  return (d[Math.floor(d.length/2)]+d[Math.floor((d.length-1)/2)])*.5;
}
function contextPrior(nib,mean,floor){
  const memo=new WeakMap();
  nib.prior=(h,kind,x,p)=>{
    if(!memo.has(h)){
      memo.set(h,KINDS.map((_,k)=>1/(1+(panelDispersion(nib,h,k)/floor)**2)));
    }
    const s=memo.get(h)[kind];
    if(!s)return;
    const avg=mean[kind];
    for(const j of [4,5,14,15])x[p+j]+=s*(avg[j]-x[p+j]);
    for(let j=16;j<464;j++)x[p+j]+=s*(avg[j]-x[p+j]);
  };
}
async function openTransfer(){
  if(!tipsData.transfer)throw Error("この版では別書体の学習は使えません。");
  const {file,data,sha}=tipsData.transfer;
  let bytes=data;
  if(file){
    const r=await fetch(file,{credentials:"omit"});
    if(!r.ok)throw Error("別書体で学習したモデルを読み込めません。");
    bytes=await r.arrayBuffer();
  }
  const raw=await unpress(bytes);
  if(crypto.subtle&&bytesHex(new Uint8Array(await crypto.subtle.digest("SHA-256",raw)))!==sha)
    throw Error("別書体で学習したモデルが一致しません。");
  const {net,mean,basis,floor}=JSON.parse(decodeText(raw));
  if(basis!==tipsData.basis)throw Error("手本を読み取る処理の版が違います。");
  const alt=await TipPen.create({...tipsData,net,hands:[]});
  contextPrior(alt,mean,floor);
  transferTool=alt;
  return alt;
}
async function ensureTransfer(){
  if(!transferPromise)transferPromise=openTransfer().catch(error=>{transferPromise=null;throw error});
  return transferPromise;
}
const generationMode=()=>state.practice?2:state.transfer?1:0;
const generationName=()=>["原稿になじませる","手本を移す","試し書きで補正"][generationMode()];
function chosenModel(){
  if(state.practice)return tipsData.practice.sha;
  return state.transfer?tipsData.transfer.sha:tipsData.weights;
}
function drawingTool(){
  if(state.practice&&practiceTool)return practiceTool;
  if(!state.transfer)return pen;
  if(!transferTool)throw Error("生成器を準備しています。");
  return transferTool;
}
function connectTransfer(){
  $("conditions").hidden=false;
  const buttons=$$("[data-transfer]");
  const note=$("generationNote");
  buttons[2].hidden=!tipsData.practice;
  events(buttons,async button=>{
    const mode=Number(button.dataset.transfer);
    if(mode===generationMode())return;
    for(const b of buttons)b.disabled=true;
    try{
      if(mode===2){
        note.textContent="手本の筆端を試し書きしています…";
        const practice=await ensurePractice();
        practice.coach(hand(),!!printedSource(state.c));
      }else if(mode){
        note.textContent="手本の特徴を移すモデルを準備しています…";
        await ensureTransfer();
      }
      remember();state.transfer=mode!==0;state.practice=mode===2;notice();sync();
    }catch(err){notice(err.message);reflectTransfer()}
    finally{for(const b of buttons)b.disabled=false}
  });
}
function reflectTransfer(){
  press($$("[data-transfer]"),b=>Number(b.dataset.transfer)===generationMode());
  if(state.practice){
    const paper=!!printedSource(state.c);
    const {fits}=practiceTool.coach(hand(),paper);
    const note=$("generationNote");
    if(!fits.some(Boolean)){
      note.textContent="対応する手本が不足しているので「手本を移す」で描いています。フォントから手本を取り直すと試し書きができます。";
      return;
    }
    const desc=fits.map((f,j)=>roleNames()[j]+(f?f.count+"か所":"は補正なし")).join("、");
    note.textContent=(paper?(hand().sans?"Noto ゴシック":"Noto 明朝"):"KAGE")+"で試し書き。"+desc+"。";
    return;
  }
  $("generationNote").textContent=state.transfer?
    "別の書体の同じ画から学習。手本で繰り返す形は、字による変化を抑えます。":
    "活字の先端を消し、周りの線から同じ書体の続きを描くように学習。";
}
