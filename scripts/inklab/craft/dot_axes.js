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
