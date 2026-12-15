"use strict";
const larkCache=new WeakMap();
function larkAim(item,sheet,model){
  if(!larkCache.has(sheet)){
    const floor=[1,1,4,2,1,3,.8,8,.8,8,6,6];
    const mean=floor.map((_,j)=>sheet.list.reduce((s,r)=>s+r[27+j],0)/sheet.list.length);
    const sd=floor.map((f,j)=>Math.max(f,Math.sqrt(sheet.list.reduce((s,r)=>s+(r[27+j]-mean[j])**2,0)/sheet.list.length)));
    larkCache.set(sheet,{mean,sd});
  }
  const {mean,sd}=larkCache.get(sheet);
  const pose=craftMLP(item.cue,model).map((v,j)=>mean[j]+sd[j]*2.85*Math.tanh(v/2.85));
  // Select curvature and endpoint tangents separately from the position.
  const logs=sheet.list.map(t=> {
    let z=Math.abs(t[4]-item.cue[4])*4+Math.abs(t[5]-item.cue[5])*.65;
    for(const j of [0,1,7,9])z+=Math.abs(t[27+j]-pose[j])/sd[j]*.315;
    return -z;
  });
  const m=Math.max(...logs),w=logs.map(x=>Math.exp(x-m)),s=w.reduce((a,b)=>a+b);
  return {pose,arcs:{list:sheet.list,weights:w}};
}
// Preserve the direction of straight stems and the level of both
// sides of a bowl. Uniform rotation of the chord makes long letters
// wavy and can almost close the white of a narrow rising tip.
function larkProfile(i,a,b,sheet){
  const size=vectorTo(a,b),len=separation(a,b);
  if(len<3)return;
  const data=[];
  for(const [j,r]of sheet.list.entries()){
    const chord=r.slice(141+2*i,143+2*i);
    const axis=capUnit([0,0],chord);
    const source=r.slice(39+17*i,56+17*i);
    if(!axis)continue;
    const scale=size.map((v,k)=>v/chord[k]);
    let weight=sheet.weights[j];
    if(i!==3&&i!==2){
      if(scale.some(x=>x<=.055||x>6))continue;
      weight*=Math.exp(-Math.abs(Math.log(scale[0]/scale[1]))*.85);
    }
    if(i===2||i===3){
      const c=capUnit(a,b);
      const path=[a],ts=[];
      for(let j=0;j<3;j++)path.push(capPlus(a,capRotate(source.slice(1+2*j,3+2*j),size)));
      path.push(b);
      for(let j=0;j<=4;j++)ts.push(capRotate(source.slice(7+2*j,9+2*j),c));
      data.push({weight,path,ts});
      continue;
    }
    const affine=p=>p.map((v,k)=>v*scale[k]);
    const ts=[],path=[a];
    for(let j=0;j<3;j++)path.push(capPlus(a,affine(capRotate(source.slice(1+2*j,3+2*j),chord))));
    path.push(b);
    for(let j=0;j<=4;j++){
      const d=capRotate(source.slice(7+2*j,9+2*j),axis);
      const v=capUnit([0,0],affine(d));
      if(!v)return;
      ts.push(v);
    }
    data.push({weight,path,ts});
  }
  if(!data.length)return;
  const sum=data.reduce((s,v)=>s+v.weight,0);
  const mean=(field,j)=>[0,1].map(k=>data.reduce((s,v)=>s+v.weight*v[field][j][k],0)/sum);
  const path=[a],ts=[];
  for(let j=1;j<4;j++)path.push(mean("path",j));
  path.push(b);
  for(let j=0;j<=4;j++){
    const d=capUnit([0,0],mean("ts",j));
    if(!d)return;
    ts.push(d);
  }
  return {path,ts};
}
function larkBowl(points,arcs,style){
  const paths=[],dirs=[];
  for(let i=0;i<6;i++){
    const p=larkProfile(i,points[i],points[i+1],arcs);
    if(!p)return;
    paths.push(p.path);dirs.push(p.ts);
  }
  dirs[0][0]=[0,1];dirs[5][4]=[0,-1];
  for(let j=1;j<6;j++){
    const a=dirs[j-1][4],b=dirs[j][0],u=capTurn(a,b);
    if(j===2&&style.length===3||(j===3||j===4)&&style!=="."){
      if(Math.abs(u)>2.79)return;
    }else{
      const mean=capUnit([0,0],capPlus(a,b));
      if(!mean||Math.abs(u)>1.54)return;
      dirs[j-1][4]=dirs[j][0]=mean;
    }
  }
  dirs[0][4]=dirs[1][0]=[1,0];
  dirs[4][4]=dirs[5][0]=[-1,0];
  const out=points[0].slice();
  for(const [i,pts]of paths.entries()){
    const d=dirs[i],base=capUnit(pts[0],pts[4]);
    if(pts.every((p,j)=>Math.abs(localAxes(vectorTo(pts[0],p),base)[1])<.27&&Math.abs(capTurn(d[j],base))<.04)){
      out.push(1,...pts[4]);continue;
    }
    for(let j=0;j<4;j++){
      const p=pts[j],q=pts[j+1],a=d[j],b=d[j+1],v=vectorTo(p,q),dist=separation(p,q);
      if(dist<.6||Math.max(Math.abs(capTurn(v,a)),Math.abs(capTurn(v,b)))>1.65)return;
      out.push(3,...capPlus(p,a,dist/3),...capPlus(q,b,-dist/3),...q);
    }
  }
  return out;
}
function larkHead(part){
  const layer=part.rings.reduce((m,r,j)=>Math.abs(r.area)>Math.abs(part.rings[m].area)?j:m,0);
  const main=part.rings[layer],{curves}=main;
  let l=-1,r=-1,u=14,v=11;
  for(const [j,s]of curves.entries()){
    if(s.length!==2||Math.abs(s[0][0]-s[1][0])>2)continue;
    const d=s[1][1]-s[0][1];
    if(d>u){u=d;l=j}
    if(-d>v){v=-d;r=j}
  }
  if(l<0||r<0)return;
  const outer=curves[l][0],inner=curves[r][1],width=inner[0]-outer[0];
  if(width<14||width>195||Math.abs(outer[1]-inner[1])>59)return;
  const head=ringInterval(main,r+1,l);
  return {layer,head,width,x:(inner[0]+outer[0])*.5,upper:Math.max(outer[1],inner[1])};
}
function larkLoop(item,top,pred,style,shrink,dx,flex){
  const {pose:f,arcs}=pred;
  const [w,h,g,inside,rx,ry,tx,ty,lx,ly,off,below]=f;
  const W=top.width+clamp(w-top.width,-39,52)*flex;
  const X=item.x+clamp(off,0,131)+dx;
  const y=Math.min(991,item.y+clamp(below,-37,138));
  const r=top.x+W*.5,a=top.x-W*.5,pivot=r+(X-r)*.402;
  const thick=clamp(h*(1-.27*(1-flex)),14,158),c=y-thick;
  if(X-r<91||X>1014||w<15||h<12||ty<54||lx<=tx+4||lx>X-r-23)return;
  const rise=y-ry,limit=style.length===3?rise-31:y-48;
  const upper=limit+(y-ty-limit)*shrink;
  const points=[[a,y-g],[pivot,y],[X-rx,rise],[X-tx,upper],[X-lx,upper+ty-ly],
                [pivot,c],[r,c-inside]];
  if(points[0][1]<top.upper+8||points[6][1]<top.upper+8||upper+ty-ly>c-22)return;
  if(style.length!==3)points[2][1]=Math.max(rise,upper+11);
  const p=larkBowl(points,arcs,style);
  if(!p)return;
  const head=transformArc(top.head,(u,v)=>[top.x+(u-top.x)*W/top.width,v]);
  return [...head,1,...p,1,head[0],head[1]];
}

