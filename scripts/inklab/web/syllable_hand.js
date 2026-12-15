let handTiles={},penLabel="き",tool="draw",writingStroke=null;
function openHand(c){
  handTiles={...reference.samples};
  penLabel=(c&&packed.observed.includes(c))?c:
    (packed.observed.includes(letter)?letter:"き");
  el("paper").value=penLabel;
  el("fontGroup").value=planState.set;
  el("handModal").showModal();
  switchPaper(penLabel);
}
function handList(){
  paintMask("chosen",handTiles,switchPaper,penLabel);
  show("handTotal",Object.keys(handTiles).length+"字");
  el("removeInk").disabled=!handTiles[penLabel];
  el("useHand").disabled=!Object.keys(handTiles).length;
}
function switchPaper(c){
  penLabel=c;el("paper").value=c;
  const ctx=el("sketch").getContext("2d");
  ctx.clearRect(0,0,512,512);
  if(handTiles[c])ctx.drawImage(sampleCanvas(handTiles[c]),0,0,512,512);
  show("handMessage","");handList();
}
function chooseTool(mode){
  tool=mode;
  active(el("writePen"),mode==="draw");active(el("erasePen"),mode==="erase");
}
function strokeEvent(e){
  const canvas=el("sketch"),ctx=canvas.getContext("2d"),rect=canvas.getBoundingClientRect();
  const u=(e.clientX-rect.left)*512/rect.width,v=(e.clientY-rect.top)*512/rect.height;
  const p=e.pointerType==="pen"&&e.pressure>0?.34+e.pressure*1.1:1;
  const size=+el("nib").value*4*(tool==="erase"?2:p);
  ctx.lineCap="round";ctx.lineJoin="round";ctx.strokeStyle=ctx.fillStyle="#192a2c";
  ctx.globalCompositeOperation=tool==="erase"?"destination-out":"source-over";
  if(writingStroke){
    ctx.lineWidth=size;ctx.beginPath();ctx.moveTo(writingStroke.u,writingStroke.v);ctx.lineTo(u,v);ctx.stroke();
  }else{
    ctx.beginPath();ctx.arc(u,v,size/2,0,2*Math.PI);ctx.fill();
  }
  ctx.globalCompositeOperation="source-over";
  writingStroke={u,v,id:e.pointerId};
  show("handMessage","「この字を使う」で手本に加えます。");
}
function alphaOf(canvas){
  const ctx=canvas.getContext("2d");
  const v=ctx.getImageData(0,0,128,128).data;
  return Uint8Array.from({length:16384},(_,j)=>v[4*j+3]);
}
function reducePaper(){
  const target=tag("canvas");target.width=target.height=128;
  const ctx=target.getContext("2d");ctx.imageSmoothingQuality="high";
  ctx.drawImage(el("sketch"),0,0,128,128);return alphaOf(target);
}
async function useFont(file){
  if(!file||!file.size||file.size>64*1024*1024)throw Error("64 MB 以内のフォントを選んでください。");
  const chars=el("fontGroup").value==="current"?penLabel:packed.samples[el("fontGroup").value];
  show("handMessage","読み込んでいます…");
  const src=await file.arrayBuffer(),name="Sample"+Math.floor(performance.now()*1000);
  const font=new FontFace(name,src);
  try{await font.load()}catch{throw Error("このフォントを開けません。単体の TTF または OTF をお試しください。")}
  document.fonts.add(font);
  const canvas=tag("canvas");canvas.width=canvas.height=128;
  const ctx=canvas.getContext("2d",{willReadFrequently:true});
  const changed={},omitted=[];
  function render(c,tail){
    ctx.clearRect(0,0,128,128);ctx.font="128px "+name+", "+tail;ctx.fillStyle="black";
    ctx.textAlign="center";ctx.textBaseline="alphabetic";
    ctx.fillText(c,64,113);return alphaOf(canvas);
  }
  try{
    for(const c of chars){
      // Different fallback families help flag absent glyphs. Always leave
      // the proof visible since fallback can coincide on some systems.
      const x=render(c,"serif"),y=render(c,"sans-serif");
      if(!x.every((v,i)=>v===y[i])){omitted.push(c);continue}
      try{studio.read(c,x);changed[c]=x}catch{omitted.push(c)}
    }
  }finally{document.fonts.delete(font)}
  if(!el("handModal").open)return;
  if(!Object.keys(changed).length)throw Error("有効な字が見つかりませんでした。");
  Object.assign(handTiles,changed);switchPaper(Object.keys(changed)[0]);
  show("handMessage",Object.keys(changed).length+"字を追加しました。"+(omitted.length?"読み飛ばした字　"+omitted.join(" "):"一覧を確認してください。"));
}
function bindHand(){
  el("editHand").onclick=()=>run(()=>openHand());
  for(const c of packed.observed)el("paper").add(new Option(c+"　"+codeName(c),c));
  el("paper").onchange=()=>switchPaper(el("paper").value);
  el("writePen").onclick=()=>chooseTool("draw");
  el("erasePen").onclick=()=>chooseTool("erase");
  el("nib").oninput=()=>show("nibWidth",el("nib").value);
  const canvas=el("sketch");
  el("clearInk").onclick=()=>{canvas.getContext("2d").clearRect(0,0,512,512);chooseTool("draw")};
  canvas.onpointerdown=e=>{
    if(!e.isPrimary||e.button!==0)return;
    canvas.setPointerCapture(e.pointerId);strokeEvent(e);
  };
  canvas.onpointermove=e=>{
    if(writingStroke?.id!==e.pointerId)return;
    const batch=e.getCoalescedEvents?.();
    if(batch?.length)for(const v of batch)strokeEvent(v);else strokeEvent(e);
  };
  canvas.onpointercancel=canvas.onpointerup=canvas.onlostpointercapture=()=>{writingStroke=null};
  el("addInk").onclick=()=>run(()=>{
    const a=reducePaper();
    studio.read(penLabel,a);handTiles[penLabel]=a;handList();show("handMessage","「"+penLabel+"」を手本に加えました。");
  });
  el("emptyHand").onclick=()=>{handTiles={};switchPaper(penLabel)};
  el("removeInk").onclick=()=>{delete handTiles[penLabel];switchPaper(penLabel)};
  el("fontLoad").onclick=()=>el("fontFile").click();
  el("fontFile").onchange=e=>{
    const file=e.target.files[0];e.target.value="";
    if(file)run(()=>useFont(file));
  };
  el("useHand").onclick=()=>run(()=>{
    revisePage(s=>{s.custom={...handTiles}},"自分の手本を反映しました。保存する編集データにはこの手本の画素が含まれます。",true);
    el("handModal").close();
  });
}
