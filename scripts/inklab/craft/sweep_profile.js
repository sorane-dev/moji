"use strict";
const quillCache=new WeakMap();
function quillChart(s,net){
  if(quillCache.has(s))return quillCache.get(s);
  const floor=[4,.045,.021,2,7,2,7,1,4,9,8],unit=[66,.29,.07,63,81,56,81,45,65,35,40];
  const mean=floor.map((_,j)=>s.list.reduce((v,r)=>v+r[44+j],0)/s.list.length);
  const sd=floor.map((f,j)=>Math.max(f,Math.sqrt(s.list.reduce((v,r)=>v+(r[44+j]-mean[j])**2,0)/s.list.length)));
  const card=[s.n-2,...mean.map((v,j)=>v/unit[j]-.5),...sd.map((v,j)=>v/unit[j])];
  const rows=craftRidge(45,11,36,.26,s.list.map(r=>{
    const x=r.slice(0,43).concat(r[43]/62-2.5);
    const y=craftMLP(x.concat(card),net);
    const residual=y.map((v,j)=>(r[44+j]-mean[j])/sd[j]-3.35*Math.tanh(v/3.35));
    return [1,...x,...residual];
  }));
  const result={mean,sd,card,rows};
  quillCache.set(s,result);return result;
}
function quillAim(item,depth,s,net){
  const {mean,sd,card,rows}=quillChart(s,net);
  const x=[...item.cue,depth/62-2.5];
  return craftMLP(x.concat(card),net).map((v,j)=>{
    let r=3.35*Math.tanh(v/3.35)+rows[0][45+j];
    for(let i=0;i<x.length;i++)r+=x[i]*rows[i+1][45+j];
    return mean[j]+sd[j]*r;
  });
}
function quillCompare(s,pose,depth){
  const {sd}=quillCache.get(s);
  const logs=s.list.map(r=>{
    let score=Math.abs(depth-r[43])*.026;
    for(const j of [0,1,2,4,5,6])score+=Math.abs(pose[j]-r[44+j])/sd[j]*[.35,.5,.31,0,.43,.18,.33][j];
    return -score;
  });
  const best=Math.max(...logs),weights=logs.map(x=>Math.exp(x-best)),sum=weights.reduce((a,b)=>a+b);
  const arcs=Array(68).fill(0);
  for(const [i,r]of s.list.entries()){
    for(let j=0;j<arcs.length;j++)arcs[j]+=weights[i]/sum*r[55+j];
  }
  return arcs;
}
