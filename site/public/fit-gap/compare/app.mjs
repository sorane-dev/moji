import {showText} from "./text.mjs";
import {openStudy} from "./engine.mjs";
import {scopes,compact,useProfile,versions,modes,category,query,auditKey,sequence,code,report,names,pair} from "./study.mjs";
import {$,el,render,ticks,score} from "./draw.mjs";

const PAGE = 12;
const fmt = n => n.toLocaleString("ja-JP");
const params = new URLSearchParams(location.search);
const option = (key,choices,fallback) => Object.hasOwn(choices,params.get(key)) ? params.get(key) : fallback;
const selectValue = key => {
  const field = $(key);
  return [...field.options].some(o=>o.value===params.get(key)) ? params.get(key) : field.value;
};
const live = {
  w: Math.min(700,Math.max(300,Math.round(Number(params.get("w")))||400)),
  px: Number(params.get("px"))===24 ? 24 : 128,
  mode: option("mode",modes,"ref"),
  version: option("version",versions,"current"),
  overlay: params.get("diff")!=="0",
  sort: selectValue("sort"), flag: selectValue("flag"),
  q: (params.get("q")||"").slice(0,60),
};
let rows, data, groups, filters, matches = [], selected, page=0, items=[], reportReady=false;
let prepared, request=0, drawn=0, redraw, refresh, address, frameAbort;

function error(e) {
  $("error").hidden=false;
  $("error").textContent = "比較データを開けません。"+e.message;
  console.error(e);
}

function url() {
  const p = new URLSearchParams({id:rows[selected][3],w:live.w,px:live.px,scope:live.scope});
  if (live.mode!=="ref") p.set("mode",live.mode);
  if (live.version!=="current") p.set("version",live.version);
  if (!live.overlay) p.set("diff","0");
  if (live.sort!=="id") p.set("sort",live.sort);
  if (live.flag) p.set("flag",live.flag);
  if (live.q) p.set("q",live.q);
  return location.pathname+"?"+p.toString();
}
function syncURL() {
  clearTimeout(address);
  if (data.linked) {
    const row=rows[selected];
    const other=$("other");
    other.hidden=!row[1];
    const px=compact && ![24,128].includes(live.px) ? 24 : live.px;
    const link=new URLSearchParams({id:row[3],w:live.w,px});
    if (!compact) link.set("version","old");
    if (!live.overlay) link.set("diff","0");
    if (live.mode!=="ref") link.set("mode",live.mode);
    other.href=(compact ? "../compare/?" : "../compact/?")+link;
  }
  address = setTimeout(()=>history.replaceState(null,"",url()),95);
}

async function copy(btn, text) {
  const old = btn.textContent;
  try {
    await navigator.clipboard.writeText(text);
    btn.textContent="コピーしました";
    setTimeout(()=>{btn.textContent=old;},1300);
  } catch {
    window.prompt("コピーしてください",text);
  }
}

function updateDrawing() {
  cancelAnimationFrame(redraw);
  redraw=requestAnimationFrame(()=>{
    if (!prepared) return;
    try {
      render(prepared,rows[selected],live,setWeight);
      showText(data,rows[selected],prepared,live);
    }
    catch (e) {
      $("drawing").setAttribute("aria-busy","true");
      $("loading").textContent="";
      error(e);
    }
  });
  syncURL();
}

async function select(i, reveal=false) {
  selected=i;
  const row=rows[i];
  $("id").textContent=row[3];
  $("audit").hidden=!auditKey(row);
  $("audit").href="../?"+new URLSearchParams({glyph:auditKey(row),weight:live.w});
  $("type").textContent=filters[category(row)][0];
  $("version").disabled=!compact && !!row[0];
  $("version").value=!compact && row[0] ? "gj" : live.version;
  $("sequences").replaceChildren(...row[4].map(s=>{
    const b=el("button",code(s));
    b.title="文字をコピー";
    b.onclick=()=>copy(b,sequence(s));
    return b;
  }));
  if (!row[4].length) $("sequences").append("直接の文字コードなし");
  if (row[5]) $("sequences").append(el("span",row[5]));
  prepared=null;
  const token=++drawn;
  $("drawing").setAttribute("aria-busy","true");
  $("loading").textContent="字形を読み込んでいます…";
  $("error").hidden=true;
  if (reportReady) {
    const pos=items.findIndex(r=>r.i===i);
    if (pos>=0) page=Math.floor(pos/PAGE);
    showList();
  }
  if (reveal && matchMedia("(max-width:930px)").matches) $("detail").scrollIntoView({block:"start"});
  syncURL();
  try {
    const get=await data.glyph(row,[0,...pair(row,live.version)]);
    if (token!==drawn) return;
    prepared=get;
    updateDrawing();
  } catch(e) {
    if (token!==drawn) return;
    $("loading").textContent="";
    error(e);
  }
}

