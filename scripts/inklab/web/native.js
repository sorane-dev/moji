"use strict";
const $=name=>document.getElementById(name),args=new URLSearchParams(location.search);
const svgns="http://www.w3.org/2000/svg",inkColor="#182729",green="#006c62",red="#ac3d23";
const examples=[
  ["入門","杜蓋順員唄覚",""],
  ["囲みと入れ子","図壷闊藍衛",""],
  ["同じ貝","員唄","⿱口貝 ⿰口貝"],
  ["式から新造","","⿰木貝 ⿱艹貝 ⿰糸合"],
  ["校正が必要","縄平巛巫腐",""]
];
const names={role:"同じ位置の用例",whole:"部品単独の字",reused:"ほかの用例",trace:"予測を輪郭化"};
let doc=null,request=null,position=0,layer=0,point=-1,busy=false,gesture=null;
let edits={},undo=[],redo=[],saved="",images={},beforeSlider=null;
const clone=o=>JSON.parse(JSON.stringify(o));
const clamp=(v,lo,hi)=>Math.min(hi,Math.max(lo,v));
const glyph=()=>doc.info.values[position];
const source=(j=layer,v=glyph())=>v.layers[j];
const variant=(org,edit)=>edit?.choice?org.choices[edit.choice-1]:org;
const current=(j=layer,v=glyph())=>variant(v.layers[j],edits[v.char]?.[j]);
function clean(p,choice=0){return {choice,move:[0,0],scale:[0,0],axis:p.axes.map(()=>0),nodes:[],hidden:[],stamp:p.stamp}}
function adjust(j=layer,v=glyph()){
  const a=edits[v.char]?.[j];
  return a?{...clean(current(j,v)),...clone(a)}:clean(v.layers[j]);
}
function modify(e){
  const v=glyph();
  if(!Object.hasOwn(edits,v.char))edits[v.char]=v.layers.map(()=>null);
  const blank=!e.choice&&!e.move.some(Boolean)&&!e.scale.some(Boolean)&&!e.axis.some(Boolean)&&!e.nodes.length&&!e.hidden.length;
  edits[v.char][layer]=blank?null:e;
  if(edits[v.char].every(r=>r===null))delete edits[v.char];
}
function remember(){
  return {edits:clone(edits),position,layer};
}
function checkpoint(before){
  if(!before||JSON.stringify(before.edits)===JSON.stringify(edits))return;
  undo.push(before);if(undo.length>90)undo.shift();redo.length=0;
  historyButtons();
}
function commit(e){
  const before=remember();
  modify(e);checkpoint(before);
}
function historyButtons(){
  $("undo").disabled=busy||!undo.length;
  $("redo").disabled=busy||!redo.length;
}
function useHistory(past,next){
  if(!past.length||busy)return;
  next.push(remember());
  const state=past.pop();
  edits=state.edits;position=state.position;
  selectLayer(state.layer);refreshThumbs();historyButtons();
}
function geometry(p,e=null){
  if(!e)return p.base.slice();
  const min=[1e4,1e4],max=[-1e4,-1e4];
  p.base.forEach((t,i)=>{const k=i%2;min[k]=Math.min(min[k],t);max[k]=Math.max(max[k],t)});
  const x=p.base.map((v,i)=>{
    const k=i%2,u=v*100+e.axis.reduce((s,n,j)=>s+n*p.axes[j][i],0);
    return Math.floor((100*u+(u-(max[k]+min[k])*50)*e.scale[k]+5000)/10000)+e.move[k];
  });
  for(const [index,dx,dy] of e.nodes){x[2*index]+=dx;x[2*index+1]+=dy}
  return x;
}
const anchor=(x,i)=>x[i*2]+" "+x[i*2+1];
function outline(p,x,nodes=false,hidden=[]){
  let start=0,path="",marks="";
  for(const [id,end] of p.ends.entries()){
    if(hidden.includes(id)){start=end;continue}
    path+="M"+anchor(x,start);
    let j=start;
    while(j<end){
      if(j+1===end)break;
      if(p.on[j+1]){
        path+="L"+anchor(x,++j);continue;
      }
      const k=j+3===end?start:j+3;
      path+="C"+anchor(x,j+1)+" "+anchor(x,j+2)+" "+anchor(x,k);
      if(nodes)marks+='<path d="M'+anchor(x,j)+'L'+anchor(x,j+1)+'M'+anchor(x,j+2)+'L'+anchor(x,k)+'" fill="none" stroke="'+red+'" stroke-width="2.2"/>';
      j+=3;
    }
    path+="Z";start=end;
  }
  if(nodes)for(let i=0;i<p.on.length;i++){
    if(hidden.includes(ringAt(p,i)))continue;
    const r=i===point?11:p.on[i]?7.6:6;
    marks+='<circle data-point="'+i+'" cx="'+x[i*2]+'" cy="'+x[i*2+1]+'" r="'+r+'" fill="'+(i===point?"#cf8b04":p.on[i]?green:red)+'" stroke="#fff" stroke-width="2.5"/>';
  }
  return {path,marks};
}
function ringAt(t,i=point){return i<0?-1:t.ends.findIndex(n=>n>i)}
const ringStart=(t,i)=>i?t.ends[i-1]:0;
function isolate(t,x,i){
  const a=ringStart(t,i),b=t.ends[i];
  return outline({on:t.on.slice(a,b),ends:[b-a]},x.slice(2*a,2*b)).path;
}
function ringTools(t,x,e){
  const id=ringAt(t),active=$("island").checked&&id>=0;
  $("ringEdit").hidden=!active;
  if(!active)return "";
  const sel=$("ringChoice");
  const state=t.stamp+"-"+e.hidden.join("/");
  if(sel.dataset.key!==state){
    sel.dataset.key=state;
    sel.replaceChildren(...t.ends.map((v,i)=>new Option((i+1)+" / "+t.ends.length+(e.hidden.includes(i)?" 非表示":""),String(i))));
  }
  sel.value=id;
  $("omit").textContent=e.hidden.includes(id)?"印字に戻す":"印字しない";
  const dashed=e.hidden.includes(id)?' stroke-dasharray="8 6"':"";
  return '<path d="'+isolate(t,x,id)+'" stroke="'+red+'" fill="none" stroke-width="4" pointer-events="none"'+dashed+'/>';
}
function paths(v,original=false){
  return v.layers.map((p,j)=>{
    const e=original?null:edits[v.char]?.[j];
    const t=variant(p,e);
    return outline(t,geometry(t,e),false,e?.hidden).path;
  });
}
function picture(forms,box="0 0 1000 1000"){
  const svg=document.createElementNS(svgns,"svg");
  svg.setAttribute("viewBox",box);
  for(const d of forms){
    const path=document.createElementNS(svgns,"path");
    path.setAttribute("d",d);path.setAttribute("fill",inkColor);svg.append(path);
  }
  svg.setAttribute("aria-hidden","true");return svg;
}
function thumb(v,j){
  const b=document.createElement("button");
  b.classList.toggle("on",j===position);b.setAttribute("aria-pressed",String(j===position));
  b.classList.toggle("warn",v.traced||v.missing>.27||v.surplus>.23);
  b.append(picture(paths(v)),v.char+(edits[v.char]?" *":""));
  b.onclick=()=>{position=j;selectLayer(0);refreshThumbs()};
  return b;
}
function refreshThumbs(){
  const list=$("letters");list.replaceChildren(...doc.info.values.map(thumb));
  const button=list.children[position];
  const dx=button.offsetLeft-list.firstChild.offsetLeft;
  if(dx<list.scrollLeft||dx+button.offsetWidth>list.scrollLeft+list.clientWidth)list.scrollLeft=dx;
}
function block(id,p,label,ix,t){
  const box=document.createElement("label"),bar=document.createElement("input"),num=document.createElement("input");
  bar.type="range";num.type="number";
  const lim={move:250,scale:35,axis:100}[p];
  for(const node of [bar,num]){
    node.min=-lim;node.max=lim;node.step=1;node.value=t;
    node.dataset.kind=p;node.dataset.index=ix;
    node.setAttribute("aria-label",label+(node===num?"の値":""));
    node.oninput=event=>{
      if(busy||node.value==="")return;
      if(!beforeSlider)beforeSlider=remember();
      const value=clamp(Math.round(Number(event.target.value))||0,-lim,lim);
      const e=adjust();e[p][ix]=value;modify(e);
      if(node===bar)num.value=value;else bar.value=value;
      paint(false);
    };
    node.onchange=node.onblur=()=>{
      if(beforeSlider){checkpoint(beforeSlider);beforeSlider=null;refreshThumbs()}
      if(node.isConnected)num.value=adjust()[p][ix];
    };
  }
  const text=document.createElement("span");text.textContent=label;
  const row=document.createElement("div");
  row.style.cssText="display:grid;grid-template-columns:5.5em minmax(45px,1fr) 4.75em;gap:8px;font-size:13px;align-items:center;margin:7px 0";
  row.append(text,bar,num);$(id).append(row);
}
function selectLayer(j){
  layer=j;point=$("island").checked?0:-1;beforeSlider=null;
  const v=glyph(),p=source(),t=current(),e=adjust();
  $("title").textContent=v.char+"　"+v.ids;
  const types=v.layers.map((origin,i)=>{
    const b=document.createElement("button");
    b.type="button";b.textContent=String(i+1)+"　"+origin.key;b.setAttribute("aria-pressed",String(i===j));
    b.onclick=()=>selectLayer(i);return b;
  });
  $("picker").replaceChildren(...types);
  let text=names[t.kind];
  if(t.count)text+="　"+t.count+" 例";
  if(t.examples)text+="　"+t.examples;
  if(p.parent)text+="　「"+p.parent+"」の中の部品";
  if(p.reason)text+="　"+p.reason;
  if(p.predicted&&!p.parent){
    const [x0,y0,x1,y1,cx,cy,area]=p.predicted.map(Math.round);
    text+="　推定値　幅 "+(x1-x0)+"　高さ "+(y1-y0)+"　重心 ("+cx+", "+cy+")　全角に占める黒 "+(area/10).toFixed(1)+"%";
    if(p.refit)text+="　位置を再調整";
  }
  if(t.totals){
    text+="　輪郭 "+t.totals.observed[0]+" 点 ／ 推定 "+Math.round(t.totals.expected[0])+" 点";
    if(t.totals.penalty>160)text+="　点数の差が大きいため要確認";
  }
  if(t.revision&&t.shift)text+="　線と余白から再推定　2部品の座標移動は平均 "+(t.shift.mean*1000/128).toFixed(1)+"（千分の一字）";
  if(t.correction)text+="　"+({marks:"点の配置を補正",repeat:"繰り返しの間隔を補正",complexity:"別の用例を使用"}[t.correction]||"");
  $("details").textContent=text;
  $("alts").replaceChildren();
  [p,...p.choices].forEach((alt,i)=>{
    const x=alt.base;
    let lx=9999,hx=-9999,ly=9999,hy=-9999;
    for(let k=0;k<x.length;k+=2){lx=Math.min(lx,x[k]);hx=Math.max(hx,x[k]);ly=Math.min(ly,x[k+1]);hy=Math.max(hy,x[k+1])}
    const b=document.createElement("button"),title=i===0?"初期案":Array.from(alt.examples).slice(0,2).join("");
    b.title=alt.examples||"初期案";b.append(picture([outline(alt,x).path],[lx-15,ly-15,hx-lx+30,hy-ly+30].join(" ")),title);
    b.classList.toggle("on",i===e.choice);b.setAttribute("aria-pressed",String(i===e.choice));
    b.onclick=()=>{if(!busy&&i!==e.choice){commit(clean(alt,i));selectLayer(j);refreshThumbs()}};
    $("alts").append(b);
  });
  $("alts").hidden=!p.choices.length;
  $("position").replaceChildren();
  for(const [k,name] of ["左右","上下"].entries())block("position","move",name,k,e.move[k]);
  for(const [k,name] of ["幅の増減 %","高さの増減 %"].entries())block("position","scale",name,k,e.scale[k]);
  $("learned").replaceChildren();
  const title=document.createElement("p");
  title.textContent=t.axes.length?"用例から学んだ動き":"この候補の独自の変化軸はありません。";
  $("learned").append(title);
  t.names.forEach((name,i)=>block("learned","axis",name,i,e.axis[i]));
  paint();
}
function paint(sync=true){
  if(!doc)return;
  const v=glyph(),e=adjust(),t=current(),x=geometry(t,e),show=$("showNodes").checked;
  const lines=paths(v);
  const d=$("ink");
  $("lines").style.display=$("showGrid").checked?"":"none";
  d.replaceChildren();
  lines.forEach((form,j)=>{
    const tag=document.createElementNS(svgns,"path");
    tag.setAttribute("d",form);tag.dataset.part=j;
    tag.setAttribute("fill",j===layer&&$("colored").checked?green:inkColor);d.append(tag);
  });
  const base=$("before").checked?'<path stroke="'+red+'" fill="none" stroke-width="2.5" d="'+outline(source(),source().base).path+'"/>':"";
  $("knots").innerHTML=base+(show?outline(t,x,true,e.hidden).marks:"")+ringTools(t,x,e);
  if(sync){
    for(const el of $("controls").querySelectorAll("[data-kind]"))el.value=e[el.dataset.kind][+el.dataset.index];
  }
  const prefix=t.kind==="trace"?"輪郭化":"部品 "+(layer+1);
  $("caption").textContent=prefix+"　"+(t.ends.length-e.hidden.length)+" 輪郭を印字　"+t.on.length+" 点。"+($("island").checked?"動かす輪郭の近くを押すか番号を選択。":show?"点を選んでドラッグ、または矢印キーで移動。":"描画面で部品を選び、ドラッグで移動。");
  $("chosen").textContent=point<0?"点は未選択":"点 "+(point+1)+"　"+anchor(x,point);
  const notes=[];
  if(v.traced)notes.push("この字には画像から起こした輪郭があります。");
  if(v.train)notes.push("この字または同じ式の完成例が学習内にあります。");
  if(v.missing>.27||v.surplus>.23)notes.push("初期案は予測と大きく異なります。過不足を確認してください。");
  if(x.some(a=>a<0||a>1000))notes.push("選択した部品の点が全角の枠を越えています。");
  $("warning").textContent=notes.join(" ");
  const n=Math.min(doc.info.values.length,6);
  const ref=$("target").getContext("2d");
  ref.drawImage(images.estimate,128*(position%n),128*Math.floor(position/n),128,128,0,0,128,128);
  for(const [id,items] of [["normal",paths(v,true)],["live",lines]]){
    const ctx=$(id).getContext("2d");ctx.setTransform(.128,0,0,.128,0,0);
    ctx.clearRect(0,0,1000,1000);ctx.fillStyle=inkColor;
    for(const path of items)ctx.fill(new Path2D(path));
  }
  $("stats").textContent=doc.info.values.length+" 字中 "+Object.keys(edits).length+" 字を調整。"+
     (onDisk()?"切り替えた組の調整はこのページで保持。":saved===JSON.stringify(edits)?"印字用のデータを作成済み。":"保存時に印字データを更新。");
}

