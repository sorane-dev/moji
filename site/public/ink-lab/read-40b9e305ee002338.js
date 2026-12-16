"use strict";
// Stored paths consist of [x,y,n,...n points]. The first two values
// are absolute. All following coordinates are increments at 1/16 em-unit.
function openArc(program){
  let [x,y]=program,j=2;
  const p=[x/16,y/16];
  while(j<program.length){
    const op=program[j++];
    if(op!==1&&op!==3)throw Error("輪郭を読めません。");
    p.push(op);
    for(let k=0;k<op;k++){
      x+=program[j++];y+=program[j++];
      p.push(x/16,y/16);
    }
  }
  return p;
}
function transformArc(path,fn){
  const dest=fn(path[0],path[1]);
  for(let i=2;i<path.length;){
    const n=path[i++];
    dest.push(n);
    for(let k=0;k<n;k++,i+=2)dest.push(...fn(path[i],path[i+1]));
  }
  return dest;
}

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
// tip_press_data.describe and tip_press_model.Press, one letter per call.
// No IDs or graph ordering are part of the attention keys.
const clamp=(n,lo,hi)=>Math.max(lo,Math.min(hi,n));
const axes=[[1,0],[-.8,.6],[.8,.6],[0,1]];
const unbase64=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
function signalVectors(lines){
  const n=lines.length;
  let total=0;
  const p=lines.map(([kind,head,tail,xyz])=>{
    const lo=[0,1].map(k=>Math.min(...xyz.map(v=>v[k]))),hi=[0,1].map(k=>Math.max(...xyz.map(v=>v[k])));
    const mid=lo.map((v,k)=>(v+hi[k])/2),span=lo.map((v,k)=>hi[k]-v);
    const diff=vectorTo(xyz[0],xyz.at(-1)),norm=Math.hypot(...diff),u=diff.map(v=>v/Math.max(.001,norm));
    const arc=xyz.slice(1).reduce((s,v,i)=>s+separation(v,xyz[i]),0);
    total+=arc;
    const features=[
      ...[0,1,2,3,4,5].map(j=>Number(j===kind)),
      ...[0,7,12,32].map(j=>Number(j===Math.abs(head)%100)),
      ...[0,4,7,8,13,32].map(j=>Number(j===Math.abs(tail)%100)),
      ...[0,3,6].flatMap(j=>xyz[j].map(x=>x*2-1)),...u,...u.map(Math.abs),...span,norm,arc
    ];
    return {mid,lo,hi,u,features};
  });
  const x=p.map(v=>new Float32Array([...v.features,total/3.5-1,n/12-1]));
  const e=p.map((a,i)=>p.map((b,j)=>{
    const rel=vectorTo(a.mid,b.mid);
    const gap=a.lo.map((v,k)=>Math.max(v,b.lo[k])-Math.min(a.hi[k],b.hi[k]));
    return new Float32Array([...rel.map(t=>t*2),...rel.map(t=>Math.abs(t)*2),
      ...rel.map(t=>clamp(t*8,-1,1)),...gap.map(t=>clamp(t*8,-1,1)),
      ...gap.map(t=>Math.exp(-11*Math.max(t,0))),...a.u.map((v,k)=>v*b.u[k]),Number(i===j)]);
  }));
  return {x,e,centers:p.map(v=>v.mid)};
}
function pressNet(raw){
  const weights={};
  for(const [key,[shape,data]] of Object.entries(raw)){
    const row=new Float32Array(unbase64(data).buffer);
    if(shape.reduce((n,d)=>n*d,1)!==row.length||!row.every(Number.isFinite))throw Error("太さのモデルが不正です。");
    weights[key]=row;
  }
  function linear(name,input,add,activate=false){
    const m=weights[name+".weight"],out=weights[name+".bias"].slice();
    if(m.length!==out.length*input.length)throw Error("太さのモデルの形式が違います。");
    for(let i=0,t=0;i<out.length;i++){
      let s=out[i];
      for(let k=0;k<input.length;k++)s+=m[t++]*input[k];
      if(add)s+=add[i];
      out[i]=activate?s/(1+Math.exp(-s)):s;
    }
    return out;
  }
  const feed=(name,x,add)=>linear(name+".2",linear(name+".0",x,null,true),add);
  function combine(name,x,e,bias,offset){
    const z=x.map(row=>linear(name+".linear",row));
    return x.map((v,i)=>{
      const vec=new Float32Array(116),att=new Float64Array(x.length);
      for(let h=0;h<4;h++){
        const base=h*16;
        let best=-Infinity;
        for(let j=0;j<x.length;j++){
          let dot=0;
          for(let k=base;k<base+16;k++)dot+=z[i][k]*z[j][64+k];
          att[j]=dot/4+bias[i][j][offset+h];
          best=Math.max(best,att[j]);
        }
        let sum=0;
        for(let j=0;j<x.length;j++)sum+=att[j]=Math.exp(att[j]-best);
        for(let j=0;j<x.length;j++){
          const ratio=att[j]/sum;
          for(let k=base;k<base+16;k++)vec[k]+=z[j][128+k]*ratio;
          for(let k=0;k<13;k++)vec[64+13*h+k]+=e[i][j][k]*ratio;
        }
      }
      const y=linear(name+".out",vec,v);
      const mean=y.reduce((s,k)=>s+k,0)/64;
      const scale=1/Math.sqrt(y.reduce((s,k)=>s+(k-mean)**2,0)/64+.00001);
      const a=weights[name+".norm.weight"],b=weights[name+".norm.bias"];
      const t=y.map((k,j)=>(k-mean)*scale*a[j]+b[j]);
      return feed(name+".ff",t,t);
    });
  }
  return (lines,card)=>{
    if(card.length!==8||!card.every(x=>Number.isFinite(x)&&Math.abs(x)<=8))throw Error("太さの手本を確認してください。");
    const {x,e,centers}=signalVectors(lines);
    const cardInput=linear("prints",card);
    const bias=e.map(row=>row.map(v=>feed("edges",v)));
    let h=x.map(row=>linear("body",row,cardInput));
    h=combine("first",h,e,bias,0);h=combine("next",h,e,bias,4);
    const adjustments=h.map(row=>Array.from(feed("last",row),(v,j)=>j<2?
      clamp(.78*card[j]+.48*v,-.32-.28*card[7],1.85):j<4?Math.tanh(v*.48)*.035:Math.tanh(v*.5)*.13));
    return {centers,adjustments};
  };
}
function pressModule(core,text,sans=false,levels=0){
  const bytes=new TextEncoder().encode(text);
  if(bytes.length>131072)throw Error("一字の記述は128 KiBまでです。");
  const ptr=core.reserve(bytes.length);
  new Uint8Array(core.memory.buffer,ptr,bytes.length).set(bytes);
  const start=core.stocks(+sans,levels),size=core.count();
  if(!size||size>10*1024*1024)throw Error("輪郭が複雑すぎます。");
  const value=JSON.parse(new TextDecoder().decode(new Uint8Array(core.memory.buffer,start,size)));
  if(value.error)throw Error(value.error);
  return value;
}

