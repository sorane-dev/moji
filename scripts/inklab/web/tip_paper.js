"use strict";
function paperLetters(text){
  const out=[];
  for(const word of text.trim().split(/[　,、\s]+/u)){
    if(/^U\+/i.test(word))out.push(assignment(word));
    else for(const c of word)out.push(assignment(c));
  }
  const unique=Array.from(new Set(out));
  if(!unique.length||unique.length>portLimit)throw Error("漢字を1〜16字、または私用領域の文字番号を指定してください。");
  return unique;
}
function removePaper(c){
  modal("輪郭原稿を外す",'<p id="confirmClear"></p><button id="paperClear" class="solid">この原稿を外す</button><p class="fine" id="paperMsg" role="status"></p>');
  $("confirmClear").textContent=codeLabel(c)+" の輪郭原稿と、その字の編集を外します。全字の操作履歴もリセットします。";
  $("paperClear").onclick=async()=>{
    try{await restoreOwn(c);$("popup").close()}catch(e){$("paperMsg").textContent=e.message}
  };
}
function paperDialog(){
  modal("輪郭から作字",
    '<p>活字の輪郭から筆端を探し、そこだけを別の手本で描き直します。筆順やKAGEの記述は要りません。</p>'+
    '<div class="row tools" id="paperExamples"></div>'+
    '<div class="panel paperPanel"><h3>手元のフォントから</h3>'+
    '<p class="fine">TTF・OTF・TTC・OTC（96 MiBまで）。読み取りはこの端末内で行います。</p>'+
    '<input type="file" id="paperFile" accept=".ttf,.otf,.ttc,.otc" aria-label="輪郭を取り出すフォント">'+
    '<div class="row tools"><label class="row">漢字<input id="paperWords" value="木小三永水" maxlength="160" autocomplete="off" spellcheck="false"></label>'+
    '<label class="row">書体番号<input type="number" id="paperIndex" min="0" max="127" value="0"></label>'+
    '<button id="paperSee">筆端を探す</button></div>'+
    '<span class="fine">外字の例　U+E000 U+E001　／　書体番号は0から始まります。</span></div>'+
    '<p id="paperMsg" role="status"></p><div id="paperRows"></div>'+
    '<div id="paperActions" hidden><div class="row tools"><label for="paperHand">描き直しの手本</label><select id="paperHand"></select><button id="paperAdd" class="solid">この原稿で作字</button></div>'+
    '<p class="fine">赤は自動で選んだ範囲です。見落としや誤りがあります。登録後は一か所ずつ元に戻せます。画の接触を保てない場合も元の形が残ります。</p></div>'+
    '<p class="fine">骨格と輪郭を合わせて16字まで登録できます。同じ文字の原稿とその字の編集、全字の操作履歴をリセットし、試し刷りを更新します。保存した編集記録には読み込んだ字の輪郭が入ります。共有する前に原稿の利用条件を確認してください。</p>');
  const msg=$("paperMsg"),list=$("paperRows"),show=$("paperSee"),commit=$("paperAdd");
  const picker=$("paperHand"),file=$("paperFile"),words=$("paperWords"),index=$("paperIndex");
  let saved=null,sequence=0;
  for(const node of $("style").children)picker.append(node.cloneNode(true));
  picker.value=state.key;
  function clear(){
    sequence++;msg.textContent="";list.replaceChildren();saved=null;show.disabled=false;
    $("paperActions").hidden=true;
  }
  async function inspect(example){
    clear();const id=sequence;
    try{
      if(!example&&!file.files.length)throw Error("フォントを選ぶか、内蔵の例を押してください。");
      show.disabled=true;
      msg.textContent="筆端の候補を探しています…";
      const letters=example?example.rows.map(([c])=>c):paperLetters(words.value);
      const result=await loadPrinted(example?null:file.files[0],letters,index.valueAsNumber,example?.rows);
      if(id!==sequence||!msg.isConnected)return;
      const items=new Map([...personal,...result.files]);
      validateCollection(items);
      const changes=letters.filter(c=>personal.has(c)||Object.keys(state.edit).some(k=>k.endsWith("/"+c)));
      let total=0,found=0;
      for(const [c,v] of result.files){
        const raw=v.row[0],marks=raw[1],cell=document.createElement("figure");
        const label=document.createElement("figcaption");
        label.textContent=(isPrivate(c)?codeLabel(c):c)+"　"+marks.length+"か所";
        cell.innerHTML=svgBox(inkPath(v.source)+inkPath(marks.map(t=>t[5]),"var(--red)"));
        cell.append(label);list.append(cell);total+=marks.length;
        if(marks.length)found++;
      }
      const label=example?example.label:result.faces>1?"全"+result.faces+"書体の"+index.valueAsNumber+"番":"手元の原稿";
      msg.textContent=label+"　"+letters.length+"字中"+found+"字、計"+total+"か所を選びました。"+
        (changes.length?"登録すると、"+changes.map(c=>isPrivate(c)?codeLabel(c):c).join("・")+" の作業を置き換えます。":"");
      picker.value=example?(example.key.startsWith("NotoSerif")?"KaiseiOpti-Regular":"ZenMaruGothic-Regular"):state.key;
      if(!picker.value)picker.value=state.key;
      saved={items,letters};$("paperActions").hidden=false;
      commit.focus({preventScroll:true});
      if(commit.getBoundingClientRect().bottom>$("popup").getBoundingClientRect().bottom){
        msg.scrollIntoView({block:"start"});
      }
    }catch(e){if(id===sequence)msg.textContent=e.message}
    finally{if(id===sequence)show.disabled=false}
  }
  commit.onclick=()=>{
    if(!saved)return;
    const {items,letters}=saved;
    for(const id of Object.keys(state.edit))if(letters.includes(id.split("/").at(-1)))delete state.edit[id];
    personal=items;state.key=picker.value;
    historyPast.length=historyNext.length=0;
    state.line=letters.join("");state.c=letters[0];selected=0;
    cache.clear();defaults.clear();notice();sync();
    $("popup").close();$("editor").scrollIntoView({block:"start"});
  };
  file.onchange=words.oninput=index.oninput=clear;
  show.onclick=()=>inspect(null);
  for(const paper of tipsData.papers||[]){
    const button=document.createElement("button");
    button.textContent=paper.label+" "+paper.rows.length+"字で試す";
    button.className="solid";button.onclick=()=>inspect(paper);
    $("paperExamples").append(button);
  }
}
