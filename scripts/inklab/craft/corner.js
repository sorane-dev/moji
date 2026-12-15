"use strict";
function bendLinks(lines){
  const links=[];
  for(const [j,t]of lines.entries()){
    if(t[1]!==22||t[0]>1)continue;
    const [x,y]=t[3][0];
    if(t[3].at(-1)[1]-y<.119||t[3][1][1]<=y)continue;
    let i=-1,best=.036;
    for(const [q,z]of lines.entries()){
      if(q===j||z[0]!==0||z[2]!==2)continue;
      const p=z[3].at(-1);
      if(p[0]-z[3][0][0]<.11||Math.abs(p[1]-z[3][0][1])>.001)continue;
      const score=separation([x,y],p)+.002*Math.abs(j-1-q);
      if(score<best&&!links.some(r=>r.i===q)){i=q;best=score}
    }
    if(i>=0)links.push({i,j,x:x*1000,y:y*1000,sweep:+(t[0]===1),hook:+(t[3].at(-1)[0]>x-.1&&t[2]===4)});
  }
  return links;
}
function bendBar(state,link){
  let edge=null;
  for(const [layer,r]of state.rings.entries()){
    const curves=r.curves;
    for(const [id,s] of curves.entries()){
      const a=s[0],b=s.at(-1),h=a[1]-b[1];
      if(s.length!==2||h<12||h>153||Math.abs(a[0]-b[0])>.2||
         Math.abs(a[0]-link.x)>120||Math.abs(.5*(a[1]+b[1])-link.y)>110)continue;
      const first=curves[(id+curves.length-1)%curves.length],last=curves[(id+1)%curves.length];
      if(first.length!==2||last.length!==2||Math.abs(a[1]-first[0][1])>.25||
          Math.abs(b[1]-last[1][1])>.25||b[0]-last[1][0]<44||a[0]-first[0][0]<44)continue;
      if(!edge||a[0]>edge.x)edge={layer,id,h,y:b[1],x:a[0],left:Math.max(first[0][0],last[1][0])};
    }
  }
  return edge;
}
function bendMouth(state,link,station){
  const main=state.rings.reduce((m,r,j)=>Math.abs(r.area)>Math.abs(state.rings[m].area)?j:m,0);
  const ring=state.rings[main],{points}=ring,n=points.length;
  const axis=[0,-1];
  for(let i=0;i<n;i++){
    if(points[i][1]<station||points[(i+1)%n][1]>=station)continue;
    let j=i+1;
    while(j<=i+n&&points[j%n][1]<station)j++;
    if(j>=i+n)continue;
    const lo=hitOnEdge(ring,i,axis,-station),hi=hitOnEdge(ring,j-1,axis,-station);
    const a=ringPoint(ring,lo),b=ringPoint(ring,hi),w=a[0]-b[0];
    if(!(w>15&&w<202)||Math.abs(.5*(a[0]+b[0])-link.x)>135)continue;
    const m=intoTip(ring,lo,1,axis),t=intoTip(ring,hi,-1,axis);
    if(Math.min(m[0],t[0])<(link.sweep?.73:.952))continue;
    const r=m[1]/m[0],l=t[1]/t[0];
    if(Math.abs(r-l)>.49)continue;
    if(Math.min(...ring.points.map(v=>v[1]))<station-238)return null;
    return {layer:main,lo,hi,a,b,w,r,l};
  }
  return null;
}
function bendBridge(g,top,elbow,delta=0){
  const H=top.y,D=elbow[1],distance=g.a[1]-H-D;
  if(distance<1)return null;
  const right=g.a[0]+g.r*distance+delta;
  if(Math.abs(delta)>.28*distance)return null;
  const left=g.b[0]+g.l*(g.b[1]-H-.48*top.h);
  const corner=transformArc(elbow,(x,y)=>[right+x,H+y]);
  const q=corner.at(-2),w=right-left;
  if(!(w>12&&w<218)||q<top.left-46||q>right+.1)return null;
  // The rail hides the return from the outside to the inside of the
  // descending stroke. The seam between the two editable layers is in ink.

  const extra=q>left+1?Math.min(14,(q-left)*.65):0;
  const back=left+extra;
  const lower=Math.max(back,left)+Math.min(5,w*.16);
  const high=right+Math.min(0,g.r*(D-top.h))-3;
  if(high-lower<3)return null;
  const x=clamp(top.x,lower,high);
  if(x<top.left+11||x<q-32&&q<left||Math.abs(x-top.x)>62||q<x-205)return null;
  const ease=distance/3;
  const out=delta?[...g.a,3,g.a[0]+g.r*ease,g.a[1]-ease,
    right-g.r*ease-2*delta/3,H+D+ease,...corner]:[...g.a,1,...corner];
  // Extend the cap on the inside as far as the bar while keeping the
  // upper boundary collinear. This also covers a rectangular Gothic bend.
  if(q>back+.5)out.push(1,back,H);
  out.push(1,left,H+.48*top.h,1,...g.b);
  return {out,x};
}
function bendComplete(link,bar,cap,edge,g,batch,lines){
  const q=[g.w,edge.h,clamp(g.r,-.5,.84),link.sweep,link.hook];
  const u=bendPredict(q,batch);
  if(!u)return [];
  const out=[];
  for(const scale of batch.role?[1,.83,.66,.5]:[1]){
    const elbow=bendDraw(u,scale);
    if(!elbow)continue;
    for(const slide of (link.sweep&&scale>=.8?[0,-7,-13]:[0])){
    const patch=bendBridge(g,edge,elbow,slide);
    if(!patch)continue;
    const h=capApply(lines[link.j],cap,link.j,{...g,tip:[link.x,link.y]},patch.out);
    if(!h)continue;
    let changed=bar;
    if(Math.abs(patch.x-edge.x)>.05){
      const loops=bar.rings.map((r,k)=>{
        if(k!==edge.layer)return ringInterval(r,0,r.curves.length);
        const ring=ringInterval(r,edge.id+1,edge.id+r.curves.length);
        ring[0]=patch.x;
        ring[ring.length-2]=patch.x;
        return ring.concat(1,...ring.slice(0,2));
      });
      changed=pressPart(loops,link.i,lines[link.i][4]);
      if(changed.labels.length!==bar.labels.length)continue;
    }
    out.push({changed,other:h.result,scale,slide});
    }
  }
  return out;
}
function bendTry(states,start,link,lines,changed,other,room){
  const {i,j}=link;
  states[i]=changed;states[j]=other;
  if(capClear(states,start,i,changed)&&capClear(states,start,j,other))return {};
  if(!room)return null;
  let target=null;
  for(const a of [i,j]){
    for(let k=0;k<states.length;k++){
      if(a===k)continue;
      const before=strokeLevels(start[a].hits,start[k].hits),now=strokeLevels(states[a].hits,states[k].hits);
      if(before.every((v,g)=>keepOpening(v,now[g])))continue;
      const line=lines[k];
      if(k===i||k===j||before.some(t=>t>=0)||target||!line||line[1]!==7||
          line[2]!==8||states[k].labels.length!==0||states[k].hits.length!==1)return null;
      const [d,x,y]=clearance(states[a].hits.map(p=>p[0]),[states[k].hits[0][0]]);
      target={k,d,x,y};
    }
  }
  if(!target)return null;
  const {k,x,y,d}=target;
  const orig=states[k],loops=orig.rings.map(r=>ringInterval(r,0,r.curves.length));
  let best=null;
  for(const extra of [0,7,15,24])for(const [u,v]of [[x,y],[0,-1],[.91,-.42],[-.91,-.42],[1,0],[-1,0]]){
    if(!(u||v))continue;
    const step=clamp(12+d,5,16)+extra;
    const part=pressPart(loops.map(p=>transformArc(p,(a,b)=>[a+step*u,b+step*v])),k,null);
    states[k]=part;
    const valid=capClear(states,start,k,part)&&capClear(states,start,i,changed)&&capClear(states,start,j,other);
    states[k]=orig;
    if(valid){
      const z=part.hits[0][0],shift=Math.hypot(step*u,step*v);
      const penalty=shift+3*Math.max(0,18-z.ay,18-z.ax,z.bx-982,z.by-982);
      if(!best||penalty<best.penalty)best={dot:k,part,penalty};
      if(best.penalty<=step+1)return best;
    }
  }
  if((best?.penalty??Infinity)>31&&link.hook){
    const b=orig.hits[0][0];
    for(const h of [.91,.82,.74])for(const shift of [0,13,26,-14]){
      const adjust=(a,v)=>[a+shift,Math.max(19,b.ay)+(v-b.ay)*h];
      const part=pressPart(loops.map(p=>transformArc(p,adjust)),k,null);
      states[k]=part;
      const clear=capClear(states,start,k,part)&&capClear(states,start,i,changed)&&capClear(states,start,j,other);
      states[k]=orig;
      if(!clear)continue;
      const penalty=.5*Math.abs(shift)+(1-h)*(b.by-b.ay)*.78;
      if(!best||best.penalty>penalty)best={dot:k,part,penalty};
    }
  }
  return best?.penalty<75?best:null;
}
function bendApply(lines,states,start,brush){
  const result=[];
  if(!brush?.fold)return result;
  for(const link of bendLinks(lines)){
    const {i,j,sweep}=link,bar=states[i],cap=states[j],bank=brush.fold[sweep];
    if(!bank)continue;
    let accepted=null;
    for(const release of (link.hook&&lines[i][1]===0?[0,16,28,40]:[0])){
      const rail=!release?bar:pressPart(bar.rings.map(r=>transformArc(ringInterval(r,0,r.curves.length),
        (u,v)=>[u,v+release])),i,lines[i][4]);
      const edge=bendBar(rail,link);
      if(!edge)continue;
      for(const d of [57,84,34,17,4]){
        const station=edge.y+edge.h+d;
        const g=bendMouth(cap,link,station);
        if(!g)continue;
        const options=bendComplete(link,rail,cap,edge,g,bank,lines);
        for(const {changed,other,scale,slide}of options){
          const base=release+158*(1-scale);
          if(accepted&&accepted.score<=base)continue;
          const variant=bendTry(states,start,link,lines,changed,other,scale>=.8);
          if(variant){
            const score=(variant.penalty||0)+base;
            if(!accepted||score<accepted.score)accepted={changed,other,scale,slide,release,score,...variant};
          }
          states[i]=bar;states[j]=cap;
        }
        if(accepted?.score<=release+3||accepted?.scale===1&&release>0)break;
      }
      if(accepted?.score<10)break;
    }
    if(accepted){
      states[i]=accepted.changed;states[j]=accepted.other;
      if(accepted.part)states[accepted.dot]=accepted.part;
      result.push([i,j,sweep,bank.role,accepted.scale,accepted.slide,accepted.dot??-1,accepted.release]);
    }
  }
  return result;
}
