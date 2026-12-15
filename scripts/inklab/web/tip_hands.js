"use strict";
// This worker reads a few selected glyphs. It never installs the user's
// font in the browser, requests a URL, or reads font names and metadata.
const axes=[[1,0],[-.8,.6],[.8,.6],[0,1]];
const clamp=(x,lo,hi)=>Math.max(lo,Math.min(hi,x));

function openFace(core,file,index){
  if(!file.byteLength||file.byteLength>96*1024**2)throw Error("96 MiB以内のフォントを選んでください。");
  const addr=core.reserve(file.byteLength);
  if(!addr)throw Error("フォントを開けません。");
  new Uint8Array(core.memory.buffer,addr,file.byteLength).set(new Uint8Array(file));
  const faces=core.faces();
  if(!Number.isInteger(index)||index<0||index>=faces||index>=128)throw Error("その番号の書体がありません。");
  return faces;
}
function readFace(core,letter,index){
  const n=core.letter(letter.codePointAt(0),index);
  if(n===-1)throw Error("フォントを読めません。TTF・OTF・TTC・OTCのいずれかを選んでください。");
  if(n<0||n>60000)throw Error("複雑な輪郭または異常な座標を含むため読めません。");
  if(!n)return [];
  const ops=new Float64Array(core.memory.buffer,core.offset(),n),sets=[];
  for(let j=0;j<n;){
    const k=ops[j++];
    if(k===0){
      sets.push([ops[j++],ops[j++]]);
    }else{
      if((k!==1&&k!==3)||j+k*2>n||!sets.length)throw Error("輪郭の区間を確認してください。");
      sets.at(-1).push(k,...ops.subarray(j,j+2*k));j+=k*2;
    }
  }
  const rows=sets.filter(p=>p.length>=5).map(p=>pointRing(readRing(p),0)).filter(r=>r.points.length>2);
  let largest=0,flip=false;
  for(const r of rows){
    let l=Infinity,u=Infinity,d=-Infinity,h=-Infinity;
    for(const [x,y] of r.points){l=Math.min(l,x);u=Math.min(u,y);d=Math.max(d,x);h=Math.max(h,y)}
    const size=(d-l)*(h-u);
    if(size>largest){largest=size;flip=r.area>0}
  }
  return flip?rows.map(r=>pointRing(r.curves.reverse().map(s=>s.reverse()),0)):rows;
}
function tangentOf(segment,d){
  const v=d===1?segment:segment.slice().reverse();
  for(let j=1;j<v.length;j++){
    const delta=vectorTo(v[0],v[j]);
    const m=separation(v[0],v[j]);
    if(m>1e-5)return delta.map(x=>d*x/m);
  }
  return [0,0];
}
function readFeature(r,t){
  // Evaluate the open arc prospectively between the same two exact
  // intersections that determine the query. Record discontinuities
  // before any principal-component projection.
  const n=r.curves.length,stop=t.hi<=t.lo?t.hi+n:t.hi;
  const coords=[ringPoint(r,t.lo)],times=[t.lo];
  for(const step of [0,n]){
    for(let j=0;j<r.points.length;j++){
      const x=step+r.times[j];
      if(x<=t.lo||x>=stop)continue;
      coords.push(r.points[j]);times.push(x);
    }
  }
  coords.push(ringPoint(r,t.hi));times.push(stop);
  const d=[0];
  for(let j=1;j<coords.length;j++)d.push(d.at(-1)+separation(coords[j-1],coords[j]));
  const total=d.at(-1);
  if(!(total>1))throw Error("筆端が短すぎます。");
  for(let j=0;j<d.length;j++)d[j]*=96/total;
  const arc=[],line=[],turns=[],axis=axes[t.kind];
  let i=0,w=0;
  for(let j=0;j<=96;j++){
    while(i+2<d.length&&d[i+1]<=j)i++;
    const p=atPoint(coords[i],coords[i+1],clamp((j-d[i])/Math.max(1e-10,d[i+1]-d[i]),0,1));
    arc.push(localAxes(vectorTo(t.f,p),axis));
    if(j===96){line.push(line.at(-1));break}
    while(w+2<d.length&&d[w+1]<=j+.5)w++;
    line.push(+(r.curves[Math.floor(times[w])%n].length===2));
  }
  for(let j=1;j+1<times.length;j++){
    const x=times[j];
    if(!Number.isInteger(x))continue;
    const [a,b]=tangentOf(r.curves[(x+n-1)%n],-1);
    // Collapsed Beziers have no tangent. Bridge them once at the last
    // non-empty incoming span. atan2(+0,-0) otherwise invents a half turn.
    if(!a&&!b)continue;
    let [u,v]=tangentOf(r.curves[x%n],1);
    for(let next=x+1;!u&&!v&&next<stop;next++)
      [u,v]=tangentOf(r.curves[next%n],1);
    if(!u&&!v)continue;
    const theta=Math.atan2(a*v-b*u,a*u+b*v);
    if(Math.abs(theta)>=.4)turns.push([d[j],theta,...localAxes(vectorTo(t.f,coords[j]),axis),
      ...localAxes([a,b],axis),...localAxes([u,v],axis)]);
  }
  return {arc,line,turns,mid:atPoint(coords[0],coords.at(-1),.5).map((v,j)=>
    v+axis[j]*arc[48][0]+(j===0?-axis[1]:axis[0])*arc[48][1])};
}
function findSamples(rings,hints){
  const found=[];
  let budget=0;
  for(const [k,axis] of axes.entries()){
    const guides=hints.filter(t=>t[1]===k);
    if(!guides.length)continue;
    for(const [i,r] of rings.entries()){
      const local=r.points.map(p=>localAxes(p,axis)),n=local.length;
      for(let peak=0;peak<n;peak++){
        if(local[(peak+n-1)%n][0]>=local[peak][0]||local[(peak+1)%n][0]>local[peak][0])continue;
        const [x,y]=r.points[peak];
        let best=Infinity,g;
        for(const hint of guides){
          const d=Math.hypot(x-hint[2],y-hint[3]);
          if(d<best){g=hint;best=d}
        }
        if(k===3)best=Math.hypot(Math.max(0,Math.abs(x+88-g[2])-62),y-32-g[3]);
        if(best>=155||g[4]<83)continue;
        for(const [j,depth] of depthMenu[k].entries()){
          if(++budget>6000)throw Error("輪郭が複雑すぎるため筆端を選べません。");
          const cut=cutInput(r,i,k,peak,local,depth);
          if(!cut)continue;
          found.push({...cut,stroke:g[0],score:best+j*9,...readFeature(r,cut)});
          break;
        }
      }
    }
  }
  const chosen=[];
  for(const t of found.sort((a,b)=>a.score-b.score)){
    if(!chosen.some(v=>v.stroke===t.stroke||separation(v.mid,t.mid)<55))chosen.push(t);
  }
  return chosen.sort((a,b)=>a.stroke-b.stroke);
}
function scanFace(core,index,guides){
  const samples=[],seen=[];
  for(const c of Object.keys(guides).sort()){
    const rings=readFace(core,c,index);
    if(!rings.length)continue;
    seen.push(c);
    for(const {kind,stroke,arc,f,line,turns} of findSamples(rings,guides[c][1])){
      samples.push({c,stroke,kind,f,arc,line,turns});
    }
  }
  return {seen,samples};
}
self.onmessage=async e=>{
  try{
    const {file,wasm,index,guides}=e.data;
    const core=(await WebAssembly.instantiate(wasm,{})).instance.exports;
    const faces=file?openFace(core,file,index):1;
    if(e.data.controls){postMessage({faces,rows:readPrinted(core,e.data)});return}
    const result=scanFace(core,index,guides);
    if(e.data.weigh&&typeof measureCard==="function"){
      try{result.mass=measureCard(core,index)}catch{result.mass=null}
    }
    postMessage({faces,...result});
  }catch(e){
    postMessage({error:e instanceof WebAssembly.RuntimeError?"フォントを読み込めません。ファイルを確認してください。":String(e.message||e)});
  }
};
