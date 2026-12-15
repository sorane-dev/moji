"use strict";
// The entry and tail are on opposite sides of a pair of smooth paths.
// A round exit has a shared endpoint. A straight exit has a second edge.
function beadNose(curves,p){
  let index=-1,best=0,t=0;
  function dist(i,r){return separation(p,traceArc(curves[i],r))}
  for(let i=0;i<curves.length;i++){
    for(let j=0;j<=16;j++){
      const d=dist(i,j/16);
      if(d>best){best=d;index=i;t=j/16}
    }
  }
  let lo=Math.max(0,t-.0625),hi=Math.min(1,t+.0625);
  for(let j=0;j<23;j++){
    const u=lo+(hi-lo)/3,v=hi-(hi-lo)/3;
    if(dist(index,u)>dist(index,v))hi=v;else lo=u;
  }
  let where=index+.5*(lo+hi);
  if(Math.abs(where-Math.round(where))<.001)where=Math.round(where);
  if(!(where>0&&where<curves.length))return null;
  const q=traceArc(curves[Math.floor(where)],where%1);
  return {q,where};
}
function beadRead(k,b){
  const {path,p,index}=b;
  const curves=readRing(path);
  let q=b.q,where=index;
  if(!k){
    const peak=beadNose(curves,p);
    if(!peak)return null;
    q=peak.q;where=peak.where;
  }
  const d=separation(p,q);
  if(!(d>=52&&d<610))return null;
  const axis=vectorTo(p,q).map(v=>v/d);
  const chart=curves.map(s=>s.map(w=>localAxes(vectorTo(p,w),axis)));
  const parts=[ringInterval({curves:chart},0,where),ringInterval({curves:chart},where+k,curves.length)];
  const rows=parts.map(t=>bendSection(readRing(t)));
  if(rows.some(x=>!x))return null;
  const trace=rows.flat();
  const heights=trace.filter((_,i)=>i%4===1);
  const w=Math.max(...heights)-Math.min(...heights);
  if(w<11||w>245||w>d*1.39)return null;
  if(Math.max(...trace.filter((_,i)=>i%4===0))>d*1.46)return null;
  const shape=trace.map((v,i)=>v/(i%4===0?d:i%4===1?w:1));
  if(!shape.every(Number.isFinite))return null;
  return {p,q,d,w,axis,shape,k};
}
function beadScore(rows,items){
  const options=[];
  for(const item of items){
    const t=beadRead(item.k,item.b);
    if(!t)continue;
    for(const {i,x,a,b}of rows){
      const d=separation(a,b);
      const angle=Math.hypot(t.axis[0]-x[0],t.axis[1]-x[1]);
      const da=separation(t.p,a),db=separation(t.q,b);
      if(da>124||db>174||angle>.81||t.d>d*2+40||t.d<.5*d)continue;
      const err=Math.hypot(da,db,.53*(t.d-d),90*angle);
      if(err>189)continue;
      const y=[...vectorTo(a,t.p),...vectorTo(b,t.q),t.w];
      options.push({i,x,y,d:t.d,w:t.w,h:item.u,shape:t.shape,k:item.k,error:err,id:item.i});
    }
  }
  const accepted=[];
  for(const v of options.sort((a,b)=>a.error-b.error)){
    if(accepted.some(q=>q.i===v.i||q.id===v.id))continue;
    accepted.push(v);
  }
  return accepted;
}
function beadBook(clean){
  const counts=[0,0];
  for(const t of clean)counts[t.k]++;
  const k=+(counts[1]>counts[0]);
  const match=clean.filter(v=>v.k===k);
  if(match.length<4||match.length<clean.length*.75||new Set(match.map(v=>v.c)).size<3)return null;
  return {k,match:match.map(({x,y,d,w,h,shape})=>[...x,...y,d,w,h,...shape])};
}