function showList() {
  const pos=items.findIndex(r=>r.i===selected);
  $("position").textContent=(pos<0?"対象外":fmt(pos+1))+" / "+fmt(items.length);
  $("prev").disabled=pos<=0;
  $("next").disabled=pos===items.length-1;
  page=Math.max(0, Math.min(page,Math.ceil(items.length/PAGE)-1));
  const start=page*PAGE;
  const body=$("entries");
  body.replaceChildren();
  for (const r of items.slice(start,start+PAGE)) {
    const btn=el("button",null,"entry");
    btn.setAttribute("aria-current",selected===r.i);
    const tile=el("i");
    const x=r.i%16, y=Math.floor(r.i%512/16);
    tile.style.backgroundImage=`url(thumbs/${Math.floor(r.i/512)}.png)`;
    tile.style.backgroundPosition=`${-32*x}px ${-32*y}px`;
    const id=el("span");
    id.append(tile,rows[r.i][3]);
    btn.append(id);
    for (const rec of [r.x,r.y]) {
      const v=el("span",score(rec?.value),rec?.holes?"marked":"");
      if (rec) v.title="内白の差 "+rec.holes+"　黒みの差 "+(rec.area*100).toFixed(2)+"ポイント";
      btn.append(v);
    }
    btn.onclick=()=>select(r.i,true);
    body.append(btn);
  }
  if (!items.length) body.append(el("p","条件に合う字形がありません。","empty"));
  $("page").textContent=items.length ? fmt(page+1)+" / "+fmt(Math.ceil(items.length/PAGE)) : "0 / 0";
  $("prevPage").disabled=!page;
  $("nextPage").disabled=start+PAGE>=items.length;
}

function aggregate(summary) {
  $("count").textContent=fmt(items.length)+" 字形";
  $("basis").textContent=live.px+" px　wght "+live.w;
  const gj = ["gj","ai","plain","review"].includes(live.scope);
  const labels = !compact && gj ? ["現行","旧KAGE"] : !compact && live.scope==="all" ? ["A","B"] : versions[live.version].map(f=>names[f]);
  $("totals").replaceChildren(el("small","平均IoU　／　内白の個数が違う字形"));
  const header=document.querySelectorAll(".entry.head span");
  header[1].textContent=live.mode==="pair"?"A × B":"A";
  header[2].textContent=live.mode==="pair"?"":"B";
  for (const [j,v] of summary.entries()) {
    if (j && live.mode==="pair") continue;
    const item=el("div");
    const title=live.mode==="pair" ? "A × B" : (j?"B　":"A　")+labels[j];
    item.append(el("span",title),el("b",v.n?score(v.total/v.n):"—"),
      el("span",fmt(v.changed)+" / "+fmt(v.n)+" 字形"));
    $("totals").append(item);
  }
}

