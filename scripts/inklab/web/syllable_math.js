
// Observation and inference on the training em. The distribution over
// styles, the discrete choice of writing form and the physical controls
// deliberately remain distinct throughout.
const clampValue=(x,a,b)=>Math.min(b,Math.max(a,x));
const sumOf=a=>a.reduce((x,y)=>x+y,0);
const normalized=a=>{
  const s=sumOf(a);
  if(!(s>0))throw Error("書体の手がかりを計れません。");
  return Float64Array.from(a,x=>x/s);
};
function softmax(a){
  const top=Math.max(...a);
  return normalized(Float64Array.from(a,x=>Math.exp(x-top)));
}
function squareDist(x,y){
  let r=0;
  for(let i=0;i<x.length;i++)r+=(x[i]-y[i])**2;
  return Math.sqrt(r);
}
function partition(x,width){
  if(x.length%width)throw Error("寸法が合いません。");
  return Array.from({length:x.length/width},(_,i)=>x.subarray(i*width,(i+1)*width));
}
async function unpack64(value,Type=Uint8Array) {
  const a=Uint8Array.from(atob(value),c=>c.charCodeAt(0));
  const stream=new Blob([a]).stream().pipeThrough(new DecompressionStream("deflate"));
  return new Type(await new Response(stream).arrayBuffer());
}
async function fixed(table){
  const [units,raw]=table,q=await unpack64(raw),n=q.length/2;
  const result=new Float32Array(n);
  for(let j=0;j<n;j++)result[j]=(q[j]+256*q[n+j])/units;
  return result;
}
function nativeOps(w){
  // All copies use the current memory after each possible growth.
  function run(entry,exit,args,parts,n){
    const count=parts.reduce((s,x)=>s+x.length,0);
    const ptr=w[entry](count);
    if(!ptr)throw Error("輪郭のデータが大きすぎます。");
    const y=new Float64Array(w.memory.buffer,ptr,count);
    let start=0;
    for(const x of parts){y.set(x,start);start+=x.length}
    const result=w[exit](...args);
    if(!result)throw Error(entry==="tray"?"見本の線を検出できません。":"有効な輪郭を作れません。");
    const m=n??(new Float64Array(w.memory.buffer,result,1))[0];
    const out=new Float64Array(w.memory.buffer,result+(n==null?8:0),m).slice();
    if(!out.every(Number.isFinite))throw Error("輪郭の計算が不安定です。");
    return out;
  }
  const study=(mode,...data)=>run("tray","study",[mode],data);
  const press=(x,r,b=0,mode=6,g=[0,0,0,0,0,0],ratio=0,steps=6)=>
    run("reserve","solve",[r.length,b,mode,steps],[g.slice(0,6),[ratio],r,x],mode===6?1:mode===5?9:14+x.length);
  function inspect(x,r){return run("plate","develop",[r.length,1,0,0],[r,x],16410)}
  const solveShape=(x,r,b,g,tol,axes,guard,steps)=>
    run("plate","develop",[r.length,3,b,steps],[r,x,g,tol,[1.4,.64,guard],...axes],30+x.length);
  const room=(x,r,b)=>run("chamber","widen",[r.length,b,0,0],[r,x],1+x.length)[0];
  const space=(x,r,b,goal)=>run("chamber","widen",[r.length,b,3,1],[r,x,[goal,.065,1,1.8,.2]],32+x.length);
  return {press,inspect,solveShape,room,space,study};
}
function linkedForms(tree,seen,forced){
  const {nodes,edges,mode}=tree,near={},local={},cache=new Map();
  function category(c,shape){
    if(!shape||!nodes[c])return -1;
    const [n,m]=shape,{smaller,levels}=nodes[c];
    const v=mode==="islands"?n:mode==="counters"?m:256*n+m;
    return levels.indexOf(smaller.includes(v)?-1:v);
  }
  for(const [c,part] of Object.entries(nodes)){
    near[c]={};
    const k=category(c,forced[c]??seen[c]),noise=forced[c]?0:.08;
    local[c]=Float64Array.from(part.mass,(x,i)=>k<0?x:noise*x+(k===i?1-noise:0));
  }
  for(const {a,b,factor} of edges){
    near[a][b]=factor;near[b][a]=transpose(factor);
  }
  function pass(c,skip=""){
    const key=c+skip;
    if(!cache.has(key)){
      const prob=local[c].slice();
      for(const [d,a] of Object.entries(near[c]))if(d!==skip){
        const t=mul(a,pass(d,c));
        for(let i=0;i<t.length;i++)prob[i]*=t[i];
      }
      cache.set(key,normalized(prob));
    }
    return cache.get(key);
  }
  return (c,shape)=>{
    const idx=category(c,shape);
    return idx<0?1:pass(c)[idx]/nodes[c].mass[idx];
  };
}
function rankForms(data,plan,method="openings",manual={}){
  const {forms,layout,powers}=data,forced={},scores={};
  const coefficients=data.coefficients[method];
  if(!coefficients)throw Error("別形の設定を確認してください。");
  for(const [c,k] of Object.entries(manual)){
    if(!forms[c]?.[k])throw Error("候補にない形です。");
    forced[c]=forms[c][k].signature;
  }
  const trees=["joint","islands","counters"].map(k=>linkedForms(layout[k],plan.seen,forced));
  for(const [c,items] of Object.entries(forms)){
    const [p,o,m]=[powers,plan.old,plan.morph].map(w=>
      normalized(items.map(it=>sumOf(it.sources.map(i=>w[i])))));
    scores[c]=softmax(items.map(({signature},k)=>{
      const inputs=[p[k],o[k]/p[k],m[k]/p[k],...trees.map(fn=>fn(c,signature))];
      return dot(coefficients,inputs.map(x=>Math.log(Math.max(1e-9,x))));
    }));
  }
  return scores;
}
function chooseStyle(data,bank,obs){
  const n=data.powers.length,scale=data.normalize;
  const table=matrix(n,8),angles=matrix(n+1,3),hist=matrix(n+1,80);
  function collect(h,d,x){
    for(let j=0;j<3;j++)angles[h][j]+=d[j+7]/obs.length;
    for(let j=0;j<80;j++)hist[h][j]+=x[j]*x[j]/obs.length;
  }
  for(const {id,z,turn,draw} of obs){
    collect(n,z,turn);
    const sig=scale[id];
    for(let i=0;i<n;i++){
      const k=i*data.letters.length+id;
      const hidx=i*data.observed.length+id;
      const basis=bank.z[k],h=bank.hist[hidx],d=bank.draw[hidx];
      collect(i,basis,h);
      function abs(u,v,begin,end,slot){
        let a=0;
        for(let j=begin;j<end;j++)a+=Math.abs(u[j]-v[j]);
        table[i][slot]+=a/((end-begin)*Math.max(sig[slot],1e-5)*obs.length);
      }
      abs(z,basis,0,1,0);abs(z,basis,1,6,1);abs(z,basis,6,10,2);
      abs(z,basis,10,26,3);abs(turn,h,0,80,4);abs(draw,d,0,576,5);
    }
  }
  for(const h of hist)for(let j=0;j<h.length;j++)h[j]=Math.sqrt(h[j]);
  for(const [rows,slot] of [[hist,6],[angles,7]]){
    let mean=0;
    for(let i=0;i<n;i++)for(let j=0;j<i;j++)mean+=2*squareDist(rows[i],rows[j])/(n*n);
    for(let i=0;i<n;i++)table[i][slot]=squareDist(rows[i],rows[n])/Math.max(mean,1e-6);
  }
  const guess=w=>softmax(data.powers.map((x,i)=>Math.log(x)-dot(w,table[i])));
  return {old:guess(data.old),morph:guess(data.morph)};
}

