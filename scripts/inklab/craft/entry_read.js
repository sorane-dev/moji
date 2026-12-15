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
