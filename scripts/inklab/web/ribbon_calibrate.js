
// Only if the primary form would otherwise fail. Keep its component count
// and its controls. Never substitute a better-behaved different character.
function rRecover(plan,c,k,options,failure){
  const mean=packed.average[packed.letters.indexOf(c)];
  function attempt(amount){
    const target=plan.goal[c].map((x,i)=>mean[i]+amount*(x-mean[i]));
    const reduced={...plan,goal:{...plan.goal,[c]:target},
      ratio:{...plan.ratio,[c]:amount*plan.ratio[c]}};
    try{
      const row=studio.make(reduced,c,k,{...options,guard:3});
      if(row.clean&&penMotion.writer.valid(row,row.x)){
        return {...row,recovered:amount,clipped:true};
      }
    }catch(e){if(!String(e.message).includes("傾き"))throw e}
    return null;
  }
  let last=1;
  for(const p of [1,.96,.9,.8,.65,.45,.2,0]){
    let r=attempt(p);
    if(r){
      let lo=p,hi=last;
      for(let j=0;j<5&&hi-lo>.002;j++){
        const q=(lo+hi)/2,t=attempt(q);
        if(t){r=t;lo=q}else hi=q;
      }
      return r;
    }
    last=p;
  }
  throw failure;
}
function rSafeDraft(plan,c,k,options,primary){
  let error;
  try{
    const row=studio.make(plan,c,k,options);
    if(row.clean)return row;
    error=Error(c+" が交差します。別形か太さを調整してください。");
  }catch(e){
    if(!String(e.message).includes("傾き"))throw e;
    error=e;
  }
  if(!primary)throw error;
  return rRecover(plan,c,k,options,error);
}
function rRecovery(row){
  return row.recovered===1?"交差を防ぐため線を保護":"交差を防ぐため手本の推定値を "+rPercent(row.recovered)+" に制限";
}

function checkPlans(){
  const titles={draft:"初稿を使う",main:"標準",soft:"全体を控えめに",brush:"太さだけ",motion:"走りを中心に",
    layout:"配置だけ",still:"配置を保つ",half:"配置を半分に",push:"配置を強めに",
    gentle:"全体をやや弱く",adjust:"配置を優先"};
  return Object.entries(rFitModes).map(([k,options])=>({k,name:titles[k],settings:{...rDesign(),...options}}));
}
function checkRating(ink,sample){
  let min=0,max=0;
  for(let j=0;j<ink.length;j++){
    const a=ink[j],b=sample[j]/255;
    min+=Math.min(a,b);max+=Math.max(a,b);
  }
  return min/Math.max(1,max);
}
function checkOne(t,candidates,answer){
  const {before,requests,tip}=t.analysis;
  return candidates.map(({settings},i)=>{
    const row=i===0?before:i===1?t:penMotion.writer.write(before,requests,tip,settings).row;
    const ink=shapeMask(studio.ops,row).ink;
    return {score:checkRating(ink,answer),ink:Uint8Array.from(ink,x=>clampValue(Math.round(x*255),0,255))};
  });
}
function checkRank(plans,support){
  const n=support.length;
  if(n<2)throw Error("比較できるかなが2字以上必要です。手本を追加してください。");
  const ranking=plans.map((plan,j)=>{
    const values=support.map(s=>s.readings[j].score);
    const score=sumOf(values)/n;
    const delta=values.map((v,k)=>v-support[k].readings[1].score);
    const difference=sumOf(delta)/n;
    const scatter=Math.sqrt(sumOf(delta.map(x=>(x-difference)**2))/(n*(n-1)));
    return {plan,j,score,difference,scatter,margin:difference-scatter};
  });
  const order=ranking.slice().sort((a,b)=>b.margin-a.margin||a.j-b.j);
  const best=order[0].margin>1e-12?order[0].j:1;
  return {ranking,order,best};
}
async function checkSheet(samples,tick){
  const letters=Object.keys(samples).filter(c=>packed.kana.includes(c));
  if(letters.length<2)throw Error("手本のかなを2字以上にしてください。漢字だけの組み合わせは比較できません。");
  const plans=checkPlans(),skipped=[],support=[];
  let completed=0;
  await tick(completed,letters.length);
  for(let group=0;group<4;group++){
    const hidden=letters.filter((_,j)=>j%4===group);
    if(!hidden.length)continue;
    const remaining=Object.fromEntries(Object.entries(samples).filter(([c])=>!hidden.includes(c)));
    const hand=prepareHand(packed,studio,remaining);
    const held=generatePage(packed,studio,hand,{strokes:rDesign()});
    for(const c of hidden){
      if(Object.hasOwn(remaining,c))throw Error("手本を取り除けませんでした。");
      try{
        const row=held.get(c);
        if(row.recovered!=null)skipped.push(c);
        else support.push({c,group,readings:checkOne(row,plans,samples[c])});
      }catch(e){
        if(!/交差|傾き/.test(e.message))throw e;
        skipped.push(c);
      }
      await tick(++completed,letters.length);
    }
  }
  support.sort((a,b)=>letters.indexOf(a.c)-letters.indexOf(b.c));
  return {samples,skipped,support,...checkRank(plans,support)};
}
