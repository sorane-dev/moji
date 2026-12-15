"use strict";
// tip_press_data.describe and tip_press_model.Press, one letter per call.
// No IDs or graph ordering are part of the attention keys.
const clamp=(n,lo,hi)=>Math.max(lo,Math.min(hi,n));
const axes=[[1,0],[-.8,.6],[.8,.6],[0,1]];
const unbase64=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
function signalVectors(lines){
  const n=lines.length;
  let total=0;
  const p=lines.map(([kind,head,tail,xyz])=>{
    const lo=[0,1].map(k=>Math.min(...xyz.map(v=>v[k]))),hi=[0,1].map(k=>Math.max(...xyz.map(v=>v[k])));
    const mid=lo.map((v,k)=>(v+hi[k])/2),span=lo.map((v,k)=>hi[k]-v);
    const diff=vectorTo(xyz[0],xyz.at(-1)),norm=Math.hypot(...diff),u=diff.map(v=>v/Math.max(.001,norm));
    const arc=xyz.slice(1).reduce((s,v,i)=>s+separation(v,xyz[i]),0);
    total+=arc;
    const features=[
      ...[0,1,2,3,4,5].map(j=>Number(j===kind)),
      ...[0,7,12,32].map(j=>Number(j===Math.abs(head)%100)),
      ...[0,4,7,8,13,32].map(j=>Number(j===Math.abs(tail)%100)),
      ...[0,3,6].flatMap(j=>xyz[j].map(x=>x*2-1)),...u,...u.map(Math.abs),...span,norm,arc
    ];
    return {mid,lo,hi,u,features};
  });
  const x=p.map(v=>new Float32Array([...v.features,total/3.5-1,n/12-1]));
  const e=p.map((a,i)=>p.map((b,j)=>{
    const rel=vectorTo(a.mid,b.mid);
    const gap=a.lo.map((v,k)=>Math.max(v,b.lo[k])-Math.min(a.hi[k],b.hi[k]));
    return new Float32Array([...rel.map(t=>t*2),...rel.map(t=>Math.abs(t)*2),
      ...rel.map(t=>clamp(t*8,-1,1)),...gap.map(t=>clamp(t*8,-1,1)),
      ...gap.map(t=>Math.exp(-11*Math.max(t,0))),...a.u.map((v,k)=>v*b.u[k]),Number(i===j)]);
  }));
  return {x,e,centers:p.map(v=>v.mid)};
}
function pressNet(raw){
  const weights={};
  for(const [key,[shape,data]] of Object.entries(raw)){
    const row=new Float32Array(unbase64(data).buffer);
    if(shape.reduce((n,d)=>n*d,1)!==row.length||!row.every(Number.isFinite))throw Error("太さのモデルが不正です。");
    weights[key]=row;
  }
  function linear(name,input,add,activate=false){
    const m=weights[name+".weight"],out=weights[name+".bias"].slice();
    if(m.length!==out.length*input.length)throw Error("太さのモデルの形式が違います。");
    for(let i=0,t=0;i<out.length;i++){
      let s=out[i];
      for(let k=0;k<input.length;k++)s+=m[t++]*input[k];
      if(add)s+=add[i];
      out[i]=activate?s/(1+Math.exp(-s)):s;
    }
    return out;
  }
  const feed=(name,x,add)=>linear(name+".2",linear(name+".0",x,null,true),add);
  function combine(name,x,e,bias,offset){
    const z=x.map(row=>linear(name+".linear",row));
    return x.map((v,i)=>{
      const vec=new Float32Array(116),att=new Float64Array(x.length);
      for(let h=0;h<4;h++){
        const base=h*16;
        let best=-Infinity;
        for(let j=0;j<x.length;j++){
          let dot=0;
          for(let k=base;k<base+16;k++)dot+=z[i][k]*z[j][64+k];
          att[j]=dot/4+bias[i][j][offset+h];
          best=Math.max(best,att[j]);
        }
        let sum=0;
        for(let j=0;j<x.length;j++)sum+=att[j]=Math.exp(att[j]-best);
        for(let j=0;j<x.length;j++){
          const ratio=att[j]/sum;
          for(let k=base;k<base+16;k++)vec[k]+=z[j][128+k]*ratio;
          for(let k=0;k<13;k++)vec[64+13*h+k]+=e[i][j][k]*ratio;
        }
      }
      const y=linear(name+".out",vec,v);
      const mean=y.reduce((s,k)=>s+k,0)/64;
      const scale=1/Math.sqrt(y.reduce((s,k)=>s+(k-mean)**2,0)/64+.00001);
      const a=weights[name+".norm.weight"],b=weights[name+".norm.bias"];
      const t=y.map((k,j)=>(k-mean)*scale*a[j]+b[j]);
      return feed(name+".ff",t,t);
    });
  }
  return (lines,card)=>{
    if(card.length!==8||!card.every(x=>Number.isFinite(x)&&Math.abs(x)<=8))throw Error("太さの手本を確認してください。");
    const {x,e,centers}=signalVectors(lines);
    const cardInput=linear("prints",card);
    const bias=e.map(row=>row.map(v=>feed("edges",v)));
    let h=x.map(row=>linear("body",row,cardInput));
    h=combine("first",h,e,bias,0);h=combine("next",h,e,bias,4);
    const adjustments=h.map(row=>Array.from(feed("last",row),(v,j)=>j<2?
      clamp(.78*card[j]+.48*v,-.32-.28*card[7],1.85):j<4?Math.tanh(v*.48)*.035:Math.tanh(v*.5)*.13));
    return {centers,adjustments};
  };
}
function pressModule(core,text,sans=false,levels=0){
  const bytes=new TextEncoder().encode(text);
  if(bytes.length>131072)throw Error("一字の記述は128 KiBまでです。");
  const ptr=core.reserve(bytes.length);
  new Uint8Array(core.memory.buffer,ptr,bytes.length).set(bytes);
  const start=core.stocks(+sans,levels),size=core.count();
  if(!size||size>10*1024*1024)throw Error("輪郭が複雑すぎます。");
  const value=JSON.parse(new TextDecoder().decode(new Uint8Array(core.memory.buffer,start,size)));
  if(value.error)throw Error(value.error);
  return value;
}
