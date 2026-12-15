"use strict";
function bendMeasurements(rings,axis,station,predict){
  const hits=[];
  for(const {points} of rings){
    let a=points.at(-1);
    for(const b of points){
      if((a[axis]>station)!==(b[axis]>station)){
        const t=(station-a[axis])/(b[axis]-a[axis]);
        hits.push(a[1-axis]+(b[1-axis]-a[1-axis])*t);
      }
      a=b;
    }
  }
  hits.sort((a,b)=>a-b);
  for(let i=0;i+1<hits.length;i+=2){
    if(Math.abs(hits[i+axis]-predict)>6)continue;
    const w=hits[i+1]-hits[i];
    if(w>8&&w<(axis?199:153))return w;
  }
}
function bendStem(rings,pt,v,axis){
  const ok=[];
  for(const d of [9,19,34,51,70,85,107,135]){
    const step=axis?d:-d;
    const w=bendMeasurements(rings,axis,pt[axis]+step,pt[1-axis]+step*v[1-axis]/v[axis]);
    if(w)ok.push(w);
  }
  return ok.length?ok.sort((a,b)=>a-b)[Math.floor((ok.length-1)*.35)]:0;
}
function bendCandidate(r,tail,first){
  const n=r.curves.length;
  const inc=r.curves[first],out=r.curves[tail%n];
  const p=inc.at(-1),q=out[0];
  const width=p[0]-q[0],height=p[1]-q[1];
  const up=tangentOf(inc,-1),left=tangentOf(out,1);
  if(width< -9||height< -5||width>224||height>184||up[1]>-.768||left[0]>-.965)return;
  const a=separation(inc[0],p),b=separation(q,out.at(-1));
  if(a<16||b<29||Math.abs(left[1])>.22)return;
  const xy=[p[0],q[1]];
  const curves=r.curves.slice(first+1,tail);
  if(tail>n)curves.push(...r.curves.slice(0,tail-n));
  const path=[...p];let over=0,tall=0,extent=0,prev=p;
  for(const s of curves){
    path.push(s.length-1,...s.slice(1).flat());
    for(const v of s.slice(1)){
      const x=v[0]-p[0],y=v[1]-q[1];
      if(x< -width-48||y>height+30)return;
      over=Math.max(over,x);tall=Math.max(tall,-y);
      extent+=separation(prev,v);prev=v;
    }
  }
  if(over>125||tall>154||extent>1.4*(width+height)+310)return;
  if(curves.length&&(width<21||height<12))return;
  if(curves.length){
    const r=tangentOf(curves[0],1);
    if(r[1]<-.958&&r[0]<.22&&separation(p,curves[0].at(-1))>28)return;
    const t=tangentOf(curves.at(-1),-1);
    if(t[0]<-.99&&separation(q,curves.at(-1)[0])>22)return;
  }
  return {p,q,xy,up,left,width,height,over,tall,path,a,b};
}
function bendExamples(rings,hints){
  if(!hints.length)return [];
  const options=[];
  for(const ring of rings){
    const n=ring.curves.length;
    if(ring.area>=0)continue;
    for(let j=0;j<n;j++){
      const s=ring.curves[j];
      if(s[0][1]-s.at(-1)[1]<16)continue;
      for(let e=j+1;e<j+Math.min(18,n);e++){
        const h=ring.curves[e%n];
        if(h[0][0]-h.at(-1)[0]<24)continue;
        const b=bendCandidate(ring,e,j);
        if(!b)continue;
        const u=bendStem(rings,b.p,b.up,1),v=bendStem(rings,b.q,b.left,0);
        const corner=[b.xy[0]-.5*(u||70),b.xy[1]+.5*(v||48)];
        for(const [i,k,x,y,wd,ht,sl] of hints){
          const error=Math.hypot(.83*(corner[0]-x),.9*(corner[1]-y))+
            41*Math.abs(sl+b.up[0]/b.up[1])+12*Number(!u)+12*Number(!v)+
            10*Math.max(0,1-b.a/65)+10*Math.max(0,1-b.b/85);
          if(error>148||b.width>wd+58||b.height>ht+85)continue;
          options.push({i,k,error,corner,b,u,v});
        }
      }
    }
  }
  const chosen=[];
  for(const t of options.sort((a,b)=>a.error-b.error)){
    if(chosen.some(b=>b.i===t.i||separation(t.corner,b.corner)<58))continue;
    chosen.push(t);
  }
  return chosen;
}
