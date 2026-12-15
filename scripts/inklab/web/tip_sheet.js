"use strict";
// A filled print contour often carries several terminal strokes. Split it
// cyclically, keeping the native lines and cubic control points throughout.
function readSavedLoops(source){
  if(!Array.isArray(source)||!source.length||source.length>200)throw Error("原稿の輪郭数が不正です。");
  let length=0;
  return source.map(path=>{
    if(!Array.isArray(path)||path.length<5||(length+=path.length)>60000||
      !path.every(n=>Number.isFinite(n)&&Math.abs(n)<=4096)||path[0]!==path.at(-2)||path[1]!==path.at(-1))
      throw Error("原稿の輪郭を確認してください。");
    let j=2;
    while(j<path.length){
      const op=path[j++];
      if(op!==1&&op!==3)throw Error("原稿に未対応の曲線があります。");
      j+=2*op;
    }
    if(j!==path.length)throw Error("原稿の区間が足りません。");
    const r=pointRing(readRing(path),0);
    if(r.points.length<=2)throw Error("原稿の輪郭が小さすぎます。");
    return r;
  });
}
function takeInterval(r,lo,hi){
  const path=ringInterval(r,lo,hi);
  if(!path.length)throw Error("二つの切り口が重なっています。");
  [path[0],path[1]]=ringPoint(r,lo);
  [path[path.length-2],path[path.length-1]]=ringPoint(r,hi);
  return path;
}
function describeOutline(rings,model){
  const {sites,candidates}=locateTips(rings,model);
  const layers=rings.map(r=>({full:takeInterval(r,0,r.curves.length),spans:[]}));
  const ends=[];
  const ordered=sites.sort((a,b)=>a.layer-b.layer||a.lo-b.lo);
  if(ordered.length>99)throw Error("一つの字に筆端が多すぎます。");
  for(const [i,t] of ordered.entries()){
    const r=rings[t.layer];
    const original=takeInterval(r,t.lo,t.hi);
    const rest=takeInterval(r,t.hi,t.lo);
    layers[t.layer].spans.push({i,lo:t.lo,hi:t.hi});
    ends.push([t.layer,t.kind,t.f,t.ink,rest,original,t.confidence]);
  }
  for(const [j,layer] of layers.entries()){
    for(const [k,span] of layer.spans.entries()){
      const next=layer.spans[(k+1)%layer.spans.length];
      span.bridge=takeInterval(rings[j],ordered[span.i].hi,ordered[next.i].lo);
    }
  }
  return {native:true,0:layers,1:ends,scanned:candidates.length};
}
function readPrinted(pen,e){
  const {files,letters,controls,index}=e;
  const model={score:readSelector(controls.buffer,controls.layers),cut:controls.cut};
  const load=files?files.map(([c,source])=>[c,readSavedLoops(source)]):
    letters.map(c=>[c,readFace(pen,c,index)]);
  const rows=[];
  for(const [c,rings] of load){
    if(!rings.length)throw Error("字形を読めません。"+c+"　このフォントに収録されているか確認してください。");
    rows.push([c,describeOutline(rings,model)]);
  }
  return rows;
}
