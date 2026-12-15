"use strict";
function lintelPitch(a,style,network){
  const [score,length,position]=craftMLP([...a,...style],network);
  return [score>1?clamp(style[a[0]?7:2]*60+68*Math.tanh(length),5,128):0,54*Math.tanh(position)];
}
// Return the exterior of the cap from its sampled height profile.
// Hermite interpolation retains a horizontal and a tilted part on the
// same foot. Reduce it to a line when the exemplars are straight.
function lintelCurve(a,b,f){
  const n=f.length-1,w=(b-a)/n;
  const path=[a,f[0]];
  if(f.every((y,i)=>Math.abs(y-f[0]-(f[n]-f[0])*i/n)<.26))return path.concat(1,b,f[n]);
  const slopes=f.map((y,i)=>{
    if(!i)return f[1]-f[0];
    if(i===n)return f[n]-f[n-1];
    const u=y-f[i-1],v=f[i+1]-y;
    return u*v<=0?0:2*u*v/(u+v);
  });
  for(let k=0;k<n;k++){
    path.push(3,a+w*(k+1/3),f[k]+slopes[k]/3,a+w*(k+2/3),f[k+1]-slopes[k+1]/3,a+w*(k+1),f[k+1]);
  }
  return path;
}
function lintelRoof(link,lines,states,start,face,extent){
  const {top,l}=link;
  const edge=bendBar(states[top.i],{x:1000*top.right,y:1000*top.y});
  if(!edge)return;
  const x=1000*top.x,y=1000*top.y,stroke=states[l];
  for(const d of [39,21,10,0,-18]){
    const g=bendMouth(stroke,{x},edge.y+edge.h+d);
    if(!g||Math.abs(g.r)+Math.abs(g.l)>.19)continue;
    const H=edge.y;
    const [w,...delta]=lintelIncline(g.w,edge.h,face.profile);
    for(const gain of [1,.70,.4]){
      const sizes=delta.map(t=>H+t*extent*gain);
      const left=g.b[0]+g.l*(g.b[1]-sizes[0]);
      const right=g.a[0]+g.r*(g.a[1]-H);
      const reach=left+w;
      if(left>edge.left+2||edge.left>right-3||reach>edge.x-10||right<left+11)continue;
      const profile=lintelCurve(reach,left,sizes.reverse());
      const a=g.a,vert=H+.32*edge.h;
      const p=[...a,1,right,vert,1,...profile,1,...g.b];
      const attempt=capApply(lines[l],stroke,l,{...g,tip:[x,y]},p);
      if(!attempt||!capClear(states,start,l,attempt.result))continue;
      states[l]=attempt.result;
      return [l,top.i,Math.round(H-sizes.at(-1)),gain];
    }
  }
}
function lintelMouth(cap,x,station){
  if(cap.labels.length||cap.rings.length!==1)return null;
  const r=cap.rings[0],{points}=r,n=points.length,axis=[0,1];
  for(let i=0;i<n;i++){
    if(points[i][1]>station||points[(i+1)%n][1]<=station)continue;
    let j=i+1;
    while(j<=i+n&&points[j%n][1]>station)j++;
    if(j>=i+n)continue;
    const lo=hitOnEdge(r,i,axis,station),hi=hitOnEdge(r,j-1,axis,station);
    const a=ringPoint(r,lo),b=ringPoint(r,hi),w=b[0]-a[0];
    if(w<15||w>198||Math.abs(.5*(b[0]+a[0])-x)>89)continue;
    const l=intoTip(r,lo,1,axis),u=intoTip(r,hi,-1,axis);
    if(Math.min(l[0],u[0])<.997)continue;
    return {layer:0,lo,hi,a,b,w,l:-l[1]/l[0],r:-u[1]/u[0]};
  }
  return null;
}
function lintelFeet(link,lines,states,start,face,net,extent){
  const {l,r,low}=link;
  if(!low||!face.style)return null;
  const bar=states[low.i];
  if(bar.rings.length!==1||bar.labels.length)return null;
  const x=1000*low.x,y=1000*low.y,right=1000*low.right;
  const edge=bendBar(bar,{x:right,y});
  if(!edge||edge.left<x-86||edge.left>x+86)return null;
  const goals=[0,1].map(j=>lintelPitch(lintelContext(link,lines,j),face.style,net));
  const center=edge.y+.5*edge.h;
  const target=y+.5*(goals[0][1]+goals[1][1]);
  const shift=clamp(target-center,-46,35)*extent;
  const layers=[l,r,low.i];
  const orig=layers.map(i=>states[i]);
  const loops=bar.rings.map(t=>ringInterval(t,0,t.curves.length));
  const xs=[x,right];
  for(const dep of [16,3,-16,-30]){
    const station=edge.y+Math.min(0,shift)-dep;
    const g=xs.map((u,j)=>lintelMouth(orig[j],u,station));
    if(g.some(s=>!s))continue;
    if(g[0].a[0]>edge.left+2||g[0].b[0]<edge.left+3||g[1].a[0]>edge.x-3||g[1].b[0]<edge.x-2)continue;
    for(const f of [1,.7,.38,.14,0]){
      for(const gain of [1,.65,0]){
        const move=shift*gain,base=edge.y+edge.h+move;
        const sill=!move?bar:pressPart(loops.map(p=>transformArc(p,(a,b)=>[a,b+move])),low.i,null);
        if(sill.labels.length)continue;
        const marks=[];
        for(const [j,k]of [l,r].entries()){
          const t=g[j],gap=base-station;
          if(gap<4)break;
          const extension=clamp(goals[j][0]*extent*f,0,Math.max(7,983-base));
          const shape=j?face.shapes[j].slice().reverse():face.shapes[j];
          const heights=shape.map(p=>base+extension+clamp(p*t.w,-extension,0));
          const a=t.a[0]+t.l*(heights[0]-station),b=t.b[0]+t.r*(heights[8]-station);
          if(b-a<11)break;
          const path=[...t.a,1,...lintelCurve(a,b,heights),1,...t.b];
          const attempt=capApply(lines[k],orig[j],k,{...t,tip:[xs[j],y]},path);
          if(!attempt)break;
          marks.push({part:attempt.result,extension});
        }
        if(marks.length!==2)continue;
        states[l]=marks[0].part;states[r]=marks[1].part;states[low.i]=sill;
        if(layers.every(i=>capClear(states,start,i,states[i])))return [low.i,Math.round(move),...marks.map(t=>Math.round(t.extension))];
        layers.forEach((i,j)=>states[i]=orig[j]);
      }
    }
  }
  return null;
}
function lintelApply(lines,states,start,brush,extent){
  const result=[];
  if(!brush?.doors||!(extent>0))return result;
  for(const link of lintelLinks(lines)){
    const upper=lintelRoof(link,lines,states,start,brush.doors,extent);
    const lower=lintelFeet(link,lines,states,start,brush.doors,brush.step,extent);
    if(upper||lower)result.push([upper,lower]);
  }
  return result;
}
