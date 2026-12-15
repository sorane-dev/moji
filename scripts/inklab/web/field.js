// Small CPU-only implementation. The planner runs autoregressively,
// caching only the keys and values of earlier cells. The vector field is
// evaluated jointly on the full column, with no cuts at the cell seams.
async function createField(bundle,standard){
 'use strict';
 const {meta,data}=bundle;
 if(meta.schema!==1)throw new Error('異なる版のモデルです');
 const f32=n=>new Float32Array(n);
 async function expand(s){
    const binary=atob(s),a=new Uint8Array(binary.length);
    for(let i=0;i<a.length;i++)a[i]=binary.charCodeAt(i);
    return new Response(new Blob([a]).stream().pipeThrough(new DecompressionStream('deflate'))).arrayBuffer()
 }
 const fast=!standard&&await expand(bundle.wasm[1]);
 const fused=!!fast&&WebAssembly.validate(fast);
 const buf=fused?fast:await expand(bundle.wasm[0]);
 if(!WebAssembly.validate(buf))throw new Error('WebAssembly SIMD が使えるブラウザで開いてください');
 const wasm=(await WebAssembly.instantiate(buf)).instance.exports;
 const blob=await expand(bundle.params);
 if(self.crypto?.subtle){
    const digest=new Uint8Array(await crypto.subtle.digest('SHA-256',blob));
    if(Array.from(digest,c=>c.toString(16).padStart(2,'0')).join('')!==meta.sha)throw new Error('学習パラメーターの照合に失敗しました')
 }
 function temp(length){
    const ptr=wasm.buffer(length);
    return new Float32Array(wasm.memory.buffer,ptr,length);
 }
 const maps={p:{},b:{},e:{}};
 for(const [path,shape,encoding,offset] of meta.entries){
    const len=shape.reduce((a,b)=>a*b,1);
    const [n,d]=shape;
    let x;
    if(encoding==='int8'){
       const step=new Float32Array(blob,offset,n);
       const q=new Int8Array(blob,offset+4*n,len);
       x=f32(len);
       for(let i=0;i<n;i++)for(let j=i*d;j<(i+1)*d;j++)x[j]=q[j]*step[i]
    }else if(encoding==='ink'){
       const ink=new Uint8Array(blob,offset,len);x=f32(len);
       for(let i=0;i<len;i++)x[i]=ink[i]/255;
    }else if(encoding==='float')x=new Float32Array(blob,offset,len);
    else throw new Error(path);
    const k=path.slice(2);
    if(path[0]==='f'){
       const isLine=shape.length===2;
       const keep=k.startsWith('glimpse.norm.')||k==='time.freq';
       const key=keep?k:k.slice(0,k.lastIndexOf('.'));
       const a=temp(key.length+len);a.set(x,key.length);
       for(let i=0;i<key.length;i++)a[i]=key.charCodeAt(i);
       wasm.load(key.length,isLine?n:0,isLine?d:0);
    }else maps[path[0]][k]=x;
 }
 function windowOf(a,j,n){return a.subarray(n*j,n*(j+1))}
 function add(a,b,amount=1){
    if(a.length!==b.length)throw new Error('配列の長さが違います');
    for(let k=0;k<a.length;k++)a[k]+=amount*b[k];return a
 }
 function linear(key,x,db=maps.p){
    const w=db[key+'.weight'],bias=db[key+'.bias'];
    const h=x.length,n=w.length/h,y=f32(n);
    for(let i=0;i<n;i++){
       let t=bias?bias[i]:0;
       for(let j=0;j<h;j++)t+=w[i*h+j]*x[j];
       y[i]=t
    }
    return y
 }
 function act(x){for(let i=0;i<x.length;i++)x[i]/=1+Math.exp(-x[i]);return x}
 function norm(key,x){
    let s=0;for(const v of x)s+=v;s/=x.length;
    let d=0;for(const v of x)d+=(v-s)*(v-s);
    const gain=1/Math.sqrt(d/x.length+1e-5);
    const weight=maps.p[key+'.weight'],bias=maps.p[key+'.bias'];
    return x.map((v,k)=>(v-s)*gain*weight[k]+bias[k])
 }
 function probs(z){
    const peak=Math.max(...z);let sum=0;
    for(let i=0;i<z.length;i++){z[i]=Math.exp(z[i]-peak);sum+=z[i]}
    for(let i=0;i<z.length;i++)z[i]/=sum;
    return z
 }
 function causal(x,key,bank){
    const current=linear(key+'.qkv',norm(key+'.norm',x));
    bank.push(current);
    const out=f32(96);
    for(let i=0;i<96;i+=24){
       const weights=f32(bank.length);
       for(let u=0;u<bank.length;u++){
          let dot=0;for(let j=i;j<i+24;j++)dot+=current[j]*bank[u][96+j];
          weights[u]=dot/Math.sqrt(24)
       }
       probs(weights);
       for(let j=i;j<i+24;j++){
          let t=0;for(let u=0;u<bank.length;u++)t+=weights[u]*bank[u][192+j];out[j]=t
       }
    }
    add(x,linear(key+'.project',out));
    const gate=act(linear(key+'.ff.1',norm(key+'.ff.0',x)));
    return add(x,linear(key+'.ff.4',gate))
 }
 const code=i=>windowOf(maps.p['code.weight'],i,96);
 const word=i=>windowOf(maps.p['book.weight'],i,96);
 const tag=(j,t)=>windowOf(maps.p['decision.'+j+'.weight'],t+1,96);
 const face=(i,t)=>windowOf(maps.p.faces,i*48+t,12);
 const pitch=t=>linear('coverage',t);
 const base=new Map(Array.from(data.chars,(c,i)=>[c,i+1]));
 const forms=new Map(data.forms.map((o,i)=>[o.char,{...o,v:i+1}]));
 const pad=base.size;
 function identify(spec){
    const text=Array.from(spec.text);
    if(text.length<2||text.length>12)throw new Error('2〜12字の列を指定してください');
    const ids=[],readings=[];
    text.forEach(c=>{
       const f=forms.get(c),root=base.get(f?.sound||c);
       if(!root)throw new Error('まだ描けない字です　'+c);
       if(f&&!f.slots)throw new Error('列の例がない字です　'+c);
       readings.push(root);ids.push(f?pad+f.v:root)
    });
    return {ids,readings}
 }
 function layout(ids,book,options,temp,links,uniforms,trace=null){
    const banks=[[],[]],out=[];
    let prior=f32(96);
    for(let pos=0;pos<ids.length;pos++){
       const id=ids[pos],z=code(id);
       let x=add(f32(96),z,.55);
       if(pos+1<ids.length)add(x,linear('next',code(ids[pos+1])),.44);
       add(x,word(book),.61);add(x,prior);
       for(let j=0;j<2;j++)x=causal(x,'transform.'+j,banks[j]);
       x=norm('transform.2',x);
       const table=windowOf(maps.p.priors,id,77);
       const wanted=[];
       let cursor=0;
       for(let j=0;j<4;j++){
          const key='condition.'+j;
          const score=linear(key+'.3',act(linear(key+'.1',norm(key+'.0',x))));
          const q=f32(meta.factors[j]);
          const weights=j===1?linear('letter_style.1',norm('letter_style.0',x)):null;
          for(let r=0;r<q.length;r++){
             let t=score[r];
             if(j===1){
                const v=face(id,r);let a=0;for(let k=0;k<12;k++)a+=v[k]*weights[k];
                t=.12*t+a/Math.sqrt(12)+maps.b.bias[id*48+r]*options.clarity;
             }
             q[r]=(table[cursor+r]+t)/Math.max(.1,temp*options.temp);
          }
          cursor+=q.length;probs(q);
          if(trace)trace.push(...q);
          const boundary=uniforms[4*pos+j];
          let delta=q[0],v=0;
          while(delta<boundary&&v<q.length-1){delta+=q[++v]}
          if(j===0){
             if(pos===ids.length-1)v=-1;
             else if(links[pos]>=0)v=links[pos]
          }
          if(j===1&&!maps.b.index[id*48+v])throw new Error('指定の配置がありません');
          if(j<3)add(x,tag(j,v),.56);
          if(j===1)add(x,pitch(face(id,v)),.59);
          wanted.push(v)
       }
       out.push(wanted);
       if(pos+1<ids.length){
          const state=add(z.slice(),pitch(face(id,wanted[1])),.55);
          for(let j=0;j<4;j++)add(state,tag(j,wanted[j]),.45);
          prior=linear('history.1',norm('history.0',state))
       }
    }
    return out
 }
 function styles(n,ids,parents,tags,book,amount,height,options,off){
    const e=maps.e;
    const row=(k,i)=>windowOf(e[k+'.weight'],i,256);
    const charts=f32(n*256),words=f32(n*256);
    for(let i=0;i<n;i++){
       const u=row('code.base',off?0:parents[i]).slice();
       if(!off){
          const key=ids[i],slot=tags[i][1];
          if(key>pad)add(u,row('code.delta',key-pad),options.force);
          const l=i?tags[i-1][0]+1:0,r=tags[i][0]+1;
          const gain=1/Math.sqrt(Math.max(+(l>0)+ +(r>0),1));
          add(u,row('link',l),gain);add(u,row('link',r),gain);
          add(u,row('neighbor',l));add(u,row('neighbor',r),-1);
          const side=Float32Array.of(.28*(tags[i][2]-8)+height,.39*(tags[i][3]-5)+amount,1,1);
          add(u,linear('pitch.2',act(linear('pitch.0',side,e)),e),.49);
          const which=maps.b.index[key*48+slot]-1;
          if(which<0)throw new Error('指定の配置がありません');
          if(options.chart)charts.set(windowOf(maps.b.chart,which,256),i*256)
       }
       const token=windowOf(words,i,256);
       add(token,u,.6);add(token,row('book',off?0:book),.23);
    }
    const cell=temp(2*n*256);cell.set(words);cell.set(charts,n*256);
    wasm.condition(+off);
    return {charts,words}
 }
 function velocity(state,t,off){
    temp(state.length).set(state);
    const pos=wasm.velocity(+off,t);
    return new Float32Array(wasm.memory.buffer,pos,state.length).slice()
 }

 const clip=x=>Math.max(0,Math.min(1,x));
 const transition=x=>.5-.5*Math.cos(Math.PI*clip(x));
 function project(velocity,state,t,chart,options){
    const n=state.length/4096;
    const {pull,gate}=options;
    if(!pull)return velocity;
    let weight=1,guard=0;
    if(gate){
       const [start,end,gain,onset,avoid]=gate;
       weight=gain*(1-transition((t-start)/(end-start)));
       if(onset)weight*=transition(t/onset);
       if(avoid)guard=avoid*Math.min(1,2*t);
    }
    if(weight===0)return velocity;
    const s=Math.sin(t*Math.PI/2),c=Math.cos(t*Math.PI/2);
    const low=f32(chart.length),raw=f32(state.length);
    for(let i=0;i<state.length;i++){
       const clean=s*state[i]+c*velocity[i];
       raw[i]=clip(.351*clean+.16);low[(i>>8)*16+((i&63)>>2)]+=clean/16;
    }
    for(let j=0;j<low.length;j++)low[j]=(chart[j]-.16)/.351-low[j];
    const factor=pull*weight*c/(.075+c*c);
    for(let y=0;y<64*n;y++){
       const loc=y+.5,interior=loc>48&&loc<64*n-48;
       const shift=interior?transition(Math.abs((loc+32)%64-32)/16):1;
       const v=Math.max(0,Math.min(n*16-1,loc*.25-.5));
       const b=Math.floor(v),e=Math.min(b+1,16*n-1),f=v-b;
       for(let x=0;x<64;x++){
          const h=Math.max(0,Math.min(15,(x+.5)*.25-.5));
          const a=Math.floor(h),d=Math.min(a+1,15),theta=h-a;
          let q=(1-f)*((1-theta)*low[b*16+a]+theta*low[b*16+d])+f*((1-theta)*low[e*16+a]+theta*low[e*16+d]);
          if(guard&&q>0){
             let peak=0;
             for(let j=Math.max(0,y-2);j<=Math.min(y+2,n*64-1);j++){
                for(let k=Math.max(0,x-2);k<=Math.min(x+2,63);k++)peak=Math.max(peak,raw[j*64+k]);
             }
             q*=1-guard*(1-peak);
          }
          velocity[y*64+x]+=q*factor*shift;
       }
    }
    return velocity
 }
 function prepare(spec,uniforms,paired=null,trace=null){
    const {ids,readings}=identify(spec),options=meta.hooks[spec.method];
    const book=spec.book?meta.numbers[spec.book]:0;
    if(!options||book==null)throw new Error('モデルまたは書誌が異なります');
    const n=ids.length;
    if(uniforms.length!==n*4||spec.links.length!==n-1)throw new Error('字数と指定数を確認してください');
    const tags=layout(ids,book,options,spec.temp,spec.links,uniforms,trace);
    if(paired){
       if(paired.tags.length!==n||readings.some((r,k)=>r!==paired.readings[k]))throw new Error('読みが違う字の比較です');
       for(let i=0;i<n;i++){
          const slot=tags[i][1];tags[i]=paired.tags[i].slice();
          if(ids[i]!==paired.ids[i])tags[i][1]=slot;
       }
    }
    const args=[n,ids,readings,tags,book,spec.amount,spec.height,options];
    const {charts,words}=styles(...args,false);
    const blank=styles(...args,true);
    const pitch=tags.map(t=>meta.pitch[t[2]]*Math.exp(spec.height*.108/.28));
    return {ids,readings,tags,pitch,words,charts,blank:blank.words,options}
 }
 function guided(x,t,plan,guide){
    const v=velocity(x,t,0);
    if(guide!==1){
       const u=velocity(x,t,1);
       for(let p=0;p<v.length;p++)v[p]=u[p]+guide*(v[p]-u[p]);
    }
    return project(v,x,t,plan.charts,plan.options)
 }
 function denoise(plan,noise,steps,guide,progress=null){
    if(!Number.isInteger(steps)||steps<1||steps>40||!(guide>=0&&guide<=3.5))throw new Error('生成の範囲外です');
    const x=noise.slice();
    const dt=Math.PI/(2*steps);
    for(let i=0;i<steps;i++){
       const v=guided(x,i/steps,plan,guide);
       if(i+1<steps){
          const mid=add(x.slice(),v,dt*.5);
          add(x,guided(mid,(i+.5)/steps,plan,guide),dt);
       }else{
          const u=Math.sin(i*dt),c=Math.cos(i*dt);
          for(let j=0;j<x.length;j++)x[j]=clip((u*x[j]+c*v[j])*.351+.16);
       }
       if(progress)progress(i+1,steps)
    }
    return x
 }
 // The browser and Python verifier use the same draws. Seeds on the
 // desktop CLI use torch and NumPy generators and are not interchangeable.
 function draws(seed,len){
    if(!Number.isSafeInteger(seed)||seed<0||seed>0xffffffff||len<2||len>12)throw new Error('乱数の種か字数を確認してください');
    let v=seed>>>0;
    function u(){
       v=(v+0x9e3779b9)>>>0;
       let z=Math.imul(v^(v>>>16),0x21f0aaad);
       z=Math.imul(z^(z>>>15),0x735a2d97);
       return (((z^(z>>>15))>>>0)+.5)/4294967296;
    }
    const uniforms=Array.from({length:len*4},u),noise=f32(4096*len);
    for(let i=0;i<noise.length;i+=2){
       const r=Math.sqrt(-2*Math.log(u())),theta=2*Math.PI*u();
       noise[i]=r*Math.cos(theta);noise[i+1]=r*Math.sin(theta)
    }
    return {uniforms,noise}
 }
 function draw(spec,paired=null,progress=null){
    const {uniforms,noise}=draws(spec.seed,Array.from(spec.text).length);
    const plan=prepare(spec,uniforms,paired);
    const ink=denoise(plan,noise,spec.steps,spec.guide,progress);
    const {ids,readings,tags,pitch,charts}=plan;
    return {ids,readings,tags,pitch,charts,ink}
 }
 return {draws,draw,prepare,denoise,velocity,guided,identify,fused};
}
