
// Separate the choice of allograph from the design of its bowl, ink
// and ends. Slider tracking refreshes one letter first, then the proofs.
let gesture=null;
const meters=[["太さ","weight"],["大きさ","sizeAxis"],["抑揚","stress"],
  ["左右","horizontal"],["上下","vertical"],["白の広さ","white"],["筆端","amount"]];
function meterValue(cfg,i){
  return Math.round(100*(i<5?cfg.design[i]:i===5?cfg.white/.36:cfg.amount));
}
function putMeter(cfg,i,v){
  if(i<5)cfg.design[i]=v/100;
  else if(i===5)cfg.white=v*.0036;
  else cfg.amount=v/100;
}
const meterText=(i,v)=>i===6?v+"%":(v>0?"+":"")+v;
function renderAxes(){
  const panel=el("axes"),target=scope==="all"?focusState():localPlan();
  const disabled=scope==="one"&&!!focusState().locks[letter];
  let items=[];
  for(const [i,[caption,id]] of meters.entries()){
    const label=tag("label",caption);label.htmlFor=id;
    const input=tag("input");input.type="range";input.min=i===6?0:-100;input.max=100;
    input.id=id;input.value=meterValue(target,i);
    input.disabled=disabled||scope==="one"&&(i===5&&!shown().holes||i===6&&!applicable(letter));
    const text=tag("output",meterText(i,+input.value));
    text.htmlFor=id;text.title="押すと標準値へ";
    text.onclick=()=>{if(!input.disabled)run(()=>revisePage(()=>putMeter(usePlan(),i,i===6?100:0)))};
    input.oninput=()=>{
      if(!gesture)gesture=context();
      const v=+input.value;
      text.textContent=meterText(i,v);
      try{
        const old=planState;
        planState={...old,config:structuredClone(old.config)};
        putMeter(usePlan(),i,v);
        try{install(planState)}catch(e){planState=old;throw e}
        updateStage();
        message(scope==="one"?"この一字の調整値を保持します。":shown().locked||focusState().pinned[letter]?
          "今の字は個別設定中です。ほかの字に変更が反映されます。":"書体全体に反映します。");
      }catch(e){complain(e)}
    };
    input.onchange=input.onblur=()=>{
      if(gesture){
        keep(gesture);gesture=null;
        input.value=meterValue(scope==="one"?localPlan():focusState(),i);
        text.textContent=meterText(i,+input.value);
        run(()=>{renderInspector();renderLine();renderShelf()});
      }
    };
    items.push(group("meter",label,input,text));
  }
  panel.replaceChildren(...items);
  el("useSpace").checked=target.adjust;el("guard").checked=target.guard===3;
  el("useSpace").disabled=el("guard").disabled=disabled;
}
function alternatePanel(panel,row){
  if(row.imported){
    panel.append(tag("h3","取り込んだ輪郭"),tag("p","漢字もこのかなと一緒にフォントへ入ります。漢字を直すには元の編集画面で修正し、もう一度取り込んでください。"));
    return;
  }
  if(!isBody(letter)){
    const base=row.derived&&row.derived!==letter?row.derived:null;
    panel.append(tag("h3",base?"もとの字から設計":"約物と記号"));
    if(base){
      panel.append(tag("p",row.mark?"上部の余白に合わせて点と本体を配置します。もとの字を編集すると、この字にも反映されます。":
        "小書きの黒みと位置は、縦書きと横書きで別々に推定します。"),
        action("「"+base+"」を直す",()=>switchTo(base)));
    }
    panel.append(tag("hr"));voiceControls(panel);return;
  }
  const cfg=focusState(),rank=edition.order[letter],selected=edition.choice(letter);
  const models=options([["separate","線のつながりを優先"],["openings","線の特徴とつながりを両立"],
    ["morph","線の特徴を優先"],["prior","学習書体での頻度を優先"]],cfg.method,
    method=>revisePage((s,x)=>{x.method=method},"候補の選び方を変更しました。"),"strategy");
  models.setAttribute("aria-label","別形の選び方");
  panel.append(models);
  const title=tag("h3",rank.length>1?"「"+letter+"」の候補　"+rank.length+"案":"「"+letter+"」の基本形");
  const auto=action("自動に戻す",()=>revisePage((s,x)=>{
    delete x.locks[letter];delete x.manual[letter];
  },"この字を自動選択に戻しました。"),"link");
  auto.disabled=cfg.manual[letter]==null&&!row.locked;
  panel.append(group("links",title,auto));
  const labels=Array.from(rank,v=>Math.floor(v*100));
  const residues=Array.from(rank.keys()).sort((a,b)=>(rank[b]*100-labels[b])-(rank[a]*100-labels[a]));
  for(const k of residues.slice(0,100-sumOf(labels)))labels[k]++;
  const designs=group("glyphOptions");
  for(const i of Array.from(rank.keys()).sort((a,b)=>rank[b]-rank[a])){
    const btn=action("",()=>{
      if(i===selected&&cfg.manual[letter]===i)return;
      contact=knot=0;
      revisePage((s,x)=>{x.manual[letter]=i;delete x.locks[letter]},
        "「"+letter+"」の別形を指定しました。関係する字の候補にも反映されます。");
    });
    const [b,h]=packed.forms[letter][i].signature;
    const info=b+"画群・"+h+"穴";
    btn.title=info;btn.setAttribute("aria-label",letter+" 第"+(i+1)+"案、"+info);
    btn.dataset.form=i;
    active(btn,i===selected);
    try{btn.append(glyph(edition.shape(letter,i)))}
    catch{btn.disabled=true;btn.append(tag("span","要調整"))}
    btn.append(tag("span",labels[i]+"%"),tag("span",b+"組・"+h+"穴"));
    designs.append(btn);
  }
  panel.append(designs,tag("p",rank.length===1?"この字の輪郭は一種類です。別形のある字を下から選べます。":
    "数字は候補の重みです。黒がつながった部分の数と、その内側の穴の数を併記しています。"));
  const related=applicable(letter)?"きさふりはめれんねヌシツ":"さぬふり";
  const choices=Array.from(related).filter(c=>c!==letter&&packed.forms[c]?.length>1).slice(0,4);
  const near=group("near");
  for(const c of choices){
    const b=action("",()=>switchTo(c));
    b.title=c;b.setAttribute("aria-label",c+" の別形");
    try{b.append(glyph(edition.get(c)))}catch{b.append(c)}
    near.append(b);
  }
  panel.append(tag("hr"),tag("h3","別形のある字"),near,tag("hr"));
  if(row.locked)panel.append(tag("p","輪郭を固定しています。別の案を選ぶと固定を解除します。"));
  else if(applicable(letter)){
    const count=row.tips?.length??0;
    panel.append(group("links",tag("h3","筆端を調べる"),action(count+" か所 →",()=>openMode("tip"),"link")),
      tag("p",count?"横画や払いの先で、どの手本が使われたかを見られます。":"短い筆端が見つかりません。制御点を直接調整できます。"));
  }else voiceControls(panel);
}
function voiceControls(panel){
  const sel=options([["average","字ごとの平均配置"],["match","書体と空きから推定"],["paste","接触だけ避ける"]],
    focusState().mode,kind=>revisePage((s,x)=>{x.mode=kind}),"voices");
  sel.setAttribute("aria-label","濁点・半濁点の配置");
  panel.append(tag("h3","濁点と半濁点"),sel,tag("p","線との接触を避けるよう最小限の余白を残します。"));
}
function openMode(next){
  mode=next;render(false);
  message(next==="tip"?"輪郭上の丸印を押して、参照した手本と置き方を確かめます。":
    next==="edit"?"緑の点が輪郭上の節、朱色の点が曲線のハンドルです。":"異なるつなぎ方の候補から一つを選べます。");
}
function renderInspector(){
  const panel=el("panel");panel.replaceChildren();
  const row=shown();
  if(mode==="form")alternatePanel(panel,row);
  if(mode==="tip")showTips(panel,row);
  if(mode==="edit")showHandles(panel,row);
}