"use strict";
// Visibility of a junction differs between fonts. Optional preservation
// checks each pair of contours both in the vector and on the OTF grid.
// This check is separate from the sealed estimate and from the blind deck.
function contactOutline(path,grid,epsilon=.035){
  const p=grid?path.map(Math.round):path;
  const x=[p[0]],y=[p[1]];
  let ax=p[0],ay=p[1],bx=ax,by=ay;
  function end(u,v){
    ax=Math.min(ax,u);ay=Math.min(ay,v);
    bx=Math.max(bx,u);by=Math.max(by,v);
    x.push(u);y.push(v);
  }
  function cubic(x0,y0,x1,y1,x2,y2,x3,y3,d){
    const ux=3*x1-2*x0-x3,uy=3*y1-2*y0-y3;
    const vx=3*x2-2*x3-x0,vy=3*y2-2*y3-y0;
    // de Casteljau subdivision at t=.5, with a conservative error bound
    // in thousandths of the em square.
    if(d>=10||Math.max(ux*ux,vx*vx)+Math.max(uy*uy,vy*vy)<epsilon){end(x3,y3);return}
    const a=(x0+x1)/2,b=(y0+y1)/2,c=(x1+x2)/2,e=(y1+y2)/2;
    const f=(x2+x3)/2,g=(y2+y3)/2,h=(a+c)/2,i=(b+e)/2;
    const j=(c+f)/2,k=(e+g)/2,l=(h+j)/2,m=(i+k)/2;
    cubic(x0,y0,a,b,h,i,l,m,d+1);
    cubic(l,m,j,k,f,g,x3,y3,d+1);
  }
  for(let i=2;i<p.length;){
    if(p[i++]===1){end(p[i],p[i+1]);i+=2}
    else{cubic(x.at(-1),y.at(-1),p[i],p[i+1],p[i+2],p[i+3],p[i+4],p[i+5],0);i+=6}
  }
  return {x,y,ax,ay,bx,by,path:p};
}
// Integrate common ink by splitting at vertices and segment crossings.
// On each resulting open y interval the width is linear. The midpoint
// therefore integrates that strip exactly for these flattened simple rings.
// Saturation speeds up tests that only need a lower bound on broad contacts.
function contactSpans(shape,y,edges){
  edges.length=0;
  const {x:xs,y:ys}=shape;
  for(let i=1;i<ys.length;i++){
    const a=ys[i-1],b=ys[i];
    if((a>y)===(b>y))continue;
    const x=xs[i-1]+(y-a)/(b-a)*(xs[i]-xs[i-1]);
    let j=edges.length;
    while(j&&edges[j-1]>x){edges[j]=edges[j-1];j--}
    edges[j]=x;
  }
}
function contactArea(a,b){
  const lo=Math.max(a.ay,b.ay),hi=Math.min(a.by,b.by);
  if(lo>=hi||a.ax>=b.bx||b.ax>=a.bx)return 0;
  const split=[lo,hi],left=[],right=[];
  for(const h of [a,b]){
    for(let j=1;j<h.y.length;j++)if(h.y[j]>lo&&h.y[j]<hi)split.push(h.y[j]);
  }
  for(let i=1;i<a.x.length;i++){
    const x=a.x[i-1],y=a.y[i-1],u=a.x[i],v=a.y[i];
    const l=Math.min(x,u),r=Math.max(x,u),t=Math.min(y,v),z=Math.max(y,v);
    if(l>b.bx||r<b.ax||t>=hi||z<=lo||y===v)continue;
    const dx=u-x,dy=v-y;
    for(let j=1;j<b.x.length;j++){
      const p=b.x[j-1],q=b.y[j-1],k=b.x[j],m=b.y[j];
      if(l>Math.max(p,k)||r<Math.min(p,k)||t>=Math.max(q,m)||z<=Math.min(q,m)||q===m)continue;
      const du=k-p,dv=m-q;
      const det=dx*dv-dy*du;
      if(Math.abs(det)<1e-11)continue;
      const s=((p-x)*dv-(q-y)*du)/det;
      const h=((p-x)*dy-(q-y)*dx)/det;
      if(s>0&&s<1&&h>0&&h<1)split.push(y+s*dy);
    }
  }
  split.sort((x,y)=>x-y);
  let ink=0;
  for(let j=1;j<split.length;j++){
    const len=split[j]-split[j-1];if(len<=1e-8)continue;
    const level=split[j]-.5*len;
    contactSpans(a,level,left);
    contactSpans(b,level,right);
    let k=0,m=0;
    while(k+1<left.length&&m+1<right.length){
      const low=Math.max(left[k],right[m]),high=Math.min(left[k+1],right[m+1]);
      ink+=Math.max(0,high-low)*len;
      if(ink>=128)return 128;
      if(left[k+1]<right[m+1])k+=2;
      else m+=2;
    }
  }
  return ink;
}
function gapBound(a,b){
  return Math.max(a.ax-b.bx,b.ax-a.bx,a.ay-b.by,b.ay-a.by);
}
function contactLevel(a,b){
  // Positive numbers are overlapping areas. Negative numbers are
  // distances through the paper, saturated above 10 em units.
  if(gapBound(a,b)>=10)return -10;
  let area=contactArea(a,b);
  if(area>.018&&area<.94){
    // Only near the area threshold, refine BOTH curves. The stroke
    // shapes don't depend on the measurements made by the audit.
    a.fine??=contactOutline(a.path,false,.00009);
    b.fine??=contactOutline(b.path,false,.00009);
    area=contactArea(a.fine,b.fine);
  }
  if(area>0)return area;
  let distance2=100;
  for(const h of [a,b]){
    const q=h===a?b:a;
    for(let i=1;i<h.x.length;i++){
      const x=h.x[i],y=h.y[i];
      if(x<q.ax-10||x>q.bx+10||y<q.ay-10||y>q.by+10)continue;
      for(let j=1;j<q.x.length;j++){
        const p=q.x[j-1],r=q.y[j-1],u=q.x[j],v=q.y[j];
        if(Math.max(Math.min(p,u)-x,x-Math.max(p,u),Math.min(r,v)-y,y-Math.max(r,v))>=10)continue;
        const dx=u-p,dy=v-r;
        const t=clamp(((x-p)*dx+(y-r)*dy)/(dx*dx+dy*dy||1),0,1);
        distance2=Math.min(distance2,(p+t*dx-x)**2+(r+t*dy-y)**2);
      }
    }
  }
  return -Math.sqrt(distance2);
}
function contactPass(want,have){
  if(Math.abs(want-have)<.001)return true;
  if(want>.25)return have>=Math.max(.65,want*.31);
  if(want<0)return have<=want*.48;
  return have<=.12;
}

