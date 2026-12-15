// A saved job contains explicit instructions and local reference plates,
// never a serialized model, executable code, or the source font file.
function jobRecord(){
  const {profile,set,custom,config,imported:source}=planState;
  const imported=source?{format:source.format,style:source.style,rows:source.rows}:null;
  const hand=custom&&Object.fromEntries(Object.entries(custom).map(([c,x])=>[c,btoa(String.fromCharCode(...x))]));
  return {format:"ink-lab-kana/1",version:packed.version,profile,set,config,hand,imported,letter,
    line:el("line").value,direction,size:+el("size").value};
}
function requireData(ok){if(!ok)throw Error("編集記録の版・数値・文字を確認してください。")}
const bounded=(v,limit)=>Number.isFinite(v)&&Math.abs(v)<=limit;
const arrayIs=(v,n,limit)=>Array.isArray(v)&&v.length===n&&v.every(t=>bounded(t,limit));
function entries(v,limit=180){
  requireData(v&&typeof v==="object"&&!Array.isArray(v)&&Object.keys(v).length<=limit);
  return Object.entries(v);
}
function validateStyle(x){
  requireData(arrayIs(x.design,5,1)&&[1,3].includes(x.guard)&&bounded(x.white,.36001));
  requireData(typeof x.adjust==="boolean"&&["plain","synth"].includes(x.kind)&&x.amount>=0&&bounded(x.amount,1));
}
function validateConfig(config){
  validateStyle(config);
  requireData(["morph","separate","openings","prior"].includes(config.method));
  requireData(["paste","average","match"].includes(config.mode));
  const supported=c=>Array.from(c).length===1&&isBody(c);
  for(const [c,k] of entries(config.manual))requireData(supported(c)&&Number.isInteger(k)&&packed.forms[c][k]);
  for(const [c,opt] of entries(config.pinned)){requireData(supported(c));validateStyle(opt)}
  for(const [c,row] of entries(config.locks)){
    requireData(supported(c)&&row.c===c&&Number.isInteger(row.k)&&config.manual[c]===row.k);
    const [b,h]=packed.forms[c][row.k].signature;
    requireData(row.b===b&&row.holes===h&&arrayIs(row.r,b+h,2048)&&row.r.every(n=>Number.isInteger(n)&&n>0));
    requireData(sumOf(row.r)<=1400&&arrayIs(row.x,6*sumOf(row.r),250));
    requireData(studio.ops.press(row.x,row.r,b)[0]);
  }
  for(const [id,commands] of entries(config.touches,256)){
    const [c]=id,k=Number(id.slice(1));
    requireData(supported(c)&&Number.isInteger(k)&&id===c+k&&packed.forms[c][k]&&Array.isArray(commands)&&commands.length<=90);
    for(const {pick,base,axis} of commands){
      requireData(arrayIs(base,2,250)&&arrayIs(axis,2,1.001));
      requireData(pick==="on"||pick==="off"||pick&&supported(pick.c)&&arrayIs(pick.tip,2,250));
    }
  }
}
async function openSaved(doc){
  requireData(doc?.format==="ink-lab-kana/1"&&JSON.stringify(doc.version)===JSON.stringify(packed.version));
  const {config,profile,set,line,letter:c,size}=doc;
  requireData([0,1,2,3].includes(profile)&&typeof set==="string"&&Object.hasOwn(packed.samples,set));
  requireData(typeof line==="string"&&line.length<=160&&typeof c==="string"&&Array.from(c).length<3&&c.length);
  requireData(Number.isInteger(size)&&size>=16&&size<=112&&["row","col"].includes(doc.direction));
  validateConfig(config);
  let custom=null;
  if(doc.hand){
    custom={};
    for(const [name,str] of entries(doc.hand,108)){
      requireData(Array.from(name).length===1&&packed.observed.includes(name)&&typeof str==="string"&&str.length===21848);
      const alpha=Uint8Array.from(atob(str),s=>s.charCodeAt(0));
      requireData(alpha.length===16384);custom[name]=alpha;
    }
  }
  const imported=doc.imported?await importedPaths(packed.font,doc.imported):null;
  const next={config,profile,set,custom,imported};
  const old=context();
  letter=c;
  try{install(next,true)}catch(e){letter=old.letter;throw e}
  keep(old);
  contact=knot=0;direction=doc.direction;scope="all";mode="form";section=groupFor(letter);
  el("line").value=line;el("size").value=size;render(true);
  message("編集データを復元しました。");
}
function openFile(id,next){
  el(id).onchange=e=>{
    const file=e.target.files[0];e.target.value="";
    if(!file)return;
    run(async()=>{
      if(file.size>32000000)throw Error("ファイルが大きすぎます。32 MB 以内の JSON を選んでください。");
      let value;
      try{value=JSON.parse(await file.text())}
      catch{throw Error("JSON 形式のファイルを選んでください。")}
      await next(value);
    });
  };
}
function writeCredits(mixed){
  const files={"Training-OFL.txt":packed.licenses+"\n"};
  if(mixed)for(const [key,text] of Object.entries(packed.font.family.notices))files["kanji/"+key]=text;
  return files;
}
function reportBook(result){
  const {rows,imports,retained}=result;
  const files={...writeCredits(imports.length),"kana.json":JSON.stringify(jobRecord())+"\n"};
  let tsv="Glyph\tUnicode\tRole\tContours\tWidth\tHeight\tInk parts\tClosed whites\tCheck at 128px\n";
  let count=0;
  for(const [i,row] of [...rows,...imports].entries()){
    const extra=i>=rows.length,hidden=packed.font.hidden[i-packed.font.cmap.length];
    const role=extra?"kanji":hidden?hidden[0]:"kana";
    const gid=i+2,code=codeName(row.c);
    const where=hidden&&!extra?"variants/":"svg/";
    files[where+String(gid).padStart(4,"0")+"-"+code+".svg"]=syllableSVG(row);
    let signature="—",mark="";
    if(row.b!=null&&row.r.length&&!"\u3099\u309a".includes(row.c)){
      try{
        const alpha=shapeMask(studio.ops,row).ink.map(v=>clampValue(nearest(v*255),0,255));
        const [b,w]=studio.ops.study(0,alpha).slice(-3);
        signature=b+"/"+w;
        if(b!==row.b||w!==row.holes){mark="REVIEW ";count++}
      }catch{mark="MEASURE ";count++}
    }
    const extent=axis=>{
      const a=row.x.filter((v,j)=>j%2===axis);
      return a.length?((Math.max(...a)-Math.min(...a))*1000/128).toFixed(2):"0";
    };
    tsv+=[gid,code,role,row.r.length,extent(0),extent(1),row.b??"",row.holes??"",mark+signature].join("\t")+"\n";
  }
  files["check.tsv"]=tsv;
  files["README.txt"]=[
    "作字実験室　かなの作字室","SIL Open Font License 1.1",
    "全角 1,000、横組み基準は上端から 880、CFF 16.16 で保存。",
    "縦用の字形は vert / vrt2、別形は aalt / cv01–cv92 で選べます。",
    "一部の結合濁点・半濁点は ccmp で置換します。",
    "check.tsv の Width・Height は制御点も含む範囲。末尾の数字は128角の墨の組数と穴数です。",
    "REVIEW は印面のつながり方が輪郭と異なる箇所、MEASURE は計測不能。確認対象 "+count+" 件。",
    "未選択の別形が不安定なため基本形で代用した字　"+(retained.join(" ")||"なし"),
    "このフォントは試作です。各字の同定・字間・潰れ・出所は人が校正してください。",
    "kana.json には手元の手本を反映したときの画素が入ります。共有時はご注意ください。",
    "付属のフォントに関する著作権表示は Training-OFL.txt をお読みください。"
  ].join("\n")+"\n";
  return {files,count};
}

