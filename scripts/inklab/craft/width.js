"use strict";
// Estimate the two widths jointly. The marks are anonymous, and the
// distances are in thousandths of the em when they leave the model.
function corridorWidth(row,card,network){
  const f=row.x,axis=row.ax,nominal=axis?(card[2]+1)*78.125:(card[3]+1)*62.5;
  if(!(nominal>=8&&nominal<=190))return null;
  const pitch=Math.max(35,f[8]*200);
  let a=[nominal/60-1,f[1]*nominal/pitch,f[1]*Math.exp(-pitch/nominal),
    card[6]-card[4],card[5]-.5*card[4],card[7]*.36,...f];
  a=craftMLP(a,network);
  const [x,y]=a.slice(0,2).map(z=>Math.tanh(z)*34);
  const [w,h]=a.slice(2,4).map(z=>nominal*(1+.75*Math.tanh(z)));
  return [x,y,w,h,pitch+y-x-.5*(w+h),1/(1+Math.exp(-a[4]))];
}
function corridorMedian(values){
  const v=values.sort((a,b)=>a-b),j=v.length>>1;
  return values.length?.5*(v[j]+v[(v.length-1)>>1]):NaN;
}
function corridorProbe(parts,row){
  const spans=[],band=[],ax=row.ax;
  for(let j=0;j<11;j++){
    const probe=1000*(row.lo+(row.hi-row.lo)*(.12+.76*(j+.5)/11));
    let best=0,left=0,right=0;
    for(const p of parts){
      contactSpans(ax?p:{x:p.y,y:p.x},probe,band);
      for(let k=0;k+1<band.length;k+=2){
        const a=band[k],b=band[k+1];
        if(b-a>best){best=b-a;left=a;right=b}
      }
    }
    if(best>4)spans.push([best,left,right]);
  }
  if(spans.length<4)return null;
  return [0,1,2].map(k=>corridorMedian(spans.map(v=>v[k])));
}
function corridorPlan(core,lines,card,shifts,network,extent,tuning){
  if(!network||!extent)return [];
  const records=aisleMap(lines);
  if(!records.length)return [];
  const layers=pressModule(core,JSON.stringify(shifts.map(v=>v.slice(0,2))),!!card[7],1);
  const charts=shifts.map((_,i)=>({weight:0,width:0,move:0,stick:null}));
  const pairs=[];
  for(const r of records){
    const v=corridorWidth(r,card,network);
    if(!v)continue;
    const [x,y,w,h,gap,conf]=v;
    const both=r.i!==r.j;
    function add(j,move,width){
      const item=charts[j];
      if(!both)item.stick=r;
      const weight=(both?1.1:1)*Math.max(.08,conf*conf);
      item.weight+=weight;
      item.width+=weight*width;
      item.move+=weight*move;
    }
    add(r.i,x,w);
    if(both){
      add(r.j,y,h);
      if(conf>.38)pairs.push({r,gap,conf});
    }
  }
  for(const [i,chart] of charts.entries()){
    if(!chart.stick||!layers[1][i])continue;
    const v=shifts[i],axis=chart.stick.ax,k=1-axis;
    const body=corridorProbe(layers[1][i].map(p=>contactOutline(p,false,4)),chart.stick);
    if(!body)continue;
    const {weight}=chart;
    const target=chart.width/weight;
    const scale=1+v[k+4];
    const alpha=extent*clamp(.52+weight*.45,.5,1)*tuning[0];
    const diff=clamp(target-body[0]*scale,-49,49);
    v[k]=clamp(v[k]+alpha*diff/(scale*(axis?65:48)),-.37-.24*card[7],1.94);
    v[k+2]+=(chart.move/weight*.001-v[k+2])*alpha*tuning[1];
  }
  return pairs;
}
function corridorKeep(first,end,rows,motion,constrain,tuning){
  for(const {r,gap,conf} of rows){
    if(!(gap>12))continue;
    const {i,j,ax}=r;
    const a=corridorProbe(first[i],r),b=corridorProbe(first[j],r);
    const c=corridorProbe(end[i],r),d=corridorProbe(end[j],r);
    if(!a||!b||!c||!d)continue;
    const old=b[1]-a[2],made=d[1]-c[2];
    if(old<4)continue;
    const goal=clamp(.8*gap,14,Math.min(66,old*.82+10))*tuning[2];
    if(made>=goal+2*motion+10)continue;
    constrain([c[2]-a[2],d[1]*-1+b[1],motion,-motion],made-goal,
      [5*i,5*j,5*i+2-ax,5*j+2-ax]);
  }
}
