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
