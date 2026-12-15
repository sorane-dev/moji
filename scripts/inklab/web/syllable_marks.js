
// Secondary glyphs are generated from the current edited body rather
// than from independent masters. The two writing directions are learned
// separately. A voicing sign can move, contract, and displace the carrier.
function shapeMask(ops,row){
  const measured=ops.inspect(row.x,row.r);
  return {traits:measured.slice(0,26),ink:measured.subarray(26)};
}
function formSmall(ops,model,c,row,source){
  const traits=source?.traits??shapeMask(ops,row).traits;
  const features=[+(c.codePointAt(0)>0x30a0),...traits];
  const z=features.map((v,i)=>clampValue((v-model.center[i])/model.scale[i],-3,3));
  const pred=model.response.map((v,k)=>v+model.coeff.reduce((t,a,j)=>t+a[k]*z[j],0));
  function render(t){
    const delta=pred.slice(t,t+2).map(x=>128*clampValue(x,-.22,.22));
    const factor=pred.slice(t+2,t+4).map(x=>clampValue(Math.exp(x),.48,.94));
    const x=row.x.map((v,j)=>(v-64)*factor[j&1]+64+delta[j&1]);
    const pressure=clampValue(pred[t+4],-.25,.46);
    const goal=ops.press(x,row.r,0,5);
    goal[0]+=pressure;
    const revised=ops.press(x,row.r,row.b,2,goal);
    const shape=revised[12]?revised.slice(14):x;
    return {c,x:shape,r:row.r,b:row.b,holes:row.holes,derived:row.c,
      small:{delta,factor,pressure,applied:!!revised[12]}};
  }
  return [render(0),render(5)];
}

