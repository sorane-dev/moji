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
// This worker has no network or DOM dependencies. Its only input is
// the in-memory wasm module and the text the user chose to load.
const axes=[[1,0],[-.8,.6],[.8,.6],[0,1]];
const clamp=(x,lo,hi)=>Math.max(lo,Math.min(hi,x));
function paintInput(pen,text){
  const input=new TextEncoder().encode(text);
  if(input.byteLength>131072)throw Error("一字の記述は128 KiBまでです。");
  const start=pen.reserve(input.byteLength);
  new Uint8Array(pen.memory.buffer,start,input.byteLength).set(input);
  const result=pen.render(),size=pen.count();
  if(!size||size>4*1024*1024)throw Error("展開後の輪郭が複雑すぎます。");
  const packet=JSON.parse(new TextDecoder().decode(new Uint8Array(pen.memory.buffer,result,size)));
  if(packet.error)throw Error(packet.error);
  return {id:packet.id,sources:packet.sources,count:packet.strokes.length,
    row:[readStrokes(packet.strokes,false),readStrokes(packet.strokes,true)]};
}
self.onmessage=async event=>{
  try{
    const {wasm,files}=event.data;
    const pen=(await WebAssembly.instantiate(wasm,{})).instance.exports;
    const rows=[];
    for(const [c,text] of files){
      rows.push([c,{text,...paintInput(pen,text)}]);
    }
    postMessage({rows});
  }catch(e){
    postMessage({error:e instanceof WebAssembly.RuntimeError?"骨格を展開できません。記法と座標を確認してください。":String(e.message||e)});
  }
};
