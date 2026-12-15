"use strict";
// The print source remains untouched. A local file overlays one code
// point only in the editor. Study comparisons always open the same base.
let personal=new Map();
const portLimit=16;
function codeLabel(c){
  return "U+"+c.codePointAt(0).toString(16).toUpperCase().padStart(4,"0");
}
function hasGlyph(c,files=personal){
  return typeof c==="string"&&Array.from(c).length===1&&(files.has(c)||tipsData.letters.includes(c));
}
function editingRaw(c,sans,files=personal){
  return files.get(c)?.row[+sans]||book.get(c,sans);
}
function needForEdits(chars,files=personal){
  return book.need(Array.from(chars).filter(c=>!files.has(c)));
}
function assignment(value){
  const raw=value.trim(),m=/^U\+([0-9a-f]{4,6})$/i.exec(raw);
  if(!m&&Array.from(raw).length!==1)throw Error("使いたい漢字を1字、または U+E000 などの文字番号を入力してください。");
  const n=m?parseInt(m[1],16):raw.codePointAt(0);
  if(!(n>=0x3400&&n<=0x9fff||n>=0xf900&&n<=0xfaff||n>=0x20000&&n<=0x2fffd||
       n>=0x30000&&n<=0x33fff||n>=0xe000&&n<=0xf8ff||n>=0xf0000&&n<=0x10fffd&&n%65536<=0xfffd))
    throw Error("漢字または私用領域の文字番号を指定してください。");
  return String.fromCodePoint(n);
}
function proposeCode(value){
  const root=value.split(/\r?\n/).map(s=>s.trim()).find(s=>
    s&&!/^[-+ ]+$/.test(s)&&!/^name\s*\|\s*related\s*\|\s*data$/.test(s));
  const r=root?.match(/^u([0-9a-f]{4,6})(?:[-@_.][^|]*)?\s*\|/i);
  if(r)try{return codeLabel(assignment("U+"+r[1]))}catch{}
  for(let j=0xe000;j<=0xf8ff;j++)if(!personal.has(String.fromCodePoint(j)))return codeLabel(String.fromCodePoint(j));
  throw Error("私用領域の文字番号を指定してください。");
}
function checkFiles(items){
  if(!Array.isArray(items)||items.length>portLimit)throw Error("骨格は16字まで登録できます。");
  let total=0;
  const known=new Set();
  for(const item of items){
    if(!Array.isArray(item)||item.length!==2||typeof item[0]!=="string"||typeof item[1]!=="string"||
       assignment(item[0])!==item[0]||known.has(item[0]))throw Error("骨格の記録を確認してください。");
    const len=new TextEncoder().encode(item[1]).length;
    if(len>131072)throw Error("一字の記述は128 KiBまでです。");
    total+=len;known.add(item[0]);
  }
  if(total>420000)throw Error("持ち込む骨格の合計は420 kBまでです。");
}
async function loadSources(files){
  const port=tipsData.port;
  if(!port)throw Error("この版は骨格の持ち込みに対応していません。");
  checkFiles(files);
  // Never take a worker or wasm URL from an external document.
  const wasm=await unpress(port.wasm);
  const src=port.worker?new URL(port.worker,document.baseURI):
    URL.createObjectURL(new Blob([await unpress(port.script)],{type:"text/javascript"}));
  let worker,timer;
  try{
    worker=new Worker(src);
    const rows=await new Promise((resolve,reject)=>{
      timer=setTimeout(()=>reject(Error("展開に時間がかかるため停止しました。記述を確認してください。")),7500+files.length*150);
      worker.onerror=e=>{e.preventDefault();reject(Error("骨格の読み込み処理を開始できません。"))};
      worker.onmessage=e=>e.data.error?reject(Error(e.data.error)):resolve(e.data.rows);
      worker.postMessage({wasm,files},[wasm]);
    });
    return new Map(rows);
  }finally{
    clearTimeout(timer);worker?.terminate();
    if(!port.worker)URL.revokeObjectURL(src);
  }
}
function ownFiles(files=personal){
  return Array.from(files).filter(([,v])=>v.type!=="outline").map(([c,v])=>[c,v.text]);
}
function updateOwn(){
  $("personal").hidden=!personal.size;
  $("revise").hidden=!personal.has(state.c);
  $("revise").textContent=printedSource(state.c)?"この原稿を外す":"この骨格を編集";
  const list=$("personalList");
  list.replaceChildren();
  for(const [c,v] of personal){
    const button=document.createElement("button");
    button.type="button";
    button.title=codeLabel(c)+"　"+v.id;
    button.textContent=isPrivate(c)?codeLabel(c):printedSource(c)?c:c+" "+codeLabel(c);
    button.classList.toggle("paper",printedSource(c)&&!isPrivate(c));
    button.onclick=()=>chooseGlyph(c);
    button.setAttribute("aria-pressed",String(c===state.c));list.append(button);
  }
}
function setOwn(c,value){
  const items=new Map(personal);
  items.set(c,value);validateCollection(items);
  // A new skeleton has its own stroke indices, even if the letter matches.
  for(const id of Object.keys(state.edit))if(id.endsWith("/"+c))delete state.edit[id];
  historyPast.length=historyNext.length=0;
  resetStockLetter(c);personal=items;
  state.c=c;selected=0;cache.clear();defaults.clear();notice();sync();
}

