"use strict";
function printSlots(pen,h,raw,seeds,threshold){
  const parts=raw[0],marks=raw[1];
  const cuts=marks.map(([layer,kind,f,ink,main,end,confidence],i)=>({
    layer,kind,f,main,end,confidence,stroke:i,seed:seeds[i]||0
  }));
  for(const use of [false,true]){
    const ids=cuts.flatMap((t,i)=>!!t.seed===use?[i]:[]);
    if(!ids.length)continue;
    const queries=ids.map(i=>queryFor(marks[i],cuts[i].seed));
    const points=pen.infer(h,queries,use?8:0);
    const output=pen.polish(h,queries,points,threshold);
    for(const [j,i] of ids.entries()){
      Object.assign(cuts[i],{base:points[j]},splice(marks[i],output[j],cuts[i].main));
    }
  }
  return {parts,cuts,native:true};
}
function writtenPaths(plan,enabled){
  return plan.parts.map(({full,spans})=>{
    const used=spans.filter(({i})=>enabled(i)&&plan.cuts[i].ok);
    if(!used.length)return full;
    const path=[];
    for(const [j,part] of used.entries()){
      const {i,hi}=part,after=used[(j+1)%used.length];
      const t=plan.cuts[i],end=t.alt;
      let bridge=part.bridge;
      // Retain the unsplit source controls around every inactive end.
      // Splitting a short cubic can introduce backtracking on the OTF grid.
      if(used.length!==spans.length){
        bridge=retainedPath(full,hi,after.lo);
        if(bridge.length<5)throw Error("原稿の区間が足りません。");
        const next=plan.cuts[after.i].alt;
        bridge[0]=end.at(-2);bridge[1]=end.at(-1);
        bridge[bridge.length-2]=next[0];bridge[bridge.length-1]=next[1];
      }
      if(!path.length)path.push(end[0],end[1]);
      if(path.at(-2)!==end[0]||path.at(-1)!==end[1]||
        end.at(-2)!==bridge[0]||end.at(-1)!==bridge[1])throw Error("切り口をつなげません。");
      path.push(...end.slice(2),...bridge.slice(2));
    }
    if(path.at(-2)!==path[0]||path.at(-1)!==path[1])throw Error("輪郭が閉じていません。");
    return path;
  });
}
function outlineMark(raw){
  const result=raw[0].map(item=>item.full);
  if(result.some(p=>p.length<5||!p.every(Number.isFinite)))throw Error("原稿に無効な点があります。");
  return result;
}
function ownDraft(c,raw){
  const source=outlineMark(raw),stamp=JSON.stringify(source);
  const match=tipsData.papers?.find(p=>p.rows.some(([ch,data])=>ch===c&&JSON.stringify(data)===stamp));
  return [c,{type:"outline",row:[raw,raw],id:match?.label||"輪郭原稿",bundled:!!match,count:raw[0].length,source}];
}
function isPrivate(c){
  const n=c.codePointAt(0);
  return n>=0xe000&&n<=0xf8ff||n>=0xf0000;
}
function ownsMaterial(selection){
  return state.key==="local"||selection.some(c=>personal.has(c)&&!personal.get(c).bundled);
}
function outlineFiles(files=personal){
  return Array.from(files).filter(([c,v])=>v.type==="outline").map(([c,v])=>[c,v.source]);
}
function printedSource(c){
  return personal.get(c)?.type==="outline";
}
function validateCollection(files){
  if(files.size>portLimit)throw Error("原稿は骨格と輪郭を合わせて16字まで登録できます。");
  checkFiles(ownFiles(files));
  const body=JSON.stringify(outlineFiles(files));
  if(body.length>1200000)throw Error("輪郭を読み込む字数を減らしてください。");
}
async function loadPrinted(file,letters,index=0,saved=null){
  const reader=tipsData.reader,detector=tipsData.finder;
  if(!reader||!detector)throw Error("この版では輪郭を読めません。");
  if(file&&(!file.size||file.size>96*1024**2))throw Error("96 MiB以内のフォントを選んでください。");
  if(saved){
    if(!Array.isArray(saved)||!saved.length||saved.length>portLimit||JSON.stringify(saved).length>1200000)
      throw Error("輪郭の記録が大きすぎます。");
    if(saved.some(v=>!Array.isArray(v)||v.length!==2||typeof v[0]!=="string"||assignment(v[0])!==v[0]))
      throw Error("輪郭の文字番号を確認してください。");
    letters=saved.map(([c])=>c);
  }
  if(!letters.length||letters.length>portLimit||new Set(letters).size!==letters.length)throw Error("1字から16字まで指定してください。");
  const [wasm,weights,bytes]=await Promise.all([unpress(reader.wasm),unpress(detector.data),file?.arrayBuffer()]);
  const controls={layers:detector.layers,buffer:weights,cut:detector.cut};
  const src=reader.worker?new URL(reader.worker,document.baseURI):
    URL.createObjectURL(new Blob([await unpress(reader.script)],{type:"text/javascript"}));
  let worker,timer;
  try{
    worker=new Worker(src);
    const payload=await new Promise((resolve,reject)=>{
      timer=setTimeout(()=>reject(Error("輪郭の読み取りに時間がかかったため中断しました。")),12500+500*letters.length);
      worker.onerror=e=>{e.preventDefault();reject(Error("輪郭の読み取りを開始できません。"))};
      worker.onmessage=e=>e.data.error?reject(Error(e.data.error)):resolve(e.data);
      worker.postMessage({wasm,file:bytes,files:saved,letters,index,controls},bytes?[wasm,weights,bytes]:[wasm,weights]);
    });
    return {faces:payload.faces,files:new Map(payload.rows.map(([c,raw])=>ownDraft(c,raw)))};
  }finally{
    clearTimeout(timer);worker?.terminate();
    if(!reader.worker)URL.revokeObjectURL(src);
  }
}
