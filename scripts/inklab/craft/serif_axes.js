"use strict";
function scaleSignals(lines,i){
  const [kind,head,tail,points,hint]=lines[i];
  if(!hint||hint[0]!==0||kind!==0||tail!==0)return null;
  const [x,y]=points.at(-1),[a,b]=points[0];
  const length=x-a;
  if(length<.11||Math.abs(y-b)>.01)return null;
  let ceiling=1,floor=1,free=1,following=1,left=length,across=0,net=0,over=0,under=0;
  const field=Array(12).fill(1);
  for(const [j,[type,,end,pts]]of lines.entries()){
    if(i===j)continue;
    const [p,q]=pts[0],[r,s]=pts.at(-1);
    if(type===0&&Math.abs(q-s)<.017){
      if(Math.min(x,r)-Math.max(a,p)>.06){
        if(q<y){ceiling=Math.min(ceiling,y-q);over++}
        if(q>y){floor=Math.min(floor,q-y);under++}
        net++;
      }
      if(p>x-.014&&Math.abs(q-y)<.067)following=Math.min(following,p-x);
    }
    let touch=false;
    for(let k=1;k<pts.length;k++){
      const [l,m]=pts[k-1],[u,v]=pts[k];
      if(m<=y&&v>=y||m>=y&&v<=y){
        const loc=l+(u-l)*(y-m)/(v-m||1);
        if(loc<=x+.022&&loc>=a-.02){left=Math.min(left,x-loc);touch=true}
        if(loc>x+.022)free=Math.min(free,loc-x);
      }
      const dx=u-x,dy=v-y;
      if(Math.abs(dx)>.55||Math.abs(dy)>.41)continue;
      const col=dx<-.15?0:dx<-.048?1:dx<.044?2:3,row=dy<-.047?0:dy>.047?2:1;
      const idx=4*row+col,dist=Math.hypot(dx+(2-col)*.09,dy);
      field[idx]=Math.min(field[idx],dist);
    }
    across+=+touch;
  }
  const cue=[length*1.8,x*2-1,y*2-1,+!!head,lines.length*.06,net*.25,over*.25,under*.25,
    Math.min(.48,left)*3,Math.exp(-7*left),Math.exp(-5*free),Math.exp(-8*following),
    across*.41,Math.exp(-6*ceiling),Math.exp(-6*floor),...field.map(t=>Math.exp(-7*t))];
  return {i,x:x*1000,y:y*1000,cue};
}
function scaleMap(lines){
  return lines.map((_,i)=>scaleSignals(lines,i)).filter(Boolean);
}
