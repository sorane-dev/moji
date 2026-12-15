"use strict";
// Per-span neural decoder. A row can only see its two nearest neighbours,
// the common letter context, and the practice sheet used for this pen.
function jointDecoder(script,slopes){
  const {net,affine,norm}=denseReader(script);
  function adjust(query,path,route){
    const x=new Float32Array(464);
    penInput(query,x,0);
    const form=Array.from(x.subarray(0,16)),photo=affine("photo.0",x.subarray(16),true);
    const state=[...form,...photo,...path.code,...edgeDetails(path,query.f,slopes)];
    const context=affine("stem.2",affine("stem.0",state,true));
    const span=route.map(r=>{
      const dx=r[2]-r[0],dy=r[3]-r[1];
      return new Float32Array([...r,dx,dy,Math.hypot(dx,dy)]
        .map((x,j)=>clamp((x-net.offset[j])/net.scale[j],-5,5)));
    });
    const empty=new Float32Array(21),row=new Float32Array(63);
    return span.map((v,i)=>{
      row.set(span[i-1]||empty,0);row.set(v,21);row.set(span[i+1]||empty,42);
      const h=affine("route",row);
      for(let j=0;j<h.length;j++)h[j]+=context[j];
      for(const line of ["hidden.0.f.","hidden.1.f."]){
        const a=affine(line+"3",affine(line+"1",norm(line+"0",h),true));
        for(let j=0;j<h.length;j++)h[j]+=a[j];
      }
      return affine("head",norm("hidden.2",h)).map(Math.tanh);
    });
  }
  return adjust;
}

function drawSpans(route,f,actions){
  const base=[0,f[3]*.5],end=[0,-f[3]*.5];
  const u=[f[4],f[5]],v=[f[6],f[7]];
  const n=route.length,points=[base];
  const direct=(a,b,t)=>[a[0]+b[0]*t,a[1]+b[1]*t];
  function anchor(p,q,d){
    return direct(q,d,Math.max(3,(p[0]-q[0])*d[0]+(p[1]-q[1])*d[1]));
  }
  for(let j=0;j<n-1;j++){
    const a=actions[j],r=route[j];
    let p=[r[2]+27*a[0],r[3]+27*a[1]];
    if(!j&&r[8])p=anchor(p,base,u);
    if(j===n-2&&route[j+1][8])p=anchor(p,end,v);
    points.push(p);
  }
  points.push(end);
  const spans=[];
  for(let j=0;j<n;j++){
    const p=points[j],q=points[j+1],r=route[j],a=actions[j],line=!!r[8];
    const x=q[0]-p[0],y=q[1]-p[1],d=Math.hypot(x,y);
    if(!(d>=1.6))return null;
    const rotate=t=>[(x*Math.cos(t)-y*Math.sin(t))/d,(x*Math.sin(t)+y*Math.cos(t))/d];
    const left=line?rotate(0):!j?u:rotate(r[4]+.48*a[2]);
    const right=line?rotate(0):j===n-1?[-v[0],-v[1]]:rotate(r[5]+.48*a[3]);
    const steps=[0,1].map(i=>d*clamp(r[6+i]+.25*a[4+i],.055,.96));
    spans.push({p,q,left,right,line,steps,d,sign:r[11]});
  }
  for(let j=0;j+1<n;j++){
    const prior=spans[j],next=spans[j+1],a=prior.right,b=next.left;
    if(!prior.sign){
      const dx=a[0]+b[0],dy=a[1]+b[1],len=Math.hypot(dx,dy);
      if(len<.2)return null;
      prior.right=next.left=[dx/len,dy/len];
    }else{
      const turn=Math.atan2(a[0]*b[1]-a[1]*b[0],a[0]*b[0]+a[1]*b[1])*prior.sign;
      if(turn<.18||turn>3.05)return null;
    }
  }
  const path=base.slice(),knots=[];
  let dist=0;
  for(const {q,left,right,line,steps,d,p,sign} of spans){
    if(line)path.push(1,...q);
    else{
      const a=direct(p,left,steps[0]),b=direct(q,right,-steps[1]);
      path.push(3,...a,...b,...q);
    }
    dist+=d;
    if(sign)knots.push([dist,...q]);
  }
  for(const v of knots)v[0]*=96/dist;
  return {path,knots,segments:n,ok:true,ordered:true};
}