function refreshStats(delay=0, choose=false) {
  const token=++request;
  reportReady=false;
  clearTimeout(refresh);
  frameAbort?.abort();
  $("table").setAttribute("aria-busy","true");
  $("prev").disabled=$("next").disabled=true;
  $("position").textContent="集計中";
  $("basis").textContent="";
  $("count").textContent=live.w+" を集計中";
  $("waiting").textContent="全文字の測定値を読み込んでいます…";
  refresh=setTimeout(async()=>{
    const {px,w,mode,version,sort,flag}=live;
    frameAbort=new AbortController();
    try {
      const get=v=>data.metrics(px,v,frameAbort.signal);
      const [frame,base]=await Promise.all([get(w),mode==="own" && w!==400 ? get(400) : null]);
      if (token!==request) return;
      const result=report(rows,matches,frame,base||frame,version,mode,sort,flag);
      items=result.records;
      reportReady=true;
      $("table").setAttribute("aria-busy","false");
      $("waiting").textContent="";
      aggregate(result.summary);
      if (choose && items.length) select(items[0].i);
      else {
        const pos=items.findIndex(r=>r.i===selected);
        page=pos<0?0:Math.floor(pos/PAGE);
        showList();
      }
    } catch(e) {
      if (token===request) $("waiting").textContent="一覧の集計に失敗しました。"+e.message;
    }
  },delay);
}

function setWeight(v, delay=60) {
  live.w=Math.max(300,Math.min(700,Math.round(v)));
  $("number").value=$("weight").value=live.w;
  for (const btn of $("ticks").children) btn.setAttribute("aria-pressed",Number(btn.textContent)===live.w);
  $("audit").href="../?"+new URLSearchParams({glyph:auditKey(rows[selected]),weight:live.w});
  updateDrawing();
  refreshStats(delay);
}

function setMode(key) {
  live.mode=key;
  for (const btn of $("modes").children) btn.setAttribute("aria-pressed",btn.dataset.mode===key);
  for (const opt of $("sort").options) {
    opt.disabled=key==="pair" && ["b","gap"].includes(opt.value);
  }
  if (key==="pair" && ["b","gap"].includes(live.sort)) $("sort").value=live.sort="a";
}

function filter(choose=false) {
  const find=query(live.q);
  matches=groups[live.scope].filter(i=>find(rows[i]));
  if (!matches.length && live.q && live.scope!=="all") {
    const other=groups.all.filter(i=>find(rows[i]));
    if (other.length) {
      matches=other;
      const scope=category(rows[other[0]]);
      live.scope=other.every(i=>filters[scope][1](rows[i])) ? scope : "all";
    }
  }
  $("scope").value=live.scope;
  refreshStats(0,choose);
  syncURL();
}

function move(dir) {
  if (!reportReady) return;
  const pos=items.findIndex(r=>r.i===selected);
  const target=items[pos+dir];
  if (target) select(target.i);
}

function search() {
  live.q=$("q").value.trim();
  filter(true);
}

