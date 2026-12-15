
function fitDialog(){
  const dlg=el("checkHand"),cache=new WeakMap();
  let generation=0,result=null,choice=1,index=0;
  const percent=v=>(v*100).toFixed(1)+"%";
  const delta=(v,places=1)=>{
    const t=Math.round(v*100*10**places)/10**places;
    return (t>0?"+":"")+t.toFixed(places);
  };
  const mini=(ink,caption)=>{
    const node=tag("figure");
    node.append(sampleCanvas(ink),tag("figcaption",caption));
    return node;
  };
  function render(){
    const {support,ranking,best,samples}=result;
    const {plan,difference,score}=ranking[choice];
    const {on,axis,brush,layout,straight,release}=plan.settings;
    show("checkDesign",on?
       "走り "+rPercent(axis)+"　太さ "+rPercent(brush)+"　配置 "+rPercent(layout)+
       (straight&&axis?"　直線化":"")+(release?"　終筆":""):
       "全体の画の補正を外します。筆端の推定は残ります。");
    show("checkBase",percent(ranking[1].score));show("checkResult",percent(score));
    show("checkMargin",delta(difference,2)+" pt");
    const dif=support.map(s=>s.readings[choice].score-s.readings[1].score);
    const gain=dif.filter(v=>v>.0005).length,loss=dif.filter(v=>v<-.0005).length;
    show("checkGain",choice===1?"別の設定を選ぶと、標準との違いを各字で比較できます。":
      gain+"字で上昇、"+loss+"字で低下。ほかの字での改善は保証されません。");
    el("checkBest").disabled=choice===best;
    el("checkChoice").value=String(choice);
    const cards=support.map(({c,readings},j)=>{
      const amount=readings[choice].score-readings[1].score;
      const btn=action("",()=>{index=j;render()});
      const label=tag("span",delta(amount));
      label.className=amount>=.0005?"plus":amount<=-.0005?"minus":"";
      btn.append(sampleCanvas(samples[c]),label);active(btn,j===index);
      btn.title=c+"　標準との差 "+delta(amount,2)+" pt";
      btn.setAttribute("aria-label",btn.title);
      return btn;
    });
    el("checkList").replaceChildren(...cards);
    const {c,readings,group:k}=support[index];
    const base=readings[1],proposal=readings[choice];
    show("checkGroup",c+"　組 "+(k+1));
    el("checkSample").replaceChildren(mini(samples[c],"手本"),
      mini(base.ink,"標準 "+percent(base.score)),mini(proposal.ink,"選択 "+percent(proposal.score)));
    const omitted=Object.keys(samples).filter(c=>packed.kana.includes(c)).filter((_,j)=>j%4===k).join("");
    el("checkTrace").replaceChildren(tag("span","一緒に隠した組　"+omitted),
      tag("span","「"+c+"」の差 "+delta(proposal.score-base.score,2)+" pt"));
  }
  function publish(data){
    result=data;
    const {ranking,best,order,skipped,support}=result;
    choice=best;
    const d=support.map(r=>Math.abs(r.readings[choice].score-r.readings[1].score));
    index=d.indexOf(Math.max(...d));
    el("checkChoice").replaceChildren(...order.map(({plan,j})=>new Option((j===best?"提案　":"")+plan.name,j)));
    show("checkMessage",(best===1?"この手本では標準を保ちます。":
      "手本からの提案は「"+ranking[best].plan.name+"」です。")+
      (skipped.length?"　初稿が不安定な「"+skipped.join("")+"」を除外。":""));
    show("checkCount",support.length+"字を比較");
    el("checkProgress").hidden=true;el("checkBody").hidden=false;
    render();
  }
  async function open(){
    const id=++generation;
    const samples=reference.samples;
    show("checkName",planState.custom?"自分の手本":labels[planState.profile]);
    show("checkCount","");show("checkMessage","描き直しています。閉じると中止します。");
    el("checkBody").hidden=true;
    const progress=el("checkProgress");progress.hidden=false;progress.value=0;
    dlg.showModal();dlg.scrollTop=0;
    if(cache.has(samples)){publish(cache.get(samples));return}
    try{
      const data=await checkSheet(samples,async(n,total)=>{
        show("checkCount",n+" / "+total+" 字");
        progress.value=n/total;
        await new Promise(resolve=>setTimeout(resolve,12));
        if(id!==generation||!dlg.open||reference.samples!==samples)throw Error("中止しました。");
      });
      cache.set(samples,data);
      publish(data);
    }catch(e){
      if(id!==generation||!dlg.open)return;
      progress.hidden=true;show("checkMessage",e.message);
    }
  }
  dlg.onclose=()=>{if(!dlg.open){generation++;result=null}};
  el("checkChoice").onchange=e=>{choice=+e.target.value;render()};
  el("checkBest").onclick=()=>{choice=result.best;render()};
  el("checkApply").onclick=()=>run(()=>{
    if(!result||reference.samples!==result.samples)return;
    const {plan}=result.ranking[choice];
    dlg.close();
    rSet(cfg=>Object.assign(cfg,plan.settings,{changes:cfg.changes}),
      "画の共通設定に「"+plan.name+"」を反映しました。手本を隠す前の全字を使います。");
  });
  el("tryHand").onclick=()=>run(open);
}
fitDialog();