async function restoreOwn(c){
  if(tipsData.letters.includes(c))await book.need(c);
  resetStockLetter(c);personal.delete(c);
  for(const id of Object.keys(state.edit))if(id.endsWith("/"+c))delete state.edit[id];
  if(!hasGlyph(c)){
    state.c="木";
    state.line=state.line.split(c).join("").trim()||"木";
  }
  selected=0;cache.clear();defaults.clear();
  historyPast.length=historyNext.length=0;notice();sync();
}
const scratchKage="1:0:0:28:49:170:49$1:0:0:15:88:184:88$1:0:4:100:14:100:182$2:32:7:95:88:73:140:14:174$2:7:0:108:96:139:152:186:174";
function ownDialog(letter){
  const existing=personal.get(letter);
  modal(existing?"持ち込んだ骨格を編集":"骨格を持ち込む",
    '<p>Web版KAGEエディターで「KAGE+依存出力」を選び、保存したテキストを開きます。画の記法を直接書くこともできます。</p>'+
    '<div class="row tools"><input type="file" id="drawingFile" accept=".txt,text/plain" aria-label="依存部品付きのKAGEファイル"></div>'+
    '<div class="row tools" id="drawingExamples"><span class="fine">記法の例</span><button id="rareSample">𠮷（つちよし）</button><button id="freeSample">試し書きの外字</button></div>'+
    '<label for="recipe">KAGE記法</label><textarea id="recipe" rows="5" maxlength="131072" spellcheck="false" autocapitalize="off" placeholder="1:0:0:25:39:175:39"></textarea>'+
    '<div class="row tools"><label for="assign">割り当てる字・文字番号</label><input id="assign" value="U+E000" maxlength="8" autocomplete="off" spellcheck="false"><button id="lookAt">描画を確認</button></div>'+
    '<p class="fine" id="ownStatus" role="status"></p><div id="ownPreview"></div>'+
    '<div class="row tools"><button id="ownUse" disabled class="solid">この骨格で作字する</button>'+
    (existing?'<button id="ownClear">この持ち込みを外す</button>':'')+'</div>'+
    '<p class="fine">入力は外部に送信しません。私用領域に割り当てるときは U+E000 などを指定してください。文字番号ごとに一つ、16字まで。登録・解除すると、その字の筆端の編集と、全字の操作履歴をリセットします。編集記録には持ち込んだ記述が含まれます。</p>');
  const recipe=$("recipe"),assign=$("assign"),preview=$("ownPreview"),msg=$("ownStatus"),
    show=$("lookAt"),commit=$("ownUse");
  let sequence=0,ready=null;
  function invalidate(){
    sequence++;ready=null;preview.replaceChildren();commit.disabled=true;msg.textContent="";
    show.disabled=false;
  }
  function choose(text,c){
    invalidate();recipe.value=text;assign.value=c||proposeCode(text);
  }
  recipe.oninput=assign.oninput=invalidate;
  $("drawingFile").onchange=async e=>{
    const file=e.target.files[0];if(!file)return;
    invalidate();
    const id=sequence;
    try{
      if(file.size>131072)throw Error("一字の記述は128 KiBまでです。");
      const text=new TextDecoder("utf-8",{fatal:true}).decode(await file.arrayBuffer());
      if(id===sequence)choose(text);
    }catch(error){msg.textContent=error.message}
  };
  $("rareSample").onclick=()=>choose(tipsData.port.example);
  $("freeSample").onclick=()=>choose(scratchKage);
  if(existing){
    choose(existing.text,codeLabel(letter));
    $("ownClear").onclick=async()=>{
      try{await restoreOwn(letter);$("popup").close()}catch(e){msg.textContent=e.message}
    };
  }else assign.value=proposeCode("");
  show.onclick=async()=>{
    invalidate();
    const id=sequence;
    show.disabled=true;msg.textContent="画を展開しています…";
    try{
      const c=assignment(assign.value),text=recipe.value.trim();
      if(!text)throw Error("KAGE記法を入力するか、例を選んでください。");
      const pack=await loadSources([[c,text]]);
      if(id!==sequence)return;
      const data=pack.get(c);
      const count=data.row[+hand().sans][1].length;
      for(const [j,raw] of data.row.entries()){
        const figure=document.createElement("figure");
        const paths=contours(raw).map(t=>joined(t.main,t.end));
        figure.innerHTML=svgBox(inkPath(paths))+"<figcaption>"+(j?"ゴシック v4":"明朝 v6")+"・筆端"+raw[1].length+"か所</figcaption>";
        preview.append(figure);
      }
      msg.textContent=codeLabel(c)+"　"+data.id+"　"+data.count+"画。"+
        (hasGlyph(c)?"編集中はこの字の元の骨格に優先します。":"")+
        (!count?"現在の書体には切り分けられる筆端がありません。":"");
      ready=[c,data];commit.disabled=false;
    }catch(e){if(id===sequence)msg.textContent=e.message}
    finally{if(id===sequence)show.disabled=false}
  };
  commit.onclick=()=>{
    try{
      if(!ready)return;
      setOwn(...ready);
      $("popup").close();
      $("editor").scrollIntoView({block:"start"});
    }catch(e){msg.textContent=e.message}
  };
}
