// Deployment interface. Only the supplied reference bitmaps enter observe().
// A target can be present as a reference for another task, but is never
// used as an observation for its own prediction.
function rReader(kit,desk,net,mean,sd,codes){
  const {q,r,stats,marks,gain,gate,scale}=kit;
  const dims=stats.length,N=r.length,base=q.length*N*dims;
  const rid=new Map(r.map((j,k)=>[j,k])),qid=new Map(q.map((j,k)=>[j,k]));
  if(codes.length!==3*base||mean.length!==marks.length*dims||sd.length!==mean.length)
    throw Error("画の対応表が読み込めません。");
  const pointer=desk.values(net.length);
  if(!pointer)throw Error("画の読取器の容量を超えました。");
  new Float32Array(desk.memory.buffer,pointer,net.length).set(net);
  if(!desk.install())throw Error("画の読取器を初期化できません。");
  const classBy=new Map();
  marks.forEach(([c,axis],i)=>{
    if(!classBy.has(c))classBy.set(c,[[],[]]);
    classBy.get(c)[axis].push(i);
  });
  const clamp=(x,a,b)=>Math.min(b,Math.max(a,x));
  const vector=(n,fn)=>Array.from({length:n},(_,j)=>fn(j));
  const lookup=(a,id)=>a.subarray(id*dims,id*dims+dims);
  function summary(row){
    const v=Math.max(.3,row[12]);
    return [row[8],row[9],row[10],row[11],row[1]+.5*row[2],row[2],
      Math.log(v),row[13]/v,row[14]/v,row[15]/v];
  }
  const straight=a=>Math.abs(a[0])<.011 && Math.abs(a[1])<.012 &&
    Math.abs(a[2])<.012 && Math.hypot(a[7],a[8])<.14;

  function draw(ink){
    if(!(ink instanceof Uint8Array)||ink.length!==16384)throw Error("印面は128角です。");
    const ptr=desk.page();
    new Uint8Array(desk.memory.buffer,ptr,16384).set(ink);
    const n=desk.develop(3);
    if(n<0||n>1812||n%151)throw Error("画の候補を読み取れません。");
    if(!n)return [];
    const a=new Float64Array(desk.memory.buffer,desk.traces(),n).slice();
    return vector(n/151,i=>a.subarray(151*i+1,151*(i+1)));
  }

  function match(templates,rows,output){
    // At most six observations per axis. Dynamic programming enumerates
    // which ones are occupied; no observation can supply two roles.
    const k=rows.length;
    if(!k||!templates.length)return;
    const width=1<<k,g=gate*gate;
    const cost=templates.map(id=>rows.map(row=>{
      const p=[row[1]+.5*row[2],row[11],row[2],row[8],row[9]];
      return p.reduce((v,a,j)=>v+((a-marks[id][2][j])/scale[j])**2,0);
    }));
    let best=new Float64Array(width).fill(Infinity);
    best[0]=0;
    const save=[];
    for(let j=0;j<templates.length;j++){
      const next=best.map(x=>x+g);
      const back=new Int8Array(width).fill(-1);
      for(let s=0;s<width;s++){
        if(!Number.isFinite(best[s]))continue;
        for(let b=0;b<k;b++){
          if((s>>b)&1)continue;
          const id=s|(1<<b),v=best[s]+cost[j][b];
          if(v<next[id]){next[id]=v;back[id]=b}
        }
      }
      best=next;save.push(back);
    }
    let s=best.indexOf(Math.min(...best));
    for(let j=templates.length-1;j>=0;j--){
      const i=save[j][s];
      if(i>=0){
        const id=templates[j],row=rows[i],traits=summary(row),center=lookup(mean,id),deviation=lookup(sd,id);
        output.push({id,row,traits,c:marks[id][0],axis:marks[id][1],flat:straight(traits),
          z:traits.map((v,t)=>clamp((v-center[t])/deviation[t],-3.2,3.2))});
        s^=1<<i;
      }
    }
  }

  function observe(c,ink){
    const table=classBy.get(c);
    if(!table)return [];
    const candidates=draw(ink),found=[];
    for(let axis=0;axis<2;axis++)match(table[axis],candidates.filter(p=>p[0]===axis),found);
    found.sort((a,b)=>a.id-b.id);
    return found;
  }
  function caps(ink,mark){
    const {traits,axis}=mark;
    if(!mark.flat)return [];
    const [, , , level,x,span,log]=traits,h=Math.exp(log);
    if(span<4*h)return [];
    const seq=vector(128,j=>j);
    const rows=seq.filter(j=>Math.abs(j+.5-level)<h*.47);
    if(rows.length<4)return [];
    const scores=[];
    for(const side of [-1,1]){
      const tip=x+side*span*.5;
      const slots=seq.filter(j=>Math.abs(j+.5-tip)<.76*h+1.5);
      if(slots.length<6)continue;
      if(side<0)slots.reverse();
      const mass=[];
      for(const row of rows){
        const a=slots.map(u=>ink[axis?u*128+row:row*128+u]/255);
        if(a[0]<.7||a.at(-1)>.2||a.some((v,j)=>j>0 && v>a[j-1]+.08))break;
        mass.push(sumOf(a));
      }
      if(mass.length!==rows.length)continue;
      const center=sumOf(mass)/mass.length;
      scores.push(Math.sqrt(sumOf(mass.map(t=>(t-center)**2))/mass.length)/h);
    }
    return scores;
  }
  function plan(samples){
    const all=[],obs=new Map();
    for(const [c,image] of Object.entries(samples)){
      for(const m of observe(c,image)){
        if(!rid.has(m.id))continue;
        m.caps=caps(image,m);
        m.i=rid.get(m.id);
        all.push(m);obs.set(m.id,m);
      }
    }
    all.sort((a,b)=>a.id-b.id);
    return {all,obs,samples};
  }

  function predict(hand,c,drawing){
    const pool=hand.all.filter(m=>m.c!==c);
    if(!pool.length)return [];
    const ends=pool.flatMap(m=>m.caps);
    const square=ends.filter(x=>x<.023).length/(1+ends.length);
    const results=[];
    for(const m of drawing){
      if(!qid.has(m.id))continue;
      const {id,traits:old,row,axis}=m;
      const table=marks[id];
      const center=lookup(mean,id),variation=lookup(sd,id);
      const top=[],guess=[];
      let vote=0;
      for(let t=0;t<dims;t++){
        const offset=(qid.get(id)*dims+t)*N;
        const scores=pool.map(x=>-codes[offset+x.i]/gain[0]);
        const weights=softmax(scores);
        let z=0;
        const effect=[];
        for(let i=0;i<pool.length;i++){
          const p=pool[i],j=offset+p.i;
          const k=(codes[base+j]-128)/gain[1],b=(codes[2*base+j]-128)/gain[2];
          const value=k*p.z[t]+b;
          z+=value*weights[i];
          if(t<2&&p.flat)vote+=.5*weights[i];
          effect.push({ref:p,weight:weights[i],value:value*variation[t]+center[t]});
        }
        effect.sort((a,b)=>b.weight-a.weight);
        top.push(effect.slice(0,4));
        guess.push(center[t]+variation[t]*clamp(z,-3.6,3.6));
      }
      const size=table[2][2],span=old[5];
      let trust=clamp((table[3]-12)/24,.18,1);
      trust*=clamp((Math.min(size,span)-14)/29,.23,1);
      trust*=clamp((row[7]-.26)/.5,.34,1)*clamp((row[4]-.58)/.3,.3,1);
      let cost=0;
      [.18,.105,.12,6,8,.25*size,.42].forEach((v,t)=>{
        cost+=((guess[t]-old[t])/Math.max(variation[t],v))**2;
      });
      trust*=clamp(1.37-.36*Math.sqrt(cost/7),.12,1);
      const flat=Math.abs(guess[0])<.055&&Math.abs(guess[1])<.035&&vote>=.58&&trust>.48&&
        Math.abs(old[0])<.18&&Math.abs(old[1])<.16&&span>=32;
      const desired=guess.slice();
      if(flat){desired.fill(0,0,3);desired.fill(0,7)}
      results.push({axis,id,old,guess,desired,row,flat,trust,square,vote,top});
    }
    return results;
  }
  return {plan,observe,predict,mean,sd,lookup};
}
