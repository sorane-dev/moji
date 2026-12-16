"use strict";
// Locate a pair of true intersections with a seam on the *new* outline.
// A line has two controls, a cubic has four. Never use the flattened
// points as the retained drawing. They serve only to find candidates.
const depthMenu=[[180,155,134,110,92,207,233],[187,151,115],[184,146,115],[166,139,111,194,222]];
const atPoint=(a,b,t)=>[a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t];
const separation=(p,q)=>Math.hypot(p[0]-q[0],p[1]-q[1]);
const vectorTo=(p,q)=>[q[0]-p[0],q[1]-p[1]];
function arcHalves(seg,t){
  const a=atPoint(seg[0],seg[1],t);
  if(seg.length===2)return [[seg[0],a],[a,seg[1]]];
  const b=atPoint(seg[1],seg[2],t),c=atPoint(seg[2],seg[3],t);
  const d=atPoint(a,b,t),e=atPoint(b,c,t),f=atPoint(d,e,t);
  return [[seg[0],a,d,f],[f,e,c,seg[3]]];
}
function traceArc(seg,t){
  if(seg.length===2)return atPoint(seg[0],seg[1],t);
  const u=1-t;
  return [0,1].map(k=>u**3*seg[0][k]+3*u*u*t*seg[1][k]+3*u*t*t*seg[2][k]+t**3*seg[3][k]);
}
function readRing(p){
  const curves=[];
  let q=p.slice(0,2);
  for(let i=2;i<p.length;){
    const n=p[i++],v=[q];
    if(n!==1&&n!==3)throw Error("未対応の輪郭です。");
    for(let j=0;j<n;j++,i+=2)v.push(p.slice(i,i+2));
    if(n>1||separation(q,v.at(-1))>.0001)curves.push(v);
    q=v.at(-1);
  }
  return curves;
}
function pointRing(curves,owner){
  const points=[],times=[];
  let area=0;
  for(const [i,s] of curves.entries()){
    const m=s.length===2?1:10;
    for(let j=0;j<m;j++){
      points.push(traceArc(s,j/m));
      times.push(i+j/m);
    }
  }
  times.push(curves.length);
  for(let i=0;i<points.length;i++){
    const p=points[i],q=points[(i+1)%points.length];
    area+=p[0]*q[1]-p[1]*q[0];
  }
  return {curves,points,times,owner,area};
}
function inputRings(loops,owner){
  let rows=loops.map(p=>pointRing(readRing(p),owner)).filter(p=>p.points.length>2&&Math.abs(p.area)>.0001);
  if(!rows.length)throw Error((owner+1)+"画目に墨の領域がありません。");
  const outer=rows.reduce((a,b)=>Math.abs(a.area)>Math.abs(b.area)?a:b);
  if(outer.area>0)rows=rows.map(p=>pointRing(p.curves.reverse().map(s=>s.reverse()),owner));
  return rows;
}
function ringInterval({curves},start,end){
  const n=curves.length;
  if(end<=start)end+=n;
  const out=[];
  for(let i=Math.floor(start);i<end;i++){
    const a=Math.max(0,start-i),b=Math.min(1,end-i);
    if(b-a<1e-10)continue;
    let segment=curves[i%n];
    if(b<1)segment=arcHalves(segment,b)[0];
    if(a>0)segment=arcHalves(segment,a/b)[1];
    if(!out.length)out.push(...segment[0]);
    out.push(segment.length-1,...segment.slice(1).flat());
  }
  return out;
}
function packRing(path){
  if(path.length<5||!path.every(Number.isFinite))throw Error("切り口の形を確認してください。");
  const q=path.slice(0,2).map(v=>Math.round(v*16)),out=q.slice();
  for(let i=2;i<path.length;){
    const n=path[i++];out.push(n);
    for(let j=0;j<n*2;j++,i++){
      const pos=Math.round(path[i]*16);
      out.push(pos-q[j%2]);q[j%2]=pos;
    }
  }
  return out;
}
function localAxes([x,y],[a,b]){
  return [a*x+b*y,a*y-b*x];
}
function hitOnEdge(r,index,axis,gate){
  const n=r.points.length,j=(index+n)%n;
  const u=localAxes(r.points[j],axis)[0],v=localAxes(r.points[(j+1)%n],axis)[0];
  let lo=r.times[j],hi=r.times[j+1];
  const k=Math.floor(lo),seg=r.curves[k];
  let t=lo+(hi-lo)*clamp((gate-u)/(v-u),0,1);
  if(seg.length===4){
    for(let i=0;i<14;i++){
      if((localAxes(traceArc(seg,t-k),axis)[0]-gate)*(v-u)>0)hi=t;
      else lo=t;
      t=(lo+hi)*.5;
    }
  }
  return t;
}
function ringPoint(r,t){
  const n=Math.floor(t);
  return traceArc(r.curves[n%r.curves.length],t-n);
}
function intoTip(r,t,sgn,axis){
  const i=Math.floor(t),p=r.curves[i%r.curves.length],s=t-i;
  let move=vectorTo(p[0],p[1]);
  if(p.length===4){
    move=traceArc([move,atPoint(move,vectorTo(p[1],p[2]),2/3),
      atPoint(vectorTo(p[2],p[3]),vectorTo(p[1],p[2]),2/3),vectorTo(p[2],p[3])],s);
  }
  const d=Math.max(.0001,Math.hypot(...move));
  return localAxes(move,axis).map(x=>x*sgn/d);
}
function cutInput(r,layer,kind,peak,uv,depth){
  const n=uv.length,gate=uv[peak][0]-depth,axis=axes[kind];
  let left=peak,right=peak;
  while(left>peak-n&&uv[(left+n)%n][0]>gate)left--;
  while(right<peak+n&&uv[right%n][0]>gate)right++;
  if(right-left>=n)return;
  function lineAt(j,k){
    const a=uv[(j+n)%n],b=uv[(k+n)%n];
    return a[1]+(gate-a[0])*(b[1]-a[1])/(b[0]-a[0]);
  }
  const a=lineAt(left,left+1),b=lineAt(right,right-1),width=a-b;
  if(width<[10,11,15,21][kind]||width>[152,160,187,172][kind])return;
  let min=Infinity,max=-Infinity,span=0,prev=[gate,a];
  const mid=(a+b)*.5;
  for(let i=left+1;i<right;i++){
    const p=uv[(i+n)%n];
    if(p[0]>uv[peak][0]+.01)return;
    min=Math.min(min,p[1]-mid);max=Math.max(max,p[1]-mid);
    span+=separation(prev,p);prev=p;
  }
  span+=separation(prev,[gate,b]);
  const offset=Math.abs(uv[peak][1]-mid);
  if(kind===0&&(max>width*.5+29||min< -205||offset>width*.5+38))return;
  if((kind===1||kind===2)&&(Math.max(Math.abs(min),Math.abs(max))>(kind===1?128:145)||offset>.66*depth))return;
  if(kind===3&&(max<Math.max(width*.73,72)||min< -width*.5-43||max>330||offset>255))return;
  if(span>2*depth+[389,225,295,670][kind])return;
  for(let i=0;i<n;i++){
    if(i===(left+n)%n||i===(right-1)%n)continue;
    if((uv[i][0]>gate)!==(uv[(i+1)%n][0]>gate)){
      const v=lineAt(i,i+1);
      if(v>b&&v<a)return;
    }
  }
  const lo=hitOnEdge(r,left,axis,gate);
  const hi=hitOnEdge(r,right-1,axis,gate);
  const p=ringPoint(r,lo),q=ringPoint(r,hi);
  const w=localAxes(vectorTo(q,p),axis)[1];
  const h=intoTip(r,lo,1,axis),k=intoTip(r,hi,-1,axis);
  if(Math.min(h[0],k[0])<[.89,.44,.36,.78][kind])return;
  if(Math.max(Math.abs(h[1]),Math.abs(k[1]))>[.32,1,1,.51][kind])return;
  const f=[...atPoint(p,q,.5),depth,w,...h,...k];
  if(!f.every(Number.isFinite)||!(w>0&&w<200))return;
  return {layer,kind,lo,hi,f};
}