let exporting=false;
async function saveFont(zip){
  if(exporting)return;
  exporting=true;
  const timer=el("progress"),buttons=["otfOnly","zipAll","dismiss"];
  for(const id of buttons)el(id).disabled=true;
  timer.hidden=false;timer.value=0;
  show("exportInfo","かなと縦組み用の字形を作っています…");
  try{
    const proof=printed??await edition.font((n,total)=>{
      show("exportInfo","輪郭を計算しています　"+n+" / "+total);
      timer.value=90*n/total;
    });
    printed=proof;
    const name=proof.ps+".otf";
    const face=await new FontFace("InkCheck",proof.bytes).load();
    if(face.status!=="loaded")throw Error("ブラウザでフォントを再読込できません。");
    if(zip){
      show("exportInfo","輪郭と印面のつながり方を照合しています。");
      await new Promise(resolve=>setTimeout(resolve,20));
      const {files,count}=reportBook(proof);
      files[name]=proof.bytes;
      download(proof.ps+".zip",formZip(files));
      show("exportInfo","一式を保存しました。印面の確認対象は "+count+" 件。check.tsv に記録しました。");
    }else{
      download(name,proof.bytes,"font/otf");
      show("exportInfo","OTF を保存しました。検字表と権利表記は「一式を保存」に含まれます。");
    }
    timer.value=100;
  }finally{
    for(const id of buttons)el(id).disabled=false;
    exporting=false;
  }
}
async function addKanji(doc){
  const incoming=await importedPaths(packed.font,doc);
  if(!incoming.rows.length)throw Error("取り込める漢字がありません。かなの重複は除きました。");
  const byID=new Map((planState.imported?.rows??[]).map(t=>[t.cp,t]));
  for(const row of incoming.rows)byID.set(row.cp,row);
  if(byID.size>1500)throw Error("一度に追加できる漢字は1,500字です。");
  const imported={...incoming,rows:Array.from(byID.values())};
  revisePage(s=>{s.imported=imported},incoming.rows.length+"字を取り込みました。重複するかな "+incoming.skipped.length+"字は除きました。");
  section="han";renderShelf();
}
function bindStorage(){
  el("saveWork").onclick=()=>download("kana.json",JSON.stringify(jobRecord())+"\n","application/json");
  el("credits").onclick=()=>download("ink-lab-licenses.zip",formZip(writeCredits(true)));
  el("records").onclick=()=>el("jsonFile").click();
  el("importHan").onclick=()=>el("mixedFile").click();
  openFile("jsonFile",openSaved);openFile("mixedFile",addKanji);
  el("clearHan").onclick=()=>run(()=>revisePage(s=>{s.imported=null},"追加した漢字を外しました。"));
  el("export").onclick=()=>{
    const meta=packed.font;
    show("fileCount","かな・約物など "+meta.cmap.length+"字 ＋ 追加 "+edition.other.size+"字");
    el("progress").hidden=true;
    show("exportInfo","縦用・別形・結合文字用も "+meta.hidden.length+" 枠含みます。");
    el("fileModal").showModal();
  };
  el("fileModal").oncancel=e=>{if(exporting)e.preventDefault()};
  el("otfOnly").onclick=()=>run(()=>saveFont(false));
  el("zipAll").onclick=()=>run(()=>saveFont(true));
}
