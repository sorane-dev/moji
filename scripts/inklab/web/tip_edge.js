"use strict";
// Measurements of a complete end. Axis x points down the stem. Read the
// silhouette from five directions; no test glyph from a print is used.
function edgeDetails(points,f,slopes){
  const [,,d,w]=f;
  let low=0,high=0,far=-Infinity,top=Infinity,bottom=-Infinity;
  for(const [i,[x,y]] of points.entries()){
    if(y<top){top=y;low=i}
    if(y>bottom){bottom=y;high=i}
    far=Math.max(far,x);
  }
  let a=0,b=0,c=0;
  for(const [x,y] of points){
    const mass=Math.exp((x-far)/5);
    a+=mass;b+=mass*y;c+=mass*y*y;
  }
  const spread=Math.sqrt(Math.max(0,c/a-(b/a)**2));
  const profile=slopes.map(s=>{
    let max=-Infinity,val=0,denom=0;
    for(const [x,y] of points)max=Math.max(max,x+s*y);
    for(const [x,y] of points){
      const v=Math.exp((x+s*y-max)*.5);
      denom+=v;val+=v*y;
    }
    return val/denom/45;
  });
  return [(-top-w*.5)/36,(bottom-w*.5)/36,(far-d)/30,(far-points[low][0])/90,
    (far-points[high][0])/90,raisedArea(points,w)/2400,spread/20,...profile].map(v=>clamp(v,-5,5));
}

function denseReader(raw){
  const net=Object.create(null);
  for(const [name,[dims,data]] of Object.entries(raw.weights)){
    const w=new Float32Array(decode64(data).buffer);
    if(dims.reduce((n,k)=>n*k,1)!==w.length||!w.every(Number.isFinite))throw Error("筆端の学習値が壊れています。");
    net[name]=w;
  }
  function affine(id,x,swish=false){
    const wt=net[id+".weight"],bias=net[id+".bias"],n=bias.length;
    if(wt.length!==n*x.length)throw Error("筆端の入力の長さが違います。");
    const y=new Float32Array(n);
    let j=0;
    for(let i=0;i<n;i++){
      let v=bias[i];
      for(let t=0;t<x.length;t++)v+=x[t]*wt[j++];
      y[i]=swish?v/(1+Math.exp(-v)):v;
    }
    return y;
  }
  function norm(id,x){
    const wt=net[id+".weight"],bias=net[id+".bias"];
    let sum=0,squares=0;
    for(let i=0;i<x.length;i++){sum+=x[i];squares+=x[i]*x[i]}
    const mean=sum/x.length,scale=1/Math.sqrt(squares/x.length-mean*mean+.00001);
    return x.map((v,j)=>(v-mean)*scale*wt[j]+bias[j]);
  }
  return {net,affine,norm};
}
function edgeReader(raw){
  const {model,slopes}=raw,{net,affine,norm}=denseReader(raw);
  function learn({kind,f,g,goal,z,path,code,letter}){
    const key=[...shapeInput(kind,f),...z];
    const observed=edgeDetails(goal,g,slopes),tried=edgeDetails(path,f,slopes);
    const values=[...key,...shapeInput(kind,g),...code,...code.map((v,j)=>v-z[j]),
      ...observed,...observed.map((v,j)=>v-tried[j])];
    return {letter,kind,key,k:affine("key",key),v:affine("value.2",affine("value.0",values,true))};
  }
  function attention(u,key,anchors){
    const q=affine("query",u),n=q.length,tmp=new Float64Array(anchors.length);
    const out=new Float32Array(n);
    const penalty=anchors.map(a=>{
      let v=0;
      for(let i=0;i<key.length;i++)v+=(key[i]-a.key[i])**2;
      return .095*v;
    });
    for(let h=0;h<n;h+=16){
      let best=-Infinity,denom=0;
      for(let i=0;i<anchors.length;i++){
        let score=0;
        for(let j=h;j<h+16;j++)score+=q[j]*anchors[i].k[j];
        tmp[i]=score*.25-penalty[i];
        best=Math.max(best,tmp[i]);
      }
      for(let i=0;i<tmp.length;i++){tmp[i]=Math.exp(tmp[i]-best);denom+=tmp[i]}
      for(let i=0;i<tmp.length;i++){
        const w=tmp[i]/denom;
        for(let j=h;j<h+16;j++)out[j]+=w*anchors[i].v[j];
      }
    }
    const v=affine("combine",out);
    for(let i=0;i<u.length;i++)u[i]+=v[i];
  }
  function refine(source,prior,draft,anchors){
    const {f}=source,z=prior.code,old=draft.code;
    const input=new Float32Array(464);
    penInput(source,input,0);
    const photo=model.context?affine("photo.0",input.subarray(16),true):new Float32Array(32);
    const shape=edgeDetails(draft,f,slopes),desc=input.subarray(0,16);
    const u=affine("stem",[...desc,...photo,...z,...old.map((v,j)=>(v-z[j])*3),...shape]);
    if(model.use_sheet)attention(u,[...desc,...z],anchors);
    for(const start of ["adjust.0.f.","adjust.1.f."]){
      const v=affine(start+"3",affine(start+"1",norm(start+"0",u),true));
      for(let j=0;j<u.length;j++)u[j]+=v[j];
    }
    const diff=affine("head",norm("adjust.2",u)).map(Math.tanh);
    return old.map((v,i)=>{
      let a=0;
      for(let j=0;j<40;j++)a+=diff[j]*net.fade[j*40+i];
      return v+.32*a;
    });
  }
  return {learn,refine};
}