function findEnd(loops,offset,hint){
  if(!hint)return;
  const [k,x,y]=hint,axis=axes[k];
  let best=null;
  for(const [i,r] of loops.entries()){
    const use=r.points.map(p=>localAxes(p,axis)),n=use.length;
    for(let peak=0;peak<n;peak++){
      if(use[(peak+n-1)%n][0]>=use[peak][0]||use[(peak+1)%n][0]>use[peak][0])continue;
      const p=r.points[peak];
      const d=k===3?Math.hypot(Math.max(0,Math.abs(p[0]+88-x)-62),p[1]-32-y):separation(p,[x,y]);
      if(d>=155||best&&d>=best.score)continue;
      for(const [j,depth] of depthMenu[k].entries()){
        const t=cutInput(r,i+offset,k,peak,use,depth);
        if(!t)continue;
        if(!best||d+9*j<best.score)best={...t,score:d+9*j};
        break;
      }
    }
  }
  return best;
}
// Rasterise the cut-only observation. Sum strokes by union and rings of
// a single stroke by parity. Position row boundaries on 1/16 subpixels.
// The reference extractor uses a separately implemented OpenCV raster.
function sampleInk(groups,map){
  const pixels=new Uint8Array(96*96);
  function touch(x,y){
    if(x>=0&&y>=0&&x<96&&y<96)pixels[x+96*y]=1;
  }
  function segment(x0,y0,x1,y1){
    const a=Math.round(x0),b=Math.round(y0),c=Math.round(x1),d=Math.round(y1);
    const m=Math.max(Math.abs(c-a),Math.abs(d-b));
    if(!m){touch(a,b);return}
    for(let i=0;i<=m;i++)touch(Math.round(a+i*(c-a)/m),Math.round(b+i*(d-b)/m));
  }
  for(const group of groups){
    const cross=new Array(96);
    for(const line of group){
      const q=line.map(p=>map(p).map(x=>Math.round(x*1536-8)/16));
      for(let j=0;j<q.length;j++){
        let [x,y]=q[j],[u,v]=q[(j+1)%q.length];
        if(y>v){[x,y,u,v]=[u,v,x,y]}
        if(y>=96||v< -1)continue;
        if(Math.max(x,u)>=-1&&Math.min(x,u)<96)segment(x,y,u,v);
        const top=Math.round(y),bottom=Math.round(v);
        for(let r=Math.max(0,top);r<Math.min(bottom,96);r++){
          const level=cross[r]??=[];
          level.push(x+(r-top)/(bottom-top)*(u-x));
        }
      }
    }
    for(let r=0;r<96;r++){
      if(!cross[r])continue;
      const line=cross[r].sort((a,b)=>a-b);
      for(let j=1;j<line.length;j+=2){
        const from=Math.max(0,Math.ceil(line[j-1])),to=Math.min(96,Math.floor(line[j])+1);
        if(to>from)pixels.fill(1,r*96+from,r*96+to);
      }
    }
  }
  const values=new Uint8Array(1024);
  for(let y=0;y<32;y++)for(let x=0;x<32;x++){
    let s=0;
    for(let j=0;j<3;j++)for(let i=0;i<3;i++)s+=pixels[(y*3+j)*96+x*3+i];
    values[y*32+x]=Math.round(s*255/9);
  }
  return values;
}
function observeCut(rings,end){
  const {layer,lo,hi,kind,f}=end,groups=[];
  for(let i=0;i<rings.length;i++){
    const r=rings[i];
    let v=r.points;
    if(i===layer){
      const keep=(a,b)=>r.points.filter((_,j)=>r.times[j]>a&&r.times[j]<b);
      v=[ringPoint(r,hi),...(lo<hi?[...keep(hi,Infinity),...keep(-1,lo)]:keep(hi,lo)),ringPoint(r,lo)];
    }
    if(!groups[r.owner])groups[r.owner]=[];
    groups[r.owner].push(v);
  }
  const small=sampleInk(groups,([u,v])=>{
    const [a,b]=localAxes([u-f[0],v-f[1]],axes[kind]);
    return [(a-85)/550+.5,b/550+.5];
  });
  const page=sampleInk(groups,([u,v])=>[u/1000,v/1000]);
  const pixels=[];
  for(const [img,size] of [[small,2],[page,4]]){
    for(let r=0;r<32;r+=size)for(let c=0;c<32;c+=size){
      let total=0;
      for(let j=0;j<size;j++)for(let i=0;i<size;i++)total+=img[(r+j)*32+c+i];
      pixels.push(Math.round(total/(size*size)));
    }
  }
  for(const img of [small,page])for(const rows of [false,true])for(let i=0;i<32;i++){
    let total=0;
    for(let j=0;j<32;j++)total+=img[rows?i*32+j:j*32+i];
    pixels.push(Math.round(total/32));
  }
  return pixels;
}
function readStrokes(strokes,sans){
  const rings=[],ends=[],inputs=[],owners=new Map();
  for(const [n,s] of strokes.entries()){
    const paths=inputRings(s[1+Number(sans)],n);
    const t=findEnd(paths,rings.length,s[0]);
    if(t){ends.push(t);owners.set(t.layer,t)}
    rings.push(...paths);
  }
  if(ends.length>96||rings.length>192)throw Error("画または輪郭が多すぎます。");
  const parts=rings.map((r,i)=>{
    const cut=owners.get(i);
    if(!cut)return [r.owner,packRing(ringInterval(r,0,r.curves.length))];
    return [r.owner,packRing(ringInterval(r,cut.hi,cut.lo)),packRing(ringInterval(r,cut.lo,cut.hi))];
  });
  for(const t of ends){
    inputs.push([t.layer,t.kind,t.f.map(v=>Math.round(v*1e5)/1e5),observeCut(rings,t)]);
  }
  return [parts,inputs];
}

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

