(() => {
  "use strict";
  const {codes,string,hex}=MinchoProof;
  const {element:el,$,num,form,setGrid,setSize,pages,clamp,local,fail,copy}=MinchoPrint;
  const limit=48;
  let font, byGID, list, page=1, pos=-1;
  function updateURL() {
    const p=new URLSearchParams();
    if($("q").value) p.set("q",$("q").value);
    if($("sort").value==="c") p.set("order","c");
    if(page>1) p.set("p",page);
    if(pos>=0) p.set("gid",list[pos]);
    try {history.replaceState(null,"",p.size?"#"+p.toString():location.pathname);} catch {}
  }
  const desc=([key,tag,,label]) => [codes(key),tag==="gid"?"入力経路なし":tag,label].filter(Boolean).join(" ");
  function paint() {
    const frag=document.createDocumentFragment();
    page=clamp(page,1,Math.max(1,Math.ceil(list.length/limit)));
    const start=(page-1)*limit, end=Math.min(start+limit,list.length);
    for (let i=start;i<end;i++) {
      const g=list[i];
      const b=el("button","single");
      b.append(form(font,g,null,false,"EX"),el("strong",null,desc(byGID[g][0])));
      b.onclick=()=>show(i);
      frag.append(b);
    }
    $("summary").textContent=num(list.length)+" / "+num(font.count)+" グリフ"+(list.length?"　"+num(start+1)+"–"+num(end)+" を表示":"　該当なし");
    $("tiles").replaceChildren(frag);pages(list.length,page,limit);setGrid("tiles");setSize();updateURL();
  }
  function draw(reset=true) {
    if(reset) page=1;
    const q=$("q").value.trim();
    const g=q.match(/^(?:KAGE\s*EX|GID|EX)[:#\s]+(\d+)$/i);
    const items=q.match(/^(?:U\+)?[\da-f]{4,6}(?:\s+(?:U\+)?[\da-f]{4,6})*$/i)?
      q.toUpperCase().replaceAll("U+","").split(/\s+/):Array.from(q,c=>hex(c.codePointAt(0)));
    const text=items.join(" ");
    const exact=items.length>1 && items.some(s=>parseInt(s,16)>=0xE0100);
    list=byGID.map((_,i)=>i).filter(i=>!q || (g?i===Number(g[1]):byGID[i].some(([s])=>exact?s===text:items.includes(s.split(" ")[0]))));
    if($("sort").value==="c") list.sort((a,b)=> (parseInt(byGID[a][0][0],16)||0)-(parseInt(byGID[b][0][0],16)||0));
    paint();
  }
  function show(i) {
    if(i<0 || i>=list.length)return;
    pos=i;
    const g=list[i],aliases=byGID[g];
    $("prev").disabled=i<=0;
    $("next").disabled=i>=list.length-1;
    $("plate-name").textContent="EX　GID "+g;
    const block=form(font,g,"文選KAGE明朝 EX面",true,"EX");
    block.classList.add("duo");
    $("plate-body").replaceChildren(block);
    setGrid("plate-body");
    $("plate-notes").textContent=aliases.map(desc).join(" ・ ");
    $("copy").disabled=!aliases[0][0];
    if (!$("plate").open) $("plate").showModal();
    updateURL();
  }
  function close() {
    $("plate").close();page=Math.floor(pos/limit)+1;pos=-1;paint();
  }
  function start(q) { $("q").value=q;draw(); }
  function step(d) {
    if (pos>=0) return show(pos+d);
    page+=d;paint();
    if ($("summary").getBoundingClientRect().top<0) $("summary").scrollIntoView({block:"start"});
  }
  try {
    local();
    font=MinchoExtra.font;
    byGID=Array.from({length:font.count},()=>[]);
    for (const row of MinchoExtra.rows) byGID[row[2]].push(row);
    if(byGID.some(a=>!a.length)) throw Error("Incomplete EX data");
    $("source").textContent=font.name+"　"+font.version+"　SHA-256  "+font.sha256;
    const p=new URLSearchParams(location.hash.slice(1));
    $("q").value=(p.get("q")||"").slice(0,1500);
    $("sort").value=p.get("order")==="c"?"c":"g";
    page=clamp(p.get("p"),1,font.count);draw(false);
    if(p.has("gid"))show(list.indexOf(Number(p.get("gid"))));
    $("search").onsubmit=e=>{e.preventDefault();draw();};
    $("all").onclick=()=>start("");
    for(const b of document.querySelectorAll("[data-q]")) b.onclick=()=>start(b.dataset.q);
    for(const b of document.querySelectorAll("[data-step]")) b.onclick=()=>step(Number(b.dataset.step));
    $("page").onchange=()=>step(Number($("page").value)-page);
    $("page").onkeydown=e=>{if(e.key==="Enter") $("page").blur();};
    $("sort").onchange=()=>draw();
    $("grid").onchange=()=>setGrid("tiles");
    $("size").oninput=setSize;
    $("prev").onclick=()=>show(pos-1);
    $("next").onclick=()=>show(pos+1);
    $("close").onclick=close;
    $("plate").oncancel=e=>{e.preventDefault();close();};
    $("copy").onclick=()=>copy(string(byGID[list[pos]][0][0]),$("copy"));
    $("share").onclick=()=>copy(location.href,$("share"));
    document.addEventListener("keydown",e=>{
      if(e.isComposing||e.altKey||e.metaKey||e.ctrlKey||e.shiftKey||/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName))return;
      const d=e.key==="ArrowRight"?1:e.key==="ArrowLeft"?-1:0;
      if (d) {e.preventDefault();step(d);}
    });
    $("waiting").hidden=true;$("browser").hidden=false;
  } catch (error) {fail(error);}
})();