// Re-use the original 16-character coaching for horizontal strokes, then
// learn the remaining differences from all the weighted practice letters.
function edgePractice(raw,practice,h,controls,{adapt=true}={}){
  if(raw.revision!==1||raw.basis!==tipsData.basis||raw.press!==tipsData.pressure.sha)
    throw Error("筆端と太さのモデルの版が違います。");
  const reader=edgeReader(raw),pen=transferTool;
  const parent=practice.atWidth(h,controls.slice(0,16));
  const deck=controls.flatMap(([c,row])=>row[1].map(([,kind,f,ink])=>
    ({letter:tipsData.practice.letters.indexOf(c),kind,f,ink})));
  const examples=practice.examples(h);
  if(raw.script&&raw.sheet!==tipsData.practice.sha)throw Error("角の手本と筆端の手本が異なります。");
  const turns=h.joints||(raw.turns?.[h.id]&&readKnots(raw.turns[h.id],examples.length));
  const target=turns?examples.map((v,i)=>({...v,joint:turns[i]})):examples;
  const pairs=matchPractice(deck,target,true);
  if(!pairs.length)return parent;
  const queries=pairs.map(pair=>pair[0]);
  if(queries.length>256)throw Error("手本に含まれる筆端が多すぎます。");
  const first=pen.infer(h,queries);
  const rows=pairs.map(([q,{f:g,code,joint}],i)=>{
    const path=first[i],goal=pen.path(code,g[2],g[3]);
    return {...q,g,z:path.code,goal,code,path,joint};
  });
  const anchors=KINDS.map((_,k)=>rows.filter(r=>r.kind===k).map(r=>
    raw.model.use_sheet?reader.learn(r):{letter:r.letter}));
  const usable=anchors.map(a=>a.length>=4&&new Set(a.map(b=>b.letter)).size>=3);
  function calculate(x,y,queries,shift){
    return queries.map((q,i)=>{
      if(!usable[q.kind]||q.native)return y[i];
      const code=reader.refine(q,x[i],y[i],anchors[q.kind]);
      if(shift)for(let j=0;j<40;j++)code[j]+=shift[q.kind][j];
      if(!code.every(Number.isFinite))throw Error("筆端の調整に失敗しました。");
      return pen.path(code,q.f[2],q.f[3]);
    });
  }
  const trial=Object.create(parent);
  const estimates=calculate(first,parent.infer(h,queries),queries,null);
  rows.forEach((r,i)=>{r.estimate=estimates[i]});
  const offset=adapt?fitEdges(pen,rows,new Float32Array(decode64(raw.weights.fade[1]).buffer),raw.slopes):null;
  trial.infer=(target,list,steps=0)=>{
    const orig=parent.infer(target,list,steps);
    if(!orig.length||target!==h)return orig;
    return calculate(pen.infer(h,list,steps),orig,list,offset);
  };
  trial.firstProof=parent;
  trial.sheet={count:anchors.map(a=>a.length),usable,offset};
  if(raw.script&&turns)applyKnotPen(trial,h,raw,rows);
  return trial;
}