const flowAngles=[0,.26,.5,.8,1,1.4,2,3,5,16];
function inkBox(a,profile=false){
  let l=128,t=128,r=0,b=0;
  const v=vector(flowAngles.length).fill(1024);
  for(let j=0;j<a.length;j++){
    if(a[j]<.5)continue;
    const x=j%128,y=j>>7;
    l=Math.min(l,x);t=Math.min(t,y);r=Math.max(r,x+1);b=Math.max(b,y+1);
    if(profile)for(let m=0;m<v.length;m++){
      const h=127.5-x+(y+.5)*flowAngles[m];
      if(h<v[m])v[m]=h;
    }
  }
  if(l>=r||t>=b)throw Error("濁点の余地を調べられません。");
  return {box:[l,t,r,b],extent:[r-l,b-t],center:[(l+r)*.5,(t+b)*.5],
    profile:v.map((v,j)=>v/Math.hypot(1,flowAngles[j]))};
}
function concessions(training,mix,source,sign,method){
  const sample=inkBox(source,true),part=inkBox(sign),estimate=vector(10);
  if(method==="paste")return estimate;
  let total=0;
  for(let i=0;i<training.length;i++){
    const x=training[i];
    if(!(x[13]>x[11]))continue;
    let gap=0,box=0;
    for(let j=0;j<10;j++)gap+=(sample.profile[j]-x[j+15])**2;
    for(let j=0;j<4;j++)box+=(part.box[j]-x[11+j])**2;
    const distance=gap/(10*6**2)+box/(4*7**2);
    const context=method==="average"?1:(mix[i]+.002)*Math.exp(-.5*Math.min(24,distance));
    const weight=context/Math.max(.015,x[10])**1.25;
    total+=weight;
    for(let j=0;j<10;j++)estimate[j]+=weight*x[j];
  }
  if(total>0)for(let j=0;j<10;j++)estimate[j]/=total;
  for(let j=2;j<4;j++)estimate[j]=clampValue(estimate[j],-.19,.09);
  for(let j=8;j<10;j++)estimate[j]=clampValue(estimate[j],-.25,.16);
  return estimate;
}
function yieldBody(x,theta,rx,ry){
  const out=x.slice();
  const dx=theta[4]+rx,dy=theta[5]+ry;
  function warp(a,b){
    const x0=a+theta[0]-64*theta[2],y0=b+theta[1]-64*theta[3];
    const sx=1/(1-theta[2]),sy=1/(1-theta[3]);
    for(let j=0;j<8;j++){
      const focus=Math.exp(-((a-119)**2+(b-10)**2)/(2*31*31));
      a=(x0+dx*focus)*sx;b=(y0+dy*focus)*sy;
    }
    // Push handles through the Jacobian at a shared knot so that
    // tangent-continuous joins remain tangent-continuous.
    const f=Math.exp(-((a-119)**2+(b-10)**2)/(2*31*31));
    const u=(119-a)*f/961,v=(10-b)*f/961;
    const p=1-theta[2]-dx*u,q=1-theta[3]-dy*v;
    const det=p*q-dx*dy*u*v;
    return [a,b,q/det,dx*v/det,dy*u/det,p/det];
  }
  const write=(k,v,a,b,m,n,u,w)=>{
    const l=x[v]-x[k],h=x[v+1]-x[k+1];
    out[v]=a+m*l+n*h;out[v+1]=b+u*l+w*h;
  };
  return (r)=>{
    let k=0;
    for(const n of r){
      for(let j=0;j<n;j++){
        const u=k+j*6,v=k+((j+n-1)%n)*6+4,a=warp(x[u],x[u+1]);
        out[u]=a[0];out[u+1]=a[1];write(u,u+2,...a);write(u,v,...a);
      }
      k+=n*6;
    }
    return out;
  };
}
function toEdge(ink){
  // Two Euclidean chamfer passes. Return a continuous estimate near
  // the edge rather than stepping a full pixel per contour change.
  const a=new Float32Array(16384);
  for(let j=0;j<a.length;j++)a[j]=ink[j]>.5?-.5:ink[j]>.001?.5-ink[j]:24;
  for(let dir of [1,-1]){
    for(let i=0;i<a.length;i++){
      const k=dir>0?i:a.length-1-i,x=k&127,y=k>>7;
      const left=dir>0?x>0:x<127,right=dir>0?x<127:x>0;
      if(left)a[k]=Math.min(a[k],a[k-dir]+1);
      if(dir>0?y>0:y<127){
        const j=k-128*dir;
        a[k]=Math.min(a[k],a[j]+1);
        if(left)a[k]=Math.min(a[k],a[j-dir]+Math.SQRT2);
        if(right)a[k]=Math.min(a[k],a[j+dir]+Math.SQRT2);
      }
    }
  }
  return a;
}
function stampBoundary(alpha){
  const indices=[];
  for(let j=0;j<alpha.length;j++){
    if(alpha[j]<.5)continue;
    const u=j&127,v=j>>7;
    if(!u||!v||u===127||v===127||alpha[j-1]<.5||alpha[j+1]<.5||
       alpha[j-128]<.5||alpha[j+128]<.5)indices.push(j);
  }
  return indices;
}
function clearance(distance,dots,dx=0,dy=0){
  let d=100;
  const offset=dy*128+dx;
  for(let i=0;i<dots.length;i++){
    d=Math.min(d,distance[dots[i]+offset]);
    if(d<0)return d;
  }
  return d-.45;
}
const stampSteps=(()=>{
  const q=[];
  for(let i=-24;i<=24;i++)for(let j=-24;j<=24;j++)q.push([i,j,i*i+j*j]);
  return q.sort((a,b)=>a[2]-b[2]);
})();