function tipOverlay(row){
  const layer=el("accentLayer"),tips=row.tips||[];
  for(const [id,t] of tips.entries()){
    const sel=id===contact;
    if(sel){
      const [x,y]=t.base;
      const path=(t.preview||traceCap(t)).map(([a,b])=>a+" "+b).join(" ");
      layer.append(icon("polyline",{points:path,fill:"none",stroke:"#ce5832","stroke-width":1.1,"stroke-linecap":"round"}));
      layer.append(icon("circle",{cx:x,cy:y,r:t.size*.95+2,fill:"none",stroke:"#c05330","stroke-width":.35,"stroke-dasharray":"1.5 1"}));
    }
    const [x,y]=t.tip;
    const group=icon("g",{"data-tip":id});
    group.append(icon("circle",{cx:x,cy:y,r:sel?2.2:1.55,stroke:"#fffefa","stroke-width":.52,
      fill:sel?"#c84d25":row.used.includes(id)?"#0b8e7f":"#697d7f"}));
    group.append(icon("circle",{cx:x,cy:y,r:4.2,fill:"transparent"}));layer.append(group);
  }
}
function selectEnd(i){
  const n=shown().tips.length;
  if(!n)return;
  contact=(i+n)%n;updateStage();renderInspector();
}
function previewEnd(t,source,row,caption){
  const fig=tag("figure");
  const center=addP(t.base,timesP(t.axis,t.size*.55)),size=t.size*2.9;
  const box=[center[0]-size/2,center[1]-size/2,size,size].join(" ");
  const view=glyph(source,box);
  if(row) {
    const line=row.map(v=>v.join(",")).join(" ");
    view.append(icon("polyline",{points:line,fill:"none",stroke:"#c24f2b","stroke-width":size*.023,"stroke-linejoin":"round"}));
  }
  fig.append(view,tag("figcaption",caption));return fig;
}
function chooseSource(pick){
  const row=shown(),t=row.tips[contact],key=letter+row.k;
  revisePage((s,x)=>{
    const rest=(x.touches[key]??[]).filter(a=>squareDist(a.base,t.base)>3||squareDist(a.axis,t.axis)>.28);
    if(pick!==null)rest.push({base:t.base,axis:t.axis,pick});
    if(rest.length)x.touches[key]=rest;else delete x.touches[key];
  });
  const did=shown().tips?.[contact]?.action;
  message(did==="blocked"?"交差や接続を避けるため、元の端を残しました。":
    did==="skip"&&pick&&pick!=="off"?"「筆端」の量を確認してください。":
    pick===null?"推定に戻しました。":pick==="off"?"この一か所を元の輪郭に戻しました。":"この一か所に選択を反映しました。");
}
function showTips(panel,row){
  const order=reference.hand.pens.bank,tip=row.tips?.[contact],count=row.tips?.length??0;
  if(!tip){
    panel.append(tag("p","この字に交換できる筆端は見つかりません。"),
      action("「さ」で試す",()=>{switchTo("さ");openMode("tip")}));
    return;
  }
  const selector=options([["synth","手本から筆端を生成"],["plain","手本の形を重ねて推定"]],
    (scope==="one"?localPlan():focusState()).kind,
    kind=>revisePage(()=>{usePlan().kind=kind}),"penModel");
  selector.setAttribute("aria-label","筆端の計算法");
  panel.append(selector);
  const label=({learned:"推定",direct:"個別指定",blocked:"交差を回避",skip:"元のまま"})[tip.action];
  panel.append(group("links",action("‹",()=>selectEnd(contact-1),"step"),tag("h3",(contact+1)+" / "+count+"　"+label),action("›",()=>selectEnd(contact+1),"step")));
  const ink=tip.preview||traceCap(tip);
  panel.append(group("tipCard",previewEnd(tip,row.original,null,"変更前"),previewEnd(tip,row,ink,"現在")));
  const choose=group("menu",action("元のまま",()=>chooseSource("off")),action("採用",()=>chooseSource("on")),action("自動",()=>chooseSource(null)));
  panel.append(choose);
  const ids=Array.from(order.keys()).filter(i=>order[i].c!==letter).sort((a,b)=>tip.w[b]-tip.w[a]);
  if(!ids.length){
    panel.append(tag("p","ほかのかなを手本に加えると、移せる筆端を提案します。"));
    return;
  }
  const tiles=group("sourceGrid");
  for(const i of ids.slice(0,4)){
    const a=order[i],canvas=sampleCanvas(reference.samples[a.c]);
    const ctx=canvas.getContext("2d");
    ctx.strokeStyle="#d64415";ctx.lineWidth=4;
    ctx.beginPath();ctx.arc(a.tip[0],a.tip[1],Math.max(9,.75*a.size),0,2*Math.PI);ctx.stroke();
    const pct=(tip.w[i]*100).toFixed(1)+"%";
    const btn=action("",()=>chooseSource({c:a.c,tip:a.tip}));
    btn.setAttribute("aria-label",a.c+" の筆端を採用 "+pct);
    btn.append(canvas,tag("span",pct));btn.dataset.source=i;tiles.append(btn);
  }
  panel.append(tag("h3","参照した筆端"),tiles,
    tag("p","数字は推定時の重み。見本を押すと、その端だけを使います。同じ文字の手本は除いています。"));
}

