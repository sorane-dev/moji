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
