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
