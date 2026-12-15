
// Optional print editor. It reads the current page but never writes into
// its curves or into the cache used by the ordinary font exporter.
function pressTools(w){
  function invoke(op,args,parts,n){
    const len=parts.reduce((a,b)=>a+b.length,0),ptr=w.proofs(len);
    if(!ptr)throw Error("印面用の輪郭が大きすぎます。");
    const input=new Float64Array(w.memory.buffer,ptr,len);
    let i=0;
    for(const arr of parts){input.set(arr,i);i+=arr.length}
    const q=w[op](...args);
    if(!q)throw Error("この輪郭の印面を計算できません。");
    return new Float64Array(w.memory.buffer,q,n).slice();
  }
  function refine(row,k){
    const {x,r,b}=row,v=pressKit.plans[k];
    const a=[v.margin,v.radius,v.limit,v.damping,v.width,+v.retry,v.guard];
    const y=invoke("refine",[r.length,b,v.plates.length,v.steps],[a,v.plates.flat(),r,x],12+x.length);
    if(y[7]>v.limit+1e-7||!y.every(Number.isFinite))throw Error("印面の補正幅を確認してください。");
    const out={...row,x:y.slice(12)};
    return {row,out,start:y[0],end:y[3],before:y[1],after:y[4],peak:y[7],rms:y[8],initial:y[9],left:y[10],twist:y[11]};
  }
  function print(row,size){
    const {x,b,r}=row;
    const a=invoke("inkcard",[r.length,b],[[size/128,0,0],r,x],3+192*192);
    return {ink:a[0],holes:a[1],unstable:a[2],alpha:a.subarray(3),ok:a[0]===b&&a[1]===r.length-b};
  }
  return {refine,print};
}

