"use strict";
// Sparse instructions and reference observations in 128 px per em.
// At the storage boundary a point uses 1/1000 em and its response
// is rounded after tangent smoothing to 1/4096 px per unit coefficient.
const modes=30,rate=.128,levels=4096;
const vector=n=>new Float64Array(n);
const matrix=(m,n=m)=>Array.from({length:m},()=>vector(n));
const unitMatrix=(n,scale=1)=>matrix(n).map((row,i)=>{row[i]=scale;return row});
function nearest(x){
  const base=Math.floor(x);
  return x===base+.5&&base%2===0?base:Math.round(x);
}
function dot(a,b){
  let x=0;
  for(let j=0;j<a.length;j++)x+=a[j]*b[j];
  return x;
}
function transpose(a){return Array.from({length:a[0].length},(_,i)=>Float64Array.from(a,row=>row[i]))}
function mul(a,v){return Float64Array.from(a,row=>dot(row,v))}
function matprod(a,b){const c=transpose(b);return a.map(r=>mul(c,r))}
function solve(a,b){
  // Cholesky for the symmetric, regularized normal equations.
  const n=a.length,y=Float64Array.from(b),l=matrix(n);
  for(let i=0;i<n;i++){
    for(let j=0;j<=i;j++){
      let v=a[i][j];
      for(let k=0;k<j;k++)v-=l[i][k]*l[j][k];
      l[i][j]=i===j?Math.sqrt(v):v/l[j][j];
    }
    for(let j=0;j<i;j++)y[i]-=l[i][j]*y[j];
    y[i]/=l[i][i];
  }
  for(let i=n-1;i>=0;i--){
    for(let j=i+1;j<n;j++)y[i]-=l[j][i]*y[j];
    y[i]/=l[i][i];
  }
  if(!y.every(Number.isFinite))throw Error("手本と指示を確認してください。");
  return y;
}
// Signed distance in the same narrow quantized band used for training.
// The coverage at partially inked pixels gives the subpixel transition.
function distanceField(alpha){
  if(alpha.length!==16384)throw Error("手本は1字128角です。");
  const out=new Uint8Array(16384),stride=132;
  const passes=[[-1,1],[-stride,1],[-stride-1,1.4],[-stride+1,1.4],
    [-2-stride,2.1969],[2-stride,2.1969],[-1-2*stride,2.1969],[1-2*stride,2.1969]];
  for(const color of [false,true]){
    const data=new Float32Array(stride*stride).fill(10);
    for(let i=0;i<alpha.length;i++)if((alpha[i]>=128)!==color)data[(2+(i>>7))*stride+2+(i&127)]=0;
    for(let dir of [1,-1]){
      let i=dir>0?0:16383;
      for(let m=0;m<16384;m++,i+=dir){
        const idx=(2+(i>>7))*stride+2+(i&127);
        if(!data[idx])continue;
        let x=data[idx];
        for(let q=0;q<passes.length;q++){
          const p=passes[q];
          x=Math.min(x,data[idx+dir*p[0]]+p[1]);
        }
        data[idx]=x;
      }
    }
    for(let i=0;i<alpha.length;i++)if((alpha[i]>=128)===color){
      const d=data[(2+(i>>7))*stride+2+(i&127)];
      const v=alpha[i]>0&&alpha[i]<255?alpha[i]/255-.5:(color?1:-1)*(d-.5);
      out[i]=128+Math.min(127,Math.max(-127,nearest(v*20)));
    }
  }
  return out;
}
function sampleField(field,p,q){
  const a=p-.5,b=q-.5,x=Math.floor(a),y=Math.floor(b);
  const u=a-x,v=b-y;
  const get=(i,j)=>i<0||i>127||j<0||j>127?0:field[j*128+i];
  const row=j=>get(x,j)*(1-u)+get(x+1,j)*u;
  return (row(y)*(1-v)+row(y+1)*v-128)*.05;
}
function fitExamples(obs,refs,enabled,config){
  const input=refs.map((alpha,i)=>enabled[i]?distanceField(alpha):null);
  const {ridge,radius,steps}=config;
  let theta=vector(modes),gram=unitMatrix(modes,ridge),total=0;
  for(let j=0;j<obs.length;j+=95)if(input[obs[j]])total+=obs[j+4];
  if(!total)return {theta,gram};
  for(let stage=0;stage<steps;stage++){
    gram=unitMatrix(modes,ridge);
    const rhs=vector(modes),tol=stage?radius:1.85;
    for(let j=0;j<obs.length;j+=95){
      const field=input[obs[j]];
      if(!field)continue;
      const begin=j+5,s=begin+modes;
      let x=obs[j+1],y=obs[j+2],goal=0;
      for(let k=0;k<modes;k++){
        goal+=obs[begin+k]*theta[k];x+=obs[s+2*k]*theta[k];y+=obs[s+2*k+1]*theta[k];
      }
      const error=sampleField(field,x,y)-obs[j+3];
      goal+=Math.min(4.5,Math.max(-4.5,error));
      const weight=obs[j+4]/(total*Math.sqrt(1+(error/tol)**2));
      for(let a=0;a<modes;a++){
        const f=obs[begin+a]*weight;
        rhs[a]+=goal*f;
        const r=gram[a];
        for(let b=0;b<=a;b++)r[b]+=f*obs[begin+b];
      }
    }
    for(let a=0;a<modes;a++)for(let b=0;b<a;b++)gram[b][a]=gram[a][b];
    theta=solve(gram,rhs);
  }
  return {theta,gram};
}

