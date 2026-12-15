"use strict";
function larkSignal(lines,i){
  const [type,head,tail,points]=lines[i];
  if(type!==3||tail!==5)return;
  const [x,y]=points.at(-1),[a,b]=points[0],w=x-a,h=y-b;
  if(w<.125||h<.1||points[1][0]-a>.012||Math.abs(points.at(-2)[1]-y)>.013)return;
  // Distances along the rising stroke to the nearest foreign stroke.
  const locs=[[x,y],[x-.046,y-.13],[x-.05,y-.23],[x-.05,y-.34],[x-.143,y-.142],
              [x-.14,y-.269],[(x+a)*.5,y-.12],[a,y],[a,y-.13],[a,b]];
  const gaps=locs.map(()=>1);
  let left=1,above=1,dots=1,right=1;
  for(const [j,[kind,u,v,st]]of lines.entries()){
    if(i===j)continue;
    for(let p=1;p<st.length;p++){
      const [q,r]=st[p-1],[s,t]=st[p],dx=s-q,dy=t-r;
      for(let k=0;k<locs.length;k++){
        const [xx,yy]=locs[k],m=Math.min(1,Math.max(0,((xx-q)*dx+(yy-r)*dy)/(dx*dx+dy*dy||1)));
        const d=Math.hypot(q+dx*m-xx,r+dy*m-yy);
        gaps[k]=Math.min(gaps[k],d);
        if(k===2&&u===7&&v===8)dots=Math.min(dots,d);
      }
      if(Math.min(q,s)<x+.011&&Math.max(q,s)>x-.09&&t<y-.012)above=Math.min(above,y-t);
      if(r>y-.32&&r<y+.05){
        if(q>x-.008)right=Math.min(right,q-x);
        else if(q>a&&q<x-.05)left=Math.min(left,x-q);
      }
    }
  }
  const cue=[a*2-1,b*2-1,x*2-1,y*2-1,w*2,h*2,+!head,+(head===32),lines.length*.06,
    Math.min(2,w/h)*.68,Math.min(2,h/w)*.57,Math.exp(-4*w),Math.exp(-4*h),
    ...[left,above,dots,right,...gaps].map(v=>Math.exp(-6*v))];
  return {cue,i,a:a*1000,b:b*1000,x:x*1000,y:y*1000};
}
function larkMap(lines){return lines.map((s,i)=>larkSignal(lines,i)).filter(Boolean)}
