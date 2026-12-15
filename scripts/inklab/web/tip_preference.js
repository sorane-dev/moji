"use strict";
// A separate, local-only protocol. Hold the weighted letter body fixed
// across both arms. Show the protected production ending on the nominated
// stroke only. Keep every other end in that glyph on the shared stock.
// The companion glyph is finished and counterbalanced by arm and size.
let edgeSession=null;
function pairProofs(plans,t,index){
  const [a,b]=plans;
  const check=(design,i)=>design.cuts[i]?.stroke+1===t.stroke&&design.cuts[i].kind===t.kind;
  if(index!==a.cuts.findIndex((_,i)=>check(a,i))||index<0||!check(b,index))
    throw Error("比較する筆端が見つかりません。");
  const paths=plans.map(plan=>strokePaths(plan,i=>i===index));
  const strokes=plans.flatMap(p=>p.parts.map(v=>v.stroke));
  const layout=printPlacement(paths.flat(),strokes);
  const paint=p=>svgBox(inkPath(p.map(path=>printTransform(path,layout))));
  const words=paths.map(paint);
  t.restored=words[0]===words[1];
  t.guard=plans.map(p=>!p.cuts[index].ok);
  t.ordered=Boolean(!t.guard[1]&&b.cuts[index].ordered);
  // Do not show either the markers or the methods during a decision.
  const arcs=plans.map(plan=>{
    const cut=plan.cuts[index];
    return printTransform(cut.ok?cut.alt:cut.end,layout);
  });
  const view=frame(bounds(arcs,12),1.3);
  const review=paths.map((p,j)=>svgBox(inkPath(p.map(path=>printTransform(path,layout)))+
    inkPath([arcs[j]],"var(--red)")));
  const zoom=arcs.map(arc=>svgBox(inkPath([arc],"var(--red)"),view));
  return {words,review:review.concat(zoom)};
}

async function edgeTrials(h){
  const entries=trialOrder(),letters=Array.from(new Set(entries.flatMap(t=>Array.from(t.word))));
  // Deliberately use empty overrides. Neither private files, personal
  // adjustments nor the editor's pressure setting can change a question.
  const proofs=await preparePress(h,letters,100,new Map(),true);
  const plans=new Map(letters.map((c,j)=>{
    const {tool,row}=proofs[j];
    return [c,[tool.firstProof||tool,tool].map(rule=>pressDefault(rule,h,row))];
  }));
  const reviews=[];
  const cards=entries.map(t=>{
    const target=plans.get(t.word[t.focus]),other=plans.get(t.word[1-t.focus])[Number(t.context)];
    const companion=svgBox(inkPath(placedPaths(setPrintFrame(other),()=>true)));
    const i=target[0].cuts.findIndex(q=>q.stroke+1===t.stroke&&q.kind===t.kind);
    const {words,review}=pairProofs(target,t,i);
    reviews.push(review);
    return (t.left?words.reverse():words).map(path=>t.focus?companion+path:path+companion);
  });
  const {pressure,edge,practice,preset}=tipsData;
  const models={pressure:pressure.sha,edge:edge.sha,practice:practice.sha,stock:preset["kage.jsonl"],
    worker:pressure.parser,frame:pressure.frame};
  return {items:entries,answers:[],seen:false,style:h.id,name:h.name,sans:h.sans,
    uid:bytesHex(crypto.getRandomValues(new Uint8Array(12))),models,cards,reviews};
}

