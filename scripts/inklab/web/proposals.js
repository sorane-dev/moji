"use strict";
// Only the unedited base drawings have detector evidence.
function currentProposal(s,c){
  const raw=s.imports.get(c),w=engine.review,i=w?.ids.get(c);
  if(i===undefined)return -1;
  const e=w.styles[s.style];
  if(!raw)return e.base[i];
  const t=e.alt.get(c);
  if(raw.length===t.length&&raw.every((v,k)=>v===t[k]))return 1-e.base[i];
  return -1;
}
function reviewLabels(style,c,k){
  const e=engine.review.styles[style];
  if(k===1)return "用例から復元";
  return e.traced.includes(c)?"予測から輪郭化":"部品から合成";
}
function checkFeedback(text,warning=false){
  $("checkFeedback").textContent=text;
  $("checkFeedback").dataset.warn=String(warning);
}
function reviewPaint(id,style,c,k){
  const i=engine.review.ids.get(c),e=engine.review.styles[style];
  const triples=e.base[i]===k?engine.library[style].get(c):e.alt.get(c);
  const coords=[],ends=[],on=[];
  for(let j=0;j<triples.length;j+=3){
    coords.push(triples[j],triples[j+1]);on.push(triples[j+2]&1);
    if(triples[j+2]&2)ends.push(on.length);
  }
  const el=$(id),ctx=context(el),n=el.width;
  el.setAttribute("aria-label",styleName(style)+"の"+c+"　"+reviewLabels(style,c,k));
  ctx.save();ctx.setTransform(1,0,0,1,0,0);
  ctx.fillStyle="white";ctx.fillRect(0,0,n,n);
  const g=n/1080;
  ctx.setTransform(g,0,0,g,40*g,40*g);ctx.fillStyle="#141d1f";
  ctx.fill(new Path2D(pairPath({coords,on,ends})));
  const threshold=+$("checkColor").value;
  if(threshold){
    const at=1024*i+512*k,d=62.5;
    for(let j=0;j<256;j++){
      const missing=e.maps[at+2*j],excess=e.maps[at+2*j+1];
      const q=Math.max(missing,excess);
      if(q<threshold)continue;
      ctx.fillStyle=missing>=excess?"#ff4e13":"#238cfc";
      ctx.globalAlpha=.21+.37*(q-64)/191;
      ctx.fillRect(d*(j%16),d*(j>>4),d,d);
    }
  }
  ctx.restore();
}
function showReview(){
  const w=engine.review;
  if(!w)return;
  const c=chosen(),e=w.styles[mode],i=w.ids.get(c);
  const other=mode==="mincho"?"gothic":"mincho";
  $("lookAgain").hidden=i===undefined;
  $("reviewName").textContent=i===undefined?styleName(mode)+"　"+w.ids.size+"字を見比べる":styleName(mode)+"　"+c+"　原稿を選び直す";
  if(!$("review").open)return;
  if(i===undefined){$("review").open=false;return}
  if($("checkList").dataset.style!==mode){
    const sel=$("checkList");
    sel.replaceChildren(...e.order.map((v,j)=>new Option((j+1)+" / "+e.order.length+"　"+v,v)));
    sel.dataset.style=mode;
    const queue=e.order.slice(0,24);
    $("checkPriority").replaceChildren(...queue.map(x=>button(x,()=>focusOn(x))));
  }
  $("checkList").value=c;
  for(const b of $("checkPriority").children)pressed(b,b.textContent===c);
  $("checkSideTitle").textContent=styleName(other)+"の同じ字";
  $("checkHowMany").textContent="上位24字";
  $("checkLegend").hidden=+$("checkColor").value===0;
  $("checkLeft").textContent=reviewLabels(mode,c,0);
  $("checkRight").textContent=reviewLabels(mode,c,1);
  for(const [key,style,k] of [["A",mode,0],["B",mode,1],["C",other,0],["D",other,1]]){
    reviewPaint("check"+key,style,c,k);
  }
  const current=currentProposal(state,c),initial=e.base[i];
  const count=[...state.hints,...state.locals].filter(h=>h[0]===c).length;
  const warn=count>0||current<0;
  for(const [k,id] of ["useA","useB"].entries()){
    const b=$(id);pressed(b,k===current);
    const isCurrent=k===current;
    b.textContent=isCurrent?(!$("checkAdd").checked||state.line.includes(c)?"使用中":"使用中・見本に追加"):
      (warn?"入れ替える":k===initial?"初めの原稿に戻す":"この原稿を使う");
    b.disabled=isCurrent&&(!$("checkAdd").checked||state.line.includes(c));
  }
  const j=[...engine.book.query].indexOf(c);
  $("fromA").textContent=(initial===0?"初めの原稿　":"")+engine.book.labels[j];
  $("fromB").textContent=(initial===1?"初めの原稿　":"")+"用例　"+e.examples[i];
  if(warn){
    const what=[current<0?"持ち込みの輪郭":"",count?"この字への点の指示"+count+"件":""].filter(Boolean);
    checkFeedback(c+"を入れ替えると"+what.join("と")+"を外します。他の字の指示は残ります。",true);
  }else{
    checkFeedback(c+"　"+styleName(mode)+"で「"+reviewLabels(mode,c,current)+"」を使用中。"+(state.line.includes(c)?"組み見本に入っています。":""));
  }
}
function reviewVisit(word){
  const c=engine.review.ids.has(word)?word:engine.review.styles[mode].order[0];
  if(chosen()!==c)focusOn(c);else showReview();
}
function reviewOpen(){
  $("review").open=true;reviewVisit(chosen());
  $("review").scrollIntoView({block:"start"});
}
function pickProposal(k){
  const c=chosen(),i=engine.review.ids.get(c),e=engine.review.styles[mode];
  if(i===undefined)throw Error("入れ替える原稿を指定してください。");
  const prev=currentProposal(state,c),s=snapshot();
  const line=verifyLine(s,$("line").value);
  s.line=verifyLine(s,line+($("checkAdd").checked&&!line.includes(c)?c:""));
  if(prev!==k){
    s.imports=new Map(state.imports);
    if(k===e.base[i])s.imports.delete(c);
    else s.imports.set(c,e.alt.get(c));
    checkImports(s.imports);
    engine.letter(mode,c,s.imports);
    s.hints=s.hints.filter(h=>h[0]!==c);s.locals=s.locals.filter(h=>h[0]!==c);
  }
  replacePage(s);
  const msg=c+(prev===k?"を組み見本に加えました。":"の原稿を「"+reviewLabels(mode,c,k)+"」に変更しました。");
  message(msg);checkFeedback(msg+"　書体の手本とほかの字への修正はそのまま使います。");
}
function checkImports(m){
  let n=0;
  for(const a of m.values())n+=a.length;
  if(m.size>256||n>500000)throw Error("別の原稿と持ち込みを合計256字、16万点程度までにしてください。");
}
function installReview(){
  if(!engine.review)return;
  $("review").hidden=$("reviewLink").hidden=false;
  on("reviewLink","click",reviewOpen);
  on("lookAgain","click",reviewOpen);
  on("review","toggle",()=>{if($("review").open)reviewVisit(chosen())});
  on("checkList","change",()=>focusOn($("checkList").value));
  for(const [id,d] of [["checkPrev",-1],["checkNext",1]])on(id,"click",()=>{
    const order=engine.review.styles[mode].order;
    focusOn(order[(order.indexOf(chosen())+d+order.length)%order.length]);
  });
  for(const id of ["checkColor","checkAdd"])on(id,"change",showReview);
  on("checkJump","click",()=>$("board").scrollIntoView({block:"center"}));
  on("checkSwitch","click",()=>{
    const c=chosen();begin(mode==="mincho"?"gothic":"mincho");focusOn(c);
    $("review").open=true;showReview();message(styleName(mode)+"に切り替えました。");
  });
  on("useA","click",()=>pickProposal(0));on("useB","click",()=>pickProposal(1));
}
