"use strict";
const scaleCache=new WeakMap();
function scaleChart(book,net){
  if(scaleCache.has(book))return scaleCache.get(book);
  const {list}=book;
  const mean=Array(8).fill(0),s=mean.slice();
  for(const v of list)for(let j=0;j<8;j++)mean[j]+=v[27+j]/list.length;
  for(const v of list)for(let j=0;j<8;j++)s[j]+=(v[27+j]-mean[j])**2/list.length;
  const sd=s.map((v,j)=>Math.max([.6,6,3,.8,.017,.012,8,6][j],Math.sqrt(v)));
  const matrix=craftRidge(28,8,22,.27,list.map(v=>{
    const u=v.slice(0,27),q=craftMLP(u,net).map(z=>2.85*Math.tanh(z/2.85));
    const err=q.map((w,j)=>(v[27+j]-mean[j])/sd[j]-w);
    return [1,...u,...err];
  }));
  const result={mean,sd,matrix};
  scaleCache.set(book,result);
  return result;
}
function scaleAim(item,book,net){
  const {cue}=item;
  const {mean,sd,matrix}=scaleChart(book,net);
  const x=[1,...cue];
  return craftMLP(cue,net).map((t,j)=>{
    let v=2.85*Math.tanh(t/2.85);
    if(j<6)for(let k=0;k<x.length;k++)v+=x[k]*matrix[k][28+j];
    return mean[j]+sd[j]*v;
  });
}
