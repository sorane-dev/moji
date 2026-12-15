"use strict";
// The target prints never enter the generator. For the two test slots
// use only fixed KAGE stems and support from the 16 other characters.
let twinCatalog=null;
async function twoLetters(){
  if(!twinCatalog){
    twinCatalog=(async()=>{
      const {records,hands}=await jsonPack(tipsData.exchange);
      const nib=await TipPen.create({...tipsData,hands});
      return {records,nib};
    })().catch(error=>{twinCatalog=null;throw error});
  }
  return twinCatalog;
}
function drawTwin(nib,h,c,layer){
  const raw=book.get(c,h.sans),mark=raw[1].find(t=>t[0]===layer);
  const parts=contours(raw),main=parts[layer].main;
  const q=[queryFor(mark,0)],pred=nib.infer(h,q);
  const path=nib.polish(h,q,pred,.57)[0];
  const t=splice(mark,path,main);
  const original={parts,layer,end:parts[layer].end};
  return {original,generated:{parts,layer,end:t.ok?t.alt:parts[layer].end},
    f:mark[2],kind:mark[1],code:Array.from(pred[0].code),ok:t.ok};
}
async function twinSet(index,other=false){
  const {records,nib}=await twoLetters();
  const {pair,votes}=records[index],h=nib.hands.get(pair[0].hand);
  await book.need(pair.map(z=>z.c));
  const tool=other?await ensureTransfer():nib;
  const drafts=pair.map(d=>drawTwin(tool,h,d.c,d.layer));
  const source=pair.map(d=>{
    const parts=contours([d.master]);
    return {parts,layer:d.part,end:parts[d.part].end};
  });
  if(drafts.some((t,i)=>t.kind!==pair[i].kind||Math.abs(t.f[3]-pair[i].width)>.0001))throw Error("比較する切り口が異なります。");
  return {index,pair,votes,other,source,drafts,hand:h,original:drafts.map(d=>d.original),generated:drafts.map(d=>d.generated)};
}
function shiftedEnd(where,from){
  const a=where.end,b=from.end;
  const dx=(a[0]+a.at(-2)-b[0]-b.at(-2))*.5,dy=(a[1]+a.at(-1)-b[1]-b.at(-1))*.5;
  const arc=transformArc(b,(x,y)=>[x+dx,y+dy]);
  arc[0]=a[0];arc[1]=a[1];
  arc[arc.length-2]=a.at(-2);arc[arc.length-1]=a.at(-1);
  return arc;
}
// A diagnostic of the displayed cubic, including interior extrema.
// Use the top shoulder for the serif and the left shoulder for the hook.
function twinExtent(p,kind){
  const axis=kind===0?1:0;
  let from=p[axis],low=from;
  for(let j=2;j<p.length;){
    const n=p[j++],to=p[j+2*(n-1)+axis];
    low=Math.min(low,to);
    if(n===3){
      const b=p[j+axis],c=p[j+2+axis];
      const A=-from+3*b-3*c+to,B=2*(from-2*b+c),C=b-from;
      const q=B*B-4*A*C;
      const roots=Math.abs(A)<1e-12?(B?[-C/B]:[]):q>=0?[(-B+Math.sqrt(q))/(2*A),(-B-Math.sqrt(q))/(2*A)]:[];
      for(const t of roots)if(t>0&&t<1){
        const u=1-t;
        low=Math.min(low,u*u*u*from+3*u*u*t*b+3*u*t*t*c+t*t*t*to);
      }
    }
    from=to;j+=2*n;
  }
  return Math.min(p[axis],from)-low;
}
function registerTwin(end){
  const x=(end[0]+end.at(-2))*.5,y=(end[1]+end.at(-1))*.5;
  return transformArc(end,(a,b)=>[a-x,b-y]);
}
function twinFrame(items){
  return frame(bounds(items.map(t=>registerTwin(t.end)),12),1.7);
}
function twinArt(items,flip,red,zoom){
  return items.map((node,k)=>{
    const end=flip?shiftedEnd(node,items[1-k]):node.end;
    if(zoom){
      return svgBox(inkPath([registerTwin(end)],red?"var(--red)":"currentColor"),zoom);
    }
    const paths=node.parts.map(({main,end:old},j)=>joined(main,j===node.layer?end:old));
    return svgBox(inkPath(paths)+(red?inkPath([end],"var(--red)"):""));
  }).join("");
}
function twinCard(head,note,items,flip,color,axis,pair=null){
  const amount=pair?'<div class="twinMeasure">'+items.map((node,k)=>{
    const path=flip?shiftedEnd(node,items[1-k]):node.end;
    const t=pair[k];
    return '<span>'+t.c+'　'+twinExtent(path,t.kind).toFixed(1)+'</span>';
  }).join("")+'</div>':"";
  return '<figure class="twinCard"><figcaption><strong>'+head+'</strong><span>'+note+'</span></figcaption>'+
    '<div class="twinGlyphs">'+twinArt(items,flip,color,false)+'</div><div class="twinZoom">'+twinArt(items,flip,color,axis)+'</div>'+amount+'</figure>';
}
function startTwins(){
  const begin=$("twinStart"),board=$("twinBoard"),menu=$("twinName"),mode=$("twinFilter");
  const label=$("twinLabel"),pane=$("twinView"),msg=$("twinStatus"),out=$("twinReadout");
  $("exchange").hidden=false;
  const style=$("twinStyle");
  if(tipsData.portfolio)$("twinCounts").textContent="「手本を移す」では、元の組み合わせが近いのは67組です。";
  let pair,selection,run=0,quiz=false,flipped=false,asked=false,random=0;
  function setQuestion(){
    asked=false;flipped=false;random=randomWord()%2;
  }
  function draw(){
    if(!pair)return;
    const p=pair,ink=$("twinRed").checked;
    const role=p.pair[0].kind===3?"縦はね":"横画の右端";
    label.textContent=p.pair.map(t=>t.c).join(" ・ ")+"　"+role+"　／　"+p.hand.name;
    msg.textContent="";
    out.replaceChildren();
    pane.classList.toggle("quiz",quiz);
    $("twinQuiz").textContent=quiz?"生成案と比べる":"活字を当てる";
    if(quiz){
      const choice=n=>asked?(n===random?"元の組み方":"筆端を交換"):"";
      const axis=twinFrame(p.source);
      pane.innerHTML=twinCard("A",choice(0),p.source,random===1,ink,axis)+twinCard("B",choice(1),p.source,random===0,ink,axis);
      if(!asked){
        out.innerHTML='<div class="row tools"><b>元の活字はどちら？</b><button>A</button><button>B</button><button>差がわからない</button></div><span class="fine">片方は同じ書体の筆端を左右で交換しました。回答は記録も送信もしません。</span>';
        for(const [j,b] of Array.from(out.querySelectorAll("button")).entries()){
          b.onclick=()=>{
            asked=true;draw();
            const answer=["A","B"][random];
            out.querySelector("span").textContent=(j===2?"":j===random?"正解です。":"反対でした。")+"元の活字は"+answer+"です。";
          };
        }
      }else{
        out.innerHTML='<div class="row tools"><span></span><button id="twinShow">生成案も見る</button><button id="twinMore">次の組へ</button></div>';
        out.querySelector("span").textContent="元の活字は"+["A","B"][random]+"です。";
        $("twinShow").onclick=()=>{quiz=false;draw()};
        $("twinMore").onclick=()=>move(1);
      }
      return;
    }
    const axis=twinFrame([...p.source,...p.original,...p.generated]);
    const fig=(head,note,t,flip=false)=>twinCard(head,note,t,flip,ink,axis,p.pair);
    const dimension=p.pair[0].kind===3?"左への張り出し":"上への張り出し";
    const caption=document.createElement("span");
    caption.className="fine";caption.textContent="下の値は切り口の縁から"+dimension+"（全角1,000）";
    label.append(caption);
    const width=x=>"幅 "+(Math.round(x*10)/10);
    const kw=width(p.pair[0].width);
    pane.innerHTML=fig("元のKAGE",kw,p.original)+fig(flipped?"生成案を交換":"生成案",kw,p.generated,flipped)+fig("実際の活字",width(p.pair[0].cut[3]),p.source);
    const result=p.other?p.votes.transfer:p.votes["echo-long"];
    const answer=v=>v>0?"元の組み合わせ":v<0?"入れ替えた組み合わせ":"どちらも同じ";
    const hint=p.votes.kage?"KAGEにも違いがありました。":"KAGEでは二つの筆端がほぼ同じです。";
    out.innerHTML='<div class="row tools"><button id="twinFlip"></button><span></span></div><p class="fine"></p>';
    $("twinFlip").textContent=flipped?"生成案を元に戻す":"生成案の筆端を交換";
    $("twinFlip").setAttribute("aria-pressed",String(flipped));
    $("twinFlip").onclick=()=>{flipped=!flipped;draw();$("twinFlip").focus({preventScroll:true})};
    const after=p.other?p.votes.afterTransfer:p.votes.curve;
    out.querySelector("span").textContent="活字に近いのは、曲線化前は「"+answer(result)+"」"+
      (after===undefined?"。":after===result?"。曲線化後も同じ判定です。":"、曲線化後は「"+answer(after)+"」です。");
    out.querySelector("p").textContent=hint+(flipped?" 生成案だけ左右の筆端を取り替えました。":" 生成案はKAGEの一か所だけを変更しています。");
  }
  async function show(){
    const current=++run;
    setQuestion();pair=null;
    pane.replaceChildren();label.textContent="";out.replaceChildren();msg.textContent="2字を読み込んでいます…";
    try{
      const item=await twinSet(Number(menu.value),style.value==="transfer");
      if(current!==run)return;
      pair=item;draw();
    }catch(e){
      if(current===run)msg.textContent="比較できません。 "+e.message;
    }
  }
  async function options(){
    const {records}=await twoLetters();
    const previous=menu.value;
    style.hidden=records[0].votes.transfer===undefined;
    const other=style.value==="transfer";
    const before=other?"transfer":"echo-long";
    const after=other?"afterTransfer":"curve";
    const count=test=>records.filter(({votes})=>test(votes)).length;
    const change=count(v=>v[after]!==undefined&&v[after]!==v[before]);
    const curve=mode.querySelector('[value="curve"]');
    curve.hidden=!change;
    if(!change&&mode.value==="curve")mode.value="all";
    curve.textContent="曲線化で判定が変わる "+change+"組";
    mode.querySelector('[value="miss"]').textContent="入れ替えが近い "+count(v=>v[before]<0)+"組";
    mode.querySelector('[value="hit"]').textContent="元の対応が近い "+count(v=>v[before]>0)+"組";
    const choice=mode.value;
    selection=records.flatMap(({pair,votes},n)=>{
      if(choice==="all"||choice===String(pair[0].kind)||choice==="miss"&&votes[before]<0||
        choice==="hit"&&votes[before]>0||choice==="base"&&votes.kage!==0||
        choice==="curve"&&votes[after]!==votes[before])return [n];
      return [];
    });
    menu.replaceChildren();
    for(const n of selection){
      const r=records[n];
      menu.append(new Option(String(n+1).padStart(2,"0")+"　"+r.pair.map(t=>t.c).join("・"),String(n)));
    }
    if(previous!==""&&selection.includes(+previous)&&choice!=="curve")menu.value=previous;
    return show();
  }
  function move(delta){
    menu.selectedIndex=(menu.selectedIndex+delta+selection.length)%selection.length;show();
  }
  async function open(){
    begin.disabled=true;
    try{
      await twoLetters();board.hidden=false;
      await options();
      begin.hidden=true;
      board.scrollIntoView({block:"nearest"});
    }catch(e){begin.textContent="もう一度開く";notice(e.message)}
    finally{begin.disabled=false}
  }
  begin.onclick=open;
  menu.onchange=show;mode.onchange=options;style.onchange=options;
  $("twinPrev").onclick=()=>move(-1);
  $("twinNext").onclick=()=>move(1);
  $("twinRed").onchange=draw;
  $("twinQuiz").onclick=()=>{quiz=!quiz;setQuestion();draw()};
  function visit(){
    if(location.hash!=="#exchange")return;
    $("exchange").scrollIntoView({block:"start"});
    if(!begin.hidden&&!begin.disabled)open();
  }
  addEventListener("hashchange",visit);
  requestAnimationFrame(visit);
}
