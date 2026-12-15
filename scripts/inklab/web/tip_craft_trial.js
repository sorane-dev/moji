"use strict";
// Compare two *finished words*. A theme describes a word, not a single
// causal effect. There are 32 distinct glyphs, none on the support card.
const craftWords=[["木材","森林","文庫","秋風"],["水面","永遠","手紙","小鳥"],
  ["心配","思考","花束","休息"],["回転","団地","図書","田園"]];
const craftThemes=["鱗・払い","縦のはね","上はね・点","囲み"];
let craftSession=null;
async function craftTrials(h){
  const entries=trialOrder(craftWords.map(group=>group.map(w=>[w])));
  const chars=Array.from(entries.map(t=>t.word).join(""));
  if(new Set(chars).size!==32||chars.some(c=>tipsData.craft.letters.includes(c)))throw Error("比較に手本の字が含まれます。");
  const stage=[];
  for(const mode of [true,"craft"]){
    // Use only shipped, unedited KAGE sources at the native weight.
    const results=await preparePress(h,chars,100,new Map(),mode);
    stage.push(results.map(({tool,row})=>{
      const plan=setPrintFrame(pressDefault(tool,h,row));
      return svgBox(inkPath(placedPaths(plan,()=>true)));
    }));
  }
  const items=entries.map(({kind,word,left,small},j)=>({
    kind,word,left,small,same:stage[0][2*j]===stage[1][2*j]&&stage[0][2*j+1]===stage[1][2*j+1]
  }));
  const pairs=items.map((_,j)=>stage.map(a=>a[2*j]+a[2*j+1]));
  const cards=items.map(({left},j)=>left?pairs[j].slice().reverse():pairs[j]);
  const {pressure,edge,craft,practice,preset}=tipsData;
  const models={pressure:pressure.sha,edge:edge.sha,practice:practice.sha,stock:preset["kage.jsonl"],
    worker:pressure.parser,frame:pressure.frame,craft:craft.sha,reader:craft.parser};
  return {items,cards,pairs,uid:bytesHex(crypto.getRandomValues(new Uint8Array(12))),
    models,style:h.id,name:h.name,answers:[],seen:false};
}
function craftResult(session){
  session.seen=true;
  const {items,pairs,models,style,answers,uid}=session;
  const titles=["前版","新案","不明","同形"];
  const votes=items.map((t,i)=>t.same?3:answers[i].choice===2?2:Number((answers[i].choice===0)===t.left));
  function tally(label,filter){
    const counts=[0,0,0,0];
    items.forEach((t,i)=>{if(filter(t))counts[votes[i]]++});
    return "<tr><th>"+label+"</th>"+counts.map(v=>"<td>"+v+"</td>").join("")+"</tr>";
  }
  $("questions").innerHTML=`<h3>活字として自然に見えたのは</h3><p id="craftFace"></p>
    <table id="craftTally"><thead><tr><th>条件</th><th>前版</th><th>新案</th><th>不明</th><th>同形</th></tr></thead>
    <tbody>`+tally("全体",()=>true)+tally("本文",t=>t.small)+tally("拡大",t=>!t.small)+
    craftThemes.map((t,k)=>tally(t,q=>q.kind===k)).join("")+`</tbody></table>
    <p class="fine">この16問での個人の選択です。前版は太さと筆端を調整、新案は画どうしの空き、折れや点、上向きのはねも調整しています。各分類は語の特徴です。ほかの部分の違いも選択に影響します。</p>
    <div class="row"><button id="craftVoteSave" class="solid">結果を保存</button><button id="craftAgain">もう一度</button></div>
    <h3 class="edgeRecap">左に前版、右に新案を並べて見直す</h3>
    <div id="craftReview"></div>`;
  $("craftFace").textContent=session.name+"　／　太さ100%";
  items.forEach((t,i)=>{
    const tile=document.createElement("article");
    tile.innerHTML="<span>"+t.word+"　"+(t.small?"本文":"拡大")+"　選択　"+titles[votes[i]]+"</span>"+
      "<div>"+pairs[i].map(z=>"<div>"+z+"</div>").join("")+"</div>";
    $("craftReview").append(tile);
  });
  $("craftVoteSave").onclick=()=>{
    const obj={schema:"moji-nibs-craft-study-1",trial:uid,condition:"finished-words",models,style,items,answers};
    download(new Blob([recordData(obj)],{type:"application/json"}),"nibs-words-"+uid.slice(0,8)+".json");
  };
  $("craftAgain").onclick=()=>craftTest(true);
  $("blind").scrollTop=0;
}
function craftTest(reset=false){
  const d=$("blind"),box=$("questions");
  $("blindTitle").textContent="仕上げを目隠しで比べる";
  const live=craftSession;
  if(live?.answers.length&&!reset){
    if(live.seen)craftResult(live);
    else{
      box.innerHTML='<p>このページに前回の回答が残っています。</p><div class="row"><button class="solid" id="craftResume">続きから</button><button id="craftBegin">最初から</button></div>';
      $("craftResume").onclick=()=>present(live,craftResult);
      $("craftBegin").onclick=()=>craftTest(true);
    }
  }else{
    box.innerHTML=`<h3>左右に並ぶ同じ熟語を見比べます</h3>
      <p>どちらが活字として自然に見えますか。二字の中で、画の太さや余白、鱗・払い・はねが変わります。「差がわからない」も選べます。</p>
      <p>本文サイズ8問と拡大8問。左右と順序は無作為です。回答後に方式を開いて、全問を見直せます。</p>
      <p class="fine">編集や持ち込み原稿は使いません。回答は送信しません。このページ内では再開でき、再読み込みで消えます。結果ファイルを手元に保存できます。</p>
      <div class="row"><label for="craftStudy">手本</label><select id="craftStudy"></select><button class="solid" id="craftStart">比較を始める</button></div>
      <p id="craftWait" role="status"></p>`;
    const menu=$("craftStudy"),button=$("craftStart"),note=$("craftWait");
    for(const [id,label]of [["Mincho-Bold","明朝 太字"],["Gothic-Bold","ゴシック 太字"],["Mincho-Regular","明朝"],["Gothic-Regular","ゴシック"]])
      menu.add(new Option("BIZ UD"+label,"BIZUD"+id));
    button.onclick=async()=>{
      button.disabled=menu.disabled=true;note.textContent="二通りの組み見本を作っています…";
      try{
        if(!await galleryHand(menu.value))throw Error("手本を開けません。");
        const result=await craftTrials(pen.hands.get(menu.value));
        if(button.isConnected&&d.open){craftSession=result;present(result,craftResult)}
      }catch(e){note.textContent=e.message}
      finally{button.disabled=menu.disabled=false}
    };
  }
  if(!d.open)d.showModal();
  d.scrollTop=0;
}
