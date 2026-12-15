
// The proof uses only the proposed contours. Mark missing characters
// explicitly instead of silently filling them with the installed fonts.
function sampleChars(){
  const a=Array.from(el("line").value.normalize("NFC")).slice(0,96);
  const out=[];
  for(const c of a){
    if("\u3099\u309a".includes(c)&&out.length&&packed.font.hidden.some(
      ([kind,text])=>kind==="seq"&&text===out.at(-1)+c))out[out.length-1]+=c;
    else out.push(c);
  }
  return out;
}
function renderLine(){
  const vert=direction==="col",size=+el("size").value;
  fillGroup("writing","dir",direction);show("sizeValue",size+"px");
  const area=el("sampleText"),missing=new Set();
  area.classList.toggle("vertical",vert);area.classList.toggle("dark",el("invert").checked);
  area.style.setProperty("--size",size+"px");
  const tiles=[];
  for(const c of sampleChars()){
    let row;
    try{if(!"\u3099\u309a".includes(c))row=edition.get(c,vert)}catch(e){complain(e)}
    const btn=action("",()=>switchTo(c,true));
    btn.title=c;btn.setAttribute("aria-label",c+" を選択");
    if(!row){missing.add(c);btn.textContent="□";btn.disabled=true}
    else{btn.append(glyph(row));btn.disabled=!row.r.length}
    tiles.push(btn);
  }
  area.replaceChildren(...tiles);
  const msg=missing.size?"未収録　"+Array.from(missing).join(" "):
    Array.from(el("line").value).length>96?"はじめの96字を表示しています。":"";
  show("unmet",msg);
  el("savePrint").disabled=missing.size>0||!tiles.length;
  const n=edition.other.size;
  show("nHan",n?n+"字":"");el("clearHan").hidden=!n;
}
function renderShelf(){
  fillGroup("group","group",section);
  const id=++renderTicket,series=lettersIn(section),buttons=[];
  const holder=el("characters");
  for(const c of series){
    const button=action(c,()=>switchTo(c,true));
    button.setAttribute("aria-label",c+" を編集");button.title=c+"　"+codeName(c);
    button.classList.toggle("selected",c===letter);
    button.classList.toggle("spec",!!reference.samples[c]);
    button.classList.toggle("other",packed.forms[c]?.length>1);
    buttons.push(button);
  }
  holder.replaceChildren(...buttons);
  if(!buttons.length)holder.append(tag("p","「漢字を加える」から、漢字の作字画面で保存したデータを取り込めます。"));
  let cursor=0;
  const page=edition;
  const draw=()=>{
    if(id!==renderTicket||edition!==page)return;
    const start=performance.now();
    while(cursor<buttons.length&&performance.now()-start<19){
      const c=series[cursor],b=buttons[cursor++];
      try{b.replaceChildren(glyph(page.get(c)))}
      catch(e){b.classList.add("missing");b.title=e.message}
    }
    if(cursor<buttons.length)setTimeout(draw,10);
  };
  setTimeout(draw,35);
}
function exportLine(){
  const vert=direction==="col",size=Number(el("size").value)*3;
  const chars=sampleChars();
  const n=Math.max(1,Math.min(chars.length,Math.floor(2500/size))),m=Math.ceil(chars.length/n);
  const w=(vert?m:n)*size,h=(vert?n:m)*size;
  if(w*h>21000000||(vert?m:n)>30)throw Error("字数か字幅を小さくしてください。");
  const c=tag("canvas");c.width=w+size;c.height=h+size;
  const ctx=c.getContext("2d"),dark=el("invert").checked;
  ctx.fillStyle=dark?"#172729":"#ffffff";ctx.fillRect(0,0,c.width,c.height);
  ctx.fillStyle=dark?"white":"#172729";
  chars.forEach((ch,j)=>{
    const band=Math.floor(j/n),x=vert?m-1-band:j%n,y=vert?j%n:band;
    ctx.setTransform(size/128,0,0,size/128,(x+.5)*size,(y+.5)*size);
    ctx.fill(new Path2D(cubicD(edition.get(ch,vert))));
  });
  c.toBlob(blob=>{if(blob)download("kana-proof.png",blob)});
}
function chooseProfile(profile,set){
  if(!Object.hasOwn(packed.samples,set))set="both";
  revisePage(s=>{s.custom=null;s.profile=profile;s.set=set},
    labels[profile]+" の手本を読みました。別形や固定した輪郭の指定は保っています。",true);
}
function bind(){
  chooseBy("profiles","profile",v=>chooseProfile(+v,planState.set));
  el("set").onchange=()=>run(()=>chooseProfile(planState.profile,el("set").value));
  chooseBy("scope","scope",v=>{scope=v;renderAxes();renderInspector()});
  chooseBy("tabs","mode",openMode);
  chooseBy("group","group",v=>{section=v;renderShelf()});
  chooseBy("writing","dir",v=>{direction=v;renderLine()});
  el("line").oninput=renderLine;
  el("size").oninput=renderLine;
  el("invert").onchange=renderLine;
  el("example").onchange=()=>{if(el("example").value){el("line").value=el("example").value;renderLine();el("example").value=""}};
  el("focus").onfocus=e=>e.target.select();
  el("focus").onchange=()=>run(()=>switchTo(el("focus").value.trim().normalize("NFC")));
  el("focus").onkeydown=e=>{if(!e.isComposing&&e.key==="Enter")el("focus").blur()};
  el("useSpace").onchange=()=>run(()=>revisePage(()=>{usePlan().adjust=el("useSpace").checked}));
  el("guard").onchange=()=>run(()=>revisePage(()=>{usePlan().guard=el("guard").checked?3:1}));
  for(const id of ["sample","prior","grid","skeleton"])el(id).onchange=()=>run(()=>updateStage());
  const commands={
    undo:()=>restore(rollback,forward),redo:()=>restore(forward,rollback),
    prev:()=>stepLetter(-1),next:()=>stepLetter(1),lock:toggleLock,
    resetPlan:()=>revisePage((s,x)=>{
      if(scope==="one")delete x.pinned[letter];
      else Object.assign(x,getStyle(defaults()));
    },"設計値を標準に戻しました。別形と固定はそのままです。"),
    zoom:()=>{show("zoomName",letter+"　"+codeName(letter));el("bigGlyph").replaceChildren(glyph(shown()));el("zoomed").showModal()},
    svgOut:()=>download(codeName(letter)+".svg",syllableSVG(shown()),"image/svg+xml"),
    savePrint:exportLine
  };
  for(const [name,fn] of Object.entries(commands))el(name).onclick=()=>run(fn);
  document.addEventListener("keydown",e=>{
    if(e.defaultPrevented||e.isComposing||e.target.matches("input,select,textarea")||document.querySelector("dialog[open]"))return;
    if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==="z"){
      e.preventDefault();run(e.shiftKey?commands.redo:commands.undo);
    }
  });
  bindStage();bindHand();bindStorage();
}