function neighbors(t,i){
  const end=t.ends.findIndex(n=>n>i),a=end?t.ends[end-1]:0,b=t.ends[end]-1;
  return [i===a?b:i-1,i===b?a:i+1];
}
function linkSet(t,x,i,k){
  const seen=new Set([i]);
  if($("island").checked){const id=ringAt(t,i);for(let j=ringStart(t,id);j<t.ends[id];j++)seen.add(j);return seen}
  if(!$("link").checked)return seen;
  if(t.on[i])for(const j of neighbors(t,i))if(!t.on[j])seen.add(j);
  for(const u of seen)for(const v of neighbors(t,u))if(x[2*u+k]===x[2*v+k])seen.add(v);
  return seen;
}
function begin(){
  const e=adjust(),t=current(),x=geometry(t,e);
  return {snapshot:remember(),e,point,sets:point<0?null:[linkSet(t,x,point,0),linkSet(t,x,point,1)]};
}
function change(g,dx,dy){
  const e=clone(g.e),amount=[dx,dy].map(Math.round);
  if(g.point<0)e.move=e.move.map((v,k)=>clamp(v+amount[k],-250,250));
  else{
    const shifts=new Map(e.nodes.map(([j,x,y])=>[j,[x,y]]));
    for(const k of [0,1]){
      let lo=-500,hi=500;
      for(const j of g.sets[k]){
        const a=shifts.get(j)?.[k]||0;
        lo=Math.max(lo,-250-a);hi=Math.min(hi,250-a);
      }
      for(const j of g.sets[k]){
        if(!shifts.has(j))shifts.set(j,[0,0]);
        shifts.get(j)[k]+=clamp(amount[k],lo,hi);
      }
    }
    e.nodes=Array.from(shifts,([j,x])=>[j,...x]).filter(row=>row[1]||row[2]).sort((a,b)=>a[0]-b[0]);
  }
  modify(e);paint();
}
const canvas=$("glass");
function xy(event){
  const p=new DOMPoint(event.clientX,event.clientY);
  return p.matrixTransform(canvas.getScreenCTM().inverse());
}
canvas.onpointerdown=event=>{
  if(!doc||busy||gesture||event.button!==0)return;
  const p=xy(event);let which=-1;
  if($("showNodes").checked){
    const t=current(),edit=adjust(),x=geometry(t,edit);
    let best=Math.max(10,16/canvas.getScreenCTM().a);
    for(let j=0;j<t.on.length;j++){
      if(edit.hidden.includes(ringAt(t,j)))continue;
      const d=Math.hypot(p.x-x[2*j],p.y-x[2*j+1]);
      if(d<best){which=j;best=d}
    }
  }
  if(which<0&&event.target.dataset.part!=null&&+event.target.dataset.part!==layer)
    selectLayer(+event.target.dataset.part);
  if($("island").checked){
    const t=current(),e=adjust(),x=geometry(t,e);
    let best=Infinity;
    const ctx=$("live").getContext("2d");
    ctx.save();ctx.resetTransform();
    for(let i=0;i<t.ends.length;i++){
      if(e.hidden.includes(i))continue;
      const path=new Path2D(isolate(t,x,i)),start=ringStart(t,i);
      let distance=Infinity;
      for(let j=start;j<t.ends[i];j++)distance=Math.min(distance,Math.hypot(p.x-x[j*2],p.y-x[j*2+1]));
      if(!ctx.isPointInPath(path,p.x,p.y))distance+=60;
      if(distance<best){best=distance;which=start}
    }
    ctx.restore();
  }
  point=which;
  event.preventDefault();canvas.focus({preventScroll:true});
  canvas.setPointerCapture(event.pointerId);
  gesture={...begin(),p,ptr:event.pointerId};paint(false);
};
canvas.onpointermove=event=>{
  if(!gesture||gesture.ptr!==event.pointerId)return;
  const p=xy(event);change(gesture,p.x-gesture.p.x,p.y-gesture.p.y);
};
canvas.onpointerup=canvas.onlostpointercapture=canvas.onpointercancel=event=>{
  if(!gesture||gesture.ptr!==event.pointerId)return;
  checkpoint(gesture.snapshot);gesture=null;refreshThumbs();
};
canvas.onkeydown=event=>{
  if(!doc||busy||gesture)return;
  const moves={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]};
  if(event.key==="Escape"){point=-1;$("island").checked=false;paint(false);return}
  if(!Object.hasOwn(moves,event.key))return;
  event.preventDefault();
  const g=begin();change(g,...moves[event.key].map(x=>x*(event.shiftKey?10:1)));
  checkpoint(g.snapshot);refreshThumbs();
};
function download(name,data,type){
  const url=URL.createObjectURL(new Blob([data],{type}));
  const node=document.createElement("a");
  node.href=url;node.download=name;node.click();
  setTimeout(()=>URL.revokeObjectURL(url),15000);
}
function status(text,bad=false){
  $("flash").textContent=text;$("flash").classList.toggle("caution",bad);
}
function lock(on){
  busy=on;
  for(const node of document.querySelectorAll("#space button,#space input,#space textarea,#space select"))node.disabled=on;
  $("space").setAttribute("aria-busy",String(on));historyButtons();
}
async function post(query){
  if(onDisk())return readLocal(query);
  const res=await fetch("api",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(query)});
  const body=await res.json();
  if(body.error||!res.ok)throw Error(body.error||"作字に失敗しました。");
  return body;
}
function spec(){
  return {kind:"native",engine:$("engine").value,style:$("style").value,
       text:$("text").value.trim(),ids:$("ids").value.trim().split(/\s+/).filter(Boolean),mode:"backoff"};
}
function form(obj){
  if(onDisk()){
    $("batchText").textContent=obj.text;
    $("groupSelect").value=String(shelf.groups.filter(v=>v.info.style===obj.style).findIndex(v=>sheetID(obj)===sheetID(v.info)));
  }
  $("text").value=obj.text||"";
  $("ids").value=(obj.ids||[]).join(" ");
  for(const k of ["style","engine"]){
    if([...$(k).options].some(o=>obj[k]===o.value))$(k).value=obj[k];
  }
}
async function generate(q=spec(),preserve={}){
  if(busy)return;
  if(!q.text&&!q.ids.length)return status("漢字か構成式を入力してください。",true);
  lock(true);status("用例を照合し、組み合わせと輪郭を計算しています。");
  try{
    const result=await post({...q,edits:preserve});
    const im=new Image();im.src="data:image/png;base64,"+result.preview.estimate;await im.decode();
    if(onDisk()&&request)bySet.set(sheetID(request),clone(edits));
    doc=result;images.estimate=im;
    edits=clone(doc.info.edits);request=q;saved=JSON.stringify(edits);
    position=0;undo=[];redo=[];
    $("drawing").hidden=false;$("tools").hidden=false;
    form(request);
    refreshThumbs();selectLayer(0);
    const t=doc.info.values.filter(v=>v.traced).length;
    if(onDisk()){
      status(doc.info.values.length+" 字 ／ "+$("engine").selectedOptions[0].textContent+"。");return;
    }
    status(doc.info.values.length+" 字を組みました。"+(t?t+" 字で画像の輪郭を使用。":"すべて部品の輪郭を使用。"));
    const params=new URLSearchParams({style:q.style,engine:q.engine,text:q.text,ids:q.ids.join(" ")});
    history.replaceState(null,"",location.pathname+"?"+params);
  }catch(err){
    status(err.message+(doc?"　画面は前回の結果です。":""),true);
  }finally{lock(false)}
}
const decode=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
async function output(kind){
  if(!doc||busy)return;
  const opts={...request,edits};
  if(kind==="save"){
    download("edits.json",JSON.stringify(opts,null,1)+"\n","application/json");return;
  }
  lock(true);
  try{
    if(onDisk()){
      offlineFiles(kind,opts);
      if(kind!=="svg"){saved=JSON.stringify(edits);paint(false)}
      return;
    }
    if(saved!==JSON.stringify(edits)){
      $("stats").textContent="編集を反映したフォントを作成しています。";
      doc=await post(opts);saved=JSON.stringify(edits);
      status("変更を反映しました。");paint(false);
    }
    const stem="u"+glyph().assignment.toString(16)+".svg";
    if(kind==="font")download(doc.info.font,decode(doc.font),"font/otf");
    if(kind==="zip")download("InkLabForms-"+doc.info.style+".zip",decode(doc.zip),"application/zip");
    if(kind==="svg")download(stem,doc.svg[stem],"image/svg+xml");
  }catch(e){status(e.message,true);$("stats").textContent=e.message}
  finally{lock(false)}
}
for(const id of ["font","svg","zip","save"])$(id).onclick=()=>output(id);
$("ringChoice").onchange=()=>{point=ringStart(current(),+$("ringChoice").value);paint(false);canvas.focus({preventScroll:true})};
$("omit").onclick=()=>{
  if(point<0||busy)return;
  const e=adjust(),t=current(),id=ringAt(t);
  if(e.hidden.includes(id))e.hidden=e.hidden.filter(i=>i!==id);
  else{
    if(e.hidden.length+1>=t.ends.length)return status("この部品の輪郭を一つ以上残してください。",true);
    e.hidden.push(id);e.hidden.sort((a,b)=>a-b);
  }
  commit(e);paint(false);refreshThumbs();
  status("この部品の輪郭を "+(t.ends.length-e.hidden.length)+" 本印字します。");
};
$("ringReset").onclick=()=>{
  if(point<0||busy)return;
  const t=current(),e=adjust();
  e.nodes=e.nodes.filter(([i])=>ringAt(t,i)!==ringAt(t));
  commit(e);paint(false);refreshThumbs();
};
$("island").onchange=()=>{
  if($("island").checked){$("showNodes").checked=false;if(point<0)point=0}
  else point=-1;
  canvas.style.cursor="move";paint(false);
};
for(const id of ["showGrid","showNodes","before","colored"])$(id).onchange=()=>{
  if(id==="showNodes"){$("island").checked=false;point=-1}
  if(!$("showNodes").checked&&!$("island").checked)point=-1;
  canvas.style.cursor=$("showNodes").checked?"crosshair":"move";paint(false);
};
$("file").onchange=async e=>{
  const f=e.target.files?.[0];
  if(!f||busy)return;
  try{
    if(f.size>1500000)throw Error("編集ファイルが大きすぎます。");
    const v=JSON.parse(await f.text());
    if(v.kind!=="native"||typeof v.text!=="string"||!Array.isArray(v.ids)||typeof v.edits!=="object")
      throw Error("この画面の edits.json を選んでください。");
    if(v.mode&&v.mode!=="backoff")throw Error("この構成方針はコマンドの --restore で再開してください。");
    const record={kind:"native",style:v.style,engine:v.engine,text:v.text,mode:v.mode||"backoff",ids:v.ids};
    if(v.detail!=null)record.detail=v.detail;
    await generate(record,v.edits);
  }catch(err){status(err.message,true)}
  e.target.value="";
};
$("undo").onclick=()=>useHistory(undo,redo);
$("redo").onclick=()=>useHistory(redo,undo);
$("unpin").onclick=()=>{const e=adjust();e.nodes=[];commit(e);point=-1;paint();refreshThumbs()};
$("reset").onclick=()=>{commit(clean(source()));selectLayer(layer);refreshThumbs()};
$("recipe").onsubmit=e=>{e.preventDefault();generate()};
$("mob").onclick=()=>$("tools").scrollIntoView({block:"start"});
$("recipe").oninput=e=>{if(doc&&e.target.id!=="file")status("入力が変わりました。保存の対象は現在の描画面です。")};
for(const [title,text,ids] of examples){
  const b=document.createElement("button");b.textContent=title;b.type="button";
  b.onclick=()=>{$("text").value=text;$("ids").value=ids;generate()};
  $("samples").append(b);
}
function init(){
  if(onDisk()){startShelf();return}
  if(location.protocol==="file:"){status("ローカルの作字サーバーから開いてください。",true);return}
  const q=spec();
  for(const k of ["text","style","engine"])if(args.has(k))q[k]=args.get(k);
  if(args.has("ids")){
    q.ids=args.get("ids").trim().split(/\s+/).filter(Boolean);
    if(!args.has("text"))q.text="";
  }
  if(q.ids.length>12||Array.from(q.text).length>12)return status("12字までを指定してください。",true);
  form(q);generate(spec());
}
init();
