"use strict";
// Only the broad, three-cornered vertical hook gets this alternate
// outline. Other tips retain the corner-aware pen after resizing.
function quillPose(f,goal){
  const [d,w,t]=capPose(f),[thick,tilt]=goal;
  if(w<12||w>224||thick<8||Math.abs(t-tilt)>.88||Math.abs(t)>.995)return;
  const ratio=clamp(w/thick,.56,1.75),p=[[0,w*.5]];
  const max=Math.max(goal[3],goal[5],goal[7]);
  for(let j=0;j<3;j++){
    const x=d+(goal[3+2*j]-max)*ratio**.22;
    const y=goal[4+2*j]*ratio**.12;
    if(x<2||x>d+.1||Math.abs(y)>369)return;
    p.push([x,y]);
  }
  p.push([0,-w*.5]);
  if(p[2][0]-p[1][0]<5||p[1][1]<w*.65||p[2][1]<w*.68)return;
  return p;
}
function quillPath(f,goal,form){
  const n=3,anchors=quillPose(f,goal);
  if(!anchors)return;
  let len=0,last;
  const knots=[],path=anchors[0].slice();
  for(let j=0;j<=n;j++){
    const a=anchors[j],b=anchors[j+1],u=capUnit(a,b),v=vectorTo(a,b);
    if(!u||separation(a,b)<3.75)return;
    const src=form.slice(j*17,j*17+17);
    const points=[a],dir=[];
    for(let m=0;m<3;m++)points.push(capPlus(a,capRotate(src.slice(1+m*2,3+m*2),v)));
    points.push(b);
    for(let m=0;m<=4;m++){
      const t=capUnit([0,0],src.slice(7+2*m,9+2*m));
      if(!t)return;
      dir.push(capRotate(t,u));
    }
    if(j===0)dir[0]=[f[4],f[5]];
    if(j===n)dir[4]=[-f[6],-f[7]];
    if(j){
      const angle=capTurn(last,dir[0]);
      if(angle>-.25||angle< -2.91)return;
      knots.push([len,...a]);
    }
    last=dir[4];
    if(points.every((p,t)=>Math.abs(localAxes(vectorTo(a,p),u)[1])<.144&&Math.abs(capTurn(dir[t],u))<.016)){
      len+=separation(a,b);path.push(1,...b);continue;
    }
    for(let t=0;t<4;t++){
      const p=points[t],q=points[t+1],d=separation(p,q),axis=capUnit(p,q);
      if(!axis||d<.48||Math.abs(capTurn(dir[t],axis))>1.54||Math.abs(capTurn(dir[t+1],axis))>1.54)return;
      path.push(3,...capPlus(p,dir[t],d/3),...capPlus(q,dir[t+1],-d/3),...q);
      len+=d;
    }
  }
  return {path,knots:knots.map(([s,x,y])=>[96*s/len,x,y]),ordered:true,segments:n+1,ok:true};
}

function quillPlans(lines,row,brush,ledger){
  const s=brush.quills?.[3];
  if(s?.n!==3||s.list.reduce((t,v)=>t+v[44],0)<90*s.list.length)return ledger;
  for(const [idx,[layer,k,f]]of row[1].entries()){
    if(k!==3)continue;
    const item=quillSignal(lines,row[0][layer][0]);
    if(item?.k!==k)continue;
    const pose=quillAim(item,f[2],s,brush.taper);
    const t=quillPath(f,pose,quillCompare(s,pose,f[2]));
    if(t)ledger[idx]=[t];
  }
  return ledger;
}
function quillContour(part,item,goal,s,weight,travel,turn){
  const {k}=item,f=part.labels[0].f;
  const [u,v]=axes[k],d=f[2],w=f[3];
  const [width,tilt]=goal;
  if(w<12||width<11||w>203||width>185)return;
  const origin=f.slice(0,2);
  const far=localAxes([item.x+goal[9]-f[0],item.y+goal[10]-f[1]],axes[k]);
  const ox=clamp(far[0]-d,-42,48)*travel;
  const c=k===3?0:(goal[4]+goal[2*s.n+2])*.5;
  const oy=clamp(far[1]-c,-55,55)*turn;
  const scale=clamp(width/w-1,-.36,1.03)*weight;
  const t=.5*(f[5]/f[4]+f[7]/f[6]);
  if(!Number.isFinite(t)||Math.abs(t)>1.55)return;
  const len=item.cue[12]*500;
  if(len<d+26)return;
  if(k===3){
    const y0=f[1]+d-len;
    const angle=clamp((f[7]/f[6]),-.13,.13);
    // A vertical shaft must stay ruled. In the frame pointing down,
    // local y is leftward. Stretch the stroke as a whole.
    const shift=clamp(oy,-11,11)*.54;
    const length=clamp(ox/len,-.06,.08);
    const sw=clamp(scale,-.26,.34);
    return (a,b)=>[
      a-shift+(a-origin[0]+angle*(b-origin[1]))*sw,
      b+(b-y0)*length
    ];
  }
  const before=clamp(len-d-8,46,318);
  return (a,b)=>{
    const [x,y]=localAxes([a-origin[0],b-origin[1]],axes[k]);
    const b0=clamp(1+x/before,0,1),r=b0*b0*(3-2*b0);
    const dx=r*ox;
    const dy=r*(oy+scale*(y-t*clamp(x,-116,d)));
    return [a+u*dx-v*dy,b+v*dx+u*dy];
  };
}
function quillAdjust(lines,states,start,brush,extent){
  const changes=[];
  const [dw=.77,dx=.42,dy=.4]=brush.gain.slice(6);
  if(!brush.quills)return changes;
  for(const item of quillMap(lines)){
    const {i,k}=item,part=states[i],s=brush.quills[k];
    if(!s||part.labels[0]?.kind!==k)continue;
    const f=part.labels[0].f,goal=quillAim(item,f[2],s,brush.taper);
    const paths=part.rings.map(r=>ringInterval(r,0,r.curves.length));
    for(const [h,[w,x,y]]of [[1,1,1],[1,0,0],[.55,.65,.6],[.36,0,0]].entries()){
      const move=quillContour(part,item,goal,s,dw*w*extent,dx*x*extent,dy*y*extent);
      if(!move)break;
      const loops=paths.map(p=>transformArc(p,move));
      const result=pressPart(loops,i,lines[i][4]);
      if(result.labels.length!==1||result.labels[0].kind!==k||
        Math.abs(f[2]-result.labels[0].f[2])>1.5)continue;
      if(!result.hits[result.labels[0].layer].every(larkSimple))continue;
      if(!capClear(states,start,i,result))continue;
      states[i]=result;changes.push([i,h]);break;
    }
  }
  return changes;
}