"use strict";
// No character ID, guide, exemplar font name or pen engine is consulted
// when proposing possible cut locations on a continuous outline.
function candidatesForOutline(rings){
  const found=[],seen=new Set();
  let budget=0;
  for(const [layer,r] of rings.entries()){
    for(const [kind,axis] of axes.entries()){
      const uv=r.points.map(p=>localAxes(p,axis)),n=uv.length;
      for(let i=0;i<n;i++){
        if(uv[(i+n-1)%n][0]>=uv[i][0]||uv[(i+1)%n][0]>uv[i][0])continue;
        for(const [rank,depth] of depthMenu[kind].entries()){
          if(++budget>18000)throw Error("筆端の候補が多すぎます。");
          const t=cutInput(r,layer,kind,i,uv,depth);
          if(!t)continue;
          const key=keyForCut(t);
          if(seen.has(key))break;
          seen.add(key);
          const feat=readFeature(r,t);
          found.push({...t,rank,peak:r.points[i],...feat});
          break;
        }
      }
    }
  }
  return found;
}
function keyForCut(t){
  return [t.layer,t.kind,t.lo,t.hi].join("|");
}
function sharesOutline(a,b,n){
  if(a.layer!==b.layer)return false;
  const span=t=>(t.hi-t.lo+n)%n;
  return (b.lo-a.lo+n)%n<span(a)+1e-7||(a.lo-b.lo+n)%n<span(b)+1e-7;
}

