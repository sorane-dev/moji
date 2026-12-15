
// Terminal attention is learned on 41-sample open curves. The drawing
// outside each splice is retained as exact restrictions of the input.
async function loadPens(data){
  const raw={};
  await Promise.all(Object.entries(data.layers).map(async([k,v])=>{
    raw[k]=await unpack64(v,Float32Array);
  }));
  const layers={};
  for(const k of Object.keys(raw))if(k.endsWith(".bias")){
    const name=k.slice(0,-5),b=raw[k],w=raw[name+".weight"];
    layers[name]={b,w:partition(w,w.length/b.length)};
  }
  const {h,center,sigma}=data;
  function linear(name,x){
    const {b,w}=layers[name];
    return Float64Array.from(w,(row,i)=>dot(row,x)+b[i]);
  }
  const activate=v=>v.map(x=>x/(1+Math.exp(-x)));
  const mlp=(name,x)=>linear(name+".2",activate(linear(name+".0",x)));
  function norm(x){
    const k=1/Math.sqrt(1+dot(x,x)/x.length);
    return x.map(u=>u*k);
  }
  function encode(key){
    const x=key.map((u,i)=>clampValue((u-center[i])/sigma[i],-8,8));
    const v=linear("readout",activate(mlp("encoder",x)));
    return {z:x.slice(22),q:norm(v.slice(0,h)),k:norm(v.slice(h,2*h)),
      p:v[2*h],retain:v[2*h+1],context:norm(v.slice(-h))};
  }
  function predict(query,bank,table){
    const u=encode(query.key);
    const logits=table.map((t,i)=>bank[i].c===query.c?-1e4:dot(u.q,t.k)/Math.sqrt(h)+t.p);
    const w=softmax([...logits,u.retain]);
    const shape=vector(82),residual=vector(82),value=vector(h);
    for(let j=0;j<=bank.length;j++){
      const a=table[j]??u;
      const src=bank[j]??query;
      for(let i=0;i<82;i++){
        shape[i]+=src.key[22+i]*w[j];
        residual[i]+=a.z[i]*w[j];
      }
      if(j<bank.length)for(let i=0;i<h;i++)value[i]+=a.context[i]*w[j];
    }
    if(bank.length&&layers["decoder.0"]){
      const r=mlp("decoder",[...u.context,...value,...residual]);
      for(let i=0;i<r.length;i++)shape[2+i]+=r[i]*sigma[24+i];
    }
    return {w,shape};
  }
  return {encode,predict};
}
function contactRows(c,response){
  return partition(response,109).map(raw=>{
    const [ring,i,gap,a,b]=raw,key=raw.slice(5);
    const size=8*Math.exp(key[4]),quality=1+key[6];
    return {c,ring,i,gap,a,b,key,size,quality,tip:[64*(1+key[8]),64*(1+key[9])],
      base:[64*(1+key[0]),64*(1+key[1])],axis:[key[2],key[3]]};
  });
}
const addP=(a,b)=>[a[0]+b[0],a[1]+b[1]];
const subP=(a,b)=>[a[0]-b[0],a[1]-b[1]];
const timesP=(a,t)=>[a[0]*t,a[1]*t];
const lenP=a=>Math.hypot(...a);
const unitP=a=>timesP(a,1/Math.max(1e-9,lenP(a)));
const getP=(p,j)=>[p[j],p[j+1]];
function traceCap(s){
  const side=[s.axis[1],-s.axis[0]],aspect=s.key[5]+1;
  const points=[];
  for(let j=22;j<s.key.length;j+=2)points.push(
    addP(s.base,addP(timesP(side,s.size*s.key[j]),timesP(s.axis,s.size*s.key[j+1]*aspect))));
  return points;
}
function simpleEnd(s){
  let x=0,y=0,turn=0,last=null;
  for(let j=24;j<s.key.length;j+=2){
    const u=s.key[j]-s.key[j-2],v=s.key[j+1]-s.key[j-1],angle=Math.atan2(v,u);
    x+=Math.abs(u);y+=Math.abs(v);
    if(last!==null){
      const delta=Math.abs(angle-last);
      turn+=Math.min(delta,2*Math.PI-delta);
    }
    last=angle;
  }
  return x<1.94&&y<2.065&&turn<5;
}
function atCurve(p,t,incoming=false){
  const n=p.length/6,j=Math.floor(t),i=(j%n)*6;
  const a=getP(p,i),b=getP(p,i+2),c=getP(p,i+4),d=getP(p,(i+6)%p.length);
  const r=t-j,s=1-r;
  const xy=addP(addP(timesP(a,s**3),timesP(b,3*s*s*r)),
    addP(timesP(c,3*s*r*r),timesP(d,r**3)));
  const velocity=!r&&incoming?subP(a,getP(p,(i+p.length-2)%p.length)):
    addP(addP(timesP(subP(b,a),s*s),timesP(subP(c,b),2*r*s)),timesP(subP(d,c),r*r));
  return [xy,velocity];
}
function snapContact(curve,t){
  const k=nearest(t);
  if(Math.abs(k-t)<.085)return k;
  const x=atCurve(curve,t)[0];
  return lenP(subP(x,getP(curve,(k*6)%curve.length)))<.47?k:t;
}
function keepArc(p,start,end,dst){
  for(let i=start;end-i>1e-7;){
    const j=Math.min(end,Math.floor(i)+1);
    const [a,u]=atCurve(p,i),[b,v]=atCurve(p,j,true);
    dst.push(...a,...addP(a,timesP(u,j-i)),...subP(b,timesP(v,j-i)));
    i=j;
  }
}
function splitEnd(p){
  const n=p.length,score=vector(n),turn=vector(n),cost=vector(n);
  const bends=new Set(),cuts=[0,n-1];
  function angle(i,r){
    const a=unitP(subP(p[i],p[i-r])),b=unitP(subP(p[i+r],p[i]));
    return Math.acos(clampValue(dot(a,b),-1,1));
  }
  for(let j=0;j<n;j++){
    turn[j]=j>0&&j<n-1?angle(j,1):0;
    const broad=j>=2&&j<n-2?angle(j,2):0;
    score[j]=turn[j]+.58*broad;
    cost[j]=.25+.95*Math.min(.76,turn[j])+.2*broad+(j===n-1?0:.095*lenP(subP(p[j],p[j+1])));
  }
  for(const j of Array.from(score.keys()).sort((a,b)=>score[b]-score[a])){
    if(score[j]<1)break;
    if(cuts.every(k=>Math.abs(k-j)>2)){cuts.push(j);bends.add(j)}
  }
  cuts.sort((a,b)=>a-b);
  const work=vector(n);
  for(let i=1;i<n;i++)work[i]=work[i-1]+.5*(cost[i]+cost[i-1]);
  while(cuts.length<10){
    let span=0,k=0;
    for(let i=1;i<cuts.length;i++){
      const a=cuts[i-1],b=cuts[i],diff=work[b]-work[a];
      if(b-a>=6&&diff>span){span=diff;k=i}
    }
    if(span<4.6)break;
    const a=cuts[k-1],b=cuts[k],mid=.5*(work[a]+work[b]);
    let j=a;
    for(let i=a+1;i<=b;i++)if(Math.abs(work[i]-mid)<Math.abs(work[j]-mid))j=i;
    cuts.splice(k,0,clampValue(j,a+3,b-3));
  }
  return {cuts,bends};
}

