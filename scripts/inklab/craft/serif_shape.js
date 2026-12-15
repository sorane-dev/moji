"use strict";
// The three pieces of an upright serif end at the outermost point,
// the apex and the return to the upper rail. Either join can be smooth.
function scaleExtreme(path,axis,sign){
  let best=-Infinity,index=0,t=0;
  const value=(i,u)=>traceArc(path[i],u)[axis]*sign;
  for(const [i,c]of path.entries()){
    const n=c.length===2?1:12;
    for(let j=0;j<=n;j++){
      const v=value(i,j/n);
      if(best<v){best=v;index=i;t=j/n}
    }
  }
  let lo=Math.max(0,t-1/12),hi=Math.min(1,t+1/12);
  for(let k=0;k<24;k++){
    const a=(2*lo+hi)/3,b=(lo+2*hi)/3;
    if(value(index,a)>value(index,b))hi=b;else lo=a;
  }
  const u=(lo+hi)*.5;
  if(value(index,u)>best+.003)t=u;
  return [index+t,traceArc(path[index],t)];
}
function scaleArticle(b){
  if(b.rise<.5&&Math.abs(b.reach)<3&&Math.abs(b.foot)<3){
    return {flat:true,x:b.p[0],y:b.anchor[1],f:[b.width,0,0,0,0,0],arcs:[]};
  }
  if(b.rise<7||b.reach<17||b.foot<1.5)return null;
  const curves=readRing(b.path);
  const [where,tip]=scaleExtreme(curves,0,1);
  const [base,peak]=scaleExtreme(curves,1,-1);
  if(!(where>0&&where<base&&base<curves.length))return null;
  const reach=tip[0]-b.q[0],rise=b.q[1]-peak[1];
  const fraction=(tip[1]-b.q[1])/b.width,apex=(tip[0]-peak[0])/reach;
  if(fraction<-.64||fraction>.95||apex<.08||apex>1)return null;
  const times=[0,where,base,curves.length];
  const pieces=times.slice(0,3).map((s,j)=>readRing(ringInterval({curves},s,times[j+1])));
  const spans=pieces.map(capSection);
  if(spans.some(p=>!p))return null;
  const arcs=spans.flat();
  if(!arcs.every(Number.isFinite))return null;
  const f=[b.width,reach,rise,tip[0]-b.p[0],fraction,apex];
  return {flat:false,x:tip[0],y:b.anchor[1],f,arcs};
}
function scaleScore(queries,records){
  const items=[];
  for(const {b,i}of records){
    const t=scaleArticle(b);
    if(!t)continue;
    for(const {i:id,x,y,cue}of queries){
      const dx=t.x-x,dy=t.y-y;
      const d=Math.hypot(.86*dx,dy*1.37);
      if(d>112||Math.abs(dy)>76)continue;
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
function scaleBook(items){
  const n=items.length;
  if(n<8||new Set(items.map(t=>t.c)).size<5)return null;
  const flat=items.filter(t=>t.flat).length;
  if(flat>.86*n)return {flat:true};
  if(flat>.18*n)return null;
  const refs=items.filter(t=>!t.flat);
  const list=refs.map(t=>[...t.cue,...t.f,t.dx,t.dy,...t.arcs]);
  return {flat:false,list};
}
