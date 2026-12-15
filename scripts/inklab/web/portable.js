// A worker owns the inferrer. Stop abandons a partially drawn sample;
// changing the screen scale or threshold never resamples it.
function fieldWorker(){
 let engine;
 self.onmessage=async event=>{
   const m=event.data;
   try{
     if(m.kind==='load'){
        engine=await createField(m.bundle);
        postMessage({type:'ready',fast:engine.fused});return
     }
     const start=performance.now(),list=[];
     for(const [i,spec] of m.inputs.entries()){
        const sample=engine.draw(spec,i&&m.kind==='column'?list[0]:null,(step,total)=>{
          postMessage({type:'progress',i,step,total,count:m.inputs.length})
        });
        list.push(sample)
     }
     postMessage({type:'result',id:m.id,kind:m.kind,list,ms:performance.now()-start})
   }catch(e){postMessage({type:'error',message:e.message||String(e)})}
 }
}
const el=id=>document.getElementById(id),val=id=>el(id).value,number=k=>Number(val(k));
const make=(name,t='',c='')=>{const a=document.createElement(name);a.textContent=t;a.className=c;return a};
function options(target,rows){
 target.replaceChildren(...rows.map(([key,t])=>new Option(t,key)))
}
const data=JSON.parse(el('weights').textContent);
el('weights').remove();
const language=JSON.parse(el('language').textContent),rules=makeRules(language);
el('language').remove();
const model=data.data,bank=new Map(model.forms.map(a=>[a.char,a]));
const echo=c=>bank.get(c)?.sound||c;
const style=c=>{
 const f=bank.get(c);
 return !f||f.sound===f.char?c:(f.base||f.sound)+' '+f.char.codePointAt(0).toString(16).toUpperCase().slice(-3)
};
const version=data.meta.sha;
const labels={tokens:'字母だけを指定',flow:'配置あり・補正なし',clear:'字母と配置を指定',unweighted:'配置の読みやすさを問わない',gentle:'配置を弱く反映',extra:'配置を強く反映',lucid:'最後まで配置を反映',pressure:'字母の指定を強める',sharp:'字母と配置を強める',quiet:'配置の揺れを抑える',quiet_extra:'揺れを抑え指定を強める'};
const notice=model.credit+'　学習した配置、生成器、輪郭化による試作。モデルの基となる切り抜きには Kotomiya07/kuzushiji-dataset-coco 版を利用。';
let answer,worker,ready=false,current=null,revision=0,serial=0;
const query=new URLSearchParams(location.hash.slice(1)||location.search);
function say(text,bad=false){
 el('message').className=bad?'caution':'sub';el('message').textContent=text
}
function save(name,blob){
 const url=URL.createObjectURL(blob),a=make('a');a.download=name;a.href=url;a.click();setTimeout(()=>URL.revokeObjectURL(url),4000)
}
function write(name,body,type='application/json'){save(name,new Blob([body],{type}))}
function controls(){
 el('stop').hidden=!current;
 el('generate').disabled=el('another').disabled=!ready||!!current;
 el('archive').disabled=!ready||!!current;
 el('read').disabled=!!current;
 for(const s of ['cut','detail','reset'])el(s).disabled=current?.kind==='singles'
}
function progress(value){el('progress').style.width=(100*Math.min(value,1))+'%'}
function done(){current=null;progress(0);controls()}
function fail(e){say(e,true);el('saving').textContent=e;done()}