function fitEnd(p,incoming,outgoing){
  const {cuts,bends}=splitEnd(p);
  const x=p.map((v,i)=>!i||i===p.length-1||bends.has(i)?v:
    addP(timesP(v,.62),timesP(addP(p[i-1],p[i+1]),.19)));
  const tangent=i=>unitP(i===0?incoming:i===p.length-1?outgoing:subP(x[i+2],x[i-2]));
  const out=[];
  for(let c=1;c<cuts.length;c++){
    const i=cuts[c-1],j=cuts[c],a=x[i],b=x[j],chord=subP(b,a),width=lenP(chord);
    const u=bends.has(i)?unitP(subP(x[i+2],a)):tangent(i);
    const v=bends.has(j)?unitP(subP(b,x[j-2])):tangent(j);
    if(width<.22||Math.min(dot(chord,u),dot(chord,v))<.012)return null;
    const arc=[0];
    for(let k=i;k<j;k++)arc.push(arc.at(-1)+lenP(subP(x[k+1],x[k])));
    const lambda=.067,M=unitMatrix(2,lambda),y=vector(2).fill(lambda*arc.at(-1)/3);
    for(let k=i;k<=j;k++){
      const t=arc[k-i]/arc.at(-1),s=1-t;
      const r=subP(x[k],addP(timesP(a,s*s*(1+2*t)),timesP(b,t*t*(1+2*s))));
      const dx=timesP(u,3*s*s*t),dy=timesP(v,-3*s*t*t);
      M[0][0]+=dot(dx,dx);M[1][0]+=dot(dx,dy);M[1][1]+=dot(dy,dy);
      y[0]+=dot(dx,r);y[1]+=dot(dy,r);
    }
    const [h,k]=solve(M,y).map(value=>clampValue(value,.13*width,.54*width));
    out.push(...a,...addP(a,timesP(u,h)),...subP(b,timesP(v,k)));
  }
  return out;
}
function freshEnd(p,tip,shape,amount){
  const left=snapContact(p,tip.a),right=snapContact(p,tip.b);
  if(right-left<=.05||right-left>=p.length/6-.05)return null;
  const [a,u]=atCurve(p,left,true),[b,v]=atCurve(p,right);
  const side=subP(b,a),axis=unitP([-side[1],side[0]]);
  if(dot(u,axis)<=.02||dot(v,axis)>=-.02)return null;
  const y=tip.key.slice(22).map((z,i)=>z+amount*(shape[i]-z));
  let height=-1;
  for(let i=0;i<y.length;i+=2){
    if(!(Math.abs(y[i])<1.3&&y[i+1]>-.12))return null;
    height=Math.max(height,y[i+1]);
  }
  if(!(height>.67&&height<1.3))return null;
  const base=timesP(addP(a,b),.5);
  const ext=Math.max(...traceCap(tip).map(x=>dot(subP(x,base),axis)));
  const x=[];
  for(let j=0;j<y.length;j+=2){
    const delta=addP(timesP(side,y[j]),timesP(axis,y[j+1]*ext/height));
    x.push(addP(base,delta));
  }
  x[0]=a;x[x.length-1]=b;
  const curve=fitEnd(x,u,v);
  return curve?{left,right,curve,preview:x}:null;
}
function mergePatches(p,patches){
  const order=patches.slice().sort((a,b)=>a.left-b.left),v=[];
  for(let i=0;i<order.length;i++){
    const {right,curve}=order[i];
    const t=(i+1<order.length?order[i+1].left:order[0].left+p.length/6);
    if(t-right<1e-7)return null;
    v.push(...curve);
    keepArc(p,right,t,v);
  }
  return Float64Array.from(v);
}
function separatePaths(x,r){
  let first=0;
  return r.map(n=>{
    const a=x.subarray(first,first+6*n);
    first+=n*6;
    return a;
  });
}
function unitePaths(paths){
  const r=paths.map(p=>p.length/6),x=vector(6*sumOf(r));
  let first=0;
  for(const a of paths){x.set(a,first);first+=a.length}
  return {x,r};
}
function applyEnds(ops,row,entries,tips,amount,directives){
  const ink=separatePaths(row.x,row.r),accepted=row.r.map(()=>[]),curves=ink.slice();
  let full={x:row.x,r:row.r};
  const used=[];
  for(let j=0;j<tips.length;j++){
    const t=tips[j],q=t.ring,custom=directives?.[j];
    const selected=custom!==undefined?custom!=="off":t.eligible;
    t.action="skip";
    if(!selected||amount<=0||!entries.length)continue;
    if(!entries.some(v=>v.c!==row.c))continue;
    const src=Number.isInteger(custom)?entries[custom]:null;
    if(src?.c===row.c)continue;
    const shape=src?src.key.subarray(22):t.shape;
    const patch=freshEnd(ink[q],t,shape,amount);
    t.action="blocked";
    if(!patch)continue;
    const arc=mergePatches(ink[q],[...accepted[q],patch]);
    if(!arc)continue;
    const test=curves.slice();test[q]=arc;
    const next=unitePaths(test);
    if(!ops.press(next.x,next.r,row.b)[0])continue;
    curves[q]=arc;
    full=next;accepted[q].push(patch);used.push(j);
    t.action=src?"direct":"learned";
    t.preview=patch.preview;
    t.joint=[patch.left,patch.right];
  }
  return {...row,...full,used,tips,original:{x:row.x,r:row.r}};
}
async function tipStudio(data,ops){
  const models={};
  for(const [k,s] of Object.entries(data.pens))models[k]=await loadPens(s);
  const isHira=c=>+(data.kana.indexOf(c)<46);
  function collect(samples){
    const bank=[];
    for(const [c,mask] of Object.entries(samples))if(data.kana.includes(c)){
      bank.push(...contactRows(c,ops.study(1,[isHira(c)],mask)));
    }
    const tables={};
    for(const [k,m] of Object.entries(models))tables[k]=bank.map(t=>m.encode(t.key));
    return {bank,tables};
  }
  function apply(row,library,kind="synth",amount=1,directives={}){
    const {bank,tables}=library;
    const {c,r,x}=row;
    const tips=contactRows(c,ops.study(2,[isHira(c),r.length],r,x));
    for(const t of tips){
      Object.assign(t,models[kind].predict(t,bank,tables[kind]));
      t.eligible=t.quality>.67&&t.size>=3.15&&simpleEnd(t);
    }
    return applyEnds(ops,row,bank,tips,amount,directives);
  }
  return {collect,apply};
}