function fitGrid(ops,x,r,b){
  // Change the grid phase by at most 3/8 of a font unit. This searches
  // for clean *integer* reconstructions even though the export is 16.16.
  if(ops.press(x,r,b)[0])return x;
  for(const [dx,dy] of [[1,0],[0,1],[-1,0],[0,-1],[-1,-1],[1,1],[1,-1],[-1,1]]){
    const shifted=x.map((v,i)=>v+.048*(i&1?dy:dx));
    if(ops.press(shifted,r,b)[0])return shifted;
  }
  return null;
}
function composeVoice(ops,c,body,accent,samples,mix,mode="match",gap=2.3,stage=0){
  const contours=[...body.r,...accent.r],b=body.b+accent.b;
  const source=shapeMask(ops,body).ink,sign=shapeMask(ops,accent).ink;
  const t=concessions(samples,mix,source,sign,mode),center=inkBox(sign).center;
  if(stage===1)for(let i=0;i<10;i++)t[i]*=.55;
  if(stage>=2)t.fill(0);
  if(stage>=3){
    const reduce=(stage-2)*.075;
    t[0]=-4*(stage-2);t[1]=4*(stage-2);
    t[2]=t[3]=t[8]=t[9]=-reduce;
  }
  const raw=accent.x.map((x,i)=>{
    const k=i&1;
    return (x-center[k])/(1-t[8+k])+center[k]+t[6+k];
  });
  const baseBox=inkBox(sign).box;
  for(let k=0;k<2;k++){
    const lo=baseBox[k],hi=baseBox[k+2];
    const l=(lo-center[k])/(1-t[8+k])+center[k]+t[6+k];
    const r=(hi-center[k])/(1-t[8+k])+center[k]+t[6+k];
    const d=clampValue(0,2-l,126-r);
    for(let j=k;j<raw.length;j+=2)raw[j]+=d;
  }
  const stamp=shapeMask(ops,{x:raw,r:accent.r}).ink;
  const [l,u,r,v]=inkBox(stamp).box,dots=stampBoundary(stamp);
  let best=null;
  for(const [dx,dy] of [[0,0],[-1.8,2.6],[-3.5,5],[-5.5,8],[-8,11],[-12,14]]){
    const cost=.57*(dx*dx+dy*dy);
    if(best&&cost>=best.loss)break;
    const main=fitGrid(ops,yieldBody(body.x,t,dx,dy)(body.r),body.r,body.b);
    if(!main)continue;
    const field=toEdge(shapeMask(ops,{x:main,r:body.r}).ink);
    for(const [a,h,d] of stampSteps){
      if(best&&cost+d>=best.loss)break;
      if(a+l<1||a+r>127||h+u<1||h+v>127)continue;
      const white=clearance(field,dots,a,h);
      if(white<Math.min(1.60,gap))continue;
      const loss=cost+d+54*Math.max(0,gap-white)**2;
      if(best&&best.loss<=loss)continue;
      const x=vector(main.length+raw.length);
      x.set(main);
      for(let k=0;k<raw.length;k++)x[main.length+k]=raw[k]+(k&1?h:a);
      const stable=fitGrid(ops,x,contours,b);
      if(!stable)continue;
      best={x:stable,loss,white,shift:[a,h],body:[dx,dy]};
    }
  }
  if(!best&&stage<5)return composeVoice(ops,c,body,accent,samples,mix,mode,gap,stage+1);
  if(!best)throw Error(c+" の濁点を置く空間がありません。");
  return {c,r:contours,b,holes:contours.length-b,derived:body.c,x:best.x,
    mark:{t,stage,white:best.white,shift:best.shift,body:best.body,length:raw.length}};
}
async function secondary(data,ops){
  const raw=await unpack64(data.concessions,Float32Array);
  const training=partition(raw,25*data.powers.length).map(x=>partition(x,25));
  const small=(c,row,source)=>formSmall(ops,data.little,c,row,source);
  function recipe(c){
    const [base,d]=c.normalize("NFD");
    if(!base||!"\u3099\u309a".includes(d))throw Error("濁音の指定を確認してください。");
    const flag=(base>="ァ"?2:0)+(d==="\u309a"?1:0);
    const code="づぺヅペ"[flag];
    const i=data.voiced.indexOf(c);
    const substitute=({"ㇷ":"プ","セ":"ペ","ツ":"プ","ト":"ポ"})[base]??(d==="\u309a"?code:base>="ァ"?"ガ":"が");
    return {base,d,piece:data.floating[code],slot:i<0?data.voiced.indexOf(substitute):i};
  }
  const voice=(c,row,accent,plan,mode,gap)=>
    composeVoice(ops,c,row,accent,training[recipe(c).slot],plan.morph,mode,gap);
  return {small,recipe,voice};
}