// Follow each shoulder back into the retained contour. Curvature before
// the apparent terminal distinguishes a real sweep from a long side of
// an unrelated stroke that happens to project in the same direction.
function stemTrace(r,t,axis,origin,sign){
  const n=r.curves.length;
  const path=[ringPoint(r,t)];
  for(const jump of [0,n*sign]){
    for(let i=0;i<r.points.length;i++){
      const j=sign>0?i:r.points.length-1-i;
      const gap=(r.times[j]+jump-t)*sign;
      if(gap>0&&gap<n)path.push(r.points[j]);
    }
  }
  path.push(path[0]);
  const f=[];
  let index=1,s=0;
  for(const dist of [4,9,16,25,36,52,72,95,125,163,210,267,330,400]){
    let step=separation(path[index-1],path[index]);
    while(index+1<path.length&&s+step<dist){
      s+=step;index++;step=separation(path[index-1],path[index]);
    }
    const p=atPoint(path[index-1],path[index],clamp((dist-s)/(step||1),0,1));
    f.push(...localAxes(vectorTo(origin,p),axis).map(x=>x/(24+dist)));
  }
  return f;
}
function outlineFeature(rings,t,candidates){
  const r=rings[t.layer];
  const k=t.kind,axis=axes[k];
  const [x,y,d,w,a,b,c,e]=t.f;
  const meta=[+(k===0),+(k===1),+(k===2),+(k===3),(x-500)/320,(y-500)/320,(d-160)/60,(w-60)/60,
    (a-1)*2,b,(c-1)*2,e,(t.peak[0]-500)/360,(t.peak[1]-500)/360,t.rank/4,Math.log(1+rings.length)/3];
  const visible=[];
  for(let j=0;j<=96;j+=3)visible.push(t.arc[j][0]/200,t.arc[j][1]/120);
  const from=stemTrace(r,t.lo,axis,t.f,-1),to=stemTrace(r,t.hi,axis,t.f,+1);
  const rivals=[0,0,0,0,0,0];
  for(const q of candidates){
    if(t===q)continue;
    if(sharesOutline(t,q,r.curves.length)){
      rivals[q.kind]+=1;
      if(q.rank<t.rank)rivals[4]++;
    }
    if(q.layer===t.layer)rivals[5]+=.125;
  }
  const shape=meta.concat(visible,from,to,rivals).map(v=>clamp(v,-5,5));
  if(shape.length!==144)throw Error("候補の寸法が一致しません。");
  return shape;
}

