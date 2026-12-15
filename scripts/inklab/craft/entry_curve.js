"use strict";
// Query one hand, one mouth at a time. The bend count and the signs
// come from a majority across different letters, never from KAGE.
function capPrediction(q,sheet,layers,prior=false){
  const {values,marks}=sheet,n=values.length;
  const pos=([d,w,t,a])=>[d*.018,w*.021,t*4,a*8];
  const p=pos(q),log=[],aim=[];
  for(const s of values){
    const a=pos(s),delta=a.map((v,j)=>p[j]-v),mag=delta.map(Math.abs);
    const z=mag.reduce((a,v)=>a+v,0);
    const r=clamp(q[1]/Math.max(5,s[1]),.43,2.3),rx=r**.8;
    const old=s.slice(4,10).map((v,j)=>v*(j%2?r:rx));
    const obs=[...marks,...p,...a,...delta,...mag,...old.map(v=>v*.018)];
    for(let k=10;k<78;k+=17)obs.push(s[k]-1,s[k+3],s[k+4],s[k+8],s[k+16]);
    const b=prior?Array(11).fill(0):craftMLP(obs,layers);
    const logit=clamp(b[0],-14,14)-.85*z;
    log.push([logit,...b.slice(7).map(v=>logit+clamp(v,-6,6))]);
    aim.push(old.map((v,k)=>v+18*Math.tanh(b[k+1])*(1-Math.exp(-z))));
  }
  const out=[...q];
  for(let j=0;j<5;j++){
    const max=Math.max(...log.map(l=>l[j]));
    const weights=log.map(l=>Math.exp(l[j]-max));
    const sum=weights.reduce((a,b)=>a+b);
    const a=10+(j-1)*17;
    for(let k=0;k<(j===0?6:17);k++){
      let w=0;
      for(let i=0;i<n;i++)w+=weights[i]*(j===0?aim[i][k]:values[i][a+k]);
      out.push(w/sum);
    }
  }
  return out;
}
function capLocal(s,marks){
  const [d,w,t,a]=s,pts=[[0,w*.5]];
  for(let j=0;j<3&&marks[j+4];j++){
    const x=d+s[4+2*j],y=s[5+2*j]+Math.tan(t)*x;
    pts.push([x,y]);
  }
  pts.push([0,-w*.5]);
  return pts;
}
function capRotate([x,y],[a,b]){return [x*a-y*b,x*b+y*a]}
function capPlus([x,y],[a,b],t=1){return [x+a*t,y+b*t]}
function capTurn(a,b){return Math.atan2(a[0]*b[1]-a[1]*b[0],a[0]*b[0]+a[1]*b[1])}
function capPaint(s,marks){
  const pts=capLocal(s,marks);
  const [d,w,t,a]=s;
  const out=pts[0].slice();
  const unit=([x,y])=>{
    const u=Math.hypot(x,y);return u>.02?[x/u,y/u]:[0,0];
  };
  if(pts.slice(1,-1).some(q=>q[0]<3||q[0]>d*1.15))return null;
  for(let j=0;j+1<pts.length;j++){
    const start=pts[j],end=pts[j+1],last=j+2===pts.length;
    const chord=vectorTo(start,end),length=Math.hypot(...chord);
    if(length<3)return null;
    const axis=unit(chord);
    const curve=s.slice(10+17*j,27+17*j);
    const nodes=[start],dir=[];
    let height=0;
    for(let i=1;i<4;i++){
      const v=curve.slice(2*i-1,2*i+1);
      nodes.push(capPlus(start,capRotate(v,chord)));
      height=Math.max(height,Math.abs(v[1])*length);
    }
    nodes.push(end);
    for(let i=0;i<=4;i++)dir.push(unit(capRotate(curve.slice(7+2*i,9+2*i),axis)));
    if(j===0)dir[0]=[Math.cos(t+a),Math.sin(t+a)];
    if(last)dir[4]=[-Math.cos(t-a),-Math.sin(t-a)];
    const startError=capTurn(axis,dir[0]),endError=capTurn(axis,dir[4]);
    if(height<.22&&Math.max(Math.abs(startError),Math.abs(endError))<.024){
      out.push(1,...end);continue;
    }
    if(height<.42&&Math.max(Math.abs(startError),Math.abs(endError))<.225){
      out.push(3,...capPlus(start,dir[0],length/3),...capPlus(end,dir[4],-length/3),...end);
      continue;
    }
    // Refuse reversals inside a smooth interval. Use cubic Hermite
    // interpolation at equally spaced arc stations, bounding overshoot.
    for(let i=0;i<4;i++){
      const a=nodes[i],b=nodes[i+1],v=vectorTo(a,b);
      const chord=Math.hypot(...v);
      if(chord<.75||Math.max(Math.abs(capTurn(v,dir[i])),Math.abs(capTurn(v,dir[i+1])))>1.47)return null;
      const gain=Math.min(.53*chord,Math.max(.265*chord,curve[0]*length/12));
      out.push(3,...capPlus(a,dir[i],gain),...capPlus(b,dir[i+1],-gain),...b);
    }
  }
  return out;
}
function capWrite(t,sheet,layers,prior=false){
  const v=capPrediction(capPose(t.f),sheet,layers,prior);
  const p=capPaint(v,sheet.marks);
  if(!p)return null;
  return transformArc(p,(x,y)=>capPlus(t.f,capRotate([x,y],capAxes[t.kind])));
}
