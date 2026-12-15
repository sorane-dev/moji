"use strict";
// Analytic profiles, the attention network and signed displacements run
// entirely in the browser. Keep contours separate for subsequent edits.
async function pairBytes(s){
  const a=Uint8Array.from(atob(s),c=>c.charCodeAt(0));
  const stream=new Blob([a]).stream().pipeThrough(new DecompressionStream("deflate"));
  return new Response(stream).arrayBuffer();
}
async function pairJSON(s){return JSON.parse(new TextDecoder().decode(await pairBytes(s)))}

function pairPath(part){
  const {coords,ends,on}=part;
  const xy=i=>coords[2*i]+" "+coords[2*i+1];
  let start=0,d="";
  for(const end of ends){
    d+="M"+xy(start);
    for(let i=start;i<end-1;){
      if(on[i+1])d+=" L"+xy(++i);
      else{d+=" C"+xy(i+1)+" "+xy(i+2)+" "+xy(i+3===end?start:i+3);i+=3}
    }
    start=end;d+="Z";
  }
  return d;
}

function pairSVG(row){
  const paths=row.parts.map((part,i)=>'<path id="part-'+(i+1)+'" d="'+pairPath(part)+'"/>').join("\n");
  return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000" fill="black">\n'+paths+'\n</svg>\n';
}

// LDL solve on one cyclic contour. Penalise changes of short segments
// and preserve horizontal and vertical alignments on shared segments.
function pairSmooth(x,moves,ends,strength){
  if(!strength)return moves.slice();
  const result=new Float64Array(x.length);
  let base=0;
  for(const end of ends){
    const m=end-base;
    for(let axis=0;axis<2;axis++){
      const a=new Float64Array(m*m),b=new Float64Array(m),groups=new Int32Array(m);
      for(let i=0;i<m;i++){
        groups[i]=i;a[i*m+i]=1;b[i]=moves[2*(base+i)+axis];
      }
      for(let i=0;i<m;i++){
        const j=(i+1)%m,u=2*(base+i),v=2*(base+j);
        const d=(x[u]-x[v])**2+(x[u+1]-x[v+1])**2,eq=x[u+axis]===x[v+axis];
        const w=2.3*strength/(1+d/25)+(eq?1e4:0);
        a[i*m+i]+=w;a[j*m+j]+=w;a[i*m+j]-=w;a[j*m+i]-=w;
        if(eq){
          const group=groups[j];
          for(let r=0;r<m;r++)if(groups[r]===group)groups[r]=groups[i];
        }
      }
      for(let i=0;i<m;i++){
        const p=i*m+i;
        for(let j=i+1;j<m;j++){
          const r=a[j*m+i]/a[p];
          if(!r)continue;
          b[j]-=r*b[i];
          for(let k=i+1;k<m;k++)a[j*m+k]-=r*a[i*m+k];
        }
      }
      const sums=new Float64Array(m),counts=new Int32Array(m);
      for(let i=m-1;i>=0;i--){
        for(let j=i+1;j<m;j++)b[i]-=a[i*m+j]*b[j];
        b[i]/=a[i*m+i];sums[groups[i]]+=b[i];counts[groups[i]]++;
      }
      for(let i=0;i<m;i++)result[2*(base+i)+axis]=sums[groups[i]]/counts[groups[i]];
    }
    base=end;
  }
  return result;
}
function pairMotion(part,parameters){
  const [scale,stiff,avoid]=parameters;
  const motion=part.delta.map((v,j)=>Math.min(6,Math.max(-6,v))*(1-avoid/(1+Math.exp(-2.1*(part.log[j]-.25)))));
  return pairSmooth(part.x,motion,part.ends,stiff).map(v=>v*scale);
}
function pairRound(x){
  const t=Math.floor(x);
  return x===t+.5&&t%2===0?t:Math.round(x);
}
function pairDefaults(){return {dx:0,dy:0,sx:100,sy:100,offsets:{}}}
function pairRow(cp,render,amount=100,edits=[]){
  const parts=render.parts.map((s,j)=>{
    const edit=edits[j]||pairDefaults();
    const {on,ends,step,center}=s;
    const coords=Array.from(s.x,(v,k)=>{
      const d=edit.offsets[k>>1]||[0,0],axis=k&1;
      const p=v+amount*.01*step[k];
      const q=center[axis]+(p-center[axis])*(axis?edit.sy:edit.sx)*.01;
      return pairRound(q*1000/128+(axis?edit.dy:edit.dx)+d[axis]);
    });
    return {coords,ends,on,hidden:[]};
  });
  return {cp,parts};
}

