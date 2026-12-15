"use strict";
// A Web Worker receives only locally selected geometry and the signed
// installation's model. It never fetches or uploads a font.
function pressSlice(program){
  const p=openArc(program[1]);
  if(program[2])p.push(...openArc(program[2]).slice(2));
  return [contactOutline(p,false),contactOutline(p,true)];
}
function sourceParts(raw,n){
  const parts=Array.from({length:n},()=>({programs:[],rings:[],hits:[],labels:[]}));
  const slots=new Map(raw[1].map(t=>[t[0],t]));
  for(const [j,row] of raw[0].entries()){
    const i=row[0],data=parts[i],p=openArc(row[1]);
    if(!data)throw Error("骨格と原稿の画数が違います。");
    const curve=readRing(p);
    if(row[2]){
      const [,kind,f]=slots.get(j),lo=curve.length;
      curve.push(...readRing(openArc(row[2])));
      data.labels.push({layer:data.rings.length,lo,hi:curve.length,kind,f: Array.from(f)});
    }
    data.programs.push(row);
    data.rings.push(pointRing(curve,i));
    data.hits.push(pressSlice(row));
  }
  return parts;
}
function pressPart(paths,stroke,hint){
  const rings=inputRings(paths,stroke);
  const cut=findEnd(rings,0,hint);
  const programs=rings.map((r,i)=>cut&&i===cut.layer?
    [stroke,packRing(ringInterval(r,cut.hi,cut.lo)),packRing(ringInterval(r,cut.lo,cut.hi))]:
    [stroke,packRing(ringInterval(r,0,r.curves.length))]);
  return {rings,programs,labels:cut?[cut]:[],hits:programs.map(pressSlice)};
}
function pressUnite(states){
  const inputs=[],parts=[],all=[],labels=[];
  for(const group of states){
    for(const mark of group.labels)labels.push({...mark,layer:mark.layer+all.length});
    all.push(...group.rings);parts.push(...group.programs);
  }
  if(labels.length>96||all.length>192)throw Error("画または輪郭が多すぎます。");
  for(const t of labels)inputs.push([t.layer,t.kind,t.f.map(v=>Math.round(v*1e5)/1e5),observeCut(all,t)]);
  return [parts,inputs];
}
function formDraft(core,model,card,text,raw,extent=1){
  const lines=pressModule(core,text);
  const {adjustments,centers}=model(lines,card),n=lines.length,levels=8;
  const shifts=adjustments.map(a=>a.map(v=>v*extent));
  const layers=pressModule(core,JSON.stringify(shifts.map(v=>v.slice(0,2))),!!card[7],levels);
  if(!raw)raw=readStrokes(lines.map((s,i)=>[s[4],layers[0][i]]),false);
  const start=sourceParts(raw,n);
  const base=originalStrokes(raw,n);
  const move=(i,k,x=0,y=0)=>{
    const [, ,dx,dy,sx,sy]=shifts[i],t=k/levels,[cx,cy]=centers[i];
    const original=layers[k][i]||layers[0][i];
    return original.map(p=>transformArc(p,(u,v)=>[
      u+x+t*(dx*1000+(u-cx*1000)*sx),
      v+y+t*(dy*1000+(v-cy*1000)*sy)
    ]));
  };
  const rough=list=>list.map(p=>contactOutline(p,false,4));
  const steps=projectPress(base.map(rough),base.map((p,i)=>rough(move(i,levels))));
  const init=steps.map(q=>Math.round(q[0]*levels));
  const active=init.map(k=>Math.max(1,k));
  const left=active.slice(),cache=start.slice(),used=active.map(()=>-1),before=new Map();
  let phase=0,states;
  while(true){
    states=lines.map((s,i)=>{
      const k=Math.min(left[i],init[i]);
      if(left[i]===0)return start[i];
      if(used[i]!==left[i]){
        const t=left[i]/active[i];
        try{
          const paths=move(i,k,steps[i][1]*t,steps[i][2]*t);
          const candidate=pressPart(paths,i,s[4]);
          if(k&&!layers[k][i])return null;
          // Keep the same selectable stroke and the same role, even
          // when its best fitting seam depth needs to change.
          if(start[i].labels.length!==candidate.labels.length||
             candidate.labels.some((r,j)=>r.kind!==start[i].labels[j].kind))return null;
          cache[i]=candidate;used[i]=left[i];
        }catch(err){return null}
      }
      return cache[i];
    });
    const reject=new Set();
    for(let i=0;i<n;i++){
      if(!states[i]){reject.add(i);continue}
      for(let j=0;j<i;j++){
        if(!states[j]||(!left[i]&&!left[j]))continue;
        const key=i*n+j;
        if(!before.has(key))before.set(key,strokeLevels(start[i].hits,start[j].hits));
        const after=strokeLevels(states[i].hits,states[j].hits);
        if(!before.get(key).every((q,b)=>keepOpening(q,after[b]))){
          if(left[i])reject.add(i);
          if(left[j])reject.add(j);
        }
      }
    }
    if(!reject.size)break;
    if(phase++>=levels*n)throw Error("空きの調整が収まりません。");
    for(const i of reject)left[i]--;
  }
  const strength=left.map((k,i)=>Math.min(k,init[i]));
  const moved=left.filter((k,i)=>Math.hypot(steps[i][1],steps[i][2])*k/active[i]>.5).length;
  const exact=left.every(v=>v===0);
  const row=exact?raw:pressUnite(states);
  const f=raw[1].map(([layer,k])=>[raw[0][layer][0],k]);
  if(f.length!==row[1].length||row[1].some(([layer,k],i)=>f[i][0]!==row[0][layer][0]||f[i][1]!==k))
    throw Error("筆端が対応しません。");
  return {row,stats:{strength,levels,moved,phase,extent,extrapolated:n>32}};
}
self.onmessage=async e=>{
  const {module,net,card,files,extent}=e.data;
  try{
    const {instance}=await WebAssembly.instantiate(module,{});
    const model=pressNet(net),output=[];
    for(const [c,text,raw] of files){
      const r=formDraft(instance.exports,model,card,text,raw,extent);
      output.push([c,r]);
    }
    postMessage({output});
  }catch(error){
    postMessage({error:error instanceof WebAssembly.RuntimeError?
      "画を引き直せません。骨格と座標を確認してください。":String(error.message||error)});
  }
};
