"use strict";
const pairReady=PairEngine.open();
const $=id=>document.getElementById(id),$$=q=>document.querySelectorAll(q);
const svgNS="http://www.w3.org/2000/svg";
function el(tag,c="",text=""){
  const e=document.createElement(tag);
  if(c)e.className=c;e.textContent=text;return e;
}
function svg(tag,attrs={}){
  const e=document.createElementNS(svgNS,tag);
  for(const [k,v]of Object.entries(attrs))e.setAttribute(k,v);
  return e;
}
const clone=x=>JSON.parse(JSON.stringify(x));
const cap=(v,lo,hi)=>Math.max(lo,Math.min(hi,v));
const names={mincho:"明朝",gothic:"ゴシック"};
const roles={"⿰":["左","右"],"⿱":["上","下"]};
const classes={train:"学習字",val:"検証字",test:"試験字",gallery:"別掲字",outside:"評価外"};
const tools=[["dx","横",-200,200],["dy","縦",-200,200],["sx","幅 %",60,145],["sy","丈 %",60,145]];
const cpName=n=>"U+"+n.toString(16).toUpperCase().padStart(4,"0");
const isPrivate=cp=>cp>=0xe000&&cp<=0xf8ff||cp>=0xf0000&&cp<=0x10fffd&&cp%65536<65534;
const label=cp=>isPrivate(cp)?cpName(cp):String.fromCodePoint(cp);
const MAX=96;
let pen,state={style:"mincho",current:null,tray:{mincho:[],gothic:[]}},mode="parts",slot=0,focus=-1;
let live=null,now=null,op="⿰",drag=null,frame=null;
const undo=[],redo=[],cache=new Map();
const current=()=>state.current,items=()=>state.tray[state.style];
const key=s=>s.op+s.a+s.b;
function message(msg,bad=false){
  $("status").textContent=msg;$("status").classList.toggle("bad",bad);
  if(bad&&$("status").getBoundingClientRect().bottom<0)$("status").scrollIntoView({block:"center"});
}
function explain(e){message(e.message||String(e),true)}
function button(text,action,title){
  const b=el("button","",text);b.type="button";if(title)b.title=title;
  b.addEventListener("click",()=>{try{action()}catch(e){explain(e)}});return b;
}
function toggle(group,field,val){
  for(const b of $$("#"+group+" [data-"+field+"]"))b.setAttribute("aria-pressed",String(b.dataset[field]===String(val)));
}
function take(){
  const z=JSON.stringify(state);
  if(undo.at(-1)!==z)undo.push(z);
  if(undo.length>48)undo.shift();
  redo.length=0;synchronizeHistory();
}
function synchronizeHistory(){
  $("undo").disabled=!undo.length;$("redo").disabled=!redo.length;
}
function historyStep(forward){
  const past=forward?redo:undo,future=forward?undo:redo;
  if(!past.length)return;
  future.push(JSON.stringify(state));state=JSON.parse(past.pop());focus=-1;refresh();
  message(forward?"やり直しました。":"一つ戻しました。");
}
function trial(s,style=state.style){
  const name=JSON.stringify([style,s.op,s.a,s.b,s.choice]);
  if(!cache.has(name)){
    if(cache.size>=240)cache.delete(cache.keys().next().value);
    cache.set(name,pen.draw(style,s.op,s.a,s.b,s.choice));
  }
  return cache.get(name);
}
function rowOf(s,style=state.style){return pairRow(s.cp,trial(s,style),s.amount,s.edits)}
function cpOf(input){
  const raw=input.trim();
  const cp=/^U\+[0-9A-F]{4,6}$/i.test(raw)?parseInt(raw.slice(2),16):[...raw].length===1?raw.codePointAt(0):-1;
  if(!isPrivate(cp)&&!(cp>=0x3400&&cp<=0x4dbf||cp>=0x4e00&&cp<=0x9fff||cp>=0xf900&&cp<=0xfaff||
    cp>=0x20000&&cp<=0x2ee5f||cp>=0x2f800&&cp<=0x2fa1f||cp>=0x30000&&cp<=0x323af))
    throw Error("漢字一文字か、U+E000 のような私用文字の番号を入力してください。");
  return cp;
}
function privateCp(){
  const used=new Set(items().map(q=>q.cp));
  let cp=0xe000;while(used.has(cp))cp++;return cp;
}
function blank(cp,op,a,b){
  return {cp,op,a,b,choice:[0,0],amount:100,edits:[pairDefaults(),pairDefaults()]};
}
function reading(input,style=state.style){
  const raw=input.trim().replace(/\s/g,"");
  if(!raw)throw Error("漢字一字または ⿰木土 のような構成式を入力してください。");
  if(roles[raw[0]]){
    for(const a of pen.books[style].positions[raw[0]+"0"]){
      if(!raw.startsWith(raw[0]+a))continue;
      const b=raw.slice(a.length+1);
      if(pen.options(style,raw[0],1,b).length)return blank(privateCp(),raw[0],a,b);
    }
    throw Error("この式の二つの部品を引けません。下の欄から位置ごとの用例を選べます。");
  }
  const cp=cpOf(raw),c=String.fromCodePoint(cp);
  const r=pen.lookup(style,c);
  if(!r)throw Error("「"+label(cp)+"」にはこの書体で使える二部品の組み合わせがありません。左右・上下を指定して部品を選べます。");
  return blank(cp,r.op,r.a,r.b);
}
function badge(s){
  const hit=pen.lookup(state.style,String.fromCodePoint(s.cp));
  return hit&&key(s)===key(hit)?hit:null;
}
function choose(s,keep=true,style=state.style){
  const shape=trial(s,style);
  if(keep)take();
  state.style=style;state.current=clone(s);slot=0;focus=-1;
  refresh();message(names[style]+"の"+key(s)+"を組みました。"+shape.raw.length/4+" 点　"+shape.ms.toFixed(1)+" ms");
}
function changeType(style){
  if(style===state.style)return;
  const last=current(),s=blank(last.cp,last.op,last.a,last.b);
  const inShelf=state.tray[style].find(t=>t.cp===s.cp&&key(t)===key(s));
  choose(inShelf||s,true,style);
}
function nextRequest(){
  const s=reading($("request").value);
  const old=items().find(t=>t.cp===s.cp&&key(t)===key(s));
  choose(old||s);
}
function manual(){
  const a=$("key0").value.trim(),b=$("key1").value.trim();
  const s=blank(privateCp(),op,a,b);
  if(key(current())===key(s))return message("今の組み合わせと同じです。用例または移動量を変えて比べられます。");
  choose(s);
}
function miniature(row,only=-1,fill="currentColor"){
  const f=svg("svg",{viewBox:"-12 -12 1024 1024","aria-hidden":true});
  for(const [j,part]of row.parts.entries()){
    f.append(svg("path",{d:pairPath(part),fill:only<0||j===only?fill:"#dddcd4"}));
  }
  return f;
}
function choices(j){
  const list=$("choices"+j),hint=$("hint"+j),wanted=$("key"+j).value.trim(),s=current();
  list.replaceChildren();hint.textContent="";
  const candidate=pen.options(state.style,op,j,wanted);
  const keys=pen.books[state.style].positions[op+j],show=op===s.op&&wanted===(j?s.b:s.a);
  if(!show||!candidate.length){
    const matches=keys.filter(k=>k.includes(wanted)).slice(0,7);
    hint.textContent=candidate.length?"この位置で使えます。両方の部品を決めてから組んでください。":
      matches.length?"部品を選択":"この位置に用例がありません。";
    for(const k of matches)list.append(button(k,()=>{$("key"+j).value=k;choices(j)}));
    return;
  }
  for(const [i,entry] of candidate.entries()){
    const alt=clone(s);alt.choice[j]=i;alt.edits[j]=pairDefaults();
    const b=button("",()=>{
      if(s.choice[j]===i){pickSlot(j);return}
      const updated=clone(current());updated.choice[j]=i;updated.edits[j]=pairDefaults();
      trial(updated);take();state.current=updated;focus=-1;slot=j;
      refresh();message("用例を入れ替え、両方の部品に対して再推定しました。");
    },"この代表を含む字　"+entry.chars);
    const pic=pairRow(alt.cp,trial(alt),0);
    b.append(miniature(pic,j,j?"#a1482e":"#006c62"),el("b","",[...entry.chars].slice(0,2).join("")),el("small","",entry.count+" 字"));
    b.setAttribute("aria-pressed",String(i===s.choice[j]));
    b.setAttribute("aria-label",roles[s.op][j]+"の用例 "+(i+1)+"　"+entry.chars);
    list.append(b);
  }
  const used=candidate[s.choice[j]];
  hint.textContent="用例　"+[...used.chars].slice(0,7).join("・")+(used.count>[...used.chars].length?" など":"");
}
function configureSlots(next,reset=false){
  op=next;toggle("op","op",op);
  const book=pen.books[state.style],s=current();
  for(let j=0;j<2;j++){
    const input=$("key"+j);
    if(reset)input.value=j?s.b:s.a;
    $("role"+j).textContent=roles[op][j];
    const keys=book.positions[op+j],list=$("keys"+j);
    const stamp=state.style+op+j;
    if(list.dataset.key!==stamp){
      const f=document.createDocumentFragment();
      for(const token of keys){const o=el("option");o.value=token;f.append(o)}
      list.replaceChildren(f);list.dataset.key=stamp;
    }
    input.title=roles[op][j]+"に置ける "+keys.length.toLocaleString("ja-JP")+" 種";
    choices(j);
  }
}
function samples(){
  $("examples").replaceChildren();
  for(const c of "杜桜綾評蓋草飴"){
    if(pen.lookup(state.style,c))$("examples").append(button(c,()=>{$("request").value=c;nextRequest()}));
  }
  $("examples").append(button("別の字",()=>{
    const tests=Array.from(pen.register.values()).filter(r=>r.split==="test"&&r.mask===3&&r.char!==label(current().cp));
    choose(reading(tests[Math.floor(Math.random()*tests.length)].char));
  }));
}
function locate(){
  const s=current(),hit=badge(s);
  const info=hit?classes[hit.split]:isPrivate(s.cp)?"私用字":"指定の組み合わせ";
  $("request").value=hit?hit.char:key(s);
  $("formula").textContent=(hit?hit.char+"　":"")+key(s);$("category").textContent=info;
  $("origin").textContent=cpName(s.cp)+"　"+info+"　"+(hit?(hit.japan?"J 指定の式":"J 指定なし・要確認"):"文字番号は試し刷りで変更できます。");
  $("matches").replaceChildren();
  const matches=(pen.reverse.get(key(s))||[]).filter(t=>pen.lookup(state.style,t.char)&&t!==hit);
  if(matches.length){
    $("matches").append("同じ式の文字");
    for(const other of matches.slice(0,6))$("matches").append(button(other.char,()=>choose({...current(),cp:other.char.codePointAt(0)}),cpName(other.char.codePointAt(0))));
  }
  const roleCount=pen.books[state.style].entries.size.toLocaleString("ja-JP");
  $("size").textContent=names[state.style]+"の位置別部品 "+roleCount+" 通り。番号の部品は構成表の識別子です。";
  $("point").value=cpName(s.cp);configureSlots(s.op,true);samples();
}

