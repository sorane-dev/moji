"use strict";
// A supporting plane through an undecorated left fall is sometimes too
// restrictive. Try the trained stem again, at the actual pair of contours.
// If the only obstruction is a sloping fold, move its shoulder locally.
// Long hooks should not disappear in order to make room for a small point.
function restConflict(p,i,start,states){
  const bad=[];
  for(let j=0;j<states.length;j++){
    if(j===i)continue;
    if(p.hits.every(a=>states[j].hits.every(b=>gapBound(a[0],b[0])>=12&&gapBound(a[1],b[1])>=12))){
      const keep=strokeLevels(start[i].hits,start[j].hits);
      if(keep.every(v=>v<=0))continue;
    }
    const a=strokeLevels(start[i].hits,start[j].hits),b=strokeLevels(p.hits,states[j].hits);
    if(!a.every((t,k)=>keepOpening(t,b[k])))bad.push(j);
  }
  return bad;
}
function restSlide(p,line,j,dx,dy){
  const y=line[3][0][1]*1000;
  const m=clamp((line[3].at(-1)[1]*1000-y)*.67,158,330);
  const loops=p.rings.map(r=>transformArc(ringInterval(r,0,r.curves.length),(a,b)=>{
    const t=clamp((b-y-94)/m,0,1),gain=1-t*t*(3-2*t);
    return [a+dx*gain,b+dy*gain];
  }));
  const state=pressPart(loops,j,line[4]);
  if(state.labels.length!==p.labels.length||state.labels.some((v,i)=>v.kind!==p.labels[i].kind||
       separation(v.f,p.labels[i].f)>18))return null;
  return state;
}
function restHook(lines,states,start,strength,steps,move,levels,extent){
  const change=[];
  for(const [i,line]of lines.entries()){
    if(line[0]!==0||line[2]!==4||line[3].at(-1)[1]-line[3][0][1]<.186||strength[i]>=levels)continue;
    if(states[i].labels[0]?.kind!==3)continue;
    const orig=states[i],old=strength[i],step=steps[i];
    const options=[[0,0],[step[1],step[2]],[10,0],[-10,0],[20,0],[-20,0],[0,13],[0,-13]];
    let best=null;
    for(const goal of [levels,levels-2]){
      if(old>=goal)continue;
      for(const [x,y]of options){
        const score=1.5*(levels-goal)+Math.hypot(x,y)/12;
        if(best&&score>=best.score)continue;
        const path=move(i,goal,x,y);
        const cand=pressPart(path,i,line[4]);
        if(cand.labels.length!==orig.labels.length||cand.labels[0]?.kind!==3)continue;
        const bad=restConflict(cand,i,start,states);
        if(!bad.length){best={score,cand,x,y,goal};continue}
        if(bad.length!==1)continue;
        const j=bad[0],z=lines[j],p=states[j];
        if(z[0]!==1||z[1]!==22||z[2]!==7||z[3][0][0]>=line[3][0][0])continue;
        states[i]=cand;
        for(const d of [10,20,30,40]){
          const penalty=score+d/22;
          if(best&&penalty>=best.score)break;
          const other=restSlide(p,z,j,-d,0);
          if(!other||!capClear(states,start,j,other))continue;
          best={score:penalty,cand,x,y,goal,j,other,d};
          break;
        }
        states[i]=orig;
      }
      if(best&&best.goal===levels&&best.score<3)break;
    }
    if(best){
      states[i]=best.cand;strength[i]=best.goal;
      if(best.other)states[best.j]=best.other;
      change.push([i,old,best.goal,Math.round(best.x),Math.round(best.y),best.j??-1,best.d??0]);
    }
  }
  return change;
}
