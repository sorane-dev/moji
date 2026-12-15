"use strict";
// Find a rail on either side of a wall. The two forms share measurements,
// but never share the little bit of outline between the two straight runs.
function lintelWidths(rings,axis,coord,edge,predict){
  const hits=[];
  for(const {points}of rings){
    let a=points.at(-1);
    for(const b of points){
      if((a[axis]>coord)!==(b[axis]>coord)){
        const t=(coord-a[axis])/(b[axis]-a[axis]);
        hits.push(a[1-axis]+(b[1-axis]-a[1-axis])*t);
      }
      a=b;
    }
  }
  hits.sort((a,b)=>a-b);
  for(let j=0;j+1<hits.length;j+=2){
    if(Math.abs(hits[j+edge]-predict)>4)continue;
    const w=hits[j+1]-hits[j];
    if(w>7&&w<(axis?192:142))return w;
  }
}
function lintelMean(rings,axis,point,dir,edge,limit,skip=0){
  const ok=[];
  for(const d of [10,19,31,48,68,91,119,156,191,227,273,340]){
    if(d>limit)break;
    if(d<skip)continue;
    const w=lintelWidths(rings,axis,point[axis]+d*dir,edge,point[1-axis]);
    if(w)ok.push(w);
  }
  return ok.length?ok.sort((a,b)=>a-b)[Math.floor((ok.length-1)*.26)]:0;
}
function lintelMeasures(rings,wall,rail,curves,k){
  const side=k===2?-1:1;
  const p=wall[k?wall.length-1:0],q=rail[k?0:rail.length-1];
  const width=(q[0]-p[0])*side,height=(k?1:-1)*(p[1]-q[1]);
  const a=Math.abs(wall[0][1]-wall.at(-1)[1]),b=Math.abs(rail[0][0]-rail.at(-1)[0]);
  if(a<8||b<18||width>201||height>140||height< -3||width<0)return;
  let path=[],end=q;
  if(k&&curves.length){
    if(curves.length<2||width<9)return;
    const inner=curves.at(-1);
    if(Math.abs(inner[0][0]-q[0])>2||inner[0][1]-q[1]<4)return;
    end=inner[0];curves.pop();
  }
  if(curves.length){
    if(width<9)return;
    if(!k){
      const dir=tangentOf(curves[0],1);
      if(dir[1]>-.055)return;
    }
    path=[...curves[0][0]];
    for(const s of curves){
      for(const v of s.slice(1)){
        const x=(v[0]-p[0])*side;
        if(x< -4||x>width+4)return;
        if(k?(v[1]<q[1]-1||v[1]>p[1]+(k===2?95:12)):(v[1]<p[1]-4||v[1]>q[1]+3))return;
      }
      path.push(s.length-1,...s.slice(1).flat());
    }
  }
  const flush=k&&curves.length===0;
  const u0=flush?lintelMean(rings,1,p,-1,+(k===2),Math.min(290,a-2),55):0;
  if(flush&&(!u0||u0>b-18||u0>178))return;
  const v=lintelMean(rings,0,q,side,+!!k,Math.min(b-1,260),u0+5);
  if(!v)return;
  const u=flush?u0:k?width:lintelMean(rings,1,p,1,0,Math.max(225,Math.min(330,a+40)),height+v+3);
  if(!u||u>192||(!k&&width&&(width<.52*u||width>1.77*u||height>.91*u)))return;
  const start=[p[0]+.5*side*u,q[1]+.5*(k?-1:1)*v];
  if(k&&(p[1]-end[1]>.69*u||end[1]-p[1]>(k===2?.69*u:12)))return;
  return {p,q,end,start,path,a,b,u,v,width,height};
}
function lintelExamples(rings,hints){
  if(!hints.length)return [];
  const options=[];
  for(const ring of rings){
    if(ring.area>=0)continue;
    const n=ring.curves.length;
    for(const k of [0,1,2]){
      const targets=hints.filter(h=>h[1]===k);
      if(!targets.length)continue;
      const side=k===2?-1:1;
      const lines=k===2?ring.curves.slice().reverse().map(a=>a.slice().reverse()):ring.curves;
      for(const [j,w]of lines.entries()){
        if(w.at(-1)[1]-w[0][1]<8||Math.abs(w.at(-1)[0]-w[0][0])>1.6)continue;
        for(let m=1;m<Math.min(15,n);m++){
          const idx=k?j+m:j+n-m;
          const h=lines[idx%n];
          if((h.at(-1)[0]-h[0][0])*side*(k?1:-1)<18||Math.abs(h.at(-1)[1]-h[0][1])>1.3)continue;
          const curves=Array.from({length:m-1},(_,i)=>lines[((k?j:idx)+i+1)%n]);
          const b=lintelMeasures(rings,w,h,curves,k);
          if(!b)continue;
          const {start,u,v}=b;
          for(const [i,_,x,y,width,height] of targets){
            const error=Math.hypot(.82*(start[0]-x),.87*(start[1]-y))+Math.max(0,(84-b.a)*.08)+Math.max(0,(58-b.b)*.1);
            if(error>147)continue;
            options.push({i,k,u,v,error,b:{...b,span:[width,height]}});
          }
        }
      }
    }
  }
  const chosen=[];
  for(const r of options.sort((a,b)=>a.error-b.error)){
    if(chosen.some(s=>s.k===r.k&&(s.i===r.i||separation(s.b.p,r.b.p)<57)))continue;
    chosen.push(r);
  }
  return chosen;
}
