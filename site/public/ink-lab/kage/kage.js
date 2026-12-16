"use strict";
const $=id=>document.getElementById(id);
const svgNS="http://www.w3.org/2000/svg";
const ink="#182a2a",red="#b73e1b",green="#158175",paper="#fffefa";
const fontMatrix="matrix(.09765625 0 0 -.09765625 0 175.9765625)";
const labels={light:"明朝・細字",regular:"明朝・標準",medium:"明朝・太字",gothic:"ゴシック"};
const routes={reproducible:"一貫して改善",already:"描画で解消",variable:"条件で変化",regression:"別の警告"};
const reasons={new_counters:"余分に閉じた白",opened_counters:"開いた内白",missing_marks:"欠けた印"};
const percent=x=>x>0?"+"+x.toFixed(1)+"%":x.toFixed(1)+"%";
let serial=0;
function make(tag,text="",cl=""){
  const e=document.createElement(tag);
  if(cl)e.className=cl;
  if(text!=="")e.textContent=text;
  return e;
}
function element(tag,attributes){
  const e=document.createElementNS(svgNS,tag);
  for(const [k,v] of Object.entries(attributes))e.setAttribute(k,v);
  return e;
}
function option(id,value,text){
  const e=make("option",text);e.value=value;$(id).append(e);
}
function pill(id,text,key,on){
  const b=make("button",text);
  b.type="button";b.dataset.key=key;b.addEventListener("click",()=>on(key));$(id).append(b);
}
function active(id,k){
  for(const btn of $(id).children)btn.setAttribute("aria-pressed",String(k===btn.dataset.key));
}
function legend(id,notes){
  $(id).replaceChildren(...notes.map(([col,t])=>{
    const item=make("span",t);item.style.setProperty("--c",col);return item;
  }));
}
function listen(keys,action){
  for(const id of keys)$(id).addEventListener("change",action);
}
async function unpack(id){
  const source=atob($(id+"-data").textContent);
  const bin=Uint8Array.from(source,c=>c.charCodeAt(0));
  const value=new Blob([bin]).stream().pipeThrough(new DecompressionStream("deflate"));
  return JSON.parse(await new Response(value).text());
}
function square(title,box=[0,0,200,200]){
  return element("svg",{viewBox:box.join(" "),role:"img","aria-label":title});
}
function draw(node,d,fill=ink,typeface=false){
  const p=element("path",{d,fill});
  if(typeface)p.setAttribute("transform",fontMatrix);
  node.append(p);
}
function compare(node,a,b,file=false){
  // Paint exclusive areas in color, the intersection in black.
  draw(node,a,red,file);
  draw(node,b,green,file);
  const name="intersection-"+serial++;
  const mask=element("clipPath",{id:name});
  draw(mask,a,ink,file);
  node.append(mask);
  const g=element("g",{"clip-path":"url(#"+name+")"});
  draw(g,b,ink,file);
  node.append(g);
}
function frame(title,sub=""){
  const fig=make("figure"),cap=make("figcaption",title);
  if(sub)cap.append(make("span",sub,"muted"));
  fig.append(cap);return fig;
}

