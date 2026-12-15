"use strict";
// The selected letters are measured inside a worker. A hand carries
// examples and statistics only. Network weights always come from the app.
let craftRequest=null;
function craftPacket(){
  if(!tipsData.craft)throw Error("この版には仕上げのモデルがありません。");
  if(!craftRequest)craftRequest=tipPacket(tipsData.craft).then(t=>{
    if(t.version!==1||t.pressure!==tipsData.pressure.sha||t.edge!==tipsData.edge.sha||
       t.reader!==tipsData.reader.engine||t.parser!==tipsData.craft.parser||
       t.frame.letters!==tipsData.craft.letters)throw Error("仕上げと手本の版が違います。");
    return t;
  }).catch(e=>{craftRequest=null;throw e});
  return craftRequest;
}
function verifyCraft(archive){
  if(archive===undefined)return;
  const bad=()=>{throw Error("仕上げの手本の版か数値を確認してください。")};
  function check(a,keys){
    if(!a||typeof a!=="object"||Array.isArray(a)||Object.keys(a).length!==keys.length||
      !keys.every(k=>Object.hasOwn(a,k)))bad();
  }
  let budget=92000;
  function list(a,lo,hi=lo){
    if(!Array.isArray(a)||a.length<lo||a.length>hi)bad();
    return a;
  }
  function vector(a,n){
    budget-=n;
    if(budget<0||!list(a,n).every(v=>Number.isFinite(v)&&Math.abs(v)<4096))bad();
  }
  function rows(a,n,lo=1,hi=192){
    for(const row of list(a,lo,hi))vector(row,n);
  }
  check(archive,["model","parser","sheet"]);
  if(!tipsData.craft||archive.model!==tipsData.craft.sha||archive.parser!==tipsData.craft.parser)bad();
  const s=archive.sheet;
  check(s,["panels","fold","doors","beads","serifs","risers","quills"]);
  for(const [i,p]of list(s.panels,4).entries()){
    if(p===null)continue;
    check(p,["marks","values"]);
    vector(p.marks,7);
    if(!p.marks.every((v,j)=>j<4?v===+(j===i):[0,1,-1].includes(v)))bad();
    rows(p.values,78,5);
    if(p.values.some(v=>v[0]<=0||v[1]<=0))bad();
  }
  for(const f of list(s.fold,2)){
    if(f===null)continue;
    check(f,["role","bunch"]);
    if(![0,1,2,3].includes(f.role))bad();
    for(const r of list(f.bunch,2,144)){
      check(r,["pose","draw"]);vector(r.pose,5);vector(r.draw,f.role*36);
      if(r.pose[0]<=0||r.pose[1]<=0)bad();
    }
  }
  if(s.doors!==null){
    const a=s.doors;
    check(a,a.style?["shapes","style","profile"]:["profile"]);
    rows(a.profile,13,0);
    if(a.profile.some(r=>r[0]<=0||r[1]<=0))bad();
    if(a.style){vector(a.style,12);rows(a.shapes,9,2,2)}
  }
  if(s.beads!==null){
    check(s.beads,["k","match"]);
    if(![0,1].includes(s.beads.k))bad();
    rows(s.beads.match,99,4);
  }
  if(s.serifs!==null){
    const a=s.serifs;
    check(a,a.flat?["flat"]:["flat","list"]);
    if(typeof a.flat!=="boolean")bad();
    if(!a.flat)rows(a.list,86,6);
  }
  if(s.risers!==null){
    check(s.risers,["style","list"]);
    if(![".","--","---","+--"].includes(s.risers.style))bad();
    rows(s.risers.list,153,5);
  }
  if(list(s.quills,4)[0]!==null)bad();
  for(const q of s.quills){
    if(q===null)continue;
    check(q,["n","list"]);
    if(![2,3].includes(q.n))bad();
    rows(q.list,123,6);
  }
  return archive;
}
async function readCraft(source,index,skip=[]){
  if(!source||source.size>96*1024**2)throw Error("96 MiB以内のフォントを選んでください。");
  const [input,module,file]=await Promise.all([craftPacket(),unpress(tipsData.reader.wasm),source.arrayBuffer()]);
  const {sheet}=await runPressWorker(tipsData.craft,{module,file,index,card:input.frame,skip},20000,[module,file]);
  return verifyCraft({model:tipsData.craft.sha,parser:tipsData.craft.parser,sheet});
}
async function craftBrush(h){
  const input=await craftPacket();
  const sheet=h.id==="local"?verifyCraft(h.craft)?.sheet:input.banks[h.id];
  if(!sheet)throw Error("「細部の手本もとる」を有効にしてフォントを開き直してください。");
  return {...input.model,...sheet};
}

