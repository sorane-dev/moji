"use strict";
const $=id=>document.getElementById(id),query=new URLSearchParams(location.search);
const store=PARAMS.faces,tags=PARAMS.tags,letters=Object.keys(store.mincho);
let family=letters.includes(query.get("part"))?query.get("part"):"木";
let style=query.get("style")==="gothic"?"gothic":"mincho";
let selected=query.get("char")||"杜",page=0;
const ink="#172524",teal="#006c62",red="#ad452d";
const values=tags.map(k=>Math.max(-100,Math.min(100,Math.round(Number(query.get(k))||0))));
const svgHead='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000">';
const item=()=>store[style][family];
const coords=(p,v=values)=>p.coords.map((x,i)=>x+v.reduce((s,k,j)=>s+k*item().motion[j][i],0)/100);
const num=x=>String(Math.round(x*100)/100);
function trace(x,m=item(),handles=false){
  let path="",control="",cursor=0;
  const dot=(k,anchor)=>!handles?"":'<circle cx="'+num(x[k])+'" cy="'+num(x[k+1])+'" r="'+(anchor?6:4.9)+'" fill="'+(anchor?teal:red)+'" stroke="white" stroke-width="2.3"/>';
  const pair=k=>num(x[k])+" "+num(x[k+1]);
  for(let j=0;j<m.programs.length;j++){
    const first=cursor,end=2*m.ends[j];
    for(const op of m.programs[j]){
      if(op==="Z"){path+="Z";continue}
      if(op==="C"){
        const last=cursor+4===end?first:cursor+4;
        path+="C"+pair(cursor)+" "+pair(cursor+2)+" "+pair(last);
        if(handles){
          control+='<path d="M'+pair(cursor-2)+'L'+pair(cursor)+'M'+pair(cursor+2)+'L'+pair(last)+'" stroke="'+red+'" fill="none" stroke-width="2.6"/>';
          control+=dot(cursor,false)+dot(cursor+2,false)+(last===first?"":dot(last,true));
        }
        cursor+=last===first?4:6;
      }else{
        path+=op+pair(cursor);
        if(handles)control+=dot(cursor,true);
        cursor+=2;
      }
    }
    if(cursor!==end)throw Error("曲線が閉じません");
  }
  if(cursor!==x.length)throw Error("制御点の数が合いません");
  return {path,control};
}
function pen(d,paint=ink){return '<path fill="'+paint+'" d="'+d+'"/>'}
function proof(p,current=coords(p),paint=teal){
  return svgHead+pen(p.other)+pen(trace(current).path,paint)+'</svg>';
}
function bits(c,tag,p,x,paint){
  const el=document.createElement(tag);
  el.innerHTML=proof(p,x,paint);
  el.setAttribute("aria-label",c);
  if(tag==="button"){
    el.title=c;
    el.type="button";
    el.dataset.char=c;
    el.setAttribute("aria-pressed",String(c===selected));
    el.onclick=()=>select(c);
  }
  return el;
}
function pick(c,changePage=true){
  const keys=Object.keys(item().forms);
  selected=keys.includes(c)?c:keys[0];
  if(changePage)page=Math.floor(keys.indexOf(selected)/8);
  const el=$("chars");
  el.replaceChildren(...keys.map(k=>bits(k,"button",item().forms[k],item().forms[k].coords,ink)));
  const active=el.querySelector('[aria-pressed="true"]');
  el.scrollTop=active.offsetTop-el.firstChild.offsetTop-1;
}
function select(c){
  selected=c;
  for(const e of $("chars").children)e.setAttribute("aria-pressed",String(e.dataset.char===c));
  const active=$("chars").querySelector('[aria-pressed="true"]');
  if(active){
    const wrap=$("chars");
    const y=active.offsetTop-wrap.firstChild.offsetTop;
    if(y<wrap.scrollTop||y+active.offsetHeight>wrap.scrollTop+wrap.clientHeight)wrap.scrollTop=y;
  }
  refresh();
}
function start(){
  const target=letters.find(k=>Object.hasOwn(store[style][k].forms,selected));
  if(target&&query.has("char"))family=target;
  for(const k of letters){
    const opt=document.createElement("option");
    opt.textContent=store[style][k].name;opt.value=k;
    $("family").append(opt);
  }
  $("family").value=family;
  $("family").onchange=event=>{family=event.target.value;values.fill(0);switchboard()};
  for(const s of ["mincho","gothic"])$(s).onclick=()=>{style=s;switchboard()};
  for(const id of ["nodes","shadow","color"])$(id).oninput=refresh;
  $("reset").onclick=()=>{values.fill(0);refresh()};
  $("next").onclick=()=>{page=(page+1)%Math.ceil(Object.keys(item().forms).length/8);shelf()};
  $("otf").onclick=()=>{
    const bytes=Uint8Array.from(atob(item().zip),s=>s.charCodeAt(0));
    download(item().path,bytes,"application/zip");
  };
  $("svg").onclick=exportDrawing;
  switchboard();
}
function switchboard(){
  for(const s of ["mincho","gothic"])$(s).setAttribute("aria-pressed",String(style===s));
  const g=item(),height=g.vertical===1;
  const names=["左右の幅",height?"上下の高さ":"黒の重心","黒の面積","残る最大の動き"];
  const limits=[["狭く","広く"],height?["低く","高く"]:["上へ","下へ"],["少なく","多く"],["−","＋"]];
  $("axes").replaceChildren();
  for(let i=0;i<4;i++){
    const r=document.createElement("div");r.className="axis";
    const tag=tags[i];
    r.innerHTML='<div><label for="'+tag+'">'+names[i]+' <span class="mono">'+tag+'</span></label><output for="'+tag+'" id="v'+i+'"></output></div>'+
      '<input type="range" id="'+tag+'" min="-100" max="100" value="0" step="1">'+
      '<div class="unit"><span>'+limits[i][0]+'</span><span>'+limits[i][1]+'</span></div>';
    r.querySelector("input").oninput=e=>{values[i]=Number(e.target.value);refresh()};
    $("axes").append(r);
  }
  pick(selected);
  $("edition").textContent=letters.length+" 部品　"+PARAMS.number+" 字　2 書体";
  $("source").textContent=g.name+"の同じ輪郭構成を "+g.count.toLocaleString("ja-JP")+" 例から学習。代表例は「"+g.examples+"」。";
  $("otf").textContent="可変フォント "+Object.keys(g.forms).length+"字を保存";
  refresh();
}
function shelf(){
  const g=item(),chars=Object.keys(g.forms),count=Math.ceil(chars.length/8);
  if(page>=count)page=0;
  $("groupTitle").textContent="ほかの字に同じ操作を　"+(page+1)+" / "+count;
  $("shelf").replaceChildren(...chars.slice(8*page,8*page+8).map(c=>bits(c,"button",g.forms[c],coords(g.forms[c]),$("color").checked?teal:ink)));
}
const work=document.createElement("canvas");
work.width=work.height=500;
const ctx=work.getContext("2d",{willReadFrequently:true});
function metrics(d,other){
  ctx.setTransform(.5,0,0,.5,0,0);
  ctx.clearRect(0,0,1000,1000);ctx.fillStyle="#111";
  ctx.fill(new Path2D(d));
  const a=ctx.getImageData(0,0,500,500).data;
  ctx.globalCompositeOperation="source-in";ctx.fill(new Path2D(other));
  const z=ctx.getImageData(0,0,500,500).data;
  ctx.globalCompositeOperation="source-over";
  let n=0,b=0;
  for(let i=3;i<a.length;i+=4){n+=a[i];b+=z[i]}
  return {mass:n/(255*2500),meeting:b/(255*2500)};
}
function refresh(){
  const g=item(),p=g.forms[selected];
  const show=$("color").checked;
  const drawing=trace(coords(p),g,$("nodes").checked);
  const ghost=$("shadow").checked&&values.some(v=>v!==0);
  for(let i=0;i<4;i++){$(tags[i]).value=String(values[i]);$("v"+i).value=(values[i]>0?"+":"")+values[i]}
  $("titleTxt").textContent=selected+"　"+p.ids;
  $("badge").textContent=(style==="mincho"?"明朝":"ゴシック")+" ・ "+g.name;
  $("play").setAttribute("aria-label",selected+"の作字案");
  $("layer").innerHTML=pen(p.other)+'<path id="active" fill="'+(show?teal:ink)+'" d="'+drawing.path+'"/>'+
     (ghost?'<path stroke="'+red+'" opacity=".86" fill="none" stroke-width="2.6" d="'+trace(p.coords).path+'"/>':"")+drawing.control;
  const b=$("active").getBBox(),q=metrics(drawing.path,p.other);
  $("caption").textContent=g.name+"は "+g.points+" 点、"+g.ends.length+" 輪郭。相手の「"+p.partners.join("・")+"」は固定。"+(ghost?"朱線は初期位置。":"");
  $("stat").innerHTML=[["幅",b.width.toFixed(1)],["高さ",b.height.toFixed(1)],["全角に占める黒",q.mass.toFixed(2)+"%"]].map(v=>'<div><small>'+v[0]+'</small><b>'+v[1]+'</b></div>').join("");
  $("notice").textContent=(q.meeting>.005?"部品が重なっています（全角の "+q.meeting.toFixed(2)+"%）。":"")+"可変フォントの初期値は各軸 0。現在の値を形に固定するには SVG を保存。";
  shelf();
  $("plates").replaceChildren(...[["平均形",p.context.center],["相手から予測",p.context.companion],["字全体から予測",p.context.guide],["現在の形",coords(p)]].map(([k,x])=>{
    const node=bits(k,"div",p,x,teal);node.append(k);return node;
  }));
}
function download(name,bytes,mime){
  const url=URL.createObjectURL(new Blob([bytes],{type:mime}));
  const a=document.createElement("a");
  a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),10000);
}
function exportDrawing(){
  const g=item(),p=g.forms[selected];
  const meta=tags.map((k,i)=>k+"="+values[i]).join(" ");
  const text=svgHead+"<title>Ink Lab "+selected+" "+meta+"</title>"+
    '<desc>Study of '+p.ids+'. Noto CJK training outlines by Adobe. SIL Open Font License 1.1. https://openfontlicense.org/</desc>'+
    '<path id="companion" d="'+p.other+'"/><path id="moving" d="'+trace(coords(p)).path+'"/></svg>';
  download("InkLab-"+style+"-U"+selected.codePointAt(0).toString(16).toUpperCase()+".svg",text,"image/svg+xml");
}
start();
