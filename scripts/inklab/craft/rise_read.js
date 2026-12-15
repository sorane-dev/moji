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