function drawHandles(part){
  const layer=$("knots"),{on,coords,ends}=part;
  const x=i=>coords[2*i],y=i=>coords[2*i+1];
  let first=0;
  for(const end of ends){
    for(let i=first;i<end;i++)if(!on[i]){
      const k=on[i-1]?i-1:i+1===end?first:i+1;
      layer.append(svg("line",{x1:x(i),y1:y(i),x2:x(k),y2:y(k)}));
    }
    first=end;
  }
  for(const k of [false,true]){
    for(let i=0;i<on.length;i++)if(on[i]===k){
      const selected=focus===i,w=selected?14:k?9:7;
      const p=k?svg("rect",{x:x(i)-w,y:y(i)-w,width:2*w,height:2*w}):svg("circle",{cx:x(i),cy:y(i),r:w});
      p.setAttribute("fill",selected?"#ffbf35":k?"#fefdf9":"#a0f4d3");p.setAttribute("stroke",selected?"#823921":"#005856");
      p.dataset.node=i;p.dataset.slot=slot;
      const t=svg("title");t.textContent=(k?"節点":"制御点")+" "+(i+1)+"　"+x(i)+" / "+y(i);p.append(t);layer.append(p);
    }
  }
}
function setKnobs(){
  const s=current(),edit=s.edits[slot];
  for(const [k] of tools){
    $(k).value=edit[k];
    if(document.activeElement!==$(k+"Val"))$(k+"Val").value=edit[k];
  }
  for(const [j,b]of [...$$("#side button")].entries())b.textContent=roles[s.op][j]+"　"+[...[s.a,s.b][j]].slice(0,4).join('');
  toggle("side","side",slot);toggle("views","view",mode);
  toggle("levels","level",s.amount);
  $("strength").value=s.amount;$("percent").value=s.amount+"%";
  $("handle").replaceChildren();
  if(focus>=0&&mode==="nodes"){
    const p=now.parts[slot];
    $("handle").append(el("div","",(p.on[focus]?"節点 ":"制御点 ")+(focus+1)+"　横 "+p.coords[2*focus]+"　縦 "+p.coords[2*focus+1]));
    $("handle").append(button("選択点の移動を消す",()=>{take();delete current().edits[slot].offsets[focus];paint()}));
  }else{
    $("handle").textContent="位置は1,000分の1字。右と下が正。ドラッグまたは矢印キーで調整。";
  }
}
function paint(){
  const s=current();
  now=pairRow(s.cp,live,s.amount,s.edits);
  const base=pairRow(s.cp,live,0);
  $("before").replaceChildren();$("ink").replaceChildren();$("knots").replaceChildren();
  $("grid").style.display=$("mesh").checked?"":"none";
  const clips=now.parts.some(p=>p.coords.some(n=>n<0||n>1000));
  for(const [j,part]of now.parts.entries()){
    if(mode==="diff")$("before").append(svg("path",{d:pairPath(base.parts[j]),fill:"#d66747"}));
    const color=mode==="parts"?["#006a61","#a7432a"][j]:mode==="diff"?"#279c9a":mode==="nodes"&&j!==slot?"#c2c9c3":"#152121";
    const path=svg("path",{d:pairPath(part),fill:color,"data-slot":j});
    if(mode==="diff")path.style.mixBlendMode="multiply";
    $("ink").append(path);
  }
  if(mode==="nodes")drawHandles(now.parts[slot]);
  $("legend").textContent=({parts:"緑が"+roles[s.op][0]+"、赤が"+roles[s.op][1]+"。つかんだ部品だけ動かせます。",diff:"赤は据え置き、緑は今の形、濃い部分は重なり。",print:"墨一色の試し刷り。部品を選んで動かせます。",nodes:"四角は節点、丸は制御点。選択後は矢印、Shift で10単位。"})[mode]+(clips?"　枠外に点があります。":"");
  const extra=[[base,"据え置き"],[now,"今の形"]].map(([p,t])=>{
    const box=el("figure");box.append(miniature(p),el("figcaption","",t));return box;
  });
  $("thumbnails").replaceChildren(...extra);
  const distances=[];
  for(const p of live.parts)for(let i=0;i<p.on.length;i++)distances.push(Math.hypot(p.step[2*i],p.step[2*i+1])*1000/128*s.amount/100);
  $("measure").textContent="推定による移動　平均 "+(distances.reduce((a,b)=>a+b,0)/distances.length).toFixed(1)+"　最大 "+Math.max(...distances).toFixed(1)+"（千分の一字）";
  setKnobs();assigned();
  if(frame===null)frame=requestAnimationFrame(()=>{frame=null;preview()});
}
function pickSlot(j){
  slot=j;focus=-1;paint();
}
function coordinates(e){
  const p=new DOMPoint(e.clientX,e.clientY).matrixTransform($("drawing").getScreenCTM().inverse());
  return [p.x,p.y];
}
function start(e){
  if(e.button!==0||drag||!e.isPrimary)return;
  const t=e.target.dataset;
  if(t.slot===undefined){focus=-1;paint();return}
  e.preventDefault();$("drawing").focus({preventScroll:true});
  slot=+t.slot;focus=t.node===undefined?-1:+t.node;
  drag={id:e.pointerId,base:clone(current().edits[slot]),pos:coordinates(e),started:false};
  $("drawing").setPointerCapture(e.pointerId);paint();
}
function shift(base,dx,dy){
  const edit=current().edits[slot];
  if(focus>=0){
    const [u,v]=base.offsets[focus]||[0,0];
    edit.offsets[focus]=[cap(u+dx,-550,550),cap(v+dy,-550,550)];
  }else{
    edit.dx=cap(base.dx+dx,-200,200);edit.dy=cap(base.dy+dy,-200,200);
  }
}
function move(e){
  if(!drag||drag.id!==e.pointerId)return;
  const [x,y]=coordinates(e),dx=Math.round(x-drag.pos[0]),dy=Math.round(y-drag.pos[1]);
  if(!drag.started){
    if(!dx&&!dy)return;
    take();drag.started=true;
  }
  shift(drag.base,dx,dy);paint();
}
function release(e){
  if(drag&&drag.id===e.pointerId)drag=null;
}
function keypress(e){
  if(e.isComposing||/^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName))return;
  if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==="z"){e.preventDefault();historyStep(e.shiftKey);return}
  const dir={ArrowDown:[0,1],ArrowUp:[0,-1],ArrowLeft:[-1,0],ArrowRight:[1,0]}[e.key];
  if(!dir||document.activeElement!==$("drawing")||drag)return;
  e.preventDefault();if(!e.repeat)take();
  shift(current().edits[slot],...dir.map(v=>v*(e.shiftKey?10:1)));paint();
}
function refresh(){
  live=trial(current());focus=-1;toggle("type","style",state.style);
  locate();paint();synchronizeHistory();cards();
}
function shown(){
  return items().length?items():[current()];
}
function assigned(){
  let cp;
  try{cp=cpOf($("point").value)}catch{
    $("assigned").textContent="漢字または私用文字の文字番号を入力してください。";return;
  }
  const orig=pen.lookup(state.style,String.fromCodePoint(cp)),stored=items().find(t=>t.cp===cp);
  const incorrect=!isPrivate(cp)&&(!orig||key(orig)!==key(current()));
  $("assigned").textContent=(isPrivate(cp)?"私用領域":String.fromCodePoint(cp))+"　"+cpName(cp)+(incorrect?"　辞書の構成式と一致しません。割り当てを確認してください。":"")+
    (stored?"　同じ番号の試し刷りを置き換えます。":"");
  $("keep").textContent=stored?"組版を更新":"組版に加える";
  const pending=items().length&&!items().some(t=>JSON.stringify(t)===JSON.stringify(current()));
  $("scope").textContent=items().length?names[state.style]+"の試し刷り "+items().length+" 字を保存"+(pending?"。作字中の変更は「"+$("keep").textContent+"」で反映。":""):"作字中の1字を保存";
  $("scope").style.color=pending?"var(--wine)":"";
}
function keep(){
  const cp=cpOf($("point").value),s={...clone(current()),cp};
  const at=items().findIndex(q=>q.cp===cp);
  if(at<0&&items().length>=MAX)throw Error("一度に保存できるのは "+MAX+" 字までです。");
  if(!badge(s)&&!isPrivate(cp)&&!confirm("構成表と異なる組み合わせです。「"+label(cp)+"」に割り当てますか。"))return;
  take();if(at>=0)items()[at]=s;else items().push(s);
  state.current=clone(s);refresh();message("試し刷りに "+label(cp)+" を置きました。");
}
function many(){
  const chars=[...new Set([...$("many").value].filter(c=>!/[\s、。]/.test(c)))];
  if(!chars.length)throw Error("まとめて組む文字を入力してください。");
  const known=new Set(items().map(s=>s.cp)),extra=[],missed=[];
  for(const c of chars){
    if(known.has(c.codePointAt(0)))continue;
    if(extra.length+items().length>=MAX)throw Error("試し刷りは "+MAX+" 字以内にしてください。");
    if(!pen.lookup(state.style,c)){missed.push(c);continue}
    const s=reading(c);trial(s);extra.push(s);
  }
  if(extra.length){take();items().push(...extra);refresh()}
  const note=extra.length+" 字を追加。"+(missed.length?"用例がない字　"+missed.join(""):"同じ文字は残しました。");
  message(note);$("assigned").textContent=note;
}
function removeOne(){
  const at=items().findIndex(q=>q.cp===current().cp);
  if(at<0)return;
  take();items().splice(at,1);cards();preview();assigned();
  message("試し刷りから外しました。作字中の形はそのままです。");
}
function cards(){
  const block=$("cards");block.replaceChildren();
  for(const s of items()){
    const b=button("",()=>{choose(s);$("art").scrollIntoView({block:"start"})},cpName(s.cp)+"　"+key(s));
    b.append(miniature(rowOf(s)),el("span","",label(s.cp)));
    b.setAttribute("aria-pressed",String(s.cp===current().cp));block.append(b);
  }
  $("remove").disabled=!items().some(t=>t.cp===current().cp);
  $("total").textContent=names[state.style]+"　"+(items().length?items().length+" / "+MAX+" 字":"未登録・作字中の一字を表示中");
}
function preview(){
  const container=$("specimen"),box=el("div",$("tategaki").checked?"vertical":"");
  const size=$("printSize").value;
  $("px").value=size+" px";container.classList.toggle("dark",$("invert").checked);
  for(const s of shown()){
    const f=miniature(rowOf(s));f.setAttribute("viewBox","0 0 1000 1000");f.setAttribute("width",size);f.setAttribute("height",size);
    f.style.overflow="visible";f.onclick=()=>choose(s);box.append(f);
  }
  container.replaceChildren(box);
}
function transfer(){
  const s=current(),id=live.parts[slot].source.g;
  const targets=items().filter(t=>t.cp!==s.cp&&trial(t).parts[slot].source.g===id&&t.op===s.op);
  if(!targets.length){$("assigned").textContent="同じ用例の字が試し刷りにありません。";message($("assigned").textContent);return}
  if(!confirm(targets.map(t=>label(t.cp)).join("、")+" の "+roles[s.op][slot]+" の手動補正を置き換えますか。"))return;
  take();for(const target of targets)target.edits[slot]=clone(s.edits[slot]);
  cards();preview();assigned();message(targets.length+" 字に手動補正を写しました。");
}

