"use strict";
// All exported linear layers use (output, input) row-major weights and
// SiLU, with a linear final layer. Retain doubles through calibration.
function craftMLP(a,model){
  for(const [j,[w,b]]of model.entries()){
    const output=[];
    for(let k=0;k<b.length;k++){
      let z=b[k];const row=w[k];
      for(let i=0;i<a.length;i++)z+=a[i]*row[i];
      output.push(j===model.length-1?z:z/(1+Math.exp(-z)));
    }
    a=output;
  }
  return a;
}
// Gauss-Jordan on ridge-regularized normal equations, one or more
// right hand sides. The positive diagonal prior keeps every pivot > 0.
function craftSolve(mat){
  const n=mat.length,m=mat[0].length;
  for(let i=0;i<n;i++){
    const a=mat[i],d=a[i];
    if(!(d>0&&Number.isFinite(d)))throw Error("手本から筆端の補正量を求められません。");
    for(let j=i;j<m;j++)a[j]/=d;
    for(let k=0;k<n;k++){
      if(k===i)continue;
      const b=mat[k],v=b[i];
      for(let j=i;j<m;j++)b[j]-=a[j]*v;
    }
  }
  return mat;
}
function craftRidge(n,m,strength,constant,examples){
  const mat=Array.from({length:n},(_,i)=>{
    const row=Array(n+m).fill(0);
    row[i]=(i?1:constant)*strength;
    return row;
  });
  for(const x of examples){
    for(let i=0;i<n;i++)for(let j=0;j<n+m;j++)mat[i][j]+=x[i]*x[j];
  }
  return craftSolve(mat);
}
