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
