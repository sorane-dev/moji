"use strict";
// Look both up the stroke and across the space beyond the tip.
// The curve being designed and the identity of the letter are absent.
function quillSignal(lines,i){
  const [type,head,tail,p,hint]=lines[i];
  if(!hint||hint[0]===0||p.length<3)return;
  const [k,x,y,len]=hint,axis=axes[k],last=p.at(-1);
  const dirs=[],n=p.length;
  for(const j of [0,Math.floor((n-2)/2),n-3,n-2]){
    const [u,v]=localAxes(vectorTo(p[j],p[j+1]),axis),l=Math.hypot(u,v);
    if(l<.0001)return;
    dirs.push(u/l,v/l);
  }
  const near=Array(16).fill(1);
  const end=last;
  let refs=0,across=0,front=1,back=1;
  const normal=k===3;
  const where=normal?[[0,.16],[0,.24],[0,.31],[-.11,.23],[-.15,.16],[-.10,0]]:
    [[.04,.075],[.04,-.075],[-.1,.095],[-.1,-.095],[-.24,.09],[-.24,-.09]];
  for(const [j,[kind,,,other,q]]of lines.entries()){
    if(j===i)continue;
    if(q&&q[0]===k)refs++;
    let crossing=false;
    for(let h=1;h<other.length;h++){
      const [a,b]=localAxes(vectorTo(end,other[h-1]),axis);
      const [u,v]=localAxes(vectorTo(end,other[h]),axis);
      const dx=u-a,dy=v-b;
      if(Math.min(a,u)>.39||Math.max(a,u)<-.57||Math.min(b,v)>.53||Math.max(b,v)<-.5)continue;
      if((b<=0)!==(v<=0)){
        const px=a-b*dx/(dy||1);
        if(px>0)front=Math.min(front,px);else back=Math.min(back,-px);
        if(px<.014&&px>-.23)crossing=true;
      }
      for(let h=0;h<6;h++){
        const [e,r]=where[h],c=clamp(((e-a)*dx+(r-b)*dy)/(dx*dx+dy*dy||1),0,1);
        near[h]=Math.min(near[h],Math.hypot(e-a-c*dx,r-b-c*dy));
      }
      const endpoint=h+1===other.length,which=v<-.024?0:v>.024?2:1;
      const cell=6+which*3+(u<-.12?0:u<.04?1:2);
      near[cell]=Math.min(near[cell],Math.hypot(u,v));
      if(endpoint)near[15]=Math.min(near[15],Math.hypot(u,v));
    }
    if(crossing)across++;
  }
  const cue=[+(k===1),+(k===2),+(k===3),+(type===0),+(type>=2),+!head,+(head===22),
    +(head===7),p[0][0]*2-1,p[0][1]*2-1,x*.002-1,y*.002-1,len*.002,Math.exp(-len*.004),
    lines.length*.055,...dirs,refs*.43,across*.58,Math.exp(-front*6),Math.exp(-back*6),
    ...near.map(v=>Math.exp(-7*v))];
  return {cue,i,k,x,y};
}
function quillMap(lines){return lines.map((_,i)=>quillSignal(lines,i)).filter(Boolean)}