function boot(auto){
 ready=false;controls();progress(.05);
 const code=el('network').textContent+'\n('+fieldWorker.toString()+')()';
 const file=URL.createObjectURL(new Blob([code],{type:'text/javascript'}));
 worker=new Worker(file);
 worker.onerror=e=>{URL.revokeObjectURL(file);fail(e.message||'モデルを開けませんでした')};
 worker.onmessage=event=>{
    const reply=event.data;
    if(reply.type==='error'){fail(reply.message);return}
    if(reply.type==='ready'){
       URL.revokeObjectURL(file);
       ready=true;done();
       el('device').textContent='単独版　／　CPU ・ '+(reply.fast?'Wasm Relaxed SIMD':'Wasm SIMD');
       say('準備ができました。');
       if(auto&&el('compose').checkValidity())submit(false);
       else if(el('phrase').validationMessage)say(el('phrase').validationMessage,true);
       return
    }
    if(!current)return;
    if(reply.type==='progress'){
       const unit=current.kind==='column'?'列':'字';
       const caption=(reply.i+1)+' / '+reply.count+unit+'　'+reply.step+' / '+reply.total+'段';
       const msg=current.kind==='column'?'生成中　'+caption:'単字を作成中　'+caption;
       say(msg);if(current.kind==='singles')el('saving').textContent=msg;
       progress((reply.i+reply.step/reply.total)/reply.count);return
    }
    if(reply.type==='result'&&current.id===reply.id){
       try{
          if(current.kind==='column'){
             answer={...current,ms:reply.ms,list:reply.list};
             const same=revision===current.rev;
             drawOutput();
             el('saving').textContent='';
             say((same?'描きました。':'変更前の条件で描きました。')+' '+(reply.ms/1000).toFixed(2)+' 秒');
             if(current.view&&same&&matchMedia('(max-width:730px)').matches)el('paper').scrollIntoView({block:'start'});
          }else{
             release(reply.list);
             say('試作一式を保存しました。')
          }
       }catch(e){fail(e.message);return}
       done()
    }
 };
 worker.postMessage({kind:'load',bundle:{wasm:data.wasm,meta:data.meta,params:data.params,data:{forms:model.forms,chars:model.chars}}})
}
function run(kind,inputs,view=false){
 if(!ready||current)return;
 current={kind,id:++serial,inputs,view,rev:revision};
 controls();progress(.01);
 worker.postMessage({kind,inputs,id:current.id})
}
function reset(vers=[],joins=[]){
 const chars=Array.from(val('phrase'));
 const target=el('letters');
 el('length').textContent=chars.length+' 字　／　2〜12 字';
 const extra=Array.from(new Set(chars.filter(c=>!model.chars.includes(echo(c))||bank.get(c)?.slots===0)));
 const err=extra.length?'対象外の字　'+extra.slice(0,12).join(''):chars.length<2||chars.length>12?'二字から十二字で入力してください':'';
 el('phrase').setCustomValidity(err);
 if(err)say(err,true);
 target.replaceChildren(...['読み','A','B','接続'].map(t=>make('small',t)));
 const side=vers.map(t=>Array.from(t));
 chars.slice(0,12).forEach((c,j)=>{
    const sound=echo(c),choices=model.forms.filter(f=>f.sound===sound&&f.slots);
    target.append(make('span',sound));
    for(const k of [0,1]){
       if(choices.length<2){target.append(make('span','—'));continue}
       const select=make('select'),key=(k?'B':'A')+(j+1);
       select.id=key;select.setAttribute('aria-label',key+' '+sound);
       options(select,[...(k?[['','同じ']]:[]),...choices.map(o=>[o.char,style(o.char)])]);
       const value=side[k]?.[j]||(k?'':c);
       if(value&&choices.some(o=>o.char===value))select.value=k&&value===val('A'+(j+1))?'':value;
       for(const o of select.options){
          if(o.value){const y=bank.get(o.value);o.title='U+'+o.value.codePointAt(0).toString(16).toUpperCase()+' '+y.mj+'　'+y.examples+'例'}
       }
       target.append(select)
    }
    if(j+1===chars.length){target.append(make('span','—'));return}
    const sel=make('select');sel.id='t'+(j+1);
    options(sel,[['-1','任意'],['1','続く'],['0','離す']]);
    sel.setAttribute('aria-label',(j+1)+'字目の後の接続');
    if([0,1].includes(joins[j]))sel.value=joins[j];
    target.append(sel);
 });
 propose();refresh()
}
function propose(){
 el('suggestion').hidden=true;
 el('candidate').textContent='';
 el('scoreList').replaceChildren();
 if(el('phrase').validationMessage)return;
 const kind=val('plan'),joint=kind==='joint';
 const row=rules.choose(val('phrase'),val('book'),'',kind==='frequency'?0:1,{},null,joint?'joint':'independent');
 const output=Array.from(row.result);
 for(const p of row.positions){
    const id=p.index-1,select=el('A'+p.index);
    if(!select)continue;
    const options=p.candidates.slice().sort((a,b)=>b.probability-a.probability);
    if(!bank.get(output[id])?.slots)output[id]=options.find(x=>bank.get(x.char)?.slots).char;
    const selected=output[id];
    const table=make('div',p.index+'　'+p.sound+'　');
    if(!p.locked){
       for(const c of options.slice(0,3)){
          table.append(make(c.char===selected?'b':'span',style(c.char)+' '+(100*c.probability).toFixed(0)+'%　'))
       }
    }else table.append(make('b',style(selected)+' 固定'));
    el('scoreList').append(table)
 }
 if(!el('scoreList').childElementCount)return;
 el('candidate').textContent=output.join('');
 el('suggestion').hidden=false
}
function applyChoice(undo){
 const letters=Array.from(el('candidate').textContent);
 for(let i=0;i<letters.length;i++){
    const b=el('B'+(i+1));
    if(b)b.value=undo||val('A'+(i+1))===letters[i]?'':letters[i]
 }
 revision++;refresh();
 if(!current)say(undo?'比較列を消しました。':specs().length>1?'B の候補を入れました。生成ボタンで描き比べられます。':'候補と A は同じ形です。')
}
function specs(){
 const raw=Array.from(val('phrase')),n=raw.length;
 if(n<2||n>12)return [];
 const top=raw.map((c,i)=>el('A'+(i+1))?.value||c);
 const second=top.map((c,i)=>el('B'+(i+1))?.value||c);
 const links=top.slice(1).map((_,i)=>Number(el('t'+(i+1)).value));
 const items=Array.from(new Set([top.join(''),second.join('')]));
 const general={links,book:val('book'),method:val('method')};
 for(const name of ['guide','steps','height','amount','temp','seed'])general[name]=number(name);
 return items.map(text=>({...general,text}))
}
function refresh(){
 const n=Array.from(val('phrase')).length;
 for(let k=1;k<=Math.min(n,12);k++){
    const b=el('B'+k);
    if(b)b.className=b.value&&b.value!==val('A'+k)?'different':''
 }
 el('generate').textContent=specs().length===2?'二列を描き比べる':'一列を描く'
}
function submit(scroll=true){
 if(!ready||current||!el('compose').reportValidity())return;
 const rows=specs();if(!rows.length)return;
 say('文字の配置を選んでいます。');
 run('column',rows,scroll)
}
function example(a,b){
 revision++;
 el('phrase').value=a;reset([a,b]);
 if(ready&&!current)submit(false)
}
function pageCanvas(w,h){
 const v=make('canvas');v.width=w;v.height=h;return v
}
function fieldAt(a,x,y,w,h){
 x=Math.max(0,Math.min(w-1,x));y=Math.max(0,Math.min(h-1,y));
 const i=Math.floor(x),j=Math.floor(y),k=Math.min(i+1,w-1),l=Math.min(j+1,h-1),u=x-i,v=y-j;
 return (1-u)*((1-v)*a[j*w+i]+v*a[l*w+i])+u*((1-v)*a[j*w+k]+v*a[l*w+k])
}
function raster(row,width,style,compare){
 const s=style==='chart'?16:64;
 const a=s===16?row.charts:row.ink;
 const frame=row.sheet,edges=frame.edges;
 const h=Math.round(width*frame.advance/1000),canvas=pageCanvas(width,h);
 const g=canvas.getContext('2d'),pix=g.createImageData(width,h);
 let k=0;
 for(let y=0;y<h;y++){
    const off=(y+.5)/width;
    while(k<edges.length-2&&off>edges[k+1])k++;
    const v=(k+(off-edges[k])/row.pitch[k])*s-.5;
    const inside=off>=edges[0]&&off<=edges.at(-1);
    for(let x=0;x<width;x++){
       const i=(x+y*width)*4,u=(x+.5)*s/width-.5;
       const f=inside?fieldAt(a,u,v,s,s*row.pitch.length):0;
       const base=255-255*f;
       if(style==='diff'&&compare){
          const old=inside?fieldAt(compare.ink,u,v,s,s*row.pitch.length):0;
          const change=f-old,q=255-72*Math.min(f,old);
          const color=change>0?[39,185,216]:[247,139,138];
          for(let j=0;j<3;j++)pix.data[i+j]=q-color[j]*Math.abs(change)
       }else{pix.data[i]=pix.data[i+1]=pix.data[i+2]=base}
       pix.data[i+3]=255;
    }
 }
 g.putImageData(pix,0,0);return canvas
}
function crosses(x,edge){
 const top=(edge*64-9)*64,n=19*64;
 const seen=new Uint8Array(n),q=[];
 for(let j=0;j<64;j++)if(x[top+j]>=.5){seen[j]=1;q.push(j)}
 while(q.length){
    const i=q.pop();if(i>=n-64)return true;
    for(let t=-1;t<=1;t++)for(let d=-1;d<=1;d++){
       if((i%64)+d<0||(i%64)+d>63)continue;
       const k=i+t*64+d;
       if(k>=0&&!seen[k]&&x[top+k]>=.5){seen[k]=1;q.push(k)}
    }
 }
 return false
}