function preferenceConclusion(run){
  run.seen=true;
  const {items,answers,reviews,uid,models,style,sans}=run;
  const roles=sans?["横画の端",...KINDS.slice(1)]:KINDS;
  const summary=(label,keep)=>{
    let newer=0,prior=0,unclear=0,same=0;
    items.forEach((t,i)=>{
      if(!keep(t))return;
      if(t.restored)same++;
      else if(answers[i].choice===2)unclear++;
      else if((answers[i].choice===0)===t.left)newer++;
      else prior++;
    });
    return "<tr><th>"+label+"</th>"+[prior,newer,unclear,same].map(x=>"<td>"+x+"</td>").join("")+"</tr>";
  };
  const table=summary("すべて",()=>true)+summary("本文",t=>t.small)+summary("拡大",t=>!t.small)+
    roles.map((label,k)=>summary(label,t=>t.kind===k)).join("");
  const box=$("questions");
  box.innerHTML='<h3>同じ線で、どちらの筆端を選んだか</h3><p id="edgeName"></p>'+
    '<table id="edgeTally"><thead><tr><th>条件</th><th>前の案</th><th>新しい案</th><th>不明</th><th>同形</th></tr></thead><tbody>'+
    table+'</tbody></table><p class="fine">前の案は太さ調整後に筆端を生成。新しい案は32字から形を補正し、共通の角の並びも探しました。同じ形に戻った場合は回答にかかわらず「同形」として集計。16問での個人の選択です。</p>'+
    '<div class="row"><button id="saveEdgeAnswers" class="solid">結果を保存</button><button id="retryEdge">もう一度</button></div>'+
    '<h3 class="edgeRecap">違いを見直す</h3><p class="fine">朱が比べた場所です。下段は同じ倍率で見た拡大図。ここでは左が前の案、右が新しい案です。</p><div id="edgeReview"></div>';
  $("edgeName").textContent="手本　"+run.name+"　／　太さ100%";
  items.forEach((t,i)=>{
    const choice=t.restored?"同じ形":answers[i].choice===2?"差がわからない":
      (answers[i].choice===0)===t.left?"新しい案":"前の案";
    const tile=document.createElement("article");
    tile.innerHTML='<strong>'+t.word+"　"+roles[t.kind]+'</strong><div>'+reviews[i].join("")+
      '</div><span>'+(t.small?"本文":"拡大")+"　"+choice+"</span>";
    $("edgeReview").append(tile);
  });
  $("saveEdgeAnswers").onclick=()=>{
    const data={schema:"moji-nibs-edge-study-1",trial:uid,condition:"one-weighted-end",
      models,style,sans,items,answers};
    download(new Blob([JSON.stringify(data,null,2)+"\n"],{type:"application/json"}),"nibs-detail-"+uid.slice(0,8)+".json");
  };
  $("retryEdge").onclick=()=>introPreferences(true);
  $("blind").scrollTop=0;
}

function introPreferences(reset=false){
  const d=$("blind"),box=$("questions");
  $("blindTitle").textContent="同じ太さで目隠し比較";
  const live=edgeSession;
  if(!reset&&live&&live.answers.length){
    if(live.seen)preferenceConclusion(live);
    else{
      box.innerHTML='<p>前回の続きがあります。</p><div class="row"><button class="solid" id="resumeEdge">続きから</button><button id="freshEdge">新しく始める</button></div>';
      $("resumeEdge").onclick=()=>present(live,preferenceConclusion);
      $("freshEdge").onclick=()=>introPreferences(true);
    }
  }else{
    box.innerHTML='<h3>同じ語を左右に並べます</h3>'+
      '<p>違うのは、一つの漢字の一画の先だけです。活字として自然に見える方を選んでください。違いを見分けられないときは「差がわからない」を選べます。</p>'+
      '<p>全16問。本文の大きさと拡大表示が8問ずつです。最後に、選んだ方式と違いを朱で示します。</p>'+
      '<p class="fine">回答を送信しません。閉じてもこのページ内では再開できます。再読み込みで消えます。最後に保存する結果ファイルには、回答と条件が入ります。持ち込み書体の名前や輪郭は含みません。</p>'+
      '<div class="row"><label for="edgeStudyHand">手本</label><select id="edgeStudyHand"></select><button id="beginEdge" class="solid">比較を始める</button></div><p id="edgeStage" role="status"></p>';
    const menu=$("edgeStudyHand");
    for(const [id,label] of [["BIZUDMincho-Bold","BIZ UD明朝 太字"],["BIZUDMincho-Regular","BIZ UD明朝"],["BIZUDGothic-Bold","BIZ UDゴシック 太字"],["BIZUDGothic-Regular","BIZ UDゴシック"]]){
      menu.add(new Option(label,id));
    }
    const h=hand();
    if((h.id!=="local"||h.mass)&&!Array.from(menu.options).some(o=>o.value===h.id))
      menu.add(new Option(h.name,h.id));
    const button=$("beginEdge"),note=$("edgeStage");
    button.onclick=async()=>{
      button.disabled=menu.disabled=true;
      note.textContent="同じ太さで16組を用意しています…";
      try{
        await galleryHand(menu.value);
        const target=pen.hands.get(menu.value);
        if(!target)throw Error("手本を確認してください。");
        const trial=await edgeTrials(target);
        if(button.isConnected&&d.open){edgeSession=trial;present(trial,preferenceConclusion)}
      }catch(e){note.textContent=e.message}
      finally{button.disabled=menu.disabled=false}
    };
  }
  if(!d.open)d.showModal();
  d.scrollTop=0;
}