function larkSimple(path){
  const {x,y}=path;
  for(let j=1;j<x.length;j++){
    const a=x[j-1],b=y[j-1],u=x[j]-a,v=y[j]-b;
    for(let k=j+2;k<x.length;k++){
      const p=x[k-1]-a,q=y[k-1]-b,m=x[k]-x[k-1],n=y[k]-y[k-1];
      const d=u*n-v*m;
      if(Math.abs(d)<1e-8)continue;
      const s=(p*n-q*m)/d,t=(p*v-q*u)/d;
      if(s>1e-6&&s<1-1e-6&&t>1e-6&&t<1-1e-6)return false;
    }
  }
  return true;
}
function larkReplace(lines,states,start,brush){
  const changes=[],book=brush?.risers;
  if(!book)return changes;
  for(const item of larkMap(lines)){
    const {i}=item,part=states[i];
    const top=larkHead(part);
    if(!top||part.labels.length||Math.abs(top.x-item.a)>101)continue;
    const pred=larkAim(item,book,brush.rise);
    const variants=[[1,0,1],[1,-15,1],[.78,-14,.89],[.75,0,.55],[.64,-26,.47],[.58,-34,.13]];
    for(const [n,t]of variants.entries()){
      const path=larkLoop(item,top,pred,book.style,...t);
      if(!path)continue;
      const paths=part.rings.map((r,j)=>j===top.layer?path:ringInterval(r,0,r.curves.length));
      const alt=pressPart(paths,i,lines[i][4]);
      if(alt.labels.length||!alt.hits[top.layer].every(larkSimple))continue;
      if(!capClear(states,start,i,alt))continue;
      states[i]=alt;
      changes.push([i,n,book.style]);break;
    }
  }
  return changes;
}
