"use strict";
const $ = s=>document.querySelector(s);
const $$ = s=>Array.from(document.querySelectorAll(s));
function saveFile(name,content,mime='application/json'){
  const a=document.createElement('a');
  a.download=name;
  a.href=URL.createObjectURL(new Blob([content],{type:mime}));
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),3000);
}
function optionList(el,items){
  el.replaceChildren(...items.map(([id,title])=>new Option(title,id)));
}
function img64(data){return /^plates\/[a-z]+\/[a-f0-9]{32}\.png$/.test(data)?data:'data:image/png;base64,'+data}
function imageOf(url){
  return new Promise((resolve,reject)=>{
    const im=new Image();
    im.onload=()=>resolve(im);im.onerror=reject;im.src=url;
  });
}
function cpText(n){return 'U+'+Number(n).toString(16).toUpperCase().padStart(4,'0')}
function percentage(v,places=1){return (v*100).toFixed(places)+'%'}
function circle(ctx,x,y,r,fill){
  ctx.beginPath();ctx.arc(x,y,r,0,2*Math.PI);ctx.fillStyle=fill;ctx.fill();
}
async function unpackData(encoded){
  const bytes=Uint8Array.from(atob(encoded),x=>x.charCodeAt(0));
  const stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate'));
  return new Response(stream).json();
}
function interpolateMap(knots,w){
  if(w<=knots[0][0])return knots[0][1];
  for(let i=1;i<knots.length;i++){
    const [b,v]=knots[i],[a,u]=knots[i-1];
    if(w<=b)return u+(v-u)*(w-a)/(b-a);
  }
  return knots.at(-1)[1];
}
function pathFromNodes(xy,flags){
  let path='', ring=[];
  const mid=(a,b)=>[(a[0]+b[0])/2,(a[1]+b[1])/2];
  const print=p=>Number(p[0].toFixed(3))+' '+Number(p[1].toFixed(3));
  for(let k=0;k<flags.length;k++){
    ring.push([xy[2*k],880-xy[2*k+1],flags[k]&1]);
    if((flags[k]&2)===0)continue;
    let start;
    if(ring[0][2])start=ring.shift();
    else if(ring.at(-1)[2])start=ring.pop();
    else start=mid(ring[0],ring.at(-1));
    path+='M'+print(start);
    let handle;
    for(const p of ring){
      if(p[2]){
        path+=handle?'Q'+print(handle)+' '+print(p):'L'+print(p);
        handle=null;
      }else{
        if(handle)path+='Q'+print(handle)+' '+print(mid(handle,p));
        handle=p;
      }
    }
    if(handle)path+='Q'+print(handle)+' '+print(start);
    path+='Z';
    ring=[];
  }
  return path;
}
function svgDoc(path,em=1000){
  return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 '+em+' '+em+'"><path fill="#182828" fill-rule="nonzero" d="'+path+'"/></svg>\n';
}
