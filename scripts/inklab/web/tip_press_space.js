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
