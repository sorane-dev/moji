"use strict";
// Describe stems and the strips of paper between parallel stems. Axis
// 0 is a horizontal stroke (its normal points down), axis 1 a vertical.
function aisleMap(lines){
  const sticks=[],probes=[];
  for(let i=0;i<lines.length;i++){
    const [kind,head,tail,points]=lines[i];
    if(kind!==0)continue;
    const a=points[0],b=points.at(-1);
    const ax=Math.abs(b[1]-a[1])>Math.abs(b[0]-a[0])?1:0;
    const delta=b[ax]-a[ax],slope=(b[1-ax]-a[1-ax])/delta;
    if(delta<.1||Math.abs(slope)>.13)continue;
    const start=a[ax],end=b[ax],z=(a[1-ax]+b[1-ax])/2,c=(start+end)*.5;
    sticks.push({i,ax,start,end,delta,head,tail,c,z,slope});
  }
  const len=lines.length;
  const cover=(a,b)=>Math.min(a.end,b.end)-Math.max(a.start,b.start);
  function insert(a,b,lo,hi){
    const ax=a.ax,both=a!==b,center=(lo+hi)/2;
    const first=a.z+a.slope*(center-a.c),last=b.z+b.slope*(center-b.c);
    let near=1,far=1,n=0,m=0,cut=0,inner=0;
    for(const p of sticks){
      if(p===a||p===b)continue;
      if(p.ax===ax){
        const w=Math.min(p.end,hi)-Math.max(p.start,lo);
        if(p.z>first+.01&&p.z<last-.01)inner=Math.max(inner,w/(hi-lo));
        if(w<.045)continue;
        n++;
        if(p.z<first)near=Math.min(near,first-p.z);
        if(p.z>last)far=Math.min(far,p.z-last);
      }else if(p.z>lo&&p.z<hi){
        if(p.end>=first&&p.start<=last)m++;
        if(p.start<first&&p.end>last)cut++;
      }
    }
    if(both&&inner>.45)return;
    const describe=(r,z)=>[r.delta*2,r.c*2-1,z*2-1,r.slope*10,
      Number(r.head===0),Number(r.head===12||r.head===2),Number(r.head===22),
      Number(r.tail===0),Number(r.tail===4),Number(r.tail===32)];
    const pitch=last-first;
    const x=[ax,+both,len*.06,n*.23,(hi-lo)*2,center*2-1,m*.3,cut*.3,
      pitch*5,Math.exp(-pitch*9),inner,Math.exp(-near*8),Math.exp(-far*8),
      ...describe(a,first),...describe(b,last)];
    probes.push({ax,i:a.i,j:b.i,lo,hi,c:center,u:first,v:last,sl:a.slope,sr:b.slope,x});
  }
  for(const a of sticks){
    insert(a,a,a.start,a.end);
    for(const b of sticks){
      if(a.ax!==b.ax||b.z-a.z<.043||b.z-a.z>.37||cover(a,b)<.072)continue;
      insert(a,b,Math.max(a.start,b.start),Math.min(a.end,b.end));
    }
  }
  return probes;
}
