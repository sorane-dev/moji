"use strict";
// Unlike the KAGE case, the stem and several other ends can be part of
// a single boundary. Test open arcs, never fill them as separate strokes.
function segmentGap2(x,y,u,v,a,b){
  const p=u-x,q=v-y;
  const t=clamp(((a-x)*p+(b-y)*q)/(p*p+q*q||1),0,1);
  return (x+p*t-a)**2+(y+q*t-b)**2;
}
function outlineChain(path,grid,epsilon){
  const flat=contactOutline(path,grid,epsilon);
  const x=[flat.x[0]],y=[flat.y[0]],along=[0];
  let length=0;
  for(let i=1;i<flat.x.length;i++){
    const d=Math.hypot(flat.x[i]-x.at(-1),flat.y[i]-y.at(-1));
    if(d<1e-7)continue;
    length+=d;x.push(flat.x[i]);y.push(flat.y[i]);along.push(length);
  }
  return {...flat,x,y,along,length};
}
function outlinePair(path){
  return [outlineChain(path,false),outlineChain(path,true)];
}
function chainGap(a,b,left=false,right=false,closed=false){
  if(gapBound(a,b)>=10)return 10;
  let best=100;
  const self=a===b;
  for(let i=1;i<a.x.length;i++){
    const x=a.x[i-1],y=a.y[i-1],u=a.x[i],v=a.y[i];
    const l=Math.min(x,u),r=Math.max(x,u),t=Math.min(y,v),h=Math.max(y,v);
    if(l>b.bx+10||r<b.ax-10||t>b.by+10||h<b.ay-10)continue;
    for(let j=self?i+2:1;j<b.x.length;j++){
      if(closed&&i===1&&j===a.x.length-1)continue;
      const p=b.x[j-1],q=b.y[j-1],k=b.x[j],m=b.y[j];
      const extra=self?0:10;
      if(l>Math.max(p,k)+extra||r<Math.min(p,k)-extra||t>Math.max(q,m)+extra||h<Math.min(q,m)-extra)continue;
      if(left&&i===1&&j===b.x.length-1||right&&i===a.x.length-1&&j===1)continue;
      const dx=u-x,dy=v-y,du=k-p,dv=m-q,det=dx*dv-dy*du;
      if(Math.abs(det)>1e-12){
        const s=((p-x)*dv-(q-y)*du)/det;
        const e=((p-x)*dy-(q-y)*dx)/det;
        if(s>=-1e-10&&s<=1+1e-10&&e>=-1e-10&&e<=1+1e-10)return 0;
      }
      const d2=Math.min(segmentGap2(x,y,u,v,p,q),segmentGap2(x,y,u,v,k,m),
        segmentGap2(p,q,k,m,x,y),segmentGap2(p,q,k,m,u,v));
      if(d2<1e-12)return 0;
      // Disregard clearance at the two joins, but detect crossings there.
      if(self||left&&a.along[i-1]<11&&b.length-b.along[j]<11||
         right&&a.length-a.along[i]<11&&b.along[j-1]<11)continue;
      best=Math.min(best,d2);
    }
  }
  return Math.sqrt(best);
}
function chainTurns(a,x,y){
  let count=0;
  for(let i=1;i<a.y.length;i++){
    const p=a.y[i-1],q=a.y[i];
    if((p>y)===(q>y))continue;
    if(a.x[i-1]+(y-p)*(a.x[i]-a.x[i-1])/(q-p)>x)count+=q>p?1:-1;
  }
  return count;
}
// A printer may intentionally leave strokes as overlapping ink. If
// they already intersect, preserve transverse crossings with nearby
// landmarks, the same order and the same sense along both edges.
function crossingList(a,b){
  const cuts=[];
  for(let i=1;i<a.x.length;i++){
    const x=a.x[i-1],y=a.y[i-1],u=a.x[i],v=a.y[i];
    if(Math.min(x,u)>b.bx||Math.max(x,u)<b.ax||Math.min(y,v)>b.by||Math.max(y,v)<b.ay)continue;
    const dx=u-x,dy=v-y;
    for(let j=1;j<b.x.length;j++){
      const p=b.x[j-1],q=b.y[j-1],du=b.x[j]-p,dv=b.y[j]-q;
      const det=dx*dv-dy*du;
      if(Math.abs(det)<1e-12)continue;
      const s=((p-x)*dv-(q-y)*du)/det,e=((p-x)*dy-(q-y)*dx)/det;
      if(s<0||s>=1||e<0||e>=1)continue;
      cuts.push({x:x+s*dx,y:y+s*dy,i:i+s,j:j+e,sign:Math.sign(det),angle:Math.abs(det)/Math.hypot(dx,dy)/Math.hypot(du,dv)});
    }
  }
  return cuts.sort((a,b)=>a.i-b.i);
}
function keepCrossings(prior,next,b){
  const p=crossingList(prior,b);
  if(!p.length||p.length>8)return false;
  const q=crossingList(next,b);
  if(p.length!==q.length)return false;
  for(const [i,r] of p.entries()){
    const t=q[i];
    if(t.sign!==r.sign||Math.hypot(t.x-r.x,t.y-r.y)>18||t.angle<.2||r.angle<.15)return false;
    for(let j=0;j<i;j++){
      if((r.j>p[j].j)!==(t.j>q[j].j))return false;
      if(Math.hypot(t.x-q[j].x,t.y-q[j].y)<.55*Math.hypot(r.x-p[j].x,r.y-p[j].y))return false;
    }
  }
  return true;
}
function guardForPrint(plan){
  const original=plan.cuts.map(t=>outlinePair(t.end));
  const fixed=Array(original.length).fill(null);
  const rest=plan.parts.map(p=>outlinePair(p.full));
  const pieces=[];
  for(const [layer,part] of plan.parts.entries()){
    const s=part.spans;
    for(const [j,{i,bridge}] of s.entries()){
      pieces.push({layer,a:i,b:s[(j+1)%s.length].i,pair:outlinePair(bridge)});
    }
  }
  function boundaries(i){
    const layer=plan.cuts[i].layer,others=[];
    function append(pair,left=false,right=false){
      const want=pair.map((c,g)=>chainGap(original[i][g],c,left,right));
      others.push({pair,left,right,want});
    }
    for(const [j,pair] of rest.entries())if(j!==layer)append(pair);
    // The untouched boundary is also tested after splitting and rounding
    // at every seam. Moving a neighbouring end must remain reversible.
    for(const piece of pieces)append(piece.pair,piece.b===i,piece.a===i);
    for(const [j,pair] of original.entries())if(j!==i){
      append(pair);if(fixed[j])append(fixed[j]);
    }
    return pair=>{
      for(const [g,a] of pair.entries()){
        if(chainGap(a,a)===0)return false;
        for(const other of others){
          const {left,right,want}=other,b=other.pair[g];
          const have=chainGap(a,b,left,right);
          if(want[g]===0&&have===0&&!left&&!right){
            if(!keepCrossings(original[i][g],a,b))return false;
          }else if(have<Math.max(.17,.48*want[g])||want[g]<.17)return false;
          // Even when both endpoints clear a small hole, the bend must
          // not cross from one side of the hole to the other.
          if(!left&&!right&&chainTurns(a,b.x[0],b.y[0])!==chainTurns(original[i][g],b.x[0],b.y[0]))return false;
        }
      }
      return true;
    };
  }
  return {boundaries,fixed};
}
function backtracks(a){
  for(let j=1;j+1<a.x.length;j++){
    const dx=a.x[j]-a.x[j-1],dy=a.y[j]-a.y[j-1];
    const u=a.x[j+1]-a.x[j],v=a.y[j+1]-a.y[j];
    if(dx*u+dy*v<0&&Math.abs(dx*v-dy*u)<1e-10)return true;
  }
  return false;
}
function splitUnsafe(t){
  // Examine small neighbourhoods of newly inserted controls. Check
  // arc length on both sides, so the test is independent of winding.
  const p=t.main;
  let count=0,i=2;
  const at=[];
  while(i<p.length){at.push(i);i+=1+2*p[i];count++}
  const ranges=count<=8?[p]:[p.slice(0,at[4]),p.slice(at[count-4]-2)];
  return ranges.some(s=>{
    const a=outlineChain(s,true,.00007);
    return backtracks(a)||chainGap(a,a)===0;
  });
}
function keepPrinted(plan,pen,h,raw,options,policy){
  const {boundaries,fixed}=guardForPrint(plan);
  for(const [i,t] of plan.cuts.entries()){
    if(!t.ok)continue;
    if(splitUnsafe(t)){t.ok=false;t.reason="contact";continue}
    const check=boundaries(i);
    function accept(slot){
      if(!slot.ok)return false;
      const pair=outlinePair(slot.alt);
      if(!check(pair))return false;
      fixed[i]=pair;return true;
    }
    if(accept(t))continue;
    t.ok=false;t.reason="contact";
    if(policy==="filter")continue;
    const mark=raw[1][i],q=queryFor(mark,0);
    const threshold=options.threshold??.57;
    function draw(motions,queries,values){
      const paths=pen.polish(h,queries,values,threshold);
      for(const [j,path] of paths.entries()){
        if(!path.ok)continue;
        const next=splice(mark,path,t.main);
        if(!accept(next))continue;
        Object.assign(t,next,{reason:motions?"aimed":"redrawn",motion:motions?.[j],base:values[j]});
        return true;
      }
      return false;
    }
    if(tipsData.aim&&policy!=="retry"){
      const moves=reachMoves(t.kind);
      for(let k=0;k<moves.length;k+=8){
        const batch=moves.slice(k,k+8),queries=Array(batch.length).fill(q);
        if(draw(batch,queries,pen.redirect(queries,queries.map(()=>t.base),batch)))break;
      }
    }
    if(t.ok)continue;
    const keys=Array.from({length:options.tries??5},(_,j)=>queryFor(mark,
      ((i+1)*1849+Math.imul(j+1,0x9e3779b9)+Math.round(t.f[0]*91+t.f[1]*359))>>>0||1));
    if(keys.length)draw(null,keys,pen.infer(h,keys,8));
  }
  return plan;
}
function checkManualPrinted(plan,changed,change){
  const {boundaries,fixed}=guardForPrint(plan);
  for(const [i,t] of plan.cuts.entries())if(t.ok&&!change[i]?.off)fixed[i]=outlinePair(t.alt);
  for(const i of changed)plan.cuts[i].warning=!boundaries(i)(fixed[i]);
}