function fitPlan(data,bank,obs){
  // Posterior mean with a shared and a script-specific random effect
  // per printed attribute, plus a separate response for enclosed whites.
  const n=data.powers.length,sq=data.powers.map(Math.sqrt),D=n+4*26+1;
  const gram=unitMatrix(D),rhs=vector(D);
  function basis(id,axis){
    const a=vector(D);
    for(let i=0;i<n;i++)a[i]=sq[i]*bank.z[data.letters.length*i+id][axis];
    a[n+axis]=data.share;
    const glyph=data.letters[id];
    const group=id<16?1:id<62||"ゐゑゝゞ".includes(glyph)?2:id<108||"ヰヱヽヾ".includes(glyph)?3:0;
    if(group)a[n+26*group+axis]=data.local;
    return a;
  }
  function observe(x,y,w){
    for(let j=0;j<D;j++){
      if(x[j]===0)continue;
      const a=x[j]*w;
      rhs[j]+=a*y;
      for(let m=0;m<=j;m++)gram[j][m]+=a*x[m];
    }
  }
  for(const row of obs){
    for(let j=0;j<26;j++)observe(basis(row.id,j),row.z[j],1/data.noise[j]);
  }
  const coef=solve(gram,rhs);
  const distribution=Float64Array.from(data.powers,(x,i)=>x+sq[i]*coef[i]);
  const white={},goal={},ratio={},seen={};
  for(const {c,p,shape,area} of obs){
    seen[c]=shape;
    if(data.white[c]&&area>=.0008*16384){
      const [m,s,,a]=data.white[c];
      observe(a,(Math.log(area/16384)-p[3]-p[4]-m)/s,1);
    }
  }
  const theta=solve(gram,rhs);
  for(const [c,[m,s,[lo,hi],a]] of Object.entries(data.white)){
    white[c]=clampValue(m+s*dot(theta,a),lo-.1,hi+.1);
  }
  for(const [j,c] of Array.from(data.inventory).entries()){
    const id=data.letters.indexOf(c);
    goal[c]=Float64Array.from(data.average[id],(v,k)=>v+data.spread[id][k]*dot(coef,basis(id,k)));
    ratio[c]=dot(distribution,bank.ratio[j]);
  }
  return {goal,white,ratio,seen,...chooseStyle(data,bank,obs)};
}
function chooseCoordinates(data,bank,c,item,w,goal){
  const j=data.letters.indexOf(c),shape=bank.forms[item.tag];
  const codes=shape.v,ids=item.sources;
  const mass=normalized(ids.map(k=>w[k]));
  const base=mul(transpose(codes),mass);
  const z=ids.map(i=>bank.z[data.letters.length*i+j]);
  const center=mul(transpose(z),mass);
  const factors=[1,.08,.08,.26,.26,.64,.68,1,.36,.52,...Array(16).fill(.23)];
  const scaled=(r,i)=>(r-center[i])*factors[i];
  const X=z.map(vec=>Float64Array.from(vec,scaled));
  const delta=goal.map((v,i)=>scaled((v-data.average[j][i])/data.spread[j][i],i));
  const gram=unitMatrix(26,.47),p=mass.map(v=>.44/mass.length+.56*v);
  for(let i=0;i<mass.length;i++){
    const t=X[i];
    for(let k=0;k<26;k++){
      const a=p[i]*t[k];
      for(let b=0;b<=k;b++)gram[k][b]+=a*t[b];
    }
  }
  const y=solve(gram,delta),out=base.slice();
  for(let i=0;i<mass.length;i++){
    const a=.36*dot(y,X[i])*p[i];
    for(let k=0;k<out.length;k++)out[k]+=a*(codes[i][k]-base[k]);
  }
  const gain=Math.max(1,Math.sqrt(dot(out,out))/.95);
  return out.map(x=>x/gain);
}
function alignShape(x,r,corners){
  // Least squares common tangent. Preserve distinct incoming and
  // outgoing lengths and protect the hand-labelled corners.
  const keep=new Set(corners),out=x.slice();
  let start=0;
  for(const n of r){
    for(let j=0;j<n;j++){
      if(keep.has(start+j))continue;
      const a=6*(start+j),b=6*(start+(j+n-1)%n)+4;
      const u=x[a]-x[b],v=x[a+1]-x[b+1],p=x[a+2]-x[a],q=x[a+3]-x[a+1];
      const phi=Math.atan2(2*(u*v+p*q),u*u+p*p-v*v-q*q)/2;
      const nx=Math.cos(phi),ny=Math.sin(phi);
      const t=u*nx+v*ny,k=p*nx+q*ny;
      if(t*k>1e-7){
        out[a+2]=x[a]+k*nx;out[a+3]=x[a+1]+k*ny;
        out[b]=x[a]-t*nx;out[b+1]=x[a+1]-t*ny;
      }
    }
    start+=n;
  }
  return out;
}
function prepareContour(data,bank,ops,plan,c,k,options={}){
  const it=data.forms[c][k],shape=bank.forms[it.tag],ci=data.inventory.indexOf(c);
  const {lengths:r,signature:[b,holes]}=it;
  const {design=[0,0,0,0,0],guard=1,steps=4,white=0,adjust=true,smooth=true}=options;
  const g=plan.goal[c].slice();
  for(let i=0;i<5;i++){
    if(!design[i])continue;
    const shift=bank.changes[i*data.inventory.length+ci];
    const scale=ci>=100&&i===1?.35:1;
    for(let j=0;j<26;j++)g[j]+=scale*design[i]*shift[j];
  }
  // Bound extreme extrapolations (e.g. input made of isolated dots).
  const id=data.letters.indexOf(c),before=g.slice();
  for(let j=0;j<26;j++){
    const range=4.5*data.spread[id][j];
    g[j]=clampValue(g[j],data.average[id][j]-range,data.average[id][j]+range);
  }
  const ratio=clampValue(plan.ratio[c]+(design[2]||0)*.32,-1.6,1.6);
  const code=chooseCoordinates(data,bank,c,it,plan.morph,g);
  const sx=128*Math.exp(g[3]),sy=128*Math.exp(g[4]);
  const axes=shape.ctrl.slice(1).map((p,i)=>p.map((u,l)=>(l&1?sy:sx)*u*shape.rms[i]*.42));
  const trial=shape.ctrl[0].slice();
  let best=null;
  for(const damping of [1,.8,.58,.35,.12,0]){
    const z=code.map((v,i)=>it.neutral[i]+damping*(v-it.neutral[i]));
    for(let j=0;j<trial.length;j++){
      let v=shape.ctrl[0][j];
      for(let i=0;i<z.length;i++)v+=z[i]*shape.ctrl[i+1][j];
      trial[j]=v*(j&1?sy:sx)+128*g[1+(j&1)];
    }
    const rough=ops.press(trial,r,b)[0]===1;
    if(!rough&&best&&damping>0)continue;
    let result=null,tilt=g[5];
    try{result=ops.press(trial,r,b,4,g,ratio)}
    catch(e){
      if(!rough&&damping>0)continue;
      // A nearly horizontal long vowel with ample x-spread can have
      // an infeasible shear even at a modest requested covariance.
      const intrinsic=ops.press(trial,r,0,5)[5];
      const attempt=g.slice();
      for(const f of [.6,.28,.1,0]){
        attempt[5]=intrinsic+f*(g[5]-intrinsic);
        try{result=ops.press(trial,r,b,4,attempt,ratio);tilt=attempt[5];break}
        catch{ /* try a smaller change of slant */ }
      }
      if(!result)continue;
    }
    if(!best||result[12])best={damping,rough,tilt,start:result.slice(14)};
    if(result[12])break;
  }
  if(!best)throw Error(c+" の傾きを調整できません。");
  g[5]=best.tilt;
  const out=ops.solveShape(best.start,r,b,g,data.tolerance[ci],axes,guard,steps);
  let x=out.slice(30),film=out.slice(4,30),room=null,clean=!!out[2];
  if(holes&&clean&&(white!==0||adjust&&plan.white[c]!=null)){
    const a=ops.room(x,r,b);
    if(a>0){
      const init=Math.log(a/16384)-film[3]-film[4];
      const estimate=adjust?(plan.white[c]??init):init;
      const target=init+clampValue(estimate-init,-.48,.48)+white;
      const change=ops.space(x,r,b,target);
      if(change[4]){
        x=change.slice(32);film=change.slice(5,31);
        room={init,estimate,target,final:change[31]};
      }
    }
  }
  if(smooth){
    const aligned=alignShape(x,r,it.corners);
    if(ops.press(aligned,r,b)[0])x=aligned;
  }
  const clipped=ratio!==plan.ratio[c]+(design[2]||0)*.32||before.some((v,i)=>v!==g[i]);
  return {c,k,x,r,b,holes,corners:it.corners,code,clean,clipped,room,ratio,goal:g,
    film,damping:best.damping,objective:out[0]};
}