function weights(data){
  const choices=Object.keys(data),buttons="永三川木心鬱鱗機";
  const panes=[["細字","300"],["標準","400"],["太字","500"]];
  function set(c){$("letter").value=c;paint()}
  for(const c of buttons)pill("characters",c,c,set);
  for(const c of [...choices].sort((a,b)=>a.codePointAt(0)-b.codePointAt(0))){
    option("letter",c,c+"　U+"+c.codePointAt(0).toString(16).toUpperCase());
  }
  function paint(){
    const k=$("letter").value,mode=$("method").value;
    const rec=data[k],offset={uniform:1,global:3,stroke:5,guarded:7,balanced:9}[mode];
    active("characters",k);
    const html=$("sheets");html.replaceChildren();
    const delta=$("overlay").checked;
    const sites=mode==="balanced"?rec.sites:mode==="guarded"?rec.firstSites:null;
    $("contact").disabled=!sites;
    const mark=sites&&$("contact").checked;
    panes.forEach(([name,w],j)=>{
      const v=frame(name,w),sg=square(k+" "+name);
      const path=rec.art[j===1?0:offset+(j===2?1:0)];
      if(delta&&j!==1)compare(sg,rec.art[0],path);else draw(sg,path);
      if(mark&&j!==1){
        for(const [cx,cy]of sites[+(j===2)]){
          sg.append(element("circle",{cx,cy,r:7,fill:"none",stroke:red,"stroke-width":1.3}));
        }
      }
      const note=make("p",j===1?"黒い面積 ":"標準比 ");
      note.append(make("strong",j===1?(rec.regular*100).toFixed(1)+"%":percent(rec[mode][+(j===2)])));
      v.append(sg,note);html.append(v);
    });
    const u=rec.target;
    $("reference").textContent="手本「"+k+"」の標準比　細字 "+percent(u[0])+"　太字 "+percent(u[1])+
      "　／　"+rec.strokes+"画　"+(rec.held?"評価用の字":"比較見本")+
      (mark?"　保護した位置は計"+(sites[0].length+sites[1].length)+"か所。":"");
    legend("key1",[...(delta?[[red,"減った黒"],[green,"増えた黒"]]:[]),...(mark?[[red,"保護位置の丸"]]:[])]);
  }
  $("weightFacts").textContent="太さのモデルの訓練・検証から外した4,327字で、標準からの面積変化の平均絶対誤差は、一律変更3.50、全字共通の学習1.12、画ごとの学習0.41、内白の保護0.50、黒みの補正を加えると0.43ポイントでした。ここに並べた48字には、学習や調整に使った字も含みます。";
  listen(["letter","method","contact","overlay"],paint);set("永");
}
function entryPoint(e,s){
  return s.split(":").slice(3+2*e.point,5+2*e.point).map(Number);
}
function pointArea(e){
  const a=entryPoint(e,e.from),b=entryPoint(e,e.to);
  return a.map((v,j)=>(v+b[j])/2);
}
function codes(e){
  const a=e.from.split(":"),b=e.to.split(":"),block=$("raw");
  block.replaceChildren();
  for(const [index,values]of [a,b].entries()){
    const line=make("div",index?"案　 ":"元　 ");
    values.forEach((z,j)=>{
      if(j)line.append(":");
      line.append(a[j]===b[j]?z:make("strong",z));
    });
    block.append(line);
  }
}
function saveJSON(data,name){
  const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)+"\n"],{type:"application/json"}));
  const a=make("a");a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),20000);
}
function edits(book){
  const intro=$("editIntro").textContent;
  const keys=new Map(book.items.map(t=>[t.gj,t]));
  const section={reproducible:"全条件で同じ箇所を改善",regression:"新たな警告あり",variable:"条件で効果が異なる",already:"描画で対象の警告を解消"};
  const explain={
    reproducible:"原稿を変えると、同じ場所の警告が全条件で消えました。",
    already:"今の描画方法では、この位置の警告は元の原稿ですでに消えています。元の定義を残します。",
    regression:"この変更で新しい警告が出ます。元の定義を残します。",
    variable:"警告の出方が解像度や出力形式によって変わります。定義の変更は保留します。"
  };
  for(const group of Object.keys(section)){
    const members=book.items.filter(t=>t.gate.action===group);
    const g=make("optgroup");g.label=section[group]+"　"+members.length+"件";
    for(const r of members){const opt=make("option",r.gj+" ・ "+routes[group]);opt.value=r.gj;g.append(opt)}
    $("candidate").append(g);
  }
  function pick(key){
    $("candidate").value=key;$("profile").value=keys.get(key).gate.profile;paint();
  }
  for(const [key,name]of [["GJ006562","原稿で直す"],["GJ008902","描画で補う"],["GJ002903","直すと悪化"]]){
    pill("exampleEdits",name,key,pick);
  }
  function paint(){
    const k=$("candidate").value,r=keys.get(k),e=r.edit,decision=r.gate;
    active("exampleEdits",k);
    const p=$("profile").value,m=$("format").value,focus=pointArea(e),span=34;
    const [u,v]=focus,box=[u-span/2,v-span/2,span,span];
    const [a,b]=r.paths[p+m],diff=$("patchDiff").checked,zoom=$("zoom").checked;
    const holder=$("editHero");holder.replaceChildren();
    for(const [i,path]of [a,b].entries()){
      const title=i?"変更案":"元の定義";
      const fig=frame(title),wide=square(k+" "+title);
      const close=square(k+" "+title+" 変更位置",box);
      for(const svg of [wide,close]){
        if(diff&&i)compare(svg,a,b,true);else draw(svg,path,ink,true);
      }
      if(zoom){
        wide.append(element("rect",{x:box[0],y:box[1],width:span,height:span,fill:"none",stroke:red,"stroke-width":1.65}));
        const div=make("div","","magnify");div.append(wide,close);fig.append(div);
      }else fig.append(wide);
      holder.append(fig);
    }
    legend("key2",diff?[[red,"削った黒"],[green,"足した黒"]]:[]);
    const what=e.point?"終点":"始点";
    $("editIntro").textContent=k==="GJ006562"?intro:k+" の"+(e.entry+1)+"番目の定義で、"+what+"だけを動かす案です。"+explain[decision.action];
    $("siteText").textContent=k+"　"+labels[p]+"　"+m.toUpperCase()+"　"+what+"を ("+entryPoint(e,e.from).join(", ")+") から ("+entryPoint(e,e.to).join(", ")+") へ。全角200。";
    $("which").textContent="定義 "+(e.entry+1)+" の"+what;
    codes(e);
    const note=decision.strict?"現行AIの案の比較でも通過。字形の目視確認が必要です。":decision.action==="reproducible"?"現行AIの比較では採用条件に届きません。変更は保留します。":"";
    $("verdict").textContent=section[decision.action];
    $("interpret").textContent=explain[decision.action]+note;
    const status={needs_review:"要確認",abstain:"判定保留",high_confidence:"高確度"};
    $("policy").textContent="現行AIでの試算　"+status[r.before.status]+" → "+status[r.after.status]+
      "。評価値 "+r.before.score.toFixed(4)+" → "+r.after.score.toFixed(4)+"。承認状態は変えていません。";
    const grid=$("grids");grid.replaceChildren();
    decision.sites.forEach(([start,end],i)=>{
      const added=decision.warnings.some(w=>w[0]===i);
      const state=added?"新規":end===2?"両方":end===1?"片方":start?"残存":"対象外";
      const z=make("div","",added?"bad":end===2?"yes":"");
      z.append(make("b",book.grids[i][0]+(book.grids[i][1]?"*":"")),state);
      grid.append(z);
    });
    $("marks").textContent="判定の対象は"+labels[decision.profile]+"の「"+reasons[r.evidence[0].kind]+"」。"+
      "解消した形式をTTF・CFFの両方／片方で表示。元の警告がない場合は対象外。他の書体での新規警告も表示します。数字はpx。*は描画位置を512で½、384で¼、1024で¾画素ずらした条件です。";
  }
  $("candidate").addEventListener("change",()=>pick($("candidate").value));
  listen(["profile","format","zoom","patchDiff"],paint);
  $("draft").addEventListener("click",()=>{
    const r=keys.get($("candidate").value),{paths,...entry}=r;
    saveJSON({kind:"inklab-review-only",status:"unapproved",engine:book.engine,model:book.model,catalogSha256:book.catalog,entry,grids:book.grids},r.gj+"-review.json");
  });
  const counts=book.groups;
  $("routeFacts").textContent="その67件を、学習結果を使う明朝で再検査しました。対象の警告が描画だけで消えたものが"+counts.already+"件、表示条件に左右されたものが"+counts.variable+"件、別の警告が増えたものが"+counts.regression+"件、変更案が全条件で改善したものが"+counts.reproducible+"件です。";
  pick("GJ006562");
}