"use strict";
// A tentative clearance estimate for the continuous projection. Final
// decisions use the packed curves separately on both editor and CFF grids.
function nearWalls(s,t){
  let d=200*200,axis=[0,0];
  for(const [u,v,sgn] of [[s,t,1],[t,s,-1]]){
    for(let i=1;i<u.x.length;i++){
      const x=u.x[i],y=u.y[i];
      const out=Math.max(0,v.ax-x,x-v.bx,v.ay-y,y-v.by);
      if(out*out>=d)continue;
      for(let j=1;j<v.x.length;j++){
        const a=v.x[j-1],b=v.y[j-1],m=v.x[j],n=v.y[j];
        const far=Math.max(0,Math.min(a,m)-x,x-Math.max(a,m),Math.min(b,n)-y,y-Math.max(b,n));
        if(far*far>=d)continue;
        const dx=m-a,dy=n-b;
        const k=clamp(((x-a)*dx+(y-b)*dy)/(dx*dx+dy*dy||1),0,1);
        const q=a+k*dx-x,r=b+k*dy-y,newD=q*q+r*r;
        if(newD<d){d=newD;axis=[q*sgn,r*sgn]}
      }
    }
  }
  const gap=Math.sqrt(d);
  return [-gap,...axis.map(v=>v/(gap||1))];
}
function clearance(a,b){
  let best=[-200,0,0];
  for(const h of a)for(const v of b){
    if(gapBound(h,v)>=-best[0]&&best[0]<0)continue;
    const area=contactArea(h,v);
    const level=area>.25?[Math.sqrt(area)*1.3,0,0]:nearWalls(h,v);
    if(level[0]>best[0])best=level;
  }
  return best;
}
function projectPress(first,end,motion=24,gap=18){
  const n=first.length,rows=[];
  // Each row involves only two strokes, even in a large character.
  function constraint(a,b,indices){
    const length=Math.hypot(...a);
    if(length<1e-7)return;
    rows.push([indices,a.map(x=>x/length),b/length,0]);
  }
  for(let i=0;i<n;i++)for(let j=0;j<i;j++){
    const u=first[i],v=first[j],p=end[i],q=end[j];
    if(u.every(h=>v.every(w=>gapBound(h,w)>150)))continue;
    const old=clearance(u,v),goal=clearance(p,q),a=clearance(u,q)[0],b=clearance(p,v)[0];
    const s=old[0],t=goal[0],sign=s>0?-1:1;
    const margin=s>0?Math.min(s*.6,6):Math.max(s*.48,-gap);
    if(Math.max(...[s,t,a,b].map(x=>sign*(x-margin))) < -2*motion)continue;
    const [,dx,dy]=s<0?old:t<0?goal:[0,0,0];
    const l=(t-a+b-s)*.5,r=(t-b+a-s)*.5;
    constraint([l,dx*motion,dy*motion,r,-dx*motion,-dy*motion].map(x=>x*sign),
      (margin-s-l-r)*sign,[3*i,3*i+1,3*i+2,3*j,3*j+1,3*j+2]);
  }
  for(let i=0;i<n*3;i++){
    constraint([1],i%3?1:0,[i]);constraint([-1],1,[i]);
  }
  const z=new Float64Array(n*3);
  for(let pass=0;pass<80;pass++){
    let high=0;
    for(const row of rows){
      const [index,a,b,dual]=row;
      let step=-b;
      for(let i=0;i<a.length;i++)step+=a[i]*z[index[i]];
      step=Math.max(-dual,step);
      if(Math.abs(step)<1e-5)continue;
      for(let i=0;i<a.length;i++)z[index[i]]-=step*a[i];
      row[3]+=step;high=Math.max(high,Math.abs(step));
    }
    if(high<.0001)break;
  }
  const out=first.map((_,i)=>[clamp(z[3*i]+1,0,1),
    clamp(z[3*i+1],-1,1)*motion,clamp(z[3*i+2],-1,1)*motion]);
  const rate=out.reduce((s,q)=>s+q[0],0)/n;
  for(const q of out)q[0]*=.9+.1*rate;
  return out;
}
function strokeLevels(a,b){
  const value=[-10,-10];
  for(let k=0;k<2;k++)for(const u of a)for(const v of b){
    if(gapBound(u[k],v[k])<10)value[k]=Math.max(value[k],contactLevel(u[k],v[k]));
  }
  return value;
}
function keepOpening(want,have){
  // Preserve the side of the 0.25 area threshold, and leave room on paper.
  if(Math.abs(want-have)<1e-6)return true;
  // Very short tangencies can fall on opposite sides of the area
  // threshold under independent cubic intersection algorithms.
  if(Math.abs(want-.25)<=.05)return false;
  if(want>.25)return have>Math.max(.45,Math.min(7,want*.46));
  if(want<0)return have<=want*.90;
  return have<=.12;
}
function originalStrokes(raw,n){
  const rows=Array.from({length:n},()=>[]);
  for(const [index,main,other] of raw[0]){
    const path=openArc(main);
    if(other)path.push(...openArc(other).slice(2));
    rows[index].push(path);
  }
  return rows;
}

