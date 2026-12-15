"use strict";
const recordData=obj=>JSON.stringify(obj,null,2)+"\n";
function saveDialog(){
  const selection=safeGlyphs(state.c+state.line);
  modal("試作を保存",'<p id="saveWhat"></p><p>選んだ字と試し刷りの漢字をまとめます。OpenTypeフォント、画ごとに編集できるSVG、編集記録、出典をZIPに収めます。</p><div class="row tools"><button class="solid" id="zip">一式を保存</button><button id="svgOnly">今の一字をSVGに</button><button id="jsonOnly">編集記録のみ</button></div><p id="exportStatus" role="status" class="fine"></p><p class="fine">フォントは試作です。縦組み、ヒンティング、画の重なりは未調整です。内蔵手本からのフォントには同梱のSIL Open Font Licenseを適用します。ご自分の手本の利用条件は別途ご確認ください。</p>');
  $("saveWhat").textContent=hand().name+"　"+selection.length+"字　"+selection.join("");
  function keys(){
    const current={};
    for(const [key,edit] of Object.entries(state.edit)){
      if(key.startsWith(state.key+"/"))current[key.slice(state.key.length+1)]=edit;
    }
    const file={schema:"moji-nibs-edit-1",model:tipsData.weights,finish:tipsData.finish,engine:tipsData.preset["kage.jsonl"],
      style:state.key,letter:state.c,line:state.line,edit:current,smooth:state.soft,zoom:parseInt($("size").value)};
    if(state.key==="local")file.reference=localReference;
    return recordData(file);
  }
  $("jsonOnly").onclick=()=>download(new Blob([keys()],{type:"application/json"}),"nibs.json");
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
      const proof={dynamic:true,info:{values:selection,style:hand().sans?"gothic":"mincho",credit:tipsData.credit},template:tipsData.template};
      const {bytes,ps}=formFont(proof,rows);
      group[ps+".otf"]=bytes;group["nibs.json"]=keys();
      group["README.txt"]="moji  筆端の実験室\n\n手本　"+hand().name+"\n収録　"+selection.join("")+"\n"+
        "試し刷り　"+state.line+"\n\n同じ版の実験室で nibs.json を読み込むと編集を再開できます。\n"+
        "試作です。フォントの座標は全角1,000の整数に丸めています。\nSVGは小数の座標を保っています。\n"+
        (state.key==="local"?"持ち込んだ手本を含みます。再配布の前に利用条件を確認してください。\n":"")+
        "\n生成器　"+tipsData.weights+"\n曲線　"+tipsData.finish+"\nKAGE　"+tipsData.preset.revision+"\n";
      for(const [path,v] of Object.entries(sources))group["notices/"+path]=v;
      download(formZip(group),ps+".zip");msg.textContent="保存用のファイルを作りました。";
    }catch(e){msg.textContent=e.message}
    finally{if($("zip"))$("zip").disabled=false}
  };
}
let localReference=null;
async function openProject(doc){
  const isSample=doc?.schema==="moji-tip-reference-1";
  const isProject=doc?.schema==="moji-nibs-edit-1";
  if(!isSample&&!isProject)throw Error("手本か編集記録のJSONを選んでください。");
  if(isProject&&(doc.model!==tipsData.weights||doc.finish!==tipsData.finish||doc.engine!==tipsData.preset["kage.jsonl"]))throw Error("生成器または骨格の版が違います。");
  const sample=isSample?doc:doc.style==="local"?doc.reference:null;
  if(sample&&(sample.schema!=="moji-tip-reference-1"||sample.basis!==tipsData.basis))throw Error("手本の版が違います。");
  const key=isSample?"local":doc.style;
  if(!sample&&!pen.hands.has(key))throw Error("手本が見つかりません。");
  const c=isSample?state.c:doc.letter;
  const line=isSample?state.line:doc.line;
  if(typeof c!=="string"||c.length!==1||!tipsData.letters.includes(c)||typeof line!=="string"||!line.trim()||line.length>64||
    Array.from(line).some(v=>!/^[ 　]$/.test(v)&&!tipsData.letters.includes(v)))throw Error("この版の収録外の字が含まれています。");
  const edits={};
  const sans=sample?.sample?.sans??pen.hands.get(key)?.sans;
  const data=isSample?{}:doc.edit;
  if(typeof data!=="object"||!data||Array.isArray(data)||Object.keys(data).length>512)throw Error("編集数を確認してください。");
  for(const [ch,items] of Object.entries(data)){
    if(ch.length!==1||!tipsData.letters.includes(ch)||typeof items!=="object"||!items)throw Error("文字の記録が壊れています。");
    const props={};
    for(const [i,item] of Object.entries(items)){
      if(!/^(0|[1-9][0-9]?)$/.test(i)||!item||typeof item.off!=="boolean"||
         !Number.isInteger(item.seed??0)||(item.seed??0)<0||(item.seed??0)>4294967295)throw Error("筆端の記録が壊れています。");
      props[i]={off:item.off,seed:item.seed??0};
    }
    edits[key+"/"+ch]=props;
  }
  await book.need(c+line+Object.keys(data).join(""));
  for(const ch of Object.keys(data)){
    if(!book.get(ch,sans)||Object.keys(data[ch]).some(i=>Number(i)>=book.get(ch,sans)[1].length))throw Error("筆端の数が合いません。");
  }
  if(sample){
    if(!sample.sample)throw Error("手本の値を確認してください。");
    const {rows,joins,sans,name}=sample.sample;
    const h=await pen.add({id:"local",name,sans,rows,joins});
    localReference={schema:sample.schema,basis:sample.basis,sample:{rows,joins,sans,name}};
    $("style").querySelector('option[value="local"]')?.remove();
    $("style").append(new Option("持込　"+h.name,"local"));
    cache.clear();
  }
  historyPast.length=historyNext.length=0;
  const keep=Object.fromEntries(Object.entries(state.edit).filter(([id])=>!id.startsWith(key+"/")));
  state={c,key,line,edit:{...keep,...edits},soft:isSample||doc.smooth===true};
  session=null;selected=0;
  if(isProject&&Number.isInteger(doc.zoom))$("size").value=clamp(doc.zoom,16,96);
  notice();sync();
}
function readDialog(){
  modal("手本・編集の読込",'<p>この版の編集記録 <code>nibs.json</code> または、手元のフォントから作った手本ファイルを選んでください。開いた手本の編集中の選択は置き換わります。</p><input type="file" id="sourceFile" accept=".json,application/json" aria-label="手本または編集記録のJSON"><p class="fine" role="status" id="readStatus"></p><details class="panel"><summary>自分のフォントを手本にする</summary><p>研究用コードの環境で、手本16字を含むフォントから次のようにJSONを書き出します。ゴシックは末尾に <code>--gothic</code> を追加します。</p><code>python scripts/inklab/tip_reference.py my.ttf my.json</code><p class="fine">フォントファイルはアップロードしません。この手本を使って保存した編集記録には、手本の特徴が含まれます。</p></details>');
  $("sourceFile").onchange=async()=>{
    const f=$("sourceFile").files[0];
    if(!f)return;
    const msg=$("readStatus");
    try{
      if(f.size>1000000)throw Error("ファイルが大きすぎます。");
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
