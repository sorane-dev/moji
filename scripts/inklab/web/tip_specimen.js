"use strict";
// A new font is never installed. The parser runs in a short-lived worker.
// Keep only the demonstrations and the statistics used by the pen.
async function observeHand(source,index){
  const reader=tipsData.reader;
  if(!reader)throw Error("この版では手本のJSONを使ってください。");
  if(source.size>96*1024**2)throw Error("96 MiB以内のフォントを選んでください。");
  const [wasm,file]=await Promise.all([unpress(reader.wasm),source.arrayBuffer()]);
  const src=reader.worker?new URL(reader.worker,document.baseURI):
    URL.createObjectURL(new Blob([await unpress(reader.script)],{type:"text/javascript"}));
  let worker,timer;
  try{
    worker=new Worker(src);
    return await new Promise((resolve,reject)=>{
      timer=setTimeout(()=>reject(Error("輪郭の読み取りに時間がかかったため、処理を中断しました。")),12000);
      worker.onerror=e=>{e.preventDefault();reject(Error("フォントの読み取りを開始できません。"))};
      worker.onmessage=e=>e.data.error?reject(Error(e.data.error)):resolve(e.data);
      worker.postMessage({wasm,file,index,weigh:!!tipsData.pressure,guides:{...reader.hints,...(tipsData.practice?reader.extra:{})}},[wasm,file]);
    });
  }finally{
    clearTimeout(timer);worker?.terminate();
    if(!reader.worker)URL.revokeObjectURL(src);
  }
}
async function compactFloat(v){
  const s=new Blob([new Float32Array(v)]).stream().pipeThrough(new CompressionStream("deflate"));
  const a=new Uint8Array(await new Response(s).arrayBuffer());
  let group="";
  for(let j=0;j<a.length;j+=8192)group+=String.fromCharCode(...a.subarray(j,j+8192));
  return btoa(group);
}
function encodeSample(sample){
  const {kind,f,arc}=sample,code=shapeInput(kind,f),r=[];
  for(let i=0;i<97;i++){
    const t=i/96;
    const a=i===0||i===96?0:arc[i][0]-f[2]*Math.sin(Math.PI*t);
    const b=i===0||i===96?0:arc[i][1]-f[3]*(.5-t);
    r.push(a/200-pen.mean[2*i],b/200-pen.mean[2*i+1]);
  }
  for(let j=0;j<40;j++){
    let c=0;
    for(let u=0;u<194;u++)c+=pen.basis[j*194+u]*r[u];
    code.push(c/pen.scale[j]);
  }
  return code;
}
function blurSignature(data,sigma,mirror){
  const radius=4*sigma;
  const w=Array.from({length:radius*2+1},(_,i)=>Math.exp(-.5*((i-radius)/sigma)**2));
  const norm=w.reduce((a,b)=>a+b);
  return data.map((_,i)=>{
    let sum=0;
    for(let j=0;j<w.length;j++){
      let k=i+j-radius;
      if(mirror)k=k<0?-1-k:k>96?193-k:k;
      sum+=(data[k]||0)*w[j];
    }
    return sum/norm;
  });
}
function featureSummary(group){
  const n=group.length;
  if(!n)throw Error("4種類の筆端を一つずつ選んでください。");
  const peaks=[new Float64Array(97),new Float64Array(97)],line=new Float64Array(97);
  let count=0;
  for(const row of group){
    const heat=new Float32Array(97),turn=new Float32Array(97);
    for(const [loc,angle] of row.turns){
      const p=Math.fround(loc);
      for(let j=Math.max(1,Math.ceil(p-.5));j<=Math.min(95,Math.floor(p+.5));j++){
        const h=Math.fround(Math.min(1,(1.65-Math.abs(j-p))/1.12));
        if(h>heat[j]){heat[j]=h;turn[j]=angle}
      }
    }
    for(let i=0;i<97;i++){
      line[i]+=row.line[i]/n;
      if(!heat[i])continue;
      peaks[+(turn[i]<0)][i]+=8/n;
      count+=.5/n;
    }
  }
  const [pos,neg]=peaks.map(x=>blurSignature(x,3,false));
  const straight=blurSignature(line,2,true);
  return Array.from(pos,(p,i)=>[p,neg[i],straight[i],count]).flat();
}
// A face can have no detected right sweep on the first card. In that
// case only, borrow the missing role from the enabled second card. An
// explicit deselection of every detected example stays in force.
function completeExamples(selected,additional,detected){
  const needed=KINDS.map((_,k)=>!detected.some(t=>t.kind===k));
  return additional.filter(t=>needed[t.kind]).slice(0,Math.max(0,128-selected.length));
}
async function makeReference(samples,sans,name,extra=[],borrowed=[]){
  if(!samples.length||samples.length>128)throw Error("手本にする筆端を確認してください。");
  if(!name.trim()||name.length>40||/[\u0000-\u001f\u202a-\u202e\u2066-\u2069]/.test(name))
    throw Error("手本名は40文字以内で指定してください。");
  const encoder=samples.concat(borrowed);
  const groups=KINDS.map((_,k)=>encoder.filter(p=>p.kind===k));
  const [rows,joins]=await Promise.all([compactFloat(encoder.flatMap(encodeSample)),
    compactFloat(groups.flatMap(featureSummary))]);
  const sample={name:name.trim(),sans,rows,joins};
  if(tipsData.practice){
    const panel=tipsData.practice.letters;
    const cells=samples.concat(extra).map(t=>[panel.indexOf(t.c),t.kind,...t.f,...encodeSample(t).slice(16)]);
    if(cells.length>384)throw Error("試し書きの手本が多すぎます。");
    sample.sheet=await compactFloat(cells.flat());
    if(tipsData.edge)sample.turns=await compactFloat(samples.concat(extra).flatMap(knotRecord));
  }
  return {schema:"moji-tip-reference-1",basis:tipsData.basis,sample};
}
function samplePicture(t){
  const path=t.arc[0].concat(...t.arc.slice(1).map(p=>[1,...p]));
  const tip=transformArc(path,putBack([0,t.kind,[0,0]]));
  return svgBox(inkPath([tip]),frame(bounds([tip],10)));
}
function chooseSamples(panel,rows,sans,change){
  const enabled=new Set(rows);
  const list=document.createElement("div"),titles=[];
  for(const [k,name] of KINDS.entries()){
    if(panel.id==="secondRows"&&k===0&&!tipsData.edge)continue;
    const group=document.createElement("div"),title=document.createElement("p");
    title.className="fine";titles[k]=title;
    group.className="sampleSet";list.append(title,group);
    for(const t of rows.filter(t=>t.kind===k)){
      const b=document.createElement("button"),note=document.createElement("span");
      note.textContent=t.c+"・"+(t.stroke+1)+"画";
      b.type="button";b.innerHTML=samplePicture(t);b.append(note);
      b.setAttribute("aria-pressed","true");
      b.setAttribute("aria-label",t.c+"の"+(t.stroke+1)+"画目 "+name);
      b.onclick=()=>{
        if(enabled.has(t))enabled.delete(t);else enabled.add(t);
        b.setAttribute("aria-pressed",String(enabled.has(t)));update();
      };
      group.append(b);
    }
  }
  function update(){
    const data=rows.filter(x=>enabled.has(x));
    for(const [k,title] of titles.entries()){
      if(!title)continue;
      const n=data.filter(t=>t.kind===k).length;
      title.textContent=(k===0&&sans()?"横画の端":KINDS[k])+"　"+n+" / "+rows.filter(t=>t.kind===k).length+"か所";
      title.classList.toggle("incomplete",n===0&&panel.id!=="secondRows");
    }
    change(data);
  }
  panel.replaceChildren(list);
  update();return update;
}
function setupSpecimen(){
  const guide=$("faceGuide");
  if(!tipsData.reader||!guide)return;
  guide.insertAdjacentHTML("beforeend",
    '<h3>フォントから手本をとる</h3>'+
    '<p class="fine">手元のTTF・OTF・TTC・OTCを読みます。手本16字がそろえば、原稿の太さと黒みも測ります。画の目印がある12字で筆端を調べます。可変フォントは既定の太さです。</p>'+
    '<input type="file" id="faceInput" accept=".ttf,.otf,.ttc,.otc" aria-label="手本にするフォント">'+
    '<div class="faceOptions"><label for="faceKind">骨格</label><select id="faceKind"><option value="0">明朝 v6</option><option value="1">ゴシック v4</option></select>'+
    '<label for="faceName">手本名</label><input id="faceName" maxlength="40" autocomplete="off" value="私の手本"></div>'+
    '<div id="faceIndexBox" hidden><label for="faceIndex">コレクションの中の順番</label> <select id="faceIndex" aria-label="コレクションの中の順番"></select></div>'+
    '<p role="status" id="faceStatus" class="fine"></p><div id="facePreview" hidden>'+
    '<div id="facePreviewBar"><div class="row tools"><button id="faceAdopt" class="solid" disabled>手本に使う</button><button id="faceDownload" disabled>手本を保存</button><span id="faceCount" class="fine"></span></div>'+
    '<p id="faceError" role="status" class="fine"></p></div>'+
    '<p class="fine">筆端を押して手本から外せます。4種類とも1か所以上残してください。最初の手本で見つからなかった画種は、追加分から補います。画の番号はKanjiVGの筆順です。追加の16字があれば、試し書きに使えます。下で選択できます。</p>'+
    '<div id="faceRows"></div><details id="secondSheet" hidden><summary id="secondHead">追加の試し書き</summary>'+
    '<p class="fine">払いとはねの試し書きに使います。「32字で筆端を再調整」では横画の右端にも使います。外した場所は保存や補正に使いません。</p>'+
    '<label><input type="checkbox" id="secondUse" checked> 追加分も使い、手本に保存する</label><div id="secondRows"></div></details>'+
    '<div id="faceCraftBlock" hidden><label><input type="checkbox" id="faceCraft" checked> 細部の手本もとる</label><p class="fine">32字のほかに点・はねの32字も調べます。外した筆端のある字は細部の手本から字ごと除き、選んだ特徴だけを保存します。</p><details><summary>読む字を見る</summary><p id="faceCraftChars"></p></details></div></div>'+
    '<p class="fine">フォントは端末の外に送りません。手本・編集記録には選んだ輪郭の特徴が入ります。手本を替えると以前の持ち込み手本の編集をリセットします。共有前に利用条件を確認してください。</p>');
  const input=$("faceInput"),index=$("faceIndex"),kind=$("faceKind"),label=$("faceName"),
    status=$("faceStatus"),box=$("facePreview"),grid=$("faceRows"),accept=$("faceAdopt"),
    save=$("faceDownload"),count=$("faceCount"),err=$("faceError"),menu=$("faceIndexBox");
  const sans=()=>kind.value==="1";
  kind.value=String(+hand().sans);
  let sequence=0,selectedRows=[],supplement=[],available=[],update=null,measurement=null,extraRows=[];
  const useCraft=$("faceCraft");
  if(tipsData.craft)$("faceCraftChars").textContent=tipsData.craft.letters;
  const second=$("secondSheet"),more=$("secondRows"),include=$("secondUse");
  include.onchange=()=>{more.hidden=!include.checked;refresh(selectedRows)};
  const borrowed=()=>include.checked?completeExamples(selectedRows,supplement,available):[];
  function refresh(rows){
    selectedRows=rows;
    const plus=borrowed(),data=rows.concat(plus);
    const missing=KINDS.filter((_,j)=>!data.some(v=>v.kind===j));
    const valid=!missing.length;
    count.textContent=rows.length+"か所を選択"+(plus.length?"　追加分から"+KINDS.filter((_,k)=>plus.some(t=>t.kind===k)).join("・")+"を"+plus.length+"か所補います":"");
    err.textContent=valid?"":missing.join("・")+"の手本が必要です。";
    $("faceCraftBlock").hidden=!tipsData.craft||!measurement||!include.checked;
    accept.disabled=save.disabled=!valid;
  }
  kind.onchange=()=>update?.();
  async function load(active){
    const ticket=++sequence;
    accept.disabled=save.disabled=true;
    box.hidden=true;status.textContent="";selectedRows=[];available=[];update=null;
    grid.replaceChildren();
    second.hidden=true;second.open=false;more.replaceChildren();supplement=[];
    include.checked=true;more.hidden=false;
    if(active===0){menu.hidden=true;index.replaceChildren()}
    const file=input.files[0];
    if(!file)return;
    status.textContent="フォントから筆端を探しています…";
    try{
      const {faces,seen,samples:found,mass}=await observeHand(file,active);
      const samples=found.filter(t=>tipsData.probes.includes(t.c));
      const extra=found.filter(t=>!tipsData.probes.includes(t.c)&&(tipsData.edge||t.kind!==0));
      if(ticket!==sequence||!status.isConnected)return;
      measurement=mass;
      if(faces>1&&index.options.length===0){
        for(let i=0;i<Math.min(faces,128);i++)index.append(new Option((i+1)+" / "+faces,i));
        index.value=String(active);menu.hidden=false;
      }
      if(!samples.length)throw Error("4種類の筆端が見つかりません。日本語の漢字を含む書体でお試しください。");
      status.textContent=seen.filter(c=>tipsData.probes.includes(c)).length+"字を読み、"+new Set(samples.map(t=>t.c)).size+"字から"+samples.length+"か所を検出。";
      if(tipsData.pressure)status.textContent+=mass?" 太さと黒みも16字から測定。":" 太さは原稿のまま使います。";
      available=samples;
      extraRows=extra;
      const primary=chooseSamples(grid,samples,sans,refresh);
      let additional=null;
      if(extra.length){
        second.hidden=false;
        additional=chooseSamples(more,extra,sans,rows=>{
          supplement=rows;refresh(selectedRows);
          $("secondHead").textContent="追加の試し書き　"+rows.length+" / "+extra.length+"か所";
        });
      }
      update=()=>{primary();additional?.()};
      box.hidden=false;
    }catch(e){if(ticket===sequence)status.textContent=e.message}
  }
  input.onchange=()=>load(0);
  index.onchange=()=>load(Number(index.value));
  async function commit(use){
    const ticket=sequence,summary=status.textContent;
    if(!accept.isConnected||save.disabled||accept.disabled)return;
    try{
      const wantCraft=!!tipsData.craft&&measurement&&include.checked&&useCraft.checked;
      const keep=selectedRows.concat(include.checked?supplement:[]);
      const skip=Array.from(new Set(available.concat(extraRows).filter(p=>!keep.includes(p)).map(p=>p.c)));
      const source=input.files[0],face=Number(index.value||0),mass=measurement;
      accept.disabled=save.disabled=true;
      box.inert=true;
      err.textContent="";
      status.textContent=wantCraft?"手本から鱗・払い・はねと画の太さを読み取っています…":"手本を保存しています…";
      const ref=await makeReference(selectedRows,sans(),label.value,include.checked?supplement:[],borrowed());
      if(mass)ref.sample.mass=mass;
      if(wantCraft)ref.sample.craft=await readCraft(source,face,skip);
      if(ticket!==sequence||!accept.isConnected||!$("popup").open)return;
      err.textContent="";
      if(use){
        await openProject(ref);
        $("popup").close();
      }else download(new Blob([ref.sample.craft?JSON.stringify(ref):recordData(ref)],{type:"application/json"}),"hand.json");
    }catch(e){if(ticket===sequence)err.textContent=e.message}
    finally{
      box.inert=false;
      if(ticket===sequence){status.textContent=summary;accept.disabled=save.disabled=false}
    }
  }
  accept.onclick=()=>commit(true);save.onclick=()=>commit(false);
}