class PairEngine {
  static async open(){
    if(!globalThis.DecompressionStream||!globalThis.WebAssembly)throw Error("WebAssembly と圧縮の展開に対応するブラウザが必要です。");
    const payload=JSON.parse(document.getElementById("pair-data").textContent);
    const {params}=payload;
    const [bin,shapes,lookup]=await Promise.all([pairBytes(payload.wasm),pairBytes(params.blob),pairJSON(payload.register)]);
    const wasm=(await WebAssembly.instantiate(bin)).instance.exports;
    let offset=0;
    const weights=new Float32Array(shapes);
    function send(data){
      const ptr=wasm.buffer(data.length);
      new Float32Array(wasm.memory.buffer,ptr,data.length).set(data);
    }
    for(const [name,n,m] of params.fields){
      const length=(n||1)*m;
      const z=new Float32Array(name.length+length);
      for(let i=0;i<name.length;i++)z[i]=name.charCodeAt(i);
      z.set(weights.subarray(offset,offset+length),name.length);offset+=length;
      send(z);wasm.learn(name.length,n,m);
    }
    if(offset!==weights.length)throw Error("推定器の長さが一致しません。");
    const register=new Map(),reverse=new Map();
    for(const [char,op,a,b,split,japan,mask] of lookup){
      const row={char,op,a,b,split,japan,mask};
      register.set(char,row);
      const key=op+a+b;
      if(!reverse.has(key))reverse.set(key,[]);
      reverse.get(key).push(row);
    }
    const books={};
    await Promise.all(["mincho","gothic"].map(async name=>{
      const packet=payload.books[name];
      const [meta,binary]=await Promise.all([pairJSON(packet.meta),pairBytes(packet.shapes)]);
      const atlas=new Int16Array(binary),entries=new Map(),positions={};
      if(atlas.length!==3*meta.size)throw Error("部品の長さが一致しません。");
      for(const [op,j,key,g,count,chars,at,n,quality] of meta.items){
        const id=op+j+key;
        if(!positions[op+j])positions[op+j]=[];
        if(!entries.has(id)){entries.set(id,[]);positions[op+j].push(key)}
        entries.get(id).push({g,count,chars,at,n,quality,key,op,j});
      }
      books[name]={atlas,entries,positions,scale:meta.scale,stamp:meta.sha};
    }));
    const stamp={network:params.model,ids:payload.table,mincho:books.mincho.stamp,gothic:books.gothic.stamp};
    return new PairEngine({wasm,send,layers:params.layers,register,reverse,books,stamp,
      credits:payload.credits,mode:payload.mode,modes:payload.modes,template:payload.template});
  }
  constructor(params){Object.assign(this,params)}
  options(style,op,j,key){return this.books[style].entries.get(op+j+key)||[]}
  lookup(style,char){
    const row=this.register.get(char);
    return row&&row.mask&(style==="mincho"?2:1)?row:null;
  }
  draw(style,op,a,b,choice=[0,0],mode=this.mode,check=0){
    const book=this.books[style];
    const groups=[a,b].map((key,j)=>{
      const item=this.options(style,op,j,key)[choice[j]];
      if(!item)throw Error(["⿰","⿱"].includes(op)?
        "「"+key+"」は"+(op==="⿰"?["左","右"]:["上","下"])[j]+"に置ける部品の一覧にありません。":"左右か上下を選んでください。");
      return item;
    });
    const n=groups[0].n+groups[1].n;
    if(n>1024)throw Error("2部品の点の合計が1,024を超えます。");
    const start=performance.now(),input=new Float32Array(n*3);
    const parts=groups.map((source,j)=>{
      const {at,n}=source,base=j?groups[0].n:0;
      const x=new Float64Array(2*n),on=[],ends=[],lo=[Infinity,Infinity],hi=[-Infinity,-Infinity];
      for(let i=0;i<n;i++){
        const u=3*(at+i),v=3*(base+i);
        for(let k=0;k<2;k++){
          const t=book.atlas[u+k]/book.scale;
          x[2*i+k]=t;input[v+k]=t;lo[k]=Math.min(lo[k],t);hi[k]=Math.max(hi[k],t);
        }
        const flags=book.atlas[u+2];
        input[v+2]=flags;on.push(Boolean(flags&1));if(flags&2)ends.push(i+1);
      }
      return {source,x,on,ends,base,center:lo.map((v,i)=>(v+hi[i])/2)};
    });
    this.send(input);
    const ptr=this.wasm.infer(n,groups[0].n,groups[0].count,groups[1].count,+(op==="⿱"),+(style==="mincho"),this.layers,check);
    const result=new Float32Array(this.wasm.memory.buffer,ptr,n*[4,34,64,4*n][check]).slice();
    if(check)return result;
    if(!result.every(Number.isFinite))throw Error("推定された座標に異常があります。");
    for(const p of parts){
      const channel=(k,c)=>result[(p.base+(k>>1))*4+(k&1)+c];
      p.delta=p.x.map((_,k)=>channel(k,0));p.log=p.x.map((_,k)=>channel(k,2));
      p.step=pairMotion(p,this.modes[mode]);
    }
    return {style,op,a,b,choice,mode,parts,raw:result,ms:performance.now()-start};
  }
  font(style,rows){
    return formFont({dynamic:true,template:this.template,info:{style,values:rows}},rows);
  }
}
