"use strict";
// No character ID, guide, exemplar font name or pen engine is consulted
// when proposing possible cut locations on a continuous outline.
function candidatesForOutline(rings){
  const found=[],seen=new Set();
  let budget=0;
  for(const [layer,r] of rings.entries()){
    for(const [kind,axis] of axes.entries()){
      const uv=r.points.map(p=>localAxes(p,axis)),n=uv.length;
      for(let i=0;i<n;i++){
        if(uv[(i+n-1)%n][0]>=uv[i][0]||uv[(i+1)%n][0]>uv[i][0])continue;
        for(const [rank,depth] of depthMenu[kind].entries()){
          if(++budget>18000)throw Error("筆端の候補が多すぎます。");
          const t=cutInput(r,layer,kind,i,uv,depth);
          if(!t)continue;
          const key=keyForCut(t);
          if(seen.has(key))break;
          seen.add(key);
          const feat=readFeature(r,t);
          found.push({...t,rank,peak:r.points[i],...feat});
          break;
        }
      }
    }
  }
  return found;
}
function keyForCut(t){
  return [t.layer,t.kind,t.lo,t.hi].join("|");
}
function sharesOutline(a,b,n){
  if(a.layer!==b.layer)return false;
  const span=t=>(t.hi-t.lo+n)%n;
  return (b.lo-a.lo+n)%n<span(a)+1e-7||(a.lo-b.lo+n)%n<span(b)+1e-7;
}

// Follow each shoulder back into the retained contour. Curvature before
// the apparent terminal distinguishes a real sweep from a long side of
// an unrelated stroke that happens to project in the same direction.
function stemTrace(r,t,axis,origin,sign){
  const n=r.curves.length;
  const path=[ringPoint(r,t)];
  for(const jump of [0,n*sign]){
    for(let i=0;i<r.points.length;i++){
      const j=sign>0?i:r.points.length-1-i;
      const gap=(r.times[j]+jump-t)*sign;
      if(gap>0&&gap<n)path.push(r.points[j]);
    }
  }
  path.push(path[0]);
  const f=[];
  let index=1,s=0;
  for(const dist of [4,9,16,25,36,52,72,95,125,163,210,267,330,400]){
    let step=separation(path[index-1],path[index]);
    while(index+1<path.length&&s+step<dist){
      s+=step;index++;step=separation(path[index-1],path[index]);
    }
    const p=atPoint(path[index-1],path[index],clamp((dist-s)/(step||1),0,1));
    f.push(...localAxes(vectorTo(origin,p),axis).map(x=>x/(24+dist)));
  }
  return f;
}
function outlineFeature(rings,t,candidates){
  const r=rings[t.layer];
  const k=t.kind,axis=axes[k];
  const [x,y,d,w,a,b,c,e]=t.f;
  const meta=[+(k===0),+(k===1),+(k===2),+(k===3),(x-500)/320,(y-500)/320,(d-160)/60,(w-60)/60,
    (a-1)*2,b,(c-1)*2,e,(t.peak[0]-500)/360,(t.peak[1]-500)/360,t.rank/4,Math.log(1+rings.length)/3];
  const visible=[];
  for(let j=0;j<=96;j+=3)visible.push(t.arc[j][0]/200,t.arc[j][1]/120);
  const from=stemTrace(r,t.lo,axis,t.f,-1),to=stemTrace(r,t.hi,axis,t.f,+1);
  const rivals=[0,0,0,0,0,0];
  for(const q of candidates){
    if(t===q)continue;
    if(sharesOutline(t,q,r.curves.length)){
      rivals[q.kind]+=1;
      if(q.rank<t.rank)rivals[4]++;
    }
    if(q.layer===t.layer)rivals[5]+=.125;
  }
  const shape=meta.concat(visible,from,to,rivals).map(v=>clamp(v,-5,5));
  if(shape.length!==144)throw Error("候補の寸法が一致しません。");
  return shape;
}

function readSelector(buffer,architecture){
  const mean=new Float32Array(buffer,0,592),scale=new Float32Array(buffer,592*4,592);
  let start=592*8;
  const layers=architecture.map(([d,h,s])=>{
    const bias=new Float32Array(buffer,start,d);start+=4*d;
    const q=new Int16Array(buffer,start,h*d);start+=2*h*d;
    const weight=Float32Array.from(q,w=>w*s);
    return {bias,weight,d,h};
  });
  if(start!==buffer.byteLength)throw Error("先端の選択器を読み取れません。");
  return x=>{
    if(x.length!==592)throw Error("輪郭と候補の寸法が異なります。");
    let v=Float32Array.from(x,(u,i)=>clamp((u-mean[i])*scale[i],-5,5));
    for(const {bias,weight,d,h} of layers){
      if(v.length!==h)throw Error("候補を選択できません。");
      const next=new Float32Array(d);
      for(let i=0;i<d;i++){
        let z=bias[i],at=i*h;
        for(let j=0;j<h;j++)z+=weight[at+j]*v[j];
        next[i]=d===1?1/(1+Math.exp(-z)):z/(1+Math.exp(-z));
      }
      v=next;
    }
    return v[0];
  };
}
function locateTips(rings,model){
  const candidates=candidatesForOutline(rings);
  if(candidates.length>256)throw Error("輪郭が複雑で候補を絞れません。");
  for(const t of candidates){
    t.ink=observeCut(rings,t);
    t.confidence=model.score(outlineFeature(rings,t,candidates).concat(t.ink));
    t.auto=t.confidence>=model.cut[t.kind];
    if(!Number.isFinite(t.confidence))throw Error("輪郭を読み取れません。");
  }
  candidates.sort((a,b)=>b.confidence-a.confidence);
  const sites=[];
  for(const t of candidates){
    if(!t.auto)continue;
    if(sites.some(v=>sharesOutline(v,t,rings[v.layer].curves.length)||separation(t.mid,v.mid)<55))continue;
    sites.push(t);
  }
  return {sites,candidates};
}
