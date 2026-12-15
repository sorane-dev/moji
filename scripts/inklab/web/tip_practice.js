"use strict";
// Rehearse a hand on a short sheet. The ridge fits live only in the tab.
// The model never sees a code point at generation time. See tip_practice.py.
let rehearsalTask=null,practiceTool=null;
async function tipPacket(entry){
  const {file,sha}=entry;
  let bytes=entry.data;
  if(file){
    const r=await fetch(file,{credentials:"omit"});
    if(!r.ok)throw Error("試し書きのデータを開けません。");
    bytes=await r.arrayBuffer();
  }
  const raw=await unpress(bytes);
  if(crypto.subtle&&bytesHex(new Uint8Array(await crypto.subtle.digest("SHA-256",raw)))!==sha)
    throw Error("試し書きのデータが一致しません。");
  return JSON.parse(decodeText(raw));
}
async function readPractice(blob,source=false){
  const msg="試し書きの手本を確認してください。",width=source?458:50;
  if(typeof blob!=="string"||blob.length>(source?1050000:114000))throw Error(msg);
  const data=new Float32Array(await unpress(blob,384*width*4));
  if(data.length%width||!data.length||!data.every(Number.isFinite))throw Error(msg);
  const out=[];
  for(let i=0;i<data.length;i+=width){
    const letter=data[i],kind=data[i+1],f=Array.from(data.subarray(i+2,i+10)),value=data.subarray(i+10,i+width);
    if(!Number.isInteger(letter)||letter<0||letter>=32||!Number.isInteger(kind)||kind<0||kind>=4||
       f[2]<=1||f[3]<=1||f.some((x,j)=>Math.abs(x)>(j<4?3000:2))||
       !value.every(x=>source?x>=0&&x<=255:Math.abs(x)<32))throw Error(msg);
    out.push(source?{letter,kind,f,ink:value}:{letter,kind,f,code:value});
  }
  return out;
}
function matchPractice(blank,target,extended=false){
  const pairs=[];
  for(const a of blank)for(const b of target){
    if(a.kind!==b.kind||a.letter!==b.letter||(!extended&&a.kind===0&&a.letter>=16))continue;
    const [x,y]=axes[a.kind],depth=a.f[2]-b.f[2];
    const d=Math.hypot(a.f[0]-b.f[0]+x*depth,a.f[1]-b.f[1]+y*depth);
    if(d<=96)pairs.push({a,b,d});
  }
  const seen=new Set(),match=new Map();
  for(const {a,b} of pairs.sort((p,q)=>p.d-q.d)){
    if(match.has(a)||seen.has(b))continue;
    match.set(a,b);seen.add(b);
  }
  return blank.filter(a=>match.has(a)).map(a=>[a,match.get(a)]);
}
const strokeRise=(p,w)=>-Math.min(...p.map(v=>v[1]))-.5*w;
function handProfile(tool,h){
  const u=[],rise=[];
  for(let i=0;i<h.refs.length;i+=56){
    if(h.refs[i]!==1)continue;
    const width=h.refs[i+7]*34+58,depth=h.refs[i+6]*42+165;
    u.push([4,5,6,7,10,11].map(j=>h.refs[i+j]));
    rise.push(strokeRise(tool.path(h.refs.subarray(i+16,i+56),depth,width),width));
  }
  const sorted=rise.slice().sort((a,b)=>a-b);
  const q=[.1,.25,.5,.75,.9].map(t=>{
    const p=t*(u.length-1),j=Math.floor(p);
    return sorted[j]+(p-j)*(sorted[Math.ceil(p)]-sorted[j]);
  });
  const scale=clamp(.5*(q[4]-q[0]),1,20),center=q[2];
  const w=rise.map(z=>clamp((z-center)/scale,-2,2));
  const columns=fn=>u[0].map((_,j)=>u.reduce((sum,row,i)=>sum+fn(row[j],j,i),0)/u.length);
  const mean=columns(v=>v),std=columns((v,j)=>(v-mean[j])**2).map(Math.sqrt);
  const cov=columns((v,j,i)=>(v-mean[j])*w[i]);
  return new Float32Array([center,scale,center/40-1,scale/10-1,...q.map(v=>(v-center)/scale),
    (u.length-16)/12,mean[2],mean[3],...std,...cov]);
}
function turnBars(tool,panel,queries,before){
  const out=before.map(p=>p.code),ids=[];
  for(const [i,q] of queries.entries())if(q.kind===0)ids.push(i);
  if(!ids.length)return out;
  const input=tool.buffer(529*ids.length);
  for(const [k,i] of ids.entries()){
    const q=queries[i],p=k*529;
    penInput(q,input,p);
    input.set(before[i].code,p+464);
    input[p+504]=strokeRise(before[i],q.f[3]);input.set(panel,p+505);
  }
  const ptr=tool.core.turn();
  const codes=new Float32Array(tool.core.memory.buffer,ptr,ids.length*40);
  if(!codes.every(Number.isFinite))throw Error("横画の高さを計算できません。");
  ids.forEach((i,j)=>{out[i]=codes.slice(40*j,40*j+40)});
  return out;
}
// Transfer the width inside the horizontal stroke but preserve protrusions.
function registerBar(path,f,g){
  const p=path.map(([x,y])=>[x*f[2]/g[2],y+clamp(y*2/g[3],-1,1)*(f[3]-g[3])*.5]);
  const t=[0],arc=[];
  for(let i=1;i<p.length;i++)t.push(t[i-1]+Math.hypot(p[i][0]-p[i-1][0],p[i][1]-p[i-1][1]));
  let j=0;
  for(let i=0;i<97;i++){
    const d=i*t[96]/96;
    while(j<95&&t[j+1]<=d)j++;
    const a=(d-t[j])/Math.max(1e-10,t[j+1]-t[j]);
    arc.push([0,1].map(k=>p[j][k]*(1-a)+p[j+1][k]*a));
  }
  return encodeSample({arc,kind:0,f}).slice(16);
}
function markFeature(kind,p,width){
  if(kind===0)return strokeRise(p,width);
  if(kind===3)return Math.max(...p.map(v=>v[1]))-.5*width;
  return p.reduce((a,b)=>a[0]>=b[0]?a:b)[1];
}
function raisedArea(p,width){
  let sum=0,last=0;
  for(let i=1;i<97;i++){
    const h=Math.max(0,-p[i][1]-.5*width);
    sum+=(last+h)*.5*(p[i-1][0]-p[i][0]);last=h;
  }
  return sum;
}
function practiceCost(tool,row,code){
  const {kind,f,g,goal}=row,p=tool.path(code,f[2],f[3]);
  const unit=(a,b,floor=.0001)=>{
    const x=a[0]-b[0],y=a[1]-b[1],l=Math.max(floor,Math.hypot(x,y));return [x/l,y/l];
  };
  const angle=(a,b)=>Math.acos(clamp(a[0]*b[0]+a[1]*b[1],-1,1))*180/Math.PI;
  let dist=0,dir=0;
  for(let i=0;i<97;i++){
    dist+=Math.hypot(p[i][0]-goal[i][0],p[i][1]-goal[i][1])/97;
    if(i>=3)dir+=angle(unit(p[i],p[i-3]),unit(goal[i],goal[i-3]))/94;
  }
  const h=Math.abs(markFeature(kind,p,f[3])-markFeature(kind,goal,g[3]));
  if(kind)return dist+.2*h+.17*dir;
  const shoulder=.5*(angle(unit(p[4],p[0],.001),f.slice(4,6))+angle(unit(p[92],p[96],.001),f.slice(6)));
  return .6*dist+.8*h+.0045*Math.abs(raisedArea(p,f[3])-raisedArea(goal,g[3]))+.22*dir+.22*shoulder;
}
// Fit only 12 coordinates, one right-hand side per output component.
// Ridge makes the system positive definite even on a very small panel.
function practiceFit(rows,shaped){
  const n=rows.length,r=1.2*(n+12);
  const mean=new Float64Array(12),scale=new Float64Array(12),offset=new Float64Array(40);
  const system=Array.from(mean,()=>new Float64Array(52));
  for(const row of rows){
    for(let j=0;j<12;j++)mean[j]+=row.z[j]/n;
    for(let j=0;j<40;j++)offset[j]+=(row.target[j]-row[shaped?"v":"z"][j])/n;
  }
  for(const row of rows)for(let j=0;j<12;j++)scale[j]+=(row.z[j]-mean[j])**2/n;
  for(let j=0;j<12;j++)scale[j]=Math.max(.15,Math.sqrt(scale[j]));
  for(const row of rows){
    const x=mean.map((m,i)=>(row.z[i]-m)/scale[i]),y=row[shaped?"v":"z"];
    for(let i=0;i<12;i++){
      for(let j=0;j<12;j++)system[i][j]+=x[i]*x[j];
      for(let j=0;j<40;j++)system[i][j+12]+=x[i]*(row.target[j]-y[j]-offset[j]);
    }
  }
  for(let j=0;j<12;j++)system[j][j]+=r;
  for(let j=0;j<12;j++){
    const a=system[j],pivot=a[j];
    for(let k=j;k<52;k++)a[k]/=pivot;
    for(let i=0;i<12;i++)if(i!==j){
      const b=system[i],s=b[j];
      for(let k=j;k<52;k++)b[k]-=s*a[k];
    }
  }
  return {mean,scale,weights:system.map(a=>a.slice(12)),offset,gate:0};
}
function correctCode(z,v,fit){
  const code=fit.offset.map((x,j)=>z[j]+fit.gate*(v[j]-z[j])+x);
  for(let j=0;j<12;j++){
    const g=clamp((z[j]-fit.mean[j])/fit.scale[j],-3,3);
    for(let i=0;i<40;i++)code[i]+=g*fit.weights[j][i];
  }
  return new Float32Array(code);
}
function fitRole(tool,taper,rows,kind){
  const letters=new Set(rows.map(row=>row.letter));
  if(letters.size<3||rows.length<4)return null;
  const cost=new Float64Array(kind?2:4);
  for(const letter of letters){
    const rest=rows.filter(row=>row.letter!==letter);
    const a=practiceFit(rest,false),b=kind?null:practiceFit(rest,true);
    for(const row of rows)if(row.letter===letter){
      const {z,v}=row,trial=correctCode(z,z,a);
      const candidates=kind?[z,trial]:[z,v,trial,correctCode(z,v,{...b,gate:1})];
      candidates.forEach((c,j)=>{cost[j]+=practiceCost(tool,row,c)/rows.length});
    }
  }
  const best=Math.min(...cost),score=cost.map(c=>Math.exp((best-c)/2.5));
  const norm=score.reduce((a,b)=>a+b),mix=score.map(v=>v/norm);
  const fuse=(a,b)=>{
    const out=new Float64Array(40);
    for(let j=0;j<40;j++){
      const x=kind?a[j]*mix[1]:a[j]*mix[2]+b[j]*mix[3];
      for(let i=0;i<40;i++)out[i]+=x*taper[j*40+i];
    }
    return out;
  };
  const base=practiceFit(rows,false),alt=kind?null:practiceFit(rows,true);
  const offset=fuse(base.offset,alt?.offset),weights=base.weights.map((w,j)=>fuse(w,alt?.weights[j]));
  return {...base,offset,weights,gate:kind?0:mix[1]+mix[3],cost,mix,count:rows.length,letters:letters.size};
}
function practiceDeck(tool,h,panel,target,blank,taper){
  const match=matchPractice(blank,target);
  if(!match.length)return KINDS.map(()=>null);
  const queries=match.map(pair=>pair[0]);
  const base=tool.infer(h,queries),shaped=turnBars(tool,panel,queries,base);
  const rows=match.map(([{kind,letter,f},{code,f:g}],i)=>{
    const goal=tool.path(code,g[2],g[3]),target=kind?code:registerBar(goal,f,g);
    return {kind,letter,f,g,z:base[i].code,v:shaped[i],goal,target};
  });
  return KINDS.map((_,k)=>fitRole(tool,taper,rows.filter(r=>k===r.kind),k));
}
async function openPractice(){
  if(!tipsData.practice)throw Error("この版には試し書きがありません。");
  const [tool,data]=await Promise.all([ensureTransfer(),tipPacket(tipsData.practice)]);
  if(data.revision!==1||data.basis!==tipsData.basis||data.parent!==tipsData.transfer.sha||
     data.letters!==tipsData.practice.letters)throw Error("試し書きと生成器の版が違います。");
  const [raw,taper,control,samples]=await Promise.all([
    unpress(data.net.data),unpress(data.taper),
    Promise.all(data.control.flat().map(s=>readPractice(s,true))),
    Promise.all(Object.entries(data.samples).map(async ([id,s])=>[id,await readPractice(s)]))
  ]);
  tool.register(data.net,raw);
  const cards=new Map(samples),fade=new Float32Array(taper);
  const cache=new WeakMap(),practice=Object.create(tool);
  practice.examples=h=>h.practice||cards.get(h.id)||[];
  practice.coach=(h,native=false)=>{
    if(!cache.has(h))cache.set(h,{panel:handProfile(tool,h),bySource:[]});
    const {panel,bySource}=cache.get(h),idx=+!!native;
    if(!bySource[idx]){
      const refs=h.practice||cards.get(h.id)||[];
      bySource[idx]=practiceDeck(tool,h,panel,refs,control[2*idx+Number(h.sans)],fade);
    }
    return {panel,fits:bySource[idx]};
  };
  // Only the horizontal pen is calibrated again on the weighted draft.
  // Tails and hooks retain the correction learnt on the first proof.
  practice.atWidth=(h,controls)=>{
    const {panel,fits}=practice.coach(h,false);
    const blank=controls.flatMap(([c,row])=>row[1].filter(a=>a[1]===0).map(
      ([,kind,f,ink])=>({letter:data.letters.indexOf(c),kind,f,ink})
    ));
    const updated=practiceDeck(tool,h,panel,h.practice||cards.get(h.id)||[],blank,fade)[0];
    if(!updated)return practice;
    const trial=Object.create(practice);
    trial.coach=(target,native)=>target===h&&!native?{panel,fits:[updated,...fits.slice(1)]}:practice.coach(target,native);
    return trial;
  };
  practice.infer=function(h,queries,steps=0){
    const paths=tool.infer(h,queries,steps);
    if(!queries.length)return paths;
    const {panel}=this.coach(h,queries[0].native);
    const shaped=turnBars(tool,panel,queries,paths);
    return paths.map((p,i)=>{
      const q=queries[i],fit=this.coach(h,q.native).fits[q.kind];
      if(!fit)return p;
      const z=correctCode(p.code,shaped[i],fit);
      if(!z.every(Number.isFinite))throw Error("試し書きから補正を求められません。");
      return tool.path(z,q.f[2],q.f[3]);
    });
  };
  practiceTool=practice;
  return practice;
}
function ensurePractice(){
  if(!rehearsalTask)rehearsalTask=openPractice().catch(e=>{rehearsalTask=null;throw e});
  return rehearsalTask;
}
