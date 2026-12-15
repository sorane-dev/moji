"use strict";
// Read which strokes share a roof or a sill, and distinguish a whole box
// from a wall with a hook (月) or the two halves of a gate (門).
function lintelLinks(lines){
  const rails=[];
  for(const [i,[type,head,tail,pts]]of lines.entries()){
    const [x,y]=pts[0],[right,b]=pts.at(-1);
    if(type===0&&head===2&&tail===2&&right>x+.089&&Math.abs(b-y)<.002)rails.push({i,x,y,right});
  }
  function joins(x,y,head){
    let best=.034,j=-1;
    for(const [k,t]of lines.entries()){
      if(t[1]!==head||t[3].at(-1)[1]-y<.108||t[0]>(head===12?2:1))continue;
      const dist=separation([x,y],t[3][0]);
      if(dist<best){best=dist;j=k}
    }
    return j;
  }
  function vertical(index,t){
    const [kind,,tail,points]=lines[index];
    const [x,y]=points.at(-1);
    if(kind!==0||tail!==t)return null;
    return {x,y};
  }
  const out=[];
  for(const top of rails){
    const {i,x,y,right}=top;
    const l=joins(x,y,12),r=joins(right,y,22);
    if(l<0||r<0)continue;
    const link={l,r,top};
    const a=vertical(l,13),b=vertical(r,23);
    if(a&&b){
      let best=.047;
      for(const h of rails){
        const d=separation([a.x,a.y],[h.x,h.y])+separation([b.x,b.y],[h.right,h.y]);
        if(d<best){link.low=h;best=d}
      }
    }
    out.push(link);
  }
  for(const child of out){
    if(!child.low)continue;
    child.enclosed=out.some(p=>p.low&&p.low.y>child.low.y+.04&&p.top.y<child.top.y-.04&&
      p.top.x<child.top.x-.04&&p.top.right>child.top.right+.04);
  }
  return out;
}
function lintelContext(link,lines,side){
  const {l,r,top,low}=link;
  const {x,y,right}=top,base=low.y;
  const w=right-x,h=base-y,center=.5*(x+right),u=side?right:x,v=side?x:right;
  let floor=1,close=1,shelf=1,corner=1,ceiling=1,highest=1,common=0;
  let bars=0,across=0,inside=0,up=h,stride=1,lower=1,below=1,above=1,over=0,distance=1,other=1;
  for(const [j,[type,,tail,pts]]of lines.entries()){
    if(j===l||j===r||j===top.i||j===low.i)continue;
    const [a,b]=pts[0],[e,f]=pts.at(-1);
    if(type===0&&Math.abs(f-b)<.025&&e>x+.08&&a<right-.08){
      if(b>y+.025&&b<base-.025){
        up=Math.min(up,base-b);bars+=1;
        if(a>x-.06&&e<right+.06)over++;
      }
      if(b>base+.025){
        stride=Math.min(stride,b-base);
        if(a<x+.032&&e>right-.032)floor=Math.min(floor,b-base);
        if(a<u&&e>u)close=Math.min(close,b-base);
        if(a>u-.06&&e<u+.06)corner=Math.min(corner,b-base);
        if(a<x-.06&&e>right+.06)common=1;
      }
      if(b<y-.025&&a<x+.032&&e>right-.032)ceiling=Math.min(ceiling,y-b);
    }
    if(Math.min(b,f)<base-.026&&Math.max(b,f)>base+.026&&a>x&&a<right)across++;
    for(const [p,q]of pts){
      if(q>y&&q<base&&p>x&&p<right)inside++;
      if(p<x-.103||p>right+.103)continue;
      if(q<y)above=Math.min(above,y-q);
      if(q>base+.025)below=Math.min(below,q-base);
      if(q<=base+.013)continue;
      lower=Math.min(lower,Math.hypot(p-u,q-base));
      distance=Math.min(distance,Math.hypot(p-v,q-base));
      if(Math.abs(p-u)<.142)other=Math.min(other,q-base);
    }
  }
  return [side,w*2,h*2,center*2-1,y*2-1,base*2-1,Math.abs(u-.5),lines.length*.064,bars*.43,
    over*.5,across*.5,inside*.018,Math.min(2,up*6),Math.exp(-lower*6),Math.exp(-distance*6),Math.min(.6,lower)*3,
    Math.exp(-above*6),Math.exp(-below*6),Math.exp(-stride*5),Math.exp(-other*6),+link.enclosed,+common,Math.exp(-floor*4),Math.exp(-close*4),Math.exp(-ceiling*4),+(floor<.43),+(stride<.4)];
}
