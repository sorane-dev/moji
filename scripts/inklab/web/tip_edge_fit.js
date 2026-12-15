"use strict";
// Read the same small set of practice strokes as the learned pen.
// Gradients are in the plane of the paper. There is a single 40-number
// update per role, common to the whole hand, not an adjustment per letter.
function rimReading(points,slope,temp,spread=false){
  let best=-Infinity;
  for(let i=0;i<194;i+=2)best=Math.max(best,points[i]+slope*points[i+1]);
  const weights=new Float64Array(97);
  let denom=0,sum=0,squares=0;
  for(let i=0,j=0;i<194;i+=2,j++){
    const y=points[i+1],w=Math.exp((points[i]+slope*y-best)/temp);
    weights[j]=w;denom+=w;sum+=w*y;squares+=w*y*y;
  }
  const mean=sum/denom,variance=Math.max(0,squares/denom-mean*mean);
  const value=spread?Math.sqrt(variance+.1):mean;
  return {value,back(grad,scale){
    for(let i=0,j=0;i<194;i+=2,j++){
      const v=points[i+1]-mean,w=scale*weights[j]/denom;
      const dx=spread?w*(v*v-variance)/(2*temp*value):w*v/temp;
      grad[i]+=dx;
      grad[i+1]+=slope*dx+(spread?w*v/value:w);
    }
  }};
}
function edgeWindow(points,kind,width,slopes){
  let top=1,toe=1,far=0,area=0;
  for(let i=2;i<194;i+=2){
    if(points[i]>points[far])far=i;
    if(points[i+1]<points[top])top=i+1;
    if(points[i+1]>points[toe])toe=i+1;
    if(!kind)area+=.5*(points[i-2]-points[i])*
      (Math.max(0,-points[i-1]-width*.5)+Math.max(0,-points[i+1]-width*.5));
  }
  const readings=[];
  if(kind)for(const slope of slopes)readings.push([rimReading(points,slope,2),(kind===3?.1:.17)/5]);
  if(kind===1||kind===2){
    readings.push([rimReading(points,0,.85),.13],[rimReading(points,0,5,true),.20]);
  }
  return {top,toe,far,area,readings};
}
function edgeBack(row,change,grad,slopes){
  const {path,reference,kind,f,g,windows}=row;
  const p=new Float64Array(194);
  for(let i=0;i<194;i+=2){
    p[i]=path[i]+change[i];p[i+1]=path[i+1]+change[i+1];
    const x=p[i]-reference[i],y=p[i+1]-reference[i+1];
    const s=1/(97*Math.max(.00001,Math.sqrt(x*x+y*y)));
    grad[i]+=x*s;grad[i+1]+=y*s;
  }
  // Derivative of the distance between unit directions w.r.t. a chord.
  function chord(i,j,u,v,scale){
    const x=p[j]-p[i],y=p[j+1]-p[i+1],len=Math.max(.000001,Math.sqrt(x*x+y*y));
    const dx=x/len,dy=y/len,r=dx-u,t=dy-v;
    const a=scale/(len*Math.max(.000001,Math.sqrt(r*r+t*t))),b=dx*u+dy*v;
    const ax=a*(b*dx-u),ay=a*(b*dy-v);
    grad[j]+=ax;grad[j+1]+=ay;grad[i]-=ax;grad[i+1]-=ay;
  }
  for(let i=0;i<188;i+=2){
    const dx=reference[i+6]-reference[i],dy=reference[i+7]-reference[i+1];
    const len=Math.max(.00001,Math.sqrt(dx*dx+dy*dy));
    chord(i,i+6,dx/len,dy/len,10/94);
  }
  chord(0,8,f[4],f[5],1.5);
  chord(192,184,f[6],f[7],1.5);
  const {top,toe,far,area,readings}=edgeWindow(p,kind,f[3],slopes);
  grad[far]+=.16*Math.sign(p[far]-f[2]);
  if(!kind){
    grad[top]+=.95*Math.sign(p[top]-reference[windows.top]+.5*(f[3]-g[3]));
    const h=.5*.0032*Math.sign(area-windows.area);
    for(let i=2;i<194;i+=2){
      const a=Math.max(0,-p[i-1]-f[3]*.5),b=Math.max(0,-p[i+1]-f[3]*.5);
      grad[i-2]+=h*(a+b);grad[i]-=h*(a+b);
      if(a>0)grad[i-1]-=h*(p[i-2]-p[i]);
      if(b>0)grad[i+1]-=h*(p[i-2]-p[i]);
    }
  }
  if(kind===3)grad[toe]+=.52*Math.sign(p[toe]-reference[windows.toe]-.5*(f[3]-g[3]));
  for(const [j,[current,weight]] of readings.entries())
    current.back(grad,weight*Math.sign(current.value-windows.readings[j][0].value));
}
function fitEdges(pen,rows,fade,slopes){
  const steps=60;
  function forward(x,wt,n){
    const y=new Float64Array(n);
    for(let i=0,k=0;i<x.length;i++)for(let j=0;j<n;j++)y[j]+=x[i]*wt[k++];
    return y;
  }
  function backward(wt,y,n){
    const x=new Float64Array(n);
    for(let i=0,k=0;i<x.length;i++)for(let j=0;j<y.length;j++)x[i]+=wt[k++]*y[j];
    return x;
  }
  const basis=pen.basis.map((v,j)=>v*pen.scale[Math.floor(j/194)]*200);
  const work=rows.map(({f,g,kind,estimate,goal})=>{
    const reference=Float64Array.from(goal.flat());
    return {f,g,kind,path:Float64Array.from(estimate.flat()),reference,windows:edgeWindow(reference,kind,g[3],slopes)};
  });
  const result=[];
  for(let role=0;role<4;role++){
    const letters=work.filter(a=>a.kind===role);
    const values=new Float64Array(40),moment=new Float64Array(40),variance=new Float64Array(40);
    if(letters.length>=4)for(let t=1;t<=steps;t++){
      const shape=forward(values,fade,40),d=forward(shape,basis,194),g=new Float64Array(194);
      for(const row of letters)edgeBack(row,d,g,slopes);
      const dc=backward(basis,g,40);
      for(let j=0;j<40;j++)dc[j]=(dc[j]+.65*letters.length*shape[j])/rows.length;
      const adj=backward(fade,dc,40);
      const rate=.0055*(1+Math.cos(Math.PI*(t-1)/steps));
      for(let j=0;j<40;j++){
        const update=adj[j]+2*values[j];
        moment[j]=.9*moment[j]+.1*update;
        variance[j]=.999*variance[j]+.001*update*update;
        values[j]-=rate*(moment[j]/(1-.9**t))/(Math.sqrt(variance[j]/(1-.999**t))+1e-8);
      }
    }
    result.push(forward(values,fade,40));
  }
  return result;
}
