"use strict";
// Select unjoined heads on the skeleton. A printed feature alone cannot
// tell a free entry from a crossing through the paper.
function capTasks([type,head,tail,points,hint]){
  const up=points[0],down=points.at(-1);
  const [x,y]=vectorTo(up,down),len=Math.hypot(x,y),tasks=[];
  if(type===0&&x>.93*len&&len>.088&&head===0)tasks.push(0);
  if(type===3&&head===0&&tail===5)tasks.push(1);
  if(type===0&&y>.968*len){
    if(head===0&&len>.124)tasks.push(1);
    if(tail===0&&len>.109)tasks.push(2);
  }
  if(type===1&&head===0&&tail===7&&len>.178&&y-x>len*1.14&&x<-.05&&y>.024)tasks.push(3);
  return tasks;
}
function capClear(states,original,index,proposed){
  for(let j=0;j<states.length;j++){
    if(j===index)continue;
    const a=strokeLevels(original[index].hits,original[j].hits);
    const b=strokeLevels(proposed.hits,states[j].hits);
    if(!a.every((s,k)=>keepOpening(s,b[k])))return false;
  }
  return true;
}
function capApply(line,part,i,t,path){
  const loops=[];
  let lost=0;
  for(const [j,r] of part.rings.entries()){
    if(j===t.layer){
      const kept=ringInterval(r,t.hi,t.lo);
      // The seam is intersected in the original cubic and then rotated
      // to the local frame. Rounding reconstructed endpoints separately
      // can leave a 1/16-unit gap. Keep the exact endpoints of the shaft.
      if(separation(kept,path.slice(-2))>.125||separation(kept.slice(-2),path)>.125)return null;
      loops.push([...kept,...path.slice(2,-2),...kept.slice(0,2)]);
    }else if(Math.abs(r.area)<125&&r.points.every(p=>separation(p,t.tip)<128))lost++;
    else loops.push(ringInterval(r,0,r.curves.length));
  }
  const result=pressPart(loops,i,line[4]);
  if(result.labels.length!==part.labels.length)return null;
  if(result.labels.length){
    const f=part.labels[0],q=result.labels[0];
    if(q.kind!==f.kind||Math.abs(q.f[2]-f.f[2])>1||separation(q.f,f.f)>1.2)return null;
  }
  return {result,lost};
}
function capAll(lines,states,start,brush){
  if(!brush)return [];
  const changes=[];
  const {layers,panels}=brush;
  for(const [i,line] of lines.entries()){
    const work=capTasks(line);
    for(const k of work){
      const sheet=panels[k];
      if(!sheet)continue;
      const part=states[i],xy=line[3][k===2?line[3].length-1:0].map(u=>u*1000);
      const axis=capAxes[k];
      const main=part.rings.reduce((m,r,j)=>Math.abs(r.area)>Math.abs(part.rings[m].area)?j:m,0);
      for(const depth of capDepths[k]){
        const choices=capCandidates([part.rings[main]],k,false,[depth]);
        let done=false;
        for(const t of choices){
          const [a,b]=localAxes(vectorTo(xy,t.tip),axis);
          if(Math.abs(a)>155||Math.abs(b)>(k===3?118:90))continue;
          const path=capWrite(t,sheet,layers);
          if(!path)continue;
          t.layer=main;
          const attempt=capApply(line,part,i,t,path);
          if(!attempt||!capClear(states,start,i,attempt.result))continue;
          states[i]=attempt.result;
          changes.push([i,k,...t.f.slice(0,4).map(x=>Math.round(x*16)/16),attempt.lost]);
          done=true;break;
        }
        if(done)break;
      }
    }
  }
  return changes;
}
