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

"use strict";
// All exported linear layers use (output, input) row-major weights and
// SiLU, with a linear final layer. Retain doubles through calibration.
function craftMLP(a,model){
  for(const [j,[w,b]]of model.entries()){
    const output=[];
    for(let k=0;k<b.length;k++){
      let z=b[k];const row=w[k];
      for(let i=0;i<a.length;i++)z+=a[i]*row[i];
      output.push(j===model.length-1?z:z/(1+Math.exp(-z)));
    }
    a=output;
  }
  return a;
}
// Gauss-Jordan on ridge-regularized normal equations, one or more
// right hand sides. The positive diagonal prior keeps every pivot > 0.
function craftSolve(mat){
  const n=mat.length,m=mat[0].length;
  for(let i=0;i<n;i++){
    const a=mat[i],d=a[i];
    if(!(d>0&&Number.isFinite(d)))throw Error("手本から筆端の補正量を求められません。");
    for(let j=i;j<m;j++)a[j]/=d;
    for(let k=0;k<n;k++){
      if(k===i)continue;
      const b=mat[k],v=b[i];
      for(let j=i;j<m;j++)b[j]-=a[j]*v;
    }
  }
  return mat;
}
function craftRidge(n,m,strength,constant,examples){
  const mat=Array.from({length:n},(_,i)=>{
    const row=Array(n+m).fill(0);
    row[i]=(i?1:constant)*strength;
    return row;
  });
  for(const x of examples){
    for(let i=0;i<n;i++)for(let j=0;j<n+m;j++)mat[i][j]+=x[i]*x[j];
  }
  return craftSolve(mat);
}

"use strict";
// A cap consists of bends, meeting at sharp turns. Describe each bend
// relative to its own chord. This lets the cap stretch along the stem
// without rounding the break or changing a ruled edge into a bow.
function capUnit(a,b){
  const x=b[0]-a[0],y=b[1]-a[1],n=Math.hypot(x,y);
  return n<1e-6?null:[x/n,y/n];
}
function capDirection(points,d){
  const v=d===1?points:points.slice().reverse();
  for(let j=1;j<v.length;j++){
    const t=capUnit(v[0],v[j]);
    if(t)return t.map(x=>x*d);
  }
}
function capPose(f){
  const a=Math.atan2(f[5],f[4]),b=Math.atan2(f[7],f[6]);
  return [f[2],f[3],(a+b)/2,(a-b)/2];
}
const capCount=4;
function capSection(edges){
  const p=edges[0][0],q=edges.at(-1).at(-1);
  const chord=separation(p,q),base=capUnit(p,q);
  if(!(chord>3.5))return null;
  if(edges.every(s=>s.length===2&&Math.abs(localAxes(vectorTo(p,s[1]),base)[1])<.025)){
    return [1,.25,0,.5,0,.75,0,1,0,1,0,1,0,1,0,1,0];
  }
  const samples=[p],d=[0],times=[0];
  for(const [i,s] of edges.entries()){
    const steps=s.length===2?1:16;
    for(let j=1;j<=steps;j++){
      const v=traceArc(s,j/steps);
      d.push(d.at(-1)+separation(samples.at(-1),v));
      samples.push(v);times.push(i+j/steps);
    }
  }
  const total=d.at(-1),curve=[total/chord];
  if(curve[0]>8)return null;
  const dirs=localAxes(capDirection(edges[0],1),base);
  for(let j=1,i=0;j<capCount;j++){
    const s=j*total/capCount;
    while(i+2<d.length&&d[i+1]<s)i++;
    const t=times[i]+(times[i+1]-times[i])*(s-d[i])/Math.max(1.e-8,d[i+1]-d[i]);
    const v=edges[Math.floor(t)],u=t-Math.floor(t);
    const a=traceArc(v,u),b=capUnit(traceArc(v,Math.max(0,u-.0001)),traceArc(v,Math.min(1,u+.0001)))||
      capUnit(samples[i],samples[i+1]);
    if(!b)return null;
    curve.push(...localAxes(vectorTo(p,a),base).map(x=>x/chord));dirs.push(...localAxes(b,base));
  }
  return curve.concat(dirs,localAxes(capDirection(edges.at(-1),-1),base));
}
function capRead(kind,f,path,frame=capAxes[kind]){
  const pose=capPose(f);
  const moves=readRing(path)
    .filter(e=>capDirection(e,1))
    .map(e=>e.map(p=>localAxes(vectorTo(f,p),frame)));
  if(!moves.length||moves.length>108)return null;
  const groups=[[moves[0]]],points=[],turn=[];
  for(let j=1;j<moves.length;j++){
    const [a,b]=capDirection(moves[j-1],-1),[x,y]=capDirection(moves[j],1);
    const angle=Math.atan2(a*y-b*x,a*x+b*y);
    if(Math.abs(angle)>=.4){
      if(Math.abs(angle)>2.86||turn.length>=3)return null;
      groups.push([]);points.push(moves[j][0][0]-pose[0],moves[j][0][1]);
      turn.push(angle>0?"+":"-");
    }
    groups.at(-1).push(moves[j]);
  }
  const curves=groups.map(capSection);
  if(curves.some(v=>!v))return null;
  const sig=turn.join("")||".";
  return {kind,sig,pose,points,curves};
}

"use strict";
// Rotate exposed entries into an axial frame. Read the two sides at a
// common depth and keep only a short arc in between them.
const capAxes=[[-1,0],[0,-1],[0,1],[Math.SQRT1_2,-Math.SQRT1_2]];
const capDepths=[[75,54,36,24],[94,74,58,43,34],[78,58,42,32,22],[146,122,104,88,72]];
function capCut(r,layer,kind,peak,uv,depth){
  const axis=capAxes[kind],n=uv.length,gate=uv[peak][0]-depth;
  let i=peak,j=peak;
  while(i>peak-n&&uv[(i+n)%n][0]>gate)i--;
  while(j<peak+n&&uv[j%n][0]>gate)j++;
  if(j-i>=n)return null;
  const lo=hitOnEdge(r,i,axis,gate);
  const hi=hitOnEdge(r,j-1,axis,gate);
  const a=ringPoint(r,lo),b=ringPoint(r,hi);
  const origin=atPoint(a,b,.5);
  const w=localAxes(vectorTo(b,a),axis)[1],slant=kind===3;
  if(!(w>=[8,14,13,18][kind]&&w<=[136,192,194,214][kind]))return null;
  const h=intoTip(r,lo,1,axis),l=intoTip(r,hi,-1,axis);
  if(Math.min(h[0],l[0])<(slant?.58:.922))return null;
  if(Math.abs(h[1]-l[1])>(slant?.68:.39))return null;
  const center=localAxes(origin,axis)[1];
  const tilt=.5*(h[1]/h[0]+l[1]/l[0]);
  let length=0,maxSide=0,prev=[gate,w*.5+center];
  for(let k=i+1;k<j;k++){
    const p=uv[(k+n)%n];
    if(p[0]>gate+depth+.01)return null;
    maxSide=Math.max(maxSide,Math.abs(p[1]-center-tilt*(p[0]-gate))-w*.5);
    length+=separation(prev,p);
    prev=p;
  }
  length+=separation(prev,[gate,center-w*.5]);
  if(maxSide>(slant?Math.min(w*.83+18,102):Math.min(w*.58+12,64))||
      length>depth*2.35+w*(slant?1.74:1.52)+17)return null;
  for(let q=0;q<n;q++){
    if(q===(i+n)%n||q===(j-1)%n)continue;
    const m=uv[q],p=uv[(q+1)%n];
    if((m[0]>gate)!==(p[0]>gate)){
      const side=m[1]+(gate-m[0])*(p[1]-m[1])/(p[0]-m[0]);
      if(Math.abs(side-center)<w*.5-.45)return null;
    }
  }
  const f=[...origin,depth,w,...h,...l];
  return {kind,layer,lo,hi,f,tip:origin.map((v,j)=>v+axis[j]*depth)};
}

function capCandidates(rings,kind,outline=false,depths=capDepths[kind]){
  const axis=capAxes[kind],found=[];
  for(let layer=0;layer<rings.length;layer++){
    const ring=rings[layer],uv=ring.points.map(x=>localAxes(x,axis)),n=uv.length;
    for(let j=0;j<n;j++){
      if(uv[(j+n-1)%n][0]>=uv[j][0]||uv[(j+1)%n][0]>uv[j][0])continue;
      for(const depth of depths){
        const t=capCut(ring,layer,kind,j,uv,depth);
        if(!t)continue;
        if(found.some(v=>separation(t.tip,v.tip)<24))break;
        if(outline)t.path=ringInterval(ring,t.lo,t.hi);
        found.push(t);break;
      }
    }
  }
  return found;
}
function capExamples(rings,hints){
  const records=[];
  for(let k=0;k<4;k++){
    const jobs=hints.filter(row=>row[1]===k);
    if(!jobs.length)continue;
    const source=capCandidates(rings,k,true);
    const choices=[];
    for(const t of source){
      const {f,tip}=t;
      for(const [i,role,x,y,dist,dx,dy] of jobs){
        const alt=localAxes([dx,dy],capAxes[k]);
        const rise=localAxes(vectorTo([x,y],tip),capAxes[k]);
        const error=Math.hypot(rise[0]*.64,rise[1])+
          Math.abs(.5*(f[5]+f[7])-alt[1])*(k===3?77:21);
        if(error>[100,110,110,135][k]||f[2]>dist+44)continue;
        choices.push({i,error,t});
      }
    }
    const seen=new Set();
    for(const {i,error,t} of choices.sort((a,b)=>a.error-b.error)){
      if(seen.has(i)||records.some(a=>separation(a.tip,t.tip)<43))continue;
      seen.add(i);records.push({...t,error,stroke:i});
    }
  }
  return records;
}

"use strict";
// Query one hand, one mouth at a time. The bend count and the signs
// come from a majority across different letters, never from KAGE.
function capPrediction(q,sheet,layers,prior=false){
  const {values,marks}=sheet,n=values.length;
  const pos=([d,w,t,a])=>[d*.018,w*.021,t*4,a*8];
  const p=pos(q),log=[],aim=[];
  for(const s of values){
    const a=pos(s),delta=a.map((v,j)=>p[j]-v),mag=delta.map(Math.abs);
    const z=mag.reduce((a,v)=>a+v,0);
    const r=clamp(q[1]/Math.max(5,s[1]),.43,2.3),rx=r**.8;
    const old=s.slice(4,10).map((v,j)=>v*(j%2?r:rx));
    const obs=[...marks,...p,...a,...delta,...mag,...old.map(v=>v*.018)];
    for(let k=10;k<78;k+=17)obs.push(s[k]-1,s[k+3],s[k+4],s[k+8],s[k+16]);
    const b=prior?Array(11).fill(0):craftMLP(obs,layers);
    const logit=clamp(b[0],-14,14)-.85*z;
    log.push([logit,...b.slice(7).map(v=>logit+clamp(v,-6,6))]);
    aim.push(old.map((v,k)=>v+18*Math.tanh(b[k+1])*(1-Math.exp(-z))));
  }
  const out=[...q];
  for(let j=0;j<5;j++){
    const max=Math.max(...log.map(l=>l[j]));
    const weights=log.map(l=>Math.exp(l[j]-max));
    const sum=weights.reduce((a,b)=>a+b);
    const a=10+(j-1)*17;
    for(let k=0;k<(j===0?6:17);k++){
      let w=0;
      for(let i=0;i<n;i++)w+=weights[i]*(j===0?aim[i][k]:values[i][a+k]);
      out.push(w/sum);
    }
  }
  return out;
}
function capLocal(s,marks){
  const [d,w,t,a]=s,pts=[[0,w*.5]];
  for(let j=0;j<3&&marks[j+4];j++){
    const x=d+s[4+2*j],y=s[5+2*j]+Math.tan(t)*x;
    pts.push([x,y]);
  }
  pts.push([0,-w*.5]);
  return pts;
}
function capRotate([x,y],[a,b]){return [x*a-y*b,x*b+y*a]}
function capPlus([x,y],[a,b],t=1){return [x+a*t,y+b*t]}
function capTurn(a,b){return Math.atan2(a[0]*b[1]-a[1]*b[0],a[0]*b[0]+a[1]*b[1])}
function capPaint(s,marks){
  const pts=capLocal(s,marks);
  const [d,w,t,a]=s;
  const out=pts[0].slice();
  const unit=([x,y])=>{
    const u=Math.hypot(x,y);return u>.02?[x/u,y/u]:[0,0];
  };
  if(pts.slice(1,-1).some(q=>q[0]<3||q[0]>d*1.15))return null;
  for(let j=0;j+1<pts.length;j++){
    const start=pts[j],end=pts[j+1],last=j+2===pts.length;
    const chord=vectorTo(start,end),length=Math.hypot(...chord);
    if(length<3)return null;
    const axis=unit(chord);
    const curve=s.slice(10+17*j,27+17*j);
    const nodes=[start],dir=[];
    let height=0;
    for(let i=1;i<4;i++){
      const v=curve.slice(2*i-1,2*i+1);
      nodes.push(capPlus(start,capRotate(v,chord)));
      height=Math.max(height,Math.abs(v[1])*length);
    }
    nodes.push(end);
    for(let i=0;i<=4;i++)dir.push(unit(capRotate(curve.slice(7+2*i,9+2*i),axis)));
    if(j===0)dir[0]=[Math.cos(t+a),Math.sin(t+a)];
    if(last)dir[4]=[-Math.cos(t-a),-Math.sin(t-a)];
    const startError=capTurn(axis,dir[0]),endError=capTurn(axis,dir[4]);
    if(height<.22&&Math.max(Math.abs(startError),Math.abs(endError))<.024){
      out.push(1,...end);continue;
    }
    if(height<.42&&Math.max(Math.abs(startError),Math.abs(endError))<.225){
      out.push(3,...capPlus(start,dir[0],length/3),...capPlus(end,dir[4],-length/3),...end);
      continue;
    }
    // Refuse reversals inside a smooth interval. Use cubic Hermite
    // interpolation at equally spaced arc stations, bounding overshoot.
    for(let i=0;i<4;i++){
      const a=nodes[i],b=nodes[i+1],v=vectorTo(a,b);
      const chord=Math.hypot(...v);
      if(chord<.75||Math.max(Math.abs(capTurn(v,dir[i])),Math.abs(capTurn(v,dir[i+1])))>1.47)return null;
      const gain=Math.min(.53*chord,Math.max(.265*chord,curve[0]*length/12));
      out.push(3,...capPlus(a,dir[i],gain),...capPlus(b,dir[i+1],-gain),...b);
    }
  }
  return out;
}
function capWrite(t,sheet,layers,prior=false){
  const v=capPrediction(capPose(t.f),sheet,layers,prior);
  const p=capPaint(v,sheet.marks);
  if(!p)return null;
  return transformArc(p,(x,y)=>capPlus(t.f,capRotate([x,y],capAxes[t.kind])));
}

"use strict";
// Select unjoined heads on the skeleton. A printed feature alone cannot
// tell a free entry from a crossing through the paper.
function capTasks([type,head,tail,points,hint]){
  const up=points[0],down=points.at(-1);
  const [x,y]=vectorTo(up,down),len=Math.hypot(x,y),tasks=[];
  if(type===0&&x>.93*len&&len>.088&&head===0)tasks.push(0);
  if(type===3&&head===0&&tail===5)tasks.push(1);
  if(type===0&&y>.968*len){
    if(head===0&&len>.124)tasks.push(1);
    if(tail===0&&len>.109)tasks.push(2);
  }
  if(type===1&&head===0&&tail===7&&len>.178&&y-x>len*1.14&&x<-.05&&y>.024)tasks.push(3);
  return tasks;
}
function capClear(states,original,index,proposed){
  for(let j=0;j<states.length;j++){
    if(j===index)continue;
    const a=strokeLevels(original[index].hits,original[j].hits);
    const b=strokeLevels(proposed.hits,states[j].hits);
    if(!a.every((s,k)=>keepOpening(s,b[k])))return false;
  }
  return true;
}
function capApply(line,part,i,t,path){
  const loops=[];
  let lost=0;
  for(const [j,r] of part.rings.entries()){
    if(j===t.layer){
      const kept=ringInterval(r,t.hi,t.lo);
      // The seam is intersected in the original cubic and then rotated
      // to the local frame. Rounding reconstructed endpoints separately
      // can leave a 1/16-unit gap. Keep the exact endpoints of the shaft.
      if(separation(kept,path.slice(-2))>.125||separation(kept.slice(-2),path)>.125)return null;
      loops.push([...kept,...path.slice(2,-2),...kept.slice(0,2)]);
    }else if(Math.abs(r.area)<125&&r.points.every(p=>separation(p,t.tip)<128))lost++;
    else loops.push(ringInterval(r,0,r.curves.length));
  }
  const result=pressPart(loops,i,line[4]);
  if(result.labels.length!==part.labels.length)return null;
  if(result.labels.length){
    const f=part.labels[0],q=result.labels[0];
    if(q.kind!==f.kind||Math.abs(q.f[2]-f.f[2])>1||separation(q.f,f.f)>1.2)return null;
  }
  return {result,lost};
}
function capAll(lines,states,start,brush){
  if(!brush)return [];
  const changes=[];
  const {layers,panels}=brush;
  for(const [i,line] of lines.entries()){
    const work=capTasks(line);
    for(const k of work){
      const sheet=panels[k];
      if(!sheet)continue;
      const part=states[i],xy=line[3][k===2?line[3].length-1:0].map(u=>u*1000);
      const axis=capAxes[k];
      const main=part.rings.reduce((m,r,j)=>Math.abs(r.area)>Math.abs(part.rings[m].area)?j:m,0);
      for(const depth of capDepths[k]){
        const choices=capCandidates([part.rings[main]],k,false,[depth]);
        let done=false;
        for(const t of choices){
          const [a,b]=localAxes(vectorTo(xy,t.tip),axis);
          if(Math.abs(a)>155||Math.abs(b)>(k===3?118:90))continue;
          const path=capWrite(t,sheet,layers);
          if(!path)continue;
          t.layer=main;
          const attempt=capApply(line,part,i,t,path);
          if(!attempt||!capClear(states,start,i,attempt.result))continue;
          states[i]=attempt.result;
          changes.push([i,k,...t.f.slice(0,4).map(x=>Math.round(x*16)/16),attempt.lost]);
          done=true;break;
        }
        if(done)break;
      }
    }
  }
  return changes;
}

