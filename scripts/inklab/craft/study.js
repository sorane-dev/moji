"use strict";
// One print reader for the offline training splits and local fonts.
// No examples of query letters are retained. Each reader uses its own
// subset of the card. A short or incomplete card can still be useful.
function craftNotes(lines){
  const boxes=lintelLinks(lines);
  for(const link of boxes)if(link.low)link.info=[0,1].map(j=>lintelContext(link,lines,j));
  return {boxes,dots:beadMap(lines),rises:larkMap(lines),serifs:scaleMap(lines),sweeps:quillMap(lines)};
}
function craftEntry(c,t){
  const {stroke:i,kind:k,f,path,error}=t;
  const s=capRead(k,f,path);
  if(!s)return;
  const sig=s.sig==="."?1:Array.from(s.sig).reduce((h,v)=>h*2+(v==="+"?1:0),1);
  const raw=[c.codePointAt(0),i,k,0,error,...s.pose,sig,...s.points,...s.curves.flat()];
  if(raw.length>84||!raw.every(Number.isFinite))return;
  return Array.from({length:84},(_,j)=>Math.fround(raw[j]||0));
}
function craftObserve(c,rings,guide,q,slot=-1){
  const entries=[],fold=[],doors=[];
  let dots=[],risers=[],serifs=[],quills=[];
  const caption=t=>({...t,c});
  if(slot<32){
    for(const t of capExamples(rings,guide.entries)){
      const row=craftEntry(c,t);
      if(row)entries.push(row);
    }
    for(const {i,k,u,v,b}of bendExamples(rings,guide.folds)){
      const h=bendReading(k,u,v,b);
      if(h)fold.push({...h,c,i});
    }
    for(const t of lintelExamples(rings,guide.doors)){
      const h=lintelRead(t.k,t.u,t.v,t.b);
      if(h)doors.push({...t,c,h});
    }
    if(q.serifs.length){
      const samples=scaleExamples(rings,guide.ends.filter(t=>t[1]===0));
      serifs=scaleScore(q.serifs,samples).map(caption);
    }
    if(q.sweeps.length){
      const set=findSamples(rings,guide.ends).map(t=>({
        kind:t.kind,stroke:t.stroke,f:t.f,path:ringInterval(rings[t.layer],t.lo,t.hi)
      }));
      quills=quillScore(q.sweeps,set).map(caption);
    }
  }
  if(slot<48&&q.dots.length)dots=beadScore(q.dots,beadExamples(rings,guide.dots)).map(caption);
  if(q.rises.length)risers=larkScore(q.rises,larkExamples(rings,guide.rises)).map(caption);
  return {entries,fold,doors,dots,risers,serifs,quills};
}
function craftPanel(rows,k){
  const group=rows.filter(t=>t[2]===k);
  if(group.length<5)return null;
  const n=Array(16).fill(0);
  for(const row of group)n[row[9]]++;
  const sig=n.indexOf(Math.max(...n)),cnt=Math.floor(Math.log2(sig));
  const subset=group.filter(t=>t[9]===sig);
  if(subset.length<Math.max(5,.57*group.length)||new Set(subset.map(r=>r[0])).size<3)return null;
  const marks=[0,0,0,0,0,0,0];marks[k]=1;
  for(let j=0;j<cnt;j++)marks[4+j]=((sig>>(cnt-1-j))&1)*2-1;
  const values=subset.map(r=>{
    const out=Array(78).fill(0);
    for(let j=0;j<4;j++)out[j]=r[j+5];
    for(let j=0;j<cnt;j++){
      const x=r[10+2*j],y=r[11+2*j];
      out[4+2*j]=x;
      out[5+2*j]=y-(x+out[0])*Math.tan(out[2]);
    }
    for(let j=0;j<17*(cnt+1);j++)out[10+j]=r[10+2*cnt+j];
    return out;
  });
  return {marks,values};
}
function craftSheet(collected){
  const list=k=>collected.flatMap(v=>v[k]);
  const entries=list("entries");
  const panels=[0,1,2,3].map(k=>craftPanel(entries,k));
  const fold=bendSet(list("fold")).map(bank=>bank&&({
    role:bank.role,bunch:bank.bunch.map(({pose,draw})=>({pose,draw}))
  }));
  return {
    panels,fold,
    doors:lintelProfile(list("doors")),beads:beadBook(list("dots")),
    serifs:scaleBook(list("serifs")),risers:larkBook(list("risers"))||null,
    quills:quillBook(list("quills"))
  };
}
function craftRead(core,index,card,skip=new Set()){
  const collected=[];
  for(const [slot,c] of Array.from(card.letters).entries()){
    if(skip.has(c))continue;
    const rings=readFace(core,c,index);
    if(!rings.length)continue;
    collected.push(craftObserve(c,rings,card.guides[c],card.context[c],slot));
  }
  return craftSheet(collected);
}