function variants(data){
  const side=["light","medium"];
  const change=(r,k)=>r.values[k+"-balanced"].warning!==r.values[k+"-uniform"].warning;
  for(const [i,r]of data.entries()){
    const cp=String.fromCodePoint(parseInt(r.base.slice(2),16)),k=side.find(k=>change(r,k));
    option("ivsPair",i,cp+" "+r.base+" ・ "+(r.values[k+"-balanced"].warning?"注意が発生":"注意を解消"));
  }
  function paint(){
    const pair=data[+$("ivsPair").value],w=$("ivsWeight").value,method=$("ivsModel").value;
    const k=w+"-"+(w==="regular"?"stock":method);
    const rec=pair.values[k],figs=$("ivsHero");
    figs.replaceChildren();
    $("ivsModel").disabled=w==="regular";
    const describe=q=>q==="base"?"セレクタなし":q;
    for(const [i,title]of [describe(pair.a),describe(pair.b),"重ね合わせ"].entries()){
      const fig=frame(title),svg=square(pair.base+" "+title);
      if(i===2)compare(svg,...rec.svg,true);else draw(svg,rec.svg[i],ink,true);
      fig.append(svg,make("p",i===2?"異なる部分":i?pair.right:pair.left));figs.append(fig);
    }
    legend("key3",[[red,"左の字形のみ"],[green,"中央の字形のみ"]]);
    $("ivsScore").textContent=(rec.warning?"注意あり":"注意なし")+"　2字形の重なり "+(100*rec.iou).toFixed(2)+"%（参照 "+(100*pair.reference).toFixed(2)+"%）　違いの位置の対応 "+rec.agreement.toFixed(3);
  }
  function select(){
    const r=data[+$("ivsPair").value];
    $("ivsWeight").value=side.find(k=>change(r,k));paint();
  }
  listen(["ivsPair"],select);listen(["ivsModel","ivsWeight"],paint);select();
}
function hints(data){
  const modes=["命令なし","横画を中央へ","移動量を制限","簡略版"];
  for(const c of data.text)option("hintChar",c,c);
  $("hintChar").value="目";
  function pixels(bytes,big,label){
    const size=Math.sqrt(bytes.length),canvas=make("canvas","",big?"big":"");
    canvas.width=canvas.height=size;canvas.setAttribute("role","img");canvas.setAttribute("aria-label",label);
    const ctx=canvas.getContext("2d"),buffer=ctx.createImageData(size,size);
    for(let i=0;i<bytes.length;i++){
      const v=255-bytes.charCodeAt(i);
      buffer.data.set([v,v,v,255],i*4);
    }
    ctx.putImageData(buffer,0,0);return canvas;
  }
  function paint(){
    const c=$("hintChar").value,px=$("size").value,style=$("hintStyle").value;
    const views=data.rows[style][px][c].map(v=>atob(v));
    $("hintHero").replaceChildren();
    $("ppem").value=px+" ppem";
    for(const [i,image]of views.entries()){
      const fig=frame(modes[i]),title=c+" "+px+" ppem "+modes[i],actual=make("div","","native");
      actual.append(pixels(image,false,title));
      fig.append(pixels(image,true,title+" 拡大"),actual);
      let n=0;
      for(let j=0;j<image.length;j++)if(image[j]!==views[0][j])n++;
      fig.append(make("p",i?n+"画素の変化":"基準"));$("hintHero").append(fig);
    }
    $("hintFacts").textContent="上は拡大、下は1画素を1 CSS pxで表示。"+(style==="regular"?
      "明朝の簡略版では内白の消失率が70.3%から67.5%に下がり、小さな点などの消失率は76.3%から76.4%になりました。":
      "ゴシックの簡略版では内白の消失率が46.7%から41.8%に、小さな点などの消失率は79.3%から78.5%になりました。")+
      "数値は633字、9〜18 ppemの集計です。";
  }
  listen(["hintChar","hintStyle","size"],paint);$("size").addEventListener("input",paint);paint();
}
async function init(){
  for(const [id,run] of [["letters",weights],["review",edits],["ivs",variants],["hints",hints]]){
    run(await unpack(id));
  }
  $("message").hidden=true;
  if(["#edits","#weights","#variants","#pixel"].includes(location.hash)){
    $(location.hash.slice(1)).scrollIntoView();
  }
}
init().catch(err=>{
  $("message").textContent="収録データを展開できません。保存したHTMLをDecompressionStream対応のブラウザで開いてください。";
  console.error(err);
});
