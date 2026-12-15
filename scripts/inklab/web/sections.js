"use strict";
(()=>{
const $=id=>document.getElementById(id),sections=JSON.parse($("data").textContent);
const url=new URLSearchParams(location.search),NS="http://www.w3.org/2000/svg";
const cp=c=>"U+"+c.codePointAt(0).toString(16).toUpperCase().padStart(4,"0");
const plus=(n,d=1)=>(n>0?"+":"")+n.toFixed(d);
const pressed=(el,v)=>el.setAttribute("aria-pressed",String(v));
const isOn=id=>$(id).getAttribute("aria-pressed")==="true";
const archive={};
let key,book,row,z,letter,mode,index,values,cache,origin,points,work,reads;
let undo=[],redo=[],running=true,pending=null,currentFont,sequence=0,delay=0;
function note(text,bad=false,id="status"){
  $(id).textContent=text;$(id).classList.toggle("bad",bad);
}
function busy(v){
  running=v;$("bench").setAttribute("aria-busy",String(v));
  for(const id of ["bench","shelf","family","prev","next","find","open","download","print"])$(id).inert=v;
}
function guard(f){
  return async e=>{try{if(!running)await f(e)}catch(error){busy(false);note(String(error),true)}};
}
function outline(ops,x){
  let d="",i=0;
  for(const k of ops){
    d+=k;
    const n=k==="Z"?0:k==="C"?3:1;
    for(let j=0;j<n;j++)d+=(j?" ":"")+x[i++]+" "+x[i++];
  }
  if(x.length!==i)throw Error("点の数が一致しません。");
  return d;
}
const autoRow=r=>r.a.map((v,i)=>v+r.b[i]);
function relation(path,state){
  const surface=document.createElement("canvas");surface.width=surface.height=128;
  const c=surface.getContext("2d",{willReadFrequently:true});
  c.scale(.128,.128);c.fill(new Path2D(path));
  const data=c.getImageData(0,0,128,128).data,N=128*128;
  const fg=new Uint8Array(N),seeds=new Int32Array(N);
  let mass=0;
  for(let i=0;i<N;i++){const a=data[i*4+3];mass+=a;fg[i]=Number(a>=128)}
  const area=100*mass/(N*255),ends=[];
  if(!state)return {area,ends};
  // Assign a label to every sufficiently large black component. Use 8
  // neighbours, the same 7-pixel minimum and overlap test as in Python.
  const before=new Map(),hit=new Map();
  for(const v of state.raster)if(v)before.set(v,(before.get(v)||0)+1);
  for(let i=0;i<N;i++){
    if(!fg[i])continue;
    let tail=1,head=0;fg[i]=0;seeds[0]=i;
    while(head<tail){
      const j=seeds[head++],x=j%128,y=j>>7;
      for(let a=Math.max(0,y-1);a<=Math.min(127,y+1);a++)
        for(let b=Math.max(0,x-1);b<=Math.min(127,x+1);b++){
          const h=a*128+b;
          if(fg[h]){fg[h]=0;seeds[tail++]=h}
        }
    }
    if(tail<7)continue;
    const tally=new Map();
    for(let j=0;j<tail;j++){
      const v=state.raster[seeds[j]];
      if(v)tally.set(v,(tally.get(v)||0)+1);
    }
    for(const [slot,n] of tally)if(n>=Math.max(2,.125*Math.min(tail,before.get(slot)))){
      if(!hit.has(slot))hit.set(slot,[]);
      hit.get(slot).push(i);
    }
  }
  for(const {islands:[a,b]} of state.info.contacts){
    ends.push(hit.has(a)&&hit.has(b)?Number(hit.get(a).some(i=>hit.get(b).includes(i))):-1);
  }
  return {area,ends};
}
function add(tag,attributes,parent){
  const n=document.createElementNS(NS,tag);
  for(const [k,v] of Object.entries(attributes))n.setAttribute(k,v);
  parent.appendChild(n);return n;
}
function signals(){
  $("marks").replaceChildren();
  if(!z||isOn("hide"))return;
  const items=z.info[mode],overlay=$("marks"),taken=[];
  const order=items.map((_,i)=>i).sort((a,b)=>(a===index)-(b===index));
  const spots=items.map(({point:[x,y]})=>{
    // Offset crowded badges, keeping a leader to the physical location.
    let u=x,v=y;
    for(let t=0;t<64;t++){
      const r=2*Math.sqrt(t);
      u=Math.max(.8,Math.min(127,x+r*Math.sin(t*2.399963)));
      v=Math.max(.8,Math.min(127,y+r*Math.cos(t*2.399963)));
      if(!taken.some(([a,b])=>(u-a)**2+(v-b)**2<48))break;
    }
    taken.push([u,v]);return [u,v];
  });
  for(const i of order){
    const q=items[i],selected=i===index,[cx,cy]=spots[i],multi=mode==="contacts";
    const e=add("g",{role:"button","aria-label":(multi?"接触 ":"区間 ")+(i+1),
         tabindex:0,"aria-pressed":String(selected)},overlay);
    const start=multi?q.a:q.start,end=multi?q.b:q.end;
    if(selected){
      add("line",{x1:start[0],x2:end[0],y1:start[1],y2:end[1],stroke:"#db5825",
        "stroke-width":multi?3.3:Math.max(q.width,3.5),"stroke-linecap":"round",opacity:.5},e);
    }
    const d="M"+start.join(" ")+"L"+end.join(" ")+"M"+q.point.join(" ")+"L"+cx+" "+cy;
    add("path",{d,fill:"none",class:"stroke"+(selected?" active":"")},e);
    const saved=values[letter]?.[mode]?.[i];
    add("circle",{cx,cy,r:selected?3.7:3.15,class:"ring"+(selected?" selected":saved?" marked":"")},e);
    add("text",{x:cx,y:cy+1.25,class:selected?"selected":""},e).textContent=i+1;
    const pick=()=>{select(mode,i);if(innerWidth<746)$("options").scrollIntoView({block:"center"})};
    e.onclick=pick;e.onkeydown=evt=>{if(["Enter"," "].includes(evt.key)){evt.preventDefault();pick()}};
  }
}
function controls(){
  const pairs=mode==="contacts";
  const items=z?.info[mode]||[],entry=items[index];
  pressed($("links"),pairs);pressed($("lines"),!pairs);
  $("pairs").textContent=z?.info.contacts.length||0;
  $("groups").textContent=z?.info.bands.length||0;
  $("selected").hidden=!entry;
  $("hint").textContent=!z?"この字は試し刷りのみです。漢字を選ぶと編集できます。":
    entry?(pairs?"番号を選び、黒をつなぐか、間に白を残すかを決めます。":"安定して測れる区間の目標幅を、元の推定から増減します。"):
    pairs?"互いに近い別の黒い部分はありません。":"調整できる長さの縦線・横線が見つかりません。";
  $("options").replaceChildren();
  for(let i=0;i<items.length;i++){
    const b=document.createElement("button");b.textContent=i+1;
    b.setAttribute("aria-label",(pairs?"接触 ":"区間 ")+(i+1));pressed(b,i===index);
    if(values[letter]?.[mode]?.[i])b.className="saved";
    b.onclick=()=>select(mode,i);$("options").appendChild(b);
  }
  const current=$("options").children[index];
  if(current)$("options").scrollTop=Math.max(0,current.offsetTop-$("options").firstChild.offsetTop-30);
  $("joining").hidden=!pairs;$("thickening").hidden=pairs;
  if(!entry)return;
  const val=values[letter]?.[mode]?.[index]||0;
  if(pairs){
    $("title").textContent="接触 "+(index+1)+"　元の間隔 "+entry.original.toFixed(1);
    $("estimate").textContent="太字でつながる予測　"+(entry.prob*100).toFixed(0)+" %";
    pressed($("auto"),val===0);pressed($("keep"),val<0);pressed($("join"),val>0);
  }else{
    $("title").textContent="区間 "+(index+1)+"　"+(entry.axis?"横線":"縦線")+"・"+(entry.outer>.5?"外側":"内側");
    $("predicted").textContent="標準 "+entry.width.toFixed(1)+" → 推定 "+(entry.width+entry.rise).toFixed(1);
    $("delta").value=String(val);$("value").textContent=plus(val)+" 単位";
  }
}

function current(){
  return values[letter]||{stamp:z?.info.stamp,contacts:{},bands:{}};
}
function setButtons(){
  $("undo").disabled=!undo.length;$("redo").disabled=!redo.length;$("reset").disabled=!values[letter];
  for(const b of $("shelf").children){
    b.classList.toggle("saved",Boolean(values[b.textContent]));
    b.setAttribute("aria-current",String(b.textContent===letter));
  }
  const n=Object.keys(values).length;
  note(book.title+"　"+sections[key].n+"字　／　"+(n?n+"字を調整中。閉じる前に保存してください。":"すべて端末内で処理します。"));
}
function select(which,i){
  index=i;mode=which;controls();signals();showResult();
}
function showResult(){
  if(!z||!z.info[mode][index])return;
  const delta=current()[mode]?.[index]||0;
  const changed=reads.ends.filter((v,i)=>i!==index||mode!=="contacts"?v!==origin.ends[i]:false).length;
  const suffix=changed?"　他の"+changed+"組も変化。":"";
  if(mode==="bands"){
    const value=z.info.bands[index].rise+z.info.bands[index].width+delta;
    note("調整の目標 "+value.toFixed(1)+" 単位。"+suffix,changed>0||value<=0,"result");
    return;
  }
  const desc=x=>x<0?"判定外":x?"接触":"分離";
  const seen=reads.ends[index],miss=delta!==0&&seen!==(delta>0?1:0);
  const text="128角の確認　"+desc(origin.ends[index])+" → "+desc(seen)+(miss?"。指定と異なります。":"。")+suffix;
  note(text,miss||changed>0,"result");
}
function paint(){
  const auto=outline(row.ops,work);
  if(z&&values[letter])points=InkSolve.solve(z,current()).points;else points=work;
  const path=outline(row.ops,points),base=outline(row.ops,row.a);
  $("glyph").setAttribute("d",path);$("regular").setAttribute("d",base);
  $("regular").style.display=isOn("over")?"":"none";
  $("before").setAttribute("d",base);$("plain").setAttribute("d",auto);$("after").setAttribute("d",path);
  reads=relation(path,z);
  const n=points.filter((v,i)=>v!==work[i]).length;
  $("amount").textContent=n?"自動から "+n+" 座標変更":"自動のまま";
  $("metric").textContent="墨の面積 "+reads.area.toFixed(2)+"%　差 "+plus(reads.area-origin.area,2)+" pt";
  if(values[letter])cache[letter]=points.map((v,i)=>v-row.a[i]-row.b[i]);else delete cache[letter];
  signals();controls();setButtons();showResult();preview();
}
function changed(what,n){
  if(!z||!z.info[what][index])return;
  const v=structuredClone(current());
  v.contacts||={};v.bands||={};v.stamp=z.info.stamp;
  if(n)v[what][index]=n;else delete v[what][index];
  if(!Object.keys(v.contacts).length&&!Object.keys(v.bands).length)delete values[letter];
  else values[letter]=v;
  paint();
}
function checkpoint(before){
  if(JSON.stringify(before)===JSON.stringify(values))return;
  undo.push({letter,mode,index,values:before});
  if(undo.length>120)undo.shift();
  redo=[];setButtons();
}
function command(n){
  const before=structuredClone(values);changed(mode,n);checkpoint(before);
}
function adjust(n){
  const val=(current().bands?.[index]||0)+n;
  command(Math.max(-3,Math.min(3,Math.round(10*val)/10)));
}
function reset(){
  const before=structuredClone(values);delete values[letter];paint();checkpoint(before);
}
async function transfer(back){
  const target=back?undo:redo,other=back?redo:undo;
  if(!target.length)return;
  const step=target.pop();
  other.push({...step,values:structuredClone(values)});
  values=step.values;await display(step.letter,step);
}
async function display(ch,focus=null){
  if(!book.chars.includes(ch)||[...ch].length!==1)throw Error("このファイルにない字です。");
  busy(true);
  const next=book.data[ch];
  const data=await InkSolve.unpack(next);
  letter=ch;row=next;z=data;
  $("code").textContent=cp(ch);
  $("label").textContent=ch+"　"+book.title+"　"+book.weight;
  $("find").value="";
  mode=focus?.mode||(z?.info.contacts.length?"contacts":"bands");
  index=focus?.index||0;
  work=autoRow(row);
  origin=relation(outline(row.ops,work),z);
  paint();
  for(const b of $("shelf").children)if(b.getAttribute("aria-current")==="true"){
    const v=b.getBoundingClientRect(),p=$("shelf").getBoundingClientRect();
    if(v.left<p.left||v.right>p.right)$("shelf").scrollLeft+=v.left-p.left-p.width/2;
  }
  busy(false);
}
function step(i){
  const chars=[...book.chars];
  return display(chars[(chars.indexOf(letter)+chars.length+i)%chars.length]);
}
function style(){
  const s=$("text").value;
  const missed=[...new Set([...s].filter(c=>!book.chars.includes(c)&&!/^\s$/u.test(c)))];
  $("missing").textContent=missed.length?"未収録の字を省きました　"+missed.join(""):"";
  const v=400+Math.round((book.weight-400)*Number($("weight").value)/100);
  $("number").textContent=v;
  const el=$("sample");
  el.style.fontVariationSettings='"wght" '+v;el.style.fontWeight=String(v);
  el.style.fontSize=$("size").value+"px";
  el.textContent=[...s].filter(c=>book.chars.includes(c)||c===" ").join("");
}
function preview(){
  clearTimeout(delay);
  const s=++sequence;
  delay=setTimeout(async()=>{
    try{
      const packed=WeightFont.build(book,cache);
      const font=new FontFace("Ink"+s,packed.bytes.buffer,{weight:"1 1000"});
      await font.load();
      if(s!==sequence)return;
      document.fonts.add(font);
      if(currentFont)document.fonts.delete(currentFont);
      currentFont=font;
      $("sample").style.fontFamily="Ink"+s;
      style();
    }catch(e){note("試し刷りを更新できませんでした。"+String(e),true)}
  },75);
}
function record(){
  return {format:book.format,key,id:sections[key].id,edits:values,letter,text:$("text").value,range:Number($("weight").value),size:$("size").value};
}
function save(){
  const result=WeightFont.build(book,cache);
  const path=$("glyph").getAttribute("d");
  const files={...book.credits};
  files["InkLab"+result.id+".otf"]=result.bytes;
  files[cp(letter)+".svg"]='<svg xmlns="'+NS+'" viewBox="0 0 1000 1000"><path d="'+path+'"/></svg>\n';
  files["edits.json"]=JSON.stringify(record(),null,2)+"\n";
  files["README.txt"]="画と余白　"+book.title+"　"+sections[key].n+"字\n標準の wght は400。調整した端は "+book.weight+" です。\n"+
    "edits.json は同じ版の「編集を再開」で読み込めます。SVG は調整した端の「"+letter+"」です。\n"+
    "試し刷り用です。細線・重なりと入力の書体の利用条件を確認してください。\n";
  const blob=URL.createObjectURL(formZip(files)),e=document.createElement("a");
  e.href=blob;e.download="InkLab-"+result.id+".zip";
  document.body.appendChild(e);e.click();e.remove();
  setTimeout(()=>URL.revokeObjectURL(blob),30000);
  note("可変フォント、SVG、出典、編集記録を保存しました。");
}

function validate(b,v){
  if(!v||typeof v!=="object"||Array.isArray(v))throw Error("編集記録を確認してください。");
  for(const [c,t] of Object.entries(v)){
    const meta=b.data[c]?.info;
    if(!meta||meta.stamp!==t?.stamp||Object.keys(t).some(k=>!["contacts","bands","stamp"].includes(k)))throw Error("編集対象が異なります。");
    for(const part of ["contacts","bands"]){
      const map=t[part]||{};
      if(typeof map!=="object"||Array.isArray(map))throw Error("編集値の書式が不正です。");
      for(const [key,n] of Object.entries(map)){
        if(!/^(0|[1-9]\d*)$/.test(key)||!meta[part][+key]||!Number.isFinite(n)||
            (part==="contacts"?![-1,0,1].includes(n):Math.abs(n)>3))throw Error("編集値の範囲が不正です。");
      }
    }
  }
}
async function open(k,doc=null){
  if(!Object.hasOwn(sections,k))throw Error("書体を選べません。");
  if(doc&&(doc.format!=="ink-lab-sections-1"||doc.id!==sections[k].id))throw Error("違う版のファイルです。");
  const backup=book?record():null;
  busy(true);
  const b=await WeightFont.decode(sections[k]);
  const edited=doc?doc.edits:b.previous,stored={};
  validate(b,edited);
  for(const c of new Set([...Object.keys(edited),...Object.keys(b.previous)])){
    const r=b.data[c],state=await InkSolve.unpack(r);
    if(b.previous[c])r.b=InkSolve.solve(state).points.map((v,i)=>v-r.a[i]);
    if(edited[c])stored[c]=InkSolve.solve(state,edited[c]).points.map((v,i)=>v-r.a[i]-r.b[i]);
  }
  if(backup)archive[key]=backup;
  key=k;book=b;values=structuredClone(edited);cache=stored;undo=[];redo=[];pending=null;
  const focus=doc?.letter||url.get("char")||letter;
  const initial=focus&&Object.hasOwn(book.data,focus)?focus:[...b.chars][0];
  $("family").value=key;
  $("shelf").replaceChildren();
  for(const c of b.chars){
    const e=document.createElement("button");e.textContent=c;e.onclick=guard(()=>display(c));$("shelf").appendChild(e);
  }
  const ex=Array.from(b.chars).slice(0,14).join("");
  $("text").value=typeof doc?.text==="string"?doc.text.slice(0,200):ex;
  $("weight").value=Number.isFinite(doc?.range)?doc.range:100;
  $("size").value=["20","32","56","88"].includes(doc?.size)?doc.size:"56";
  $("credits").textContent=b.title+"　"+b.source+"\n収録した中で手本にも使った字　"+(b.seen||"なし")+"\n\n"+
    Object.entries(b.credits).map(([f,s])=>f+"\n"+s).join("\n\n");
  await display(initial);
}
function attach(){
  for(const [k,desc] of Object.entries(sections)){
    const opt=new Option(desc.title,k);$("family").add(opt);
  }
  $("family").onchange=guard(()=>open($("family").value,archive[$("family").value]));
  $("prev").onclick=guard(()=>step(-1));$("next").onclick=guard(()=>step(1));
  $("find").onchange=guard(()=>{const c=[...$("find").value.trim()][0];if(c)return display(c)});
  $("find").onkeydown=e=>{if(e.key==="Enter"&&!e.isComposing)$("find").blur()};
  $("undo").onclick=guard(()=>transfer(true));$("redo").onclick=guard(()=>transfer(false));
  $("reset").onclick=guard(reset);
  $("links").onclick=guard(()=>select("contacts",0));$("lines").onclick=guard(()=>select("bands",0));
  for(const id of ["over","hide"])$(id).onclick=guard(()=>{pressed($(id),!isOn(id));paint()});
  for(const [id,n] of [["auto",0],["keep",-1],["join",1],["zero",0]])$(id).onclick=guard(()=>command(n));
  $("more").onclick=guard(()=>adjust(.5));$("less").onclick=guard(()=>adjust(-.5));
  $("delta").oninput=guard(()=>{
    pending??=structuredClone(values);
    changed("bands",Number($("delta").value));
  });
  $("delta").onchange=guard(()=>{if(pending){checkpoint(pending);pending=null}});
  for(const id of ["text","weight","size"])$(id).oninput=guard(style);
  $("download").onclick=guard(save);
  $("open").onclick=guard(()=>$("file").click());
  $("file").onchange=guard(async()=>{
    const f=$("file").files[0];$("file").value="";
    if(!f)return;
    if(f.size>16e6)throw Error("編集記録が大きすぎます。");
    const doc=JSON.parse(await f.text());
    await open(doc.key,doc);
  });
  window.addEventListener("keydown",guard(e=>{
    if(e.isComposing||/^(INPUT|SELECT)$/.test(e.target.tagName))return;
    if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==="z"){e.preventDefault();return transfer(!e.shiftKey)}
    if(e.key==="ArrowLeft"||e.key==="ArrowRight"){e.preventDefault();return step(e.key==="ArrowRight"?1:-1)}
  }));
}
attach();
const first=Object.hasOwn(sections,url.get("profile"))?url.get("profile"):Object.keys(sections)[0];
open(first).catch(e=>{busy(false);note(String(e),true)});
})();
