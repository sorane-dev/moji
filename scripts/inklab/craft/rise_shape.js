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
