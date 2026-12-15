"use strict";
// Visibility of a junction differs between fonts. Optional preservation
// checks each pair of contours both in the vector and on the OTF grid.
// This check is separate from the sealed estimate and from the blind deck.
function contactOutline(path,grid,epsilon=.035){
  const p=grid?path.map(Math.round):path;
  const x=[p[0]],y=[p[1]];
  let ax=p[0],ay=p[1],bx=ax,by=ay;
  function end(u,v){
    ax=Math.min(ax,u);ay=Math.min(ay,v);
    bx=Math.max(bx,u);by=Math.max(by,v);
    x.push(u);y.push(v);
  }
  function cubic(x0,y0,x1,y1,x2,y2,x3,y3,d){
    const ux=3*x1-2*x0-x3,uy=3*y1-2*y0-y3;
    const vx=3*x2-2*x3-x0,vy=3*y2-2*y3-y0;
    // de Casteljau subdivision at t=.5, with a conservative error bound
    // in thousandths of the em square.
    if(d>=10||Math.max(ux*ux,vx*vx)+Math.max(uy*uy,vy*vy)<epsilon){end(x3,y3);return}
    const a=(x0+x1)/2,b=(y0+y1)/2,c=(x1+x2)/2,e=(y1+y2)/2;
    const f=(x2+x3)/2,g=(y2+y3)/2,h=(a+c)/2,i=(b+e)/2;
    const j=(c+f)/2,k=(e+g)/2,l=(h+j)/2,m=(i+k)/2;
    cubic(x0,y0,a,b,h,i,l,m,d+1);
    cubic(l,m,j,k,f,g,x3,y3,d+1);
  }
  for(let i=2;i<p.length;){
    if(p[i++]===1){end(p[i],p[i+1]);i+=2}
    else{cubic(x.at(-1),y.at(-1),p[i],p[i+1],p[i+2],p[i+3],p[i+4],p[i+5],0);i+=6}
  }
  return {x,y,ax,ay,bx,by,path:p};
}
// Integrate common ink by splitting at vertices and segment crossings.
// On each resulting open y interval the width is linear. The midpoint
// therefore integrates that strip exactly for these flattened simple rings.
// Saturation speeds up tests that only need a lower bound on broad contacts.
function contactSpans(shape,y,edges){
  edges.length=0;
  const {x:xs,y:ys}=shape;
  for(let i=1;i<ys.length;i++){
    const a=ys[i-1],b=ys[i];
    if((a>y)===(b>y))continue;
    const x=xs[i-1]+(y-a)/(b-a)*(xs[i]-xs[i-1]);
    let j=edges.length;
    while(j&&edges[j-1]>x){edges[j]=edges[j-1];j--}
    edges[j]=x;
  }
}
function contactArea(a,b){
  const lo=Math.max(a.ay,b.ay),hi=Math.min(a.by,b.by);
  if(lo>=hi||a.ax>=b.bx||b.ax>=a.bx)return 0;
  const split=[lo,hi],left=[],right=[];
  for(const h of [a,b]){
    for(let j=1;j<h.y.length;j++)if(h.y[j]>lo&&h.y[j]<hi)split.push(h.y[j]);
  }
  for(let i=1;i<a.x.length;i++){
    const x=a.x[i-1],y=a.y[i-1],u=a.x[i],v=a.y[i];
    const l=Math.min(x,u),r=Math.max(x,u),t=Math.min(y,v),z=Math.max(y,v);
    if(l>b.bx||r<b.ax||t>=hi||z<=lo||y===v)continue;
    const dx=u-x,dy=v-y;
    for(let j=1;j<b.x.length;j++){
      const p=b.x[j-1],q=b.y[j-1],k=b.x[j],m=b.y[j];
      if(l>Math.max(p,k)||r<Math.min(p,k)||t>=Math.max(q,m)||z<=Math.min(q,m)||q===m)continue;
      const du=k-p,dv=m-q;
      const det=dx*dv-dy*du;
      if(Math.abs(det)<1e-11)continue;
      const s=((p-x)*dv-(q-y)*du)/det;
      const h=((p-x)*dy-(q-y)*dx)/det;
      if(s>0&&s<1&&h>0&&h<1)split.push(y+s*dy);
    }
  }
  split.sort((x,y)=>x-y);
  let ink=0;
  for(let j=1;j<split.length;j++){
    const len=split[j]-split[j-1];if(len<=1e-8)continue;
    const level=split[j]-.5*len;
    contactSpans(a,level,left);
    contactSpans(b,level,right);
    let k=0,m=0;
    while(k+1<left.length&&m+1<right.length){
      const low=Math.max(left[k],right[m]),high=Math.min(left[k+1],right[m+1]);
      ink+=Math.max(0,high-low)*len;
      if(ink>=128)return 128;
      if(left[k+1]<right[m+1])k+=2;
      else m+=2;
    }
  }
  return ink;
}
function gapBound(a,b){
  return Math.max(a.ax-b.bx,b.ax-a.bx,a.ay-b.by,b.ay-a.by);
}
function contactLevel(a,b){
  // Positive numbers are overlapping areas. Negative numbers are
  // distances through the paper, saturated above 10 em units.
  if(gapBound(a,b)>=10)return -10;
  let area=contactArea(a,b);
  if(area>.018&&area<.94){
    // Only near the area threshold, refine BOTH curves. The stroke
    // shapes don't depend on the measurements made by the audit.
    a.fine??=contactOutline(a.path,false,.00009);
    b.fine??=contactOutline(b.path,false,.00009);
    area=contactArea(a.fine,b.fine);
  }
  if(area>0)return area;
  let distance2=100;
  for(const h of [a,b]){
    const q=h===a?b:a;
    for(let i=1;i<h.x.length;i++){
      const x=h.x[i],y=h.y[i];
      if(x<q.ax-10||x>q.bx+10||y<q.ay-10||y>q.by+10)continue;
      for(let j=1;j<q.x.length;j++){
        const p=q.x[j-1],r=q.y[j-1],u=q.x[j],v=q.y[j];
        if(Math.max(Math.min(p,u)-x,x-Math.max(p,u),Math.min(r,v)-y,y-Math.max(r,v))>=10)continue;
        const dx=u-p,dy=v-r;
        const t=clamp(((x-p)*dx+(y-r)*dy)/(dx*dx+dy*dy||1),0,1);
        distance2=Math.min(distance2,(p+t*dx-x)**2+(r+t*dy-y)**2);
      }
    }
  }
  return -Math.sqrt(distance2);
}
function contactPass(want,have){
  if(Math.abs(want-have)<.001)return true;
  if(want>.25)return have>=Math.max(.65,want*.31);
  if(want<0)return have<=want*.48;
  return have<=.12;
}
function contactPair(main,end){
  const paths=joined(main,end);
  return [contactOutline(paths,false),contactOutline(paths,true)];
}
function contactTest(design){
  const prior=design.parts.map(p=>contactPair(p.main,p.end));
  const fixed=Array(prior.length).fill(null);
  const original=new Map();
  function safe(layer,pair){
    for(let j=0;j<prior.length;j++){
      if(j===layer)continue;
      const index=Math.min(layer,j)*prior.length+Math.max(layer,j);
      let want=original.get(index);
      if(!want){
        want=prior[layer].map((a,g)=>contactLevel(a,prior[j][g]));
        original.set(index,want);
      }
      // Test the original as well, so individual edits are reversible.
      for(let g=0;g<2;g++){
        if(!contactPass(want[g],contactLevel(pair[g],prior[j][g])))return false;
        if(fixed[j]&&!contactPass(want[g],contactLevel(pair[g],fixed[j][g])))return false;
      }
    }
    return true;
  }
  return {fixed,safe};
}
function keepContacts(design,pen,h,raw,options={},policy="preserve"){
  if(!design.cuts.length)return design;
  if(design.native)return keepPrinted(design,pen,h,raw,options,policy);
  const {fixed,safe}=contactTest(design);
  const recheck=[];
  const order=design.cuts.map((_,i)=>i);
  for(const i of order){
    const cut=design.cuts[i];
    // A locally learned serif or vertical return can move in ways
    // the residual pen cannot express. Keep each independently editable.
    if(!cut.seed&&policy==="preserve"&&raw.variants?.[i]&&pen.firstProof){
      const mark=raw[1][i];
      for(const candidate of raw.variants[i]){
        if(!plausibleArc(candidate,queryFor(mark,0),cut.base))continue;
        const next=splice(mark,candidate,cut.main);
        const proposed=contactPair(cut.main,next.alt);
        if(!safe(cut.layer,proposed))continue;
        Object.assign(cut,next,{reason:cut.kind===3?"return":"serif"});
        fixed[cut.layer]=proposed;
        break;
      }
      if(fixed[cut.layer])continue;
    }
    if(!cut.ok)continue;
    const pair=contactPair(cut.main,cut.alt);
    if(safe(cut.layer,pair))fixed[cut.layer]=pair;
    else recheck.push(i);
  }
  for(const i of recheck){
    const cut=design.cuts[i];
    cut.ok=false;
    cut.reason="contact";
    if(policy==="filter")continue;
    const threshold=options.threshold??.57;
    if(tipsData.aim&&policy!=="retry"&&pressToFit(cut,raw[1][i],pen,h,threshold,safe,fixed))continue;
    const seed=cut.seed||((i+1)*1849+Math.round(cut.f[0]*91+cut.f[1]*359));
    // Fixed, repeatable latent draws for the same letter and same
    // hand. No search against held-out target outlines is possible.
    const n=options.tries??5;
    const queries=Array.from({length:n},(_,k)=>queryFor(raw[1][i],
      (seed+Math.imul(0x9e3779b9,k+1))>>>0||1));
    const values=pen.infer(h,queries,8);
    const output=pen.polish(h,queries,values,threshold);
    for(const proposal of output){
      if(!proposal.ok)continue;
      const next=splice(raw[1][i],proposal,cut.main);
      const pair=contactPair(cut.main,next.alt);
      if(!safe(cut.layer,pair))continue;
      Object.assign(cut,next,{reason:"redrawn",base:values[output.indexOf(proposal)]});
      fixed[cut.layer]=pair;
      break;
    }
  }
  if(pen.firstProof&&policy==="preserve")checkEdgeProof(design,pen,h,raw,options);
  return design;
}