function change(precision,samples,desired,scope,strength=.16){
  if(!samples.length)return vector(modes);
  if(!["basic","all","detail"].includes(scope))throw Error("対象の取り方が不正です。");
  let q=unitMatrix(modes);
  if(scope==="basic")q=q.map(v=>v.slice(0,6));
  else if(scope==="detail"){
    const a=precision.slice(0,6).map(x=>x.slice(0,6));
    const b=transpose(precision.slice(0,6).map(x=>x.slice(6).map(v=>-v)));
    q=transpose(b.map(row=>solve(a,row))).concat(unitMatrix(modes-6));
  }
  const data=matprod(samples,q);
  const g=matprod(transpose(q),matprod(precision,q));
  const n=data[0].length,y=vector(n);
  for(let i=0;i<n;i++)for(let j=0;j<n;j++)g[i][j]*=strength;
  for(let k=0;k<data.length;k++)for(let i=0;i<n;i++){
    y[i]+=data[k][i]*desired[k];
    for(let j=0;j<n;j++)g[i][j]+=data[k][i]*data[k][j];
  }
  return mul(q,solve(g,y));
}

function nextControl(ends){
  const next=new Int32Array(ends.at(-1));
  let start=0;
  for(const end of ends){
    for(let i=start;i<end;i++)next[i]=i===end-1?start:i+1;
    start=end;
  }
  return next;
}
// Preserve shared horizontal/vertical edges and pool any coordinate
// reversals. Constraint acts before quantization. Local edits are explicit.
function keepOrder(x,next,movement,keep=.14){
  const n=next.length,output=new Int32Array(2*n);
  for(let axis=0;axis<2;axis++){
    const parent=Int32Array.from(next,(_,i)=>i);
    const root=i=>{while(parent[i]!==i){parent[i]=parent[parent[i]];i=parent[i]}return i};
    const z=vector(n),count=vector(n),sum=vector(n);
    const coord=i=>x[2*i+axis];
    for(let i=0;i<n;i++){
      if(coord(i)===coord(next[i]))parent[root(i)]=root(next[i]);
      z[i]=(1-keep)*coord(i)+movement[2*i+axis];
    }
    for(let pass=0;pass<=n;pass++){
      sum.fill(0);count.fill(0);
      for(let i=0;i<n;i++){const t=root(i);sum[t]+=z[i];count[t]++}
      const y=sum.map((_,i)=>sum[root(i)]/count[root(i)]);
      let bad=false;
      for(let i=0;i<n;i++){
        const j=next[i];
        if((coord(j)-coord(i))*(y[j]-y[i])<0){parent[root(j)]=root(i);bad=true}
      }
      if(!bad){
        for(let i=0;i<n;i++)output[2*i+axis]=nearest(y[i]+keep*coord(i));
        break;
      }
      if(pass===n)throw Error("点の並びを整えられません。");
    }
  }
  return output;
}


