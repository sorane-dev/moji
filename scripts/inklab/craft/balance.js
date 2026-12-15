// Estimate a separating direction from the old convex support.  The
// original eyelets and interlocking strokes use the distance-based fit.
function penRange(paths){
  let x=1e4,y=1e4,u=-1e4,v=-1e4;
  for(const p of paths){x=Math.min(x,p.ax);y=Math.min(y,p.ay);u=Math.max(u,p.bx);v=Math.max(v,p.by)}
  return [(u+x)*.5,(y+v)*.5,clamp((u-x-152)*.064,0,23),clamp((v-y-152)*.064,0,23)];
}
function support(paths,a,b){
  let z=-1e5;
  for(const p of paths){
    for(let i=0;i<p.x.length;i++)z=Math.max(z,p.x[i]*a+p.y[i]*b);
  }
  return z;
}
function separate(one,two,axis){
  function separation(x,y){
    return -support(one,x,y)-support(two,-x,-y);
  }
  let dir=0,d=-1e10;
  const check=theta=>{
    const z=separation(Math.cos(theta),Math.sin(theta));
    if(z>d){dir=theta;d=z}
  };
  for(let i=0;i<24;i++)check(i*Math.PI/12);
  if(axis[0]||axis[1])check(Math.atan2(axis[1],axis[0]));
  let step=Math.PI/12;
  for(let j=0;j<5;j++){
    step*=.5;const prev=dir;
    check(prev-step);check(prev+step);
  }
  return [d,Math.cos(dir),Math.sin(dir)];
}
function relaxInk(start,first,end,initial,gain,motion=26){
  const n=first.length,rows=[],ranges=end.map(penRange);
  function constraint(a,b,indices){
    const length=Math.hypot(...a);
    if(length<1e-7)return;
    rows.push([indices,a.map(x=>x/length),b/length,0]);
  }
  for(let i=0;i<n;i++)for(let j=0;j<i;j++){
    const u=first[i],v=first[j],p=end[i],q=end[j];
    if(u.every(h=>v.every(w=>gapBound(h,w)>154)))continue;
    const ref=strokeLevels(start[i].hits,start[j].hits);
    if((ref[0]>.25)!==(ref[1]>.25)){
      for(const a of [i,j])constraint([1],-1,[5*a]);
      continue;
    }
    const ids=[0,1,2,3,4].map(k=>5*i+k).concat([0,1,2,3,4].map(k=>5*j+k));
    const old=clearance(u,v),goal=clearance(p,q);
    const open=ref[0]<=.25;
    if(open){
      const [gap,x,y]=separate(u,v,old.slice(1));
      if(gap>-3){
        const left=support(p,x,y),right=support(q,-x,-y);
        const rest=clamp(gap*.9+3,8,19);
        if(left+right<-2*motion-rest-30)continue;
        function side(f,g,m,a,b,s){
          const [cx,cy,dx,dy]=ranges[m];
          const scale=v=>v>0?v/(v/.064+152)*2:0;
          const A=scale(dx)*a,B=scale(dy)*b;
          const cxGain=support(g,a-A,b)+cx*A-s;
          const cyGain=support(g,a,b-B)+cy*B-s;
          return [s-support(f,a,b),motion*a,motion*b,cxGain,cyGain];
        }
        constraint(side(u,p,i,x,y,left).concat(side(v,q,j,-x,-y,right)),-rest-left-right,ids);
        continue;
      }
    }
    const s=old[0],t=goal[0],sign=open?1:-1;
    const margin=open?Math.max(Math.min(s*.97-2,-6),-19):Math.min(Math.max(5,s*.4),10);
    const a=clearance(u,q)[0],b=clearance(p,v)[0];
    if(Math.max(...[s,t,a,b].map(x=>sign*(x-margin))) < -2*motion)continue;
    const [,dx,dy]=s<0?old:t<0?goal:[0,0,0];
    const l=(t-a+b-s)*.5,r=(t-b+a-s)*.5;
    constraint([l,dx*motion,dy*motion,0,0,r,-dx*motion,-dy*motion,0,0].map(x=>x*sign),
      (margin-s-l-r)*sign,ids);
  }
  corridorKeep(first,end,initial,motion,constraint,gain);
  for(let i=0;i<n*5;i++){
    constraint([1],i%5===0?0:1,[i]);constraint([-1],i%5>=3?0:1,[i]);
  }
  const z=new Float64Array(n*5);
  for(let pass=0;pass<60;pass++){
    let high=0;
    for(const row of rows){
      const [index,a,b,dual]=row;
      let step=-b;
      for(let i=0;i<a.length;i++)step+=a[i]*z[index[i]];
      step=Math.max(-dual,step);
      if(Math.abs(step)<1e-5)continue;
      for(let i=0;i<a.length;i++)z[index[i]]-=step*a[i];
      row[3]+=step;high=Math.max(high,Math.abs(step));
    }
    if(high<.0001)break;
  }
  return first.map((_,i)=>{
    const [cx,cy,mx,my]=ranges[i],p=5*i;
    const scale=v=>v>0?v/(v/.064+152)*2:0;
    return [clamp(z[p]+1,0,1),clamp(z[p+1],-1,1)*motion,clamp(z[p+2],-1,1)*motion,
      cx,cy,clamp(z[p+3],0,1)*scale(mx),clamp(z[p+4],0,1)*scale(my)];
  });
}