// This local test precedes the full, independent inter-stroke check.
// Reject crossings, double-backs through the seam and extreme excursions.
function plausibleArc(p,query,points){
  if(!p||!p.path.every(Number.isFinite))return false;
  const a=outlineChain(p.path,false,.12);
  const ends=points.map(t=>t[1]);
  if(a.ax<-.05||a.bx<query.f[2]-68||a.bx>query.f[2]+68||
    a.ay<Math.min(...ends)-70||a.by>Math.max(...ends)+70)return false;
  if(!chainGap(a,a))return false;
  const world=transformArc(p.path,putBack([null,query.kind,query.f]));
  const grid=outlineChain(world,true,.12);
  return chainGap(grid,grid)>0;
}

function applyKnotPen(trial,h,raw,rows){
  const rules=KINDS.map((_,k)=>knotFit(rows.filter(v=>v.kind===k),raw.slopes));
  const draw=jointDecoder(raw.script,raw.slopes);
  const classic=trial.polish.bind(trial);
  const revise=rules.map(r=>r&&knotRetouch(r,trial,h,draw,raw.slopes));
  trial.sheet.programs=rules;
  trial.polish=(target,queries,points,threshold=.57,inspect=false)=>{
    if(inspect||threshold>1||target!==h)return classic(target,queries,points,threshold,inspect);
    const fallback=[];
    const output=queries.map((q,i)=>{
      const r=rules[q.kind],path=points[i];
      if(r&&!q.native&&path.code){
        const route=knotSpans(path,q.f,r,raw.slopes);
        const action=draw(q,path,route);
        if(revise[q.kind])revise[q.kind](q,path,action);
        const result=drawSpans(route,q.f,action);
        if(plausibleArc(result,q,path))return result;
      }
      fallback.push(i);
      return null;
    });
    if(fallback.length){
      const other=classic(target,fallback.map(i=>queries[i]),fallback.map(i=>points[i]),threshold);
      fallback.forEach((i,j)=>{output[i]={...other[j],ordered:false}});
    }
    return output;
  };
}

// Trial writing after the final decoder. On a raised or returning end
// the signed corners have a stable relation to the shaft. A sweep may
// expose either edge of its cut, so it uses the neural output directly.
function knotContext(query,path){
  const x=new Float32Array(464);
  penInput(query,x,0);
  const f=query.f,ys=path.map(t=>t[1]);
  let head=0,small=0,whole=0;
  for(let y=0;y<16;y++)for(let col=0;col<16;col++){
    const v=x[16+16*y+col];
    small+=v;
    if(y<6&&col>=5&&col<14)head+=v;
  }
  for(let j=272;j<336;j++)whole+=x[j];
  let vacant=0,empty=1;
  for(let col=13;col>=6;col--){
    let stamp=0;
    for(let y=5;y<11;y++)stamp+=x[16+16*y+col];
    empty*=1-clamp(stamp/6+.32,0,1);
    vacant+=empty;
  }
  return [(f[0]-500)/300,(f[1]-500)/300,f[2]/43,f[3]/15,(-Math.min(...ys)-f[3]/2)/26,
    (Math.max(...ys)-f[3]/2)/26,2*f[5],2*f[7],whole*3/64,small*3/256,vacant/3,head*3/54];
}

function knotRetouch(rule,trial,h,draw,slopes){
  const role=rule.observed[0].kind;
  if((role!==0&&role!==3)||rule.signature.length<3)return null;
  const samples=rule.observed,paths=trial.infer(h,samples);
  const x=[],y=[],letters=new Set();
  for(const [i,q] of samples.entries()){
    const {f,g,joint}=q,p=paths[i],route=knotSpans(p,f,rule,slopes);
    const proposal=drawSpans(route,f,draw(q,p,route));
    if(!proposal)continue;
    const shift=[];
    let count=0;
    for(const [j,sign] of rule.signs.entries())if(sign){
      const [,u,v]=joint.turns[count],[,a,b]=proposal.knots[count];
      shift.push(u-a+f[2]-g[2],v-b+.5*(f[3]-g[3])*rule.side[j]);
      count++;
    }
    letters.add(q.letter);x.push(knotContext(q,p));y.push(shift);
  }
  if(x.length<6||letters.size<4)return null;
  const {mu,bias,beta}=knotRegression(x,y,1.1);
  return (q,path,action)=>{
    const v=knotContext(q,path),motion=bias.slice();
    for(let i=0;i<v.length;i++)for(let j=0;j<motion.length;j++)motion[j]+=(v[i]-mu[i])*beta[i][j];
    let k=0;
    const offset=rule.signs.map(s=>s?[clamp(motion[k++],-22,22),clamp(motion[k++],-22,22)]:[0,0]);
    for(let i=0;i<offset.length;i++){
      for(let j=0;j<2;j++){
        const d=rule.signs[i]?offset[i][j]:((offset[i-1]?.[j]||0)+(offset[i+1]?.[j]||0))*.5;
        action[i][j]+=d/27;
      }
    }
  };
}
