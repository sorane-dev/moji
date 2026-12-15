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
  // Exact inference on a chain of occurrences, separated by line breaks.
  function repeated(doc,seq,draws){
    const mode=doc.examples?'supported':'unseen';
    const cfg=data.chains?.[mode];
    if(!cfg)throw Error('同音仮名の係数がありません');
    const groups=new Map(),out=Array.from(doc.result),links=[];
    const rows=[];let page=0;
    for(const c of doc.transcript){rows.push(page);if(c==='\n')page++}
    for(const v of doc.positions){
      if(v.candidates.length===1)continue;
      const key=rows[v.index-1]+'_'+v.sound;
      if(!groups.has(key))groups.set(key,[]);
      groups.get(key).push(v)
    }
    for(const list of groups.values()){
      const n=list.length;if(n<2)continue;
      const p=list.map(f=>normalize(f.candidates.map(t=>t.probability)));
      const x=list.map((f,i)=>f.locked?f.candidates.map(v=>+(v.char===f.char)):p[i]);
      const inner=(a,b)=>a.reduce((z,w,j)=>z+w*b[j],0);
      const effects=[];
      for(let i=1;i<n;i++){
        const a=p[i-1],b=p[i],d=list[i].index-list[i-1].index;
        const bins=[1,2,3,5,8,12,1000000],z=bins.findIndex(k=>k>=d);
        const f=bins.map((_,j)=>+(z===j));
        const t=[2*(inner(a,b)-.6),2-Math.max(...a)-Math.max(...b)-.5,2*(a.reduce((s,r,k)=>s+Math.abs(r-b[k]),0)-.22)];
        let feature=f;
        if(cfg.kind==='flexible')feature=f.concat(t.map(r=>d<=2?r:0),t.map(r=>d>2?r:0));
        if(cfg.kind==='flex')feature=f.slice(0,3).concat(t.map(r=>d<=2?r:0));
        if(['independent','near','discourage'].includes(cfg.kind))feature=f.slice(0,2);
        if(feature.length!==cfg.coef.length)throw Error('同音仮名の係数を確認してください');
        effects.push(Math.max(-12,Math.min(12,inner(feature,cfg.coef))));
      }
      const update=(r,a,w)=>normalize(r.map((v,j)=>v*(1+Math.expm1(w)*a[j])));
      const f=[x[0]],g=[];g[n-1]=x[n-1];
      for(let i=1;i<n;i++)f.push(update(x[i],f[i-1],effects[i-1]));
      for(let i=n-2;i>=0;i--)g[i]=update(x[i],g[i+1],effects[i]);
      const q=f.map((r,i)=>i===n-1?r:update(r,g[i+1],effects[i]));
      const argmax=v=>v.indexOf(Math.max(...v));
      const path=[];
      if(draws){
        for(let i=n-1;i>=0;i--){
          const r=normalize(f[i].map((v,j)=>v*(j===path[i+1]?Math.exp(effects[i]):1)));
          let amount=draws[list[i].index-1];path[i]=r.length-1;
          for(let j=0;j<r.length;j++){amount-=r[j];if(amount<0){path[i]=j;break}}
        }
      }else if(seq==='joint'){
        let best=x[0].map(Math.log);const back=[];
        for(let i=1;i<n;i++){
          back[i]=[];
          best=x[i].map((v,j)=>{
            const score=best.map((s,k)=>s+(k===j?effects[i-1]:0));
            const loc=argmax(score);back[i].push(loc);return Math.log(v)+score[loc];
          })
        }
        path[n-1]=argmax(best);
        for(let i=n-1;i>0;i--)path[i-1]=back[i][path[i]];
      }else q.forEach(v=>path.push(argmax(v)));
      for(let i=0;i<n;i++){
        const pos=list[i];
        if(i>0){
          const mass=inner(f[i-1],g[i]),w=effects[i-1];
          links.push({left:list[i-1].index,right:pos.index,gap:pos.index-list[i-1].index,
            sound:pos.sound,coefficient:w,base_same:inner(p[i-1],p[i]),same:Math.exp(w)*mass/(1+Math.expm1(w)*mass)})
        }
        pos.independent=pos.best;
        pos.candidates.forEach((v,k)=>{
          v.single=v.probability;v.probability=q[i][k];v.rank=1+q[i].filter(p=>p>v.probability).length;
        });
        pos.best=pos.candidates[argmax(q[i])].char;
        pos.char=pos.candidates[path[i]].char;out[pos.index-1]=pos.char;
      }
    }
    return {...doc,result:out.join(''),sequence:draws?'sample':seq,links,chain:cfg}
  }
  function choose(text,book="",examples="",strength=1,fixed={},draws=null,sequence="independent"){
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
    const doc={text,transcript:src.join(""),result:out.join(""),positions,examples:n,reference:book,strength};
    return sequence==='independent'?doc:repeated(doc,sequence,draws)
  }
  return {choose,form,byChar,bySound}
}