// Rounding may change a near contact even after all terminal choices
// were tested. Uniform scaling preserves topology, but ink measured in
// fixed font units shrinks by s². Verify both before keeping the revision.
function edgeFrameRisk(plan){
  const shapes=strokePaths(plan,()=>true),tags=plan.parts.map(p=>p.stroke);
  const bounds=printBounds(shapes);
  if(Math.max(bounds[2]-bounds[0],bounds[3]-bounds[1])<=979)return false;
  const place=printPlacement(shapes,tags);
  if(place[3])return true;
  const scale2=place[0]**2,limit=.25/scale2;
  const ink=shapes.map(s=>contactOutline(s,false));
  const maxima=new Map();
  for(let i=0;i<ink.length;i++)for(let j=0;j<i;j++){
    if(tags[i]===tags[j]||gapBound(ink[i],ink[j])>.5)continue;
    const key=Math.min(tags[i],tags[j])+"/"+Math.max(tags[i],tags[j]);
    const known=maxima.get(key)||0;
    if(known>limit+.015)continue;
    let area=contactArea(ink[i],ink[j]);
    if(area>.035&&area<limit+.35){
      const a=ink[i],b=ink[j];
      a.precise??=contactOutline(a.path,false,.0000004);
      b.precise??=contactOutline(b.path,false,.0000004);
      area=contactArea(a.precise,b.precise);
    }
    if(area>known)maxima.set(key,area);
  }
  for(const v of maxima.values())if(v>.249&&v*scale2<.252)return true;
  return false;
}
// If the shaft still fits but both pens would force an unsafe scale,
// keep original ends at the outer edge, checking after each change.
// The contact check tests every candidate against its unmodified neighbours.
function fitOriginalEnds(plan){
  const {parts}=plan,cuts=plan.cuts.map(t=>({...t}));
  const [a,b,c,d]=printBounds(strokePaths(plan,()=>false));
  const order=[];
  for(const t of cuts){
    if(!t.ok)continue;
    const [l,u,r,v]=printBounds([t.alt]);
    const extra=Math.max(a-l,b-u,r-c,v-d);
    if(extra>0)order.push({t,extra});
  }
  for(const {t}of order.sort((x,y)=>y.extra-x.extra)){
    t.ok=false;t.reason="boundary";
    if(!edgeFrameRisk({parts,cuts})){
      plan.cuts=cuts;
      return true;
    }
  }
  return false;
}
function checkEdgeProof(plan,tool,h,raw,options){
  if(!edgeFrameRisk(plan))return;
  const old=designSlots(tool.firstProof,h,raw,[],options.threshold??.57);
  keepContacts(old,tool.firstProof,h,raw,options);
  if(edgeFrameRisk(old)){
    if(raw.variants&&fitOriginalEnds(plan))return;
    plan.checkPlacement=true;
    return;
  }
  plan.parts=old.parts;
  plan.cuts=old.cuts;
  for(const cut of plan.cuts)if(cut.ok)cut.reason="placement";
  plan.priorPlacement=true;
}