function printBench(){
  const box=el("impression"),keys=["display","book","fine"],sizes=[128,96,64];
  const role={seq:"結合",alt:"別形",vert:"縦用",seqVert:"縦結合"};
  const slots=[...Array.from(packed.font.cmap,c=>["main",c]),...packed.font.hidden]
    .map(([t,c,k],i)=>({c,i,t,k,gid:i+2,label:c+"　"+(role[t]||"標準")+(t==="alt"?" "+k:"")+"　#"+(i+2)}));
  const ready=slots.filter(v=>!["　","\u3099","\u309a"].includes(v.c));
  let activePage,tools,table,screen=96,plan="book",focus=ready[0],anchor=null,running=false,abort=false;
  let cache=new Map(),chosen=new Map(),scan=null;
  const report=(s,bad=false)=>{show("pressMessage",s);el("pressMessage").classList.toggle("warn",bad)};
  const guard=fn=>async(...args)=>{try{return await fn(...args)}catch(e){report(e.message||String(e),true)}};
  const delay=()=>new Promise(resolve=>setTimeout(resolve,0));
  const selected=i=>chosen.get(i)??!focusState().locks[slots[i].c];
  function record(){
    return {revision:pressKit.revision,plan,choices:Array.from(chosen)};
  }
  function restore(saved){
    if(saved?.revision!==pressKit.revision||!keys.includes(saved.plan)||!Array.isArray(saved.choices)||
       saved.choices.length>slots.length||!saved.choices.every(v=>Array.isArray(v)&&v.length===2&&
         Number.isInteger(v[0])&&!!slots[v[0]]&&typeof v[1]==="boolean")){
      chosen.clear();plan="book";return;
    }
    plan=saved.plan;chosen=new Map(saved.choices);
  }
  function clear(){
    cache.clear();scan=null;anchor=null;
    el("pressQueue").hidden=true;
    el("pressList").replaceChildren();
  }
  function read(s){
    const {i,t,c,k}=s;
    if(cache.has(i))return cache.get(i);
    const row=table?.rows[i]??(t==="alt"?edition.alternative(c,k):edition.get(c,t==="vert"||t==="seqVert"));
    if(!row?.x||!row.b)throw Error("「"+c+"」は作成中のため、印刷補正を使えません。");
    const result=tools.refine(row,plan);
    cache.set(i,result);
    return result;
  }
  function stage(size){
    return sizes[keys.indexOf(size)];
  }
  let last=null;
  function check(item){
    if(last?.size!==screen||last?.item!==item){
      last={item,size:screen,before:tools.print(item.row,screen),after:tools.print(item.out,screen)};
    }
    return last;
  }

  let view=null;
  const images=["pressSource","pressOutput","pressChange"];
  function draw(detail){
    const {before,after}=detail;
    const binary=el("pressThreshold").checked;
    const zoom=el("pressZoom").checked;
    let center=anchor;
    if(!center){
      let peak=0,best=96*192+96;
      for(let j=0;j<before.alpha.length;j++){
        const v=Math.abs(after.alpha[j]-before.alpha[j]);
        if(v>peak){peak=v;best=j}
      }
      center=[best%192,Math.floor(best/192)];
    }
    const side=zoom?Math.round(screen*.31):screen+Math.round(screen*.124)*2;
    const [x,y]=(zoom?center:[96,96]).map(t=>clampValue(Math.floor(t-side/2),0,192-side));
    view={x,y,side};
    const paint=a=>binary?+(a>=.5):a;
    for(let k=0;k<3;k++){
      const c=el(images[k]),ctx=c.getContext("2d");
      c.width=c.height=side;
      const out=ctx.createImageData(side,side);
      for(let j=0;j<side*side;j++){
        const i=(y+Math.floor(j/side))*192+x+j%side;
        const a=before.alpha[i],b=after.alpha[i];
        const density=k===0?paint(a):k===1?paint(b):.26*(a+b)*.5;
        const diff=k===2?Math.min(1,Math.abs(b-a)*4.5):0;
        const shade=b>=a?[0,122,105]:[215,74,21];
        for(let channel=0;channel<3;channel++){
          out.data[4*j+channel]=(255-density*[234,221,220][channel])*(1-diff)+shade[channel]*diff;
        }
        out.data[4*j+3]=255;
      }
      ctx.putImageData(out,0,0);
    }
  }
  function update(){
    const item=read(focus),v=check(item),use=selected(focus.i);
    fillGroup("pressSizes","plan",plan);fillGroup("pressCheck","screen",screen);
    el("pressGlyph").value=String(focus.i);
    el("pressUse").checked=use;
    draw(v);
    for(const [id,a] of [["pressBefore",v.before],["pressAfter",v.after]]){
      const parts=a.ink+"組 · "+a.holes+"穴";
      show(id,parts+(a.ok?"":"　要確認"));
      el(id).classList.toggle("pressWarn",!a.ok);
    }
    let msg="";
    if(!v.after.ok)msg="補正後のつながりを確認してください。";
    else if(!v.before.ok)msg="この大きさで輪郭と同じ数になりました。";
    else if(item.peak)msg="この大きさでは、どちらも輪郭と同じ数です。";
    else msg="この字は原稿のままです。";
    const target=focus.c+"　設計 "+item.row.b+"組 · "+(item.row.r.length-item.row.b)+"穴。";
    const detail=item.left?"　輪郭の交差を確認してください。":item.initial?(item.twist>1e-8?"　折り返しの角を調整。":"　輪郭の交差を補正。"):"";
    show("pressAssessment",target+" "+msg+detail+(!use?"　保存時は原稿を使います。":""));
    el("pressAssessment").classList.toggle("risk",!!(use?item.left:item.initial)||!(use?v.after:v.before).ok);
    show("pressMove",item.peak?"節点の最大移動　"+(item.peak*1000/128).toFixed(2)+" / 1000 em":"節点の移動なし");
    el("pressSvg").title=(use?"補正案":"原稿")+"の輪郭を保存";
  }
  function select(s){
    const previous=focus;
    try{
      focus=s;anchor=null;update();
    }catch(e){focus=previous;update();throw e}
  }
  function turn(dir){
    select(ready[(ready.indexOf(focus)+dir+ready.length)%ready.length]);
  }
  function list(){
    if(!scan)return;
    const filter=el("pressWhere").value;
    const shown=scan.filter(({s,q})=>{
      const on=selected(s.i);
      if(filter==="skip")return !on;
      if(filter==="moved")return on&&q.peak>0;
      if(filter==="fixed")return on&&(q.before+q.initial)>0&&!(q.after+q.left);
      return on?(q.after+q.left)>0:(q.before+q.initial)>0;
    });
    const changed=scan.filter(({s,q})=>selected(s.i)&&q.peak>0).length;
    const n=scan.filter(({q})=>q.before+q.initial>0).length;
    const left=scan.filter(({s,q})=>selected(s.i)?q.after+q.left>0:q.before+q.initial>0).length;
    show("pressTally",scan.length+"字のうち "+changed+"字を変更。試算で要確認 "+n+" → "+left+"字");
    const items=shown.map(({s})=>{
      const b=action(s.c+(s.t==="main"?"":" · "+role[s.t]),guard(()=>select(s)));
      b.title=s.label;b.setAttribute("aria-label",s.label);return b;
    });
    el("pressList").replaceChildren(...(items.length?items:[tag("span","該当する字はありません。")]));
    el("pressQueue").hidden=false;
  }
  function busy(value){
    running=value;abort=false;
    for(const q of box.querySelectorAll("button,input,select"))q.disabled=value;
    el("pressStop").disabled=false;
    el("pressWork").hidden=!value;
    el("pressProgress").value=0;
  }
  async function examine(){
    const progress=el("pressProgress");
    if(!table){
      report("印刷用に全字の輪郭を用意しています。");
      const page=edition;
      const all=await page.complete((k,n)=>{
        progress.value=.28*k/n;
        if(abort)throw Error("検査を中止しました。");
      });
      if(page!==edition)throw Error("原稿が変更されました。もう一度開いてください。");
      table=all;
      // The full exporter can reuse the selected shape when an unused
      // alternative would intersect. Always read those slots anew.
      for(const s of ready)if(s.t==="alt")cache.delete(s.i);
    }
    const rows=[];
    let frame=performance.now();
    for(const [j,s] of ready.entries()){
      if(abort)throw Error("検査を中止しました。");
      const q=read(s);
      rows.push({s,q});
      if(performance.now()-frame>35){
        progress.value=.28+.69*(j+1)/ready.length;
        report("印面を調べています　"+(j+1)+" / "+ready.length);
        await delay();frame=performance.now();
      }
    }
    scan=rows;
    const risk=rows.some(({s,q})=>selected(s.i)?q.after+q.left>0:q.before+q.initial>0);
    el("pressWhere").value=risk?"check":rows.some(({q})=>q.before>0)?"fixed":"moved";
    list();update();
    report("検査しました。別形と縦用を含みます。");
    progress.value=1;
  }

  function assemble(){
    const rows=table.rows.slice();
    const log=[["GID","Unicode","Role","Corrected","Errors before","Errors after","Peak at 128px","RMS at 128px","Curve pairs before","Curve pairs after","Handle change at 128px"]];
    for(const {s,q} of scan){
      const use=selected(s.i)&&q.peak>0;
      if(use)rows[s.i]=q.out;
      log.push([s.gid,codeName(s.c),s.t,+use,q.before,use?q.after:q.before,use?q.peak:0,use?q.rms:0,q.initial,use?q.left:q.initial,use?q.twist:0]);
    }
    const result={...table,rows,...proofFont(packed.font,rows,table.imports,packed.authors)};
    return {result,tsv:log.map(x=>x.join("\t")).join("\n")+"\n"};
  }
  async function save(kind){
    if(running)return;
    busy(true);
    try{
      if(!scan)await examine();
      if(kind==="scan")return;
      report("補正を反映したフォントを検査しています。");
      await delay();
      if(abort)throw Error("保存を中止しました。");
      const {result,tsv}=assemble(),file=result.ps+".otf";
      const f=await new FontFace("PrintCopy",result.bytes).load();
      if(f.status!=="loaded")throw Error("補正後のフォントを読み込めません。");
      if(abort)throw Error("保存を中止しました。");
      if(kind==="zip"){
        const {files}=reportBook(result);
        files[file]=result.bytes;
        files["press.tsv"]=tsv;
        files["kana.json"]=JSON.stringify({...jobRecord(),press:record()})+"\n";
        files["README.txt"]+="\n試し刷り用　"+stage(plan)+" px 以上\n"+
          "kana.json は元の編集可能な原稿です。『試し刷り』で保存時の補正案と除外した字を再現できます。\n"+
          "press.tsv は枠外を含む検査です。Errors は各条件で目標と違った墨と白の個数差の絶対値を足したものです。\n"+
          "Curve pairs は交差の疑いがある曲線の組数。Handle change は折り返しを直す際のハンドルベクトルの最大変化量。\n"+
          "計算条件 [倍率, 横移動, 縦移動, 重み]　"+JSON.stringify(pressKit.plans[plan].plates)+"\n";
        download(result.ps+"-"+stage(plan)+".zip",formZip(files));
      }else download(file,result.bytes,"font/otf");
      report((kind==="zip"?"一式":"OTF")+"を保存しました。"+file);
    }finally{busy(false)}
  }
  async function open(key){
    if(box.open)return;
    if(activePage!==edition){
      activePage=edition;table=null;clear();
    }
    if(keys.includes(key)&&plan!==key){plan=key;clear()}
    screen=stage(plan);
    focus=ready.find(s=>s.c===letter)??ready.find(s=>s.c==="さ");
    el("pressZoom").checked=false;anchor=null;
    if(!tools){
      const {instance}=await WebAssembly.instantiate(await unpack64(pressKit.code),{});
      tools=pressTools(instance.exports);
    }
    report("原稿を変更せずに試せます。全字をまとめて保存することもできます。");
    update();list();box.showModal();box.scrollTop=0;
  }
  function bind(){
    for(const s of ready)el("pressGlyph").add(new Option(s.label,s.i));
    const on=(id,fn)=>{el(id).onclick=guard(fn)};
    el("pressGlyph").onchange=guard(()=>select(slots[+el("pressGlyph").value]));
    on("pressPrev",()=>turn(-1));on("pressNext",()=>turn(1));
    el("openPress").onclick=()=>run(()=>open());
    el("filePress").onclick=()=>run(()=>{if(!exporting){el("fileModal").close();return open()}});
    on("pressClose",()=>box.close());
    box.oncancel=e=>{if(running){e.preventDefault();abort=true}};
    on("pressStop",()=>{abort=true});
    chooseBy("pressSizes","plan",guard(key=>{
      if(key!==plan){
        plan=key;screen=stage(key);clear();update();report("補正の対象を変更しました。");
      }
    }));
    chooseBy("pressCheck","screen",guard(n=>{screen=+n;anchor=null;update()}));
    el("pressThreshold").onchange=el("pressZoom").onchange=guard(()=>{anchor=null;update()});
    el("pressUse").onchange=guard(()=>{
      chosen.set(focus.i,el("pressUse").checked);update();list();
    });
    el("pressWhere").onchange=guard(list);
    for(const id of images)on(id,e=>{
      if(running)return;
      const rect=el(id).getBoundingClientRect(),w=Math.min(rect.width,rect.height);
      const rel=(a,l,b)=>clampValue((a-l-(b-w)/2)/w,0,1);
      anchor=[view.x+rel(e.clientX,rect.left,rect.width)*view.side,
              view.y+rel(e.clientY,rect.top,rect.height)*view.side];
      el("pressZoom").checked=true;update();
    });
    on("pressScan",()=>save("scan"));
    on("pressSvg",()=>{
      const item=read(focus),row=selected(focus.i)?item.out:item.row;
      download(codeName(row.c)+"-"+focus.gid+".svg",syllableSVG(row),"image/svg+xml");
    });
    on("pressOTF",()=>save("otf"));on("pressZip",()=>save("zip"));
  }
  return {bind,open,restore,record,read,assemble,ready};
}
const proofBoard=printBench();