"use strict";
// A Web Worker receives only locally selected geometry and the signed
// installation's model. It never fetches or uploads a font.
function pressSlice(program){
  const p=openArc(program[1]);
  if(program[2])p.push(...openArc(program[2]).slice(2));
  return [contactOutline(p,false),contactOutline(p,true)];
}
function sourceParts(raw,n){
  const parts=Array.from({length:n},()=>({programs:[],rings:[],hits:[],labels:[]}));
  const slots=new Map(raw[1].map(t=>[t[0],t]));
  for(const [j,row] of raw[0].entries()){
    const i=row[0],data=parts[i],p=openArc(row[1]);
    if(!data)throw Error("骨格と原稿の画数が違います。");
    const curve=readRing(p);
    if(row[2]){
      const [,kind,f]=slots.get(j),lo=curve.length;
      curve.push(...readRing(openArc(row[2])));
      data.labels.push({layer:data.rings.length,lo,hi:curve.length,kind,f: Array.from(f)});
    }
    data.programs.push(row);
    data.rings.push(pointRing(curve,i));
    data.hits.push(pressSlice(row));
  }
  return parts;
}
function pressPart(paths,stroke,hint){
  const rings=inputRings(paths,stroke);
  const cut=findEnd(rings,0,hint);
  const programs=rings.map((r,i)=>cut&&i===cut.layer?
    [stroke,packRing(ringInterval(r,cut.hi,cut.lo)),packRing(ringInterval(r,cut.lo,cut.hi))]:
    [stroke,packRing(ringInterval(r,0,r.curves.length))]);
  return {rings,programs,labels:cut?[cut]:[],hits:programs.map(pressSlice)};
}
function pressUnite(states){
  const inputs=[],parts=[],all=[],labels=[];
  for(const group of states){
    for(const mark of group.labels)labels.push({...mark,layer:mark.layer+all.length});
    all.push(...group.rings);parts.push(...group.programs);
  }
  if(labels.length>96||all.length>192)throw Error("画または輪郭が多すぎます。");
  for(const t of labels)inputs.push([t.layer,t.kind,t.f.map(v=>Math.round(v*1e5)/1e5),observeCut(all,t)]);
  return [parts,inputs];
}
function formDraft(core,model,card,text,raw,extent=1){
  const lines=pressModule(core,text);
  const {adjustments,centers}=model(lines,card),n=lines.length,levels=8;
  const shifts=adjustments.map(a=>a.map(v=>v*extent));
  const layers=pressModule(core,JSON.stringify(shifts.map(v=>v.slice(0,2))),!!card[7],levels);
  if(!raw)raw=readStrokes(lines.map((s,i)=>[s[4],layers[0][i]]),false);
  const start=sourceParts(raw,n);
  const base=originalStrokes(raw,n);
  const move=(i,k,x=0,y=0)=>{
    const [, ,dx,dy,sx,sy]=shifts[i],t=k/levels,[cx,cy]=centers[i];
    const original=layers[k][i]||layers[0][i];
    return original.map(p=>transformArc(p,(u,v)=>[
      u+x+t*(dx*1000+(u-cx*1000)*sx),
      v+y+t*(dy*1000+(v-cy*1000)*sy)
    ]));
  };
  const rough=list=>list.map(p=>contactOutline(p,false,4));
  const steps=projectPress(base.map(rough),base.map((p,i)=>rough(move(i,levels))));
  const init=steps.map(q=>Math.round(q[0]*levels));
  const active=init.map(k=>Math.max(1,k));
  const left=active.slice(),cache=start.slice(),used=active.map(()=>-1),before=new Map();
  let phase=0,states;
  while(true){
    states=lines.map((s,i)=>{
      const k=Math.min(left[i],init[i]);
      if(left[i]===0)return start[i];
      if(used[i]!==left[i]){
        const t=left[i]/active[i];
        try{
          const paths=move(i,k,steps[i][1]*t,steps[i][2]*t);
          const candidate=pressPart(paths,i,s[4]);
          if(k&&!layers[k][i])return null;
          // Keep the same selectable stroke and the same role, even
          // when its best fitting seam depth needs to change.
          if(start[i].labels.length!==candidate.labels.length||
             candidate.labels.some((r,j)=>r.kind!==start[i].labels[j].kind))return null;
          cache[i]=candidate;used[i]=left[i];
        }catch(err){return null}
      }
      return cache[i];
    });
    const reject=new Set();
    for(let i=0;i<n;i++){
      if(!states[i]){reject.add(i);continue}
      for(let j=0;j<i;j++){
        if(!states[j]||(!left[i]&&!left[j]))continue;
        const key=i*n+j;
        if(!before.has(key))before.set(key,strokeLevels(start[i].hits,start[j].hits));
        const after=strokeLevels(states[i].hits,states[j].hits);
        if(!before.get(key).every((q,b)=>keepOpening(q,after[b]))){
          if(left[i])reject.add(i);
          if(left[j])reject.add(j);
        }
      }
    }
    if(!reject.size)break;
    if(phase++>=levels*n)throw Error("空きの調整が収まりません。");
    for(const i of reject)left[i]--;
  }
  const strength=left.map((k,i)=>Math.min(k,init[i]));
  const moved=left.filter((k,i)=>Math.hypot(steps[i][1],steps[i][2])*k/active[i]>.5).length;
  const exact=left.every(v=>v===0);
  const row=exact?raw:pressUnite(states);
  const f=raw[1].map(([layer,k])=>[raw[0][layer][0],k]);
  if(f.length!==row[1].length||row[1].some(([layer,k],i)=>f[i][0]!==row[0][layer][0]||f[i][1]!==k))
    throw Error("筆端が対応しません。");
  return {row,stats:{strength,levels,moved,phase,extent,extrapolated:n>32}};
}
self.onmessage=async e=>{
  const {module,net,card,files,extent}=e.data;
  try{
    const {instance}=await WebAssembly.instantiate(module,{});
    const model=pressNet(net),output=[];
    for(const [c,text,raw] of files){
      const r=formDraft(instance.exports,model,card,text,raw,extent);
      output.push([c,r]);
    }
    postMessage({output});
  }catch(error){
    postMessage({error:error instanceof WebAssembly.RuntimeError?
      "画を引き直せません。骨格と座標を確認してください。":String(error.message||error)});
  }
};
