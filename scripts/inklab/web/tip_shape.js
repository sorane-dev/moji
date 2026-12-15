"use strict";
// Stored paths consist of [x,y,n,...n points]. The first two values
// are absolute. All following coordinates are increments at 1/16 em-unit.
function openArc(program){
  let [x,y]=program,j=2;
  const p=[x/16,y/16];
  while(j<program.length){
    const op=program[j++];
    if(op!==1&&op!==3)throw Error("輪郭を読めません。");
    p.push(op);
    for(let k=0;k<op;k++){
      x+=program[j++];y+=program[j++];
      p.push(x/16,y/16);
    }
  }
  return p;
}
function transformArc(path,fn){
  const dest=fn(path[0],path[1]);
  for(let i=2;i<path.length;){
    const n=path[i++];
    dest.push(n);
    for(let k=0;k<n;k++,i+=2)dest.push(...fn(path[i],path[i+1]));
  }
  return dest;
}
function putBack(mark){
  const [u,v]=axes[mark[1]],[a,b]=mark[2];
  return (x,y)=>[a+u*x-v*y,b+v*x+u*y];
}
function contours(raw){
  return raw[0].map(([stroke,...paths])=>({stroke,main:openArc(paths[0]),end:paths[1]?openArc(paths[1]):null}));
}
function splice(mark,drawn,main){
  const world=putBack(mark);
  const alt=transformArc(drawn.path,world);
  alt[0]=main.at(-2);alt[1]=main.at(-1);
  alt[alt.length-2]=main[0];alt[alt.length-1]=main[1];
  return {...drawn,alt,points:drawn.knots.map(([,x,y])=>world(x,y))};
}
function designSlots(pen,hand,raw,seeds=[],joins=.57){
  if(raw.native)return printSlots(pen,hand,raw,seeds,joins);
  const parts=contours(raw);
  const cuts=raw[1].map(([layer,kind,f],i)=>({layer,kind,stroke:parts[layer].stroke,f,seed:seeds[i]||0}));
  for(const random of [false,true]){
    const ids=cuts.flatMap((z,i)=>Boolean(z.seed)===random?[i]:[]);
    if(!ids.length)continue;
    const queries=ids.map(i=>queryFor(raw[1][i],cuts[i].seed));
    const values=pen.infer(hand,queries,random?8:0);
    const output=pen.polish(hand,queries,values,joins);
    for(let j=0;j<ids.length;j++){
      const i=ids[j],slot=cuts[i];
      const {main,end}=parts[slot.layer];
      Object.assign(slot,{main,end,base:values[j]},splice(raw[1][i],output[j],main));
      parts[slot.layer].slot=i;
    }
  }
  return {parts,cuts};
}
function joined(main,end){
  return end?main.concat(end.slice(2)):main;
}
function strokePaths(design,enabled){
  if(design.native)return writtenPaths(design,enabled);
  return design.parts.map(({main,end,slot})=>{
    const t=design.cuts[slot];
    return joined(main,t?.ok&&enabled(slot)?t.alt:end);
  });
}
function rounded(x){
  return Math.round(x*1000)/1000;
}
function svgPath(p,close=true){
  let d="M"+rounded(p[0])+" "+rounded(p[1]);
  for(let i=2;i<p.length;){
    const n=p[i++];
    d+=n===1?"L":"C";
    for(let j=0;j<n;j++,i+=2)d+=(j?" ":"")+rounded(p[i])+" "+rounded(p[i+1]);
  }
  return d+(close?"Z":"");
}
const compound=programs=>programs.map(p=>svgPath(p)).join("");
function inkPath(programs,fill="currentColor"){
  return '<path fill="'+fill+'" d="'+compound(programs)+'"/>';
}
function svgBox(content,box="0 0 1000 1000",extra=""){
  return '<svg xmlns="http://www.w3.org/2000/svg" aria-hidden="true" viewBox="'+box+'" '+extra+'>'+content+'</svg>';
}
function dot(x,y,r,fill="var(--red)",border="var(--paper)"){
  return '<circle cx="'+rounded(x)+'" cy="'+rounded(y)+'" r="'+r+'" stroke="'+border+'" stroke-width="1.3" fill="'+fill+'"/>';
}
function bounds(arcs,pad=1){
  const data=[];
  for(const p of arcs)transformArc(p,(x,y)=>{data.push([x,y]);return [x,y]});
  const u=data.map(p=>p[0]),v=data.map(p=>p[1]);
  const left=Math.min(...u),right=Math.max(...u),top=Math.min(...v),bottom=Math.max(...v);
  return [left-pad,top-pad,right-left+pad*2,bottom-top+pad*2];
}
function frame(box,aspect=1){
  const [x,y,w,h]=box;
  const nextW=Math.max(h*aspect,w),nextH=nextW/aspect;
  return [x+(w-nextW)*.5,y+(h-nextH)*.5,nextW,nextH].map(rounded).join(" ");
}
function difference(base,draft,key,box){
  const [x,y,w,h]=box;
  const field=' maskUnits="userSpaceOnUse" x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'"';
  const cut='<defs><mask id="'+key+'"'+field+'><rect x="'+x+'" y="'+y+'" width="'+w+'" height="'+h+'" fill="white"/>'+inkPath(base,"black")+'</mask></defs>';
  return cut+inkPath(base,"var(--blue)")+inkPath(draft)+
        '<g mask="url(#'+key+')">'+inkPath(draft,"var(--red)")+'</g>';
}
function hero(design,enabled,mode){
  const draft=placedPaths(design,enabled);
  if(mode==="diff")return svgBox(difference(placedPaths(design,()=>false),draft,"tipDiff",[-100,-100,1200,1200]));
  let body=inkPath(draft);
  if(mode==="red"){
    const fresh=design.cuts.flatMap((t,i)=>enabled(i)&&t.ok?[inFrame(design,t.alt)]:[]);
    body+=inkPath(fresh,"var(--red)");
  }
  return svgBox(body);
}
function focusImage(slot,mode,active,points){
  const box=bounds([slot.end,slot.alt],22);
  const end=active&&slot.ok?slot.alt:slot.end;
  let v=mode==="diff"?difference([slot.end],[end],"zoomDiff",box):inkPath([end],mode==="red"&&active?"var(--red)":"currentColor");
  if(points&&active&&slot.ok){
    v+=slot.points.map(([x,y])=>dot(x,y,3.8,mode==="red"?"var(--ink)":"var(--red)")).join("");
  }
  return [svgBox(inkPath([slot.end]),frame(box,1.18)),svgBox(v,frame(box,1.18))];
}
function fontRow(letter,paths){
  const coords=[],on=[],ends=[];
  for(const p of paths){
    const start=on.length;
    function pt(x,y,state){coords.push(Math.round(x),Math.round(y));on.push(state)}
    pt(p[0],p[1],1);
    for(let j=2;j<p.length;){
      const n=p[j++];
      for(let k=0;k<n;k++,j+=2)pt(p[j],p[j+1],+(k===n-1));
    }
    if(on.length>start+1&&coords.at(-2)===coords[start*2]&&coords.at(-1)===coords[start*2+1]){
      coords.length-=2;on.pop();
    }
    if(on.length-start>=2)ends.push(on.length);
    else{coords.length=start*2;on.length=start}
  }
  return {cp:letter.codePointAt(0),parts:[{coords,on,ends,hidden:[]}]};
}
function editSvg(paths,parts){
  // Inner rings must knock out paper in the same compound path.
  if(parts[0]?.full)return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000" fill="#000">\n<path id="outline" d="'+compound(paths)+'"/>\n</svg>\n';
  const groups=new Map();
  for(let i=0;i<paths.length;i++){
    const key=parts[i].stroke;
    if(!groups.has(key))groups.set(key,[]);
    groups.get(key).push(paths[i]);
  }
  return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000" fill="#000">\n'+
    Array.from(groups,([i,list])=>'<path id="stroke-'+(i+1)+'" d="'+compound(list)+'"/>').join("\n")+
    '\n</svg>\n';
}
