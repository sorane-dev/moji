"use strict";
// Project stroke widths and offsets together. Only replace a layer if the
// original stroke number and selection of editable terminals survive.
function craftDraft(core,model,card,text,raw,brush,extent=1){
  const lines=pressModule(core,text);
  const {adjustments,centers}=model(lines,card),n=lines.length,levels=8;
  const shifts=adjustments.map(a=>a.map(v=>v*extent));
  const pairs=corridorPlan(core,lines,card,shifts,brush.air,extent,brush.gain);
  const layers=pressModule(core,JSON.stringify(shifts.map(v=>v.slice(0,2))),!!card[7],levels);
  if(!raw)raw=readStrokes(lines.map((s,i)=>[s[4],layers[0][i]]),false);
  const start=sourceParts(raw,n);
  const base=originalStrokes(raw,n);
  const dots=beadTargets(lines,start,brush,extent);
  const move=(i,k,x=0,y=0)=>{
    if(k&&dots.has(i))return beadScaled(dots.get(i),k,levels,x,y);
    const [, ,dx,dy,sx,sy]=shifts[i],t=k/levels,[cx,cy]=centers[i];
    const original=layers[k][i]||layers[0][i];
    return original.map(p=>transformArc(p,(u,v)=>[
      u+x+t*(dx*1000+(u-cx*1000)*sx),
      v+y+t*(dy*1000+(v-cy*1000)*sy)
    ]));
  };
  const rough=list=>list.map(p=>contactOutline(p,false,4));
  const steps=relaxInk(start,base.map(rough),base.map((p,i)=>rough(move(i,levels))),pairs,brush.gain);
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
          const [a,b,c,cx,cy,mx,my]=steps[i];
          const paths=move(i,k,b*t,c*t).map(p=>transformArc(p,(x,y)=>[x-(x-cx)*mx*t,y-(y-cy)*my*t]));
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
  const restored=restHook(lines,states,start,strength,steps,move,levels,extent);
  const risers=larkReplace(lines,states,start,brush);
  const ledges=scaleAdjust(lines,states,start,brush,extent);
  const tips=quillAdjust(lines,states,start,brush,extent);
  const entries=capAll(lines,states,start,brush);
  const folds=bendApply(lines,states,start,brush);
  const boxes=lintelApply(lines,states,start,brush,extent);
  const exact=!tips.length&&!ledges.length&&!risers.length&&!boxes.length&&!folds.length&&entries.length===0&&left.every(v=>v===0);
  const row=exact?raw:pressUnite(states);
  const f=raw[1].map(([layer,k])=>[raw[0][layer][0],k]);
  if(f.length!==row[1].length||row[1].some(([layer,k],i)=>f[i][0]!==row[0][layer][0]||f[i][1]!==k))
    throw Error("筆端が対応しません。");
  const variants=quillPlans(lines,row,brush,scalePlans(lines,row,brush,extent));
  return {row,variants,stats:{
    entries,ledges,tips,risers,restored,folds,boxes,drops:Array.from(dots.keys()).map(i=>[i,strength[i]]),
    strength,levels,moved,phase,extent,extrapolated:n>32
  }};
}