async function init() {
  data=await openStudy();
  useProfile(data.profile);
  rows=data.rows;
  filters=scopes();
  $("other").textContent=compact ? "明朝2書体の比較へ →" : "軽量版・画面版を比較 →";
  if (compact) {
    $("families").textContent="文選明朝";
    $("title").textContent="軽量化とヒント";
    document.title="文選明朝 ｜ "+$("title").textContent;
    $("edition").textContent="v0.11.0";
    $("version").replaceChildren(
      new Option("軽量版 × v0.10","current"),new Option("軽量版 × 画面版","old"),
      new Option("v0.10 × 画面版","pan"));
    $("listHint").textContent="一覧の見本は原字。印「●」は内白の個数差。";
    $("about").textContent="文選明朝（当時のDuo）の v0.11.0 の軽量版・画面版と、旧版（v0.10.0）を比較します。原字はIPAmj明朝 006.01と追加文字行政事務標準明朝です。2書体を直接比較すると内白と黒みの変化は B − A で集計します。";
    $("coverage").textContent="全書体で表示できるMJ 61,349字形とGJ 9,420字形が対象です。空白と未定義字形を除きます。「共通（v0.10）」「文選明朝のみ」は文選KAGE明朝（当時のPan-CJK）v0.10.0と符号列で照合した分類です。GJのAI補完は以前の対応作業の分類です。";
    $("renderMethod").textContent="FreeType 2.13.2、整数原点で測定します。画面版だけTrueTypeの命令を有効にし、自動ヒントは使いません。ウェイト400の明示指定で原字と最大1/64 pxの丸め差が出ます。カードは拡大表示で、見本は左から300、400、500、600、700です。";
  }
  live.px=data.sizes.includes(Number(params.get("px"))) ? Number(params.get("px")) : compact ? 24 : 128;
  $("px").replaceChildren(...data.sizes.map(n=>new Option(n+" px",String(n))));
  groups={};
  for (const [scope,[title,check]] of Object.entries(filters)) {
    const ids=[];
    rows.forEach((r,i)=>{if (check(r)) ids.push(i);});
    groups[scope]=ids;
    $("scope").append(new Option(title+" "+fmt(ids.length),scope));
  }
  const id=(params.get("id")||"").toUpperCase();
  const key=(params.get("key")||"").toLowerCase();
  const found=rows.findIndex(r=>r[3]===id || key && auditKey(r).toLowerCase()===key);
  const initial=found>=0 ? category(rows[found]) : "mj";
  live.scope=option("scope",filters,compact && initial==="mj" ? "full" : initial);
  selected=found>=0 ? found : ["mj","full"].includes(live.scope) ? rows.findIndex(r=>r[3]==="MJ059399") : groups[live.scope][0];
  for (const name of ["px","version","scope","q","flag","sort"]) $(name).value=live[name];
  $("overlay").checked=live.overlay;
  $("weight").value=$("number").value=live.w;
  for (const w of ticks) {
    const btn=el("button",w);
    btn.setAttribute("aria-pressed",live.w===w);
    btn.onclick=()=>setWeight(w,0);
    $("ticks").append(btn);
  }
  $("weight").oninput=e=>setWeight(+e.target.value,130);
  $("weight").onchange=e=>setWeight(+e.target.value,0);
  $("number").onchange=e=>setWeight(e.target.valueAsNumber || live.w,0);
  $("number").onkeydown=e=>{if(e.key==="Enter") e.target.blur();};
  $("px").onchange=e=>{live.px=Number(e.target.value); updateDrawing();refreshStats();};
  $("version").onchange=e=>{live.version=e.target.value;select(selected);refreshStats();};
  setMode(live.mode);
  for (const btn of $("modes").children) btn.onclick=()=>{
    setMode(btn.dataset.mode);updateDrawing();refreshStats();
  };
  $("overlay").onchange=e=>{live.overlay=e.target.checked;updateDrawing();};
  window.addEventListener("resize",()=>{ if(prepared)showText(data,rows[selected],prepared,live); });
  $("scope").onchange=e=>{
    live.scope=e.target.value;
    $("flag").value=live.flag=$("q").value=live.q="";
    filter(true);
  };
  for (const name of ["flag","sort"]) $(name).onchange=e=>{
    live[name]=e.target.value;
    refreshStats(0,true);
    syncURL();
  };
  $("find").onsubmit=e=>{e.preventDefault();search();};
  $("q").oninput=e=>{if (!e.target.value && live.q) search();};
  for (const btn of document.querySelectorAll(".quick button")) btn.onclick=()=>{
    const i=rows.findIndex(r=>r[3]===btn.dataset.id);
    live.scope=category(rows[i]);
    $("q").value=live.q=$("flag").value=live.flag="";
    $("sort").value=live.sort="id";
    filter();
    select(i);
  };
  $("prev").onclick=()=>move(-1);
  $("next").onclick=()=>move(1);
  $("prevPage").onclick=()=>{page--;showList();};
  $("nextPage").onclick=()=>{page++;showList();};
  window.addEventListener("keydown",e=>{
    if (e.ctrlKey || e.metaKey || e.altKey || /INPUT|SELECT/.test(e.target.tagName) || $("large").open) return;
    if (e.key==="ArrowLeft" || e.key==="ArrowRight") {
      e.preventDefault();
      move(e.key==="ArrowLeft"?-1:1);
    }
  });
  $("share").onclick=()=>copy($("share"),location.origin+url());
  $("load").hidden=true;
  for (const id of ["share","tools","body"]) $(id).hidden=false;
  filter(found<0 && !!(live.q||live.flag));
  await select(selected);
  if ((id||key) && found<0) {
    $("error").hidden=false;
    $("error").textContent="指定の字形は収録されていません。別の字形を表示しています。";
  }
}

init().catch(e=>{$("load").hidden=true;error(e);});
