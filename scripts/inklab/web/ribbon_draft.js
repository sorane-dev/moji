function rDesign(){
  return {on:true,axis:1,brush:1,layout:1,straight:true,release:true,changes:{}};
}
function rCheck(cfg,kit){
  if(!cfg)return;
  for(const k of ["on","straight","release"])requireData(typeof cfg[k]==="boolean");
  for(const k of ["axis","brush","layout"])requireData(bounded(cfg[k],1.5)&&cfg[k]>=0);
  for(const [key,obj] of entries(cfg.changes,1000)){
    const [c,k]=key.split(".");
    requireData(c.length===1&&Number.isInteger(+k)&&+k>=0&&key===c+"."+Number(k)&&packed.kana.includes(c)&&packed.forms[c][Number(k)]);
    for(const [id,a] of entries(obj,20)){
      requireData(String(Number(id))===id&&kit.marks[id]?.[0]===c&&arrayIs(a,5,1.5));
      requireData([0,1].includes(a[0])&&Math.abs(a[1])<=1&&Math.abs(a[2])<=1&&Math.abs(a[3])<=1&&Math.abs(a[4])<=1);
    }
  }
}
function rNative(kit,w,press){
  function invoke(fn,r,x,extra,params){
    const n=r.length+x.length+sumOf(extra.map(x=>x.length));
    const buf=w.request(n);
    if(!buf)throw Error("画の数が多すぎます。");
    const a=new Float64Array(w.memory.buffer,buf,n);
    const parts=fn==="draw"?[extra[0],r,x,...extra.slice(1)]:[r,x,...extra];
    let i=0;for(const item of parts){a.set(item,i);i+=item.length}
    const ptr=w[fn](r.length,...params);
    if(!ptr)return null;
    const value=new Float64Array(w.memory.buffer,ptr,x.length).slice();
    return value.every(v=>Number.isFinite(v)&&Math.abs(v)<250)?value:null;
  }
  function valid(row,x){
    const {r,b}=row;
    const ptr=press.proofs(r.length+x.length);
    if(!ptr)return false;
    const f=new Float64Array(press.memory.buffer,ptr,r.length+x.length);
    f.set(r);f.set(x,r.length);
    const result=press.crossings(r.length);
    if(!result||new Float64Array(press.memory.buffer,result,1)[0])return false;
    return !!studio.ops.press(x,r,b)[0];
  }
  function write(row,marks,tip,config){
    const {axis,brush,layout,straight,release,changes}=config;
    const options=changes[row.c+"."+row.k]||{};
    const opt=kit.opt.slice();
    opt[0]*=axis;opt[1]*=axis;
    opt[2]*=layout;opt[3]*=layout;
    opt[4]*=brush;opt[5]*=brush;
    if(!straight||axis===0)opt[6]=0;
    const records=[];
    const retained=new Set();
    for(const m of marks){
      const adj=options[m.id]||[1,0,0,0,0];
      if(!adj[0])continue;
      const flat=straight&&m.flat&&axis>0&&!adj[1]&&!adj[2];
      const wanted=(flat?m.desired:m.guess).slice();
      wanted[0]+=adj[1]*.14;
      wanted[1]+=adj[2]*.1;
      wanted[6]+=adj[3]*.28;
      wanted[3]+=adj[4]*6;
      records.push([m.axis,m.trust,+flat,m.square,...m.old,...wanted]);
      retained.add(m.id);
    }
    const status={level:0,changed:false,cut:false,warning:false};
    if(!config.on||!records.length)return {row,status};
    const candidate=invoke("draw",row.r,row.x,[opt,...records],[records.length]);
    if(!candidate)return {row,status:{...status,warning:true}};
    let x;
    for(let k=0;k<4;k++){
      const power=.55**k;
      const value=k?candidate.map((v,t)=>row.x[t]+power*(v-row.x[t])):candidate;
      if(valid(row,value)){x=value;status.level=power;break}
    }
    if(!x)return {row,status:{...status,warning:true}};
    if(tip&&release&&retained.has(tip.stem)&&retained.has(tip.turn)){
      // If the diagonal was explicitly changed, leave that decision intact.
      const free=[tip.stem,tip.turn].every(j=>!options[j]?.slice(1).some(Boolean));
      if(free){
        const t=straight&&axis>0?tip.tip:tip.tip.slice(0,9);
        const alt=invoke("shorten",row.r,x,[t],[]);
        if(alt&&valid(row,alt)){x=alt;status.cut=true}
      }
    }
    status.changed=x.some((v,j)=>Math.abs(v-row.x[j])>1e-8);
    return {row:{...row,x},status};
  }
  return {write,valid};
}

async function rEngine(kit){
  const load=tag=>unpack64(kit[tag]).then(v=>WebAssembly.instantiate(v)).then(a=>a.instance.exports);
  const [desk,warp,guard,net,mean,sd,code]=await Promise.all([
    load("desk"),load("warp"),unpack64(pressKit.code).then(p=>WebAssembly.instantiate(p)).then(a=>a.instance.exports),
    ...["net","mean","sd"].map(k=>unpack64(kit[k],Float32Array)),unpack64(kit.relations)
  ]);
  const reader=rReader(kit,desk,net,mean,sd,code);
  const writer=rNative(kit,warp,guard);
  const pages=new WeakMap();
  const cache=new Map();
  function plan(hand){
    if(!pages.has(hand))pages.set(hand,reader.plan(hand.samples));
    return pages.get(hand);
  }
  function read(row,ops){
    const index=row.c+"."+row.k;
    const old=cache.get(index);
    if(old&&row.x.length===old.x.length&&row.x.every((v,i)=>old.x[i]===v))return old.marks;
    const image=shapeMask(ops,row).ink;
    const ink=Uint8Array.from(image,v=>clampValue(Math.round(v*255),0,255));
    const marks=reader.observe(row.c,ink);
    cache.set(index,{x:row.x.slice(),marks});
    return marks;
  }
  function finish(row,hand,config,ops){
    if(!packed.kana.includes(row.c)||!config||row.locked)return row;
    const page=plan(hand);
    const measured=read(row,ops);
    const requests=reader.predict(page,row.c,measured);
    const tip=rShorten(kit,reader,row.c,page,requests);
    const result=writer.write(row,requests,tip,config);
    result.row={...result.row,analysis:{before:row,requests,tip,status:result.status}};
    return result.row;
  }
  return {reader,writer,plan,finish};
}
