"use strict";
// A variable-length record from a print contour, measured before the
// low-rank projection. Keep row order including empty and unsupported arcs.
function knotRecord({turns,line}){
  if(turns.length>6)return [0,0];
  const loc=[0,...turns.map(t=>t[0]),96];
  const parts=loc.slice(1).map((s,i)=>{
    let score=0,n=0;
    for(let t=0;t<96;t++)if(t+.5>=loc[i]&&t+.5<s){score+=line[t];n++}
    return n?score/n:0;
  });
  return [turns.length,...turns.flatMap(([p,angle,...value])=>[p,...value,angle]),...parts];
}

function readKnots(data,count){
  const message="角の数、位置、方向を確認してください。";
  const out=[];
  let i=0;
  if(!data.every(Number.isFinite))throw Error(message);
  while(i<data.length){
    const n=data[i++],turns=[];
    if(!Number.isInteger(n)||n<0||n>6||i+9*n+1>data.length||out.length>=count)throw Error(message);
    let prev=0,sig="";
    for(let j=0;j<n;j++){
      const row=Array.from(data.slice(i,i+8));
      const [s,x,y,a,b,u,v,t]=row;
      const both=Math.atan2(a*v-b*u,a*u+b*v);
      if(s<prev||s>96||Math.abs(x)>1200||Math.abs(y)>1200||
         Math.abs(Math.hypot(a,b)-1)>.002||Math.abs(Math.hypot(u,v)-1)>.002||
         Math.abs(t)<.39999||Math.abs(t)>3.142||Math.cos(t-both)<.99999)throw Error(message);
      turns.push(row);sig+=t>0?"+":"-";prev=s;i+=8;
    }
    const lines=Array.from(data.slice(i,i+n+1));
    if(!lines.every(v=>v>=0&&v<=1))throw Error(message);
    i+=n+1;
    out.push({sig,turns,lines});
  }
  if(out.length!==count)throw Error(message);
  return out;
}

// Observe the silhouette, relative to shaft and far end. All dimensions
// are shared across the four roles and all typefaces.
function knotPlate(points,f,slopes){
  const w=f[3],far=Math.max(...points.map(p=>p[0]));
  const desc=edgeDetails(points,f,slopes);
  const x=[],y=[];
  for(let i=3;i<=96;i+=4){
    x.push(.7*(points[i][0]-far*Math.sin(Math.PI*i/96)));
    y.push(.6*(points[i][1]-w*(.5-i/96)));
  }
  const ys=points.map(p=>p[1]);
  return [.42*w,.5*f[2],1.8*(-Math.min(...ys)-.5*w),1.2*(Math.max(...ys)-.5*w),
    30*desc[6],...desc.slice(7).map(v=>.35*45*v),...x,...y];
}

function knotRegression(x,y,sigma){
  const n=x.length,mean=a=>a.reduce((sum,z)=>sum+z,0)/n;
  const std=a=>{const u=mean(a);return Math.sqrt(mean(a.map(v=>(v-u)**2)))};
  const zero=(count,fn)=>Array.from({length:count},(_,i)=>fn(i));
  const mu=x[0].map((_,j)=>mean(x.map(v=>v[j])));
  const bias=y[0].map((_,j)=>mean(y.map(v=>v[j])));
  const dev=y[0].map((_,j)=>std(y.map(v=>v[j])));
  const a=mu.length,b=bias.length;
  const system=zero(a,()=>new Float64Array(a+b));
  for(let l=0;l<n;l++)for(let i=0;i<a;i++){
    const z=x[l][i]-mu[i],u=system[i];
    for(let j=0;j<a;j++)u[j]+=z*(x[l][j]-mu[j]);
    for(let j=0;j<b;j++)u[j+a]+=z*(y[l][j]-bias[j]);
  }
  // Symmetric positive definite, ridge value in font units.
  for(let i=0;i<a;i++)system[i][i]+=sigma*sigma*n;
  for(let i=0;i<a;i++){
    const pivot=system[i],d=pivot[i];
    for(let j=i;j<a+b;j++)pivot[j]/=d;
    for(let k=0;k<a;k++)if(k!==i){
      const v=system[k],factor=v[i];
      for(let j=i;j<a+b;j++)v[j]-=factor*pivot[j];
    }
  }
  const beta=system.map(v=>v.slice(a));


  return {mu,bias,dev,beta};
}

