
// One immutable design state can supply proof text, alternatives, enlarged
// per-glyph views, and the hidden OpenType substitutes in the same order.
function prepareHand(data,studio,samples){
  return {plan:studio.study(samples),pens:studio.tips.collect(samples)};
}
function defaults(){
  return {method:"separate",design:[0,0,0,0,0],guard:1,white:0,adjust:true,
    kind:"synth",amount:1,mode:"average",manual:{},locks:{},touches:{},pinned:{}};
}
function freezeRow(row){
  const {c,k,r,x,b,holes}=row;
  return {c,k,r:Array.from(r),x:Array.from(x),b,holes};
}
function useDrawing(row){
  return {...row,x:Float64Array.from(row.x),locked:true};
}
function controlledTips(tips,bank,cmds){
  const out={};
  for(const item of cmds){
    const distances=tips.map(t=>squareDist(t.base,item.base)+10*squareDist(t.axis,item.axis));
    const best=Math.min(...distances);
    if(best>9)continue;
    const j=distances.indexOf(best);
    if(typeof item.pick==="string"){out[j]=item.pick;continue}
    const d=bank.map(t=>t.c===item.pick.c?squareDist(t.tip,item.pick.tip):Infinity);
    const nearest=Math.min(...d);
    if(nearest<4)out[j]=d.indexOf(nearest);
  }
  return out;
}
function generatePage(data,studio,hand,config,imported){
  const {plan,pens}=hand,settings={...defaults(),...config};
  const {manual,locks,pinned,touches,amount,kind}=settings;
  const order=studio.rank(plan,settings.method,manual);
  const cache=new Map(),alternates=new Map(),other=new Map(),seq={};
  for(const row of data.font.hidden)if(row[0]==="seq")seq[row[1]]=true;
  for(const {cp,points} of imported?.rows??[]){
    other.set(String.fromCodePoint(cp),{...fromTaggedCurve(String.fromCodePoint(cp),points),imported:true});
  }
  const choice=c=>manual[c]??order[c].indexOf(Math.max(...order[c]));
  function shape(c,k=choice(c)){
    const id=c+k;
    if(!alternates.has(id)){
      if(locks[c]&&k===locks[c].k){
        alternates.set(id,useDrawing(locks[c]));
      }else{
        const options=pinned[c]?{...settings,...pinned[c]}:settings;
        let row=studio.make(plan,c,k,options);
        if(!row.clean)throw Error(c+" が交差します。別形か太さを調整してください。");
        const power=options.amount??amount;
        if(data.kana.includes(c)||"ゐゑヰヱ".includes(c)){
          const mode=options.kind??kind;
          const commands=touches[id];
          let hints={};
          if(commands?.length){
            const probe=studio.tips.apply(row,pens,mode,0);
            hints=controlledTips(probe.tips,pens.bank,commands);
          }
          row=studio.tips.apply(row,pens,mode,power,hints);
        }
        alternates.set(id,row);
      }
    }
    return alternates.get(id);
  }
  function resolve(c,vert=false){
    if(other.has(c))return other.get(c);
    if(c==="　"||c===" ")return {c,x:vector(0),r:[],b:0,holes:0};
    if(vert&&data.vertical[c])return {...shape(data.vertical[c]),c,derived:c};
    if(data.forms[c])return shape(c);
    if(data.small[c]){
      const sign="small"+c;
      if(!cache.has(sign))cache.set(sign,studio.parts.small(c,shape(data.small[c])));
      return cache.get(sign)[vert?1:0];
    }
    if(data.voiced.includes(c)||seq[c]){
      const {base,piece}=studio.parts.recipe(c);
      return studio.parts.voice(c,get(base,vert),shape(piece),plan,settings.mode);
    }
    if("゛゜\u3099\u309a".includes(c)){
      const target=c==="゛"||c==="\u3099"?"づ":"ぺ",stamp=shape(data.floating[target]);
      const x=stamp.x.slice();
      if(c==="\u3099"||c==="\u309a")for(let i=0;i<x.length;i+=2)x[i]-=128;
      return {...stamp,c,x};
    }
    return null;
  }
  function get(c,vert=false){
    const key=(vert?"v":"h")+c;
    if(!cache.has(key))cache.set(key,resolve(c,vert));
    return cache.get(key);
  }
  function alternative(c,j){
    const main=choice(c);
    const byScore=Array.from(order[c].keys()).filter(i=>i!==main).sort((a,b)=>order[c][b]-order[c][a]);
    return shape(c,byScore[j-1]);
  }
  const nextFrame=()=>new Promise(done=>setTimeout(done,0));
  async function complete(progress=()=>{}){
    const rows=[],retained=[],letters=Array.from(data.font.cmap);
    const end=letters.length+data.font.hidden.length;
    let last=performance.now();
    async function add(row){
      if(!row)throw Error("書き出す文字の輪郭がありません。");
      rows.push(row);
      if(performance.now()-last>36){
        progress(rows.length,end);
        await nextFrame();last=performance.now();
      }
    }
    for(const c of letters)await add(get(c));
    for(const [type,c,k] of data.font.hidden){
      if(type==="alt"){
        try{await add(alternative(c,k))}
        catch(e){
          // An unstable, unselected candidate must not destroy the whole
          // font. Keep its slot and report the repeated default visibly.
          if(!String(e.message).includes("交差"))throw e;
          retained.push(c);await add(get(c));
        }
      }else await add(get(c,type==="vert"||type==="seqVert"));
    }
    progress(end,end);
    return {rows,retained,imports:Array.from(other.values())};
  }
  async function font(progress){
    const table=await complete(progress);
    return {...table,...proofFont(data.font,table.rows,table.imports,data.authors)};
  }
  return {hand,order,choice,shape,get,alternative,other,complete,font,settings};
}