function download(bytes,name,mime){
  const a=el("a");a.download=name;
  a.href=URL.createObjectURL(bytes instanceof Blob?bytes:new Blob([bytes],{type:mime}));
  document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),20000);
}
function exportAll(){
  if(!items().length&&cpOf($("point").value)!==current().cp)throw Error("変更した文字番号を確定するには、先に「組版に加える」を押してください。");
  const drafts=shown(),rows=drafts.map(s=>rowOf(s));
  const {ps,bytes}=pen.font(state.style,rows);
  const positions=rows.map(row=>row.parts.map(p=>p.coords));
  const recipe={format:"ink-lab-compose/1",style:state.style,stamp:pen.stamp,mode:pen.mode,drafts,positions};
  const files={...pen.credits,[ps+".otf"]:bytes,"edit.json":JSON.stringify(recipe,null,2)+"\n"};
  const flat=rows.map(row=>({cp:row.cp,points:row.parts.flatMap(p=>{
    const ends=new Set(p.ends);
    return Array.from(p.on,(n,i)=>[p.coords[i*2],p.coords[i*2+1],Number(n)+(ends.has(i+1)?2:0)]).flat();
  })}));
  files["curves.json"]=JSON.stringify({format:"ink-lab-curves/1",style:state.style,rows:flat})+"\n";
  const register=["Unicode\tIDS\tSource 1\tCount 1\tSource 2\tCount 2"];
  for(const [i,s] of drafts.entries()){
    const parts=trial(s).parts.map(t=>t.source);
    files["svg/"+cpName(s.cp)+".svg"]=pairSVG(rows[i]);
    register.push([cpName(s.cp),key(s),...parts.flatMap(t=>[t.chars,t.count])].join("\t"));
  }
  files["sources.tsv"]=register.join("\n")+"\n";
  files["README.txt"]="作字実験室　偏と旁を組む\n"+names[state.style]+"　"+rows.length+" 字\n"+
    "試作 OTF と部品ごとにパスを残した SVG です。位置・形・欠画を校正してください。\n"+
    "1,000 単位で全角。横書きの原点は左上から下へ 880。空白は半角です。\n"+
    "curves.json は family.html「一字の直しを全体に」に読み込めます。\n"+
    "edit.json を同じ compose.html で読み込むと編集を再開できます。\n"+
    "書体資料は Adobe の Noto CJK。派生書体は SIL Open Font License 1.1。\n"+
    "権利表示と利用条件は同梱の NotoSansCJK-OFL.txt と NotoSerifCJK-OFL.txt にあります。\n";
  download(formZip(files),ps+".zip");message("試作フォント、SVG、記録と出典を保存しました。");
}
function sanitize(t,style){
  const check=(ok)=>{if(!ok)throw Error("編集記録に不正な値があります。")};
  function integer(z,min,max){check(Number.isInteger(z)&&z>=min&&z<=max);return z}
  check(t&&typeof t==="object"&&Number.isInteger(t.cp)&&["⿰","⿱"].includes(t.op));
  const cp=cpOf(cpName(t.cp));check(cp===t.cp);
  check([t.a,t.b].every(k=>typeof k==="string"&&k.length&&k.length<=256));
  check([t.choice,t.edits].every(p=>Array.isArray(p)&&p.length===2));
  const s=blank(cp,t.op,t.a,t.b);s.amount=integer(t.amount,0,160);
  for(let j=0;j<2;j++){
    const count=pen.options(style,s.op,j,j?s.b:s.a).length;
    s.choice[j]=integer(t.choice[j],0,count-1);
    const group=pen.options(style,s.op,j,j?s.b:s.a)[s.choice[j]];
    const x=t.edits[j],z=s.edits[j];
    check(x&&typeof x==="object"&&x.offsets&&typeof x.offsets==="object"&&!Array.isArray(x.offsets));
    for(const [k,_,lo,hi] of tools)z[k]=integer(x[k],lo,hi);
    for(const [i,p]of Object.entries(x.offsets)){
      check(String(+i)===i&&Array.isArray(p)&&p.length===2);
      z.offsets[integer(+i,0,group.n-1)]=p.map(q=>integer(q,-550,550));
    }
  }
  trial(s,style);return s;
}
async function restoreFile(file){
  if(!file)return;
  if(file.size>5_000_000)throw Error("編集記録が大きすぎます。");
  const data=JSON.parse(await file.text());
  if(!data||data.format!=="ink-lab-compose/1"||!Object.hasOwn(names,data.style)||
     !data.stamp||!Object.entries(pen.stamp).every(([k,v])=>v===data.stamp[k])||data.mode!==pen.mode)throw Error("この版と同じ推定器・用例の編集記録を開いてください。");
  if(!Array.isArray(data.drafts)||data.drafts.length<1||data.drafts.length>MAX)throw Error("編集記録の文字数を確認してください。");
  const restored=data.drafts.map(q=>sanitize(q,data.style));
  if(new Set(restored.map(t=>t.cp)).size!==restored.length)throw Error("文字番号が重複しています。");
  const coords=restored.map(s=>rowOf(s,data.style).parts.map(p=>p.coords));
  if(JSON.stringify(coords)!==JSON.stringify(data.positions))throw Error("記録された座標を再現できません。元の版で開いてください。");
  if(state.tray[data.style].length&&!confirm(names[data.style]+"の試し刷りを編集記録の "+restored.length+" 字に置き換えますか。"))return;
  take();state.style=data.style;state.tray[state.style]=restored;state.current=clone(restored[0]);refresh();
  message("編集記録の "+restored.length+" 字を開きました。");
}
function activate(){
  for(let j=0;j<2;j++){
    const box=el("div","slot"),line=el("div","line");
    const label=el("label");label.id="role"+j;label.htmlFor="key"+j;
    const field=el("input");field.id="key"+j;field.type="text";field.setAttribute("list","keys"+j);
    field.spellcheck=false;field.autocomplete="off";
    field.oninput=()=>choices(j);
    field.onkeydown=e=>{if(e.key==="Enter"&&!e.isComposing)$("apply").click()};
    const list=el("datalist");list.id="keys"+j;
    const picks=el("div","choices");picks.id="choices"+j;
    const hint=el("div","slotHint");hint.id="hint"+j;
    line.append(label,field,list,button("探す",()=>{field.value="";choices(j);field.focus();field.showPicker?.()},"一覧から別の部品を選ぶ"));
    box.append(line,picks,hint);$("slots").append(box);
  }
  const range=(f,change)=>{
    f.onpointerdown=()=>take();
    f.onkeydown=e=>{if(!e.repeat&&e.key!=="Tab")take()};
    f.oninput=()=>{change(+f.value);paint()};
  };
  range($("strength"),v=>current().amount=v);
  for(const [k,name,lo,hi] of tools){
    const row=el("label","",name),f=el("input"),value=el("input");
    f.id=k;f.type="range";value.id=k+"Val";value.type="number";
    for(const input of [f,value]){input.min=lo;input.max=hi;input.step=1;input.setAttribute("aria-label",name+(input===value?" 数値":""))}
    range(f,v=>current().edits[slot][k]=v);
    value.onfocus=()=>take();
    value.oninput=()=>{if(value.value!==""&&value.validity.valid){current().edits[slot][k]=+value.value;paint()}};
    value.onblur=()=>{value.value=current().edits[slot][k]};
    row.append(f,value);$("tools").append(row);
  }
  const on=(id,event,fn)=>$(id).addEventListener(event,e=>{
    try{fn(e)}catch(err){explain(err)}
  });
  on("lookup","submit",e=>{e.preventDefault();nextRequest()});
  for(const [id,fn]of Object.entries({
    undo:()=>historyStep(false),redo:()=>historyStep(true),apply:manual,restore:()=>{
      take();current().edits[slot]=pairDefaults();focus=-1;paint();
    },swap:()=>{
      const a=$("key0").value;$("key0").value=$("key1").value;$("key1").value=a;
      choices(0);choices(1);
    },keep,addMany:many,remove:removeOne,transfer,private:()=>{$("point").value=cpName(privateCp());assigned()},
    download:exportAll,copySVG:()=>download(pairSVG(now),cpName(current().cp)+".svg","image/svg+xml"),pick:()=>$("file").click()
  }))on(id,"click",fn);
  for(const [key,fn]of Object.entries({
    style:changeType,side:t=>pickSlot(+t),op:t=>configureSlots(t),level:t=>{take();current().amount=+t;paint()},
    view:t=>{mode=t;focus=-1;paint()}
  }))for(const b of $$("[data-"+key+"]"))b.onclick=()=>{try{fn(b.dataset[key])}catch(err){explain(err)}};
  on("file","change",e=>{const f=e.target.files[0];e.target.value="";restoreFile(f).catch(explain)});
  on("mesh","change",paint);on("point","input",assigned);
  on("many","keydown",e=>{if(e.key==="Enter"&&!e.isComposing)many()});
  on("point","keydown",e=>{if(e.key==="Enter"&&!e.isComposing)keep()});
  for(const id of ["tategaki","invert","printSize"])on(id,"input",preview);
  for(const [ev,fn] of Object.entries({pointerdown:start,pointermove:move,pointerup:release,pointercancel:release,lostpointercapture:release}))on("drawing",ev,fn);
  document.addEventListener("keydown",keypress);
  $("notice").textContent=Object.values(pen.credits).join("\n\n");
}
pairReady.then(engine=>{
  pen=engine;activate();
  const params=new URLSearchParams(location.search);
  if(params.get("style")==="gothic")state.style="gothic";
  const requested=params.get("char")||params.get("ids")||"杜";
  try{choose(reading(requested),false)}
  catch(e){choose(reading("杜"),false);explain(e)}
  $("bench").setAttribute("aria-busy","false");
}).catch(explain);
