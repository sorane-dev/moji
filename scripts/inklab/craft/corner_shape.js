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
