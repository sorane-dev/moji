const $=id=>document.getElementById(id);
const letters=Array.from(DATA.chars),names={kage:"旧試作",before:"復元前",simple:"6操作",press:"Press",draw:"新案",target:"実物"};
const methods=["kage","draw","target","before","simple","press"];
const about={kage:"KAGE の記述",before:"組んだままの原稿",simple:"太さ・位置・拡縮",press:"別の書体変換",draw:"復元も使う原稿",target:"BIZ UD"};
const faceName=i=>["明朝・標準","明朝・太字","ゴシック・標準","ゴシック・太字"][i];
const hex=c=>"U+"+c.codePointAt(0).toString(16).toUpperCase().padStart(4,"0");
const pc=x=>(x*100).toFixed(2)+"%";
const explain=n=>["合流","分離","島の消失","島の追加","穴の消失","穴の追加"].filter((s,i)=>(n>>i)&1).join("、")||"相違なし";
const node=(tag,text,cl)=>{
  const x=document.createElement(tag);
  if(text!=null)x.textContent=text;
  if(cl)x.className=cl;
  return x;
};
function warn(e){$("warning").textContent=e.message||String(e)}
function guard(fn){
  try{const p=fn();if(p?.catch)p.catch(warn);return p}catch(e){warn(e)}
}
function on(id,fn,kind="click"){$(id).addEventListener(kind,e=>guard(()=>fn(e)))}
function button(label,fn){
  const b=node("button",label);b.addEventListener("click",e=>guard(()=>fn(e)));return b;
}
function select(el,active){el.setAttribute("aria-pressed",String(active))}
function table(cols){
  const tbl=node("table"),tr=node("tr");
  for(const col of cols)tr.append(node("th",col));
  tbl.append(tr);return tbl;
}
function row(t,cells,cl){
  const tr=node("tr",null,cl);
  for(const value of cells){
    const td=node("td");td.append(value);tr.append(td);
  }
  t.append(tr);
}
function download(blob,name){
  const link=node("a");link.href=URL.createObjectURL(blob);link.download=name;
  document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(link.href),30000);
}
function canvas(label){
  const c=node("canvas");c.width=c.height=128;c.setAttribute("aria-label",label);return c;
}
const cache=new Map();
async function photo(t){
  const k=t>>6;
  if(!cache.has(k)){
    const img=new Image();
    img.src="data:image/webp;base64,"+DATA.blocks[k];
    const load=img.decode().then(()=>{
      if(img.width!==1024||img.height!==1024)throw Error("印影の読み込みに失敗しました。");
      return img;
    });
    cache.set(k,load);
    if(cache.size>12)cache.delete(cache.keys().next().value);
  }
  return cache.get(k);
}
async function ink(tile){
  const c=canvas("印影");
  const ctx=c.getContext("2d",{willReadFrequently:true});
  ctx.drawImage(await photo(tile),(tile%8)*128,((tile>>3)%8)*128,128,128,0,0,128,128);
  return ctx.getImageData(0,0,128,128);
}
async function paint(c,t,mode="ink",truth){
  const pix=await ink(t),d=pix.data;
  let n=0;
  for(let j=0;j<d.length;j+=4){
    const a=d[j],b=truth?truth.data[j]:0;
    if(a>=128)n++;
    if(mode==="over"&&truth){
      if(a>=128){
        if(b>=128){d[j]=39;d[j+1]=53;d[j+2]=56}
        else {d[j]=192;d[j+1]=91;d[j+2]=29}
      }else if(b>=128){d[j]=35;d[j+1]=112;d[j+2]=145}
      else d[j]=d[j+1]=d[j+2]=255;
    }else d[j]=d[j+1]=d[j+2]=mode==="ink"?255-a:(a>=128?0:255);
  }
  c.getContext("2d").putImageData(pix,0,0);
  c.dataset.pixels=String(n);
}
let current=0,view="ink",subset=[],page=0,global=true,serial=0,hasSeen=false;
const pageSize=80;
const face=()=>DATA.faces[$("face").selectedIndex];
const byCut=()=>face().rows;
const charAt=(s,i)=>Array.from(s)[i];
const same=(r,i)=>charAt(r.label,i)===letters[i];
const delta=(i,k="kage")=>byCut().draw.iou[i]-byCut()[k].iou[i];
const source=i=>DATA.donors[face().style][i];
function show(which){
  $("study").hidden=which!=="study";$("desk").hidden=which==="study";
  select($("look"),which==="desk");select($("masked"),which==="study");
  $("warning").textContent="";
  if(which==="desk")return refresh();
}
function index(){
  const {kage,draw}=byCut();
  const filter={
    all:()=>true,
    adopted:i=>!!source(i).tiles,
    rest:i=>!source(i).tiles,
    loss:i=>delta(i)<0,
    lost:i=>same(kage,i)&&!same(draw,i),
    found:i=>!same(kage,i)&&same(draw,i),
    counter:i=>(draw.flags[i]&16)>0,
    bad:i=>!same(draw,i),
    real:i=>!same(byCut().target,i),
    failure:i=>same(byCut().target,i)&&!same(draw,i),
    same:i=>same(kage,i)&&same(draw,i)&&!draw.flags[i]&&!kage.flags[i],
    overlap:i=>DATA.ids[i].startsWith("⿻")
  }[$("filter").value];
  const order={source:i=>i,gain:i=>-delta(i),loss:i=>delta(i),restore:i=>-delta(i,"before"),
    undo:i=>delta(i,"before"),lowest:i=>draw.iou[i]}[$("order").value];
  subset=letters.map((_,i)=>i).filter(filter).sort((a,b)=>order(a)-order(b));
  $("population").textContent=subset.length+"字";
}
function list(){
  const start=page*pageSize;
  $("letters").replaceChildren();
  const draw=byCut().draw;
  if(!subset.length)$("letters").append(node("span","該当なし"));
  for(const i of subset.slice(start,start+pageSize)){
    const b=button(letters[i],()=>focusLetter(i));
    select(b,i===current);
    const gain=delta(i);
    const t=Math.min(1,Math.abs(gain)/.25);
    b.style.setProperty("--shade",gain>=0?"rgba(79,163,129,"+(.06+t*.30)+")":"rgba(203,104,49,"+(.06+t*.31)+")");
    if(!same(draw,i))b.classList.add("unknown");
    b.title=letters[i]+"　"+hex(letters[i])+"　"+(gain>=0?"+":"")+gain.toFixed(3);$("letters").append(b);
  }
  $("offset").textContent=subset.length?(start+1)+"–"+Math.min(subset.length,start+pageSize)+" / "+subset.length:"";
  $("back").disabled=!page;$("more").disabled=start+pageSize>=subset.length;
  $("prev").disabled=$("next").disabled=subset.length<2;
}
function totals(){
  select($("global"),global);select($("partial"),!global);
  const t=table(["方法","重なり ↑","面積誤差 ↓","島・穴の違い ↓","文字照合 ↑","書体照合 ↑"]);
  $("which").textContent=global?"全2,532件。明朝・ゴシックの標準・太字、各633字。":
    faceName($("face").selectedIndex)+"　"+$("filter").selectedOptions[0].textContent+"　"+subset.length+"字";
  for(const k of methods){
    const q=byCut()[k];
    const avg=fn=>subset.reduce((a,i)=>a+Number(fn(i)),0)/subset.length;
    if(!global&&!subset.length)break;
    const v=global?DATA.total[k]:{
      iou:avg(i=>q.iou[i]),area_pp:avg(i=>Math.abs(q.black[i]-byCut().target.black[i])),
      gap_error:avg(i=>q.flags[i]>0),retrieve:avg(i=>same(q,i)),style_first:avg(i=>DATA.gallery[q.nearest[i]]===face().name)};
    row(t,[names[k],v.iou.toFixed(4),v.area_pp.toFixed(2),pc(v.gap_error),pc(v.retrieve),pc(v.style_first)],k==="draw"?"main":"");
  }
  $("numbers").replaceChildren(t);
}
function ancestry(i,promises){
  const ds=source(i),section=$("from"),note=node("div",null,"text");
  section.replaceChildren();
  if(ds.tiles){
    const tray=node("div",null,"group");
    for(let j=0;j<3;j++){
      if(j)tray.append(node("span","→","sub"));
      const label=["用例","部品の代表","単字の原稿"][j];
      const c=canvas(label),box=node("figure",null,"tile");
      promises.push(paint(c,ds.tiles[j]));box.append(c,node("figcaption",label));tray.append(box);
    }
    section.append(tray);
    const witness=Array.from(ds.cases)[0];
    note.append(node("b",letters[i]+"を、ほかの字に入った形から復元"),
      node("div","用例の一つ　"+witness+" "+hex(witness)+"　／　"+ds.op+" の"+(ds.slot+1)+"番目"),
      node("small",ds.count+"例のグループを採用。記録した用例 "+ds.cases+"。代表はグループ内の平均形。原稿に書体の特徴を移したものが新案です。"));
  }else{
    note.append(node("b",ds.traced?"予測した印影から輪郭を抽出":"部品を組んで原稿を作成"));
    const entries=ds.parts.filter(p=>p[1]).slice(0,5).map(p=>p[0]+"（"+p[2]+"例）"+p[1]);
    note.append(node("div",entries.length?"部品と用例の一部　"+entries.join("　／　"):"構成式　"+DATA.ids[i]));
    note.append(node("small","この字では復元を使いません。復元前と新案は同じ原稿から作られています。"));
  }
  section.append(note);
}
async function render(){
  const run=++serial,i=current,cut=face(),label=letters[i];
  $("warning").textContent="";
  $("board").setAttribute("aria-busy","true");
  $("find").value=label;
  $("info").textContent=label+"　"+hex(label)+"　"+DATA.ids[i];
  $("board").classList.toggle("tiny",$("small").checked);
  $("key").hidden=view!=="over";
  for(const b of document.querySelectorAll("[data-view]"))select(b,b.dataset.view===view);
  $("aside").hidden=same(cut.rows.target,i);
  $("aside").textContent=$("aside").hidden?"":"照合器は実物の「"+label+"」も「"+charAt(cut.rows.target.label,i)+"」としました。目で形を確認してください。";
  $("export").disabled=true;
  const v=delta(i);
  $("effect").classList.toggle("negative",v<0);
  $("effect").textContent="重なり　新案 − 旧試作　"+(v>=0?"+":"")+v.toFixed(4);
  const truth=view==="over"?await ink(cut.rows.target.tiles[i]):null;
  if(run!==serial)return;
  const tasks=[],cards=[];
  const t=table(["方法","墨の面積","島と穴","近い文字","目的字の順位","近い書体"]);
  for(const key of methods){
    const m=cut.rows[key],k=m.tiles[i],ident=charAt(m.label,i);
    const section=node("article",null,key==="draw"?"best":"");
    section.dataset.key=key;
    const box=node("div",null,"block"),c=canvas(names[key]+"の"+label);
    const top=node("h3",names[key]);
    tasks.push(paint(c,k,key==="target"&&truth?"binary":view,truth));
    box.append(c);
    const desc=node("div",null,"capt");
    desc.append(node("b",m.iou[i].toFixed(3)),node("em","照合 "+ident,ident!==label?"em":""));
    section.append(top,box,desc,node("div",about[key],"mini"));
    cards.push(section);
    row(t,[names[key],m.black[i].toFixed(2)+"%",explain(m.flags[i]),ident,String(m.rank[i]),DATA.gallery[m.nearest[i]]],key==="draw"?"main":"");
  }
  $("board").replaceChildren(...cards);
  $("detail").replaceChildren(t);
  ancestry(i,tasks);
  await Promise.all(tasks);
  if(run===serial){
    $("board").setAttribute("aria-busy","false");
    $("export").disabled=false;hasSeen=true;
  }
}
function pageForSelected(){
  page=Math.floor(Math.max(0,subset.indexOf(current))/pageSize);list();
}
function refresh(reset=false){
  index();
  if(subset.length&&(reset||!subset.includes(current)))current=subset[0];
  pageForSelected();totals();return render();
}
function focusLetter(i){
  if(i<0||i>=letters.length)throw Error("収録は試験用の633字です。下の一覧からも選べます。");
  current=i;
  if(!subset.includes(current))$("filter").value="all";
  return refresh();
}
function jump(){
  const s=$("find").value.trim();
  const key=/^U\+([0-9a-f]{4,6})$/i.exec(s);
  const i=letters.findIndex(c=>key?c.codePointAt(0)===parseInt(key[1],16):s===c);
  return focusLetter(i);
}
function shift(n){
  if(subset.length)return focusLetter(subset[(subset.indexOf(current)+n+subset.length)%subset.length]);
}
function printSheet(){
  const c=node("canvas");c.width=1280;c.height=390;
  const x=c.getContext("2d");
  x.fillStyle="#fff";x.fillRect(0,0,c.width,c.height);x.fillStyle="#203837";x.font="600 25px sans-serif";
  x.fillText("作字実験室　"+faceName($("face").selectedIndex)+"　"+letters[current]+"　"+hex(letters[current])+"　"+DATA.ids[current],30,45);
  x.textAlign="center";x.font="20px sans-serif";
  const frames=$("board").querySelectorAll("canvas");
  for(let j=0;j<frames.length;j++){
    const mid=115+j*210;
    x.fillText(names[methods[j]],mid,90);x.drawImage(frames[j],mid-92,100,184,184);
    x.fillText(byCut()[methods[j]].iou[current].toFixed(4),mid,319);
  }
  x.font="16px sans-serif";x.textAlign="left";
  x.fillText((view==="over"?"青は不足　橙は余分　濃灰は共通　":view==="binary"?"二値　":"墨　")+"数値は実物との重なり。原資料　GlyphWiki Project ／ Noto CJK ／ BIZ UD ／ BabelStone IDS",30,367);
  // Complete this small export in the click event. Do not defer reading
  // the selection until an idle callback after further changes to the desk.
  const bytes=Uint8Array.from(atob(c.toDataURL("image/png").split(",")[1]),s=>s.charCodeAt(0));
  download(new Blob([bytes],{type:"image/png"}),"comparison-"+face().name+"-"+hex(letters[current])+".png");
}
function start(){
  const q=new URLSearchParams(location.search);
  const query=letters.indexOf(q.get("char"));current=query<0?letters.indexOf("申"):query;
  const f=DATA.faces.findIndex(x=>x.name===q.get("face"));
  if(f>=0)$("face").selectedIndex=f;
  if(["ink","over","binary"].includes(q.get("view")))view=q.get("view");
  on("look",()=>show("desk"));on("masked",()=>show("study"));
  on("jump",jump);on("find",e=>{if(e.key==="Enter"&&!e.isComposing)return jump()},"keydown");
  on("prev",()=>shift(-1));on("next",()=>shift(1));
  on("back",()=>{page--;list()});on("more",()=>{page++;list()});
  on("global",()=>{global=true;totals()});on("partial",()=>{global=false;totals()});
  on("face",()=>refresh(),"change");
  for(const id of ["filter","order"])on(id,()=>{global=false;return refresh(true)},"change");
  on("small",render,"change");on("export",printSheet);
  for(const c of "申声岩州杜桜我壷巫些臣"){
    const i=letters.indexOf(c);
    if(i>=0)$("examples").append(button(c,()=>focusLetter(i)));
  }
  for(const b of document.querySelectorAll("[data-view]"))b.addEventListener("click",()=>guard(()=>{view=b.dataset.view;return render()}));
  $("credits").textContent=CREDITS;
  install();
  return show(q.has("study")?"study":"desk");
}
guard(start);