function reachMoves(kind){
  const motions=[];
  // Seek first in a small neighbourhood in the local stroke frame.
  // For a vertical hook, the transverse coordinate is the return.
  for(const r of [5,13,25,42,60]){
    const l=kind===3?1.14:1,d=kind===3?.58:1;
    motions.push([0,l*r],[0,-l*r],[d*r,0],[-d*r,0]);
    for(const a of [-.7,.7])for(const b of [-.7,.7])motions.push([a*d*r,b*l*r]);
  }
  return motions;
}
function pressToFit(cut,mark,pen,hand,threshold,safe,fixed){
  const query=queryFor(mark,0),moves=reachMoves(cut.kind);
  for(let i=0;i<moves.length;i+=8){
    const batch=moves.slice(i,i+8),n=batch.length,queries=Array(n).fill(query);
    const values=pen.redirect(queries,Array(n).fill(cut.base),batch);
    const output=pen.polish(hand,queries,values,threshold);
    for(let j=0;j<n;j++){
      if(!output[j].ok)continue;
      const next=splice(mark,output[j],cut.main);
      const pair=contactPair(cut.main,next.alt);
      if(!safe(cut.layer,pair))continue;
      Object.assign(cut,next,{reason:"aimed",motion:batch[j],base:values[j]});
      fixed[cut.layer]=pair;
      return true;
    }
  }
  return false;
}

