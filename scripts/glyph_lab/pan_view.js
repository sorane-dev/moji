'use strict';
const $ = id => document.getElementById(id);
const number = n => n.toLocaleString('ja-JP');
const pct = n => (100*n).toFixed(2)+'%';
const tags = {Mincho:'明朝',Gothic:'ゴシック',Both:'両書体',Kage:'KAGE版',Flow:'輪郭補正版',Blend:'Noto併用版',Reference:'IPAmj試作',Base:'KAGE配布版'};
const origins = {
  I:'IPAmj明朝から復元', G:'追加文字行政事務標準明朝から復元',
  S:'Noto Sans CJK JPから復元', R:'Noto Serif CJK JPから復元',
  F:'KAGEの輪郭を学習モデルで補正', D:'GlyphWikiの定義 jmj-059401 から直接描画', K:'文選 v0.9.0（KAGE）から復元', P:'文選 v0.9.0（KAGE）の原字', T:'明朝から書体変換', B:'空白'
};
const weights = [300,400,500,600,700];
const titles = ['Light','Regular','Medium','SemiBold','Bold'];
const params = new URLSearchParams(location.search);
const comparing = params.get('mj')==='1';
const regularOnly = () => comparing && edition.mode!=='variable';
const titleOf = s => comparing ? tags[s] : '文選'+tags[s];
const cache = new Map(), look = new Map(), byUnicode = new Map(), variations = new Map();
const rows = {}, review = {};
let edition, styles, groups, style, group, picked, phrase=[], queryText='', page=0, filtered=[];
let errorCount=0, pending=0, browserReady=false;
const pageSize = 24;
const make = (tag,content,cls) => {
  const e=document.createElement(tag);
  if(content!=null)e.textContent=content;
  if(cls)e.className=cls;
  return e;
};
function button(label,run) {
  const e=make('button',label);
  e.type='button';
  e.addEventListener('click',run);
  return e;
}
async function json(path) {
  const r=await fetch(path,{cache:'no-store'});
  if(!r.ok)throw Error('見本データが見つかりません '+path);
  return r.json();
}
function warn(message='') {
  $('alert').textContent=message;
  $('alert').hidden=!message;
}
function unicode(q) {return q.map(c=>'U+'+c.toString(16).toUpperCase().padStart(4,'0')).join(' ');}
function fullName(r) {return r.id || r.key;}
function unicodeText(r){
  const seq=r.codes[0];
  return seq?String.fromCodePoint(...seq):'';
}
function codeText(r) {
  return r.codes.length?r.codes.slice(0,3).map(unicode).join(' / '):'縦書き専用';
}
function tab(box,value,text,selected,run) {
  const el=button(text,run);
  el.dataset.key=value;
  el.setAttribute('aria-pressed',value===selected);
  box.append(el);
  return el;
}
function mark(box,value) {
  for(const el of box.children) el.setAttribute('aria-pressed',el.dataset.key===String(value));
}
function active() {return style==='Both'?styles:[style];}
function primary() {return active()[0];}
function attr(s,r) {return review[s]?.[r.g];}
function face(s,g) {return edition.faces[s]?.[g];}
function item(g,i) {return rows[g]?.[i];}
function record(s,r) {return attr(s,r)?.measures[r.i];}
function origin(s,r) {return s==='Base'?'P':attr(s,r)?.source[r.i];}
function keyOf(label) {
  return label.toUpperCase().replace(/^(MJ|GJ)(\d{1,6})$/,(_,g,n)=>g+n.padStart(6,'0'));
}
function findLabel(word) {
  const t=word.toUpperCase().trim();
  if(look.has(keyOf(t)))return look.get(keyOf(t));
  const m=t.match(/^(MJ|GJ|EX)[:\-](\d+)$/);
  if(m&&+m[2]>0)return item(m[1],Number(m[2]));
  if(/^U\+[0-9A-F]{4,6}(?:[ _]U\+[0-9A-F]{4,6})?$/.test(t)) {
    return byUnicode.get(t.split(/[ _]/).map(x=>parseInt(x.slice(2),16)).join('-'));
  }
}
function parse(text) {
  const result=[],absent=[];
  if(!text.trim())return {result,absent:['文字を入力してください']};
  const single=findLabel(text);
  if(single)return {result:[single],absent};
  const tokens=text.match(/(?:MJ|GJ|EX)(?:[:\-]\d{1,6}|\d{6})|U\+[\da-f]{4,6}(?:[ _]U\+(?:E01[\da-f]{2}|FE0[\da-f]))?|.[\uFE00-\uFE0F\u{E0100}-\u{E01EF}]?/giu)||[];
  for(const token of tokens){
    const cp=Array.from(token,ch=>ch.codePointAt(0));
    const r=findLabel(token)||byUnicode.get(cp.join('-'));
    if(!r)absent.push(cp.length>2?token:unicode(cp));
    else result.push(r);
  }
  return {result,absent};
}
function index(list) {
  for(const g of groups){
    const array=rows[g]=[];
    for(let i=1;i<list[g].length;i++){
      const [id,codes,v]=list[g][i];
      const r={g,i,id,key:g+'-'+String(i).padStart(5,'0'),codes,v};
      array[i]=r;
      look.set(r.key,r);
      if(!look.has(id))look.set(id,r);
      for(const q of codes) {
        const key=q.join('-');
        if(!byUnicode.has(key))byUnicode.set(key,r);
        if(!variations.has(q[0]))variations.set(q[0],new Set());
        variations.get(q[0]).add(r);
      }
    }
    for(const r of array.slice(1)) if(r.v&&array[r.v])array[r.v].alternate=r;
  }
}
function status(){
  $('network').textContent=errorCount?'フォントの読み込みに失敗しました':pending?'字形を準備中…':'';
  document.querySelector('main').dataset.busy=String(pending||!browserReady?1:0);
}
function loadFace(s,r,prior) {
  const f=face(s,r.g);
  if(s==='Base')prior=true;
  if(prior && !f.prior && !face('Reference',r.g)?.prior)throw Error('配布版の見本がありません');
  const chunk=Math.floor(r.i/edition.span);
  const name=prior?'Prior'+s+r.g:'Study'+s+r.g+'p'+chunk;
  if(!cache.has(name)){
    const url=prior?'prior/'+(f.prior||face('Reference',r.g)?.prior):'fonts/'+f.folder+'/'+chunk+'.woff2';
    const font=new FontFace(name,'url("'+url+'") format("woff2")',{weight:regularOnly() && !prior && s!=='Reference'?'400':'300 700',style:'normal',display:'block'});
    pending++;
    status();
    const done=font.load().then(()=>{
      document.fonts.add(font);
      return name;
    }).catch(err=>{
      errorCount++;
      console.error(url,err);
      return null;
    }).finally(()=>{pending--;status();});
    cache.set(name,done);
  }
  return cache.get(name);
}
function stamp(el,s,r,prior,w) {
  if(!face(s,r.g)){el.append(make('span','準備中','muted'));return;}
  const ink=make('span',null,'glyph');
  ink.dataset.loading='1';
  ink.setAttribute('aria-hidden','true');
  if(w)ink.style.fontWeight=String(w);
  el.append(ink);
  loadFace(s,r,prior).then(name=>{
    delete ink.dataset.loading;
    if(!name){ink.dataset.error='1';return;}
    ink.style.fontFamily=name;
    ink.textContent=String.fromCodePoint(0xf0000+r.i);
  });
  return ink;
}
function select(r,replace=false,scroll=false) {
  if(!r)return;
  const was=phrase.findIndex(x=>x===picked);
  if(replace&&was>=0) {
    phrase[was]=r;
    if(r.codes[0]&&r.g!=='GJ')queryText=phrase.map(x=>x.g==='GJ'||!x.codes[0]?x.id:unicodeText(x)).join('');
    else queryText=phrase.map(x=>x.id).join(' ');
    $('query').value=queryText;
  }
  picked=r;
  renderStage();
  detail();
  for(const el of $('tiles').children)el.setAttribute('aria-current',el.dataset.key===r.key);
  sync();
  if(scroll)$('stage').scrollIntoView({block:'start'});
}
function stageRow(s,prior) {
  const block=make('div',null,'strip-block');
  const label=comparing?(prior?'KAGE配布版 v0.9.0':tags[s]):titleOf(s)+(prior?'　v0.9.0':'　試作');
  block.append(make('div',label+'　'+$('weight').value,'strip-title'));
  const strip=make('div',null,'strip');
  strip.style.setProperty('--vert-count',Math.max(1,Math.min(phrase.length,Math.floor(400/Number($('size').value)))));
  for(const r of phrase) {
    const shown=$('vertical').checked&&r.alternate?r.alternate:r;
    const el=button('',()=>select(r));
    el.className='pick'+(r===picked?' selected':'');
    el.title=fullName(shown)+'　'+codeText(shown);
    el.setAttribute('aria-label',el.title);
    el.setAttribute('aria-pressed',r===picked);
    stamp(el,s,shown,prior);
    if(comparing){
      el.dataset.origin=prior?'P':origin(s,shown);
      el.title+='　'+(origins[el.dataset.origin]||'');
    }
    strip.append(el);
  }
  block.append(strip);
  return block;
}
function renderStage(){
  $('strips').replaceChildren();
  $('strips').classList.toggle('grid',$('grid').checked);
  $('strips').classList.toggle('vertical',$('vertical').checked);
  for(const s of active()){
    $('strips').append(stageRow(s,false));
    if($('vs').checked && (!comparing||s===primary()))$('strips').append(stageRow(s,true));
  }
}
function matrixRow(s,r,prior) {
  const block=make('div',null,'series-block');
  const name=comparing?(prior?'KAGE配布版 v0.9.0':tags[s]):titleOf(s)+'　'+(prior?'配布版 v0.9.0':'試作');
  block.append(make('div',name,'series-name'));
  const line=make('div',null,'series-row');
  for(const w of regularOnly()?[400]:weights){
    const box=make('div');
    stamp(box,s,r,prior,w);
    line.append(box);
  }
  block.append(line);
  return block;
}
function explanation(s,r) {
  const line=make('div',null,'pair');
  line.append(make('strong',tags[s]),make('span',origins[origin(s,r)]||'準備中'));
  if(comparing || attr(s,r)?.fidelity){
    const scores=attr(s,r)?.fidelity?.[r.i];
    if(scores)line.append(make('span','字母との重なり 128 px'),make('b',pct(scores[1])));
    const same=attr(s,r)?.equal?.[r.i];
    if(same)line.append(make('span','標準400で同形（128 px）　'+same.map(i=>fullName(item(r.g,i))).join('・'),'warn'));
    if(same && face(s,r.g)?.confirmed)line.append(make('span','元のKAGE定義から直接描画しても同形（2,000 px）','muted'));
    if(origin(s,r)==='D')line.append(make('span','配布版で重複したMJ059402との違いを復元','muted'));
    const test=attr(s,r)?.holdout?.[r.i];
    if(test){
      const [,,a,b]=test;
      line.append(make('span','未学習の部首　Notoとの重なり 128 px'),make('b',pct(a)+' → '+pct(b),b<a-.000001?'warn':null));
    }
    if(s==='Reference')line.append(make('span','比較用・配布対象外','muted'));
    return line;
  }
  const m=record(s,r);
  if(m){
    line.append(make('span','標準400の一致度'),make('b',m[0]===null?pct(m[1]):pct(m[0])+' → '+pct(m[1])));
    for(const [size,a,b] of [[24,m[2],m[3]],[128,m[4],m[5]]]) {
      const val=make('span',size+' px 内白　'+a+' → '+b,a!==b?'warn':null);
      val.title='原字 → 試作';
      line.append(val);
    }
  }
  return line;
}
function detail(){
  const shown=$('vertical').checked&&picked.alternate?picked.alternate:picked;
  $('identity').textContent=fullName(shown);
  $('codes').textContent=codeText(shown);
  $('codes').title=shown.codes.map(unicode).join(' / ');
  $('copy').disabled=!shown.codes.length;
  $('copied').textContent='';
  const variants=[...(variations.get(picked.codes[0]?.[0])||[])];
  $('chooseVariant').hidden=variants.length<2;
  $('variant').replaceChildren();
  for(const r of variants) {
    const opt=make('option',fullName(r)+'　'+codeText(r));
    opt.value=r.key; opt.selected=r===picked;
    $('variant').append(opt);
  }
  $('back').disabled=picked.i===1;
  $('forward').disabled=picked.i===rows[picked.g].length-1;
  $('series').replaceChildren();
  $('reading').replaceChildren();
  for(const s of active()){
    if(!face(s,shown.g))continue;
    $('series').append(matrixRow(s,shown,false));
    if($('vs').checked && (!comparing||s===primary()))$('series').append(matrixRow(s,shown,true));
    $('reading').append(explanation(s,shown));
  }
}