function knotFit(rows,slopes){
  const counts=new Map();
  for(const {joint:{sig}} of rows)counts.set(sig,(counts.get(sig)||0)+1);
  if(rows.length<6)return null;
  const [signature,total]=Array.from(counts).sort((a,b)=>b[1]-a[1])[0];
  if(signature.length<2||signature.length>6||total<6||total/rows.length<.68)return null;
  const same=rows.filter(r=>r.joint.sig===signature);
  if(new Set(same.map(r=>r.letter)).size<4)return null;
  const set=same.filter(({joint:{turns}})=>turns.every((v,i)=>!i||v[0]-turns[i-1][0]>.7));
  const n=set.length;
  if(n<6)return null;
  const mean=a=>a.reduce((u,v)=>u+v,0)/a.length;
  const median=a=>{
    const u=a.slice().sort((x,y)=>x-y),m=u.length;
    return .5*(u[m>>1]+u[(m-1)>>1]);
  };
  function std(a){
    const u=mean(a);
    return Math.sqrt(mean(a.map(v=>(v-u)**2)));
  }
  const diff=(p,q)=>[p[0]-q[0],p[1]-q[1]];
  const len=p=>Math.hypot(...p);
  const zero=(n,fn)=>Array.from({length:n},(_,i)=>fn(i));
  const interpolate=(path,s)=>{
    const j=clamp(Math.floor(s),0,95),a=path[j],b=path[j+1];
    return [a[0]+(b[0]-a[0])*(s-j),a[1]+(b[1]-a[1])*(s-j)];
  };
  function observe({joint,g,goal}){
    const w=g[3]*.5,d=Math.max(...goal.map(v=>v[0]));
    const knots=[[0,0,w,0,0,g[4],g[5],0],...joint.turns,[96,0,-w,-g[6],-g[7],0,0,0]];
    const mid=[];
    for(let i=0;i+1<knots.length;i++){
      const a=knots[i],b=knots[i+1],t=(a[0]+b[0])*.5,gap=Math.min(1.1,.2*(b[0]-a[0]));
      const pos=interpolate(goal,t),u=diff(interpolate(goal,t+gap),interpolate(goal,t-gap));
      const tangent=u.map(v=>v/Math.max(.0001,len(u)));
      const size=Math.hypot(a[1]-b[1],a[2]-b[2]);
      const bend=Math.hypot(pos[0]-.5*(a[1]+b[1]),pos[1]-.5*(a[2]+b[2]))/Math.max(1,size);
      mid.push({k:[t,...pos,...tangent,...tangent,0],bend,size});
    }
    return {knots,mid,lines:joint.lines,w,d,goal,g};
  }
  const sample=set.map(observe);
  const extra=sample[0].mid.map((_,i)=>{
    const bend=median(sample.map(r=>r.mid[i].bend));
    const size=median(sample.map(r=>r.mid[i].size));
    const line=mean(sample.map(r=>r.lines[i]));
    return {i,bend,size,line};
  }).filter(({bend,size,line})=>bend>.124&&size>40&&line<.84)
    .sort((a,b)=>b.bend-a.bend).slice(0,6-signature.length).map(v=>v.i);
  for(const row of sample){
    row.knots=row.knots.flatMap((p,i)=>extra.includes(i)?[p,row.mid[i].k]:[p]);
    row.lines=row.lines.flatMap((p,i)=>extra.includes(i)?[p,p]:[p]);
  }
  const signs=sample[0].knots.slice(1,-1).map(v=>Math.sign(v[7]));
  const side=signs.map((_,i)=>{
    const r=sample.map(v=>v.knots[i+1][2]/v.w);
    let s=clamp(median(r),-1,1);
    if(r.filter(x=>x<=-.95).length/n>.90)s=-1;
    if(r.filter(x=>x>=.95).length/n>.90)s=1;
    return std(r)<.34||Math.abs(s)===1?s:0;
  });
  const x=sample.map(r=>knotPlate(r.goal,r.g,slopes));
  const y=sample.map(r=>side.flatMap((z,i)=>[r.knots[i+1][1]-r.d,r.knots[i+1][2]-z*r.w]));
  const {mu,bias,beta,dev}=knotRegression(x,y,4);
  // Fit handle lengths on nine interior samples. Refine the Bézier
  // parameters along the tangent, keeping the observed directions.
  function handles(path,k,q,u,v,length,delta){
    const size=Math.max(1,length),d=delta.map(s=>s/size);
    const obs=zero(9,i=>{
      const t=(i+1)/10,p=interpolate(path,k[0]*(1-t)+q[0]*t);
      return {t,y:p.map((x,j)=>(x-k[1+j])/size)};
    });
    let c=0,e=0;
    for(let iter=0;iter<4;iter++){
      let aa=.018,bb=.018,ab=0,ax=.006,bx=.006;
      for(const {t,y} of obs){
        const s=1-t;
        for(let j=0;j<2;j++){
          const x=u[j]*3*s*s*t,z=-v[j]*3*s*t*t,w=y[j]-d[j]*t*t*(1+2*s);
          aa+=x*x;bb+=z*z;ab+=x*z;ax+=x*w;bx+=z*w;
        }
      }
      const det=aa*bb-ab*ab;
      c=clamp((ax*bb-ab*bx)/det,.12,.88);
      e=clamp((bx*aa-ab*ax)/det,.12,.88);
      for(const row of obs){
        const {t,y}=row,s=1-t;
        let step=0,m=0;
        for(let j=0;j<2;j++){
          const l=c*u[j],r=d[j]-e*v[j],p=3*s*s*t*l+3*s*t*t*r+t*t*t*d[j];
          const speed=3*(s*s*l+2*s*t*(r-l)+t*t*(d[j]-r));
          step+=(y[j]-p)*speed;m+=speed*speed;
        }
        row.t=clamp(t+step/Math.max(.04,m),0,1);
      }
    }
    return [c,e];
  }
  const span=zero(signs.length+1,i=>{
    const angles=[],lengths=[];
    for(const {knots,goal} of sample){
      const p=knots[i],q=knots[i+1],delta=[q[1]-p[1],q[2]-p[2]];
      const u=p.slice(5,7),v=q.slice(3,5),a=Math.atan2(delta[1],delta[0]);
      angles.push([u,v].map(([x,y])=>{
        const r=Math.atan2(y,x)-a;
        return Math.atan2(Math.sin(r),Math.cos(r));
      }));
      lengths.push(handles(goal,p,q,u,v,len(delta),delta));
    }
    const straight=mean(sample.map(row=>row.lines[i]))>.84&&
      [0,1].every(j=>median(angles.map(v=>Math.abs(v[j])))<.045);
    const avg=list=>[0,1].map(j=>median(list.map(v=>v[j])));
    return [...avg(angles),...avg(lengths),Number(straight)];
  });
  return {mu,bias,beta,dev,side,span,signs,signature,n,observed:set};
}

function knotSpans(points,f,rule,slopes){
  const {mu,bias,beta,dev,side,span,signs}=rule;
  const far=Math.max(...points.map(p=>p[0])),w=f[3]*.5,values=bias.slice();
  const pose=knotPlate(points,f,slopes);
  for(let i=0;i<pose.length;i++){
    const v=pose[i]-mu[i];
    for(let j=0;j<values.length;j++)values[j]+=v*beta[i][j];
  }
  const coords=[[0,w],...signs.map((_,i)=>[values[2*i]+far,values[2*i+1]+side[i]*w]),[0,-w]];
  return span.map((s,i)=>new Float32Array([...coords[i],...coords[i+1],...s,
    +(i===0),+(i===signs.length),signs[i]||0,1,side[i]||0,dev[i*2]||0,dev[i*2+1]||0,
    mu[0]/.42,mu[1]/.5]));
}