"use strict";
// Describe stems and the strips of paper between parallel stems. Axis
// 0 is a horizontal stroke (its normal points down), axis 1 a vertical.
function aisleMap(lines){
  const sticks=[],probes=[];
  for(let i=0;i<lines.length;i++){
    const [kind,head,tail,points]=lines[i];
    if(kind!==0)continue;
    const a=points[0],b=points.at(-1);
    const ax=Math.abs(b[1]-a[1])>Math.abs(b[0]-a[0])?1:0;
    const delta=b[ax]-a[ax],slope=(b[1-ax]-a[1-ax])/delta;
    if(delta<.1||Math.abs(slope)>.13)continue;
    const start=a[ax],end=b[ax],z=(a[1-ax]+b[1-ax])/2,c=(start+end)*.5;
    sticks.push({i,ax,start,end,delta,head,tail,c,z,slope});
  }
  const len=lines.length;
  const cover=(a,b)=>Math.min(a.end,b.end)-Math.max(a.start,b.start);
  function insert(a,b,lo,hi){
    const ax=a.ax,both=a!==b,center=(lo+hi)/2;
    const first=a.z+a.slope*(center-a.c),last=b.z+b.slope*(center-b.c);
    let near=1,far=1,n=0,m=0,cut=0,inner=0;
    for(const p of sticks){
      if(p===a||p===b)continue;
      if(p.ax===ax){
        const w=Math.min(p.end,hi)-Math.max(p.start,lo);
        if(p.z>first+.01&&p.z<last-.01)inner=Math.max(inner,w/(hi-lo));
        if(w<.045)continue;
        n++;
        if(p.z<first)near=Math.min(near,first-p.z);
        if(p.z>last)far=Math.min(far,p.z-last);
      }else if(p.z>lo&&p.z<hi){
        if(p.end>=first&&p.start<=last)m++;
        if(p.start<first&&p.end>last)cut++;
      }
    }
    if(both&&inner>.45)return;
    const describe=(r,z)=>[r.delta*2,r.c*2-1,z*2-1,r.slope*10,
      Number(r.head===0),Number(r.head===12||r.head===2),Number(r.head===22),
      Number(r.tail===0),Number(r.tail===4),Number(r.tail===32)];
    const pitch=last-first;
    const x=[ax,+both,len*.06,n*.23,(hi-lo)*2,center*2-1,m*.3,cut*.3,
      pitch*5,Math.exp(-pitch*9),inner,Math.exp(-near*8),Math.exp(-far*8),
      ...describe(a,first),...describe(b,last)];
    probes.push({ax,i:a.i,j:b.i,lo,hi,c:center,u:first,v:last,sl:a.slope,sr:b.slope,x});
  }
  for(const a of sticks){
    insert(a,a,a.start,a.end);
    for(const b of sticks){
      if(a.ax!==b.ax||b.z-a.z<.043||b.z-a.z>.37||cover(a,b)<.072)continue;
      insert(a,b,Math.max(a.start,b.start),Math.min(a.end,b.end));
    }
  }
  return probes;
}

"use strict";
function paperRuns(page,axis,key){
  const {pixels,n}=page,offset=axis?n*key:key,step=axis?1:n;
  const out=[];
  for(let i=0;i<n;){
    if(pixels[offset+step*i]<128){i++;continue}
    let sum=0;
    const l=i;
    while(i<n&&pixels[offset+step*i]>=128)sum+=pixels[offset+step*i++]/255;
    const a=l>0?pixels[offset+step*(l-1)]/255:0,b=i<n?pixels[offset+step*i]/255:0;
    const w=(a+sum+b)/n,center=(l+i+b-a)/n*.5;
    out.push({center,w});
  }
  return out;
}
function sectionMeasure(page,probe,cap=true){
  const {n,cache}=page;
  const {c,lo,hi,u,v,i,j,ax,sl,sr}=probe;
  const both=i!==j;
  const rows=[];
  const steps=Math.max(6,Math.min(20,Math.floor((hi-lo)*n*.44)));
  const access=both?Math.max(.043,Math.min(.113,(v-u)*.64)):.084;
  for(let k=0;k<steps;k++){
    const t=.125+.75*(k+.5)/steps;
    const key=Math.floor(n*(lo+(hi-lo)*t)),off=(key+.5)/n-c;
    if(key<0||key>=n)continue;
    const list=cache[ax*n+key]??=paperRuns(page,ax,key);
    let found=null,score=Infinity;
    for(let m=0;m<list.length-(+both);m++){
      const a=list[m],b=list[m+(+both)];
      if(cap&&(Math.min(a.w,b.w)<.008||Math.max(a.w,b.w)>.185))continue;
      const x=a.center-u-sl*off,y=b.center-v-sr*off;
      const gap=both?b.center-a.center-.5*(a.w+b.w):0;
      if(both&&gap<.0025)continue;
      const distance=(Math.abs(x)+Math.abs(y))*.5+Math.abs(x-y)*.42;
      if(distance>access||distance>=score)continue;
      found={x,y,w:a.w,h:b.w,gap};score=distance;
    }
    if(found)rows.push(found);
  }
  const nobs=rows.length;
  if(!nobs)return [0,0,0,0,0,0,0];
  function median(list){
    const v=list.sort((a,b)=>a-b),k=v.length>>1;
    return (v[k]+v[(v.length-1)>>1])*.5;
  }
  const a=["x","y","w","h","gap"].map(k=>median(rows.map(r=>r[k]*1000)));
  const err=median(rows.map(({x,y,w,h})=>
    Math.max(Math.abs(x*1000-a[0]),Math.abs(y*1000-a[1]),Math.abs(w*1000-a[2]),Math.abs(h*1000-a[3]))));
  return [nobs/steps,err,...a];
}

"use strict";
// Estimate the two widths jointly. The marks are anonymous, and the
// distances are in thousandths of the em when they leave the model.
function corridorWidth(row,card,network){
  const f=row.x,axis=row.ax,nominal=axis?(card[2]+1)*78.125:(card[3]+1)*62.5;
  if(!(nominal>=8&&nominal<=190))return null;
  const pitch=Math.max(35,f[8]*200);
  let a=[nominal/60-1,f[1]*nominal/pitch,f[1]*Math.exp(-pitch/nominal),
    card[6]-card[4],card[5]-.5*card[4],card[7]*.36,...f];
  a=craftMLP(a,network);
  const [x,y]=a.slice(0,2).map(z=>Math.tanh(z)*34);
  const [w,h]=a.slice(2,4).map(z=>nominal*(1+.75*Math.tanh(z)));
  return [x,y,w,h,pitch+y-x-.5*(w+h),1/(1+Math.exp(-a[4]))];
}
function corridorMedian(values){
  const v=values.sort((a,b)=>a-b),j=v.length>>1;
  return values.length?.5*(v[j]+v[(v.length-1)>>1]):NaN;
}
function corridorProbe(parts,row){
  const spans=[],band=[],ax=row.ax;
  for(let j=0;j<11;j++){
    const probe=1000*(row.lo+(row.hi-row.lo)*(.12+.76*(j+.5)/11));
    let best=0,left=0,right=0;
    for(const p of parts){
      contactSpans(ax?p:{x:p.y,y:p.x},probe,band);
      for(let k=0;k+1<band.length;k+=2){
        const a=band[k],b=band[k+1];
        if(b-a>best){best=b-a;left=a;right=b}
      }
    }
    if(best>4)spans.push([best,left,right]);
  }
  if(spans.length<4)return null;
  return [0,1,2].map(k=>corridorMedian(spans.map(v=>v[k])));
}
function corridorPlan(core,lines,card,shifts,network,extent,tuning){
  if(!network||!extent)return [];
  const records=aisleMap(lines);
  if(!records.length)return [];
  const layers=pressModule(core,JSON.stringify(shifts.map(v=>v.slice(0,2))),!!card[7],1);
  const charts=shifts.map((_,i)=>({weight:0,width:0,move:0,stick:null}));
  const pairs=[];
  for(const r of records){
    const v=corridorWidth(r,card,network);
    if(!v)continue;
    const [x,y,w,h,gap,conf]=v;
    const both=r.i!==r.j;
    function add(j,move,width){
      const item=charts[j];
      if(!both)item.stick=r;
      const weight=(both?1.1:1)*Math.max(.08,conf*conf);
      item.weight+=weight;
      item.width+=weight*width;
      item.move+=weight*move;
    }
    add(r.i,x,w);
    if(both){
      add(r.j,y,h);
      if(conf>.38)pairs.push({r,gap,conf});
    }
  }
  for(const [i,chart] of charts.entries()){
    if(!chart.stick||!layers[1][i])continue;
    const v=shifts[i],axis=chart.stick.ax,k=1-axis;
    const body=corridorProbe(layers[1][i].map(p=>contactOutline(p,false,4)),chart.stick);
    if(!body)continue;
    const {weight}=chart;
    const target=chart.width/weight;
    const scale=1+v[k+4];
    const alpha=extent*clamp(.52+weight*.45,.5,1)*tuning[0];
    const diff=clamp(target-body[0]*scale,-49,49);
    v[k]=clamp(v[k]+alpha*diff/(scale*(axis?65:48)),-.37-.24*card[7],1.94);
    v[k+2]+=(chart.move/weight*.001-v[k+2])*alpha*tuning[1];
  }
  return pairs;
}
function corridorKeep(first,end,rows,motion,constrain,tuning){
  for(const {r,gap,conf} of rows){
    if(!(gap>12))continue;
    const {i,j,ax}=r;
    const a=corridorProbe(first[i],r),b=corridorProbe(first[j],r);
    const c=corridorProbe(end[i],r),d=corridorProbe(end[j],r);
    if(!a||!b||!c||!d)continue;
    const old=b[1]-a[2],made=d[1]-c[2];
    if(old<4)continue;
    const goal=clamp(.8*gap,14,Math.min(66,old*.82+10))*tuning[2];
    if(made>=goal+2*motion+10)continue;
    constrain([c[2]-a[2],d[1]*-1+b[1],motion,-motion],made-goal,
      [5*i,5*j,5*i+2-ax,5*j+2-ax]);
  }
}