function validScalar(cp){
  return Number.isInteger(cp)&&cp>=33&&cp<=0x10fffd&&!(cp>=0xd800&&cp<=0xdfff)&&cp%65536<65534;
}
function validTriples(points){
  if(!points||points.length<6||points.length%3||points.length>4096*3)return false;
  let begin=true,off=0;
  for(let j=0;j<points.length;j+=3){
    const x=points[j],y=points[j+1],f=points[j+2];
    if(!Number.isInteger(x)||!Number.isInteger(y)||Math.abs(x)>4096||Math.abs(y)>4096||
        !Number.isInteger(f)||f<0||f>3)return false;
    if(f&1){
      if(off===1)return false;
      off=0;
    }else if(begin||++off>2)return false;
    begin=!!(f&2);
    if(begin){
      if(off===1)return false;
      off=0;
    }
  }
  return begin;
}
function parseCurves(record){
  if(record?.format!=="ink-lab-curves/1"||!["mincho","gothic"].includes(record.style)
     ||!Array.isArray(record.rows)||record.rows.length>256||!record.rows.length)throw Error("「偏と旁を組む」の curves.json を選んでください。");
  const map=new Map();let size=0;
  for(const row of record.rows){
    if(!validScalar(row?.cp)||!Array.isArray(row.points)||!validTriples(row.points))throw Error("読み込む輪郭の点や文字番号が不正です。");
    const c=String.fromCodePoint(row.cp);
    if(map.has(c))throw Error("同じ文字番号の輪郭が複数あります。");
    if((size+=row.points.length)>500000)throw Error("読み込む文字数を減らしてください。");
    map.set(c,Int16Array.from(row.points));
  }
  return map;
}