let keepDirection=true;
function mate(row,i){
  let first=0;
  for(const n of row.r){
    if(i<first+n)return i===first?first+n-1:i-1;
    first+=n;
  }
  throw Error("節の番号が範囲外です。");
}
function handleOverlay(row){
  const layer=el("editLayer"),x=row.x,n=x.length/6;
  const a=knot*6,b=mate(row,knot)*6+4;
  const ctrl=(j,focus,kind)=>{
    const dot=icon("circle",{cx:x[j],cy:x[j+1],r:focus?1.2:.72,fill:kind?"#c2522c":focus?"#00554c":"#378a80",
      stroke:"white","stroke-width":.28,"data-knot":j});
    layer.append(dot);
  };
  layer.append(icon("polyline",{points:[getP(x,b),getP(x,a),getP(x,a+2)].map(s=>s.join(",")).join(" "),
    fill:"none",stroke:"#b74526","stroke-width":.32}));
  for(let i=0;i<n;i++)if(i!==knot)ctrl(i*6,false,false);
  ctrl(a,true,false);ctrl(b,true,true);ctrl(a+2,true,true);
}
function showHandles(panel,row){
  const n=row.x.length/6;
  const select=i=>{knot=(i+n)%n;updateStage();renderInspector()};
  panel.append(group("links",action("‹",()=>select(knot-1),"step"),
    tag("h3","節 "+(knot+1)+" / "+n),action("›",()=>select(knot+1),"step")));
  const x=row.x,k=knot*6,b=mate(row,knot)*6+4;
  const [a,y]=getP(x,k);
  const box=[a-13,y-13,26,26];
  const view=glyph(row,box.join(" "));
  view.setAttribute("style","display:block;height:148px;width:100%;background:#f6f4ee;color:#4a5a55");
  view.append(icon("polyline",{points:[getP(x,b),getP(x,k),getP(x,k+2)].map(p=>p.join(",")).join(" "),stroke:"#ce5d31","stroke-width":.18,fill:"none"}));
  for(const i of [b,k,k+2])view.append(icon("circle",{cx:x[i],cy:x[i+1],r:.52,fill:i===k?"#00776a":"#c9542e",stroke:"white","stroke-width":.13}));
  const pos=v=>(v*1000/128).toFixed(1);
  panel.append(view,tag("p","全角 1,000　左上から X "+pos(a)+"　Y "+pos(y)));
  const lab=tag("label"),check=tag("input");check.type="checkbox";check.checked=keepDirection;
  check.onchange=()=>{keepDirection=check.checked};
  lab.append(check,"滑らかな接線を保つ");panel.append(lab,tag("p","図の緑の節を動かすと、両側のハンドルも動きます。朱の点で曲線の方向を調整します。"));
  const move=(dx,dy)=>commitPoint(row,k,[dx*.128,dy*.128]);
  const arrows=group("menu",action("←",()=>move(-1,0)),action("↑",()=>move(0,-1)),action("↓",()=>move(0,1)),action("→",()=>move(1,0)));
  panel.append(arrows,tag("p","矢印は 1/1,000 字分ずつ移動します。変更するとこの字だけを固定します。"));
  if(row.locked)panel.append(action("手直しを解除して再生成",toggleLock));
}
function revisePoints(row,key,delta){
  const x=row.x.slice();
  const a=knot*6,b=mate(row,knot)*6+4;
  const move=i=>{x[i]+=delta[0];x[i+1]+=delta[1]};
  move(key);
  if(key===a){move(b);move(a+2)}
  else if(keepDirection){
    const alt=key===b?a+2:b;
    const old=subP(getP(row.x,key),getP(row.x,a));
    const side=subP(getP(row.x,alt),getP(row.x,a));
    if(dot(unitP(old),unitP(side))<-.996){
      const z=unitP(subP(getP(x,key),getP(x,a)));
      x[alt]=x[a]-z[0]*lenP(side);x[alt+1]=x[a+1]-z[1]*lenP(side);
    }
  }
  return {...row,x};
}
function commitPoint(row,key,delta){
  const proposal=revisePoints(row,key,delta);
  if(proposal.x.some(v=>v < -48||v>176)||!studio.ops.press(proposal.x,proposal.r,proposal.b)[0]){
    updateStage();renderInspector();
    throw Error("交差や折り返しが生じる移動を取り消しました。");
  }
  revisePage(()=>freeze(proposal),"手直しを固定しました。「固定を解く」で再生成できます。");
}
function sceneCoord(e){
  const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(el("stage").getScreenCTM().inverse());
  return [p.x,p.y];
}
function bindStage(){
  const board=el("stage");
  board.addEventListener("pointerdown",e=>{
    if(!e.isPrimary||e.button!==0||drag)return;
    const target=e.target.closest("[data-tip]");
    if(mode==="tip"&&target){selectEnd(+target.dataset.tip);return}
    if(mode!=="edit")return;
    const row=shown(),x=row.x,begin=sceneCoord(e);
    let key=e.target.dataset.knot!=null?+e.target.dataset.knot:null;
    if(key==null){
      const set=[knot*6+2,mate(row,knot)*6+4,...Array.from({length:x.length/6},(_,i)=>6*i)];
      const distance=set.map(j=>squareDist(getP(x,j),begin));
      const d=Math.min(...distance);
      if(d>(e.pointerType==="touch"?4:2.5))return;
      key=set[distance.indexOf(d)];
    }
    if(!(key%6))knot=key/6;
    drag={key,begin,row,pointer:e.pointerId};
    board.setPointerCapture(e.pointerId);
    updateStage();renderInspector();
  });
  board.onpointermove=e=>{
    if(drag?.pointer!==e.pointerId)return;
    const delta=subP(sceneCoord(e),drag.begin);
    const partial=revisePoints(drag.row,drag.key,delta);
    el("ink").setAttribute("d",cubicD(partial));
    el("editLayer").replaceChildren();handleOverlay(partial);
  };
  board.onpointerup=e=>{
    if(drag?.pointer!==e.pointerId)return;
    const {key,begin,row}=drag;drag=null;
    const delta=subP(sceneCoord(e),begin);
    if(lenP(delta)>.05)run(()=>commitPoint(row,key,delta));else updateStage();
  };
  board.onlostpointercapture=board.onpointercancel=()=>{
    if(drag){drag=null;updateStage()}
  };
}
function toggleLock(){
  const row=shown();
  revisePage((s,x)=>{
    if(row.locked)delete x.locks[letter];
    else freeze(row);
  },row.locked?"固定を解除し、手本から生成しました。":"輪郭を固定しました。書体を調整してもこの字を保ちます。");
}
