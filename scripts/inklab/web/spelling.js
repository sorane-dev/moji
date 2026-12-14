/* Scalar inference for the four-head contextual model in spelling_net.py.
   Parameters are little-endian float32. Matrices follow torch.nn.Linear's
   row-major (out,in) convention. Accumulation in JS is float64. */
function makeRules(data) {
  const width=48;
  const fromBase64 = s => {
    const bytes = Uint8Array.from(atob(s), c=>c.charCodeAt(0));
    if(new Uint8Array(new Uint32Array([1]).buffer)[0]===1)return new Float32Array(bytes.buffer);
    const v=new DataView(bytes.buffer);
    return Float32Array.from({length:bytes.length/4},(_,i)=>v.getFloat32(4*i,true));
  };
  const lookup=new Map(data.tokens.map((c,i)=>[c,i+1]));
  const nets=data.weights.map(w=>Object.fromEntries(Object.keys(w).map(k=>[k,fromBase64(w[k])])));
  const byChar=new Map(data.forms.map((f,i)=>[f.char,i+1]));
  const form=v=>data.forms[v-1];
  const bySound=new Map(data.choices.slice(1).map((row,i)=>[form(row[0]).sound,i+1]));
  const normalize=arr=>{const sum=arr.reduce((a,b)=>a+b,0);return arr.map(r=>r/sum)};
  const softmax=arr=>{const max=Math.max(...arr);return normalize(arr.map(t=>Math.exp(t-max)))};
  const generic=Array.from({length:data.forms.length+1},(_,i)=>Object.values(data.books).reduce((t,r)=>t+r[i],0));
  const script=cp=>cp===0?0:cp===1?5:cp>=0x3400&&cp<=0x9fff||cp>=0x20000&&cp<=0x323af?3:cp>=0x3041&&cp<=0x3096?1:cp>=0x30a1&&cp<=0x30fa?2:cp>=0x3000&&cp<=0x303f?4:6;
  const row=(table,r)=>table.subarray(r*width,(r+1)*width);
  const dot=(a,b,j=0,n=a.length)=>{let z=0;for(let i=j;i<j+n;i++)z+=a[i]*b[i];return z};
  const linear=(net,id,x)=>{
    const w=net[id+".weight"], b=net[id+".bias"], y=new Float64Array(w.length/x.length);
    let z=0;
    for(let i=0;i<y.length;i++){
      let t=b?b[i]:0;
      for(let j=0;j<x.length;j++)t+=w[z++]*x[j];
      y[i]=t;
    }
    return y;
  };
  const norm=(net,id,x)=>{
    const g=net[id+".weight"], b=net[id+".bias"];
    const mu=x.reduce((s,v)=>s+v,0)/x.length;
    let sig=0;
    for(const v of x)sig+=(v-mu)**2;
    const r=1/Math.sqrt(sig/x.length+1e-5);
    return x.map((v,i)=>(v-mu)*r*g[i]+b[i]);
  };
  function feed(net,id,x){
    const a=linear(net,id+".1",norm(net,id+".0",x));
    return linear(net,id+".4",a.map(f=>f/(1+Math.exp(-f))))
  }
  function predict(net,window,label,variants){
    const target=row(net["target.weight"],label);
    const query=linear(net,"q",target);
    const states=window.map((cp,j)=>{
      const raw=row(net["word.weight"],lookup.get(cp)||0), k=row(net["script_embedding.weight"],script(cp)),pos=row(net.where,j);
      const f=new Float64Array(width);
      for(let i=0;i<f.length;i++)f[i]=raw[i]+.65*k[i]+pos[i];
      const z=feed(net,"context",f.map((v,i)=>v+.45*target[i]));
      return f.map((v,i)=>v+z[i])
    });
    const keys=states.map(h=>linear(net,"k",h)), values=states.map(h=>linear(net,"v",h));
    const pooled=new Float64Array(width);
    for(let start=0;start<width;start+=12){
      const alpha=softmax(keys.map(k=>dot(query,k,start,12)/Math.sqrt(12)));
      for(let i=start;i<start+12;i++)for(let j=0;j<9;j++)pooled[i]+=alpha[j]*values[j][i]
    }
    const input=new Float64Array(4*width);
    [target,states[3],states[5],pooled].forEach((v,i)=>input.set(v,width*i));
    const code=linear(net,"out",norm(net,"merge.5",feed(net,"merge",input)));
    return variants.map(v=>dot(code,row(net["form.weight"],v))/Math.sqrt(width))
  }
  function counts(book,examples){
    if(book && examples)throw new Error("手本を一つだけ指定してください");
    if(book && !Object.hasOwn(data.books,book))throw new Error("本の指定を確認してください");
    const histogram=book?[...data.books[book]]:new Array(generic.length).fill(0);
    for(const c of examples)if(byChar.has(c))histogram[byChar.get(c)]++;
    if(examples && !histogram.some(Boolean))throw new Error("手本に対象のかながありません");
    return histogram
  }
  function choose(text,book="",examples="",strength=1,fixed={},draws=null){
    const tokens=Array.from(text);
    if(tokens.length>512)throw new Error("本文は512字以内です");
    if(!(strength>=0&&strength<=2))throw new Error("文脈の強さを確認してください");
    const src=tokens.map(c=>form(byChar.get(c))?.sound||c);
    const positions=[],out=tokens.slice(),h=counts(book,examples),n=h.reduce((a,b)=>a+b,0);
    const conf=data.settings, scale=conf.base.scale;
    const alpha=conf.calibration[n?"supported":"unseen"].ensemble.scale;
    let origin=0;
    for(const block of src.join("").split("\n")){
      const cp=Array.from(block,c=>c.codePointAt(0));
      for(let j=0;j<cp.length;j++){
        const k=origin+j,index=k+1,sound=src[k],label=bySound.get(sound);
        if(!label)continue;
        const ids=data.choices[label].filter(Boolean);
        const w=Array.from({length:9},(_,a)=>cp[j+a-4]??0);
        const pooled=normalize(ids.map(v=>generic[v]+.5));
        const local=normalize(ids.map((v,i)=>h[v]+scale*pooled[i]));
        const delta=ids.map(()=>0);
        if(ids.length>1){
          for(const net of nets)predict(net,w,label,ids).forEach((v,i)=>delta[i]+=v/nets.length);
        }
        const q=softmax(delta.map((z,i)=>Math.log(Math.max(1e-12,local[i]))+strength*alpha*z));
        const candidates=ids.map((id,i)=>{
          const f=form(id);
          return {...f,variant:id,rank:1+q.filter(p=>p>q[i]).length,count:h[id],probability:q[i],pooled:pooled[i],book:local[i],delta:delta[i],code:"U+"+f.scalar.toString(16).padStart(4,"0").toUpperCase()}
        });
        const best=candidates[q.indexOf(Math.max(...q))].char;
        const lock=fixed[index]||(tokens[k]!==sound?tokens[k]:"");
        if(lock&&form(byChar.get(lock))?.sound!==sound)throw new Error(index+"文字目の指定と読みが違います");
        let selected=lock||best;
        if(!lock&&draws){
          let r=draws[k];
          for(const f of candidates){r-=f.probability;if(r<0){selected=f.char;break}}
        }
        positions.push({index,sound,char:selected,best,locked:!!lock,candidates});out[k]=selected;
      }
      origin+=cp.length+1
    }
    return {text,transcript:src.join(""),result:out.join(""),positions,examples:n,reference:book,strength}
  }
  return {choose,form,byChar,bySound}
}
