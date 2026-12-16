/* The only binary payload is a gzip stream of KAGE paths and audit data
   per glyph. No fetches, tracking, font or reference data are needed. */
(() => {
  "use strict";
  const {meta, cases} = sheets;
  const $ = id => document.getElementById(id);
  const labels = {stable:"下書き可",limited:"一部の書体のみ",sensitive:"再現せず",regression:"追加検査で悪化",blocked:"別条件で悪化",equal:"解消なし"};
  const names = {regular:"明朝 標準",light:"明朝 細字",medium:"明朝 太字",book:"Book 標準","book-light":"Book 細字","book-medium":"Book 太字",wide:"Wide 標準",gothic:"ゴシック"};
  const reasons = {junction:"画の接続",topology:"内白や点の位置",counter:"内白",iou:"重なり"};
  const fixes = {junction:"画の切れ",new_counters:"余計に閉じた内白",opened_counters:"開いた内白",missing_marks:"欠けた点"};
  const formats = {ttf:"TTF",cff:"CFF",otf:"CFF",editor:"編集画面",outline:"輪郭"};
  const samples = [
    ["GJ006562",57345,"明朝の内白"],["GJ006127",57346,"ゴシックの接続"],
    ["GJ006632",57347,"内白と接続"],["GJ008371",57346,"短い横画"],
    ["GJ004271",57345,"拡大で保留"],["GJ007589",57352,"細字で悪化"],["GJ008677",0,"CFF で保留"]
  ];
  const order = ["stable","regression","sensitive","limited","blocked","equal"];
  const short = k => meta.index[k].map(x=>x[1]);
  function rank(id) {
    const i = samples.findIndex(([key])=>key===id);
    return i>=0 ? i-10 : Math.min(...short(id).map(s=>order.indexOf(s)));
  }
  const identifiers = Object.keys(cases).sort((a,b)=>rank(a)-rank(b)||a.localeCompare(b));
  const stable = identifiers.filter(k=>short(k).includes("stable"));
  const clip = (v,m,M) => Math.max(m,Math.min(M,v));
  const int = n => n.toLocaleString("ja-JP");
  function tag(a,text,cl) {
    const node=document.createElement(a);
    if (text!==undefined) node.textContent=text;
    if (cl) node.className=cl;
    return node;
  }
  function fact(key,value) {
    $("facts").append(tag("dt",key),tag("dd",value));
  }
  const firstOf = id => {
    const top=samples.find(x=>x[0]===id);
    const known=meta.index[id];
    if(top&&known.some(x=>x[0]===top[1]))return top[1];
    for (const state of order) {
      const option=known.find(([_,result])=>result===state);
      if(option)return option[0];
    }
    return known[0][0];
  };
  function overview() {
    const totals=meta.totals;
    const sum=meta.summary;
    for(const [k,v] of [["外字",sum.roots],["比較案",sum.native],["下書き",totals.stable||0],["対象字",stable.length]]) {
      const col=tag("div");
      col.append(tag("span",int(v)),k);
      $("totals").append(col);
    }
    for (const id of identifiers) {
      $("figure").add(new Option(id+(stable.includes(id)?"　下書きあり":""),id));
    }
    $("examples").append(tag("span","見どころ"));
    for (const [name,tile,label] of samples) {
      if(!identifiers.includes(name))continue;
      const button=tag("button",label);
      button.dataset.id=name;
      button.onclick=()=>go(name,tile||firstOf(name));
      $("examples").append(button);
    }
    const fmt=totals.stable||0;
    const printed=fmt+(totals.sensitive||0)+(totals.limited||0)+(totals.regression||0);
    $("funnel").textContent="外字"+int(sum.roots)+"字のうち、検査が必要な"+int(meta.eligible)+"字に"+int(sum.tried)+"通りの移動を試しました。最初の検査を通った"+int(sum.native)+"案を全件収録。このうち"+int(printed)+"案に追加検査を行い、"+fmt+"案を下書きとして残しました。";
    $("grids").textContent="追加検査には FreeType "+meta.freetype.join(".")+" を使用。ヒント命令を無効にし、1全角の画素数と描き始めのずれを変えて比べました。条件は「画素数 / ずれ（px）」で "+meta.grids.map(g=>g.join(" / ")).join("、")+" です。";
    if(meta.origins) {
      const [list,zip]=meta.origins.docs;
      $("catalogCheck").hidden=false;
      $("catalogCheck").textContent="外字"+int(meta.origins.verified)+"件の図形名・仮の文字コードを照合しました。行政事務標準文字の一覧（"+list.version+"、PDF 約44 MB）と、対応表（"+zip.version+" の characters-map.pdf）を使用。原図のリンクは PDF ファイルの先頭を1ページとします。";
    }
    $("sources").textContent="カタログ "+meta.phase+"　参照 acgjm　検査記録 SHA-256 "+meta.report;
    if (location.pathname.includes("/ink-lab/proof/")) $("finish").href="../finish/";
    $("about").onclick=e=>{e.preventDefault();$("method").open=true;$("method").scrollIntoView();$("method").querySelector("summary").focus({preventScroll:true});};
  }
  let page, sample, current, seq=0;
  const note = (str) => { $("loading").hidden=!str; $("loading").textContent=str||""; };
  function fail(error) {
    note("試し刷りを開けません。新しいブラウザで再度お試しください。");
    $("page").hidden=true;
    console.error(error);
  }
  function link(id,tile) {return "#"+id+"-"+tile;}
  function go(id,tile) {
    if(location.hash===link(id,tile))return;
    location.hash=link(id,tile);
  }
  async function unpack(key) {
    const binary=Uint8Array.from(atob(cases[key]),c=>c.charCodeAt(0));
    const input=new Blob([binary]).stream().pipeThrough(new DecompressionStream("gzip"));
    return JSON.parse(await new Response(input).text());
  }
  async function route() {
    const token=++seq;
    if (location.hash==="#method") $("method").open=true;
    const m=location.hash.match(/^#(GJ\d{6})(?:-(\d+))?$/);
    const id=m&&identifiers.includes(m[1]) ? m[1] : identifiers[0];
    const n=m&&Number(m[2]);
    const tile=meta.index[id].some(p=>p[0]===n) ? n : firstOf(id);
    const loaded=page&&page.figure===id?page:await unpack(id);
    if(token!==seq)return;
    page=loaded;
    sample=page.proposals.find(x=>x.tile===tile);
    $("figure").value=id;
    $("choice").replaceChildren();
    for(const p of page.proposals) {
      const desc=motion(p.edit);
      $("choice").add(new Option((p.edit.entry+1)+"行目　"+desc+"　"+labels[p.assessment],p.tile));
    }
    $("choice").value=tile;
    document.querySelectorAll("#examples button").forEach(b=>b.setAttribute("aria-current",String(b.dataset.id===id)));
    let style="regular", fmt="ttf";
    const extra=sample.independent;
    if(extra.added?.length) [style,fmt]=extra.added[0];
    else if(extra.stable?.length) style=extra.stable[0][0];
    else if(sample.proof.regressions.length) {
      const [first,f]=sample.proof.regressions[0].split("/");
      style=first; fmt=f==="cff"?"otf":"ttf";
    } else if(sample.proof.improvements.length) style=sample.proof.improvements[0].split("/")[0];
    $("hand").value=style;
    $("format").value=fmt;
    $("title").textContent=id;
    document.title=id+"　外字の校正台 ｜ moji";
    $("catalog").textContent="元の状態　"+page.status;
    const loc=page.origin, doc=meta.origins?.docs[0];
    const linked=!!(loc&&doc?.url.startsWith("https://www.digital.go.jp/"));
    $("registry").hidden=!linked;
    $("sourceFile").removeAttribute("href");
    if(linked) {
      $("sourceFile").href=doc.url+"#page="+loc.page;
      $("sourceFile").textContent="原図を開く ↗　PDF "+loc.page+"頁";
      $("place").textContent=loc.row?"上から"+loc.row+"行目・左から"+loc.column+"列目":"";
      $("pua").textContent="仮の符号 "+loc.code+"　対応表 "+loc.mapPage+"頁　原図は約44 MB";
      const note=sample.draft&&({
        GJ006562:"見どころ　中央の囲みの左下。横画との白に加え、原図で平らな縦画の先が、修正後にも尖っていないかを見比べます。",
        GJ006127:"見どころ　ゴシックで囲みの横画と縦画の間にすき間が残らないかを確かめます。",
        GJ006632:"見どころ　ゴシックで囲みの横画と縦画の間にすき間が残らないかを確かめます。",
        GJ008371:"見どころ　ゴシックで囲みの横画と縦画の間にすき間が残らないかを確かめます。"
      })[id];
      $("hint").hidden=!note;
      $("hint").textContent=note||"";
    }
    $("editTitle").textContent=(sample.edit.entry+1)+"行目　"+(sample.edit.point===0?"始点":"終点")+"を"+motion(sample.edit);
    mark("original",sample.edit.before,sample.edit.after);
    mark("edited",sample.edit.after,sample.edit.before);
    $("draft").hidden=!sample.draft;
    $("draft").removeAttribute("href");
    if (sample.draft) {
      const prefix=location.protocol==="file:"?"https://moji.sorane.dev":"";
      $("draft").href=prefix+sample.draft.url;
      $("notice").textContent="元のIDと分けて下書きを開きます。未承認です。原資料と照合してください。";
    } else {
      $("notice").textContent="追加確認が必要な案です。Studio への転送は用意していません。";
    }
    for (const [i,sign] of [["prev",-1],["next",1]]) {
      const other=identifiers[(identifiers.indexOf(id)+sign+identifiers.length)%identifiers.length];
      $(i).onclick=()=>go(other,firstOf(other));
    }
    proof();
    $("page").hidden=false;
    note("");
    if (location.hash==="#method") $("method").scrollIntoView();
  }
  function motion(edit) {
    const [dx,dy]=edit.shift;
    return [(dx<0?"左へ":"右へ")+Math.abs(dx),(dy<0?"上へ":"下へ")+Math.abs(dy)]
      .filter((_,i)=>edit.shift[i]).join("・");
  }
  function mark(id,raw,other) {
    const node=$(id),parts=other.split(":");
    node.replaceChildren();
    raw.split(":").forEach((s,i)=>{
      if(i)node.append(":");
      node.append(s===parts[i]?s:tag("mark",s));
    });
  }
  function setPath(node,d,vol) {
    node.setAttribute("d",d);
    const f=200/vol.em;
    node.setAttribute("transform","matrix("+f+" 0 0 "+(-f)+" 0 "+(f*vol.asc)+")");
  }
  // Serifs and feet can end well beyond a KAGE point. Locate the actual
  // visible change using two off-screen alpha masks. Only the centre of
  // the loupe depends on these masks; the specimen itself stays vector.
  function locate(volume, edit, code) {
    const xy=edit.before.split(":").slice(3+edit.point*2).map(Number);
    const cx=xy[0]+edit.shift[0]/2,cy=xy[1]+edit.shift[1]/2;
    const canvas=document.createElement("canvas");
    const size=512, scale=10;
    canvas.width=canvas.height=size;
    const ctx=canvas.getContext("2d",{willReadFrequently:true});
    if (!ctx || !window.Path2D)return [cx,cy];
    const factor=200*scale/volume.em;
    const mask=tile=>{
      ctx.resetTransform();
      ctx.clearRect(0,0,size,size);
      ctx.setTransform(factor,0,0,-factor,size/2-scale*cx,size/2-scale*cy+factor*volume.asc);
      ctx.fill(new Path2D(volume.paths[tile]));
      return ctx.getImageData(0,0,size,size).data;
    };
    const a=mask(57344),b=mask(code);
    let x=0,y=0,total=0;
    for(let i=3;i<a.length;i+=4) {
      if(a[i]===b[i])continue;
      const k=i>>2;
      const dx=(k%size+0.5-size/2)/scale,dy=(Math.floor(k/size)+0.5-size/2)/scale;
      const weight=(a[i]-b[i])**2/(1+(dx*dx+dy*dy)/169);
      total+=weight;
      x+=weight*dx;
      y+=weight*dy;
    }
    return total?[cx+x/total,cy+y/total]:[cx,cy];
  }
  let centre;
  function magnify() {
    const r=Number($("zoom").value);
    const w=200/r,h=w/1.85;
    const x=clip(centre[0]-w/2,0,200-w),y=clip(centre[1]-h/2,0,200-h);
    for(const rect of document.querySelectorAll(".loc")) {
      for (const [k,v] of Object.entries({x,y,width:w,height:h}))rect.setAttribute(k,v);
    }
    for(const k of ["zoomL","zoomR"]) $(k).setAttribute("viewBox",[x,y,w,h].join(" "));
    $("ratio").value=r+"倍";
    const compare=$("overlay").checked;
    $("zoomR").classList.toggle("compare",compare);
    $("zoomR").lastElementChild.setAttribute("visibility",compare?"visible":"hidden");
    $("legend").hidden=!compare;
  }
  function report() {
    const s=sample.assessment, ex=sample.independent, proof=sample.proof;
    const hand=$("hand").value, output=$("format").value==="otf"?"cff":"ttf";
    const prefix=hand+"/"+output;
    const all=ex.stable||[];
    const lines=all.filter(([k])=>k===hand).map(([,type])=>fixes[type]);
    $("verdict").className=sample.draft?"yes":"";
    $("verdict").textContent=sample.draft?"原資料と照合する候補":"保留 ・ "+labels[s];
    const goals=[...new Set(all.map(([k])=>k))];
    const count=meta.grids.length*2;
    const warnings=proof.regressions.map(desc=>desc.split("/"));
    const trigger=([a,b,c])=>names[a]+"の"+formats[b]+"で"+reasons[c];
    let text;
    if (s==="stable"||s==="limited") {
      const summary=goals.length===7&&!goals.includes("gothic")?"明朝の7条件":goals.map(k=>names[k]).join("・");
      text=summary+"で、同じ箇所の改善が続きました。";
      if(lines.length) text+="選択中の書体では"+[...new Set(lines)].join("と")+"が、両形式を合わせた"+count+"回の描画すべてで解消しました。";
      else text+="選択中の書体では、同じ改善を確認できません。";
    } else if(s==="sensitive") {
      text="128pxの検査では改善しましたが、出力形式や描画位置を変えると、同じ場所が直ったとは確認できませんでした。";
    } else if(s==="regression") {
      const [a,b,size,shift,type]=ex.added[0];
      text=names[a]+"の"+formats[b]+"を"+size+"pxで"+shift+"pxずらして描くと、"+(type==="junction"?"接続":"内白や点")+"に新たな警告が出ました。";
    } else if (s==="blocked") {
      text=trigger(warnings[0])+"が悪化しました。どの条件で問題が出たかは下の表で確認できます。";
    } else {
      text="最初の検査を通りましたが、書体と出力形式を替えても、対象の警告を減らせませんでした。";
    }
    $("detail").textContent=text;
    $("facts").replaceChildren();
    const risk=warnings.filter(([a,b])=>a+"/"+b===prefix);
    const status=risk.length?risk.map(t=>reasons[t[2]]).join("・")+"が悪化":
      proof.improvements.includes(prefix)?"警告が減少":proof.warnings.includes(prefix)?"元の警告が残る":"対象の警告なし";
    fact(formats[output]+" の検査",status);
    const rounded=(a,b)=>a.toFixed(5)+" → "+b.toFixed(5);
    fact("標準明朝の重なり",rounded(page.baseline.iou,sample.score.iou));
    fact("全条件の最大低下","128px　"+Math.abs(proof.worst_iou128).toFixed(5)+" ／ 24px　"+Math.abs(proof.worst_iou24).toFixed(5));
    fact("追加検査",ex.result?(lines.length?"同じ場所で再現":"再現せず、または悪化"):"対象外");
    $("matrix").replaceChildren();
    for(const [label,name] of Object.entries(names)) {
      const tr=tag("tr");
      if (label===hand) tr.className="selected";
      const button=tag("button",name);
      button.onclick=()=>choose(label);
      const th=tag("th");
      th.scope="row";
      th.append(button);
      tr.append(th);
      for (const key of ["editor","outline","ttf","cff"]) {
        const pair=label+"/"+key;
        const issues=warnings.filter(([l,m])=>l===label&&m===key).map(w=>reasons[w[2]]);
        const fixed=proof.improvements.includes(pair);
        const td=tag("td",issues.length?"悪化・"+issues.join("、"):fixed?"改善":proof.warnings.includes(pair)?"維持":"なし",issues.length?"bad":fixed?"ok":"");
        if (pair===prefix)td.classList.add("selected");
        if (key==="ttf"||key==="cff") {
          const b=tag("button",td.textContent);
          b.setAttribute("aria-label",name+" "+formats[key]+" "+td.textContent);
          b.onclick=()=>choose(label,key);
          td.replaceChildren(b);
        } else td.onclick=()=>choose(label);
        tr.append(td);
      }
      const changes=(ex.added||[]).filter(row=>row[0]===label);
      const kept=all.filter(v=>v[0]===label);
      const td=tag("td",changes.length?"新しい警告":kept.length?"同じ場所で改善":ex.result?"確認できず":"対象外",changes.length?"bad":kept.length?"ok":"");
      td.onclick=()=>choose(label);
      tr.append(td);
      $("matrix").append(tr);
    }
    const records=(ex.added||[]).map(([a,b,n,d])=>names[a]+" "+formats[b]+" "+n+"px（ずれ "+d+"）");
    $("errors").textContent=records.length?"追加の警告　"+[...new Set(records)].join("、"):"";
    $("evidence").textContent="原稿 SHA-256 "+page.original+"　修正案 "+sample.candidate;
  }
  function choose(key,fmt) {
    $("hand").value=key;
    if(fmt)$("format").value=fmt==="cff"?"otf":"ttf";
    proof();
    $("hand").scrollIntoView({block:"start"});
  }
  function proof() {
    const key=$("hand").value+"/"+$("format").value;
    current=page.fonts[key];
    centre=locate(current,sample.edit,sample.tile);
    for(const id of ["before","zoomL"])setPath($(id).firstElementChild,current.paths[57344],current);
    for(const id of ["after","zoomR"])setPath($(id).firstElementChild,current.paths[sample.tile],current);
    setPath($("zoomR").lastElementChild,current.paths[57344],current);
    $("caption").textContent=names[$("hand").value]+"　"+formats[$("format").value]+" ・ "+current.em+"単位／全角　朱枠は拡大範囲。検査用フォントの輪郭を表示。";
    magnify();
    report();
  }
  function save() {
    const name=page.figure+"-"+sample.tile;
    const payload={
      kind:"kage-trial-inspection", approved:false, source:meta.catalog,
      reference:meta.reference, report:meta.report, checks:meta.checks,
      grids:meta.grids, freetype:meta.freetype, phase:meta.phase,
      status_before:page.status, name:page.name, figure:page.figure,
      original:page.original, baseline:page.baseline, expanded:page.expanded,
      publications:meta.origins?.docs, location:page.origin,
      volumes:page.proof_files, selected:sample
    };
    const url=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)+"\n"],{type:"application/json"}));
    const a=tag("a");a.href=url;a.download=name+".json";
    a.click();setTimeout(()=>URL.revokeObjectURL(url),1500);
  }
  overview();
  $("figure").onchange=e=>go(e.target.value,firstOf(e.target.value));
  $("choice").onchange=e=>go(page.figure,Number(e.target.value));
  $("hand").onchange=$("format").onchange=proof;
  $("zoom").oninput=$("overlay").onchange=magnify;
  $("save").onclick=save;
  window.addEventListener("hashchange",()=>route().catch(fail));
  route().catch(fail);
})();