// Estimate a separating direction from the old convex support.  The
// original eyelets and interlocking strokes use the distance-based fit.
function penRange(paths){
  let x=1e4,y=1e4,u=-1e4,v=-1e4;
  for(const p of paths){x=Math.min(x,p.ax);y=Math.min(y,p.ay);u=Math.max(u,p.bx);v=Math.max(v,p.by)}
  return [(u+x)*.5,(y+v)*.5,clamp((u-x-152)*.064,0,23),clamp((v-y-152)*.064,0,23)];
}
function support(paths,a,b){
  let z=-1e5;
  for(const p of paths){
    for(let i=0;i<p.x.length;i++)z=Math.max(z,p.x[i]*a+p.y[i]*b);
  }
  return z;
}
function separate(one,two,axis){
  function separation(x,y){
    return -support(one,x,y)-support(two,-x,-y);
  }
  let dir=0,d=-1e10;
  const check=theta=>{
    const z=separation(Math.cos(theta),Math.sin(theta));
    if(z>d){dir=theta;d=z}
  };
  for(let i=0;i<24;i++)check(i*Math.PI/12);
  if(axis[0]||axis[1])check(Math.atan2(axis[1],axis[0]));
  let step=Math.PI/12;
  for(let j=0;j<5;j++){
    step*=.5;const prev=dir;
    check(prev-step);check(prev+step);
  }
  return [d,Math.cos(dir),Math.sin(dir)];
}
function relaxInk(start,first,end,initial,gain,motion=26){
  const n=first.length,rows=[],ranges=end.map(penRange);
  function constraint(a,b,indices){
    const length=Math.hypot(...a);
    if(length<1e-7)return;
    rows.push([indices,a.map(x=>x/length),b/length,0]);
  }
  for(let i=0;i<n;i++)for(let j=0;j<i;j++){
    const u=first[i],v=first[j],p=end[i],q=end[j];
    if(u.every(h=>v.every(w=>gapBound(h,w)>154)))continue;
    const ref=strokeLevels(start[i].hits,start[j].hits);
    if((ref[0]>.25)!==(ref[1]>.25)){
      for(const a of [i,j])constraint([1],-1,[5*a]);
      continue;
    }
    const ids=[0,1,2,3,4].map(k=>5*i+k).concat([0,1,2,3,4].map(k=>5*j+k));
    const old=clearance(u,v),goal=clearance(p,q);
    const open=ref[0]<=.25;
    if(open){
      const [gap,x,y]=separate(u,v,old.slice(1));
      if(gap>-3){
        const left=support(p,x,y),right=support(q,-x,-y);
        const rest=clamp(gap*.9+3,8,19);
        if(left+right<-2*motion-rest-30)continue;
        function side(f,g,m,a,b,s){
          const [cx,cy,dx,dy]=ranges[m];
          const scale=v=>v>0?v/(v/.064+152)*2:0;
          const A=scale(dx)*a,B=scale(dy)*b;
          const cxGain=support(g,a-A,b)+cx*A-s;
          const cyGain=support(g,a,b-B)+cy*B-s;
          return [s-support(f,a,b),motion*a,motion*b,cxGain,cyGain];
        }
        constraint(side(u,p,i,x,y,left).concat(side(v,q,j,-x,-y,right)),-rest-left-right,ids);
        continue;
      }
    }
    const s=old[0],t=goal[0],sign=open?1:-1;
    const margin=open?Math.max(Math.min(s*.97-2,-6),-19):Math.min(Math.max(5,s*.4),10);
    const a=clearance(u,q)[0],b=clearance(p,v)[0];
    if(Math.max(...[s,t,a,b].map(x=>sign*(x-margin))) < -2*motion)continue;
    const [,dx,dy]=s<0?old:t<0?goal:[0,0,0];
    const l=(t-a+b-s)*.5,r=(t-b+a-s)*.5;
    constraint([l,dx*motion,dy*motion,0,0,r,-dx*motion,-dy*motion,0,0].map(x=>x*sign),
      (margin-s-l-r)*sign,ids);
  }
  corridorKeep(first,end,initial,motion,constraint,gain);
  for(let i=0;i<n*5;i++){
    constraint([1],i%5===0?0:1,[i]);constraint([-1],i%5>=3?0:1,[i]);
  }
  const z=new Float64Array(n*5);
  for(let pass=0;pass<60;pass++){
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
  return first.map((_,i)=>{
    const [cx,cy,mx,my]=ranges[i],p=5*i;
    const scale=v=>v>0?v/(v/.064+152)*2:0;
    return [clamp(z[p]+1,0,1),clamp(z[p+1],-1,1)*motion,clamp(z[p+2],-1,1)*motion,
      cx,cy,clamp(z[p+3],0,1)*scale(mx),clamp(z[p+4],0,1)*scale(my)];
  });
}

"use strict";
function bendMeasurements(rings,axis,station,predict){
  const hits=[];
  for(const {points} of rings){
    let a=points.at(-1);
    for(const b of points){
      if((a[axis]>station)!==(b[axis]>station)){
        const t=(station-a[axis])/(b[axis]-a[axis]);
        hits.push(a[1-axis]+(b[1-axis]-a[1-axis])*t);
      }
      a=b;
    }
  }
  hits.sort((a,b)=>a-b);
  for(let i=0;i+1<hits.length;i+=2){
    if(Math.abs(hits[i+axis]-predict)>6)continue;
    const w=hits[i+1]-hits[i];
    if(w>8&&w<(axis?199:153))return w;
  }
}
function bendStem(rings,pt,v,axis){
  const ok=[];
  for(const d of [9,19,34,51,70,85,107,135]){
    const step=axis?d:-d;
    const w=bendMeasurements(rings,axis,pt[axis]+step,pt[1-axis]+step*v[1-axis]/v[axis]);
    if(w)ok.push(w);
  }
  return ok.length?ok.sort((a,b)=>a-b)[Math.floor((ok.length-1)*.35)]:0;
}
function bendCandidate(r,tail,first){
  const n=r.curves.length;
  const inc=r.curves[first],out=r.curves[tail%n];
  const p=inc.at(-1),q=out[0];
  const width=p[0]-q[0],height=p[1]-q[1];
  const up=tangentOf(inc,-1),left=tangentOf(out,1);
  if(width< -9||height< -5||width>224||height>184||up[1]>-.768||left[0]>-.965)return;
  const a=separation(inc[0],p),b=separation(q,out.at(-1));
  if(a<16||b<29||Math.abs(left[1])>.22)return;
  const xy=[p[0],q[1]];
  const curves=r.curves.slice(first+1,tail);
  if(tail>n)curves.push(...r.curves.slice(0,tail-n));
  const path=[...p];let over=0,tall=0,extent=0,prev=p;
  for(const s of curves){
    path.push(s.length-1,...s.slice(1).flat());
    for(const v of s.slice(1)){
      const x=v[0]-p[0],y=v[1]-q[1];
      if(x< -width-48||y>height+30)return;
      over=Math.max(over,x);tall=Math.max(tall,-y);
      extent+=separation(prev,v);prev=v;
    }
  }
  if(over>125||tall>154||extent>1.4*(width+height)+310)return;
  if(curves.length&&(width<21||height<12))return;
  if(curves.length){
    const r=tangentOf(curves[0],1);
    if(r[1]<-.958&&r[0]<.22&&separation(p,curves[0].at(-1))>28)return;
    const t=tangentOf(curves.at(-1),-1);
    if(t[0]<-.99&&separation(q,curves.at(-1)[0])>22)return;
  }
  return {p,q,xy,up,left,width,height,over,tall,path,a,b};
}
function bendExamples(rings,hints){
  if(!hints.length)return [];
  const options=[];
  for(const ring of rings){
    const n=ring.curves.length;
    if(ring.area>=0)continue;
    for(let j=0;j<n;j++){
      const s=ring.curves[j];
      if(s[0][1]-s.at(-1)[1]<16)continue;
      for(let e=j+1;e<j+Math.min(18,n);e++){
        const h=ring.curves[e%n];
        if(h[0][0]-h.at(-1)[0]<24)continue;
        const b=bendCandidate(ring,e,j);
        if(!b)continue;
        const u=bendStem(rings,b.p,b.up,1),v=bendStem(rings,b.q,b.left,0);
        const corner=[b.xy[0]-.5*(u||70),b.xy[1]+.5*(v||48)];
        for(const [i,k,x,y,wd,ht,sl] of hints){
          const error=Math.hypot(.83*(corner[0]-x),.9*(corner[1]-y))+
            41*Math.abs(sl+b.up[0]/b.up[1])+12*Number(!u)+12*Number(!v)+
            10*Math.max(0,1-b.a/65)+10*Math.max(0,1-b.b/85);
          if(error>148||b.width>wd+58||b.height>ht+85)continue;
          options.push({i,k,error,corner,b,u,v});
        }
      }
    }
  }
  const chosen=[];
  for(const t of options.sort((a,b)=>a.error-b.error)){
    if(chosen.some(b=>b.i===t.i||separation(t.corner,b.corner)<58))continue;
    chosen.push(t);
  }
  return chosen;
}

"use strict";
// One trace from the descending wall to the upper rule. In this frame
// the wall leaves x=0 and the horizontal ends at y=0. The unknown
// quantities include the join positions themselves.
function bendSection(curves){
  const steps=8,points=[curves[0][0]],times=[0],ds=[0];
  for(const [k,r]of curves.entries()){
    const n=r.length===2?1:24;
    for(let j=1;j<=n;j++){
      const p=traceArc(r,j/n);
      ds.push(ds.at(-1)+separation(points.at(-1),p));times.push(k+j/n);points.push(p);
    }
  }
  const len=ds.at(-1);
  if(len<3)return null;
  const values=[];
  for(let j=0,k=0;j<=steps;j++){
    if(j===0)values.push(...points[0],...tangentOf(curves[0],1));
    else if(j===steps)values.push(...points.at(-1),...tangentOf(curves.at(-1),-1));
    else{
      const d=len*j/steps;
      while(k+2<ds.length&&ds[k+1]<d)k++;
      const t=times[k]+(times[k+1]-times[k])*(d-ds[k])/Math.max(1e-7,ds[k+1]-ds[k]);
      const r=curves[Math.floor(t)],u=t-Math.floor(t);
      const v=tangentOf([traceArc(r,Math.max(0,u-.0003)),traceArc(r,Math.min(1,u+.0003))],1);
      values.push(...traceArc(r,u),...v);
    }
  }
  return values;
}
function bendReading(k,u,v,b){
  if(!u||!v)return;
  const tilt=clamp(b.up[0]/(-b.up[1]),-.5,.84);
  const pose=[u,v,tilt,+(k===1),+(k===2)];
  if(b.path.length===2)return {role:0,pose,draw:[]};
  const segments=readRing(b.path).map(r=>r.map(p=>vectorTo(b.xy,p)));
  const parts=[[]];
  for(const [i,s]of segments.entries()){
    if(i){
      const [x,y]=tangentOf(segments[i-1],-1),[a,c]=tangentOf(s,1);
      const angle=Math.atan2(x*c-y*a,x*a+y*c);
      if(angle>.4||angle< -2.52)return;
      if(angle<-.4)parts.push([]);
    }
    parts.at(-1).push(s);
  }
  if(parts.length>3)return;
  const spans=parts.map(bendSection);
  if(spans.some(v=>!v))return;
  const draw=spans.flat();
  if(draw.some((v,i)=>i%4>1&&Math.abs(v)>1.001))return;
  return {pose,role:parts.length,draw};
}
function bendSet(readings){
  const clean=readings.filter(t=>t&&t.pose.every(Number.isFinite));
  function major(data,need){
    if(data.length<need)return null;
    const count=[0,0,0,0];
    for(const s of data)count[s.role]++;
    const role=count.indexOf(Math.max(...count));
    if(count[role]<Math.max(need,.59*data.length))return null;
    const bunch=data.filter(t=>t.role===role);
    return new Set(bunch.map(t=>t.c)).size>=Math.min(3,need)?{role,bunch}:null;
  }
  const normal=major(clean.filter(t=>t.pose[3]===0),5);
  if(!normal)return [null,null];
  const swept=major(clean.filter(t=>t.pose[3]===1),2);
  const shared=major(clean,5);
  if(swept&&swept.role!==normal.role)return [normal,swept];
  const all=(shared&&shared.role===normal.role)?shared:normal;
  return [all,swept||normal.role?all:null];
}

"use strict";
// The closest reference may have the wrong stroke weight. Regress how
// the shape of an entire fold changes with both widths in *this* hand.
// Leave the outer wall and top rail attached, including on extrapolation.
function bendPredict(needle,bank,prior=false){
  if(!bank)return null;
  const {role,bunch}=bank;
  if(!role)return [0,0];
  const design=([u,v,t,d,h])=>[Math.log(u),Math.log(v),t,d,h];
  const p=design(needle);
  const rows=bunch.map(({pose,draw})=>{
    const x=design(pose);
    const [du,dv,dt,d,h]=p.map((v,i)=>v-x[i]);
    const w=clamp(du,-.78,.67),q=clamp(dv,-.78,.67);
    const z=Math.abs(w)+Math.abs(q)+1.4*Math.abs(dt)+.36*Math.abs(d)+.17*Math.abs(h);
    return {x,draw,weight:Math.exp(-2.4*z),a:Math.exp(.69*w+.12*q),b:Math.exp(.24*w+.55*q)};
  });
  function normalize(){
    const total=rows.reduce((s,r)=>s+r.weight,0);
    if(!(total>.0001))return false;
    for(const r of rows)r.weight/=total;
    return true;
  }
  if(!normalize())return null;
  if(!prior){
    const mu=p.map((_,j)=>rows.reduce((s,r)=>s+r.weight*r.x[j],0));
    const x=rows.map(r=>r.x.map((v,j)=>v-mu[j]));
    const mat=mu.map((m,i)=>[...mu.map((_,j)=>x.reduce((s,a,k)=>s+a[i]*a[j]*rows[k].weight,0)),p[i]-m]);
    for(let j=0;j<5;j++)mat[j][j]+=[1,1,1.5,5,8][j]*.035**2;
    craftSolve(mat);
    rows.forEach((r,k)=>r.weight*=clamp(x[k].reduce((s,v,i)=>s+v*mat[i][5],1),-1,7));
    if(!normalize())return null;
  }
  const nodes=Array.from({length:role*9},(_,i)=>{
    let x=0,y=0,u=0,v=0;
    for(const r of rows){
      x+=r.weight*r.draw[i*4]*r.a;y+=r.weight*r.draw[i*4+1]*r.b;
      u+=r.weight*r.draw[i*4+2];v+=r.weight*r.draw[i*4+3];
    }
    const d=Math.max(.05,Math.hypot(u,v));
    return [x,y,u/d,v/d];
  });
  return nodes;
}
function bendDraw(nodes,scale=1){
  if(nodes[0]===0)return [0,0];
  const begin=v=>[v[0]*scale,v[1]*scale];
  const path=begin(nodes[0]);
  if(path[1]<8||path[1]>198||nodes.at(-1)[0]*scale> -9)return null;
  for(let i=0;i<nodes.length;i+=9){
    const run=nodes.slice(i,i+9);
    const a=begin(run[0]),b=begin(run[8]),v=capUnit(a,b);
    if(!v)return null;
    const flat=run.every(p=>Math.abs(localAxes(vectorTo(a,begin(p)),v)[1])<.42);
    if(flat){path.push(1,...b);continue}
    for(let j=0;j<8;j++){
      const r=run[j],s=run[j+1],a=begin(r),b=begin(s),d=separation(a,b);
      if(d<.32||Math.max(Math.abs(capTurn(vectorTo(a,b),r.slice(2))),
                        Math.abs(capTurn(vectorTo(a,b),s.slice(2))))>1.53)return null;
      const h=d/3;
      path.push(3,...capPlus(a,r.slice(2),h),...capPlus(b,s.slice(2),-h),...b);
    }
  }
  return path;
}

"use strict";
function bendLinks(lines){
  const links=[];
  for(const [j,t]of lines.entries()){
    if(t[1]!==22||t[0]>1)continue;
    const [x,y]=t[3][0];
    if(t[3].at(-1)[1]-y<.119||t[3][1][1]<=y)continue;
    let i=-1,best=.036;
    for(const [q,z]of lines.entries()){
      if(q===j||z[0]!==0||z[2]!==2)continue;
      const p=z[3].at(-1);
      if(p[0]-z[3][0][0]<.11||Math.abs(p[1]-z[3][0][1])>.001)continue;
      const score=separation([x,y],p)+.002*Math.abs(j-1-q);
      if(score<best&&!links.some(r=>r.i===q)){i=q;best=score}
    }
    if(i>=0)links.push({i,j,x:x*1000,y:y*1000,sweep:+(t[0]===1),hook:+(t[3].at(-1)[0]>x-.1&&t[2]===4)});
  }
  return links;
}
function bendBar(state,link){
  let edge=null;
  for(const [layer,r]of state.rings.entries()){
    const curves=r.curves;
    for(const [id,s] of curves.entries()){
      const a=s[0],b=s.at(-1),h=a[1]-b[1];
      if(s.length!==2||h<12||h>153||Math.abs(a[0]-b[0])>.2||
         Math.abs(a[0]-link.x)>120||Math.abs(.5*(a[1]+b[1])-link.y)>110)continue;
      const first=curves[(id+curves.length-1)%curves.length],last=curves[(id+1)%curves.length];
      if(first.length!==2||last.length!==2||Math.abs(a[1]-first[0][1])>.25||
          Math.abs(b[1]-last[1][1])>.25||b[0]-last[1][0]<44||a[0]-first[0][0]<44)continue;
      if(!edge||a[0]>edge.x)edge={layer,id,h,y:b[1],x:a[0],left:Math.max(first[0][0],last[1][0])};
    }
  }
  return edge;
}
function bendMouth(state,link,station){
  const main=state.rings.reduce((m,r,j)=>Math.abs(r.area)>Math.abs(state.rings[m].area)?j:m,0);
  const ring=state.rings[main],{points}=ring,n=points.length;
  const axis=[0,-1];
  for(let i=0;i<n;i++){
    if(points[i][1]<station||points[(i+1)%n][1]>=station)continue;
    let j=i+1;
    while(j<=i+n&&points[j%n][1]<station)j++;
    if(j>=i+n)continue;
    const lo=hitOnEdge(ring,i,axis,-station),hi=hitOnEdge(ring,j-1,axis,-station);
    const a=ringPoint(ring,lo),b=ringPoint(ring,hi),w=a[0]-b[0];
    if(!(w>15&&w<202)||Math.abs(.5*(a[0]+b[0])-link.x)>135)continue;
    const m=intoTip(ring,lo,1,axis),t=intoTip(ring,hi,-1,axis);
    if(Math.min(m[0],t[0])<(link.sweep?.73:.952))continue;
    const r=m[1]/m[0],l=t[1]/t[0];
    if(Math.abs(r-l)>.49)continue;
    if(Math.min(...ring.points.map(v=>v[1]))<station-238)return null;
    return {layer:main,lo,hi,a,b,w,r,l};
  }
  return null;
}
function bendBridge(g,top,elbow,delta=0){
  const H=top.y,D=elbow[1],distance=g.a[1]-H-D;
  if(distance<1)return null;
  const right=g.a[0]+g.r*distance+delta;
  if(Math.abs(delta)>.28*distance)return null;
  const left=g.b[0]+g.l*(g.b[1]-H-.48*top.h);
  const corner=transformArc(elbow,(x,y)=>[right+x,H+y]);
  const q=corner.at(-2),w=right-left;
  if(!(w>12&&w<218)||q<top.left-46||q>right+.1)return null;
  // The rail hides the return from the outside to the inside of the
  // descending stroke. The seam between the two editable layers is in ink.

  const extra=q>left+1?Math.min(14,(q-left)*.65):0;
  const back=left+extra;
  const lower=Math.max(back,left)+Math.min(5,w*.16);
  const high=right+Math.min(0,g.r*(D-top.h))-3;
  if(high-lower<3)return null;
  const x=clamp(top.x,lower,high);
  if(x<top.left+11||x<q-32&&q<left||Math.abs(x-top.x)>62||q<x-205)return null;
  const ease=distance/3;
  const out=delta?[...g.a,3,g.a[0]+g.r*ease,g.a[1]-ease,
    right-g.r*ease-2*delta/3,H+D+ease,...corner]:[...g.a,1,...corner];
  // Extend the cap on the inside as far as the bar while keeping the
  // upper boundary collinear. This also covers a rectangular Gothic bend.
  if(q>back+.5)out.push(1,back,H);
  out.push(1,left,H+.48*top.h,1,...g.b);
  return {out,x};
}
function bendComplete(link,bar,cap,edge,g,batch,lines){
  const q=[g.w,edge.h,clamp(g.r,-.5,.84),link.sweep,link.hook];
  const u=bendPredict(q,batch);
  if(!u)return [];
  const out=[];
  for(const scale of batch.role?[1,.83,.66,.5]:[1]){
    const elbow=bendDraw(u,scale);
    if(!elbow)continue;
    for(const slide of (link.sweep&&scale>=.8?[0,-7,-13]:[0])){
    const patch=bendBridge(g,edge,elbow,slide);
    if(!patch)continue;
    const h=capApply(lines[link.j],cap,link.j,{...g,tip:[link.x,link.y]},patch.out);
    if(!h)continue;
    let changed=bar;
    if(Math.abs(patch.x-edge.x)>.05){
      const loops=bar.rings.map((r,k)=>{
        if(k!==edge.layer)return ringInterval(r,0,r.curves.length);
        const ring=ringInterval(r,edge.id+1,edge.id+r.curves.length);
        ring[0]=patch.x;
        ring[ring.length-2]=patch.x;
        return ring.concat(1,...ring.slice(0,2));
      });
      changed=pressPart(loops,link.i,lines[link.i][4]);
      if(changed.labels.length!==bar.labels.length)continue;
    }
    out.push({changed,other:h.result,scale,slide});
    }
  }
  return out;
}
function bendTry(states,start,link,lines,changed,other,room){
  const {i,j}=link;
  states[i]=changed;states[j]=other;
  if(capClear(states,start,i,changed)&&capClear(states,start,j,other))return {};
  if(!room)return null;
  let target=null;
  for(const a of [i,j]){
    for(let k=0;k<states.length;k++){
      if(a===k)continue;
      const before=strokeLevels(start[a].hits,start[k].hits),now=strokeLevels(states[a].hits,states[k].hits);
      if(before.every((v,g)=>keepOpening(v,now[g])))continue;
      const line=lines[k];
      if(k===i||k===j||before.some(t=>t>=0)||target||!line||line[1]!==7||
          line[2]!==8||states[k].labels.length!==0||states[k].hits.length!==1)return null;
      const [d,x,y]=clearance(states[a].hits.map(p=>p[0]),[states[k].hits[0][0]]);
      target={k,d,x,y};
    }
  }
  if(!target)return null;
  const {k,x,y,d}=target;
  const orig=states[k],loops=orig.rings.map(r=>ringInterval(r,0,r.curves.length));
  let best=null;
  for(const extra of [0,7,15,24])for(const [u,v]of [[x,y],[0,-1],[.91,-.42],[-.91,-.42],[1,0],[-1,0]]){
    if(!(u||v))continue;
    const step=clamp(12+d,5,16)+extra;
    const part=pressPart(loops.map(p=>transformArc(p,(a,b)=>[a+step*u,b+step*v])),k,null);
    states[k]=part;
    const valid=capClear(states,start,k,part)&&capClear(states,start,i,changed)&&capClear(states,start,j,other);
    states[k]=orig;
    if(valid){
      const z=part.hits[0][0],shift=Math.hypot(step*u,step*v);
      const penalty=shift+3*Math.max(0,18-z.ay,18-z.ax,z.bx-982,z.by-982);
      if(!best||penalty<best.penalty)best={dot:k,part,penalty};
      if(best.penalty<=step+1)return best;
    }
  }
  if((best?.penalty??Infinity)>31&&link.hook){
    const b=orig.hits[0][0];
    for(const h of [.91,.82,.74])for(const shift of [0,13,26,-14]){
      const adjust=(a,v)=>[a+shift,Math.max(19,b.ay)+(v-b.ay)*h];
      const part=pressPart(loops.map(p=>transformArc(p,adjust)),k,null);
      states[k]=part;
      const clear=capClear(states,start,k,part)&&capClear(states,start,i,changed)&&capClear(states,start,j,other);
      states[k]=orig;
      if(!clear)continue;
      const penalty=.5*Math.abs(shift)+(1-h)*(b.by-b.ay)*.78;
      if(!best||best.penalty>penalty)best={dot:k,part,penalty};
    }
  }
  return best?.penalty<75?best:null;
}
function bendApply(lines,states,start,brush){
  const result=[];
  if(!brush?.fold)return result;
  for(const link of bendLinks(lines)){
    const {i,j,sweep}=link,bar=states[i],cap=states[j],bank=brush.fold[sweep];
    if(!bank)continue;
    let accepted=null;
    for(const release of (link.hook&&lines[i][1]===0?[0,16,28,40]:[0])){
      const rail=!release?bar:pressPart(bar.rings.map(r=>transformArc(ringInterval(r,0,r.curves.length),
        (u,v)=>[u,v+release])),i,lines[i][4]);
      const edge=bendBar(rail,link);
      if(!edge)continue;
      for(const d of [57,84,34,17,4]){
        const station=edge.y+edge.h+d;
        const g=bendMouth(cap,link,station);
        if(!g)continue;
        const options=bendComplete(link,rail,cap,edge,g,bank,lines);
        for(const {changed,other,scale,slide}of options){
          const base=release+158*(1-scale);
          if(accepted&&accepted.score<=base)continue;
          const variant=bendTry(states,start,link,lines,changed,other,scale>=.8);
          if(variant){
            const score=(variant.penalty||0)+base;
            if(!accepted||score<accepted.score)accepted={changed,other,scale,slide,release,score,...variant};
          }
          states[i]=bar;states[j]=cap;
        }
        if(accepted?.score<=release+3||accepted?.scale===1&&release>0)break;
      }
      if(accepted?.score<10)break;
    }
    if(accepted){
      states[i]=accepted.changed;states[j]=accepted.other;
      if(accepted.part)states[accepted.dot]=accepted.part;
      result.push([i,j,sweep,bank.role,accepted.scale,accepted.slide,accepted.dot??-1,accepted.release]);
    }
  }
  return result;
}

"use strict";
// Find a rail on either side of a wall. The two forms share measurements,
// but never share the little bit of outline between the two straight runs.
function lintelWidths(rings,axis,coord,edge,predict){
  const hits=[];
  for(const {points}of rings){
    let a=points.at(-1);
    for(const b of points){
      if((a[axis]>coord)!==(b[axis]>coord)){
        const t=(coord-a[axis])/(b[axis]-a[axis]);
        hits.push(a[1-axis]+(b[1-axis]-a[1-axis])*t);
      }
      a=b;
    }
  }
  hits.sort((a,b)=>a-b);
  for(let j=0;j+1<hits.length;j+=2){
    if(Math.abs(hits[j+edge]-predict)>4)continue;
    const w=hits[j+1]-hits[j];
    if(w>7&&w<(axis?192:142))return w;
  }
}
function lintelMean(rings,axis,point,dir,edge,limit,skip=0){
  const ok=[];
  for(const d of [10,19,31,48,68,91,119,156,191,227,273,340]){
    if(d>limit)break;
    if(d<skip)continue;
    const w=lintelWidths(rings,axis,point[axis]+d*dir,edge,point[1-axis]);
    if(w)ok.push(w);
  }
  return ok.length?ok.sort((a,b)=>a-b)[Math.floor((ok.length-1)*.26)]:0;
}
function lintelMeasures(rings,wall,rail,curves,k){
  const side=k===2?-1:1;
  const p=wall[k?wall.length-1:0],q=rail[k?0:rail.length-1];
  const width=(q[0]-p[0])*side,height=(k?1:-1)*(p[1]-q[1]);
  const a=Math.abs(wall[0][1]-wall.at(-1)[1]),b=Math.abs(rail[0][0]-rail.at(-1)[0]);
  if(a<8||b<18||width>201||height>140||height< -3||width<0)return;
  let path=[],end=q;
  if(k&&curves.length){
    if(curves.length<2||width<9)return;
    const inner=curves.at(-1);
    if(Math.abs(inner[0][0]-q[0])>2||inner[0][1]-q[1]<4)return;
    end=inner[0];curves.pop();
  }
  if(curves.length){
    if(width<9)return;
    if(!k){
      const dir=tangentOf(curves[0],1);
      if(dir[1]>-.055)return;
    }
    path=[...curves[0][0]];
    for(const s of curves){
      for(const v of s.slice(1)){
        const x=(v[0]-p[0])*side;
        if(x< -4||x>width+4)return;
        if(k?(v[1]<q[1]-1||v[1]>p[1]+(k===2?95:12)):(v[1]<p[1]-4||v[1]>q[1]+3))return;
      }
      path.push(s.length-1,...s.slice(1).flat());
    }
  }
  const flush=k&&curves.length===0;
  const u0=flush?lintelMean(rings,1,p,-1,+(k===2),Math.min(290,a-2),55):0;
  if(flush&&(!u0||u0>b-18||u0>178))return;
  const v=lintelMean(rings,0,q,side,+!!k,Math.min(b-1,260),u0+5);
  if(!v)return;
  const u=flush?u0:k?width:lintelMean(rings,1,p,1,0,Math.max(225,Math.min(330,a+40)),height+v+3);
  if(!u||u>192||(!k&&width&&(width<.52*u||width>1.77*u||height>.91*u)))return;
  const start=[p[0]+.5*side*u,q[1]+.5*(k?-1:1)*v];
  if(k&&(p[1]-end[1]>.69*u||end[1]-p[1]>(k===2?.69*u:12)))return;
  return {p,q,end,start,path,a,b,u,v,width,height};
}
function lintelExamples(rings,hints){
  if(!hints.length)return [];
  const options=[];
  for(const ring of rings){
    if(ring.area>=0)continue;
    const n=ring.curves.length;
    for(const k of [0,1,2]){
      const targets=hints.filter(h=>h[1]===k);
      if(!targets.length)continue;
      const side=k===2?-1:1;
      const lines=k===2?ring.curves.slice().reverse().map(a=>a.slice().reverse()):ring.curves;
      for(const [j,w]of lines.entries()){
        if(w.at(-1)[1]-w[0][1]<8||Math.abs(w.at(-1)[0]-w[0][0])>1.6)continue;
        for(let m=1;m<Math.min(15,n);m++){
          const idx=k?j+m:j+n-m;
          const h=lines[idx%n];
          if((h.at(-1)[0]-h[0][0])*side*(k?1:-1)<18||Math.abs(h.at(-1)[1]-h[0][1])>1.3)continue;
          const curves=Array.from({length:m-1},(_,i)=>lines[((k?j:idx)+i+1)%n]);
          const b=lintelMeasures(rings,w,h,curves,k);
          if(!b)continue;
          const {start,u,v}=b;
          for(const [i,_,x,y,width,height] of targets){
            const error=Math.hypot(.82*(start[0]-x),.87*(start[1]-y))+Math.max(0,(84-b.a)*.08)+Math.max(0,(58-b.b)*.1);
            if(error>147)continue;
            options.push({i,k,u,v,error,b:{...b,span:[width,height]}});
          }
        }
      }
    }
  }
  const chosen=[];
  for(const r of options.sort((a,b)=>a.error-b.error)){
    if(chosen.some(s=>s.k===r.k&&(s.i===r.i||separation(s.b.p,r.b.p)<57)))continue;
    chosen.push(r);
  }
  return chosen;
}

"use strict";
// Read which strokes share a roof or a sill, and distinguish a whole box
// from a wall with a hook (月) or the two halves of a gate (門).
function lintelLinks(lines){
  const rails=[];
  for(const [i,[type,head,tail,pts]]of lines.entries()){
    const [x,y]=pts[0],[right,b]=pts.at(-1);
    if(type===0&&head===2&&tail===2&&right>x+.089&&Math.abs(b-y)<.002)rails.push({i,x,y,right});
  }
  function joins(x,y,head){
    let best=.034,j=-1;
    for(const [k,t]of lines.entries()){
      if(t[1]!==head||t[3].at(-1)[1]-y<.108||t[0]>(head===12?2:1))continue;
      const dist=separation([x,y],t[3][0]);
      if(dist<best){best=dist;j=k}
    }
    return j;
  }
  function vertical(index,t){
    const [kind,,tail,points]=lines[index];
    const [x,y]=points.at(-1);
    if(kind!==0||tail!==t)return null;
    return {x,y};
  }
  const out=[];
  for(const top of rails){
    const {i,x,y,right}=top;
    const l=joins(x,y,12),r=joins(right,y,22);
    if(l<0||r<0)continue;
    const link={l,r,top};
    const a=vertical(l,13),b=vertical(r,23);
    if(a&&b){
      let best=.047;
      for(const h of rails){
        const d=separation([a.x,a.y],[h.x,h.y])+separation([b.x,b.y],[h.right,h.y]);
        if(d<best){link.low=h;best=d}
      }
    }
    out.push(link);
  }
  for(const child of out){
    if(!child.low)continue;
    child.enclosed=out.some(p=>p.low&&p.low.y>child.low.y+.04&&p.top.y<child.top.y-.04&&
      p.top.x<child.top.x-.04&&p.top.right>child.top.right+.04);
  }
  return out;
}
function lintelContext(link,lines,side){
  const {l,r,top,low}=link;
  const {x,y,right}=top,base=low.y;
  const w=right-x,h=base-y,center=.5*(x+right),u=side?right:x,v=side?x:right;
  let floor=1,close=1,shelf=1,corner=1,ceiling=1,highest=1,common=0;
  let bars=0,across=0,inside=0,up=h,stride=1,lower=1,below=1,above=1,over=0,distance=1,other=1;
  for(const [j,[type,,tail,pts]]of lines.entries()){
    if(j===l||j===r||j===top.i||j===low.i)continue;
    const [a,b]=pts[0],[e,f]=pts.at(-1);
    if(type===0&&Math.abs(f-b)<.025&&e>x+.08&&a<right-.08){
      if(b>y+.025&&b<base-.025){
        up=Math.min(up,base-b);bars+=1;
        if(a>x-.06&&e<right+.06)over++;
      }
      if(b>base+.025){
        stride=Math.min(stride,b-base);
        if(a<x+.032&&e>right-.032)floor=Math.min(floor,b-base);
        if(a<u&&e>u)close=Math.min(close,b-base);
        if(a>u-.06&&e<u+.06)corner=Math.min(corner,b-base);
        if(a<x-.06&&e>right+.06)common=1;
      }
      if(b<y-.025&&a<x+.032&&e>right-.032)ceiling=Math.min(ceiling,y-b);
    }
    if(Math.min(b,f)<base-.026&&Math.max(b,f)>base+.026&&a>x&&a<right)across++;
    for(const [p,q]of pts){
      if(q>y&&q<base&&p>x&&p<right)inside++;
      if(p<x-.103||p>right+.103)continue;
      if(q<y)above=Math.min(above,y-q);
      if(q>base+.025)below=Math.min(below,q-base);
      if(q<=base+.013)continue;
      lower=Math.min(lower,Math.hypot(p-u,q-base));
      distance=Math.min(distance,Math.hypot(p-v,q-base));
      if(Math.abs(p-u)<.142)other=Math.min(other,q-base);
    }
  }
  return [side,w*2,h*2,center*2-1,y*2-1,base*2-1,Math.abs(u-.5),lines.length*.064,bars*.43,
    over*.5,across*.5,inside*.018,Math.min(2,up*6),Math.exp(-lower*6),Math.exp(-distance*6),Math.min(.6,lower)*3,
    Math.exp(-above*6),Math.exp(-below*6),Math.exp(-stride*5),Math.exp(-other*6),+link.enclosed,+common,Math.exp(-floor*4),Math.exp(-close*4),Math.exp(-ceiling*4),+(floor<.43),+(stride<.4)];
}

"use strict";
function lintelRead(k,u,v,b){
  const side=k===2?-1:1;
  const size=k?u:b.width;
  if(k===0&&size===0)return [u,v,0,0,...Array(9).fill(0)];
  if(!(size>7))return null;
  if(!b.path.length)return [u,v,0,0,...Array(9).fill(0)];
  const q=b.q[1],curves=readRing(b.path);
  const point=(s,t)=>{const [x,y]=traceArc(s,t);return [(x-b.p[0])*side,y-q]};
  const height=k?Math.max(b.height,b.end[1]-q):b.height;
  if(!height||height<0)return null;
  const slices=[u,v,k?height:b.width,k?0:b.height];
  const order=k?curves:curves.slice().reverse();
  for(let j=0,m=0;j<=8;j++){
    const x=size*j/8;
    while(m+1<order.length&&point(order[m],k?1:0)[0]<x)m++;
    const s=order[m];
    let lo=0,hi=1;
    for(let i=0;i<16;i++){
      const t=.5*(lo+hi);
      if((point(s,t)[0]<x)===!!k)lo=t;else hi=t;
    }
    const y=point(s,(lo+hi)*.5)[1];
    slices.push(k?(y-height)/u:y/u);
  }
  if(Math.max(...slices.slice(4).map(Math.abs))>.9)return null;
  return slices;
}
function lintelProfile(list){
  const mean=v=>v.reduce((p,q)=>p+q,0)/Math.max(v.length,1);
  const headers=list.filter(s=>s.k===0);
  const halves=[1,2].map(k=>list.filter(t=>t.k===k));
  if(headers.length<4||new Set(headers.map(t=>t.c)).size<3)return null;
  function row(s){return s.h}
  function shape(a){
    return Array.from({length:9},(_,j)=>mean(a.map(row).map(h=>h[j+4])));
  }
  function describe(a){
    const w=a.map(row);
    const lengths=w.map(h=>h[2]);
    const center=mean(lengths);
    const sd=Math.sqrt(mean(lengths.map(v=>(v-center)**2)));
    return [center/60,sd/32,mean(lengths.map(x=>+(x<2))),mean(w.map(h=>h[0]))/90,
      mean(w.map(h=>h[1]))/64];
  }
  const header=headers.filter(s=>s.h[2]>0);
  const profile=header.length<headers.length*.5?[]:header.map(row);
  if(halves.some(a=>a.length<4||new Set(a.map(t=>t.c)).size<3))return {profile};
  const shapes=halves.map(a=>shape(a.filter(q=>q.h[2]>0)));
  const sides=halves.map(describe);
  const base=[mean(headers.map(q=>q.h[3]/q.h[0]))*3,mean(headers.map(q=>q.h[1]))/64];
  return {profile,shapes,style:[...base,...sides.flat()]};
}
function lintelIncline(w,h,profile){
  if(!profile.length)return [w,...Array(9).fill(0)];
  const weights=profile.map(([u,v])=>Math.exp(-5.5*Math.abs(Math.log(w/u))-4*.65*Math.abs(Math.log(h/v))));
  const z=weights.reduce((a,b)=>a+b,0);
  const s=Array(10).fill(0);
  for(const [i,p]of profile.entries()){
    const q=weights[i]/z;
    const v=w/p[0],u=h/p[1];
    s[0]+=p[2]*clamp(v**.91*u**.09,.52,1.67)*q;
    for(let j=1;j<10;j++)s[j]+=p[3+j]*p[0]*clamp(v**.59*u**.26,.53,1.55)*q;
  }
  s[0]=clamp(s[0],.8*w,1.41*w);s[9]=0;
  return s;
}

"use strict";
function lintelPitch(a,style,network){
  const [score,length,position]=craftMLP([...a,...style],network);
  return [score>1?clamp(style[a[0]?7:2]*60+68*Math.tanh(length),5,128):0,54*Math.tanh(position)];
}
// Return the exterior of the cap from its sampled height profile.
// Hermite interpolation retains a horizontal and a tilted part on the
// same foot. Reduce it to a line when the exemplars are straight.
function lintelCurve(a,b,f){
  const n=f.length-1,w=(b-a)/n;
  const path=[a,f[0]];
  if(f.every((y,i)=>Math.abs(y-f[0]-(f[n]-f[0])*i/n)<.26))return path.concat(1,b,f[n]);
  const slopes=f.map((y,i)=>{
    if(!i)return f[1]-f[0];
    if(i===n)return f[n]-f[n-1];
    const u=y-f[i-1],v=f[i+1]-y;
    return u*v<=0?0:2*u*v/(u+v);
  });
  for(let k=0;k<n;k++){
    path.push(3,a+w*(k+1/3),f[k]+slopes[k]/3,a+w*(k+2/3),f[k+1]-slopes[k+1]/3,a+w*(k+1),f[k+1]);
  }
  return path;
}
function lintelRoof(link,lines,states,start,face,extent){
  const {top,l}=link;
  const edge=bendBar(states[top.i],{x:1000*top.right,y:1000*top.y});
  if(!edge)return;
  const x=1000*top.x,y=1000*top.y,stroke=states[l];
  for(const d of [39,21,10,0,-18]){
    const g=bendMouth(stroke,{x},edge.y+edge.h+d);
    if(!g||Math.abs(g.r)+Math.abs(g.l)>.19)continue;
    const H=edge.y;
    const [w,...delta]=lintelIncline(g.w,edge.h,face.profile);
    for(const gain of [1,.70,.4]){
      const sizes=delta.map(t=>H+t*extent*gain);
      const left=g.b[0]+g.l*(g.b[1]-sizes[0]);
      const right=g.a[0]+g.r*(g.a[1]-H);
      const reach=left+w;
      if(left>edge.left+2||edge.left>right-3||reach>edge.x-10||right<left+11)continue;
      const profile=lintelCurve(reach,left,sizes.reverse());
      const a=g.a,vert=H+.32*edge.h;
      const p=[...a,1,right,vert,1,...profile,1,...g.b];
      const attempt=capApply(lines[l],stroke,l,{...g,tip:[x,y]},p);
      if(!attempt||!capClear(states,start,l,attempt.result))continue;
      states[l]=attempt.result;
      return [l,top.i,Math.round(H-sizes.at(-1)),gain];
    }
  }
}
function lintelMouth(cap,x,station){
  if(cap.labels.length||cap.rings.length!==1)return null;
  const r=cap.rings[0],{points}=r,n=points.length,axis=[0,1];
  for(let i=0;i<n;i++){
    if(points[i][1]>station||points[(i+1)%n][1]<=station)continue;
    let j=i+1;
    while(j<=i+n&&points[j%n][1]>station)j++;
    if(j>=i+n)continue;
    const lo=hitOnEdge(r,i,axis,station),hi=hitOnEdge(r,j-1,axis,station);
    const a=ringPoint(r,lo),b=ringPoint(r,hi),w=b[0]-a[0];
    if(w<15||w>198||Math.abs(.5*(b[0]+a[0])-x)>89)continue;
    const l=intoTip(r,lo,1,axis),u=intoTip(r,hi,-1,axis);
    if(Math.min(l[0],u[0])<.997)continue;
    return {layer:0,lo,hi,a,b,w,l:-l[1]/l[0],r:-u[1]/u[0]};
  }
  return null;
}
function lintelFeet(link,lines,states,start,face,net,extent){
  const {l,r,low}=link;
  if(!low||!face.style)return null;
  const bar=states[low.i];
  if(bar.rings.length!==1||bar.labels.length)return null;
  const x=1000*low.x,y=1000*low.y,right=1000*low.right;
  const edge=bendBar(bar,{x:right,y});
  if(!edge||edge.left<x-86||edge.left>x+86)return null;
  const goals=[0,1].map(j=>lintelPitch(lintelContext(link,lines,j),face.style,net));
  const center=edge.y+.5*edge.h;
  const target=y+.5*(goals[0][1]+goals[1][1]);
  const shift=clamp(target-center,-46,35)*extent;
  const layers=[l,r,low.i];
  const orig=layers.map(i=>states[i]);
  const loops=bar.rings.map(t=>ringInterval(t,0,t.curves.length));
  const xs=[x,right];
  for(const dep of [16,3,-16,-30]){
    const station=edge.y+Math.min(0,shift)-dep;
    const g=xs.map((u,j)=>lintelMouth(orig[j],u,station));
    if(g.some(s=>!s))continue;
    if(g[0].a[0]>edge.left+2||g[0].b[0]<edge.left+3||g[1].a[0]>edge.x-3||g[1].b[0]<edge.x-2)continue;
    for(const f of [1,.7,.38,.14,0]){
      for(const gain of [1,.65,0]){
        const move=shift*gain,base=edge.y+edge.h+move;
        const sill=!move?bar:pressPart(loops.map(p=>transformArc(p,(a,b)=>[a,b+move])),low.i,null);
        if(sill.labels.length)continue;
        const marks=[];
        for(const [j,k]of [l,r].entries()){
          const t=g[j],gap=base-station;
          if(gap<4)break;
          const extension=clamp(goals[j][0]*extent*f,0,Math.max(7,983-base));
          const shape=j?face.shapes[j].slice().reverse():face.shapes[j];
          const heights=shape.map(p=>base+extension+clamp(p*t.w,-extension,0));
          const a=t.a[0]+t.l*(heights[0]-station),b=t.b[0]+t.r*(heights[8]-station);
          if(b-a<11)break;
          const path=[...t.a,1,...lintelCurve(a,b,heights),1,...t.b];
          const attempt=capApply(lines[k],orig[j],k,{...t,tip:[xs[j],y]},path);
          if(!attempt)break;
          marks.push({part:attempt.result,extension});
        }
        if(marks.length!==2)continue;
        states[l]=marks[0].part;states[r]=marks[1].part;states[low.i]=sill;
        if(layers.every(i=>capClear(states,start,i,states[i])))return [low.i,Math.round(move),...marks.map(t=>Math.round(t.extension))];
        layers.forEach((i,j)=>states[i]=orig[j]);
      }
    }
  }
  return null;
}
function lintelApply(lines,states,start,brush,extent){
  const result=[];
  if(!brush?.doors||!(extent>0))return result;
  for(const link of lintelLinks(lines)){
    const upper=lintelRoof(link,lines,states,start,brush.doors,extent);
    const lower=lintelFeet(link,lines,states,start,brush.doors,brush.step,extent);
    if(upper||lower)result.push([upper,lower]);
  }
  return result;
}

"use strict";
// On an isolated mark look for its actual entry, the last line cut
// across the direction of travel. No concept of a fixed circular nib.
function beadExample(ring,hint,rank){
  const [i,alt,x,y,X,Y]=hint;
  const A=[x,y],B=[X,Y];
  const len=separation(A,B);
  const dir=[(X-x)/len,(Y-y)/len];
  const n=ring.curves.length;
  if(n<3||n>42||ring.area>0)return;
  function angle(h,k){
    const d=tangentOf(h,-1),u=tangentOf(k,1);
    return Math.atan2(d[0]*u[1]-d[1]*u[0],d[0]*u[0]+d[1]*u[1]);
  }
  const edges=[];
  for(const [j,v]of ring.curves.entries()){
    if(v.length!==2)continue;
    const m=separation(v[0],v[1]);
    if(m<7||m>196)continue;
    const uv=localAxes(vectorTo(v[0],v[1]),dir);
    if(uv[1]<.55*m)continue;
    const s=angle(ring.curves[(j+n-1)%n],v),t=angle(v,ring.curves[(j+1)%n]);
    if(Math.max(s,t)>-.42||Math.min(s,t)<-2.85)continue;
    const p=atPoint(v[0],v[1],.5);
    const a=separation(A,p);
    if(a>196)continue;
    const after=[];
    let sharp=0,farthest=0,peak=0;
    for(let l=1;l<n;l++){
      const u=ring.curves[(l+j)%n];
      after.push(u);
      if(l>1){
        const d=angle(after[l-2],u);
        peak=Math.max(peak,Math.abs(d));if(Math.abs(d)>.68)sharp++;
      }
    }
    const sample=ring.points.map(q=>localAxes(vectorTo(p,q),dir));
    let u=0,start=0,low=0,high=0;
    for(const [v,w]of sample){u=Math.max(u,v);start=Math.min(start,v);low=Math.min(low,w);high=Math.max(high,w)}
    if(u<56||u>595||u<len*.47||u>len*2.7+72||start< -93||high-low>355||m>u*1.7)continue;
    let q,role=0,index=0;
    if(sharp===2){
      for(let l=1;l<after.length-1;l++){
        const edge=after[l];
        if(edge.length!==2||angle(after[l-1],edge)>-.68||angle(edge,after[l+1])>-.68)continue;
        const last=atPoint(edge[0],edge[1],.5);
        const [t,s]=localAxes(vectorTo(p,last),dir);
        if(t<.60*u||separation(...edge)>214)continue;
        role=1;index=l;q=last;
        break;
      }
    }
    if(sharp&&!role&&(sharp!==1||peak>1.17))continue;
    if(!role){
      for(const w of ring.points){
        const d=separation(p,w);
        if(d>farthest){farthest=d;q=w}
      }
    }
    if(!q)continue;
    const end=separation(B,q),distance=separation(p,q);
    const [r,z]=localAxes(vectorTo(p,q),dir);
    if(end>(alt?214:252)||r<.70*distance||Math.abs(z)>178||Math.abs(r-len)>(alt?210:306)||m>1.13*distance)continue;
    const error=Math.hypot(.8*a,.75*end)+.27*Math.abs(z)+.13*Math.abs(uv[0])+alt*19;
    if(error>194)continue;
    const path=ringInterval(ring,j+1,j+n);
    edges.push({i,k:role,u:m,v:distance,error,b:{p,q,path,index,alt,A,B,rank}});
  }
  return edges.sort((a,b)=>a.error-b.error)[0];
}
function beadExamples(rings,hints){
  const items=[];
  if(!hints.length)return items;
  for(const [rank,r]of rings.entries()){
    if(r.area>-1000||r.area< -228000||r.curves.length>42)continue;
    const xmin=Math.min(...r.points.map(q=>q[0])),ymin=Math.min(...r.points.map(q=>q[1]));
    const xmax=Math.max(...r.points.map(q=>q[0])),ymax=Math.max(...r.points.map(q=>q[1]));
    if(xmax-xmin>650||ymax-ymin>600)continue;
    for(const h of hints){
      const cx=.5*(h[2]+h[4]),cy=.5*(h[3]+h[5]);
      if(Math.abs(cx-.5*(xmin+xmax))>138||Math.abs(cy-.5*(ymin+ymax))>144)continue;
      const option=beadExample(r,h,rank);
      if(option)items.push(option);
    }
  }
  const result=[];
  for(const item of items.sort((a,b)=>a.error-b.error)){
    if(result.some(t=>t.i===item.i||t.b.rank===item.b.rank))continue;
    result.push(item);
  }
  return result;
}

"use strict";
// No drawing routine is consulted to encode the mark. The target is
// a complete closed contour. Pressure, lean and placement remain free.
function beadQuery(lines,i){
  const [kind,head,tail,points]=lines[i];
  if(kind!==1||head!==7||tail!==8||!points.length)return null;
  const a=points[0],b=points.at(-1),s=separation(a,b);
  if(s<.056||s>.545||b[1]-a[1]<.012)return null;
  const axis=vectorTo(a,b).map(v=>v/s);
  const mid=atPoint(a,b,.5);
  const p=points.map(t=>localAxes(vectorTo(a,t),axis));
  const x=[...axis,s*3,...mid.map(t=>2*t-1),p[1][1]/s*12,p.at(-2)[1]/s*12,
    p[Math.floor(p.length/2)][1]/s*6,lines.length*.05];
  let follows=0,precedes=0;
  const nearest=[1,1,1,1,1,1,1,1];
  for(const [j,[ty,h,t,pts]]of lines.entries()){
    if(j===i)continue;
    if(h===7&&t===8){
      const v=atPoint(pts[0],pts.at(-1),.5);
      if(separation(v,mid)<.33){
        if(j<i)precedes++;else follows++;
      }
    }
    for(const v of pts){
      const [u,w]=localAxes(vectorTo(a,v),axis);
      const z=+(w>0);
      const k=u<s*.35?0:u<s*.7?1:2;
      const dx=k===0?u:k===1?u-.5*s:u-s;
      const r=2*k+z;
      nearest[r]=Math.min(nearest[r],Math.hypot(w,dx));
      nearest[6]=Math.min(nearest[6],separation(a,v));
      nearest[7]=Math.min(nearest[7],separation(b,v));
    }
  }
  x.push(...nearest.map(v=>Math.exp(-8*v)),Math.min(2,precedes),Math.min(2,follows));
  return {i,x,a:a.map(v=>v*1000),b:b.map(v=>v*1000)};
}
function beadMap(lines){
  return lines.map((_,i)=>beadQuery(lines,i)).filter(Boolean);
}

"use strict";
// The entry and tail are on opposite sides of a pair of smooth paths.
// A round exit has a shared endpoint. A straight exit has a second edge.
function beadNose(curves,p){
  let index=-1,best=0,t=0;
  function dist(i,r){return separation(p,traceArc(curves[i],r))}
  for(let i=0;i<curves.length;i++){
    for(let j=0;j<=16;j++){
      const d=dist(i,j/16);
      if(d>best){best=d;index=i;t=j/16}
    }
  }
  let lo=Math.max(0,t-.0625),hi=Math.min(1,t+.0625);
  for(let j=0;j<23;j++){
    const u=lo+(hi-lo)/3,v=hi-(hi-lo)/3;
    if(dist(index,u)>dist(index,v))hi=v;else lo=u;
  }
  let where=index+.5*(lo+hi);
  if(Math.abs(where-Math.round(where))<.001)where=Math.round(where);
  if(!(where>0&&where<curves.length))return null;
  const q=traceArc(curves[Math.floor(where)],where%1);
  return {q,where};
}
function beadRead(k,b){
  const {path,p,index}=b;
  const curves=readRing(path);
  let q=b.q,where=index;
  if(!k){
    const peak=beadNose(curves,p);
    if(!peak)return null;
    q=peak.q;where=peak.where;
  }
  const d=separation(p,q);
  if(!(d>=52&&d<610))return null;
  const axis=vectorTo(p,q).map(v=>v/d);
  const chart=curves.map(s=>s.map(w=>localAxes(vectorTo(p,w),axis)));
  const parts=[ringInterval({curves:chart},0,where),ringInterval({curves:chart},where+k,curves.length)];
  const rows=parts.map(t=>bendSection(readRing(t)));
  if(rows.some(x=>!x))return null;
  const trace=rows.flat();
  const heights=trace.filter((_,i)=>i%4===1);
  const w=Math.max(...heights)-Math.min(...heights);
  if(w<11||w>245||w>d*1.39)return null;
  if(Math.max(...trace.filter((_,i)=>i%4===0))>d*1.46)return null;
  const shape=trace.map((v,i)=>v/(i%4===0?d:i%4===1?w:1));
  if(!shape.every(Number.isFinite))return null;
  return {p,q,d,w,axis,shape,k};
}
function beadScore(rows,items){
  const options=[];
  for(const item of items){
    const t=beadRead(item.k,item.b);
    if(!t)continue;
    for(const {i,x,a,b}of rows){
      const d=separation(a,b);
      const angle=Math.hypot(t.axis[0]-x[0],t.axis[1]-x[1]);
      const da=separation(t.p,a),db=separation(t.q,b);
      if(da>124||db>174||angle>.81||t.d>d*2+40||t.d<.5*d)continue;
      const err=Math.hypot(da,db,.53*(t.d-d),90*angle);
      if(err>189)continue;
      const y=[...vectorTo(a,t.p),...vectorTo(b,t.q),t.w];
      options.push({i,x,y,d:t.d,w:t.w,h:item.u,shape:t.shape,k:item.k,error:err,id:item.i});
    }
  }
  const accepted=[];
  for(const v of options.sort((a,b)=>a.error-b.error)){
    if(accepted.some(q=>q.i===v.i||q.id===v.id))continue;
    accepted.push(v);
  }
  return accepted;
}
function beadBook(clean){
  const counts=[0,0];
  for(const t of clean)counts[t.k]++;
  const k=+(counts[1]>counts[0]);
  const match=clean.filter(v=>v.k===k);
  if(match.length<4||match.length<clean.length*.75||new Set(match.map(v=>v.c)).size<3)return null;
  return {k,match:match.map(({x,y,d,w,h,shape})=>[...x,...y,d,w,h,...shape])};
}

"use strict";
const beadCache=new WeakMap();
function beadCoordinate(x){
  return [Math.atan2(x[1],x[0])*7,x[2]*1.62,x[3]*.72,x[4]*.8,x[7]*2,...x.slice(9,17).map(a=>a*1.2)];
}
function beadBias(x,book,net){
  if(!beadCache.has(book)){
    const matches=book.match.map(r=>{
      const point=r.slice(0,19),y=beadGuess(point,book,net,false,false);
      return {z:beadCoordinate(point),b:y.slice(0,5).map((v,k)=>r[19+k]-v)};
    });
    beadCache.set(book,matches);
  }
  const p=beadCoordinate(x),v=Array(5).fill(0);
  let n=1.2;
  for(const {z,b}of beadCache.get(book)){
    let d=0;
    for(let j=0;j<z.length;j++)d+=(p[j]-z[j])**2;
    const w=Math.exp(-d);n+=w;
    for(let j=0;j<5;j++)v[j]+=b[j]*w;
  }
  return v.map(a=>.68*a/n);
}
function beadGuess(x,book,net,prior=false,write=true){
  const {k,match}=book;
  const mean=j=>match.reduce((s,r)=>s+r[j],0)/match.length;
  const width=mean(25),turn=mean(26);
  const delta=match.map(r=>r.slice(0,3).map((v,i)=>x[i]-v));
  const log=delta.map(([a,b,c])=>-2.6*(a*a+b*b)-2.25*Math.abs(c));
  const weights=values=>{
    const peak=Math.max(...values);
    const exp=values.map(v=>Math.exp(v-peak));
    const total=exp.reduce((s,v)=>s+v,0);
    return exp.map(v=>v/total);
  };
  const guide=weights(log);
  const local=match.reduce((s,row,i)=>s+guide[i]*row[23],0);
  const input=[...x,k,width*.01,turn*.012,local*.01,x[2]*100/width];
  const aim=prior?[0,0,0,0,0]:craftMLP(input,net.position);
  const shift=aim.slice(0,4).map(z=>86*Math.tanh(z));
  const w=width*(1+.72*Math.tanh(aim[4]))+(local-width)*(prior?1:.43);
  const chord=shift.slice(2).map((v,i)=>x[i]*x[2]*(1000/3)+v-shift[i]);
  const length=Math.hypot(...chord);
  const axis=chord.map(v=>v/Math.max(1,length));
  const query=[...x.slice(0,3),k,...axis,length/300,w/100];
  const score=match.map((r,i)=>{
    const f=[...query,...r.slice(0,3),...delta[i],clamp(length/r[24],.38,2.65),
        r[25]/100,r[24]/300,width/100,r[28],r[48]];
    return log[i]+(prior?0:clamp(craftMLP(f,net.choose)[0],-16,16));
  });
  const beta=weights(score);
  const shape=Array(72).fill(0);
  for(const [i,r]of match.entries()){
    for(let j=0;j<72;j++)shape[j]+=beta[i]*r[27+j];
  }
  const result=[...shift,w,...shape];
  if(write&&!prior&&match.length>=8){
    const offset=beadBias(x,book,net);
    for(let j=0;j<5;j++)result[j]+=offset[j];
  }
  return result;
}
function beadWrite(query,prediction,k,extent){
  const {a,b}=query;
  const [dx,dy,ex,ey,w]=prediction;
  const base=[a[0]+dx*extent,a[1]+dy*extent];
  const end=[b[0]+ex*extent,b[1]+ey*extent];
  const len=separation(base,end),axis=capUnit(base,end);
  if(!axis||!(w>=11&&w<=236)||len<50||len>650||w>len*1.47)return null;
  const path=[];
  for(let side=0;side<2;side++){
    const nodes=[],directions=[];
    for(let j=0;j<=8;j++){
      const pos=5+side*36+j*4;
      const [x,y,u,v]=prediction.slice(pos,pos+4);
      const d=Math.hypot(u,v);
      if(d<.24)return null;
      nodes.push(capPlus(base,capRotate([x*len,y*w],axis)));
      directions.push(capRotate([u/d,v/d],axis));
    }
    // Re-estimate tangents after the change of aspect ratio. Preserve the
    // original approach at joins and average curvature in long smooth parts.
    for(let j=1;j<8;j++){
      const u=capUnit(nodes[j-1],nodes[j]),v=capUnit(nodes[j],nodes[j+1]);
      if(!u||!v)return null;
      const t=capUnit([0,0],u.map((q,l)=>q+v[l]+.26*directions[j][l]));
      if(t)directions[j]=t;
    }
    if(!side)path.push(...nodes[0]);
    else if(k)path.push(1,...nodes[0]);
    else if(separation(nodes[0],path.slice(-2))>.02)return null;
    for(let j=0;j<8;j++){
      const a=nodes[j],b=nodes[j+1],q=vectorTo(a,b);
      const d=separation(a,b);
      if(d<.48||Math.abs(capTurn(q,directions[j]))>1.54||Math.abs(capTurn(q,directions[j+1]))>1.54)return null;
      path.push(3,...capPlus(a,directions[j],d/3),...capPlus(b,directions[j+1],-d/3),...b);
    }
  }
  if(separation(path,path.slice(-2))<4)return null;
  path.push(1,...path.slice(0,2));
  return path;
}
function beadTargets(lines,start,brush,extent){
  const out=new Map();
  if(!brush?.beads||!brush?.tears||extent<=0)return out;
  for(const row of beadMap(lines)){
    const {i}=row,v=start[i];
    if(v.rings.length!==1||v.labels.length)continue;
    if(start.some((t,j)=>i!==j&&strokeLevels(t.hits,v.hits).some(u=>u>=0)))continue;
    const pred=beadGuess(row.x,brush.beads,brush.tears);
    const path=beadWrite(row,pred,brush.beads.k,extent);
    if(path)out.set(i,{path,mid:atPoint(row.a,row.b,.5)});
  }
  return out;
}
function beadScaled(target,step,levels,x,y){
  const {path,mid}=target;
  const scale=.75+.25*step/levels;
  return [transformArc(path,(a,b)=>[mid[0]+x+(a-mid[0])*scale,mid[1]+y+(b-mid[1])*scale])];
}

"use strict";
// A supporting plane through an undecorated left fall is sometimes too
// restrictive. Try the trained stem again, at the actual pair of contours.
// If the only obstruction is a sloping fold, move its shoulder locally.
// Long hooks should not disappear in order to make room for a small point.
function restConflict(p,i,start,states){
  const bad=[];
  for(let j=0;j<states.length;j++){
    if(j===i)continue;
    if(p.hits.every(a=>states[j].hits.every(b=>gapBound(a[0],b[0])>=12&&gapBound(a[1],b[1])>=12))){
      const keep=strokeLevels(start[i].hits,start[j].hits);
      if(keep.every(v=>v<=0))continue;
    }
    const a=strokeLevels(start[i].hits,start[j].hits),b=strokeLevels(p.hits,states[j].hits);
    if(!a.every((t,k)=>keepOpening(t,b[k])))bad.push(j);
  }
  return bad;
}
function restSlide(p,line,j,dx,dy){
  const y=line[3][0][1]*1000;
  const m=clamp((line[3].at(-1)[1]*1000-y)*.67,158,330);
  const loops=p.rings.map(r=>transformArc(ringInterval(r,0,r.curves.length),(a,b)=>{
    const t=clamp((b-y-94)/m,0,1),gain=1-t*t*(3-2*t);
    return [a+dx*gain,b+dy*gain];
  }));
  const state=pressPart(loops,j,line[4]);
  if(state.labels.length!==p.labels.length||state.labels.some((v,i)=>v.kind!==p.labels[i].kind||
       separation(v.f,p.labels[i].f)>18))return null;
  return state;
}
function restHook(lines,states,start,strength,steps,move,levels,extent){
  const change=[];
  for(const [i,line]of lines.entries()){
    if(line[0]!==0||line[2]!==4||line[3].at(-1)[1]-line[3][0][1]<.186||strength[i]>=levels)continue;
    if(states[i].labels[0]?.kind!==3)continue;
    const orig=states[i],old=strength[i],step=steps[i];
    const options=[[0,0],[step[1],step[2]],[10,0],[-10,0],[20,0],[-20,0],[0,13],[0,-13]];
    let best=null;
    for(const goal of [levels,levels-2]){
      if(old>=goal)continue;
      for(const [x,y]of options){
        const score=1.5*(levels-goal)+Math.hypot(x,y)/12;
        if(best&&score>=best.score)continue;
        const path=move(i,goal,x,y);
        const cand=pressPart(path,i,line[4]);
        if(cand.labels.length!==orig.labels.length||cand.labels[0]?.kind!==3)continue;
        const bad=restConflict(cand,i,start,states);
        if(!bad.length){best={score,cand,x,y,goal};continue}
        if(bad.length!==1)continue;
        const j=bad[0],z=lines[j],p=states[j];
        if(z[0]!==1||z[1]!==22||z[2]!==7||z[3][0][0]>=line[3][0][0])continue;
        states[i]=cand;
        for(const d of [10,20,30,40]){
          const penalty=score+d/22;
          if(best&&penalty>=best.score)break;
          const other=restSlide(p,z,j,-d,0);
          if(!other||!capClear(states,start,j,other))continue;
          best={score:penalty,cand,x,y,goal,j,other,d};
          break;
        }
        states[i]=orig;
      }
      if(best&&best.goal===levels&&best.score<3)break;
    }
    if(best){
      states[i]=best.cand;strength[i]=best.goal;
      if(best.other)states[best.j]=best.other;
      change.push([i,old,best.goal,Math.round(best.x),Math.round(best.y),best.j??-1,best.d??0]);
    }
  }
  return change;
}

"use strict";
// Search outward from an uninterrupted underside. The width and the
// exposed length before a junction are independent variables. A fixed
// cut too far back may hit another stroke or delete the root of a serif.
function scaleFragment(ring,first,last){
  const {curves}=ring,n=curves.length;
  const inc=curves[first],out=curves[last%n],p=inc.at(-1),q=out[0];
  const width=p[1]-q[1],span=p[0]-q[0];
  if(width<7||width>143||span< -72||span>289)return;
  const length=p[0]-inc[0][0],after=q[0]-out.at(-1)[0];
  const base=Math.max(inc[0][0],out.at(-1)[0]);
  if(length<11||after<11||Math.min(p[0],q[0])-base<4)return;
  const steps=[p[0],p[1]];
  let x=p[0],y=q[1],sum=0,prev=p;
  const s=tangentOf(curves[(first+1)%n],1);
  const t=tangentOf(curves[(last-1)%n],-1);
  if(last>first+2&&s[0]>.983&&curves[(first+1)%n].length===2)return;
  if(last>first+2&&t[0]<-.986&&curves[(last-1)%n].length===2)return;
  let path=0;
  for(let j=first+1;j<last;j++){
    const curve=curves[j%n];
    steps.push(curve.length-1,...curve.slice(1).flat());
    for(const a of curve.slice(1)){
      sum+=separation(a,prev);prev=a;
      if(a[0]<Math.min(p[0],q[0])-30||a[1]>p[1]+16)return;
    }
    const samples=curve.length===2?1:8;
    for(let k=1;k<=samples;k++){
      const a=traceArc(curve,k/samples);
      x=Math.max(x,a[0]);y=Math.min(y,a[1]);
    }
  }
  const rise=q[1]-y,reach=x-q[0],foot=x-p[0];
  if(sum>664||rise>171||reach>288||foot>143||reach>4*width+138)return;
  if(rise>5&&(reach<rise*.71||sum>2.6*(reach+width+rise)))return;
  const anchor=[x,.5*(p[1]+q[1])];
  return {p,q,anchor,reach,rise,foot,base,length,after,width,path:steps};
}
function scaleExamples(rings,hints){
  if(!hints.length)return [];
  const items=[];
  for(const ring of rings){
    if(ring.area>=0)continue;
    const {curves}=ring,n=curves.length;
    for(let j=0;j<n;j++){
      const s=curves[j],end=s.at(-1);
      if(s.length!==2||end[0]-s[0][0]<11||Math.abs(end[1]-s[0][1])>1.75)continue;
      for(let l=j+2;l<j+Math.min(n,27);l++){
        const h=curves[l%n];
        if(h.length!==2||h[0][0]-h[1][0]<11||Math.abs(h[0][1]-h[1][1])>1.75)continue;
        const b=scaleFragment(ring,j,l);
        if(!b)continue;
        const [x,y]=b.anchor;
        for(const [i,role,u,v,length]of hints){
          const error=Math.hypot((x-u)*.68,y-v)+Math.max(0,70-b.after)*.07+Math.max(0,90-b.length)*.05;
          if(error>161||Math.abs(y-v)>123||b.reach>length+48)continue;
          items.push({i,k:0,u:b.width,v:b.rise,error,b});
        }
      }
    }
  }
  const result=[];
  for(const v of items.sort((a,b)=>a.error-b.error)){
    if(result.some(t=>t.i===v.i||separation(t.b.anchor,v.b.anchor)<42))continue;
    result.push(v);
  }
  return result;
}

"use strict";
// The three pieces of an upright serif end at the outermost point,
// the apex and the return to the upper rail. Either join can be smooth.
function scaleExtreme(path,axis,sign){
  let best=-Infinity,index=0,t=0;
  const value=(i,u)=>traceArc(path[i],u)[axis]*sign;
  for(const [i,c]of path.entries()){
    const n=c.length===2?1:12;
    for(let j=0;j<=n;j++){
      const v=value(i,j/n);
      if(best<v){best=v;index=i;t=j/n}
    }
  }
  let lo=Math.max(0,t-1/12),hi=Math.min(1,t+1/12);
  for(let k=0;k<24;k++){
    const a=(2*lo+hi)/3,b=(lo+2*hi)/3;
    if(value(index,a)>value(index,b))hi=b;else lo=a;
  }
  const u=(lo+hi)*.5;
  if(value(index,u)>best+.003)t=u;
  return [index+t,traceArc(path[index],t)];
}
function scaleArticle(b){
  if(b.rise<.5&&Math.abs(b.reach)<3&&Math.abs(b.foot)<3){
    return {flat:true,x:b.p[0],y:b.anchor[1],f:[b.width,0,0,0,0,0],arcs:[]};
  }
  if(b.rise<7||b.reach<17||b.foot<1.5)return null;
  const curves=readRing(b.path);
  const [where,tip]=scaleExtreme(curves,0,1);
  const [base,peak]=scaleExtreme(curves,1,-1);
  if(!(where>0&&where<base&&base<curves.length))return null;
  const reach=tip[0]-b.q[0],rise=b.q[1]-peak[1];
  const fraction=(tip[1]-b.q[1])/b.width,apex=(tip[0]-peak[0])/reach;
  if(fraction<-.64||fraction>.95||apex<.08||apex>1)return null;
  const times=[0,where,base,curves.length];
  const pieces=times.slice(0,3).map((s,j)=>readRing(ringInterval({curves},s,times[j+1])));
  const spans=pieces.map(capSection);
  if(spans.some(p=>!p))return null;
  const arcs=spans.flat();
  if(!arcs.every(Number.isFinite))return null;
  const f=[b.width,reach,rise,tip[0]-b.p[0],fraction,apex];
  return {flat:false,x:tip[0],y:b.anchor[1],f,arcs};
}
function scaleScore(queries,records){
  const items=[];
  for(const {b,i}of records){
    const t=scaleArticle(b);
    if(!t)continue;
    for(const {i:id,x,y,cue}of queries){
      const dx=t.x-x,dy=t.y-y;
      const d=Math.hypot(.86*dx,dy*1.37);
      if(d>112||Math.abs(dy)>76)continue;
      items.push({...t,cue,i,id,d,dx,dy});
    }
  }
  const found=[];
  for(const t of items.sort((a,b)=>a.d-b.d)){
    if(found.some(r=>r.i===t.i||r.id===t.id))continue;
    found.push(t);
  }
  return found;
}
function scaleBook(items){
  const n=items.length;
  if(n<8||new Set(items.map(t=>t.c)).size<5)return null;
  const flat=items.filter(t=>t.flat).length;
  if(flat>.86*n)return {flat:true};
  if(flat>.18*n)return null;
  const refs=items.filter(t=>!t.flat);
  const list=refs.map(t=>[...t.cue,...t.f,t.dx,t.dy,...t.arcs]);
  return {flat:false,list};
}

"use strict";
function scaleSignals(lines,i){
  const [kind,head,tail,points,hint]=lines[i];
  if(!hint||hint[0]!==0||kind!==0||tail!==0)return null;
  const [x,y]=points.at(-1),[a,b]=points[0];
  const length=x-a;
  if(length<.11||Math.abs(y-b)>.01)return null;
  let ceiling=1,floor=1,free=1,following=1,left=length,across=0,net=0,over=0,under=0;
  const field=Array(12).fill(1);
  for(const [j,[type,,end,pts]]of lines.entries()){
    if(i===j)continue;
    const [p,q]=pts[0],[r,s]=pts.at(-1);
    if(type===0&&Math.abs(q-s)<.017){
      if(Math.min(x,r)-Math.max(a,p)>.06){
        if(q<y){ceiling=Math.min(ceiling,y-q);over++}
        if(q>y){floor=Math.min(floor,q-y);under++}
        net++;
      }
      if(p>x-.014&&Math.abs(q-y)<.067)following=Math.min(following,p-x);
    }
    let touch=false;
    for(let k=1;k<pts.length;k++){
      const [l,m]=pts[k-1],[u,v]=pts[k];
      if(m<=y&&v>=y||m>=y&&v<=y){
        const loc=l+(u-l)*(y-m)/(v-m||1);
        if(loc<=x+.022&&loc>=a-.02){left=Math.min(left,x-loc);touch=true}
        if(loc>x+.022)free=Math.min(free,loc-x);
      }
      const dx=u-x,dy=v-y;
      if(Math.abs(dx)>.55||Math.abs(dy)>.41)continue;
      const col=dx<-.15?0:dx<-.048?1:dx<.044?2:3,row=dy<-.047?0:dy>.047?2:1;
      const idx=4*row+col,dist=Math.hypot(dx+(2-col)*.09,dy);
      field[idx]=Math.min(field[idx],dist);
    }
    across+=+touch;
  }
  const cue=[length*1.8,x*2-1,y*2-1,+!!head,lines.length*.06,net*.25,over*.25,under*.25,
    Math.min(.48,left)*3,Math.exp(-7*left),Math.exp(-5*free),Math.exp(-8*following),
    across*.41,Math.exp(-6*ceiling),Math.exp(-6*floor),...field.map(t=>Math.exp(-7*t))];
  return {i,x:x*1000,y:y*1000,cue};
}
function scaleMap(lines){
  return lines.map((_,i)=>scaleSignals(lines,i)).filter(Boolean);
}

"use strict";
const scaleCache=new WeakMap();
function scaleChart(book,net){
  if(scaleCache.has(book))return scaleCache.get(book);
  const {list}=book;
  const mean=Array(8).fill(0),s=mean.slice();
  for(const v of list)for(let j=0;j<8;j++)mean[j]+=v[27+j]/list.length;
  for(const v of list)for(let j=0;j<8;j++)s[j]+=(v[27+j]-mean[j])**2/list.length;
  const sd=s.map((v,j)=>Math.max([.6,6,3,.8,.017,.012,8,6][j],Math.sqrt(v)));
  const matrix=craftRidge(28,8,22,.27,list.map(v=>{
    const u=v.slice(0,27),q=craftMLP(u,net).map(z=>2.85*Math.tanh(z/2.85));
    const err=q.map((w,j)=>(v[27+j]-mean[j])/sd[j]-w);
    return [1,...u,...err];
  }));
  const result={mean,sd,matrix};
  scaleCache.set(book,result);
  return result;
}
function scaleAim(item,book,net){
  const {cue}=item;
  const {mean,sd,matrix}=scaleChart(book,net);
  const x=[1,...cue];
  return craftMLP(cue,net).map((t,j)=>{
    let v=2.85*Math.tanh(t/2.85);
    if(j<6)for(let k=0;k<x.length;k++)v+=x[k]*matrix[k][28+j];
    return mean[j]+sd[j]*v;
  });
}

"use strict";
// Join solutions through the two local profiles of a rail. In a
// hand in which a transition is smooth, keep it smooth after scaling.
function scaleForm(book,v){
  const {sd}=scaleCache.get(book);
  const weight=[.74,1.04,1,.52,.3,.28];
  const scores=book.list.map(t=>weight.reduce((s,w,i)=>s+w*Math.abs(t[i+27]-v[i])/sd[i],0));
  const m=Math.min(...scores);
  const weights=scores.map(x=>Math.exp(-.83*(x-m)));
  const sum=weights.reduce((s,y)=>s+y,0);
  const out=Array(51).fill(0);
  for(const [j,t]of book.list.entries()){
    for(let i=0;i<51;i++)out[i]+=weights[j]/sum*t[i+35];
  }
  return out;
}
function scaleAt(stations,form){
  const traced=[],directions=[];
  const path=stations[0].slice();
  for(let j=0;j<3;j++){
    const a=stations[j],b=stations[j+1],p=form.slice(j*17,j*17+17);
    const axis=capUnit(a,b),d=vectorTo(a,b);
    if(!axis)return;
    const run=[a],ts=[];
    for(let i=1;i<=3;i++)run.push(capPlus(a,capRotate(p.slice(2*i-1,2*i+1),d)));
    run.push(b);
    for(let i=0;i<=4;i++){
      const t=capUnit([0,0],p.slice(7+2*i,9+2*i));
      if(!t)return;
      ts.push(capRotate(t,axis));
    }
    traced.push(run);directions.push(ts);
  }
  let length=0;
  const corners=[],seams=[];
  for(let j=0;j<=3;j++){
    const u=j===0?[1,0]:directions[j-1][4],v=j===3?[-1,0]:directions[j][0];
    const turn=capTurn(u,v);
    if(Math.abs(turn)<.39){
      const avg=!j?u:j===3?v:capUnit([0,0],capPlus(u,v));
      if(j)directions[j-1][4]=avg;
      if(j<3)directions[j][0]=avg;
    }else if(Math.abs(turn)>2.96)return;
    else seams.push(j);
  }
  for(let j=0;j<3;j++){
    const arr=traced[j],dirs=directions[j];
    if(seams.includes(j))corners.push([length,...arr[0]]);
    const axis=capUnit(arr[0],arr[4]);
    if(arr.every((p,k)=>Math.abs(localAxes(vectorTo(arr[0],p),axis)[1])<.19&&
        Math.abs(capTurn(axis,dirs[k]))<.025)){
      path.push(1,...arr[4]);length+=separation(arr[0],arr[4]);continue;
    }
    for(let m=0;m<4;m++){
      const p=arr[m],q=arr[m+1],t=dirs[m],w=dirs[m+1],v=vectorTo(p,q);
      const d=separation(p,q);
      if(d<.55||Math.abs(capTurn(v,t))>1.47||Math.abs(capTurn(v,w))>1.47)return;
      path.push(3,...capPlus(p,t,d/3),...capPlus(q,w,-d/3),...q);
      length+=d;
    }
  }
  if(seams.includes(3))corners.push([length,...stations[3]]);
  return {path,corners,length};
}
function scaleDraw(item,pose,form,f,placement=1,magnitude=1){
  if(Math.max(Math.abs(f[5]),Math.abs(f[7]))>.012)return;
  const [width,reach,rise,foot,frac,apex,dx]=pose;
  const w=f[3],depth=f[2];
  if(w<11||w>137||width<6||width>142||reach<27||rise<10||apex<.13||apex>.95||frac<-.75||frac>1)return;
  const ratio=clamp(w/width,.4,1.4);
  const X=depth+placement*clamp(item.x+dx-f[0]-depth,-43,43);
  const q=clamp(Math.min(magnitude*ratio**.06,(X-4)/reach),.05,1.29);
  if(q<.49)return;
  const W=reach*q,H=rise*ratio**.045*clamp(magnitude,.6,1.2);
  const Y=w/2,base=[X-foot*q,Y],tip=[X,(frac-.5)*w];
  const high=[X-W*apex,-Y-H],left=[X-W,-Y];
  if(base[0]<4||left[0]<3||H>161)return;
  const st=scaleAt([base,tip,high,left],form);
  if(!st)return;
  const size=base[0]+st.length+left[0];
  const knots=st.corners.map(([t,x,y])=>[96*(base[0]+t)/size,x,y]);
  const path=[0,Y,1,...st.path,1,0,-Y];
  return {path,knots,ordered:true,segments:3,ok:true,apex:[X,W,H]};
}
function scalePlans(lines,row,brush,extent){
  if(!brush?.serifs||brush.serifs.flat)return {};
  const ledger={},book=brush.serifs;
  for(const [idx,[layer,k,f]]of row[1].entries()){
    if(k!==0)continue;
    const i=row[0][layer][0],item=scaleSignals(lines,i);
    if(!item)continue;
    const pose=scaleAim(item,book,brush.scale),form=scaleForm(book,pose);
    const trials=[];
    for(const [x,y]of [[1,1],[.44,.92],[.12,.8]]){
      const t=scaleDraw(item,pose,form,f,0,y);
      if(t)trials.push(t);
    }
    if(trials.length)ledger[idx]=trials;
  }
  return ledger;
}

// Change the extension by changing the length of the horizontal stroke.
// The cut then moves together with its fitted tip and stays a fixed
// distance from the end, as in the measurement of printed strokes.
function scaleAdjust(lines,states,start,brush,extent){
  const changed=[];
  if(!brush?.serifs||brush.serifs.flat)return changed;
  const [wx=1,xx=.92,yy=.32]=brush.gain.slice(3);
  for(const item of scaleMap(lines)){
    const {i}=item,part=states[i],label=part.labels[0];
    if(label?.kind!==0)continue;
    const {f}=label;
    if(Math.max(Math.abs(f[5]),Math.abs(f[7]))>.012||f[3]<10||f[3]>150)continue;
    const pose=scaleAim(item,brush.serifs,brush.scale);
    const x=f[0]+f[2],y=f[1],left=lines[i][3][0][0]*1000;
    const dx=clamp((item.x+pose[6]-x)*xx,-39,48);
    const dy=clamp((item.y+pose[7]-y)*yy,-22,22);
    const dw=clamp((pose[0]/f[3]-1)*wx,-.34,1.14);
    const dwx=clamp(dx/Math.max(127,x-left),-.14,.215);
    const contour=part.rings.map(r=>ringInterval(r,0,r.curves.length));
    for(const [k,[p,q,h]] of [[1,1,1],[1,1,0],[1,.48,0],[.72,0,0],[.38,.2,0]].entries()){
      const map=(u,v)=>[u+p*dwx*(u-left)*extent,
        v+(q*dw*(v-y)+h*dy)*extent];
      if(!dwx&&!dw&&!dy)break;
      const draft=pressPart(contour.map(a=>transformArc(a,map)),i,lines[i][4]);
      if(draft.labels[0]?.kind!==0||!capClear(states,start,i,draft))continue;
      states[i]=draft;
      changed.push([i,k]);break;
    }
  }
  return changed;
}

"use strict";
// A vertical stroke can turn to the right and rise again. Locate the
// two straight rails of the downstroke, then follow its whole return.
// Horizontal runs at the top or at another crossing are left untouched.
function larkMatch(ring,start,stop){
  const segments=ring.curves,n=segments.length;
  const p=segments[start].at(-1),q=segments[stop%n][0];
  const w=q[0]-p[0],offset=p[1]-q[1];
  if(w<13||w>184||offset< -49||offset>202)return;
  const list=ringInterval(ring,start+1,stop%n);
  const parts=readRing(list).filter(s=>separation(s[0],s.at(-1))>.1);
  if(parts.length<3||parts.length>68)return;
  let x=-Infinity,y=-Infinity;
  const samples=[];
  for(const [j,curve]of parts.entries()){
    const m=curve.length===2?1:12;
    for(let l=0;l<=m;l++){
      const [a,b]=traceArc(curve,l/m);
      x=Math.max(x,a);y=Math.max(y,b);
      samples.push([a,b,j+l/m]);
    }
  }
  const width=x-p[0],pivot=q[0]+(x-q[0])*.402;
  if(width<Math.max(125,w+89)||width>991||y-p[1]>265||y-p[1]<-1||
      y-q[1]>266||y-q[1]<5||width<w*1.75)return;
  let lo=-1,hi=-1,outer=0,inner=0;
  const mid=[];
  for(let j=1;j<samples.length;j++){
    const [u,v]=samples[j-1],[a,b]=samples[j];
    if((u>=pivot)===(a>=pivot))continue;
    mid.push([v+(b-v)*(pivot-u)/(a-u),j]);
  }
  if(mid.length!==2)return;
  [[outer,lo],[inner,hi]]=mid;
  if(y-outer>29||outer-inner<9||outer-inner>155||outer-inner>w*1.58)return;
  if(samples.slice(0,lo).some(([a,b])=>a<p[0]-15||b<p[1]-12)||
     samples.slice(hi).some(([a,b])=>a<q[0]-10||b<q[1]-15))return;
  let h=Infinity,top;
  for(let j=lo;j<hi;j++)if(samples[j][1]<h){h=samples[j][1];top=samples[j]}
  if(inner-h<28||outer-h>521||x-top[0]>267)return;
  return {p,q,w,x,y:outer,pivot,inner,top,path:parts[0][0].concat(...parts.map(s=>[s.length-1,...s.slice(1).flat()]))};
}
function larkExamples(rings,hints){
  if(!hints.some(t=>t[1]<2))return [];
  const items=[];
  for(const r of rings){
    if(r.area>=0)continue;
    const {curves}=r,n=curves.length;
    const vertical=s=>s.length===2&&Math.abs(s[1][0]-s[0][0])<3;
    for(let j=0;j<n;j++){
      const a=curves[j];
      if(!vertical(a)||a[1][1]-a[0][1]<14)continue;
      for(let t=j+4;t<j+Math.min(71,n);t++){
        const h=curves[t%n];
        if(!vertical(h)||h[0][1]-h[1][1]<12)continue;
        const b=larkMatch(r,j,t);
        if(!b)continue;
        for(const [i,k,u,v,x,y] of hints){
          if(k>1)continue;
          const error=Math.hypot(.8*(b.x-x-24),b.y-y-39,b.p[0]+b.w*.5-u);
          if(error<206)items.push({i,k,error,u:b.w,v:b.y-b.inner,b});
        }
      }
    }
  }
  const chosen=[];
  for(const s of items.sort((a,b)=>a.error-b.error)){
    if(chosen.some(t=>t.i===s.i||separation(t.b.p,s.b.p)<36))continue;
    chosen.push(s);
  }
  return chosen;
}

"use strict";
function larkSignal(lines,i){
  const [type,head,tail,points]=lines[i];
  if(type!==3||tail!==5)return;
  const [x,y]=points.at(-1),[a,b]=points[0],w=x-a,h=y-b;
  if(w<.125||h<.1||points[1][0]-a>.012||Math.abs(points.at(-2)[1]-y)>.013)return;
  // Distances along the rising stroke to the nearest foreign stroke.
  const locs=[[x,y],[x-.046,y-.13],[x-.05,y-.23],[x-.05,y-.34],[x-.143,y-.142],
              [x-.14,y-.269],[(x+a)*.5,y-.12],[a,y],[a,y-.13],[a,b]];
  const gaps=locs.map(()=>1);
  let left=1,above=1,dots=1,right=1;
  for(const [j,[kind,u,v,st]]of lines.entries()){
    if(i===j)continue;
    for(let p=1;p<st.length;p++){
      const [q,r]=st[p-1],[s,t]=st[p],dx=s-q,dy=t-r;
      for(let k=0;k<locs.length;k++){
        const [xx,yy]=locs[k],m=Math.min(1,Math.max(0,((xx-q)*dx+(yy-r)*dy)/(dx*dx+dy*dy||1)));
        const d=Math.hypot(q+dx*m-xx,r+dy*m-yy);
        gaps[k]=Math.min(gaps[k],d);
        if(k===2&&u===7&&v===8)dots=Math.min(dots,d);
      }
      if(Math.min(q,s)<x+.011&&Math.max(q,s)>x-.09&&t<y-.012)above=Math.min(above,y-t);
      if(r>y-.32&&r<y+.05){
        if(q>x-.008)right=Math.min(right,q-x);
        else if(q>a&&q<x-.05)left=Math.min(left,x-q);
      }
    }
  }
  const cue=[a*2-1,b*2-1,x*2-1,y*2-1,w*2,h*2,+!head,+(head===32),lines.length*.06,
    Math.min(2,w/h)*.68,Math.min(2,h/w)*.57,Math.exp(-4*w),Math.exp(-4*h),
    ...[left,above,dots,right,...gaps].map(v=>Math.exp(-6*v))];
  return {cue,i,a:a*1000,b:b*1000,x:x*1000,y:y*1000};
}
function larkMap(lines){return lines.map((s,i)=>larkSignal(lines,i)).filter(Boolean)}

"use strict";
// Meet both sides of the bowl on the same plumb line. Divide the
// remaining return at the original corners or equal arc lengths.
function larkMeet(curves,pivot){
  const acc=[0],times=[0],meet=[];
  let old=curves[0][0];
  for(const [i,c]of curves.entries()){
    const n=c.length===2?1:24;
    for(let j=1;j<=n;j++){
      const p=traceArc(c,j/n);
      if((old[0]<pivot)!==(p[0]<pivot)){
        let a=(j-1)/n,b=j/n;
        for(let u=0;u<22;u++){
          const m=(a+b)/2;
          if((traceArc(c,m)[0]<pivot)===(old[0]<pivot))a=m;else b=m;
        }
        meet.push(i+(a+b)/2);
      }
      acc.push(acc.at(-1)+separation(old,p));times.push(i+j/n);
      old=p;
    }
  }
  function lookup(x,xs,ys){
    let j=0;
    while(j+2<xs.length&&xs[j+1]<x)j++;
    return ys[j]+clamp((x-xs[j])/(xs[j+1]-xs[j]||1),0,1)*(ys[j+1]-ys[j]);
  }
  return {meet,at:d=>lookup(d,acc,times),length:t=>lookup(t,times,acc)};
}
function larkFeature(b){
  const curves=readRing(b.path);
  const point=t=>t===curves.length?curves.at(-1).at(-1):ringPoint({curves},t);
  const {meet,at,length}=larkMeet(curves,b.pivot);
  if(meet.length!==2)return;
  const [m,n]=meet,turns=[],sign=[];
  for(let i=1;i<curves.length;i++){
    const [a,v]=capDirection(curves[i-1],-1),[x,y]=capDirection(curves[i],1);
    const r=Math.atan2(a*y-v*x,a*x+v*y);
    if(Math.abs(r)<.338)continue;
    if(i<=m||i>=n||Math.abs(r)>2.62)return;
    turns.push(i);sign.push(r>0?"+":"-");
  }
  const style=sign.join("")||".";
  if(style!=="."&&style!=="--"&&style!=="---"&&style!=="+--")return;
  if(!turns.length){
    const s=length(b.top[2]),span=Math.min(b.w*.54,.24*(length(n)-s),.23*(s-length(m)));
    if(span<6)return;
    turns.push(at(s-span),at(s+span));
  }
  if(turns.length===2)turns.unshift(at(length(m)*.38+length(turns[0])*.62));
  const times=[0,m,...turns,n,curves.length];
  const ans=[];
  for(let j=0;j<6;j++){
    if(times[j+1]-times[j]<=.00001)return;
    const sect=capSection(readRing(ringInterval({curves},times[j],times[j+1])));
    if(!sect)return;
    ans.push(...sect);
  }
  const y=point(m)[1],inner=point(n)[1],z=turns.map(t=>point(t));
  const [r,t,l]=z;
  if(Math.abs(t[1]-b.top[1])>95||Math.abs(l[1]-b.top[1])>80||
     inner-l[1]<19||t[0]-l[0]<4||t[0]-l[0]>174||t[1]>r[1]+24)return;
  const f=[b.w,y-inner,y-b.p[1],inner-b.q[1],...z.flatMap(([x,k])=>[b.x-x,y-k])];
  const chords=times.slice(1).flatMap((t,i)=>vectorTo(point(times[i]),point(t)));
  return {arcs:ans,chords,f,style,x:b.x,y,left:b.p[0]+b.w*.5};
}
function larkScore(queries,records){
  const items=[];
  for(const {b,i} of records){
    const t=larkFeature(b);
    if(!t)continue;
    for(const {i:id,a,x,y,cue}of queries){
      const dx=t.x-x,dy=t.y-y;
      const d=Math.hypot(t.left-a,dx-40,dy-53);
      if(d>171||Math.abs(dx-48)>116||Math.abs(dy-62)>87)continue;
      items.push({...t,cue,i,id,d,dx,dy});
    }
  }
  const found=[];
  for(const t of items.sort((a,b)=>a.d-b.d)){
    if(found.some(r=>r.i===t.i||r.id===t.id))continue;
    found.push(t);
  }
  return found;
}
function larkBook(items){
  if(items.length<5)return;
  const groups=new Map();
  for(const t of items){
    if(!groups.has(t.style))groups.set(t.style,[]);
    groups.get(t.style).push(t);
  }
  const top=Array.from(groups.values()).sort((a,b)=>b.length-a.length)[0];
  if(top.length<5||top.length<items.length*.58||new Set(top.map(t=>t.c)).size<4)return;
  return {style:top[0].style,list:top.map(t=>[...t.cue,...t.f,t.dx,t.dy,...t.arcs,...t.chords])};
}

"use strict";
const larkCache=new WeakMap();
function larkAim(item,sheet,model){
  if(!larkCache.has(sheet)){
    const floor=[1,1,4,2,1,3,.8,8,.8,8,6,6];
    const mean=floor.map((_,j)=>sheet.list.reduce((s,r)=>s+r[27+j],0)/sheet.list.length);
    const sd=floor.map((f,j)=>Math.max(f,Math.sqrt(sheet.list.reduce((s,r)=>s+(r[27+j]-mean[j])**2,0)/sheet.list.length)));
    larkCache.set(sheet,{mean,sd});
  }
  const {mean,sd}=larkCache.get(sheet);
  const pose=craftMLP(item.cue,model).map((v,j)=>mean[j]+sd[j]*2.85*Math.tanh(v/2.85));
  // Select curvature and endpoint tangents separately from the position.
  const logs=sheet.list.map(t=> {
    let z=Math.abs(t[4]-item.cue[4])*4+Math.abs(t[5]-item.cue[5])*.65;
    for(const j of [0,1,7,9])z+=Math.abs(t[27+j]-pose[j])/sd[j]*.315;
    return -z;
  });
  const m=Math.max(...logs),w=logs.map(x=>Math.exp(x-m)),s=w.reduce((a,b)=>a+b);
  return {pose,arcs:{list:sheet.list,weights:w}};
}
// Preserve the direction of straight stems and the level of both
// sides of a bowl. Uniform rotation of the chord makes long letters
// wavy and can almost close the white of a narrow rising tip.
function larkProfile(i,a,b,sheet){
  const size=vectorTo(a,b),len=separation(a,b);
  if(len<3)return;
  const data=[];
  for(const [j,r]of sheet.list.entries()){
    const chord=r.slice(141+2*i,143+2*i);
    const axis=capUnit([0,0],chord);
    const source=r.slice(39+17*i,56+17*i);
    if(!axis)continue;
    const scale=size.map((v,k)=>v/chord[k]);
    let weight=sheet.weights[j];
    if(i!==3&&i!==2){
      if(scale.some(x=>x<=.055||x>6))continue;
      weight*=Math.exp(-Math.abs(Math.log(scale[0]/scale[1]))*.85);
    }
    if(i===2||i===3){
      const c=capUnit(a,b);
      const path=[a],ts=[];
      for(let j=0;j<3;j++)path.push(capPlus(a,capRotate(source.slice(1+2*j,3+2*j),size)));
      path.push(b);
      for(let j=0;j<=4;j++)ts.push(capRotate(source.slice(7+2*j,9+2*j),c));
      data.push({weight,path,ts});
      continue;
    }
    const affine=p=>p.map((v,k)=>v*scale[k]);
    const ts=[],path=[a];
    for(let j=0;j<3;j++)path.push(capPlus(a,affine(capRotate(source.slice(1+2*j,3+2*j),chord))));
    path.push(b);
    for(let j=0;j<=4;j++){
      const d=capRotate(source.slice(7+2*j,9+2*j),axis);
      const v=capUnit([0,0],affine(d));
      if(!v)return;
      ts.push(v);
    }
    data.push({weight,path,ts});
  }
  if(!data.length)return;
  const sum=data.reduce((s,v)=>s+v.weight,0);
  const mean=(field,j)=>[0,1].map(k=>data.reduce((s,v)=>s+v.weight*v[field][j][k],0)/sum);
  const path=[a],ts=[];
  for(let j=1;j<4;j++)path.push(mean("path",j));
  path.push(b);
  for(let j=0;j<=4;j++){
    const d=capUnit([0,0],mean("ts",j));
    if(!d)return;
    ts.push(d);
  }
  return {path,ts};
}
function larkBowl(points,arcs,style){
  const paths=[],dirs=[];
  for(let i=0;i<6;i++){
    const p=larkProfile(i,points[i],points[i+1],arcs);
    if(!p)return;
    paths.push(p.path);dirs.push(p.ts);
  }
  dirs[0][0]=[0,1];dirs[5][4]=[0,-1];
  for(let j=1;j<6;j++){
    const a=dirs[j-1][4],b=dirs[j][0],u=capTurn(a,b);
    if(j===2&&style.length===3||(j===3||j===4)&&style!=="."){
      if(Math.abs(u)>2.79)return;
    }else{
      const mean=capUnit([0,0],capPlus(a,b));
      if(!mean||Math.abs(u)>1.54)return;
      dirs[j-1][4]=dirs[j][0]=mean;
    }
  }
  dirs[0][4]=dirs[1][0]=[1,0];
  dirs[4][4]=dirs[5][0]=[-1,0];
  const out=points[0].slice();
  for(const [i,pts]of paths.entries()){
    const d=dirs[i],base=capUnit(pts[0],pts[4]);
    if(pts.every((p,j)=>Math.abs(localAxes(vectorTo(pts[0],p),base)[1])<.27&&Math.abs(capTurn(d[j],base))<.04)){
      out.push(1,...pts[4]);continue;
    }
    for(let j=0;j<4;j++){
      const p=pts[j],q=pts[j+1],a=d[j],b=d[j+1],v=vectorTo(p,q),dist=separation(p,q);
      if(dist<.6||Math.max(Math.abs(capTurn(v,a)),Math.abs(capTurn(v,b)))>1.65)return;
      out.push(3,...capPlus(p,a,dist/3),...capPlus(q,b,-dist/3),...q);
    }
  }
  return out;
}
function larkHead(part){
  const layer=part.rings.reduce((m,r,j)=>Math.abs(r.area)>Math.abs(part.rings[m].area)?j:m,0);
  const main=part.rings[layer],{curves}=main;
  let l=-1,r=-1,u=14,v=11;
  for(const [j,s]of curves.entries()){
    if(s.length!==2||Math.abs(s[0][0]-s[1][0])>2)continue;
    const d=s[1][1]-s[0][1];
    if(d>u){u=d;l=j}
    if(-d>v){v=-d;r=j}
  }
  if(l<0||r<0)return;
  const outer=curves[l][0],inner=curves[r][1],width=inner[0]-outer[0];
  if(width<14||width>195||Math.abs(outer[1]-inner[1])>59)return;
  const head=ringInterval(main,r+1,l);
  return {layer,head,width,x:(inner[0]+outer[0])*.5,upper:Math.max(outer[1],inner[1])};
}
function larkLoop(item,top,pred,style,shrink,dx,flex){
  const {pose:f,arcs}=pred;
  const [w,h,g,inside,rx,ry,tx,ty,lx,ly,off,below]=f;
  const W=top.width+clamp(w-top.width,-39,52)*flex;
  const X=item.x+clamp(off,0,131)+dx;
  const y=Math.min(991,item.y+clamp(below,-37,138));
  const r=top.x+W*.5,a=top.x-W*.5,pivot=r+(X-r)*.402;
  const thick=clamp(h*(1-.27*(1-flex)),14,158),c=y-thick;
  if(X-r<91||X>1014||w<15||h<12||ty<54||lx<=tx+4||lx>X-r-23)return;
  const rise=y-ry,limit=style.length===3?rise-31:y-48;
  const upper=limit+(y-ty-limit)*shrink;
  const points=[[a,y-g],[pivot,y],[X-rx,rise],[X-tx,upper],[X-lx,upper+ty-ly],
                [pivot,c],[r,c-inside]];
  if(points[0][1]<top.upper+8||points[6][1]<top.upper+8||upper+ty-ly>c-22)return;
  if(style.length!==3)points[2][1]=Math.max(rise,upper+11);
  const p=larkBowl(points,arcs,style);
  if(!p)return;
  const head=transformArc(top.head,(u,v)=>[top.x+(u-top.x)*W/top.width,v]);
  return [...head,1,...p,1,head[0],head[1]];
}

function larkSimple(path){
  const {x,y}=path;
  for(let j=1;j<x.length;j++){
    const a=x[j-1],b=y[j-1],u=x[j]-a,v=y[j]-b;
    for(let k=j+2;k<x.length;k++){
      const p=x[k-1]-a,q=y[k-1]-b,m=x[k]-x[k-1],n=y[k]-y[k-1];
      const d=u*n-v*m;
      if(Math.abs(d)<1e-8)continue;
      const s=(p*n-q*m)/d,t=(p*v-q*u)/d;
      if(s>1e-6&&s<1-1e-6&&t>1e-6&&t<1-1e-6)return false;
    }
  }
  return true;
}
function larkReplace(lines,states,start,brush){
  const changes=[],book=brush?.risers;
  if(!book)return changes;
  for(const item of larkMap(lines)){
    const {i}=item,part=states[i];
    const top=larkHead(part);
    if(!top||part.labels.length||Math.abs(top.x-item.a)>101)continue;
    const pred=larkAim(item,book,brush.rise);
    const variants=[[1,0,1],[1,-15,1],[.78,-14,.89],[.75,0,.55],[.64,-26,.47],[.58,-34,.13]];
    for(const [n,t]of variants.entries()){
      const path=larkLoop(item,top,pred,book.style,...t);
      if(!path)continue;
      const paths=part.rings.map((r,j)=>j===top.layer?path:ringInterval(r,0,r.curves.length));
      const alt=pressPart(paths,i,lines[i][4]);
      if(alt.labels.length||!alt.hits[top.layer].every(larkSimple))continue;
      if(!capClear(states,start,i,alt))continue;
      states[i]=alt;
      changes.push([i,n,book.style]);break;
    }
  }
  return changes;
}

"use strict";
// Look both up the stroke and across the space beyond the tip.
// The curve being designed and the identity of the letter are absent.
function quillSignal(lines,i){
  const [type,head,tail,p,hint]=lines[i];
  if(!hint||hint[0]===0||p.length<3)return;
  const [k,x,y,len]=hint,axis=axes[k],last=p.at(-1);
  const dirs=[],n=p.length;
  for(const j of [0,Math.floor((n-2)/2),n-3,n-2]){
    const [u,v]=localAxes(vectorTo(p[j],p[j+1]),axis),l=Math.hypot(u,v);
    if(l<.0001)return;
    dirs.push(u/l,v/l);
  }
  const near=Array(16).fill(1);
  const end=last;
  let refs=0,across=0,front=1,back=1;
  const normal=k===3;
  const where=normal?[[0,.16],[0,.24],[0,.31],[-.11,.23],[-.15,.16],[-.10,0]]:
    [[.04,.075],[.04,-.075],[-.1,.095],[-.1,-.095],[-.24,.09],[-.24,-.09]];
  for(const [j,[kind,,,other,q]]of lines.entries()){
    if(j===i)continue;
    if(q&&q[0]===k)refs++;
    let crossing=false;
    for(let h=1;h<other.length;h++){
      const [a,b]=localAxes(vectorTo(end,other[h-1]),axis);
      const [u,v]=localAxes(vectorTo(end,other[h]),axis);
      const dx=u-a,dy=v-b;
      if(Math.min(a,u)>.39||Math.max(a,u)<-.57||Math.min(b,v)>.53||Math.max(b,v)<-.5)continue;
      if((b<=0)!==(v<=0)){
        const px=a-b*dx/(dy||1);
        if(px>0)front=Math.min(front,px);else back=Math.min(back,-px);
        if(px<.014&&px>-.23)crossing=true;
      }
      for(let h=0;h<6;h++){
        const [e,r]=where[h],c=clamp(((e-a)*dx+(r-b)*dy)/(dx*dx+dy*dy||1),0,1);
        near[h]=Math.min(near[h],Math.hypot(e-a-c*dx,r-b-c*dy));
      }
      const endpoint=h+1===other.length,which=v<-.024?0:v>.024?2:1;
      const cell=6+which*3+(u<-.12?0:u<.04?1:2);
      near[cell]=Math.min(near[cell],Math.hypot(u,v));
      if(endpoint)near[15]=Math.min(near[15],Math.hypot(u,v));
    }
    if(crossing)across++;
  }
  const cue=[+(k===1),+(k===2),+(k===3),+(type===0),+(type>=2),+!head,+(head===22),
    +(head===7),p[0][0]*2-1,p[0][1]*2-1,x*.002-1,y*.002-1,len*.002,Math.exp(-len*.004),
    lines.length*.055,...dirs,refs*.43,across*.58,Math.exp(-front*6),Math.exp(-back*6),
    ...near.map(v=>Math.exp(-7*v))];
  return {cue,i,k,x,y};
}
function quillMap(lines){return lines.map((_,i)=>quillSignal(lines,i)).filter(Boolean)}

"use strict";
// Two corners for a clipped stroke, three if an extra facet or spur
// survives. Dot-like endings and an unsupported turn pattern will be
// handled by the general pen.
function quillFeature(t){
  const {kind:k,f,path}=t;
  if(!k)return;
  const form=capRead(k,f,path,axes[k]);
  if(!form||(form.sig!=="--"&&form.sig!=="---"))return;
  const [depth,width,tilt,flare]=form.pose;
  const p=form.points,third=p.length===6;
  const n=third?3:2;
  if(k!==3){
    if(p[1]-p.at(-1)<6||p[1]-p.at(-1)>226||Math.abs(f[5])>.93||Math.abs(f[7])>.93)return;
    if(p[0]<-75||p.at(-2)<-75||Math.max(...p.filter((_,i)=>!(i%2)))< -13)return;
  }else{
    if(p[1]<76||p[1]>351||Math.abs(p[1]-p[3])>75||p[2]-p[0]<5||Math.abs(f[7])>.35)return;
    if(third&&Math.abs(p[4])>40)return;
  }
  const [a,b]=axes[k],y=k===3?0:.5*(p[1]+p.at(-1));
  const u=f[0]+a*depth-b*y,v=f[1]+b*depth+a*y;
  const knots=third?p:p.concat([0,0]);
  const coords=[width,tilt,flare,...knots];
  const arcs=form.curves.flat();
  if(!third)arcs.push(...Array(17).fill(0));
  if(!coords.concat(arcs).every(Number.isFinite))return;
  return {n,depth,coords,u,v,arcs};
}
function quillScore(queries,records){
  const possible=[];
  for(const rec of records){
    const t=quillFeature(rec);
    if(!t)continue;
    const {stroke:i,kind:k}=rec;
    for(const q of queries){
      if(q.k!==k)continue;
      const dx=t.u-q.x,dy=t.v-q.y,d=Math.hypot(dx,dy-(k===3?46:0));
      if(d>(k===3?99:113))continue;
      possible.push({...t,i,id:q.i,cue:q.cue,d,dx,dy,k});
    }
  }
  const out=[];
  for(const r of possible.sort((a,b)=>a.d-b.d)){
    if(out.some(t=>t.id===r.id||t.i===r.i))continue;
    out.push(r);
  }
  return out;
}
function quillRow(t){return [...t.cue,t.depth,...t.coords,t.dx,t.dy,...t.arcs]}
function quillBook(items){
  const used=Array(4).fill(null);
  for(let k=1;k<=3;k++){
    const all=items.filter(t=>t.k===k);
    const only=all.filter(t=>t.n===2);
    const focus=only.length*2>=all.length?only:all.filter(t=>t.n===3);
    if(focus.length<6||new Set(focus.map(t=>t.c)).size<4||focus.length<.68*all.length)continue;
    used[k]={n:focus[0].n,list:focus.map(quillRow)};
  }
  return used;
}

"use strict";
const quillCache=new WeakMap();
function quillChart(s,net){
  if(quillCache.has(s))return quillCache.get(s);
  const floor=[4,.045,.021,2,7,2,7,1,4,9,8],unit=[66,.29,.07,63,81,56,81,45,65,35,40];
  const mean=floor.map((_,j)=>s.list.reduce((v,r)=>v+r[44+j],0)/s.list.length);
  const sd=floor.map((f,j)=>Math.max(f,Math.sqrt(s.list.reduce((v,r)=>v+(r[44+j]-mean[j])**2,0)/s.list.length)));
  const card=[s.n-2,...mean.map((v,j)=>v/unit[j]-.5),...sd.map((v,j)=>v/unit[j])];
  const rows=craftRidge(45,11,36,.26,s.list.map(r=>{
    const x=r.slice(0,43).concat(r[43]/62-2.5);
    const y=craftMLP(x.concat(card),net);
    const residual=y.map((v,j)=>(r[44+j]-mean[j])/sd[j]-3.35*Math.tanh(v/3.35));
    return [1,...x,...residual];
  }));
  const result={mean,sd,card,rows};
  quillCache.set(s,result);return result;
}
function quillAim(item,depth,s,net){
  const {mean,sd,card,rows}=quillChart(s,net);
  const x=[...item.cue,depth/62-2.5];
  return craftMLP(x.concat(card),net).map((v,j)=>{
    let r=3.35*Math.tanh(v/3.35)+rows[0][45+j];
    for(let i=0;i<x.length;i++)r+=x[i]*rows[i+1][45+j];
    return mean[j]+sd[j]*r;
  });
}
function quillCompare(s,pose,depth){
  const {sd}=quillCache.get(s);
  const logs=s.list.map(r=>{
    let score=Math.abs(depth-r[43])*.026;
    for(const j of [0,1,2,4,5,6])score+=Math.abs(pose[j]-r[44+j])/sd[j]*[.35,.5,.31,0,.43,.18,.33][j];
    return -score;
  });
  const best=Math.max(...logs),weights=logs.map(x=>Math.exp(x-best)),sum=weights.reduce((a,b)=>a+b);
  const arcs=Array(68).fill(0);
  for(const [i,r]of s.list.entries()){
    for(let j=0;j<arcs.length;j++)arcs[j]+=weights[i]/sum*r[55+j];
  }
  return arcs;
}

"use strict";
// Only the broad, three-cornered vertical hook gets this alternate
// outline. Other tips retain the corner-aware pen after resizing.
function quillPose(f,goal){
  const [d,w,t]=capPose(f),[thick,tilt]=goal;
  if(w<12||w>224||thick<8||Math.abs(t-tilt)>.88||Math.abs(t)>.995)return;
  const ratio=clamp(w/thick,.56,1.75),p=[[0,w*.5]];
  const max=Math.max(goal[3],goal[5],goal[7]);
  for(let j=0;j<3;j++){
    const x=d+(goal[3+2*j]-max)*ratio**.22;
    const y=goal[4+2*j]*ratio**.12;
    if(x<2||x>d+.1||Math.abs(y)>369)return;
    p.push([x,y]);
  }
  p.push([0,-w*.5]);
  if(p[2][0]-p[1][0]<5||p[1][1]<w*.65||p[2][1]<w*.68)return;
  return p;
}
function quillPath(f,goal,form){
  const n=3,anchors=quillPose(f,goal);
  if(!anchors)return;
  let len=0,last;
  const knots=[],path=anchors[0].slice();
  for(let j=0;j<=n;j++){
    const a=anchors[j],b=anchors[j+1],u=capUnit(a,b),v=vectorTo(a,b);
    if(!u||separation(a,b)<3.75)return;
    const src=form.slice(j*17,j*17+17);
    const points=[a],dir=[];
    for(let m=0;m<3;m++)points.push(capPlus(a,capRotate(src.slice(1+m*2,3+m*2),v)));
    points.push(b);
    for(let m=0;m<=4;m++){
      const t=capUnit([0,0],src.slice(7+2*m,9+2*m));
      if(!t)return;
      dir.push(capRotate(t,u));
    }
    if(j===0)dir[0]=[f[4],f[5]];
    if(j===n)dir[4]=[-f[6],-f[7]];
    if(j){
      const angle=capTurn(last,dir[0]);
      if(angle>-.25||angle< -2.91)return;
      knots.push([len,...a]);
    }
    last=dir[4];
    if(points.every((p,t)=>Math.abs(localAxes(vectorTo(a,p),u)[1])<.144&&Math.abs(capTurn(dir[t],u))<.016)){
      len+=separation(a,b);path.push(1,...b);continue;
    }
    for(let t=0;t<4;t++){
      const p=points[t],q=points[t+1],d=separation(p,q),axis=capUnit(p,q);
      if(!axis||d<.48||Math.abs(capTurn(dir[t],axis))>1.54||Math.abs(capTurn(dir[t+1],axis))>1.54)return;
      path.push(3,...capPlus(p,dir[t],d/3),...capPlus(q,dir[t+1],-d/3),...q);
      len+=d;
    }
  }
  return {path,knots:knots.map(([s,x,y])=>[96*s/len,x,y]),ordered:true,segments:n+1,ok:true};
}

function quillPlans(lines,row,brush,ledger){
  const s=brush.quills?.[3];
  if(s?.n!==3||s.list.reduce((t,v)=>t+v[44],0)<90*s.list.length)return ledger;
  for(const [idx,[layer,k,f]]of row[1].entries()){
    if(k!==3)continue;
    const item=quillSignal(lines,row[0][layer][0]);
    if(item?.k!==k)continue;
    const pose=quillAim(item,f[2],s,brush.taper);
    const t=quillPath(f,pose,quillCompare(s,pose,f[2]));
    if(t)ledger[idx]=[t];
  }
  return ledger;
}
function quillContour(part,item,goal,s,weight,travel,turn){
  const {k}=item,f=part.labels[0].f;
  const [u,v]=axes[k],d=f[2],w=f[3];
  const [width,tilt]=goal;
  if(w<12||width<11||w>203||width>185)return;
  const origin=f.slice(0,2);
  const far=localAxes([item.x+goal[9]-f[0],item.y+goal[10]-f[1]],axes[k]);
  const ox=clamp(far[0]-d,-42,48)*travel;
  const c=k===3?0:(goal[4]+goal[2*s.n+2])*.5;
  const oy=clamp(far[1]-c,-55,55)*turn;
  const scale=clamp(width/w-1,-.36,1.03)*weight;
  const t=.5*(f[5]/f[4]+f[7]/f[6]);
  if(!Number.isFinite(t)||Math.abs(t)>1.55)return;
  const len=item.cue[12]*500;
  if(len<d+26)return;
  if(k===3){
    const y0=f[1]+d-len;
    const angle=clamp((f[7]/f[6]),-.13,.13);
    // A vertical shaft must stay ruled. In the frame pointing down,
    // local y is leftward. Stretch the stroke as a whole.
    const shift=clamp(oy,-11,11)*.54;
    const length=clamp(ox/len,-.06,.08);
    const sw=clamp(scale,-.26,.34);
    return (a,b)=>[
      a-shift+(a-origin[0]+angle*(b-origin[1]))*sw,
      b+(b-y0)*length
    ];
  }
  const before=clamp(len-d-8,46,318);
  return (a,b)=>{
    const [x,y]=localAxes([a-origin[0],b-origin[1]],axes[k]);
    const b0=clamp(1+x/before,0,1),r=b0*b0*(3-2*b0);
    const dx=r*ox;
    const dy=r*(oy+scale*(y-t*clamp(x,-116,d)));
    return [a+u*dx-v*dy,b+v*dx+u*dy];
  };
}
function quillAdjust(lines,states,start,brush,extent){
  const changes=[];
  const [dw=.77,dx=.42,dy=.4]=brush.gain.slice(6);
  if(!brush.quills)return changes;
  for(const item of quillMap(lines)){
    const {i,k}=item,part=states[i],s=brush.quills[k];
    if(!s||part.labels[0]?.kind!==k)continue;
    const f=part.labels[0].f,goal=quillAim(item,f[2],s,brush.taper);
    const paths=part.rings.map(r=>ringInterval(r,0,r.curves.length));
    for(const [h,[w,x,y]]of [[1,1,1],[1,0,0],[.55,.65,.6],[.36,0,0]].entries()){
      const move=quillContour(part,item,goal,s,dw*w*extent,dx*x*extent,dy*y*extent);
      if(!move)break;
      const loops=paths.map(p=>transformArc(p,move));
      const result=pressPart(loops,i,lines[i][4]);
      if(result.labels.length!==1||result.labels[0].kind!==k||
        Math.abs(f[2]-result.labels[0].f[2])>1.5)continue;
      if(!result.hits[result.labels[0].layer].every(larkSimple))continue;
      if(!capClear(states,start,i,result))continue;
      states[i]=result;changes.push([i,h]);break;
    }
  }
  return changes;
}

"use strict";
// One print reader for the offline training splits and local fonts.
// No examples of query letters are retained. Each reader uses its own
// subset of the card. A short or incomplete card can still be useful.
function craftNotes(lines){
  const boxes=lintelLinks(lines);
  for(const link of boxes)if(link.low)link.info=[0,1].map(j=>lintelContext(link,lines,j));
  return {boxes,dots:beadMap(lines),rises:larkMap(lines),serifs:scaleMap(lines),sweeps:quillMap(lines)};
}
function craftEntry(c,t){
  const {stroke:i,kind:k,f,path,error}=t;
  const s=capRead(k,f,path);
  if(!s)return;
  const sig=s.sig==="."?1:Array.from(s.sig).reduce((h,v)=>h*2+(v==="+"?1:0),1);
  const raw=[c.codePointAt(0),i,k,0,error,...s.pose,sig,...s.points,...s.curves.flat()];
  if(raw.length>84||!raw.every(Number.isFinite))return;
  return Array.from({length:84},(_,j)=>Math.fround(raw[j]||0));
}
function craftObserve(c,rings,guide,q,slot=-1){
  const entries=[],fold=[],doors=[];
  let dots=[],risers=[],serifs=[],quills=[];
  const caption=t=>({...t,c});
  if(slot<32){
    for(const t of capExamples(rings,guide.entries)){
      const row=craftEntry(c,t);
      if(row)entries.push(row);
    }
    for(const {i,k,u,v,b}of bendExamples(rings,guide.folds)){
      const h=bendReading(k,u,v,b);
      if(h)fold.push({...h,c,i});
    }
    for(const t of lintelExamples(rings,guide.doors)){
      const h=lintelRead(t.k,t.u,t.v,t.b);
      if(h)doors.push({...t,c,h});
    }
    if(q.serifs.length){
      const samples=scaleExamples(rings,guide.ends.filter(t=>t[1]===0));
      serifs=scaleScore(q.serifs,samples).map(caption);
    }
    if(q.sweeps.length){
      const set=findSamples(rings,guide.ends).map(t=>({
        kind:t.kind,stroke:t.stroke,f:t.f,path:ringInterval(rings[t.layer],t.lo,t.hi)
      }));
      quills=quillScore(q.sweeps,set).map(caption);
    }
  }
  if(slot<48&&q.dots.length)dots=beadScore(q.dots,beadExamples(rings,guide.dots)).map(caption);
  if(q.rises.length)risers=larkScore(q.rises,larkExamples(rings,guide.rises)).map(caption);
  return {entries,fold,doors,dots,risers,serifs,quills};
}
function craftPanel(rows,k){
  const group=rows.filter(t=>t[2]===k);
  if(group.length<5)return null;
  const n=Array(16).fill(0);
  for(const row of group)n[row[9]]++;
  const sig=n.indexOf(Math.max(...n)),cnt=Math.floor(Math.log2(sig));
  const subset=group.filter(t=>t[9]===sig);
  if(subset.length<Math.max(5,.57*group.length)||new Set(subset.map(r=>r[0])).size<3)return null;
  const marks=[0,0,0,0,0,0,0];marks[k]=1;
  for(let j=0;j<cnt;j++)marks[4+j]=((sig>>(cnt-1-j))&1)*2-1;
  const values=subset.map(r=>{
    const out=Array(78).fill(0);
    for(let j=0;j<4;j++)out[j]=r[j+5];
    for(let j=0;j<cnt;j++){
      const x=r[10+2*j],y=r[11+2*j];
      out[4+2*j]=x;
      out[5+2*j]=y-(x+out[0])*Math.tan(out[2]);
    }
    for(let j=0;j<17*(cnt+1);j++)out[10+j]=r[10+2*cnt+j];
    return out;
  });
  return {marks,values};
}
function craftSheet(collected){
  const list=k=>collected.flatMap(v=>v[k]);
  const entries=list("entries");
  const panels=[0,1,2,3].map(k=>craftPanel(entries,k));
  const fold=bendSet(list("fold")).map(bank=>bank&&({
    role:bank.role,bunch:bank.bunch.map(({pose,draw})=>({pose,draw}))
  }));
  return {
    panels,fold,
    doors:lintelProfile(list("doors")),beads:beadBook(list("dots")),
    serifs:scaleBook(list("serifs")),risers:larkBook(list("risers"))||null,
    quills:quillBook(list("quills"))
  };
}
function craftRead(core,index,card,skip=new Set()){
  const collected=[];
  for(const [slot,c] of Array.from(card.letters).entries()){
    if(skip.has(c))continue;
    const rings=readFace(core,c,index);
    if(!rings.length)continue;
    collected.push(craftObserve(c,rings,card.guides[c],card.context[c],slot));
  }
  return craftSheet(collected);
}

"use strict";
// Project stroke widths and offsets together. Only replace a layer if the
// original stroke number and selection of editable terminals survive.
function craftDraft(core,model,card,text,raw,brush,extent=1){
  const lines=pressModule(core,text);
  const {adjustments,centers}=model(lines,card),n=lines.length,levels=8;
  const shifts=adjustments.map(a=>a.map(v=>v*extent));
  const pairs=corridorPlan(core,lines,card,shifts,brush.air,extent,brush.gain);
  const layers=pressModule(core,JSON.stringify(shifts.map(v=>v.slice(0,2))),!!card[7],levels);
  if(!raw)raw=readStrokes(lines.map((s,i)=>[s[4],layers[0][i]]),false);
  const start=sourceParts(raw,n);
  const base=originalStrokes(raw,n);
  const dots=beadTargets(lines,start,brush,extent);
  const move=(i,k,x=0,y=0)=>{
    if(k&&dots.has(i))return beadScaled(dots.get(i),k,levels,x,y);
    const [, ,dx,dy,sx,sy]=shifts[i],t=k/levels,[cx,cy]=centers[i];
    const original=layers[k][i]||layers[0][i];
    return original.map(p=>transformArc(p,(u,v)=>[
      u+x+t*(dx*1000+(u-cx*1000)*sx),
      v+y+t*(dy*1000+(v-cy*1000)*sy)
    ]));
  };
  const rough=list=>list.map(p=>contactOutline(p,false,4));
  const steps=relaxInk(start,base.map(rough),base.map((p,i)=>rough(move(i,levels))),pairs,brush.gain);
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
          const [a,b,c,cx,cy,mx,my]=steps[i];
          const paths=move(i,k,b*t,c*t).map(p=>transformArc(p,(x,y)=>[x-(x-cx)*mx*t,y-(y-cy)*my*t]));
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
  const restored=restHook(lines,states,start,strength,steps,move,levels,extent);
  const risers=larkReplace(lines,states,start,brush);
  const ledges=scaleAdjust(lines,states,start,brush,extent);
  const tips=quillAdjust(lines,states,start,brush,extent);
  const entries=capAll(lines,states,start,brush);
  const folds=bendApply(lines,states,start,brush);
  const boxes=lintelApply(lines,states,start,brush,extent);
  const exact=!tips.length&&!ledges.length&&!risers.length&&!boxes.length&&!folds.length&&entries.length===0&&left.every(v=>v===0);
  const row=exact?raw:pressUnite(states);
  const f=raw[1].map(([layer,k])=>[raw[0][layer][0],k]);
  if(f.length!==row[1].length||row[1].some(([layer,k],i)=>f[i][0]!==row[0][layer][0]||f[i][1]!==k))
    throw Error("筆端が対応しません。");
  const variants=quillPlans(lines,row,brush,scalePlans(lines,row,brush,extent));
  return {row,variants,stats:{
    entries,ledges,tips,risers,restored,folds,boxes,drops:Array.from(dots.keys()).map(i=>[i,strength[i]]),
    strength,levels,moved,phase,extent,extrapolated:n>32
  }};
}

"use strict";
// Input is supplied by the editor. Neither branch fetches data or
// references the file system. Each job gets a new short-lived worker.
self.onmessage=async e=>{
  const {module,net,card,files,brush,file,index,skip=[]}=e.data;
  try{
    const core=(await WebAssembly.instantiate(module,{})).instance.exports;
    if(file){
      openFace(core,file,index);
      postMessage({sheet:craftRead(core,index,card,new Set(skip))});
      return;
    }
    const model=pressNet(net),output=[];
    for(const [c,text,raw] of files)output.push([c,craftDraft(core,model,card,text,raw,brush)]);
    postMessage({output});
  }catch(error){
    postMessage({error:error instanceof WebAssembly.RuntimeError?
      "手本と原稿を確認してください。":String(error.message||error)});
  }
};