function redraw(){
 if(!answer)return;
 const style=val('display'),duo=answer.list.length===2;
 const figures=[];
 const width=384;
 for(const [j,row] of answer.list.entries()){
   let canvas;
   if(style==='outline'||style==='nodes'){
      const sheet=row.sheet;
      canvas=pageCanvas(width,Math.round(width*sheet.advance/1000));
      const g=canvas.getContext('2d');g.scale(width/1000,width/1000);
      g.fillStyle='#16191a';g.fill(new Path2D(fieldPath(sheet)));
      if(style==='nodes'){
         g.fillStyle='#e15d31';
         for(const path of sheet.paths)for(const [x,y]of path){
            g.beginPath();g.arc(x,y,6.5,0,2*Math.PI);g.fill()
         }
      }
   }else canvas=raster(row,width,style,j?answer.list[0]:null);
   if(el('rows').checked){
      const g=canvas.getContext('2d');g.resetTransform();g.lineWidth=2;g.setLineDash([5,6]);
      for(const [i,v]of row.sheet.edges.slice(1,-1).entries()){
         g.strokeStyle=row.cross[i]?'#a23917':'#007767';
         g.beginPath();g.moveTo(0,v*width);g.lineTo(width,v*width);g.stroke()
      }
   }
   const line=make('figure'),label=j?'B 比較':'A 基準';
   const text=answer.inputs[j].text;
   canvas.setAttribute('aria-label',label+'　'+text);canvas.setAttribute('role','img');
   line.append(make('figcaption',label+'　'+(row.sheet.advance/1000).toFixed(2)+' 字分'),canvas);
   figures.unshift(line)
 }
 el('strips').replaceChildren(...figures);
 el('strips').style.setProperty('--scale',Math.max(78,Math.min(170,540000/answer.list[0].sheet.advance))+'px');
 const captions={ink:'生成した墨',diff:'朱は B で増えた墨、緑は減った墨です。',nodes:'朱色の点は二次曲線の制御点です。',outline:'フォントに書き出す輪郭です。',chart:'学習した配置を並べたものです。'};
 el('legend').textContent=(duo?'右が A、左が B です。':'')+captions[style]+(el('rows').checked?'　字境で線が続いていれば朱、離れていれば緑です。':'')
}
function outlines(){
 const level=number('cut')/100,detail=number('detail')/100;
 el('level').textContent=level.toFixed(2);
 el('density').textContent=detail.toFixed(2);
 if(!answer)return;
 try{
    const sheets=answer.list.map(r=>fieldTrim(r,level,detail));
    for(const [j,s] of sheets.entries())answer.list[j].sheet=s;
    answer.cut=level;answer.detail=detail;
    el('numbers').textContent=sheets.map((v,k)=>(k?'B　':'A　')+v.points+' 点').join('　／　');
    el('saving').textContent=''
 }catch(e){
    el('cut').value=answer.cut?answer.cut*100:50;el('detail').value=answer.detail?answer.detail*100:100;
    if(!answer.cut){
       if(level!==.50||detail!==1){outlines();return}
       throw e
    }
    el('saving').textContent=e.message;el('level').textContent=answer.cut.toFixed(2);el('density').textContent=answer.detail.toFixed(2)
 }
}
function drawOutput(){
 for(const row of answer.list)row.cross=row.tags.slice(1).map((_,j)=>crosses(row.ink,j+1));
 const [a,b]=answer.list;
 const spec=answer.inputs[0];
 const left=Array.from(spec.text),right=b&&Array.from(answer.inputs[1].text);
 el('svgB').hidden=!b;
 el('display').querySelector('option[value=diff]').disabled=!b;
 if(val('display')==='diff'&&!b)el('display').value='ink';
 el('shapeTag').textContent='No. '+spec.seed;
 el('copy').replaceChildren();
 for(const [k,s]of answer.inputs.entries()){
    const group=make('div','','group');group.append(make('b',k?'B':'A'),make('span',s.text,'label'));
    const t=make('button','入力に移す');
    t.onclick=()=>{revision++;el('phrase').value=s.text;reset([s.text],s.links);say('文字列を入力に移しました。');el('phrase').focus()};
    group.append(t);el('copy').append(group);
 }
 const table=make('table'),head=make('tr');
 for(const title of ['位置','A',...(b?['B']:[]),'送り','接続の希望','A 実測',...(b?['B 実測','変化']:[])])head.append(make('th',title));
 table.append(head);
 answer.diff=[];
 for(const [i,c]of left.entries()){
    const row=make('tr');
    const join=a.tags[i][0],cross=r=>r.cross.length<=i?'—':r.cross[i]?'続く':'離れる';
    let change=0;
    if(b){
       for(let k=i*4096;k<(i+1)*4096;k++)change+=Math.abs(a.ink[k]-b.ink[k]);
       answer.diff.push(change/4096)
    }
    for(const cell of [(i+1)+' '+echo(c),style(c),...(b?[style(right[i])]:[]),a.pitch[i].toFixed(2),
        join===-1?'—':join?'続く':'離れる',cross(a),...(b?[cross(b),(change*100/4096).toFixed(1)+'%']:[])]){
       row.append(make('td',cell))
    }
    if(b&&c!==right[i])row.className='caution';
    table.append(row)
 }
 el('assess').replaceChildren(table);
 outlines();redraw();
 el('output').hidden=el('gotoSave').hidden=false;el('paper').classList.remove('empty')
}
function record(){
 return {schema:1,hash:version,sources:data.meta.sources,precision:data.meta.precision,credit:notice,inputs:answer.inputs,cut:answer.cut,detail:answer.detail,
   differences:answer.diff,results:answer.list.map(r=>({tags:r.tags,pitch:r.pitch,crossed:r.cross,advance:r.sheet.advance,points:r.sheet.points}))}
}
function svg(i){return fieldSVG(answer.list[i].sheet,answer.inputs[i].text,notice)}
function printImage(){
 const images=answer.list.map(row=>raster(row,256,'ink'));
 const height=Math.max(...images.map(c=>c.height));
 const canvas=pageCanvas(images.length*304,height+40);
 const ctx=canvas.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,canvas.width,canvas.height);
 images.reverse().forEach((c,k)=>ctx.drawImage(c,24+k*304,20));return canvas
}
function singleInputs(){
 const chars=new Set(answer.inputs.flatMap(v=>Array.from(v.text)));
 const spec=answer.inputs[0];
 return Array.from(chars,c=>({...spec,text:c+c,seed:(spec.seed+c.codePointAt(0)+1981880)>>>0,links:[0],
               height:0,steps:Math.min(10,spec.steps)}))
}
function release(generated){
 const proofs=new Map(),texts=singleInputs(),used=[];
 for(const [i,v]of generated.entries()){
    const pos=v.ink;
    const score=j=>{
       let mass=0,edge=0;
       for(let k=0;k<4096;k++){
          const value=pos[j*4096+k];
          if(value>=.5)mass++;
          if(j?k<128:k>=3968)edge+=value
       }
       return mass>12?edge:Infinity
    };
    const cell=score(0)<=score(1)?0:1;
    const sheet=fieldTrim({ink:pos.subarray(4096*cell,4096*cell+4096),pitch:[.92]},answer.cut,answer.detail);
    const char=Array.from(texts[i].text)[0];
    used.push({char,input:texts[i],cell});
    proofs.set(char.codePointAt(0),sheet);
 }
 const cols=answer.list.map((row,j)=>({text:answer.inputs[j].text,sheet:row.sheet}));
 const font=fieldFont(proofs,cols,answer.inputs[0].seed,notice);
 const png=printImage().toDataURL().split(',')[1];
 const files={
    [font.ps+'.ttf']:font.bytes,
    'sequence.txt':cols.map(c=>c.text).join('\n')+'\n',
    'recipe.json':JSON.stringify({...record(),singles:used,font:font.ps+'.ttf'},null,1)+'\n',
    'SOURCE.txt':notice+'\n'+version+'\n',
    'README.txt':'同封の sequence.txt の行を一つ選び、生成したフォントで縦に組みます。任意の合字 dlig を有効にしてください。途中で組版が分かれる場合は SVG を利用できます。\n単字は同じ字を二つ、切り離す指定で生成しました。合字とは別の作字です。フォントと印面は試作です。正しい形か確認してください。\n',
    'ink.png':Uint8Array.from(atob(png),x=>x.charCodeAt(0)),
    'A.svg':svg(0)
 };
 if(cols.length===2)files['B.svg']=svg(1);
 save(font.ps+'.zip',formZip(files));
 el('saving').textContent=proofs.size+'種の単字と '+cols.length+' 列の合字を収録しました。'
}
function restore(doc){
 if(doc?.hash!==version||doc?.schema!==1||!Array.isArray(doc.inputs)||![1,2].includes(doc.inputs.length))throw new Error('この版から保存した設定を指定してください');
 const [a,b]=doc.inputs;
 const chars=Array.from(a.text);
 if(typeof a.text!=='string'||chars.length<2||chars.length>12||!Array.isArray(a.links)||a.links.length!==chars.length-1||a.links.some(t=>![-1,0,1].includes(t)))throw new Error('本文または接続が不正です');
 for(const s of doc.inputs)if(typeof s.text!=='string'||chars.map(echo).join('')!==Array.from(s.text,echo).join('')||Array.from(s.text).some(c=>bank.get(c)?.slots===0))throw new Error('二列の読みか字母が違います');
 const keys=['seed','method','book','steps','temp','height','amount','guide','cut','detail'];
 const fields={...a,cut:Math.round(doc.cut*100),detail:Math.round(doc.detail*100)};
 for(const k of keys){
   const e=el(k),v=fields[k];
   if(e.tagName==='SELECT'?![...e.options].some(o=>o.value===String(v)):(!Number.isFinite(v)||v<+e.min||v>+e.max))throw new Error('設定値を確認してください');
 }
 for(const k of keys)el(k).value=fields[k];
 el('phrase').value=a.text;revision++;
 reset([a.text,b?.text||''],a.links);
 say('設定を読み込みました。生成ボタンで同じ条件を使います。');
}