class DesignLetter{
  constructor(c,triples,net){
    if(!validTriples(triples))throw Error("不正な輪郭　"+c);
    this.c=c;
    this.n=triples.length/3;
    const {n}=this;
    this.on=[];this.ends=[];this.x=new Int32Array(n*2);
    for(let i=0;i<n;i++){
      this.x[2*i]=triples[3*i];this.x[2*i+1]=triples[3*i+1];this.on.push(triples[3*i+2]&1);
      if(triples[3*i+2]&2)this.ends.push(i+1);
    }
    this.next=nextControl(this.ends);
    this.data=net.actions(n,triples);
    this.value=triples;
  }
  row(point,axis,other=null){
    const ok=i=>Number.isInteger(i)&&i>=0&&i<this.n;
    if(!ok(point)||![0,1].includes(axis)||other!==null&&(!ok(other)||other===point))throw Error("指示する点を選んでください。");
    const a=(2*point+axis)*modes,b=(2*other+axis)*modes;
    const x=vector(modes);
    for(let j=0;j<modes;j++)x[j]=(this.data[a+j]-(other===null?0:this.data[b+j]))/levels;
    return x;
  }
  handles(axis){
    const crossings=[];
    for(let i=0;i<this.n;i++){
      const j=this.next[i],a=2*i,b=2*j;
      if(this.on[i]&&this.on[j]&&this.x[a+axis]===this.x[b+axis]&&
         (this.x[a+1-axis]<=500)!==(this.x[b+1-axis]<=500))crossings.push(i);
    }
    return crossings.sort((u,v)=>this.x[2*u+axis]-this.x[2*v+axis]);
  }
  draw(theta,local=[]){
    const {n,x,next,on,ends}=this;
    const v=vector(2*n);
    for(let i=0;i<2*n;i++){
      let sum=0;
      for(let j=0;j<modes;j++)sum+=this.data[modes*i+j]*theta[j];
      v[i]=sum/(rate*levels);
    }
    const coords=keepOrder(x,next,v);
    for(const [c,id,axis,offset] of local)if(c===this.c)coords[id*2+axis]+=offset;
    return {cp:this.c.codePointAt(0),parts:[{coords:Array.from(coords),on,ends,hidden:[]}]};
  }
}
function distinct(s){return [...new Set([...s].filter(c=>!(/\s/u).test(c)))]}
function editsFor(state,read,design,fit){
  const samples=[],offset=[];
  for(const [c,i,axis,value,b] of state.hints){
    samples.push(read(c).row(i,axis,b));offset.push(value*rate);
  }
  const prior=design.gram.map(row=>row.map(x=>x/fit.ridge));
  const delta=change(prior,samples,offset,state.scope);
  const before=design.theta.map(x=>x*state.mix/100);
  return {theta:before.map((x,j)=>x+delta[j]),before,delta};
}
function rawLetters(style,specification){
  const {sizes,data}=specification;
  const count=sizes.reduce((a,b)=>a+b,0);
  if(count*3!==data.length)throw Error("原稿を復元できません。");
  const items=new Map();let at=0;
  for(const [i,c] of [...specification.chars].entries()){
    const len=sizes[i]*3;
    items.set(c,data.subarray(at,at+len));at+=len;
  }
  return items;
}
class DesignEngine{
  static async open(){
    if(!globalThis.DecompressionStream||!globalThis.WebAssembly)throw Error("WebAssembly と圧縮の展開が必要です。");
    const meta=JSON.parse(document.getElementById("design-data").textContent);
    const {stamp,info,layout,template,credits,book}=meta;
    const [bin,weights]=await Promise.all([pairBytes(meta.wasm),pairBytes(meta.net)]);
    const wasm=(await WebAssembly.instantiate(bin)).instance.exports;
    const send=v=>{
      const ptr=wasm.buffer(v.length);
      new Float32Array(wasm.memory.buffer,ptr,v.length).set(v);
    };
    let at=0;
    for(const [name,m,n] of layout){
      const length=(m||1)*n,block=new Float32Array(name.length+length);
      block.set(Uint8Array.from(name,c=>c.charCodeAt(0)));
      block.set(new Float32Array(weights,at*4,length),name.length);
      send(block);wasm.learn(name.length,m,n);at+=length;
    }
    if(at*4!==weights.byteLength)throw Error("モデルの容量が不正です。");
    const actions=(n,t)=>{
      send(t);
      const ptr=wasm.infer(n,0);
      if(!ptr)throw Error("面積のない輪郭か、開いた曲線です。");
      const a=new Float32Array(wasm.memory.buffer,ptr,n*2*modes);
      if(!a.every(q=>Number.isInteger(q)&&Math.abs(q)<=32767))throw Error("点の応答値が範囲外です。");
      return Int16Array.from(a);
    };
    const library={},charts={},obs={};
    await Promise.all(Object.keys(book.styles).map(async style=>{
      const entry=book.styles[style];
      const [a,b]=await Promise.all([pairBytes(entry.points),pairBytes(meta.observations[style])]);
      library[style]=rawLetters(style,{data:new Int16Array(a),sizes:entry.sizes,chars:book.chars});
      obs[style]=new Float32Array(b);
      delete entry.points;
    }));
    await Promise.all(Object.entries(meta.chart).map(async ([key,buf])=>{
      const data=new Uint8Array(await pairBytes(buf));
      charts[key]=Array.from({length:16},(_,i)=>data.subarray(i*16384,(i+1)*16384));
    }));
    const review=meta.review;
    if(review){
      const chars=review.chars;
      review.ids=new Map([...chars].map((c,i)=>[c,i]));
      if(stamp!==review.stamp||review.version!==1)throw Error("検字用の原稿の版が違います。");
      await Promise.all(Object.entries(review.styles).map(async ([style,entry])=>{
        const [outlines,maps]=await Promise.all([pairBytes(entry.points),pairBytes(entry.heat)]);
        entry.alt=rawLetters(style,{data:new Int16Array(outlines),sizes:entry.sizes,chars});
        entry.maps=new Uint8Array(maps);entry.order=[...entry.order];
        delete entry.points;delete entry.heat;
      }));
    }
    return new DesignEngine({actions,library,obs,book,info,template,credits,stamp,charts,review,compatible:meta.compatible});
  }
  constructor(args){
    Object.assign(this,args);
    this.cache=new Map();
  }
  letter(style,c,custom=null){
    const raw=custom?.get(c)||this.library[style].get(c);
    if(!raw)throw Error("原稿のない字　"+c);
    if(!this.cache.has(raw)){
      this.cache.set(raw,new DesignLetter(c,raw,this));
      if(this.cache.size>400)this.cache.delete(this.cache.keys().next().value);
    }
    return this.cache.get(raw);
  }
  fit(style,chart,enabled){
    return fitExamples(this.obs[style],chart,enabled,this.info.fit);
  }
  font(style,rows){
    return formFont({dynamic:true,info:{style,values:rows,design:true},template:this.template},rows);
  }
}
