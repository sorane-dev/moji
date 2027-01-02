(() => {
  "use strict";
  const {gid,group,face,address,codes,string,makeIndex,tsv} = MinchoProof;
  const {element:el,$,num,useFont,form,clipping,setGrid,setSize,pages,local,clamp,fail,copy} = MinchoPrint;
  const columns = ["IPAmj明朝","文選KAGE明朝","文選明朝 OFL"];
  const {labels:noteLabels,route}=MinchoLedger;
  let journal, identify;
  const records = new Map();
  let info, rows, names, origins, idx, storage, quality;
  const scans=["high","quality","short","more","holes","strength","changed"];
  const earlier={
    MJ000121:"草冠の横画を中央で分けました。",
    MJ000125:"右側を繇に組み換え、缶の上に夕と二点を置きました。",
    MJ000131:"上に丿を加え、内側を同に直しました。",
    MJ000136:"台湾向けNotoの字形を採用し、華の中の十を二つに分けました。",
    MJ000177:"王の右下の点を取り、上の夕を二点に直しました。",
    MJ000201:"月の中を二点にし、刂の左に折れを二つ置きました。",
    MJ056157:"下の麻の縦画を延ばし、右上に殳を置きました。",
    MJ035618:"二つの工が入るように弓の左を直角にしました。",
    MJ000235:"气の下を乙の折れに直しました。",
    MJ001132:"鉤を取り、両側の点の高さを合わせました。",
    MJ001342:"气の下を乙の折れに直しました。",
    MJ001505:"气の下を乙の折れに直しました。",
    MJ001522:"左に二本の縦と、左右に分かれる林を置きました。",
    MJ001889:"气の下を乙の折れに直しました。",
    MJ057030:"冖の下の尸と田を大きくしました。",
    MJ031204:"凵の内側に上の払いを追加。縦画と底の横画は離しました。",
    MJ031209:"凵の内側を短い凹と一に変更しました。",
    MJ031212:"凵の内側を一と口に変更しました。",
    MJ031191:"厂の部分とその下の処を組み直しました。",
    MJ036499:"右側を含む上下の部品の位置を修正しました。",
    MJ040268:"上部と中央の線の太さを調整しました。",
    MJ051602:"酉の右を厶と胥で組み直しました。"
  };
  const historyScopes=["changed","stroke","firstpass","recheck","probes","points","probe-open","manual-only"];
  const actionLabels={"0.006":"字形修正 0.006","0.007":"字形修正 0.007","ink-0.007":"太さ調整 0.007",seen:"一次確認",recheck:"再確認待ち"};
  const actions=new Set(["0.006","0.007","ink-0.007"]);
  const entry = r => quality.edits?.[r[6]] ?? [];
  const flagsFor = r => quality.items[r[6]];
  const reviewButtons=new Map();
  const roundFigures=new Set();
  function setupRound() {
    const data=quality.round;
    if (!data || quality.files?.round!=="round.tsv") return;
    const {round,groups}=MinchoProof.reviewGroups(idx.scope.admin,rows,quality.edits,data.figures);
    const link=$("round-link"), help=$("round-help");
    link.hidden=false;
    link.textContent="前回の校正からの変更 "+num(data.changed)+" 件";
    help.hidden=false;
    help.textContent="前回の校正用フォント（SHA256 "+data.baseline.slice(0,12)+"…）と今回（"+info.proof.slice(0,12)+"…）の共通グリフを比べ、輪郭か送り幅の変わった "+num(data.changed)+" 件のうち、文字図形番号のある "+num(round.length)+" 件を「今回の変更」にまとめました。";
    if (!round.length) return;
    if (data.sheets) help.textContent+=" 拡大図で前回と今回を並べたり、輪郭を重ねたりできます。";
    $("round-tools").hidden=false;
    $("round-options").hidden=false;
    function add(scope,label,indices) {
      idx.scope[scope]=indices;
      historyScopes.push(scope);
      const opt=el("option",null,label);
      opt.value=scope;
      $("round-options").append(opt);
      const button=el("button",null,label+" "+num(indices.length));
      button.type="button";
      button.onclick=()=>{ $("align").checked=true; choose(scope); };
      $("round-groups").append(button);
      reviewButtons.set(scope,button);
    }
    for (const i of round) roundFigures.add(i);
    add("round","今回の変更",round);
    for (const {part,changed} of groups) {
      if (changed) add("round-"+part,part+"の変更",changed);
    }
    for (const {part,list,changed} of groups) {
      if (!changed || changed.length < list.length) add("component-"+part,part+"の検査対象すべて",list);
    }
    const variants=MinchoProof.variantPeers(idx.scope.admin,rows,round);
    if (variants.length) {
      add("round-variants","異体字の組",variants);
      help.textContent+=" 「異体字の組」には、今回変更した字形と同じ親文字を持つ別の図形番号も並べています。";
    }
  }
  const decided=i=>["ok","review"].includes(records.get(i)?.state);
  let undo;
  function updateFast() {
    const index=list[pos];
    const show=reviewButtons.has($("scope").value);
    $("fast").hidden=!show;
    if(!show) return;
    const align=display(rows[index],true)[0]===idx.ipOf(rows[index]);
    const done=decided(index), label=noteLabels[records.get(index)?.state];
    $("fast-ok").disabled=$("fast-review").disabled=done || !align;
    $("fast-undo").disabled=!undo;
    $("fast-result").textContent=undo ? undo.label : done ? label+"。変更は下の記録欄から。"
        : !align ? "文字図形番号で照合すると連続で判定できます。" : "";
    $("fast-progress").textContent="残り "+num(list.filter(i=>!decided(i)).length)+" 件";
  }
  function fastRecord(state) {
    if(!$("plate").open || $("fast").hidden || $("fast-"+state).disabled) return;
    const index=list[pos], saved=records.get(index);
    // A single keystroke may advance through unreviewed items. Never replace
    // an existing decision or silently discard a different choice in the form.
    const chosen=$("decision").value;
    if(chosen && chosen!=="pending" && chosen!==state) {
      $("fast-result").textContent="下の記録欄の判定をご確認ください。";
      $("decision").focus();
      return;
    }
    const form={memo:$("memo").value,decision:chosen};
    $("decision").value=state;
    storeRecord(index);
    const stored=$("notice").textContent.startsWith("このブラウザー");
    const next=MinchoProof.nextOpen(list,pos,decided);
    const label=identify(rows[index])+"　"+noteLabels[state]+(stored?"":"（タブ内のみ）");
    undo={pos,index,saved,form,label};
    if(next===-1) {
      undo.label+="　この一覧は判定済みです。";
      updateFast();
      $("fast-undo").focus({preventScroll:true});
    } else openPlate(next);
  }
  function undoFast() {
    if(!undo) return;
    if($("memo").value!== (records.get(list[pos])?.memo||"") || $("decision").value!==(records.get(list[pos])?.state||"")) {
      $("fast-result").textContent="入力途中です。先に記録欄をご確認ください。";
      return;
    }
    const {index,pos:back,saved,form}=undo;
    undo=null;
    if(saved) records.set(index,saved);
    else records.delete(index);
    const message=persist();
    counts();paint();openPlate(back);
    $("memo").value=form.memo;
    $("decision").value=form.decision;
    $("notice").textContent=message;
    $("fast-result").textContent=identify(rows[index])+" の判定を取り消しました。";
  }
  function roundProgress() {
    if (!reviewButtons.size) return;
    const which=$("scope").value;
    for(const [key,button] of reviewButtons) button.setAttribute("aria-pressed",String(key===which));
    const current=reviewButtons.has(which);
    const count=$("round-count"),next=$("round-next");
    next.hidden=true;
    count.textContent="";
    if (!current || !list.length) return;
    const done=list.filter(decided).length;
    count.textContent="判定済み "+num(done)+" / "+num(list.length);
    if(done===list.length) return;
    next.hidden=false;
    next.onclick=()=>openPlate(list.findIndex(i=>!decided(i)));
  }
  function markArea(box,bounds) {
    const [x,y,w,h]=bounds;
    const shape=el("span","fault");
    shape.style.left="calc(50% + "+((x-22)/1000)+"em)";
    shape.style.top="calc(50% + "+((y-22)/1000)+"em)";
    shape.style.width=(w+44)/1000+"em";
    shape.style.height=(h+44)/1000+"em";
    shape.setAttribute("aria-hidden","true");
    box.append(shape);
  }
  const measuredLabel={match:"指定箇所一致",uncertain:"判別保留",blank:"描画なし",check:"指定箇所に差"};
  function setupMeasurements() {
    const u=idx.scope;
    u["manual-only"]=u.points.filter(i=>!entry(rows[i])[3]);
    u["probe-open"]=u.probes.filter(i=>quality.parts && quality.parts.observed[rows[i][6]]?.[0]!=="match");
    const panel=$("part-filter");
    const groups=new Map();
    for(const i of u.points) {
      for(const part of new Set(entry(rows[i])[1].split("・"))) if(part)
        groups.set(part,(groups.get(part)||0)+1);
    }
    for(const [part,n] of [...groups].sort((x,y)=>y[1]-x[1]||x[0].localeCompare(y[0],"ja"))) {
      const option=el("option",null,part+"　"+num(n));
      option.value="部品/"+part;
      panel.append(option);
    }
    if(!quality.parts) return;
    const {summary,observed}=quality.parts;
    if(summary.figures!==u.probes.length || u.probes.some(i=>!observed[rows[i][6]]))
      throw Error("Incomplete component measurements");
    $("parts-report").hidden=false;
    $("part-summary").textContent="部品検査は "+num(summary.figures)+" 字形に "+num(summary.tests)+" 項目です。文字図形番号を照合し、IPAmj と文選OFL それぞれの "+summary.ppem+" px の画像で、点や縦画、囲みの数などを測りました。いずれかの測定値が指定と異なるか判別を保留したのは "+num(u["probe-open"].length)+" 字形です。別に、目視項目だけを記した "+num(u["manual-only"].length)+" 字形があります。拡大図で検査内容を確認できます。";
  }
  function inspection() {
    quality=MinchoQuality;
    if(quality.proof!==info.proof) throw Error("Outdated quality data");
    if(quality.files?.changes==="changes.tsv" && quality.changes) {
      const link=$("changes-link");
      link.hidden=false;
      link.textContent="前版から変わった輪郭と送り幅 "+num(quality.changes.changed)+" 件";
      link.title="比較元のSHA256 "+quality.changes.baseline;
    }
    const items=Object.keys(quality.items).map(k=>names.admin[k]);
    if(items.some(i=>i===undefined)) throw Error("Missing quality data");
    items.sort((i,j)=>flagsFor(rows[j])[1]-flagsFor(rows[i])[1]);
    idx.scope.quality=items;
    idx.scope.high=items.filter(i=>flagsFor(rows[i])[1]>=1.5);
    if(!quality.edits && info.version==="0.006") {
      quality.edits=Object.fromEntries(Object.entries(earlier).map(([k,text])=>[k,["0.006","",text,""]]));
      $("history-link").hidden=true;
    }
    const log=idx.scope.admin.filter(i=>entry(rows[i]).length);
    const status=i=>entry(rows[i])[0];
    const unopened=i=>!status(i) || status(i)==="recheck";
    idx.scope.todo=idx.scope.high.filter(unopened);
    idx.scope.later=items.filter(unopened);
    idx.scope.follow=items.filter(i=>actions.has(status(i)));
    idx.scope.changed=log.filter(i=>actions.has(status(i)) && !status(i).startsWith("ink-"));
    idx.scope.stroke=log.filter(i=>status(i)==="ink-0.007");
    idx.scope.firstpass=log.filter(i=>status(i)==="seen");
    idx.scope.recheck=log.filter(i=>status(i)==="recheck");
    idx.scope.probes=log.filter(i=>entry(rows[i])[3]);
    idx.scope.points=log.filter(i=>entry(rows[i])[2]);
    setupMeasurements();
    setupRound();
    scans.push("todo","later","follow",...historyScopes.slice(1));
    const u=idx.scope;
    $("passes").textContent="明朝400で字形を修正したのは "+num(u.changed.length)+" 件、線の太さを調整したのは "+num(u.stroke.length)+" 件です。優先候補のうち、一次確認や修正の記録がないものは "+num(u.todo.length)+" 件です。一次確認や調整の履歴は合格判定を意味しません。端末に保存する校正記録とは別に表示します。";
    const split=quality.local_start ?? quality.reasons.length;
    idx.scope.local=items.filter(i=>flagsFor(rows[i])[2].some(ix=>ix>=split));
    idx.scope["local-only"]=idx.scope.local.filter(i=>flagsFor(rows[i])[2].every(ix=>ix>=split));
    scans.push("local","local-only");
    for(let ix=split;ix<quality.reasons.length;ix++) {
      const scope="part-"+ix;
      const opt=el("option",null,quality.reasons[ix]);
      opt.value=scope;
      $("part-groups").append(opt);
      scans.push(scope);
      idx.scope[scope]=items.filter(i=>flagsFor(rows[i])[2].includes(ix));
    }
    $("partscheck").onclick=()=>{ $("align").checked=true; choose("local"); };
    for(const [scope,ix] of Object.entries({short:0,more:1,holes:6,strength:5})) {
      idx.scope[scope]=items.filter(i=>flagsFor(rows[i])[2].includes(ix));
    }
    $("risk-count").textContent="全 "+num(info.summary.registry)+" 件を測定し、"+num(items.length)+" 件を確認候補にしました。うち "+num(idx.scope.high.length)+" 件は優先して確認できます。局所検査だけで抽出したのは "+num(idx.scope["local-only"].length)+" 件です。候補数は誤字数を意味しません。";
    $("triage").textContent="優先して確認 "+num(idx.scope.high.length);
    $("revisions").onclick=()=>{ $("align").checked=true;choose("changed"); };
    $("triage").onclick=()=>{ $("align").checked=true;choose("high"); };
  }
  let list = [], page = 1, pos = -1;
  const perPage = () => Number($("limit").value);
  const font = token => info.fonts[info.faces[group(token)]];
  const marked = r => idx.has(r,"default");

  const numString = n => num(n)+" 件";
  function method(r) {
    if (r[9]>=0) return "全角記号";
    if (r[4]<0) return "—";
    const [m] = origins[r[4]];
    if (idx.has(r,"parts")) return "部品を再構成";
    if (idx.has(r,"individual")) return "個別調整";
    if (m.startsWith("region-")) return "地域別の字形";
    if (idx.has(r,"added")) return "非漢字を追加";
    return ({
      "gj-original":"追加明朝", "latin":"Noto Serif", "latin-mark":"欧文の結合形",
      hentaigana:"変体仮名", "kana-mark":"濁点・半濁点", vert:"縦書き形", kana:"仮名の合成",
      space:"空白", notdef:"欠字記号", jp90:"JIS 90字形",registered:"登録異体字",
      jis:"JIS字形",svs:"標準化異体字",hint:"互換字形"
    })[m] || "Noto Serif CJK";
  }
  function regions(r) {
    if (r[4]<0) return "";
    const [m,src] = origins[r[4]];
    if (m.startsWith("region-")) return m.slice(7);
    const tags = Array.from(src.matchAll(/ (JP|SC|HK|TC|KR) cid/g),m=>m[1]);
    return Array.from(new Set(tags)).join(" · ");
  }
  function search(q) {
    $("q").value = q;
    $("filter").value="";
    $("scope").value="all";
    draw(true);
  }
  function choose(s) {
    $("q").value="";
    $("filter").value="";
    $("scope").value=s;
    draw(true);
  }
  function showTop() { $("browser").scrollIntoView({block:"start"}); }
  function follow(q) { closePlate(); search(q); showTop(); }
  function quick(text,fn,style="jump") {
    const b = el("button",style,text);
    b.type="button";
    b.addEventListener("click",fn);
    return b;
  }
  function counters() {
    const stats=info.summary, ip=stats.ipamj;
    const count=ip.same_input + ip.same_feature;
    const misses=ip.all_glyphs-count;
    $("nipa").textContent = num(ip.all_glyphs)+" グリフ";
    $("nkage").textContent = num(idx.scope.kage.length)+" グリフ";
    $("nofl").textContent = num(idx.scope.ofl.length)+" グリフ";
    $("coverage").textContent="文選明朝 OFL "+info.version+" は、IPAmj明朝の単独符号 "+num(ip.scalars)+" 件と異体字列 "+num(ip.variations)+" 件をすべて収録しています。GID単位では "+num(ip.all_glyphs)+" 件のうち "+num(count)+" 件（"+(count/ip.all_glyphs*100).toFixed(2)+"%）で同じ入力か置換経路を確認しました。字形の一致を保証する値ではありません。";
    for (const [label,n,key] of [
      ["符号から対応",ip.same_input,"ipa"],["置換から対応",ip.same_feature,"features"],
      ["既定字形の違い",ip.changed_defaults,"defaults"],["経路を照合できず",misses,"unmatched"]
    ]) {
      const b=quick(label,()=>{ choose(key);showTop(); },"metric");
      b.append(el("strong",null,num(n)));
      $("metrics").append(b);
    }
    const internal=ip.internal_glyphs;
    const source=Object.entries(ip.unmatched).reduce((n,[k,v])=>n+(k.startsWith("no_source")?v:0),0);
    const wide=ip.default_full_em||0, other=misses-internal-source-wide;
    const detail=$("detail-gap");
    if (wide) {
      const explanation=el("p",null,"同じ経路がない "+num(misses)+" 件のうち、");
      explanation.append(quick("全角の記号 "+num(wide)+" 件",()=>{choose("wide");showTop();}),
        " はOFLで最初から全角です。対応する符号と送り幅を確認し、置換の件数からは除いています。");
      detail.append(explanation);
    }
    detail.append(el("p",null,(wide?"残り ":"照合できない ")+num(misses-wide)+" 件のうち、"+internal+" 件はIPAmj内部のグリフ、"+source+" 件は置換元を直接入力できない合成形です。"+
      (other>0?"ほかに同じ置換経路がない字形が "+num(other)+" 件あります。":"")));
    for (const [tag,v] of Object.entries(ip.feature_paths)) {
      const tr=el("tr"),td=el("td");
      td.append(quick(tag,()=>{search("GSUB:"+tag); $("scope").value="features";draw(true);showTop();}));
      tr.append(td,...["IPA","KAGE","OFL"].map(k=>el("td",null,num(v[k]))));
      $("features").append(tr);
    }
    for (const key of info.faces) {
      const item=info.fonts[key];
      if (!item) continue;
      const row=el("p",null,item.name+"　"+item.version+"　"+num(item.count)+" グリフ");
      row.append(el("code",null,"SHA-256  "+item.sha256));
      $("sources").append(row);
    }
  }
  const prefix="mincho-ofl-journal:";
  const oldKeys=[];
  function persist() {
    try {
      localStorage.setItem(storage,journal.save(records));
      return "このブラウザーに記録しました。";
    } catch {
      return "このタブにのみ記録しました。閉じる前に校正記録を保存してください。";
    }
  }
  function storeRecord(index) {
    undo=null;
    const memo=$("memo").value.trim(), state=$("decision").value;
    const saved=records.get(index);
    if (!memo && !state) records.delete(index);
    else if(state==="pending" && saved?.previous) records.set(index,{...saved,memo});
    else if(state!=="pending") records.set(index,{state,memo,...journal.selection(index,$("plate-align").checked,$("plate-gj").checked)});
    $("notice").textContent=persist();
    counts();
    paint();
    plate();
  }
  function notice(message) {
    $("read-result").hidden=false;
    $("read-result").textContent=message;
  }
  function oldRecords(key) {
    const pairs=JSON.parse(localStorage.getItem("mincho-ofl:"+key)||"[]");
    if(!Array.isArray(pairs)) return [];
    return pairs.filter(p=>Array.isArray(p) && Number.isInteger(p[0]) && p[0]>=0 && typeof p[1]?.memo==="string" &&
      p[1].memo.length<=1000 && ["","ok","review"].includes(p[1].state));
  }
  function initRecords() {
    journal=MinchoLedger.ledger(info,rows,names,idx);
    identify=journal.identify;
    storage=prefix+info.proof;
    try {
      const value=localStorage.getItem(storage);
      if(value) journal.read(value,records);
      else if(MinchoLegacy.hashes.includes(info.proof)) {
        for(const [i,v] of oldRecords(info.proof)) if(rows[i]) records.set(i,v);
      }
      for(let i=0;i<localStorage.length;i++) {
        const key=localStorage.key(i);
        if (key?.startsWith(prefix) && key!==storage && MinchoLedger.digest(key.slice(prefix.length))) oldKeys.push(key);
      }
      for(const hash of MinchoLegacy.hashes.slice().reverse()) {
        if(hash!==info.proof && !oldKeys.includes(prefix+hash) && localStorage.getItem("mincho-ofl:"+hash)) oldKeys.push(hash);
      }
      $("older").hidden=!oldKeys.length;
    } catch {
      $("save-status").textContent="端末の記録を開けません。閉じる前に記録をファイルに保存してください。";
    }
  }
  async function importRecords(file) {
    try {
      const working=new Map(records);
      const messages=[];
      const add=text=>{
        const r=journal.read(text,working);
        const missing=(arr,name)=>arr.length?name+num(arr.length)+" 件（"+arr.slice(0,8).join("・")+(arr.length>8?"…":"")+" 行目）。":"";
        messages.push("追加 "+num(r.added.length)+" 件、うち旧版 "+num(r.pending)+" 件。"+
          missing(r.conflicts,"既存の記録と異なるため保留 ")+missing(r.skipped,"書式または照合に問題のある行 ")+
          (r.duplicates?"重複 "+num(r.duplicates)+" 件。":""));
      };
      if(file) {
        if(file.size>64*1024*1024) throw Error("64 MBを超えるファイルは読み込めません。");
        add(new TextDecoder("utf-8",{fatal:true}).decode(await file.arrayBuffer()));
      } else {
        let legacy;
        for(const key of oldKeys) {
          if(key.startsWith(prefix)) add(localStorage.getItem(key)||"");
          else {
            legacy??=await MinchoLegacy.recover();
            const data=[tsv(MinchoLedger.header)];
            for(const [i,v] of oldRecords(key))
              data.push(tsv(["0.006",key,legacy[i],"","","","","",noteLabels[v.state],v.memo]));
            add(data.join("\n"));
          }
        }
      }
      for(const [i,v] of working) if(!records.has(i)) records.set(i,v);
      counts();
      notice(messages.join("　")+"　"+persist());
      if (records.size) {
        $("align").checked=true;
        choose("notes");
        $("read-result").scrollIntoView({block:"nearest"});
      }
    } catch(error) {
      notice("読み込めませんでした。"+error.message+"　UTF-8の校正記録を指定してください。");
    }
  }
  function counts() {
    for(const name of ["ok","review","pending","notes"]) idx.scope[name]=Array.from(records).filter(([,v])=>name==="notes" || v.state===name).map(([i])=>i);
    for(const option of $("scope").options) {
      const total=idx.scope[option.value].length;
      if (!option.dataset.label) option.dataset.label=option.text;
      option.text=option.dataset.label+"　"+num(total);
      option.hidden=option.value==="added" && !total;
    }
    $("save").textContent="記録を保存（"+num(records.size)+"）";
    $("show-notes").hidden=!records.size;
    $("save").disabled=!records.size;
  }
  function save() {
    const href=URL.createObjectURL(new Blob(["\ufeff"+journal.save(records)],{type:"text/tab-separated-values;charset=utf-8"}));
    const link=el("a");
    link.download="BunsenMinchoOFL-"+info.version+"-notes.tsv";
    link.href=href;
    link.click();
    setTimeout(()=>URL.revokeObjectURL(href),3000);
  }
  function display(row, detail) {
    const aligned=$(detail?"plate-align":"align").checked;
    return journal.slots(row,detail && $("plate-gj").checked && row[7]>=0 ? "gj" : aligned ? undefined : "native");
  }
  function specimen(t, column, detail, native) {
    const title=detail?(group(t)===7 ? "追加明朝" : columns[column]):"";
    const tag= t<0?"": group(t)===0 ? (t!==native?"照合":"") : group(t)===7?"GJ":column===2 && native<0?"既定で全角":face(t).split(" ")[1];
    return form(t<0 ? null : font(t),gid(t),title,detail,tag);
  }
  function line(index,p) {
    const r=rows[index], slots=display(r,false);
    const item=el("button","line matrix");
    item.type="button";
    item.dataset.index=index;
    item.style.setProperty("--clip",clipping(slots,font));
    const left=el("span","identifier");
    const diff=marked(r) && slots[0]===r[2];
    left.append(el("strong",null,diff ? "通常入力" : identify(r)));
    if (r[0]) left.append(el("code",null,codes(r[0])));
    if (r[1]) left.append(el("span","tag",route(r)));
    if (marked(r)) left.append(el("span","tag issue",diff?"異なる図形番号":"既定字形の差"));
    else if (slots[0]!==r[2]) left.append(el("span","tag","MJで照合"));
    const info=el("span","origin");
    info.append(el("span",null,method(r)));
    const area=regions(r);
    if (area) info.append(el("small",null,area));
    const issue=flagsFor(r);
    if (issue) {
      const which=$("scope").value;
      const reason=which.startsWith("part-")?Number(which.slice(5)):issue[2][0];
      info.append(el("span","tag issue",quality.reasons[reason]));
    }
    const [action,component,goal,probe]=entry(r);
    if (reviewButtons.has($("scope").value) && $("scope").value!=="round") {
      info.append(el("span","tag",roundFigures.has(index)?"今回の変更":"比較用・変更なし"));
    }
    if (action) info.append(el("span","tag",actionLabels[action]));
    if (goal && historyScopes.includes($("scope").value)) info.append(el("small",null,goal));
    const measured=quality.parts?.observed[r[6]];
    if (measured && slots[0]===idx.ipOf(r) && historyScopes.includes($("scope").value))
      info.append(el("span","tag"+(measured[0]==="match"?"":" issue"),measuredLabel[measured[0]]));
    if (probe && !action) info.append(el("span","tag",component+"の検査"));
    if (r[9]>=0) info.append(el("span","tag","既定で全角"));
    const v=records.get(index);
    if(v) info.append(el("span","tag"+(v.state==="review"?" issue":""),noteLabels[v.state] || "メモあり"));
    const figures=slots.map((t,i)=>{
      const box=specimen(t,i,false,r[i+2]);
      if (t>=0 && (marked(r) || idx.defaults.has(r[0].split(" ")[0]) || slots[0]!==r[2])) {
        const id=i===0 ? names.ipa[t].toUpperCase() : r[6] || names.ipa[idx.ipOf(r)]?.toUpperCase();
        if (id) box.append(el("code",i===0 && diff?"different":"number",id));
      }
      if (issue?.[3].length && scans.includes($("scope").value) && $("align").checked && t>=0) markArea(box.querySelector(".sample"),issue[3][i]);
      return box;
    });
    item.append(left,...figures,info);
    item.addEventListener("click",()=>openPlate(p));
    return item;
  }
  function updateURL() {
    const params=new URLSearchParams();
    for (const [k,def] of [["scope","picks"],["q",""],["filter",""],["limit","24"],["size","78"]]) {
      const value=$(k).value;
      if (value!==def) params.set(k,value);
    }
    if (page>1) params.set("p",page);
    for(const k of ["native","grid"]) if ($(k).checked) params.set(k,"1");
    if ($("plate").open && pos>=0) {
      params.set("i",list[pos]);
      for (const k of ["plate-align","plate-grid","plate-gj"]) if ($(k).checked) params.set(k,"1");
      if ($("layers").value) params.set("layer",$("layers").value);
    }
    try { history.replaceState(null,"",params.size?"#"+params.toString():location.pathname+location.search); } catch {}
  }
  function paint() {
    roundProgress();
    const n=perPage(), frag=document.createDocumentFragment();
    page=clamp(page,1,Math.max(1,Math.ceil(list.length/n)));
    const start=(page-1)*n,end=Math.min(start+n,list.length);
    for(let p=start;p<end;p++) frag.append(line(list[p],p));
    const summary=$("summary");
    summary.replaceChildren(el("strong",null,numString(list.length)));
    if(list.length) summary.append("　"+num(start+1)+"–"+num(end)+" を表示");
    else {
      const msg=el("div","empty-message");
      msg.append(el("p",null,"条件に合う行がありません。"));
      if ($("q").value) msg.append(quick("全行から検索",()=>search($("q").value)));
      const link=el("a",null,"EX面で探す");
      link.href="ex.html#q="+encodeURIComponent($("q").value);
      msg.append(link,quick("見本に戻る",()=>choose("picks")));
      frag.append(msg);
    }
    const warnings=new Set();
    for (const i of list.slice(start,end)) {
      const r=rows[i], def=idx.defaults.get(r[0].split(" ")[0]);
      if(def!==undefined && (marked(r) || $("q").value || $("scope").value==="picks")) warnings.add(def);
    }
    const alert=$("caution");
    alert.replaceChildren();
    if(warnings.size && warnings.size<=3) {
      for (const i of warnings) {
        const d=rows[i];
        alert.append(el("div",null,codes(d[0])+" を単独で入力すると、IPAmj は "+names.ipa[d[2]].toUpperCase()+"、文選KAGE・OFL は "+names.ipa[idx.ipOf(d)].toUpperCase()+" を表示します。"));
      }
    } else if(warnings.size) {
      alert.append(el("div",null,"単独入力ではIPAmjと文選の既定字形が異なる字があります。各欄に図形番号を併記しました。"));
    }
    if (scans.includes($("scope").value) && !historyScopes.includes($("scope").value)) {
      alert.prepend(el("div",null,"差の大きい順に表示しています。朱枠は確認の目安です。誤字かどうかは原字と見比べてください。"));
    }
    if ($("native").checked) alert.prepend(el("strong",null,"同じ入力で比較中です。書体によって異なる文字図形番号が選ばれます。"));
    alert.hidden=!alert.childNodes.length;
    $("rows").replaceChildren(frag);
    pages(list.length,page,n);
    setGrid("rows");setSize();
    updateURL();
  }
  function draw(reset=false) {
    if(reset) page=1;
    const scope=$("scope").value;
    const q=$("q").value.trim();
    const byNumber=$("align").checked;
    let current=(byNumber && idx.proof[scope]) || idx.scope[scope];
    if (q) {
      let matches=idx.search(q,byNumber && (scope==="all" || Boolean(idx.proof[scope])));
      if(byNumber && (scope==="all" || scope==="admin" || idx.proof[scope]) && !/^GSUB:/i.test(q)) matches=idx.byID(matches);
      if(scope==="all") current=matches;
      else {
        // GID scopes use their canonical representative for every alias.
        const column=({ipa:2,kage:3,ofl:4,unmatched:2,wide:2,othergap:2,replaced:4,added:4})[scope];
        const hit=new Set(column && (!byNumber || !idx.proof[scope]) ? matches.map(i=>idx.best.get(rows[i][column])) : matches);
        current=current.filter(i=>hit.has(i));
      }
    }
    const filter=$("filter").value;
    list=filter.startsWith("部品/") ? current.filter(i=>entry(rows[i])[1]?.split("・").includes(filter.slice(3))) : idx.byFlag(current,filter);
    paint();
  }
  function step(delta) {
    page+=delta;paint();
    if($("heads").getBoundingClientRect().top < 90 || $("rows").getBoundingClientRect().top<0)
      $("summary").scrollIntoView({block:"start"});
  }
function overlay(slots,key) {
    const pair={ipa:[0,2],kage:[1,2],ik:[0,1]}[key];
    const block=el("span","form duo");
    const name=el("strong"), stage=el("span","over");
    for (const [ix,c] of pair.entries()) {
      const t=slots[c];
      if(ix) name.append(" ＋ ");
      name.append(el("span",ix?"blue":"red",group(t)===7?"追加明朝":columns[c]));
      stage.append(useFont(font(t),gid(t)));
    }
    block.append(name,stage,el("code",null,pair.map(c=>address(slots[c])).join(" ＋ ")));
    return block;
  }
  function blend() {
    const m=Number($("mix").value);
    $("plate-body").style.setProperty("--one",Math.min(1,(100-m)/50));
    $("plate-body").style.setProperty("--two",Math.min(1,m/50));
  }
  function describe(r,slots) {
    const note=$("plate-notes");
    note.replaceChildren();
    if (slots[0] >= 0 && slots[0] < 65536) {
      const one=names.ipa[slots[0]].toUpperCase();
      note.append(el("p",marked(r)?"issue":"", "IPAmj　"+one+
        (slots[0]!==r[2]?"（MJで照合。通常入力は "+(r[2]>=0?names.ipa[r[2]].toUpperCase():"未収録")+"）":
          marked(r)?"　文選の既定字形に対応するのは "+names.ipa[r[8]].toUpperCase()+" です。":"")));
    } else if (r[7]>=0) {
      note.append(el("p",null,"GJ追加文字です。"+(slots[0]===r[7]?"左欄に追加明朝を表示しています。":"原字は追加明朝で確認できます。")));
    }
    if (slots[2]>=0) {
      const [m,src]=origins[slots[2]];
      const origin=el("p",null,"OFL　"+method(r)+"　");
      origin.append(el("code",null,m+"  /  "+src));
      note.append(origin);
    }
    const prior=records.get(list[pos]);
    if(prior && !prior.previous && journal.slots(r,prior.view)[0]!==slots[0]) {
      const saved=address(journal.slots(r,prior.view)[0]);
      note.append(el("p","issue","記録時の左欄は"+(saved||"空欄")+"でした。現在の表示とは異なります。"));
    }
    if(prior?.previous) note.append(el("p","issue","旧版 "+prior.previous.slice(0,12)+"… の記録（"+(noteLabels[prior.was]||"メモあり")+"）です。この版で確認してください。"));
    const [action,part,goal,probe]=entry(r);
    if(action) note.append(el("p",null,"明朝400　"+actionLabels[action]));
    if(goal) note.append(el("p",null,(part?"確認箇所　"+part+"　":"")+goal+(probe?"":"　（目視項目）")));
    const observed=quality.parts?.observed[r[6]];
    if(observed && slots[0]===idx.ipOf(r)) {
      const [status,a,b]=observed, strings=quality.parts.captions;
      const value=a===b?"両書体　"+strings[a]:"IPAmj　"+strings[a]+"　／　OFL　"+strings[b];
      note.append(el("p",status==="match"?"measured":"measured issue","部品検査　"+measuredLabel[status]+"　"+value));
    }
    if(r[9]>=0) note.append(el("p",null,"OFLはこの符号の既定字形が全角です。fwid による置換はありません。"));
    const issue=flagsFor(r);
    if (issue) {
      const causes=issue[2].map(i=>quality.reasons[i]);
      note.append(el("p","issue","確認候補　"+causes.join("・")+"　／　同じ図形番号の原字と比較　／　優先度 "+issue[1].toFixed(2)));
    }
    const aliases=new Set();
    for (const token of slots) {
      if (token<0 || group(token)===7) continue;
      for (const i of idx.slots.get(token)) if (i!==list[pos]) aliases.add(i);
    }
    if(aliases.size) {
      const d=el("details");
      d.append(el("summary",null,"いずれかの書体で同じGIDになる入力　"+numString(aliases.size)));
      for (const i of aliases) {
        const a=rows[i];
        const which=slots.flatMap((t,j)=>t>=0 && a[j+2]===t?[["IPAmj","KAGE","OFL"][j]]:[]);
        d.append(quick(codes(a[0])+(a[1]?" "+route(a):"")+"（"+which.join("・")+"）",()=>{
          closePlate();
          choose("all");page=Math.floor(i/perPage())+1;paint();openPlate(i);
        }));
      }
      note.append(d);
    }
  }
  function previousSpecimen(row, slot) {
    const key=info.faces[group(slot)];
    const prior=quality.round?.sheets?.[key];
    if (!prior || !roundFigures.has(names.admin[row[6]])) return null;
    const cell=prior.gids.indexOf(gid(slot));
    return cell < 0 ? null : {font:prior, cell};
  }
  function previousOverlay(old, current) {
    const line=el("span","form duo");
    const name=el("strong"), stage=el("span","over");
    name.append(el("span","red","前回")," ＋ ",el("span","blue","今回"));
    stage.append(useFont(old.font,old.cell),useFont(font(current),gid(current)));
    line.append(name,stage,el("code",null,address(current)));
    return line;
  }
  function plate() {
    const index=list[pos],r=rows[index];
    $("prev").disabled=pos<=0;
    $("next").disabled=pos>=list.length-1;
    $("plate-no").textContent="拡大図　"+num(pos+1)+" / "+num(list.length);
    $("plate-name").textContent=[marked(r) && !$("plate-align").checked?"通常入力":identify(r),codes(r[0]),route(r)].filter(Boolean).join("　");
    $("match").hidden=idx.ipOf(r)===r[2];
    $("gj").hidden=!(r[7]>=0);
    const slots=display(r,true);
    const holder=$("plate-body");
    for (const [key,js] of Object.entries({ipa:[0,2],kage:[1,2],ik:[0,1]})) {
      const opt=$("layers").querySelector('option[value="'+key+'"]');
      opt.disabled=js.some(j=>slots[j]<0 || font(slots[j]).blank.includes(gid(slots[j])));
      if(opt.disabled && opt.selected) $("layers").value="";
      if(key==="ipa" || key==="ik") opt.text=opt.text.replace(/^(IPAmj|追加明朝)/,group(slots[0])===7?"追加明朝":"IPAmj");
    }
    const prior=previousSpecimen(r,slots[2]);
    for (const key of ["previous","delta"]) {
      const opt=$("layers").querySelector('option[value="'+key+'"]');
      opt.hidden=!quality.round?.sheets;
      opt.disabled=!prior || (key==="delta" && (prior.font.blank.includes(prior.cell) ||
        font(slots[2]).blank.includes(gid(slots[2]))));
      if (opt.selected && opt.disabled) $("layers").value="";
    }
    const mode=$("layers").value;
    const withPrior=mode==="previous" || mode==="delta";
    $("mix-box").hidden=!mode || mode==="previous";
    let clip=clipping(slots,font);
    if (withPrior) clip=Math.max(clip,clipping([prior.cell],()=>prior.font));
    holder.style.setProperty("--clip",Math.max(1.48,clip));
    if (mode==="previous") {
      holder.replaceChildren(
        specimen(slots[0],0,true,r[2]),
        form(prior.font,prior.cell,"文選明朝 OFL 前回",true,face(slots[2]).split(" ")[1]),
        form(font(slots[2]),gid(slots[2]),"文選明朝 OFL 今回",true,face(slots[2]).split(" ")[1])
      );
    } else if (mode==="delta") {
      holder.replaceChildren(previousOverlay(prior,slots[2]));
    } else {
      holder.replaceChildren(...(mode?[overlay(slots,mode)]:slots.map((t,j)=>specimen(t,j,true,r[j+2]))));
    }
    holder.classList.toggle("ruled",$("plate-grid").checked);
    const issue=flagsFor(r);
    $("areas").hidden=!issue?.[3].length || !!mode || slots[0]!==idx.ipOf(r);
    if (!$("areas").hidden && $("plate-areas").checked) {
      holder.querySelectorAll(".sample").forEach((sample,i)=>{if(slots[i]>=0) markArea(sample,issue[3][i]);});
    }
    blend();describe(r,slots);updateFast();
    if (withPrior) {
      const a=quality.round.baseline.slice(0,12),b=info.proof.slice(0,12);
      $("plate-notes").prepend(el("p",null,"前回 "+a+"…　今回 "+b+"…　同じ文字図形番号の校正用フォントを比較"));
    }
    $("copy").disabled=$("variants").disabled=!r[0];
    updateURL();
  }
  function openPlate(p,params) {
    if (p<0 || p>=list.length) return;
    pos=p;
    const index=list[p];
    const v=records.get(index);
    $("memo").value=v?.memo||"";$("decision").value=v?.state||"";
    $("notice").textContent="";
    if (!$("plate").open) {
      $("plate-grid").checked=params ? params.has("plate-grid"):$("grid").checked;
      $("plate-align").checked=params ? params.has("plate-align"):$("align").checked;
      $("plate-gj").checked=params ? params.has("plate-gj"):false;
      $("layers").value=params?.get("layer")||"";
      if ($("layers").selectedIndex<0) $("layers").value="";
      $("plate").showModal();
    }
    plate();$("plate").scrollTop=0;
  }
  function closePlate() {
    if (!$("plate").open) return;
    const index=list[pos], old=page;
    undo=null;
    $("plate").close();
    page=Math.floor(pos/perPage())+1;
    pos=-1;
    draw();
    const item=$("rows").querySelector('[data-index="'+index+'"]');
    if (item) {
      item.focus({preventScroll:true});
      if(old!==page || item.getBoundingClientRect().top<0) item.scrollIntoView({block:"center"});
    }
    updateURL();
  }
  function events() {
    $("search").addEventListener("submit",e=>{e.preventDefault();search($("q").value);});
    $("q").addEventListener("search",()=>{ if(!$("q").value) search(""); });
    $("reset").onclick=()=>choose("picks");
    for (const b of document.querySelectorAll("[data-q]")) b.onclick=()=>search(b.dataset.q);
    $("scope").onchange=()=>{
      if (scans.includes($("scope").value)) {
        $("align").checked=true;
        return choose($("scope").value);
      }
      if ($("scope").value==="picks") return choose("picks");
      $("filter").value="";
      draw(true);
    };
    $("filter").onchange=()=>{
      if ($("scope").value==="picks") $("scope").value=$("filter").value.startsWith("部品/")?"points":"all";
      draw(true);
    };
    for (const b of document.querySelectorAll("[data-step]")) b.onclick=()=>step(Number(b.dataset.step));
    $("page").onchange=()=>step(Number($("page").value)-page);
    $("page").onkeydown=e=>{if(e.key==="Enter") $("page").blur();};
    $("limit").onchange=()=>draw(true);
    $("align").onchange=$("native").onchange=()=>draw(true);
    $("grid").onchange=()=>{setGrid("rows");updateURL();};
    $("size").oninput=setSize;
    $("size").onchange=updateURL;
    $("save").onclick=save;
    $("read-notes").onclick=()=>$("record-file").click();
    $("show-notes").onclick=()=>{ choose("notes");showTop(); };
    $("older").onclick=()=>importRecords(null);
    $("record-file").onchange=()=>{
      const file=$("record-file").files[0];
      $("record-file").value="";
      if(file) importRecords(file);
    };
    $("close").onclick=closePlate;
    $("plate").oncancel=e=>{e.preventDefault();closePlate();};
    $("prev").onclick=()=>openPlate(pos-1);
    $("next").onclick=()=>openPlate(pos+1);
    for(const k of ["plate-gj","plate-grid","plate-align","plate-areas","layers"]) $(k).onchange=plate;
    $("mix").oninput=blend;
    $("variants").onclick=()=>follow("U+"+rows[list[pos]][0].split(" ")[0]);
    for(const state of ["ok","review"]) $("fast-"+state).onclick=()=>fastRecord(state);
    $("fast-undo").onclick=undoFast;
    $("record-save").onclick=()=>storeRecord(list[pos]);
    $("memo").onkeydown=e=>{ if (e.key==="Enter" && !e.isComposing) storeRecord(list[pos]); };
    $("copy").onclick=()=>copy(string(rows[list[pos]][0]),$("copy"));
    for(const b of document.querySelectorAll(".share")) b.onclick=()=>{
      updateURL();copy(location.href,b);
    };
    document.addEventListener("keydown",e=>{
      if(e.isComposing||e.altKey||e.metaKey||e.ctrlKey||e.shiftKey||/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName))return;
      if($("plate").open && !$("fast").hidden && (e.key==="1" || e.key==="2")) {
        e.preventDefault();
        if(!e.repeat) fastRecord(e.key==="1"?"ok":"review");
        return;
      }
      const delta=e.key==="ArrowLeft"?-1:e.key==="ArrowRight"?1:0;
      if(!delta)return;
      e.preventDefault();
      if ($("plate").open) openPlate(pos+delta);
      else step(delta);
    });
  }
  function restore() {
    const p=new URLSearchParams(location.hash.slice(1));
    for(const k of ["scope","filter","limit","q","size"]) {
      if (!p.has(k)) continue;
      const item=$(k), initial=item.value;
      item.value=p.get(k).slice(0,1500);
      if (item.tagName==="SELECT" && item.selectedIndex<0) item.value=initial;
    }
    if(p.get("q") && !p.has("scope")) $("scope").value="all";
    $(p.has("native")?"native":"align").checked=true;
    $("grid").checked=p.has("grid");
    page=clamp(p.get("p"),1,rows.length);
    draw();
    if(p.has("i")) openPlate(list.indexOf(Number(p.get("i"))),p);
  }
  try {
    local();
    info=MinchoCatalog;rows=MinchoRows;names=MinchoNames;origins=MinchoOrigins;
    idx=makeIndex(info,rows,names);
    idx.scope.picks=["選","MJ010218","𠮷","MJ006373","邊","𠙹","切","𛀂","GJ000255","あ","。","U+31F7 U+309A","U+0030","Ω","U+1E9E"].map(q=>idx.search(q)[0]).filter(i=>i!==undefined);
    initRecords();
    inspection();counters();events();counts();
    const anchor=location.hash;
    restore();
    $("waiting").hidden=true;$("browser").hidden=false;
    if (["#gap","#help","#heading"].includes(anchor)) document.querySelector(anchor).scrollIntoView();
  } catch(error) {fail(error);}
})();