function gain(r) {
  const val=attr('Flow',r)?.holdout?.[r.i];
  return val ? val[3]-val[2] : undefined;
}
function options() {
  const s=primary();
  const rule=$('filter').value;
  const filter=r=>{
    const label=origin(s,r),m=record(s,r);
    switch(rule){
      case 'variants':return r.codes.some(q=>q.length>1);
      case 'blend-noto':return origin('Blend',r)==='R';
      case 'blend-kage':return ['D','K'].includes(origin('Blend',r));
      case 'flow':return origin('Flow',r)==='F';
      case 'flow-better':return gain(r)>.000001;
      case 'flow-worse':return gain(r)<-.000001;
      case 'kage-same':return !!attr('Kage',r)?.equal?.[r.i];
      case 'vertical':return !r.codes.length;
      case 'reference':return ['I','G','S','R'].includes(label);
      case 'release':return ['K','D','F'].includes(label);
      case 'transfer':return label==='T';
      case 'low':return !!m;
      case 'small':return m&&m[2]!==m[3];
      case 'large':return m&&m[4]!==m[5];
      default:return true;
    }
  };
  filtered=rows[group].slice(1).filter(filter);
  if(rule==='flow-better'||rule==='flow-worse')filtered.sort((a,b)=>Math.abs(gain(b))-Math.abs(gain(a)));
  if(rule==='low')filtered.sort((a,b)=>record(s,a)[1]-record(s,b)[1]);
  page=0;
  mark($('groups'),group);
}
function showPage(){
  const start=page*pageSize;
  const list=filtered.slice(start,start+pageSize);
  const s=primary();
  $('tiles').replaceChildren();
  for(const r of list) {
    const box=button('',()=>use([r],r,r.g==='GJ'||!r.codes.length?r.id:unicodeText(r),true));
    box.className='tile';
    box.dataset.key=r.key;
    box.title=fullName(r)+'　'+codeText(r)+'　'+(origins[origin(s,r)]||'');
    box.setAttribute('aria-label',box.title);
    box.setAttribute('aria-current',r===picked);
    stamp(box,s,r,false);
    box.append(make('small',fullName(r)));
    $('tiles').append(box);
  }
  const total=filtered.length;
  $('page').textContent=total?number(start+1)+'–'+number(start+list.length)+' / '+number(total)+'字形':'該当する字形はありません';
  $('prev').disabled=page===0;
  $('next').disabled=start+pageSize>=total;
  const faceCount=rows[group].length-1;
  $('coverage').textContent=tags[s]+' '+group+'　'+number(faceCount)+'字形（空白・縦用を含む）';
}
function updateWeight(){
  const w=$('weight').value;
  document.documentElement.style.setProperty('--w',w);
  $('wValue').value=w;
  mark($('marks'),w);
  mark($('headings'),w);
  for(const el of document.querySelectorAll('.strip-title'))el.textContent=el.textContent.replace(/\d{3}$/,w);
}
function setWeight(w){$('weight').value=w;updateWeight();sync();}
function updateSize(){
  document.documentElement.style.setProperty('--size',$('size').value+'px');
  $('sizeValue').value=$('size').value+' px';
  if($('vertical').checked)renderStage();
}
function sync(){
  if(!picked)return;
  const p=new URLSearchParams();
  if(comparing)p.set('mj','1');
  if(!$('masterBox').hidden)p.set('master',$('master').value);
  p.set('text',queryText);
  p.set('glyph',picked.key);
  p.set('style',style);
  if($('weight').value!=='400')p.set('w',$('weight').value);
  p.set('size',$('size').value);
  for(const key of ['vs','vertical','grid'])if($(key).checked)p.set(key,'1');
  history.replaceState(null,'','?'+p.toString());
}
function use(list,target,text,scroll=false) {
  if(!list.length)return;
  if(!list.includes(target))target=list[0];
  phrase=list;
  queryText=text;
  $('query').value=text;
  const change=group!==target.g;
  if(change) {
    group=target.g;
    $('filter').value='all';
    options();
  }
  if(change||!scroll) {
    const hit=filtered.indexOf(target);
    if(hit>=0)page=Math.floor(hit/pageSize);
    showPage();
  }
  select(target,false,scroll);
}
function submit(value){
  const {result,absent}=parse(value);
  if(result.length>40) {warn('見本は一度に40字形まで表示できます。');return;}
  if(!result.length){warn('該当する字形がありません。文字または図形番号を確認してください。');return;}
  warn(absent.length?'未収録のため省いた文字　'+absent.slice(0,8).join('　'):'');
  use(result,result[0],value);
}
function chooseStyle(s) {
  if(!styles.includes(s)&&s!=='Both')return;
  style=s;
  mark($('styles'),style);
  if(!face(primary(),group))group=Object.keys(edition.faces[primary()])[0];
  options();
  showPage();
  renderStage();
  detail();
  sync();
}
function jump(step){
  const r=item(picked.g,picked.i+step);
  if(!r)return;
  const list=phrase.slice();
  const at=list.indexOf(picked);
  list[at]=r;
  use(list,r,list.map(x=>x.g==='GJ'||!x.codes.length?x.id:unicodeText(x)).join(''));
}
function bind(){
  $('form').onsubmit=e=>{e.preventDefault();submit($('query').value);};
  $('back').onclick=()=>jump(-1);
  $('forward').onclick=()=>jump(1);
  $('copy').onclick=async()=>{
    try{
      await navigator.clipboard.writeText(unicodeText(picked));
      $('copied').textContent='コピーしました';
    }catch{
      $('copied').textContent='コピーできませんでした';
    }
  };
  $('variant').onchange=()=>select(look.get($('variant').value),true);
  $('weight').oninput=updateWeight;
  $('weight').onchange=sync;
  $('size').oninput=updateSize;
  $('size').onchange=sync;
  for(const key of ['vs','grid','vertical'])$(key).onchange=()=>{renderStage();detail();sync();};
  for(const s of [...styles,...(styles.length>=2?['Both']:[])])tab($('styles'),s,tags[s],style,()=>chooseStyle(s));
  for(const g of groups)tab($('groups'),g,g,group,()=>{group=g;$('filter').value='all';options();showPage();});
  weights.forEach((w,i)=>{
    tab($('marks'),w,w,400,()=>setWeight(w));
    const top=tab($('headings'),w,w,400,()=>setWeight(w));
    top.append(make('small',titles[i]));
  });
  $('filter').onchange=()=>{options();showPage();};
  $('prev').onclick=()=>{if(page>0){page--;showPage();}};
  $('next').onclick=()=>{if((page+1)*pageSize<filtered.length){page++;showPage();}};
  $('notes').addEventListener('toggle',()=>{if($('notes').open && location.hash==='#notes')$('notes').scrollIntoView();});
  document.querySelector('a[href="#notes"]').onclick=()=>{$('notes').open=true;};
}
function samples(){
  const list=[];
  if(groups.includes('MJ')){
    list.push(['漢字','文選明朝永国龍齋邉'],['かな','あかつきの空。かぜ'],['異体字',Array.from(variations.get(0x9089)||[]).slice(0,8).map(r=>r.key).join('')]);
  }
  if(groups.includes('GJ'))list.push(['GJ','GJ007130GJ006809GJ008818GJ007027GJ006929GJ006830GJ007853GJ001476']);
  if(groups.includes('EX')){
    const q=[1,47,98,1590,20536,29371,40320,46320].map(i=>rows.EX[i].key).join('');
    list.push(['EX',q]);
  }
  if(groups.length===3)list.unshift(['混植','文選明朝GJ007130永邉EX-42107']);
  if(comparing){
    list.unshift(['字母比較','文選明朝永國龍邊逢髙']);
    if(edition.faces.Flow){
      const measured=rows.MJ.slice(1).filter(r=>gain(r)!==undefined).sort((a,b)=>gain(a)-gain(b));
      const text=items=>items.map(r=>r.key).join('');
      list.push(['重なりが増えた例',text(measured.filter(r=>gain(r)>.000001).slice(-8).reverse())],
                ['重なりが減った例',text(measured.filter(r=>gain(r)<-.000001).slice(0,8))]);
    }
    if(edition.faces.Kage?.MJ?.sources?.D){
      list.push(['MJ059401の描き分け','MJ059401MJ059402MJ059399MJ059400'],['同形の例','MJ007459MJ057061MJ003782MJ003783']);
    }
    list.push(['逢の異体字',Array.from(variations.get(0x9022)||[]).map(r=>r.key).join('')]);
  }
  for(const [name,val] of list){
    if(!val)continue;
    $('presets').append(button(name,()=>submit(val)));
  }
  return list[0][1];
}
async function start(){
  edition=await json(comparing?'comparison.json':'edition.json');
  const nav=$('compareNav');
  if(comparing){
    nav.hidden=false;
    nav.href=edition.mode==='variable'?'?master=Kage':'./';nav.textContent='全書体の見本';
    document.title='文選明朝 MJ ｜ 字母の比較';
    document.querySelector('.identity span').textContent='明朝 MJ　字母の比較';
    tags.Both='すべて';
    document.body.classList.add('comparison');
    document.body.classList.toggle('static',regularOnly());
    $('comparisonHelp').hidden=false;
    const r=edition.faces.Blend.MJ.sources;
    const k=edition.faces.Kage?.MJ;
    const flow=edition.faces.Flow?.MJ;
    const main=k?.sources.D?'KAGE版は文選 v0.9.0 から'+number(k.sources.K)+'字形、GlyphWikiから直接'+k.sources.D+'字形を復元しました。':
      edition.mode==='release'?'KAGE配布版は文選 v0.9.0 です。':'KAGE版はすべて文選 v0.9.0 の字形から復元しました。';
    const learned=flow?' 輪郭補正版はこのうち'+number(flow.sources.F)+'字形を学習モデルで補正。':'';
    $('comparisonHelp').textContent=main+learned+' Noto併用版はKAGE '+number(r.K+(r.D||0))+'字形とNoto Serif '+number(r.R)+'字形。IPAmj試作は比較用です。';
    $('filter').replaceChildren();
    for(const [value,label] of [['all','収録順'],['variants','異体字セレクタあり'],['blend-noto','併用版でNotoを採用'],['blend-kage','併用版でもKAGEを維持'],['vertical','縦書き専用']]){
      const opt=make('option',label);opt.value=value;$('filter').append(opt);
    }
    $('explainWeights').textContent=regularOnly()?'標準ウェイト400で字母の違いを比較します。文字を選ぶと下段にその字の拡大見本と出典を表示します。':'標準400の字形と、太さを変えたときの輪郭を比較できます。文字を選ぶと各版の太さを5段階で表示します。';
    $('explainMeasure').textContent='字母との重なりは、各版の元にした字形と復元後の標準400を同じ位置で描き、128 pxの濃淡を含めて比較したIoUです。';
    $('explainLimits').textContent='この値は元の字形を保てたかを示します。IPAmjとの一致率や、字体の正しさを示す指標ではありません。';
    if(k?.same){
      if(k.confirmed)$('explainLimits').textContent+=' KAGE版で同形の'+number(k.confirmed)+'組は、MJ番号と異体字に対応する定義から直接描画しても2,000 pxで一致しました。';
      const opt=make('option','KAGE版で同形の異体字（'+number(k.same)+'組）');
      opt.value='kage-same';$('filter').append(opt);
    }
    $('explainSources').textContent='KAGE版とNoto併用版にはIPAmjの字形を使っていません。太さの推定にはNoto Serif CJK JPの学習結果を使います。';
    if(flow){
      for(const [value,label] of [['flow','輪郭補正を適用'],['flow-better','補正でNotoとの重なりが増加'],['flow-worse','補正でNotoとの重なりが減少']]){
        const opt=make('option',label);opt.value=value;$('filter').append(opt);
      }
      $('explainMeasure').textContent+=' 輪郭補正版ではKAGEの原字からの変更量が反映されます。';
      $('explainLimits').textContent+=' 学習から外した20部首の1,280字では、KAGE版と輪郭補正版をそれぞれNoto Serifと比較し、標準400の重なりを矢印の前後に示します。一覧は変化の大きい順です。';
      $('explainSources').textContent+=' 輪郭補正版はKAGEの画像から各点の移動を予測します。学習にはNoto Serifを使いました。';
    }
    if(edition.mode==='release')$('vs').parentElement.hidden=true;
    if(regularOnly())$('weight').closest('.parameter').hidden=true;
  }else{
    const compare=await fetch('comparison.json',{cache:'no-store'}).catch(()=>null);
    nav.hidden=!compare?.ok;
    if(compare?.ok){
      const available=await compare.json();
      if(available.mode==='variable'&&available.checked&&edition.faces.Mincho?.MJ){
        const current=edition.faces.Mincho.MJ;
        if(available.span!==edition.span||available.roster!==edition.roster||
            available.faces.Reference.MJ.folder!==current.folder||
            !['Kage','Blend'].every(s=>available.faces[s].MJ.count===current.count)){
          throw Error('明朝MJの字母と収録表が一致しません');
        }
        const master=params.get('master')||'Kage';
        if(available.faces.Flow?.MJ?.count===current.count){
          const opt=make('option',tags.Flow);opt.value='Flow';$('master').append(opt);
        }
        if(![...$('master').options].some(opt=>opt.value===master))throw Error('字母の指定が不正です');
        $('master').value=master;
        $('masterBox').hidden=false;
        $('master').onchange=()=>{
          const url=new URL(location.href);
          url.searchParams.set('master',$('master').value);
          location.assign(url);
        };
        edition.faces.Mincho.MJ=available.faces[master].MJ;
        nav.href='?mj=1&style='+master;
        edition.downloads=available.downloads;
        edition.collections=available.collections;
        edition.specimen=available.specimen;
        edition.experiment=available.experiment;
        const label=master==='Reference'?'IPAmj明朝の字形を使った比較用の試作です。':
          master==='Flow'?'KAGE画像を基に、Noto Serifで学習したモデルで輪郭を補正しました。':
          '字母との重なりは、復元元のKAGEまたはNotoと標準400の比較です。';
        $('explainSources').textContent='明朝MJは'+tags[master]+'を表示中です。'+label+
          '明朝GJは追加文字行政事務標準明朝、明朝EXは文選とNoto Serif、ゴシックは文選とNoto Sans、書体変換したGJを使っています。';
      }
    }
  }
  styles=Object.keys(edition.faces);
  groups=['MJ','GJ','EX'].filter(g=>styles.every(s=>face(s,g)));
  if(!groups.length)throw Error('両書体の共通の見本がありません');
  const table=await json(edition.roster);
  index(table);
  for(const s of styles){
    review[s]={};
    await Promise.all(groups.map(async g=>{
      if(s==='Base')return;
      const meta=face(s,g);
      const payload=await json('fonts/'+meta.folder+'/review.json?v='+meta.lookup);
      if(payload.source.length!==rows[g].length||meta.count!==rows[g].length)throw Error('収録表とフォントの字形数が一致しません');
      review[s][g]=payload;
    }));
  }
  style=params.get('style');
  if(!styles.includes(style))style=styles.length>=2?'Both':styles[0];
  group=groups[0];
  bind();
  const initial=samples();
  const target=findLabel(params.get('glyph')||'');
  const text=params.get('text')||params.get('id')||initial;
  const {result,absent}=parse(text);
  for(const key of ['vs','vertical','grid'])$(key).checked=params.get(key)==='1';
  if(edition.mode==='release')$('vs').checked=false;
  $('size').value=params.get('size')||(innerWidth<740?'62':'96');
  $('weight').value=regularOnly()?'400':(params.get('w')||'400');
  updateWeight();
  options();
  const list=result.length&&result.length<=40?result:parse(initial).result;
  if(!list.length)throw Error('初期表示の字形がありません');
  use(list,target||(params.size===0&&list.find(r=>r.g==='GJ'))||list[0],result.length&&result.length<=40?text:initial);
  updateSize();
  if(absent.length)warn('未収録の文字があります。入力欄をご確認ください。');
  const names=styles.map(titleOf).join('・');
  $('status').textContent=names+' の '+groups.join('、')+' 面を表示中です。'+(edition.checked?'全整数ウェイトの検査済みです。':'検証中の見本です。');
  if(comparing)$('status').textContent=regularOnly()?'文選明朝 MJ の標準ウェイト比較です。':'文選明朝 MJ の可変版です。300から700の整数ウェイトを検査しました。';
  if(edition.specimen){
    const textView=$('textNav');
    textView.hidden=false;
    const link=()=>{
      const target=comparing?style:$('master').value;
      const alt=['Blend','Flow'].includes(target)?target:'Gothic';
      textView.href='text/?right='+alt+'&w='+$('weight').value+($('vertical').checked?'&vertical=1':'');
    };
    link();textView.onclick=link;
  }
  if(edition.collections?.length){
    const box=$('collections');
    box.append(make('h3','明朝・ゴシックの全3面'),make('p','MJ・GJ・EXを一つにまとめた可変フォントです。明朝MJにはKAGE版を収録しています。'));
    for(const link of edition.collections){
      const a=make('a',link.label);a.href=link.path;a.download='';a.title='SHA-256 '+link.sha256;
      box.append(a,make('br'));
    }
  }
  if(edition.downloads?.length){
    $('sourceNav').textContent='フォントと出典';
    $('sourceNav').onclick=()=>{$('notes').open=true;};
    $('packages').append(make('h3','明朝MJの単体版'),make('p','ローカルでの確認用です。各ZIPに字形ごとの出典とライセンスを同梱しました。'));
  }
  for(const link of (edition.downloads||[])){
    const a=make('a','明朝MJ　'+link.label);
    a.href=link.path;
    a.title='SHA-256 '+link.sha256;
    a.download='';
    $('packages').append(a,make('br'));
  }
  if(edition.experiment){
    const link=edition.experiment;
    const a=make('a',link.label);a.href=link.path;a.download='';a.title='SHA-256 '+link.sha256;
    $('packages').append(make('h3','学習モデルの比較用'),make('p','KAGE版の一部を補正した実験版です。3面を収録したOTCには含めていません。'),a);
  }
  $('content').hidden=false;
  $('load').hidden=true;
  $('notes').open=location.hash==='#notes';
  browserReady=true;
  status();
}
start().catch(e=>{
  $('load').textContent='見本を開けませんでした。'+e.message;
  console.error(e);
});