async function init(){
 if(model.font){
    const raw=Uint8Array.from(atob(model.font),c=>c.charCodeAt(0));
    const face=new FontFace('Letter',raw);try{document.fonts.add(await face.load())}catch{el('length').title='端末のフォントで文字を表示します'}
 }
 options(el('book'),[['','共通の書風'],...model.books.map(b=>[b,model.titles[b]||b])]);
 options(el('method'),Object.keys(data.meta.hooks).map(k=>[k,labels[k]||k]));
 el('method').value=model.default;
 el('seed').value=model.seed;
 el('steps').value=data.steps;
 el('book').value='200008316';
 for(const k of ['seed','steps','method','book','amount','height','guide','temp']){
    if(!query.has(k))continue;
    const v=query.get(k),ctrl=el(k);
    if(ctrl.tagName==='SELECT'?[...ctrl.options].some(o=>o.value===v):v!==''&&Number.isFinite(+v)&&+v>=+ctrl.min&&+v<=+ctrl.max)ctrl.value=v
 }
 el('known').textContent=model.chars;el('phrase').maxLength=32;
 el('credit').textContent=notice;
 el('model').textContent='仮名は4個の文脈モデルと書誌ごとの頻度、同じ読みの出現間隔を使って提案します。生成器の大きな重み行列を8ビットで格納。実行時の計算は単精度です。配置の推定は別の学習モデルを使います。保存した設定は同じ版の HTML に読み込めます。別の実行環境では丸めの差が生じます。 SHA-256　'+version;
 el('coverage').textContent=Array.from(model.chars).length+'の翻刻字を扱います。うち48の読みでは基本の平仮名を含め'+model.forms.filter(f=>f.slots).length+'通りの符号を使えます。';
 el('compose').onsubmit=e=>{e.preventDefault();submit(true)};
 el('compose').oninput=e=>{
    if(e.target.id==='load')return;
    revision++;
    if(e.target.id==='phrase')reset();
    else{
       if(['book','plan'].includes(e.target.id))propose();
       refresh()
    }
    if(!current&&!el('phrase').validationMessage)say(answer?'前回の結果を表示しています。設定を反映するにはもう一度生成してください。':'「生成する」で描きます。')
 };
 el('choose').onclick=()=>applyChoice(false);
 el('match').onclick=()=>applyChoice(true);
 el('archive').onclick=()=>{if(answer&&!current)run('singles',singleInputs())};
 el('svgA').onclick=()=>write('A.svg',svg(0),'image/svg+xml');
 el('svgB').onclick=()=>write('B.svg',svg(1),'image/svg+xml');
 el('gotoSave').onclick=()=>el('output').scrollIntoView({block:'center'});
 el('png').onclick=()=>printImage().toBlob(b=>save('ink.png',b),'image/png');
 el('json').onclick=()=>write('recipe.json',JSON.stringify(record(),null,1)+'\n');
 el('print').onclick=()=>window.print();
 el('display').onchange=el('rows').onchange=redraw;
 const revise=()=>{outlines();if(!['outline','nodes'].includes(val('display')))el('display').value='outline';redraw()};
 el('cut').oninput=el('detail').oninput=revise;
 el('reset').onclick=()=>{el('cut').value=50;el('detail').value=100;revise()};
 el('another').onclick=()=>{el('seed').value=(number('seed')+1)>>>0;revision++;submit()};
 el('stop').onclick=()=>{
    worker.terminate();done();say('中止しました。モデルを開き直しています。');
    el('saving').textContent='';boot(false)
 };
 el('read').onclick=()=>el('load').click();
 el('load').onchange=async()=>{
    const file=el('load').files[0];if(!file)return;
    try{
       if(file.size>100000)throw new Error('設定ファイルが大きすぎます');
       restore(JSON.parse(await file.text()))
    }catch(e){say(e.message,true)}
    finally{el('load').value=''}
 };
 for(const [k,btn]of Array.from(el('examples').querySelectorAll('button')).entries()){
    btn.onclick=()=>example(btn.textContent,btn.textContent.replace('の',['𛂙','𛂜','𛂛'][k]))
 }
 const start=query.get('text')??'山の花の色',other=query.get('other')??(query.has('text')?'':'山𛂙花の色');
 el('phrase').value=start;
 reset([start,other],Array.from(query.get('links')||'',x=>x==='1'?1:x==='0'?0:-1));
 boot(!query.has('pause'))
}
init().catch(e=>fail(e.message));
