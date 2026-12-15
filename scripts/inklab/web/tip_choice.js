"use strict";
// Per role four matched tests. Exactly two use 22 CSS pixels. Other
// strokes and the companion glyph use one of the two renderings, held
// constant within the pair and counterbalanced within each test size.
const WORDS=[
  [["地下",1,1],["牛乳",0,3],["平和",0,1],["草原",0,9]],
  [["石段",0,2],["夕空",0,3],["岩山",0,6],["参道",0,9]],
  [["食事",0,11],["友人",0,5],["栄養",0,10],["紅葉",1,13]],
  [["手帳",0,4],["季節",0,8],["宗教",0,7],["才能",0,2]]
];
function shuffle(array){
  const out=[...array];
  for(let i=out.length-1;i>0;i--){
    const j=Math.floor(randomWord()/4294967296*(i+1));
    [out[i],out[j]]=[out[j],out[i]];
  }
  return out;
}
let session=null;
function trialOrder(groups=WORDS){
  const list=[];
  groups.forEach((items,kind)=>{
    const swap=[randomWord()%2,randomWord()%2];
    shuffle(items).forEach(([word,focus,stroke],j)=>{
      const left=(j%2)===swap[Math.floor(j/2)];
      list.push({kind,word,focus,stroke,left,small:j<2,context:j%2===1});
    });
  });
  return shuffle(list);
}
function trials(){
  const entries=trialOrder();
  const cards=entries.map(t=>{
    const a=[],b=[];
    for(const [i,c] of Array.from(t.word).entries()){
      // Always start with the shipped KAGE geometry. Don't consult the
      // edited letter, a private replacement, or post-study settings.
      const h=hand(),design=designSlots(drawingTool(),h,book.get(c,h.sans),[],.57);
      const index=design.cuts.findIndex(cut=>cut.stroke+1===t.stroke&&cut.kind===t.kind);
      if(i===t.focus){
        if(index<0)throw Error("比較用の画が見つかりません。");
        t.restored=!design.cuts[index].ok;
      }
      const face=on=>svgBox(inkPath(strokePaths(design,k=>i===t.focus&&k===index?on:t.context)));
      a.push(face(false));
      b.push(face(true));
    }
    return (t.left?[b,a]:[a,b]).map(x=>x.join(""));
  });
  return {model:chosenModel(),corner:tipsData.finish,items:entries,cards,
          style:hand().id,uid:Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,"0")).join(""),
          answers:[],seen:false};
}
function openBlind(){
  $("blindTitle").textContent="目隠し比較";
  const d=$("blind"),area=$("questions");
  if(session&&session.model===chosenModel()&&session.style===hand().id&&session.answers.length){
    if(session.seen){showAnswers();d.showModal();return}
    area.innerHTML='<p>前回の続きがあります。前の回答を残したまま再開できます。</p><div class="row"><button id="resume" class="solid">続きから</button><button id="again">初めから</button></div>';
    $("resume").onclick=()=>present();
    $("again").onclick=beginTrial;
  }else{
    area.innerHTML='<h3>同じ語を二つの形で表示します。</h3><p>一つの漢字の線の先だけが異なります。印刷したときに、文字として自然に見えるほうを選んでください。回答に正解はありません。</p><p>全16問。文字が小さくて差が見えないこともあります。どちらも同じなら「差がわからない」を選んでください。</p><p class="fine">回答はこのページの中だけで集計します。ページを閉じると消えます。結果は最後にファイルとして保存できます。</p><button id="begin" class="solid">比較を始める</button>';
    $("begin").onclick=beginTrial;
  }
  d.showModal();
}
function beginTrial(){
  try{session=trials();present()}catch(e){$("questions").textContent=e.message}
}
function present(run=session,finish=showAnswers){
  const {answers,items,cards}=run;
  const i=answers.length;
  if(i===items.length){finish(run);return}
  const t=items[i];
  const target=$("questions");
  const pair=cards[i].map((s,j)=>'<button data-option="'+j+'" aria-label="'+(j?"右":"左")+'の'+t.word+'"><strong>'+(j?"右":"左")+'</strong><span class="sample '+(t.small?"small":"large")+'">'+s+'</span></button>').join("");
  target.innerHTML='<div class="row spread"><h3>自然に見えるのはどちらですか</h3><span>'+(i+1)+' / '+items.length+'</span></div><div class="trial">'+pair+'</div><div class="row spread"><button id="previous" class="textbutton" '+(i?"":"disabled")+'>前の問に戻る</button><button data-option="2">差がわからない</button></div>';
  $("blind").scrollTop=0;
  $("previous").onclick=()=>{answers.pop();present(run,finish)};
  const fields=target.querySelectorAll("[data-option]");
  const size=target.querySelector(".sample svg").getBoundingClientRect().width;
  for(const b of fields)b.onclick=()=>{
    if(answers.length!==i||!b.isConnected)return;
    answers.push({choice:Number(b.dataset.option),px:Math.round(size*10)/10});
    present(run,finish);
  };
}
function outcome(t,a){
  return a.choice===2?"unclear":t.restored?"fallback":(a.choice===0)===t.left?"generated":"original";
}
function showAnswers(){
  session.seen=true;
  const {items,answers,cards}=session;
  const stat=indices=>{
    const totals={unclear:0,original:0,generated:0,fallback:0};
    for(const i of indices)totals[outcome(items[i],answers[i])]++;
    return [totals.generated,totals.original,totals.unclear+totals.fallback].map(x=>"<td>"+x+"</td>").join("");
  };
  const all=items.map((_,i)=>i);
  const classes=["すべて","本文","拡大",...roleNames()].map((label,n)=>{
    const ix=n===0?all:all.filter(i=>n<=2?items[i].small===(n===1):items[i].kind===n-3);
    return "<tr><th>"+label+"</th>"+stat(ix)+"</tr>";
  }).join("");
  const rows=items.map((t,i)=>{
    const result=outcome(t,answers[i]);
    const word=({generated:"生成案",original:"KAGE",unclear:"差なし",fallback:"同じ形"})[result];
    const arrow=t.restored?"両方KAGE":t.left?"左が生成案":"右が生成案";
    return "<tr><th>"+t.word+"</th><td>"+roleNames()[t.kind]+"</td><td>"+arrow+"</td><td>"+word+"</td></tr>";
  }).join("");
  $("questions").innerHTML='<h3>今回の選択</h3><p id="blindName"></p><table><thead><tr><th>条件</th><th>生成案</th><th>KAGE</th><th>判別なし</th></tr></thead><tbody>'+classes+'</tbody></table><p class="fine">一人の16問の結果です。同じ形に戻した場合も「判別なし」に含めます。一つの書体の優劣を決めるものではありません。</p><div class="row"><button id="saveAnswers" class="solid">結果を保存</button><button id="restart">もう一度</button></div><details><summary>各問の内訳</summary><table><thead><tr><th>語</th><th>筆端</th><th>配置</th><th>選択</th></tr></thead><tbody>'+rows+"</tbody></table></details>";
  $("blindName").textContent="手本　"+hand().name+"　／　"+generationName();
  $("saveAnswers").onclick=()=>{
    const data={schema:"moji-nibs-study-1",trial:session.uid,model:session.model,finish:session.corner,style:session.style,condition:"fixed-base-057",engine:tipsData.preset["kage.jsonl"],items,answers};
    download(new Blob([JSON.stringify(data,null,2)+"\n"],{type:"application/json"}),"nibs-vote-"+session.uid.slice(0,8)+".json");
  };
  $("restart").onclick=beginTrial;
  $("blind").scrollTop=0;
}
