"use strict";
function paperRuns(page,axis,key){
  const {pixels,n}=page,offset=axis?n*key:key,step=axis?1:n;
  const out=[];
  for(let i=0;i<n;){
    if(pixels[offset+step*i]<128){i++;continue}
    let sum=0;
    const l=i;
    while(i<n&&pixels[offset+step*i]>=128)sum+=pixels[offset+step*i++]/255;
    const a=l>0?pixels[offset+step*(l-1)]/255:0,b=i<n?pixels[offset+step*i]/255:0;
    const w=(a+sum+b)/n,center=(l+i+b-a)/n*.5;
    out.push({center,w});
  }
  return out;
}
function sectionMeasure(page,probe,cap=true){
  const {n,cache}=page;
  const {c,lo,hi,u,v,i,j,ax,sl,sr}=probe;
  const both=i!==j;
  const rows=[];
  const steps=Math.max(6,Math.min(20,Math.floor((hi-lo)*n*.44)));
  const access=both?Math.max(.043,Math.min(.113,(v-u)*.64)):.084;
  for(let k=0;k<steps;k++){
    const t=.125+.75*(k+.5)/steps;
    const key=Math.floor(n*(lo+(hi-lo)*t)),off=(key+.5)/n-c;
    if(key<0||key>=n)continue;
    const list=cache[ax*n+key]??=paperRuns(page,ax,key);
    let found=null,score=Infinity;
    for(let m=0;m<list.length-(+both);m++){
      const a=list[m],b=list[m+(+both)];
      if(cap&&(Math.min(a.w,b.w)<.008||Math.max(a.w,b.w)>.185))continue;
      const x=a.center-u-sl*off,y=b.center-v-sr*off;
      const gap=both?b.center-a.center-.5*(a.w+b.w):0;
      if(both&&gap<.0025)continue;
      const distance=(Math.abs(x)+Math.abs(y))*.5+Math.abs(x-y)*.42;
      if(distance>access||distance>=score)continue;
      found={x,y,w:a.w,h:b.w,gap};score=distance;
    }
    if(found)rows.push(found);
  }
  const nobs=rows.length;
  if(!nobs)return [0,0,0,0,0,0,0];
  function median(list){
    const v=list.sort((a,b)=>a-b),k=v.length>>1;
    return (v[k]+v[(v.length-1)>>1])*.5;
  }
  const a=["x","y","w","h","gap"].map(k=>median(rows.map(r=>r[k]*1000)));
  const err=median(rows.map(({x,y,w,h})=>
    Math.max(Math.abs(x*1000-a[0]),Math.abs(y*1000-a[1]),Math.abs(w*1000-a[2]),Math.abs(h*1000-a[3]))));
  return [nobs/steps,err,...a];
}