// Only describe changes that the contact solver actually retained.
function craftSummary(s){
  const count=[["入り・止め",s.entries.length],["折れ",s.folds.length],["囲み",s.boxes.length],
    ["点",s.drops.filter(t=>t[1]>0).length],["曲がってはねる画",s.risers.length]];
  const changes=count.filter(t=>t[1]).map(([name,n])=>name+" "+n+"か所");
  return changes.length?changes.join("、")+"を調整。":"";
}
function craftPlate(c,h,old,now){
  const base=contours(editingRaw(c,h.sans)).map(p=>joined(p.main,p.end));
  const render=r=>setPrintFrame(pressDefault(r.tool,h,r.row));
  const previous=render(old),fresh=render(now);
  const first=placedPaths(previous,()=>true),last=placedPaths(fresh,()=>true);
  return {c,h,base,previous,fresh,first,last,stats:now.stats};
}
function craftAreas(item){
  const {h,previous,fresh,stats}=item;
  const areas=[];
  function crop(x,y,size){
    const d=clamp(size,296,590);
    return [x-d*.5,y-d*.5,d,d].map(rounded).join(" ");
  }
  for(const [slot,t]of fresh.cuts.entries()){
    const a=previous.cuts[slot];
    const [x,y,w,v]=bounds([inFrame(fresh,t.ok?t.alt:t.end),inFrame(previous,a.ok?a.alt:a.end)]);
    const mode=t.kind===0&&h.sans?"横画の端":KINDS[t.kind];
    const label=mode+" "+(t.stroke+1);
    const method=!t.ok?"接触を保つため、ここは引き直した画の先端を残しました。":
      t.reason==="serif"?"同じ書体の横画を手がかりに、鱗の高さと根元の長さ、頂点までの曲線を決めました。":
      t.reason==="return"?"縦画を直線に保ちながら、手本の三つの角から左に返すはねを描きました。":
      t.kind===1||t.kind===2?"切り口の幅と先端の傾きを見ながら、払いの輪郭を描きました。":
      t.kind===3?"はねの切り口に合わせて角と曲線をつなぎました。":
      "横画の切り口に合わせて端の形を決めました。";
    areas.push({label,stroke:t.stroke,box:crop(x+w/2,y+v/2,Math.max(w,v)+124),method});
  }
  const paths=i=>item.last.filter((_,j)=>fresh.parts[j].stroke===i);
  for(const [i]of stats.risers){
    const [x,y,w,v]=bounds(paths(i));
    areas.unshift({label:"上はね "+(i+1),stroke:i,box:crop(x+w*.81,y+v*.76,Math.max(w*.79,v*.9)),
      method:"曲がりから底を通って上に抜ける一画を、内側と外側の曲線に分けて組み立てました。"});
  }
  for(const [i,k]of stats.drops){
    if(!k)continue;
    const [x,y,w,v]=bounds(paths(i));
    areas.push({label:"点 "+(i+1),stroke:i,box:crop(x+w*.5,y+v*.5,Math.max(w,v)+136),
      method:"点の向きと隣の画までの距離から、打ち込みと下端の丸みを一緒に決めました。"});
  }
  for(const [i,k,x,y,d,w]of stats.entries){
    const [u,v]=[[-1,0],[0,-1],[0,1],[Math.SQRT1_2,-Math.SQRT1_2]][k];
    const [s,a,b]=fresh.placement;
    areas.push({label:(k===2?"止め ":"入り ")+(i+1),stroke:i,box:crop((x+u*d*.5)*s+a,(y+v*d*.5)*s+b,Math.max(w,d)+159),
      method:"手本の中から太さと向きに合う例を選び、角を残しながら画につないでいます。"});
  }
  return areas;
}
function craftStyle(menu){
  const choices=[...$("style").options].map(o=>[o.value,o.textContent]);
  for(const [key,label]of [["BIZUDMincho-Bold","BIZ UD明朝 太字"],["BIZUDGothic-Bold","BIZ UDゴシック 太字"],["SawarabiMincho-Regular","さわらび明朝"]]){
    if(!choices.some(q=>q[0]===key))choices.push([key,label]);
  }
  for(const [key,label]of choices){
    const o=new Option(label,key);
    if(key==="local"&&!pen.hands.get(key)?.craft){o.disabled=true;o.textContent+="（細部の手本なし）"}
    menu.add(o);
  }
}
function craftDialog(demo=false){
  modal("手本で仕上げる",`<section id="craftPane">
    <form id="craftForm">
      <label>手本<select id="craftStyle"></select></label>
      <label>試す漢字<input id="craftText" type="text" maxlength="128" autocomplete="off" spellcheck="false"></label>
      <button type="submit" class="solid" id="craftRun">描く</button>
    </form>
    <div id="craftThemes" class="row">
      <button data-set="木林森寺鱗">鱗と払い</button><button data-set="水永小月泳氷">縦のはね</button>
      <button data-set="心思花息悲">上はねと点</button><button data-set="回日朝聱艗">囲みと空き</button>
      <button id="craftCurrent" class="textbutton">編集中の字</button><button id="craftLine" class="textbutton">試し刷りの行</button>
    </div>
    <p class="fine" id="craftStatus" role="status"></p>
    <div id="craftView" hidden>
      <div class="row" id="craftNav" role="group" aria-label="拡大する字"></div>
      <div class="craftShelf" id="craftShelf"></div>
      <div class="row" id="craftAreaBar">
        <div id="craftAreas" role="group" aria-label="同じ場所を拡大"></div>
        <label><input type="checkbox" id="craftDiff"> 前版との差分</label>
      </div>
      <p id="craftExplain"></p>
      <div class="row" id="craftSizes">
        <span>組み見本</span>
        <label><input type="radio" name="gSize" value="16">16 px</label>
        <label><input type="radio" name="gSize" value="28" checked>28 px</label>
        <label><input type="radio" name="gSize" value="48">48 px</label>
      </div>
      <div id="craftLines"></div>
      <div id="craftApply" class="row">
        <button id="craftOne">この一字を採用</button>
        <button id="craftAll" class="solid">この行を採用</button>
        <button id="craftRevert" class="textbutton">この行を元の太さに</button>
      </div>
      <p class="fine" id="craftNote"></p>
    </div>
    <details><summary>何を学び、どこを描き直すか</summary>
      <p>同じKAGE原稿を使い、前版は太さと筆端を別々に調整します。新案は平行な線の間隔や白い部分を見ながら、点・折れ・鱗・払い・はねも手本に合わせます。結果は字ごとに異なります。</p>
      <p>手本は最大64字。筆端に32字、点に追加16字、上向きにはねる画にはさらに16字を使います。手本が足りない部分や画の接触が変わる部分には、前の描き方や原稿を残します。拡大ボタンの番号は原稿の画番号です。</p>
      <p>1〜64字の漢字と持ち込んだKAGE原稿に対応。手元のフォントは「フォント・編集を開く」から細部の手本を取れます。計算はこの端末内で行います。</p>
      <p>採用後も一つ戻せます。既存の編集内容は残ります。表示した字の形は「試作を保存」からSVG・試作フォントとして書き出せます。</p>
    </details>
  </section>`);
  const menu=$("craftStyle"),input=$("craftText"),status=$("craftStatus"),view=$("craftView");
  const shelf=$("craftShelf"),nav=$("craftNav"),options=$("craftAreas"),diff=$("craftDiff");
  const run=$("craftRun"),panel=$("craftPane"),shelfLabels=["KAGE","前版","新しい仕上げ","比較用の活字"];
  let ticket=0,items=[],target,focus=0,line="",areas=[],zoom=-1,masters={};
  const alive=t=>ticket===t&&panel.isConnected&&$("popup").open;
  const reference=c=>!personal.has(c)&&masters[c]?masters[c].map(openArc):null;
  const paths=r=>[r.base,r.first,r.last,reference(r.c)];
  function printLine(){
    const size=panel.querySelector('[name="gSize"]:checked').value;
    const rows=items.map(paths);
    $("craftLines").replaceChildren();
    for(let i=0;i<4;i++){
      if(rows.some(r=>!r[i]))continue;
      const cell=document.createElement("div"),name=document.createElement("span"),sample=document.createElement("div");
      name.textContent=shelfLabels[i];sample.style.fontSize=size+"px";
      sample.innerHTML=Array.from(line,ch=>{
        if(ch===" "||ch==="　")return "<span></span>";
        const idx=items.findIndex(t=>t.c===ch);
        return svgBox(inkPath(rows[idx][i]));
      }).join("");
      cell.append(name,sample);$("craftLines").append(cell);
    }
  }
  function paint(){
    if(!items.length)return;
    const r=items[focus],area=areas[zoom],box=area?.box||"0 0 1000 1000";
    const [x,y,w,v]=box.split(" ").map(Number);
    shelf.replaceChildren();
    for(const [i,shape]of paths(r).entries()){
      if(!shape)continue;
      const cell=document.createElement("figure"),name=document.createElement("figcaption");
      name.textContent=shelfLabels[i];
      const ink=i===2&&diff.checked?difference(r.first,r.last,"craftChange",[x-2,y-2,w+4,v+4]):inkPath(shape);
      cell.innerHTML=svgBox(ink,box);
      cell.prepend(name);shelf.append(cell);
    }
    const count=r.fresh.cuts.filter(c=>c.ok).length;
    const notes=craftSummary(r.stats)+(count?"切り分けた筆端 "+count+" / "+r.fresh.cuts.length+"か所を描き直しました。":"");
    const explain=area?area.method:notes||"この字の太さと位置を調整しました。";
    $("craftExplain").textContent=explain+frameCaption(r.fresh)+
      (diff.checked?"　朱は前版から足した墨、青は削った墨です。":"");
    const ref=reference(r.c)?"比較用の活字は、仕上げの後で表示しています。":
      "この字・手本に対応する比較用の活字はありません。";
    const slot=Array.from(tipsData.craft.letters).indexOf(r.c);
    const seen=slot<0?"":slot<32?"この字は筆端の手本にも含まれます。":
      slot<48?"この字は点とはねの手本にも含まれます。":"この字は上はねの手本にも含まれます。";
    $("craftNote").textContent=ref+seen+" 比較は各方式の標準案です。採用後に既存の編集を反映します。";
    press([...nav.children],el=>el===nav.children[focus]);
    press([...options.children],el=>Number(el.value)===zoom);
  }
  function show(i){
    focus=i;areas=craftAreas(items[i]);zoom=-1;
    options.replaceChildren();
    for(let j=-1;j<areas.length;j++){
      const b=document.createElement("button");
      b.textContent=j<0?"全体":areas[j].label;
      b.value=String(j);b.onclick=()=>{zoom=j;paint()};
      options.append(b);
    }
    paint();
  }
  function invalidate(){
    ++ticket;view.hidden=true;status.textContent="";run.disabled=false;
  }
  async function generate(){
    invalidate();
    const token=ticket,style=menu.value;
    line=input.value.trim();
    const chars=Array.from(new Set(Array.from(line).filter(c=>!/^[ 　]$/.test(c))));
    run.disabled=true;
    status.textContent="画の太さと間隔を求めています…";
    try{
      if(!chars.length||Array.from(line).length>64)throw Error("漢字を1〜64字で入力してください。");
      const missing=chars.filter(c=>!hasGlyph(c));
      if(missing.length)throw Error("収録外の字です。 "+missing.join(" "));
      if(!await galleryHand(style))throw Error("手本が見つかりません。");
      if(!alive(token))return;
      const h=pen.hands.get(style),old=await preparePress(h,chars,100,personal,true);
      if(!alive(token))return;
      status.textContent="手本の角と曲線を使って仕上げています…";
      const now=await preparePress(h,chars,100,personal,"craft");
      if(!alive(token))return;
      target=h;
      items=chars.map((c,j)=>craftPlate(c,h,old[j],now[j]));
      masters={};
      nav.replaceChildren();
      for(const [j,r]of items.entries()){
        const button=document.createElement("button");
        button.textContent=r.c;button.onclick=()=>show(j);
        nav.append(button);
      }
      status.textContent=h.name+"　"+items.length+"字　／　字と画を選ぶと同じ倍率で拡大します。";
      show(0);printLine();view.hidden=false;
      try{
        const book=await printedProofs(h);
        if(alive(token)){masters=book;paint();printLine()}
      }catch{
        if(alive(token))status.textContent="作字しました。比較用の活字を開けませんでした。";
      }
    }catch(e){if(alive(token))status.textContent=e.message}
    finally{if(alive(token))run.disabled=false}
  }
  function adopt(all,reset=false){
    if(view.hidden||!items.length)return;
    const draft={...state.weighted};
    for(const item of all?items:[items[focus]]){
      const key=pressureId(target,item.c);
      if(reset)delete draft[key];else draft[key]=pressSetting(100,"craft");
    }
    if(Object.keys(draft).filter(k=>k.startsWith(target.id+"/")).length>64){
      status.textContent="同じ手本で調整できるのは64字までです。ほかの字を元の太さに戻してください。";
      return;
    }
    code++;remember();state.key=target.id;state.weighted=draft;
    if(!reset){state.practice=true;state.transfer=true;state.protect=true;state.soft=true}
    state.c=items[focus].c;
    if(all)state.line=line;
    selected=0;notice();sync();$("popup").close();
    $("editor").scrollIntoView({block:"start"});
  }
  craftStyle(menu);
  menu.value=demo?"BIZUDMincho-Bold":state.key;
  if(menu.selectedOptions[0]?.disabled)menu.value="BIZUDMincho-Bold";
  input.value=demo?"木林森水永心思花":state.c;
  $("craftForm").onsubmit=e=>{e.preventDefault();generate()};
  input.oninput=invalidate;menu.onchange=generate;diff.onchange=paint;
  for(const b of panel.querySelectorAll("[data-set]"))b.onclick=()=>{input.value=b.dataset.set;generate()};
  $("craftLine").onclick=()=>{input.value=state.line;generate()};
  $("craftCurrent").onclick=()=>{input.value=state.c;generate()};
  $("craftSizes").onchange=printLine;
  $("craftOne").onclick=()=>adopt(false);$("craftAll").onclick=()=>adopt(true);
  $("craftRevert").onclick=()=>adopt(true,true);
  generate();
}
function connectCraft(){
  $("craftDemo").hidden=false;
  $("craftDemo").onclick=()=>craftDialog();
  $("craftBlind").hidden=$("craftBlindInfo").hidden=false;
  $("craftBlind").onclick=()=>craftTest();
  function visit(){
    if(location.hash==="#craft")craftDialog(true);
    if(location.hash==="#words-test")craftTest();
  }
  window.addEventListener("hashchange",visit);visit();
}
