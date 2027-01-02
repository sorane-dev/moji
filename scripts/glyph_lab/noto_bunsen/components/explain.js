"use strict";
(() => {
  const {rows, meta, links} = globalThis.CompositionStudy;
  const el = id => document.getElementById(id);
  const set = (id, value) => { el(id).textContent = value; };
  if (meta.matcher === "angular") {
    set("distance-note", "濃淡が変化する向きを8方向に分け、8×8の区画ごとに分布を比べた距離です。");
  }
  const replace = (id, ...nodes) => el(id).replaceChildren(...nodes);
  const region = {JP:"日本", KR:"韓国", SC:"中国・簡体字", TC:"台湾", HK:"香港"};
  const tags = {
    sweep:"上部の払いが続く", claws:"上の払いを離す",
    separated:"口と田を離す", "three-cells":"田の上に三段",
    "post-joined":"田の上に三段と縦画", closed:"中央の縦画につなぐ",
    "vertical-bar":"縦画と短い横画", "dot-bar":"点と短い横画",
    "vertical-plain":"縦画と八", "dot-plain":"点と八"
  };
  const verdicts = {assembled:"合成", retry:"候補を変更", right:"保留・旁がない",
    left:"保留・偏がない", fit:"保留・配置", checklist:"保留・形の違い"};
  const holds = {
    left:"条件に合う偏を、残った字から取り出せませんでした。",
    right:"この形の旁を、残った字から取り出せませんでした。",
    fit:"輪郭を保ち、隙間と偏の形を確かめられる組み合わせが見つかりませんでした。",
    checklist:"候補を変えても登録された特徴をすべて確認できませんでした。"
  };
  const checks = {match:"登録検査に一致",check:"再確認が必要",uncertain:"判定できない特徴あり",
    unlisted:"登録検査なし",hold:"合成を保留"};
  const ratio = number => (number / 1000).toFixed(3);
  const fmt = n => n.toLocaleString("ja-JP");
  function node(tag, value) {
    const n = document.createElement(tag);
    if (value) n.textContent = value;
    return n;
  }
  function panel(title, src, note) {
    const fig = node("figure");
    const art = node("div");
    art.className = "art";
    if (src) {
      const im = node("img");
      im.alt = title;
      im.src = src;
      art.append(im);
    } else {
      art.classList.add("blank");
      art.textContent = "保留";
    }
    const caption = node("figcaption", title);
    if (note) caption.append(node("small", note));
    fig.append(art,caption);
    return fig;
  }
  const code = c => "U+" + c.codePointAt(0).toString(16).toUpperCase().padStart(4,"0");
  const label = ch => ch.codePointAt(0)>65535 ? code(ch) : ch;
  const side = d => panel("「"+ label(d.src[0]) + "」" + d.src[1], d.file,
    d.src[2] + " ["+ d.slots.join(",") + "]");
  const filters = [
    ["全件", () => true],
    ["候補を変更", r => r.state === "retry"],
    ["登録検査で保留", r => r.state === "checklist"],
    ["合成を保留", r => !r.proof],
    ["配置を保留", r => r.state === "fit"],
    ["部品なし", r => ["right","left"].includes(r.state)],
    ["文選と輪郭一致", r => r.exact],
    ["偏と旁に検査あり", r => r.proof && r.checks],
    ["偏だけを検査", r => r.proof && !r.checks],
    ["構造を個別指定", r => !r.auto],
    ...Object.keys(region).map(k => ["旁 " + region[k], r => r.plan?.right.src[1] === k]),
    ["偏と旁が接触", r => r.contact > 0],
    ["位置を調整", r => r.plan?.shift > 0]
  ];
  filters.forEach(([label,test],i) => {
    const count=rows.filter(test).length;
    if (count) el("filter").add(new Option(label+"（"+count+"）",i));
  });
  let list=rows;
  let current;
  function read(r) {
    replace("read", panel("IPAmj",r.id+"-ipa.png","GID "+r.ipa),
      panel("読み取った境界",r.id+"-split.png", "接触 "+r.contact+" 画素"));
    explain(r);
  }
  function mark(c, src) {
    const im=node("img");
    im.className="name-glyph";
    im.src=src;
    im.alt=c;
    im.title=c+" "+code(c);
    return im;
  }
  function explain(r) {
    const [best, second]=r.neighbors;
    const name=hit=>mark(hit.char,"ref-"+hit.gid+".png");
    replace("details","偏の見本は"+r.anchor+"。旁の第一候補は「",name(best),
      "」、次点は「",name(second),"」。距離の比は"+ratio(r.ratio)+"です。");
    replace("scores",...[best, second].map((hit,i)=>{
      const li=node("li");
      const scores=node("span",(i?"次点":"第一候補")+"　距離 "+fmt(hit.score));
      scores.append(node("small",code(hit.char)+"　GID "+hit.gid));
      li.append(name(hit),scores);
      return li;
    }));
    el("chart").src=r.id+"-features.png";
    set("margin","第一候補の距離は、次点の"+ratio(r.ratio)+"倍です。値が小さいほど候補間に差があります。");
    replace("meaning",r.left+" ＋ ",r.right===best.char?name(best):r.right,
      (r.top?"（"+tags[r.top]+"）":"")+(r.auto?"":"　個別指定"));
  }
  function draw(r) {
    const p=r.plan;
    const color=el("color").checked;
    const output=p?r.id+(color?"-ink.png":"-proof.png"):null;
    replace("take",...(p?[side(p.left),side(p.right)]:[panel("偏",null), panel("旁",null)]));
    if (p) {
      set("donation","「"+label(p.left.src[0])+"」の偏と「"+label(p.right.src[0])+"」の旁を使います。");
      set("source","角括弧内は元の輪郭番号です。取り出した旁の次点との距離の比は"+ratio(p.ratio)+"。");
    } else {
      set("donation",holds[r.state]);
      set("source","保留分は試験用フォントに含めていません。");
    }
    replace("build",panel("今回の合成",output,p?"試験 GID "+r.proof:"該当なし"),
      panel("文選明朝 OFL",r.id+"-actual.png","本体 GID "+r.gid));
    set("result",!p?"右に現行の字形を示します。":r.exact?
      "本体の輪郭と描画が一致しました。":"本体とは異なる輪郭です。");
    set("metric",!p?"":("最短距離は "+p.gap+" 画素。"+
      (p.shift?"左右の部品を外側へ各 "+p.shift+" / 1000 em 移動。":"元の位置を保っています。")));
    el("initial").hidden=!r.initial;
    if (r.initial) {
      set("retry",p?"別の組み合わせで再試行":"初回の合成を取り下げ");
      set("diff", (r.previous==="uncertain"?"初回は判定できない特徴がありました。":"初回の合成は登録した特徴と異なりました。")+
        (p?"選び直した結果と見比べられます。":"今回は保留し、文選本体と比較します。"));
      replace("second",panel("IPAmj",r.id+"-ipa.png"), panel("初回",r.id+"-first.png"),
        panel(p?"再試行":"文選本体",r.id+(p?"-proof.png":"-actual.png")));
    }
  }
  function show(r) {
    current=r;
    el("empty").hidden=!!r;
    el("study").hidden=!r;
    el("back").disabled=el("next").disabled=list.length<2;
    const index=list.indexOf(r);
    set("position",(index+1)+" / "+list.length);
    if (!r) return;
    replace("key",r.id+"　",mark(r.char,r.id+"-ipa.png"));
    set("sequence",r.sequence);
    set("operation",verdicts[r.state]);
    el("inspect").hidden=!links.site;
    if(links.site) el("inspect").href=links.site+"#scope=admin&q="+encodeURIComponent(r.id);
    read(r);
    draw(r);
    el("evidence").classList.toggle("flag",r.status!=="match");
    set("assessment",checks[r.status]+(r.proof?"　"+r.probes+"項目":""));
    set("criteria",r.criteria || "個別の判定条件はありません。");
    set("bounds",r.checks?
      "偏以外を調べる検査は"+r.checks+"項目です。":"検査範囲は偏側に限られます。旁は画像でご確認ください。");
    const start=Math.max(0,Math.min(list.length-9,index-4));
    replace("jump",...list.slice(start,start+9).map(row => {
      const a=node("a");
      a.append(mark(row.char,row.id+"-ipa.png")," "+row.id);
      a.href="#"+row.id;
      if (row===r) a.setAttribute("aria-current","true");
      a.onclick=event=>{if(!event.metaKey&&!event.ctrlKey){event.preventDefault();show(row);}};
      return a;
    }));
    if (location.hash!=="#"+r.id) history.replaceState(null,"","#"+r.id);
    document.title=r.id+" "+r.char+"　別の字から組む｜文選明朝";
  }
  function route() {
    if (location.hash==="#about") return;
    const r=rows.find(item=>item.id===location.hash.slice(1));
    if (r && !list.includes(r)) reset(r);
    else if (r) show(r);
  }
  function apply(wanted) {
    const q=el("query").value.trim().toLowerCase();
    const test=filters[Number(el("filter").value)][1];
    list=rows.filter(r=>{
      if(!test(r))return false;
      const p=r.plan;
      return [r.id,r.char,r.sequence,r.left,r.right,r.second,code(r.best),code(r.second),r.criteria,r.top,
        ...(p?[...p.left.src,...p.right.src,code(p.left.src[0]),code(p.right.src[0])]:[])].join(" ").toLowerCase().includes(q);
    });
    show(list.includes(wanted)?wanted:list[0]);
  }
  function reset(target) {
    el("filter").value="0";
    el("query").value="";
    apply(target);
  }
  function step(i) {
    if(list.length)show(list[(list.indexOf(current)+i+list.length)%list.length]);
  }
  el("back").onclick=()=>step(-1);
  el("next").onclick=()=>step(1);
  el("color").onchange=()=>{if(current)draw(current);};
  el("reset").onclick=()=>reset();
  el("filter").onchange=()=>apply();
  el("query").oninput=()=>apply();
  window.addEventListener("hashchange",route);
  window.addEventListener("keydown",event=>{
    if(event.altKey||event.ctrlKey||event.metaKey||event.target.closest("input,select"))return;
    if (event.key==="ArrowLeft"||event.key==="ArrowRight") {
      event.preventDefault();
      step(event.key==="ArrowLeft"?-1:1);
    }
  });
  set("intro",fmt(meta.total)+"字形を対象に、"+fmt(meta.proposed)+"件を合成、"+
    fmt(meta.total-meta.proposed)+"件を保留。\n文選本体と輪郭・描画が一致したのは"+meta.exact+"件です。");
  set("basis",(meta.total===meta.automatic?
    "全"+meta.total+"件の構造をIPAmjから自動で読みました。":
    meta.total+"件のうち"+meta.automatic+"件はIPAmjから構造を自動で読み、残りは個別に指定しました。")+
    "対象の文字に対応する"+meta.excluded+"グリフを先に除き、日本・韓国・中国・台湾・香港向けNoto Serif CJKの"+
    fmt(meta.inspected)+"グリフから部品を探しました。");
  const areas=Object.entries(meta.regions).sort((a,b)=>b[1]-a[1]).map(([k,count])=>region[k]+"向け"+count+"件");
  set("region","採用した旁の出典は"+(areas.join("、")||"該当なし")+"です。共通の輪郭は最初に見つかった地域を表示します。");
  set("disclaimer","本体の SHA-256　"+meta.actual);
  for(const [id,path] of Object.entries({manifest:"proposed-parts.tsv",full:"BunsenComponentStudy-Regular.ttf"})) {
    el(id).href=links.proof+"/"+path;
  }
  el("goal").href=links.bank+"/targets.jsonl";
  el("note").href="NOTICE.txt";
  el("license").href="OFL.txt";
  el("full").hidden=!meta.proposed;
  reset(rows.find(r=>r.id===location.hash.slice(1))||rows.find(r=>r.exact)||rows.find(r=>r.state==="retry"));
})();
