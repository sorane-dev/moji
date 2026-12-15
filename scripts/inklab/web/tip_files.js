"use strict";
const recordData=obj=>JSON.stringify(obj,null,2)+"\n";
function saveDialog(){
  const selection=safeGlyphs(state.c+state.line);
  modal("試作を保存",'<p id="saveWhat"></p><p>選んだ字と試し刷りの漢字をまとめます。OpenTypeフォント、SVG（KAGE原稿は画ごと、輪郭原稿は一つの複合パス）、編集記録、出典をZIPに収めます。</p><p class="fine" id="saveFiles" hidden></p><div class="row tools"><button class="solid" id="zip">一式を保存</button><button id="svgOnly">今の一字をSVGに</button><button id="jsonOnly">編集記録のみ</button></div><p id="exportStatus" role="status" class="fine"></p><p class="fine">フォントは試作です。縦組み、ヒンティング、画の重なりは未調整です。内蔵素材だけで作ったフォントには同梱のSIL Open Font Licenseを適用します。お手元の原稿や手本の利用条件は別途ご確認ください。</p>');
  $("saveWhat").textContent=hand().name+"　"+generationName()+"　"+selection.length+"字　"+selection.map(c=>personal.has(c)?codeLabel(c):c).join(" ");
  const adjusted=selection.filter(c=>appliedTo(hand(),c));
  if(adjusted.length)$("saveWhat").textContent+="　／　太さ調整 "+adjusted.join("");
  if(personal.size){
    $("saveFiles").hidden=false;
    $("saveFiles").textContent="編集記録には、この手本の全編集と、登録した原稿"+personal.size+"字をすべて含めます。輪郭原稿には元の字の形も含まれます。共有前に内容を確認してください。";
  }
  function keys(){
    const current={};
    for(const [key,edit] of Object.entries(state.edit)){
      if(key.startsWith(state.key+"/"))current[key.slice(state.key.length+1)]=edit;
    }
    const file={schema:"moji-nibs-edit-2",model:chosenModel(),aim:tipsData.aim,protect:state.protect,finish:tipsData.finish,engine:tipsData.preset["kage.jsonl"],
      style:state.key,letter:state.c,line:state.line,edit:current,smooth:state.soft,zoom:parseInt($("size").value)};
    if(tipsData.extra)file.extra=tipsData.extra.atlas;
    const outlines=outlineFiles();
    if(outlines.length){
      const {sha,cut}=tipsData.finder;
      file.schema="moji-nibs-edit-3";
      file.ink={wasm:tipsData.reader.engine,parser:tipsData.reader.parser,finder:sha,cut,files:outlines};
    }
    if(ownFiles().length){
      file.kage={wasm:tipsData.port.engine,parser:tipsData.port.parser,files:ownFiles()};
    }
    saveWeights(file);
    if(state.key==="local")file.reference=localReference;
    const data=outlines.length||file.reference?.sample?.craft?JSON.stringify(file)+"\n":recordData(file);
    if(new Blob([data]).size>3000000)throw Error("編集記録が大きすぎます。原稿か編集数を減らしてください。");
    return data;
  }
  $("jsonOnly").onclick=()=>{
    try{download(new Blob([keys()],{type:"application/json"}),"nibs.json")}
    catch(e){$("exportStatus").textContent=e.message}
  };
  $("svgOnly").onclick=()=>download(new Blob([editSvg(design.shapes,design.parts)],{type:"image/svg+xml"}),state.c+".svg");
  $("zip").onclick=async()=>{
    const msg=$("exportStatus");$("zip").disabled=true;
    try{
      msg.textContent="フォントと出典をまとめています…";
      const sources=await jsonPack(tipsData.notices);
      const rows=[],group={};
      for(const c of selection){
        const plan=renderPlan(c);
        rows.push(fontRow(c,plan.shapes));
        group["svg/"+c+".svg"]=editSvg(plan.shapes,plan.parts);
      }
      const proof={dynamic:true,info:{private:ownsMaterial(selection),values:selection,style:hand().sans?"gothic":"mincho",credit:tipsData.credit},template:tipsData.template};
      const {bytes,ps}=formFont(proof,rows);
      group[ps+".otf"]=bytes;group["nibs.json"]=keys();
      for(const c of selection){
        if(personal.has(c)&&!printedSource(c))group["kage/"+codeLabel(c)+".txt"]=personal.get(c).text;
      }
      group["README.txt"]="moji  筆端の実験室\n\n手本　"+hand().name+"\n収録　"+selection.join("")+"\n"+
        "試し刷り　"+state.line+"\n\n同じ版の実験室で nibs.json を読み込むと編集を再開できます。\n"+
        "試作です。フォントの座標は全角1,000の整数に丸めています。\nSVGは小数の座標を保っています。\n"+
        (adjusted.length?"太さを調整　"+adjusted.map(c=>c+" "+appliedTo(hand(),c)+"%"+(hasCraft(hand(),c)?"（手本で仕上げ）":hasEdge(hand(),c)?"（筆端再調整）":"")).join("、")+"\n枠に収めるため、字全体の位置・大きさを調整する場合があります。\n線のモデル　"+tipsData.pressure.sha+"\n":"")+
        (adjusted.some(c=>hasEdge(hand(),c))?"筆端の再調整　"+tipsData.edge.sha+"\n":"")+
        (personal.size?"編集記録には登録した原稿（骨格・元の輪郭）を含みます。各原稿の利用条件をご確認ください。\n":"")+
        (adjusted.some(c=>hasCraft(hand(),c))?"細部の仕上げ　"+tipsData.craft.sha+"\n":"")+
        (state.key==="local"?"持ち込んだ手本を含みます。再配布の前に利用条件を確認してください。\n":"")+
        (outlineFiles().length?"輪郭から作字　"+outlineFiles().map(([c])=>codeLabel(c)+" "+personal.get(c).id).join("、")+"\n判定器　"+tipsData.finder.sha+"\n":"")+
        "\n方式　"+generationName()+"\n生成器　"+chosenModel()+"\n曲線　"+tipsData.finish+"\nKAGE　"+tipsData.preset.revision+"\n";
      for(const [path,v] of Object.entries(sources))group["notices/"+path]=v;
      download(formZip(group),ps+".zip");msg.textContent="保存用のファイルを作りました。";
    }catch(e){msg.textContent=e.message}
    finally{if($("zip"))$("zip").disabled=false}
  };
}
let localReference=null;
async function openProject(doc){
  const isSample=doc?.schema==="moji-tip-reference-1";
  const finished=doc?.schema==="moji-nibs-edit-6";
  const detailed=finished||doc?.schema==="moji-nibs-edit-5";
  const weighted=detailed||doc?.schema==="moji-nibs-edit-4";
  const paper=doc?.schema==="moji-nibs-edit-3"||(weighted&&!!doc.ink);
  const modern=weighted||paper||doc?.schema==="moji-nibs-edit-2";
  const isProject=modern||doc?.schema==="moji-nibs-edit-1";
  if(modern&&(doc.aim!==tipsData.aim||typeof doc.protect!=="boolean"))throw Error("位置調整のモデルか設定が違います。");
  if(!isSample&&!isProject)throw Error("手本か編集記録のJSONを選んでください。");
  const practice=!!(modern&&tipsData.practice&&doc.model===tipsData.practice.sha);
  const transfer=practice||!!(modern&&tipsData.transfer&&doc.model===tipsData.transfer.sha);
  if(isProject&&((!transfer&&doc.model!==tipsData.weights)||doc.finish!==tipsData.finish||doc.engine!==tipsData.preset["kage.jsonl"]))throw Error("生成器または骨格の版が違います。");
  if(practice)await ensurePractice();else if(transfer)await ensureTransfer();
  if(isProject&&doc.extra&&doc.extra!==tipsData.extra?.atlas)throw Error("追加の収録文字の版が違います。");
  const sample=isSample?doc:doc.style==="local"?doc.reference:null;
  if(sample&&(sample.schema!=="moji-tip-reference-1"||sample.basis!==tipsData.basis))throw Error("手本の版が違います。");
  const key=isSample?"local":doc.style;
  if(!sample&&(key==="local"||!await galleryHand(key)))throw Error("手本が見つかりません。");
  let files=isSample?personal:new Map();
  if(modern&&doc.kage){
    if(!tipsData.port||doc.kage.wasm!==tipsData.port.engine||doc.kage.parser!==tipsData.port.parser)
      throw Error("持ち込んだ骨格の描画エンジンが異なります。");
    files=await loadSources(doc.kage.files);
  }
  if(paper){
    const d=doc.ink,s=tipsData.finder;
    if(!d||!s||d.wasm!==tipsData.reader.engine||!([tipsData.reader.parser,tipsData.reader.preview,tipsData.reader.weighted,tipsData.reader.previous].filter(Boolean).includes(d.parser))||s.sha!==d.finder||
       JSON.stringify(s.cut)!==JSON.stringify(d.cut)||!Array.isArray(d.files))throw Error("輪郭を読み取る処理の版が違います。");
    const material=await loadPrinted(null,[],0,d.files);
    for(const [id,item] of material.files){
      if(files.has(id))throw Error("同じ文字が二度登録されています。");
      files.set(id,item);
    }
    validateCollection(files);
  }
  const c=isSample?state.c:doc.letter;
  const line=isSample?state.line:doc.line;
  if(!hasGlyph(c,files)||typeof line!=="string"||!line.trim()||Array.from(line).length>64||
    Array.from(line).some(v=>!/^[ 　]$/.test(v)&&!hasGlyph(v,files)))throw Error("この版の収録外の字が含まれています。");
  const edits={};
  const sans=sample?.sample?.sans??pen.hands.get(key)?.sans;
  const data=isSample?{}:doc.edit;
  if(typeof data!=="object"||!data||Array.isArray(data)||Object.keys(data).length>512)throw Error("編集数を確認してください。");
  for(const [ch,items] of Object.entries(data)){
    if(!hasGlyph(ch,files)||typeof items!=="object"||!items)throw Error("文字の記録が壊れています。");
    const props={};
    for(const [i,item] of Object.entries(items)){
      if(!/^(0|[1-9][0-9]?)$/.test(i)||!item||typeof item.off!=="boolean"||
         !Number.isInteger(item.seed??0)||(item.seed??0)<0||(item.seed??0)>4294967295)throw Error("筆端の記録が壊れています。");
      props[i]={off:item.off,seed:item.seed??0};
      if(item.shift!==undefined){
        if(!modern||!tipsData.aim||!Array.isArray(item.shift)||item.shift.length!==2||
           !item.shift.every(v=>Number.isInteger(v)&&Math.abs(v)<=48))throw Error("先端の位置を確認してください。");
        props[i].shift=item.shift;
      }
    }
    edits[key+"/"+ch]=props;
  }
  await needForEdits(c+line+Object.keys(data).join(""),files);
  for(const ch of Object.keys(data)){
    if(!editingRaw(ch,sans,files)||Object.keys(data[ch]).some(i=>Number(i)>=editingRaw(ch,sans,files)[1].length))throw Error("筆端の数が合いません。");
  }
  let target=pen.hands.get(key),reference;
  if(sample){
    if(!sample.sample)throw Error("手本の値を確認してください。");
    const {rows,joins,sans,name,sheet,mass,turns}=sample.sample;
    const craft=verifyCraft(sample.sample.craft);
    if(craft&&(!mass||!sheet||!turns))throw Error("仕上げには太さと試し書きが必要です。");
    verifyMass(mass);
    if(sheet!==undefined&&(typeof sheet!=="string"||!sheet))throw Error("試し書きの値を確認してください。");
    const temp=Object.create(pen);temp.hands=new Map();
    target=await temp.add({id:"local",name,sans,rows,joins,sheet,mass,turns,craft});
    reference={schema:sample.schema,basis:sample.basis,sample:{rows,joins,sans,name,sheet,mass,turns,craft}};
  }
  const adjusted=weighted?await restorePress(doc.press,target,files,detailed,finished):{};
  if(reference){
    pen.hands.set("local",target);
    localReference=reference;
    $("style").querySelector('option[value="local"]')?.remove();
    $("style").append(new Option("持込　"+target.name,"local"));
    cache.clear();defaults.clear();
  }
  historyPast.length=historyNext.length=0;
  const old=personal;
  if(!isSample){personal=files;cache.clear();defaults.clear()}
  const keep=Object.fromEntries(Object.entries(state.edit).filter(([id])=>
    !id.startsWith(key+"/")&&hasGlyph(id.split("/").at(-1))&&(isSample||(!old.has(id.split("/").at(-1))&&!personal.has(id.split("/").at(-1))))));
  const keptWidths=Object.fromEntries(Object.entries(state.weighted||{}).filter(([id])=>
    !id.startsWith(key+"/")&&(isSample||(!old.has(id.split("/").at(-1))&&!personal.has(id.split("/").at(-1))))));
  state={c,key,line,weighted:{...keptWidths,...adjusted},practice:isSample?state.practice:practice,transfer:isSample?state.transfer:transfer,edit:{...keep,...edits},soft:isSample||doc.smooth===true,protect:isSample?state.protect:modern&&doc.protect};
  session=null;edgeSession=null;selected=0;
  if(isProject&&Number.isInteger(doc.zoom))$("size").value=clamp(doc.zoom,16,96);
  notice();sync();
}
function readDialog(){
  modal("フォント・編集を開く",'<h3>編集記録・手本のJSONを開く</h3><p class="fine">編集記録を開くと、その手本の編集と登録した原稿一覧が置き換わります。必要な作業は先に保存してください。</p><input type="file" id="sourceFile" accept=".json,application/json" aria-label="手本または編集記録のJSON"><p class="fine" role="status" id="readStatus"></p><div id="faceGuide"></div><details class="panel"><summary>Pythonで手本を用意する</summary><p>研究用コードの環境で、手本16字を含むフォントから次のようにJSONを書き出します。ゴシックは末尾に <code>--gothic</code> を追加します。</p><code>python scripts/inklab/tip_reference.py my.ttf my.json</code><p class="fine">フォントファイルはアップロードしません。この手本を使って保存した編集記録には、手本の特徴が含まれます。</p></details>');
  setupSpecimen();
  $("sourceFile").onchange=async()=>{
    const f=$("sourceFile").files[0];
    if(!f)return;
    const msg=$("readStatus");
    try{
      if(f.size>3000000)throw Error("ファイルが大きすぎます。");
      await openProject(JSON.parse(await f.text()));
      $("popup").close();
    }catch(e){msg.textContent="読み込めません。 "+e.message}
  };
}
async function showSources(){
  modal("出典とライセンス",'<p>moji の明朝 v6 とゴシック v4 で描いた GlyphWiki の画を使用しています。学習用の画種と位置の手がかりには KanjiVG を使用しました。手本に含めたフォントと学習で使った書体の利用条件を以下から読めます。</p><p class="fine">このブラウザ内で計算します。追加の漢字データはこのサイトの固定ファイルから読みます。作字や比較回答の送信機能はありません。</p><div id="notices"></div>');
  const source=await jsonPack(tipsData.notices);
  const holder=$("notices");if(!holder)return;
  for(const [label,body] of Object.entries(source)){
    const d=document.createElement("details"),summary=document.createElement("summary"),pre=document.createElement("pre");
    summary.textContent=label;pre.textContent=body;d.append(summary,pre);holder.append(d);
  }
}