async function createStudio(data){
  const [z,hist,draw,shift,ratio,v,u,masks,native]=await Promise.all([
    unpack64(data.pose,Float32Array),fixed(data.histograms),fixed(data.drawings),
    unpack64(data.changes,Float32Array),unpack64(data.ratio,Float32Array),
    unpack64(data.code,Float32Array),unpack64(data.curves,Int16Array),unpack64(data.reference),
    unpack64(data.binary).then(x=>WebAssembly.instantiate(x))
  ]);
  const ops=nativeOps(native.instance.exports),forms={};
  let iv=0,iu=0;
  for(const c of data.inventory){
    for(const row of data.forms[c]){
      const n=sumOf(row.lengths)*6,d=row.units.length-1,w=row.sources.length;
      const codes=partition(v.subarray(iv,iv+d*w),d);
      const rms=Float64Array.from(transpose(codes),xs=>Math.sqrt(dot(xs,xs)/w));
      const ctrl=row.units.map(scale=>{
        const t=u.subarray(iu,iu+n);
        iu+=n;
        return Float64Array.from(t,x=>x*scale);
      });
      forms[row.tag]={v:codes,rms,ctrl};iv+=d*w;
    }
  }
  if(iv!==v.length||iu!==u.length)throw Error("制御点を読み込めません。");
  const bank={z:partition(z,26),draw:partition(draw,576),hist:partition(hist,80),forms,
    ratio:transpose(partition(ratio,data.inventory.length)),changes:partition(shift,26)};
  const originals=partition(masks,16384);
  function preset(i,letters=data.samples.both){
    return Object.fromEntries(Array.from(letters,c=>{
      const j=data.chart.indexOf(c);
      if(j<0)throw Error("この字の見本は付属していません。");
      return [c,originals[i*data.chart.length+j].slice()];
    }));
  }
  function read(c,alpha){
    const id=data.observed.indexOf(c);
    if(id<0||Array.from(c).length!==1||alpha.length!==16384)throw Error("文字と見本の対応を確認してください。");
    const values=ops.study(0,alpha),p=values.slice(0,26);
    if(p[0]<-6||p[0]>-.3||!values[682])throw Error(c+" の黒みが範囲外です。");
    const z=p.map((x,i)=>(x-data.average[id][i])/data.spread[id][i]);
    return {id,c,p,z,turn:values.slice(26,106),draw:values.slice(106,682),
      shape:Array.from(values.slice(682,684)),area:values[684]};
  }
  function study(samples){
    const obs=Object.entries(samples).map(([c,x])=>read(c,x));
    if(!obs.length)throw Error("手本が一字以上必要です。");
    return fitPlan(data,bank,obs);
  }
  const rank=(...args)=>rankForms(data,...args);
  const make=(...args)=>prepareContour(data,bank,ops,...args);
  const tips=await tipStudio(data,ops);
  const parts=await secondary(data,ops);
  return {preset,ops,read,study,rank,make,tips,parts};
}
