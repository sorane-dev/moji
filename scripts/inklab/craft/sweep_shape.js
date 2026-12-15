"use strict";
// Two corners for a clipped stroke, three if an extra facet or spur
// survives. Dot-like endings and an unsupported turn pattern will be
// handled by the general pen.
function quillFeature(t){
  const {kind:k,f,path}=t;
  if(!k)return;
  const form=capRead(k,f,path,axes[k]);
  if(!form||(form.sig!=="--"&&form.sig!=="---"))return;
  const [depth,width,tilt,flare]=form.pose;
  const p=form.points,third=p.length===6;
  const n=third?3:2;
  if(k!==3){
    if(p[1]-p.at(-1)<6||p[1]-p.at(-1)>226||Math.abs(f[5])>.93||Math.abs(f[7])>.93)return;
    if(p[0]<-75||p.at(-2)<-75||Math.max(...p.filter((_,i)=>!(i%2)))< -13)return;
  }else{
    if(p[1]<76||p[1]>351||Math.abs(p[1]-p[3])>75||p[2]-p[0]<5||Math.abs(f[7])>.35)return;
    if(third&&Math.abs(p[4])>40)return;
  }
  const [a,b]=axes[k],y=k===3?0:.5*(p[1]+p.at(-1));
  const u=f[0]+a*depth-b*y,v=f[1]+b*depth+a*y;
  const knots=third?p:p.concat([0,0]);
  const coords=[width,tilt,flare,...knots];
  const arcs=form.curves.flat();
  if(!third)arcs.push(...Array(17).fill(0));
  if(!coords.concat(arcs).every(Number.isFinite))return;
  return {n,depth,coords,u,v,arcs};
}
function quillScore(queries,records){
  const possible=[];
  for(const rec of records){
    const t=quillFeature(rec);
    if(!t)continue;
    const {stroke:i,kind:k}=rec;
    for(const q of queries){
      if(q.k!==k)continue;
      const dx=t.u-q.x,dy=t.v-q.y,d=Math.hypot(dx,dy-(k===3?46:0));
      if(d>(k===3?99:113))continue;
      possible.push({...t,i,id:q.i,cue:q.cue,d,dx,dy,k});
    }
  }
  const out=[];
  for(const r of possible.sort((a,b)=>a.d-b.d)){
    if(out.some(t=>t.id===r.id||t.i===r.i))continue;
    out.push(r);
  }
  return out;
}
function quillRow(t){return [...t.cue,t.depth,...t.coords,t.dx,t.dy,...t.arcs]}
function quillBook(items){
  const used=Array(4).fill(null);
  for(let k=1;k<=3;k++){
    const all=items.filter(t=>t.k===k);
    const only=all.filter(t=>t.n===2);
    const focus=only.length*2>=all.length?only:all.filter(t=>t.n===3);
    if(focus.length<6||new Set(focus.map(t=>t.c)).size<4||focus.length<.68*all.length)continue;
    used[k]={n:focus[0].n,list:focus.map(quillRow)};
  }
  return used;
}
