(() => {
"use strict";
const data=/*DATA*/null;
const $=id=>document.getElementById(id),all=q=>[...document.querySelectorAll(q)];
const text=(k,s)=>{$(k).textContent=s;};
const element=(type,content,cls)=>{
  const v=document.createElement(type);
  if(content!=null)v.textContent=content;
  if(cls)v.className=cls;
  return v;
};
const svgNode=(kind,opts={})=>{
  const v=document.createElementNS("http://www.w3.org/2000/svg",kind);
  for(const [k,s]of Object.entries(opts))v.setAttribute(k,s);
  return v;
};
const press=(obj,yes)=>obj.setAttribute("aria-pressed",yes?"true":"false");
const option=(into,label,value)=>into.add(new Option(label,String(value)));
const step=(select,dir)=>{
  if(!select.length)return;
  select.selectedIndex=(select.selectedIndex+dir+select.length)%select.length;
  select.dispatchEvent(new Event("change"));
};
const jump=(target,value)=>{try{history.replaceState(null,"","#"+target+value);}catch{ /* a local preview may forbid history writes */ }};
const error=e=>{
  text("error","読み込みを完了できません。圧縮データを展開できる新しいブラウザでお試しください。");
  $("error").hidden=false;
  console.error(e);
};
window.addEventListener("unhandledrejection",e=>error(e.reason));
async function unpack(encoded){
  const bytes=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
  const stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
  return new Response(stream).json();
}
function svgBox(label,focus){
  const v=svgNode("svg",{role:"img",viewBox:focus.join(" "),"aria-label":label});
  const t=svgNode("title");t.textContent=label;v.append(t);
  return v;
}
const ids=Object.keys(data.cases);
const styleNames=Object.fromEntries([...$("style").options].map(o=>[o.value,o.textContent]));
const reasonName={iou:"重なり",counter:"内白の数",junction:"接合部",topology:"内白・点の位置"};
const kinds={along:"端点の移動",role:"始筆・終筆の変更",stroke:"一画の置き換え",part_reference:"片方を部品へ",part_copy:"片方だけ組み直す"};
const tags={junction:"接合の切れ",new_counters:"余分な閉じた白",opened_counters:"囲みの切れ",missing_marks:"独立点の欠落"};
const defaultGothic=new Set(["GJ006632","GJ006613","GJ008371","GJ006127","GJ003737","GJ006644","GJ007393"]);
const symbol=name=>String.fromCodePoint(parseInt(name.split("-")[0].slice(1),16));
const fmtIoU=x=>Number(x).toFixed(4);
const comma=x=>x.toLocaleString("ja-JP");
let doc,fmt="ttf",focus=null,onion=false,seq=0;
const tab=()=>Number($("version").value);
const record=()=>doc.choices[tab()];
const key=()=>$("style").value+"/"+(fmt==="ttf"?"ttf":"cff");
const getStyle=()=>doc.frames[$("style").value+"/"+fmt];
const hashDoc=()=>jump(doc.figure,"/"+record().tile+"/"+$("style").value+"/"+fmt+(focus?"/"+focus.join(","):"/all")+(onion?"/diff":""));
const moves=(id,kind)=>kind.startsWith("part_")?doc.choices[id].patch.remove.length+"行":"1画";
const emit=(label,coords,em,asc,path,base=null)=>{
  const image=svgBox(label,coords);
  const shape=(d,fill,opa)=>svgNode("path",{d,transform:"scale("+200/em+") translate(0 "+asc+") scale(1 -1)",fill,"fill-opacity":opa});
  if(base)image.append(shape(base,"#057980",0.68));
  image.append(shape(path,base?"#bb4621":"#10292b",base?0.68:1));
  return image;
};
function caption(p,current){
  const a=p.up.includes(current),b=p.worse.filter(k=>k.startsWith(current+"/"));
  if(b.length)return "要確認　"+b.map(k=>reasonName[k.split("/").at(-1)]).join("・");
  if(a)return "警告が減少";
  return "警告の減少なし";
}
function panel(i,index,title,info,metric,ok=false){
  const div=element("div",null,"tile");
  const [em,asc,...paths]=getStyle();
  const latest=paths[index];
  div.dataset.approved=String(ok);
  const h=element("h4");
  h.append(element("i",String.fromCharCode(65+i)),document.createTextNode(title));
  const pic=element("button",null,"picture"+(focus?" magnified":""));
  pic.setAttribute("aria-label",title+"を"+(focus?"全体表示":"拡大表示"));
  const [x,y,w]=focus||[0,0,200];
  pic.append(emit(title,[x,y,w,w],em,asc,latest,onion&&i?paths[0]:null));
  pic.onclick=e=>{
    if(focus)focus=null;
    else if(!e.detail)focus=doc.focus;
    else{
      const r=pic.getBoundingClientRect(),side=doc.focus[2];
      const bound=z=>Math.min(200-side,Math.max(0,Math.round(z*200-side*.5)));
      focus=[bound((e.clientX-r.left)/r.width),bound((e.clientY-r.top)/r.height),side];
    }
    paint();$("glyphs").children[i].querySelector("button").focus({preventScroll:true});
  };
  const small=element("div",null,"smallest");
  for(const w of [16,24,32])small.append(emit(title+"　"+w+"px相当",[0,0,200,200],em,asc,latest));
  const desc=element("div",null,"caption");
  desc.append(element("strong",info),element("br"));
  if(metric){
    const suffix=caption(metric,key());
    desc.append(element(suffix.startsWith("要")?"em":"span",suffix));
  }else desc.append(document.createTextNode(record().measure.alerts.includes(key())?"元の警告あり":"元の警告なし"));
  div.append(h,pic,small,desc);
  $("glyphs").append(div);
}
function showProof(p){
  const q=p.patch,m=p.measure,c=doc.choices[p.fitIndex];
  const versions=m.worse;
  const caution=[...new Set(versions.map(k=>reasonName[k.split("/").at(-1)]))];
  let heading,why;
  if(p.link){
    const problems=[...new Set(p.link.stable.map(([s,c])=>tags[c]))];
    const hands=new Set(p.link.stable.map(([s])=>s));
    heading="再検査でも"+problems.join("と")+"が改善";
    why=(hands.size>1?"明朝の"+hands.size+"条件":styleNames[[...hands][0]])+"で、同じ位置の改善をTTF・CFFの両方で確認しました。各形式で大きさと描き始めを変えて8回ずつ検査しています。";
    text("status","一画の下書き　／　要目視確認");
  }else if(p.extra?.[0]==="stable"&&q&&q.kind.startsWith("part_")){
    text("status","部品単位の変更　／　保留");
    heading="ゴシックで囲みの警告が改善";
    why="TTF・CFFの両方で、大きさと位置を変えた8通りの検査を通りました。原稿の"+q.remove.length+"行を置き換えるため、編集用の下書きは発行していません。";
  }else{
    text("status","比較のための案　／　保留");
    heading=versions.length?"ほかの条件で"+caution.join("・")+"に注意":!m.seen?"既存の採用条件に届かない案":"安定した改善を確認できない案";
    why=versions.length?"14書体条件のうち"+new Set(versions.map(x=>x.split("/")[0])).size+"条件で新たな警告や基準を超える低下があります。":"原図との重なりの増減だけでは採用を決めません。元からある警告が減るか、ほかの条件で新しく増えないかを確かめます。";
  }
  const local=getStyle();
  const i=tab()+1;
  if(local[2]===local[2+i])why+=" この書体では現行と同じ輪郭です。";
  text("diagnosis",heading);
  text("reason",why);
  text("why","原図との重なり（明朝・128px）　現行 "+fmtIoU(doc.initial)+" ／ 枠 "+fmtIoU(p.affine.iou)+" ／ 画間 "+fmtIoU(c.measure.iou)+(q?" ／ 修正 "+fmtIoU(m.iou):""));
  const edit=$("oneStroke");edit.replaceChildren();
  if(q&&q.remove.length===1&&!q.kind.startsWith("part_")){
    const n=q.remove[0],before=doc.sourceText.split("$")[n];
    edit.append(element("strong","原稿の"+(n+1)+"行目"),element("code",before),document.createTextNode(kinds[q.kind]),element("code",q.insert));
  }else{
    const parts=p.parts.map(symbol).join(" ＋ ");
    edit.append(element("strong","推定した"+(doc.axis?"上下":"左右")+"の部品　"+parts),element("code",p.program.replaceAll("$","\n")),element("small",q?"原稿の"+q.remove.length+"行に関わる変更です。":"部品名は候補です。字の同定には原図の確認が必要です。"));
  }
  $("studio").hidden=!p.link;
  $("studio").removeAttribute("href");
  if(p.link){
    const path=p.link.url;
    if(!/^\/kage-editor\/#import=[A-Za-z0-9_-]+$/.test(path))throw Error("Unexpected draft route");
    $("studio").href=(location.protocol==="file:"?"https://moji.sorane.dev":"")+path;
  }
  text("draftNote",p.link?"元の定義と異なるIDです。共有部品は変更しません。":"保留案はStudioへの導入対象から外しています。");
}
function sourceCode(p){
  const section=$("code");section.replaceChildren();
  const blocks=[["A　いまの原稿",doc.sourceText],["B　部品を配置",p.program],["C　画間を調整",p.after]];
  if(p.patch)blocks.push(["D　原稿の一部を修正",p.patch.kage]);
  else blocks.push(["D　もう一つの候補",doc.choices[1-p.fitIndex].after]);
  for(const [title,src] of blocks){
    const pane=element("section"),head=element("h4",title),code=element("pre",src.split("$").join("$\n"));
    const copy=element("button","コピー");
    copy.onclick=async()=>{
      try{await navigator.clipboard.writeText(src);copy.textContent="コピー済み";}
      catch{const range=document.createRange();range.selectNodeContents(code);const s=getSelection();s.removeAllRanges();s.addRange(range);copy.textContent="選択済み";}
    };
    head.append(copy);pane.append(head,code);section.append(pane);
  }
}
function table(node,labels,rows){
  const head=element("thead"),th=element("tr"),body=element("tbody");
  for(const t of labels){const v=element("th",t);v.scope="col";th.append(v);}
  head.append(th);
  for(const cells of rows){
    const tr=element("tr");
    if(cells[0]===styleNames[$("style").value])tr.dataset.current="true";
    cells.forEach((v,i)=>{const t=element(i?"td":"th",v);if(!i)t.scope="row";tr.append(t);});
    body.append(tr);
  }
  node.replaceChildren(head,body);
}
function compare(p){
  const c=doc.choices[p.fitIndex],d=p.patch?p:doc.choices[1-p.fitIndex];
  const mode=fmt==="ttf"?"ttf":"cff";
  const rows=Object.entries(styleNames).map(([id,name])=>{
    const k=id+"/"+mode,counts=d.measure.counts[k];
    return [name,caption(c.measure,k),caption(d.measure,k),counts[0].join(" / "),counts[1].join(" / ")];
  });
  table($("detail"),["書体 ／ "+mode.toUpperCase(),"C 画間","D "+(p.patch?"一部修正":"別候補"),"D 内白128px","D 内白24px"],rows);
}
function paint(updateHash=true){
  const j=tab(),p=doc.choices[j],q=p.patch,k=p.fitIndex;
  const d=q?p:doc.choices[1-k],l=q?j:1-k;
  $("glyphs").replaceChildren();
  panel(0,0,"いまの原稿",doc.strokes+"本の画",null);
  panel(1,doc.affineStart+k,"部品を配置",p.parts.map(symbol).join(" ＋ "),p.affine);
  panel(2,k+1,"画間を調整",p.after.split("$").length+"本の画",doc.choices[k].measure);
  panel(3,l+1,q?moves(j,q.kind)+"を修正":"別の組み直し",q?kinds[q.kind]:d.parts.map(symbol).join(" ＋ "),d.measure,!!d.link);
  compare(p);sourceCode(p);showProof(p);
  const hint=onion?"重ね表示は青緑が現行、朱が候補。":"";
  text("viewNote",hint+(focus?"図を押すと全体に戻ります。":"見たい場所を押すと4図を同時に拡大します。")+" 下段は輪郭を16・24・32pxで表示。ヒント命令を使う印刷の再現ではありません。");
  press($("zoom"),!!focus);text("zoom",focus?"全体を表示":"細部を拡大");
  press($("onion"),onion);
  all("[data-format]").forEach(v=>press(v,v.dataset.format===fmt));
  if(updateHash)hashDoc();
}
async function openDoc(id,parts=[],setHash=true){
  const ticket=++seq;
  if(!ids.includes(id))id=ids[0];
  const current=await unpack(data.programs[id]);
  if(ticket!==seq)return;
  doc=current;
  $("case").value=id;
  const companion=$("pressLink");
  if(companion){
    const complete=companion.dataset.trials.split(" ").includes(id);
    companion.href="../press/"+(complete?"#"+id:"");
    companion.textContent=complete?"この字を小さく組む":"実寸の比較";
  }
  const [tile,hand,ext,rect,overlay]=parts;
  $("style").value=Object.hasOwn(styleNames,hand)?hand:defaultGothic.has(id)?"gothic":"regular";
  fmt=ext==="otf"?"otf":"ttf";
  const f=(rect||"").split(",").map(Number);
  focus=f.length===3&&f.every(v=>Number.isFinite(v)&&v>=0&&v<=200)&&f[2]>=28?f:null;
  onion=overlay==="diff";
  text("caseTitle",data.cases[id][0]);text("caseNote",data.cases[id][1]);
  $("version").replaceChildren();
  doc.choices.forEach((c,k)=>{
    const title=c.patch?kinds[c.patch.kind]:"画間の調整";
    option($("version"),(k+1)+"　"+title+"（"+(c.link?"下書き":"保留")+"）",k);
  });
  let j=doc.choices.findIndex(p=>p.tile===Number(tile));
  if(j<0)j=doc.choices.findIndex(p=>p.link);
  if(j<0)j=doc.choices.findIndex(p=>p.extra?.[0]==="stable");
  if(j<0)j=doc.choices.findIndex(p=>p.patch);
  $("version").value=String(Math.max(0,j));
  const pos=doc.origin;
  $("original").href=data.reports.docs.docs[0].url+"#page="+pos.page;
  text("where","一覧 "+pos.page+"頁"+(pos.row?"　"+pos.row+"行 "+pos.column+"列":"")+"　"+id);
  paint(setHash);
}
function initParts(){
  for(const id of ids)option($("case"),id+"　"+data.cases[id][0],id);
  $("case").onchange=()=>openDoc($("case").value);
  $("prev").onclick=()=>step($("case"),-1);
  $("next").onclick=()=>step($("case"),1);
  $("zoom").onclick=()=>{focus=focus?null:doc.focus;paint();};
  $("onion").onclick=()=>{onion=!onion;paint();};
  $("style").onchange=$("version").onchange=()=>paint();
  all("[data-format]").forEach(b=>b.onclick=()=>{fmt=b.dataset.format;paint();});
}

let atlas,hand=0,blind=false,indicate=true,visible=[],permutation=[0,1,2],reveal=false;
const names=["現行","固定形","学習した形"];
const captions=["いまのKAGE描画","学習例の中央値","周囲の画と白から予測"];
const storageKey="moji.workshop.v1.enclosure";
let votes=[];
try{const a=JSON.parse(localStorage.getItem(storageKey)||"[]");if(Array.isArray(a))votes=a.filter(r=>[0,1,2,3].includes(r?.picked)&&[0,1].includes(r.hand)).slice(-2000);}catch{/* storage is optional */}
const sample=()=>visible[Number($("site").value)];
const phase=()=>$("plan").value;
function save(){
  try{localStorage.setItem(storageKey,JSON.stringify(votes));}
  catch{text("choiceResult",$("choiceResult").textContent+"　記録はこの画面を閉じるまで有効です。");}
}
function readVotes(){
  text("voteCount","（"+votes.length+"件）");
  text("voteTotals",[0,1].map(h=>{
    const rows=votes.filter(v=>v.hand===h);
    return (h?"平ら":"丸み")+"　"+[...names,"差なし"].map((n,i)=>n+" "+rows.filter(t=>t.picked===i).length).join(" ／ ");
  }).join("　　"));
  $("download").disabled=$("reset").disabled=!votes.length;
  $("confirm").hidden=true;
}
function order(){
  permutation=[0,1,2];
  if(blind)for(let i=2;i>0;i--){
    const j=Math.floor(Math.random()*(i+1));
    [permutation[i],permutation[j]]=[permutation[j],permutation[i]];
  }
  reveal=false;
}
function state(site,type){
  const shape=atlas.letters[site.c],f=shape.corners[site.i];
  const marked=type===0?"Original":f.hands[hand].marker[type-1];
  if(phase()==="after"&&type>0){
    if(!(type===1?shape.fixed:shape.allowed)[hand])return "Held";
  }
  return marked;
}
function showReason(type,tag){
  const reason={Gap:"白を残すため変更を見送り",Unsupported:"対象外の形なので現行を使用",Held:"全巻の選別で元に戻す",Changed:captions[type],Original:captions[0]};
  return reason[tag]||"元の輪郭を使用";
}
function stamp(shape,corner,type,frame,highlight,label){
  const v=svgBox(label,frame),base=shape.paths.slice();
  if(type!==0){
    for(const box of shape.corners){
      box.stems.forEach((index,i)=>{base[index]=box.hands[hand].paths[type-1][i];});
    }
  }
  for(const d of base)v.append(svgNode("path",{d,fill:"#10292b"}));
  if(highlight){
    const [x0,x1]=corner.x;
    v.append(svgNode("rect",{x:Math.max(0,x0-15),y:corner.y-11,width:x1-x0+30,height:33,stroke:"#b44124","stroke-width":"1.1",fill:"none","stroke-dasharray":"3 2"}));
  }
  return v;
}
function markVote(original){
  if(!blind||reveal)return;
  const s=sample();
  votes.push({char:s.c,bar:atlas.letters[s.c].corners[s.i].id,hand,plan:phase(),order:[...permutation],picked:original});
  votes=votes.slice(-2000);
  reveal=true;renderFeet(false);save();readVotes();
  $("advance").focus({preventScroll:true});
}
function renderFeet(push=true){
  const site=sample();
  if(!site)return;
  const after=phase()==="after";
  const group=atlas.summary[hand];
  const stats=after?group.after:group.before;
  const n=group.before.frames;
  const box=atlas.letters[site.c];
  const area=box.corners[site.i];
  const anonymous=blind&&!reveal;
  $("frames").replaceChildren();$("footSummary").replaceChildren();
  $("footSummary").append(element("span",(hand?"BIZ UD明朝":"Noto Serif JP")+"と照合　"+group.before.letters+"字・"+n+"か所"));
  for(const [tag,v]of [["近づいた",stats.better],["同じ",n-stats.better-stats.worse],["離れた",stats.worse]]){
    $("footSummary").append(element("span","　"+tag),element("b",v));
  }
  const [x0,x1]=area.x,span=Math.max(80,x1-x0+36),height=span/2.75;
  const window=[(x0+x1-span)/2,area.y-height*.41,span,height];
  const last=votes.at(-1);
  permutation.forEach((type,k)=>{
    const title=anonymous?"案 "+(k+1):names[type];
    const label=state(site,type);
    // A veto on this pair still allows edits on another enclosure of the same glyph.
    const show=label==="Held"?0:type;
    const tile=element("div",null,"tile"+(blind&&reveal&&last?.picked===type?" chosen":""));
    const titleRow=element("h4");
    titleRow.append(element("i",String.fromCharCode(65+k)),document.createTextNode(title));
    const full=element("div",null,"full"),enlarged=element("div",null,"crop");
    full.append(stamp(box,area,show,[0,0,200,200],indicate,title+"　"+site.c));
    enlarged.append(stamp(box,area,show,window,false,title+"　縦画の先"));
    tile.append(titleRow,full,enlarged);
    if(anonymous){
      const decide=element("button","案"+(k+1)+"を選ぶ","selectDrawing");
      decide.onclick=()=>markVote(type);tile.append(decide);
    }else{
      const cap=element("div",null,"caption");
      cap.append(document.createTextNode(showReason(type,label)));
      if(site.error)cap.append(element("small","平均誤差 "+site.error[show].toFixed(2)));
      tile.append(cap);
    }
    $("frames").append(tile);
  });
  const reading=site.error?{same:"元と同じ",better:"手本に近づいた",worse:"手本から離れた"}[site[phase()]]:"形の観察用。評価の集計とは別の表示です。";
  text("footLegend",anonymous?"書体に合い、自然に見える案を選んでください。順番は毎回入れ替えます。":"下段は選択した囲みの拡大。"+(site.error?" 学習した形は"+reading+"例です。":reading));
  text("choiceResult",blind?(reveal?(last?.picked===3?"差が分からないと記録しました。":names[last.picked]+"を選びました。"):"形の違いがない場合もあります。"):"左と右の張り出し、すぐ下の横画までの白を比べてください。");
  $("voteBar").hidden=!blind;
  $("draw").hidden=reveal;
  $("advance").hidden=!reveal;
  $("footMethod").textContent="この囲みの下の横画は、原稿を展開した"+(area.id+1)+"本目です。"+(hand||!atlas.fixedOwnSelection?"固定形には、学習した形と同じ字の採否を適用しています。":"固定形と学習した形は、それぞれ全巻で採否を決めています。")+" 全巻の選別後は、新しい警告が出た字や異体字の組などで元の形を使います。";
  press($("blind"),blind);press($("showBoxes"),indicate);
  all("[data-hand]").forEach(b=>press(b,Number(b.dataset.hand)===hand));
  if(push)jump("box","/"+hand+"/"+phase()+"/"+$("siteFilter").value+"/"+encodeURIComponent(site.c)+"/"+site.i);
}
function listFeet(c,index=0,push=true){
  const f=$("siteFilter").value;
  visible=f==="sample"?Object.entries(atlas.examples).map(([c,i])=>({c,i})):atlas.sites[hand].filter(v=>f==="all"||(f==="held"?!atlas.letters[v.c].allowed[hand]:v[phase()]===f));
  if(!visible.length){$("siteFilter").value="all";return listFeet(c,index,push);}
  $("site").replaceChildren();
  visible.forEach((v,j)=>{
    const n=atlas.letters[v.c].corners.length>1?"・"+(v.i+1):"";
    option($("site"),v.c+n+"　"+(j+1)+" / "+visible.length,j);
  });
  $("site").value=String(Math.max(0,visible.findIndex(v=>v.c===c&&v.i===index)));
  order();renderFeet(push);
}
function initFeet(){
  $("back").onclick=()=>step($("site"),-1);
  $("forward").onclick=$("advance").onclick=()=>step($("site"),1);
  $("site").onchange=()=>{order();renderFeet();};
  $("siteFilter").onchange=()=>listFeet();
  $("plan").onchange=()=>{const s=sample();listFeet(s.c,s.i);};
  $("showBoxes").onclick=()=>{indicate=!indicate;renderFeet();};
  $("blind").onclick=()=>{
    blind=!blind;
    if(blind&&["better","worse","held","same"].includes($("siteFilter").value)){
      const s=sample();$("siteFilter").value="all";listFeet(s.c,s.i);
    }else{order();renderFeet();}
    $("siteFilter").disabled=$("plan").disabled=blind;
  };
  $("draw").onclick=()=>markVote(3);
  all("[data-hand]").forEach(b=>b.onclick=()=>{
    const s=sample();hand=Number(b.dataset.hand);listFeet(s.c,s.i);
  });
  $("download").onclick=()=>{
    const link=element("a"),file=new Blob([JSON.stringify({schema:1,choices:[...names,"差なし"],votes},null,2)],{type:"application/json"});
    link.href=URL.createObjectURL(file);link.download="moji-enclosures.json";link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),1500);
  };
  $("reset").onclick=()=>{$("confirm").hidden=false;};
  $("confirm").onclick=()=>{votes=[];order();renderFeet(false);save();readVotes();};
  readVotes();
}
function recall(){
  const r=data.reports.reading[$("set").value];
  const rows=["Noto Serif JP","BIZ UD明朝","Noto Sans JP","しっぽり明朝"].map((label,i)=>[label,...[r.seam_hist,r.net_hist,r.net_learned,r.net_blend].map(q=>comma(q[i]))]);
  table($("recall"),["手本","幾何","分割学習","両方学習","併用"],rows);
}
function initReport(){
  const info=data.reports,v=info.natives;
  $("set").onchange=recall;recall();
  text("effects","外字"+comma(v.all)+"字のうち、部品の枠を調整しただけで現行の重なりを超えた字は0字。部品内部の画間も調整すると"+v.better+"字に増えました。"+v.policy+"字で従来の採否条件を通りましたが、字全体の置き換えで改善と副作用の検査をともに通った字は"+v.eligible+"字でした。");
  const x=info.population;
  text("population",x?"警告のある"+x.figures+"字で、推定した部品を手がかりに局所的な修正を"+comma(x.proposed)+"案試しました。出力を読み直して同じ場所の改善が残ったのは"+x.stable.figures+"字"+x.stable.candidates+"案です。端点だけを探した方法と合わせると"+x.union.figures+"字"+x.union.candidates+"案です。":"一部の画だけを変更する試験も行いました。ここに載せたのは比較のために選んだ"+ids.length+"字です。");
  text("provenance","原稿 "+info.phase+" ／ 資料を照合した図形名 "+comma(info.docs.verified)+"件 ／ FreeType "+info.freetype.join(".")+" ／ 一画の再検査 "+info.single+"案を収録。検査記録のSHA-256　"+info.report);
  $("sourceList").href=info.docs.docs[0].url;
  $("sourceZip").href=info.docs.docs[1].url;
}
async function navigate(first=false){
  const [id,...a]=location.hash.slice(1).split("/");
  if(ids.includes(id))await openDoc(id,a,false);
  else if(!doc)await openDoc(ids[0],[],false);
  if(!atlas)atlas=await unpack(data.atlas);
  if(id==="box"){
    const [h,mode,f,code,i]=a;
    hand=h==="1"?1:0;
    $("plan").value=mode==="tag"?"tag":"after";
    $("siteFilter").value=[...$("siteFilter").options].some(o=>o.value===f)?f:"sample";
    let c=null;
    try{c=code?decodeURIComponent(code):undefined;}catch{/* ignore malformed fragments */}
    listFeet(c,Number(i||0),false);
  }else if(!visible.length)listFeet(undefined,0,false);
  if(id==="box"||id==="method"||id==="parts")requestAnimationFrame(()=>$(id).scrollIntoView());
  else if(!first&&ids.includes(id))$("parts").scrollIntoView();
}
initParts();initFeet();initReport();
window.addEventListener("hashchange",()=>navigate());
navigate(true).catch(error);
})();