// Manual adjustments are applied last, after locking the other strokes.
// A manual request may intentionally touch another stroke. Flag this in
// the editor without silently reselecting any of the other terminals.
function manualGuides(plan,hand,raw,change,threshold,tool=pen){
  const cuts=plan.cuts.map(t=>({...t}));
  const changed=[];
  for(let i=0;i<cuts.length;i++){
    const item=change[i],cut=cuts[i];
    if(!item||item.off)continue;
    const [dx,dy]=item.shift||[0,0];
    if(!dx&&!dy&&!item.seed)continue;
    const q=queryFor(raw[1][i],item.seed);
    let start=item.seed?tool.infer(hand,[q],8)[0]:cut.base;
    let points=start;
    if(dx||dy){
      const [a,b]=axes[cut.kind];
      points=tool.redirect([q],[start],[[dx*a+dy*b,dy*a-dx*b]])[0];
    }
    const result=tool.polish(hand,[q],[points],threshold)[0];
    cut.manual=true;cut.moved=!!(dx||dy);cut.seed=item.seed;
    if(!result.ok){cut.rejected=true;continue}
    const choice=splice(raw[1][i],result,cut.main);
    Object.assign(cut,choice,{base:points,reason:"manual"});
    changed.push(i);
  }
  const draft={...plan,cuts};
  if(changed.length&&draft.native){checkManualPrinted(draft,changed,change);return draft}
  if(changed.length){
    const {fixed,safe}=contactTest(draft);
    for(const [i,t] of cuts.entries()){
      if(t.ok&&!change[i]?.off)fixed[t.layer]=contactPair(t.main,t.alt);
    }
    for(const i of changed){
      const cut=cuts[i];
      cut.warning=!safe(cut.layer,fixed[cut.layer]);
    }
  }
  return draft;
}
