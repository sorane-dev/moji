"use strict";
const tipsData=JSON.parse(document.querySelector("#tip-data").textContent);
const KINDS=["鱗","左払い","右払い","はね"];
const axes=[[1,0],[-.8,.6],[.8,.6],[0,1]];
const clamp=(x,lo,hi)=>Math.max(lo,Math.min(hi,x));
const decode64=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
const decodeText=bytes=>new TextDecoder().decode(bytes);
const flatten=a=>a.flatMap(v=>Array.from(v));
const bytesHex=a=>Array.from(a,c=>c.toString(16).padStart(2,"0")).join("");
async function unpress(src,max=32<<20){
  const input=typeof src==="string"?decode64(src):src;
  const stream=new Blob([input]).stream().pipeThrough(new DecompressionStream("deflate"));
  const reader=stream.getReader(),parts=[];
  let n=0;
  while(true){
    const {value,done}=await reader.read();
    if(done)break;
    n+=value.length;
    if(n>max){await reader.cancel();throw Error("データが大きすぎます。")}
    parts.push(value);
  }
  const bytes=new Uint8Array(n);
  n=0;
  for(const a of parts){bytes.set(a,n);n+=a.length}
  return bytes.buffer;
}
async function jsonPack(s){
  return JSON.parse(decodeText(await unpress(s)));
}
function shapeInput(k,f){
  const [x,y,d,w,a,b,c,e]=f;
  return [+(k===0),+(k===1),+(k===2),+(k===3),(x-500)/280,(y-500)/280,(d-165)/42,(w-58)/34,
    (a-1)*3,(c-1)*3,b*1.8,e*1.8,Math.log(Math.max(w,1)/58)*2,(b-e)*3,+(y<125),+(y>875)].map(t=>clamp(t,-5,5));
}
function sketchNoise(seed){
  let x=seed>>>0;
  const rand=()=>{
    x=(x+0x9e3779b9)>>>0;
    let h=Math.imul(x^(x>>>16),0x21f0aaad);
    h=Math.imul(h^(h>>>15),0x735a2d97);
    return ((h^(h>>>15))>>>0)/4294967296;
  };
  const z=[];
  for(let i=0;i<20;i++){
    const r=Math.sqrt(-2*Math.log(1-rand())),u=2*Math.PI*rand();
    z.push(r*Math.cos(u),r*Math.sin(u));
  }
  return z;
}
class TipPen{
  constructor(core,dict){
    this.core=core;
    this.mean=dict.subarray(0,194);
    this.basis=dict.subarray(194,194*41);
    this.scale=dict.subarray(194*41);
    this.loaded=null;
    this.hands=new Map();
  }
  static async create(data){
    const [module,dict,raw]=await Promise.all([unpress(data.wasm),unpress(data.origin),unpress(data.net.data)]);
    const {instance}=await WebAssembly.instantiate(module,{});
    const pen=new TipPen(instance.exports,new Float32Array(dict));
    pen.register(data.net,raw);
    for(const hand of data.hands)await pen.add(hand);
    return pen;
  }
  register(net,raw){
    const values=new Int16Array(raw);
    let at=0;
    for(const [name,rows,cols,scale] of net.spec){
      const n=(rows||1)*cols;
      const memory=this.buffer(name.length+n);
      for(let i=0;i<name.length;i++)memory[i]=name.charCodeAt(i);
      for(let i=0;i<n;i++)memory[i+name.length]=values[at++]*scale;
      this.core.register(name.length,rows,cols);
    }
    if(at!==values.length||this.scale.length!==40)throw Error("モデルが読み取れません。");
  }
  buffer(n){
    const ptr=this.core.buffer(n);
    return new Float32Array(this.core.memory.buffer,ptr,n);
  }
  async add(hand){
    if(typeof hand.rows!=="string"||hand.rows.length>60000||typeof hand.sans!=="boolean"||
       typeof hand.name!=="string"||!hand.name.trim()||hand.name.length>40||/[\u0000-\u001f\u202a-\u202e\u2066-\u2069]/.test(hand.name))throw Error("手本の形式が違います。");
    const refs=new Float32Array(await unpress(hand.rows,128*56*4));
    const counts=[0,0,0,0];
    if(!refs.length||refs.length%56||!refs.every(x=>Number.isFinite(x)&&Math.abs(x)<32))throw Error("手本の値が不正です。");
    for(let i=0;i<refs.length;i+=56){
      const role=Array.from(refs.subarray(i,i+4));
      const k=role.indexOf(1);
      if(k<0||role.filter(x=>x===0).length!==3)throw Error("画種が読み取れません。");
      counts[k]++;
    }
    if(!counts.every(t=>t>0))throw Error("4種類の手本が必要です。");
    if(typeof hand.joins!=="string"||hand.joins.length>12000)throw Error("角の情報がありません。");
    const joins=new Float32Array(await unpress(hand.joins,4*97*4*4));
    if(joins.length!==4*97*4||!joins.every(v=>Number.isFinite(v)&&v>=0&&v<=48))
      throw Error("角の値を確認してください。");
    const practice=hand.sheet?await readPractice(hand.sheet):null;
    let joints=null;
    if(hand.turns!==undefined){
      if(typeof hand.turns!=="string"||hand.turns.length>120000||!practice)throw Error("角の記録を確認してください。");
      const data=new Float32Array(await unpress(hand.turns,384*56*4));
      joints=readKnots(data,practice.length);
    }
    const entry={...hand,refs,joins,counts,practice,joints};
    this.hands.set(hand.id,entry);
    return entry;
  }
  choose(hand){
    if(this.loaded!==hand){
      this.buffer(hand.refs.length).set(hand.refs);
      this.core.supply();
      this.loaded=hand;
    }
  }
  path(code,depth,width){
    const p=[];
    for(let j=0;j<97;j++){
      const t=j/96;
      let a=this.mean[2*j],b=this.mean[2*j+1];
      for(let k=0;k<40;k++){
        const v=code[k]*this.scale[k],i=k*194+2*j;
        a+=v*this.basis[i];b+=v*this.basis[i+1];
      }
      p.push([depth*Math.sin(t*Math.PI)+200*a,width*(.5-t)+200*b]);
    }
    p[0]=[0,width*.5];p[96]=[0,-width*.5];
    Object.defineProperty(p,"code",{value:code.slice()});
    return p;
  }
  leading(points,kind){
    const [a,b]=[[.23,-1],[1,0],[1,-.2],[-.08,1]][kind];
    const logit=points.map(([x,y])=>(x*a+y*b)*.25),max=Math.max(...logit);
    let wx=0,wy=0,sum=0;
    for(let j=0;j<points.length;j++){
      const w=Math.exp(logit[j]-max);sum+=w;wx+=w*points[j][0];wy+=w*points[j][1];
    }
    return [wx/sum,wy/sum];
  }
  redirect(queries,points,motions){
    const n=queries.length;
    if(!tipsData.aim||!n||n>256||n!==points.length||n!==motions.length)
      throw Error("先端の位置を指定できません。");
    const input=this.buffer(n*60);
    for(let i=0;i<n;i++){
      const {f,kind}=queries[i],begin=60*i;
      input.set(shapeInput(kind,f),begin);
      input.set(points[i].code,begin+16);
      input.set(this.leading(points[i],kind).map(v=>v/110),begin+56);
      input.set(motions[i].map(x=>x/50),begin+58);
    }
    const ptr=this.core.redirect();
    const out=new Float32Array(this.core.memory.buffer,ptr,n*40);
    return queries.map(({f},i)=>this.path(out.subarray(i*40,i*40+40),f[2],f[3]));
  }
  examples(hand,kind){
    const refs=hand.refs;
    const result=[];
    for(let i=0;i<refs.length;i+=56){
      if(refs[i+kind]===1){
        const depth=refs[i+6]*42+165,width=refs[i+7]*34+58;
        result.push(this.path(refs.subarray(i+16,i+56),depth,width));
      }
    }
    return result;
  }
  polish(hand,queries,points,threshold=.57,raw=false){
    if(!queries.length)return [];
    const n=queries.length;
    const input=this.buffer(n*591);
    for(let i=0;i<n;i++){
      const {kind,f}=queries[i],start=i*591;
      input[start]=kind;
      input.set(f,start+1);
      input.set(points[i].flat(),start+9);
      input.set(hand.joins.subarray(kind*388,(kind+1)*388),start+203);
    }
    const ptr=this.core.polish(threshold,+raw);
    const out=new Float32Array(this.core.memory.buffer,ptr,this.core.count());
    if(raw)return Array.from(out);
    let at=0;
    return queries.map((_,i)=>{
      const end=at+1+out[at];
      const ok=out[++at]>0;
      const num=out[++at];
      const segments=out[++at];
      at++;
      const knots=[];
      for(let j=0;j<num;j++){knots.push(Array.from(out.subarray(at,at+3)));at+=3}
      const path=Array.from(out.subarray(at,end));
      at=end;
      return {ok,segments,knots,path};
    });
  }
  infer(hand,queries,steps=0){
    if(!queries.length)return [];
    if(queries.length>256)throw Error("一度に生成できる筆端は256か所です。");
    this.choose(hand);
    const n=queries.length;
    const input=this.buffer(n*504);
    for(let i=0;i<n;i++){
      const {kind,noise}=queries[i],base=i*504;
      penInput(queries[i],input,base);
      if(this.prior)this.prior(hand,kind,input,base);
      if(steps)input.set(noise,base+464);
    }
    const ptr=this.core.draw(steps);
    const out=new Float32Array(this.core.memory.buffer,ptr,n*40);
    return queries.map(({f},i)=>this.path(out.subarray(40*i,40*i+40),f[2],f[3]));
  }
}
class TipBook{
  constructor(data){
    this.data=data;
    this.entries=new Map();
    this.parts=new Map();
    this.pending=new Map();
    for(const block of data.sections)for(const c of block.letters)this.parts.set(c,block);
  }
  async read(block){
    let bytes=block.blob;
    if(!bytes){
      const res=await fetch(new URL(block.file,document.baseURI),{credentials:"omit"});
      if(!res.ok)throw Error("追加の漢字を取得できません。");
      bytes=new Uint8Array(await res.arrayBuffer());
      if(crypto.subtle&&bytesHex(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)))!==block.sha)
        throw Error("漢字データが一致しません。");
    }
    for(const [c,row] of await jsonPack(bytes))this.entries.set(c,row);
  }
  async open(){
    await this.read({blob:this.data.proofs});
    return this;
  }
  async need(letters){
    const more=new Set();
    for(const c of letters){
      if(!this.entries.has(c)&&this.parts.has(c))more.add(this.parts.get(c));
    }
    await Promise.all(Array.from(more,block=>{
      if(!this.pending.has(block)){
        this.pending.set(block,this.read(block).finally(()=>this.pending.delete(block)));
      }
      return this.pending.get(block);
    }));
  }
  get(c,sans){
    return this.entries.get(c)?.[Number(sans)];
  }
}
function penInput({kind,f,ink},input,base){
  input.set(shapeInput(kind,f),base);
  if(typeof ink==="string"){
    if(ink.length!==896)throw Error("画の観測値が不足しています。");
    for(let j=0;j<448;j++)input[base+16+j]=parseInt(ink.slice(j*2,j*2+2),16)/128-.32;
  }else{
    if(ink.length!==448)throw Error("画の観測値が不足しています。");
    for(let j=0;j<448;j++)input[base+16+j]=ink[j]/128-.32;
  }
}
function queryFor(mark,seed){
  return {native:mark.length>=7,kind:mark[1],f:mark[2],ink:mark[3],noise:seed?sketchNoise(seed):null};
}
