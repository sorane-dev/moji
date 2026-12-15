"use strict";
const beadCache=new WeakMap();
function beadCoordinate(x){
  return [Math.atan2(x[1],x[0])*7,x[2]*1.62,x[3]*.72,x[4]*.8,x[7]*2,...x.slice(9,17).map(a=>a*1.2)];
}
function beadBias(x,book,net){
  if(!beadCache.has(book)){
    const matches=book.match.map(r=>{
      const point=r.slice(0,19),y=beadGuess(point,book,net,false,false);
      return {z:beadCoordinate(point),b:y.slice(0,5).map((v,k)=>r[19+k]-v)};
    });
    beadCache.set(book,matches);
  }
  const p=beadCoordinate(x),v=Array(5).fill(0);
  let n=1.2;
  for(const {z,b}of beadCache.get(book)){
    let d=0;
    for(let j=0;j<z.length;j++)d+=(p[j]-z[j])**2;
    const w=Math.exp(-d);n+=w;
    for(let j=0;j<5;j++)v[j]+=b[j]*w;
  }
  return v.map(a=>.68*a/n);
}
function beadGuess(x,book,net,prior=false,write=true){
  const {k,match}=book;
  const mean=j=>match.reduce((s,r)=>s+r[j],0)/match.length;
  const width=mean(25),turn=mean(26);
  const delta=match.map(r=>r.slice(0,3).map((v,i)=>x[i]-v));
  const log=delta.map(([a,b,c])=>-2.6*(a*a+b*b)-2.25*Math.abs(c));
  const weights=values=>{
    const peak=Math.max(...values);
    const exp=values.map(v=>Math.exp(v-peak));
    const total=exp.reduce((s,v)=>s+v,0);
    return exp.map(v=>v/total);
  };
  const guide=weights(log);
  const local=match.reduce((s,row,i)=>s+guide[i]*row[23],0);
  const input=[...x,k,width*.01,turn*.012,local*.01,x[2]*100/width];
  const aim=prior?[0,0,0,0,0]:craftMLP(input,net.position);
  const shift=aim.slice(0,4).map(z=>86*Math.tanh(z));
  const w=width*(1+.72*Math.tanh(aim[4]))+(local-width)*(prior?1:.43);
  const chord=shift.slice(2).map((v,i)=>x[i]*x[2]*(1000/3)+v-shift[i]);
  const length=Math.hypot(...chord);
  const axis=chord.map(v=>v/Math.max(1,length));
  const query=[...x.slice(0,3),k,...axis,length/300,w/100];
  const score=match.map((r,i)=>{
    const f=[...query,...r.slice(0,3),...delta[i],clamp(length/r[24],.38,2.65),
        r[25]/100,r[24]/300,width/100,r[28],r[48]];
    return log[i]+(prior?0:clamp(craftMLP(f,net.choose)[0],-16,16));
  });
  const beta=weights(score);
  const shape=Array(72).fill(0);
  for(const [i,r]of match.entries()){
    for(let j=0;j<72;j++)shape[j]+=beta[i]*r[27+j];
  }
  const result=[...shift,w,...shape];
  if(write&&!prior&&match.length>=8){
    const offset=beadBias(x,book,net);
    for(let j=0;j<5;j++)result[j]+=offset[j];
  }
  return result;
}
function beadWrite(query,prediction,k,extent){
  const {a,b}=query;
  const [dx,dy,ex,ey,w]=prediction;
  const base=[a[0]+dx*extent,a[1]+dy*extent];
  const end=[b[0]+ex*extent,b[1]+ey*extent];
  const len=separation(base,end),axis=capUnit(base,end);
  if(!axis||!(w>=11&&w<=236)||len<50||len>650||w>len*1.47)return null;
  const path=[];
  for(let side=0;side<2;side++){
    const nodes=[],directions=[];
    for(let j=0;j<=8;j++){
      const pos=5+side*36+j*4;
      const [x,y,u,v]=prediction.slice(pos,pos+4);
      const d=Math.hypot(u,v);
      if(d<.24)return null;
      nodes.push(capPlus(base,capRotate([x*len,y*w],axis)));
      directions.push(capRotate([u/d,v/d],axis));
    }
    // Re-estimate tangents after the change of aspect ratio. Preserve the
    // original approach at joins and average curvature in long smooth parts.
    for(let j=1;j<8;j++){
      const u=capUnit(nodes[j-1],nodes[j]),v=capUnit(nodes[j],nodes[j+1]);
      if(!u||!v)return null;
      const t=capUnit([0,0],u.map((q,l)=>q+v[l]+.26*directions[j][l]));
      if(t)directions[j]=t;
    }
    if(!side)path.push(...nodes[0]);
    else if(k)path.push(1,...nodes[0]);
    else if(separation(nodes[0],path.slice(-2))>.02)return null;
    for(let j=0;j<8;j++){
      const a=nodes[j],b=nodes[j+1],q=vectorTo(a,b);
      const d=separation(a,b);
      if(d<.48||Math.abs(capTurn(q,directions[j]))>1.54||Math.abs(capTurn(q,directions[j+1]))>1.54)return null;
      path.push(3,...capPlus(a,directions[j],d/3),...capPlus(b,directions[j+1],-d/3),...b);
    }
  }
  if(separation(path,path.slice(-2))<4)return null;
  path.push(1,...path.slice(0,2));
  return path;
}
function beadTargets(lines,start,brush,extent){
  const out=new Map();
  if(!brush?.beads||!brush?.tears||extent<=0)return out;
  for(const row of beadMap(lines)){
    const {i}=row,v=start[i];
    if(v.rings.length!==1||v.labels.length)continue;
    if(start.some((t,j)=>i!==j&&strokeLevels(t.hits,v.hits).some(u=>u>=0)))continue;
    const pred=beadGuess(row.x,brush.beads,brush.tears);
    const path=beadWrite(row,pred,brush.beads.k,extent);
    if(path)out.set(i,{path,mid:atPoint(row.a,row.b,.5)});
  }
  return out;
}
function beadScaled(target,step,levels,x,y){
  const {path,mid}=target;
  const scale=.75+.25*step/levels;
  return [transformArc(path,(a,b)=>[mid[0]+x+(a-mid[0])*scale,mid[1]+y+(b-mid[1])*scale])];
}