function readSelector(buffer,architecture){
  const mean=new Float32Array(buffer,0,592),scale=new Float32Array(buffer,592*4,592);
  let start=592*8;
  const layers=architecture.map(([d,h,s])=>{
    const bias=new Float32Array(buffer,start,d);start+=4*d;
    const q=new Int16Array(buffer,start,h*d);start+=2*h*d;
    const weight=Float32Array.from(q,w=>w*s);
    return {bias,weight,d,h};
  });
  if(start!==buffer.byteLength)throw Error("先端の選択器を読み取れません。");
  return x=>{
    if(x.length!==592)throw Error("輪郭と候補の寸法が異なります。");
    let v=Float32Array.from(x,(u,i)=>clamp((u-mean[i])*scale[i],-5,5));
    for(const {bias,weight,d,h} of layers){
      if(v.length!==h)throw Error("候補を選択できません。");
      const next=new Float32Array(d);
      for(let i=0;i<d;i++){
        let z=bias[i],at=i*h;
        for(let j=0;j<h;j++)z+=weight[at+j]*v[j];
        next[i]=d===1?1/(1+Math.exp(-z)):z/(1+Math.exp(-z));
      }
      v=next;
    }
    return v[0];
  };
}
function locateTips(rings,model){
  const candidates=candidatesForOutline(rings);
  if(candidates.length>256)throw Error("輪郭が複雑で候補を絞れません。");
  for(const t of candidates){
    t.ink=observeCut(rings,t);
    t.confidence=model.score(outlineFeature(rings,t,candidates).concat(t.ink));
    t.auto=t.confidence>=model.cut[t.kind];
    if(!Number.isFinite(t.confidence))throw Error("輪郭を読み取れません。");
  }
  candidates.sort((a,b)=>b.confidence-a.confidence);
  const sites=[];
  for(const t of candidates){
    if(!t.auto)continue;
    if(sites.some(v=>sharesOutline(v,t,rings[v.layer].curves.length)||separation(t.mid,v.mid)<55))continue;
    sites.push(t);
  }
  return {sites,candidates};
}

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

"use strict";
// 64-pixel proof at 8 vertical samples per row. Integrate non-zero
// winding exactly along each scan line, including counters and overlaps.
function pressProof(rings){
  const mask=new Float64Array(4096),slices=Array.from({length:512},()=>[]);
  const unit=64/1000;
  for(const ring of rings){
    const pts=ring.points;
    for(let i=0;i<pts.length;i++){
      const a=pts[i],b=pts[(i+1)%pts.length];
      let x=unit*a[0],y=8*unit*a[1],u=unit*b[0],v=8*unit*b[1];
      const sign=v>y?1:-1;
      if(v<y){[x,u]=[u,x];[y,v]=[v,y]}
      const lo=Math.max(0,Math.ceil(y-.5)),hi=Math.min(512,Math.ceil(v-.5));
      for(let j=lo;j<hi;j++)slices[j].push([x+(u-x)*(j+.5-y)/(v-y),sign]);
    }
  }
  for(let i=0;i<slices.length;i++){
    let count=0,left=0;
    for(const [x,sign] of slices[i].sort((a,b)=>a[0]-b[0])){
      if(count){
        for(let j=Math.max(0,Math.floor(left));j<Math.min(64,x);j++)
          mask[(i>>3)*64+j]+=(Math.min(x,j+1)-Math.max(j,left))*.125;
      }
      left=x;count+=sign;
    }
  }
  return mask;
}
function measureCard(core,index){
  const a=[];
  for(const c of "一三川井口日中土大山青春海朝語機"){
    const rings=readFace(core,c,index);
    if(!rings.length)return null;
    a.push(pressProof(rings));
  }
  const width=(id,lo,hi,v)=>{
    const entries=[];
    for(let j=lo;j<hi;j++){
      let total=0;
      for(let k=0;k<64;k++)total+=a[id][v?j*64+k:k*64+j];
      entries.push(total);
    }
    entries.sort((x,y)=>x-y);
    return .5*(entries[entries.length>>1]+entries[(entries.length-1)>>1]);
  };
  const v=width(2,14,44,true)/3*.65+width(4,17,44,true)/2*.35;
  const h=width(0,14,45,false)*.25+width(1,16,45,false)/3*.75;
  const mass=(lo,hi)=>a.slice(lo,hi).reduce((s,x)=>s+x.reduce((r,q)=>r+q,0),0)/(4096*(hi-lo));
  const card=[v,h,mass(0,3),mass(3,10),mass(10,16)].map(t=>+t.toFixed(7));
  return card.every((x,i)=>Number.isFinite(x)&&x>0&&x<=(i<2?30:1))?card:null;
}
