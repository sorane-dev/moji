// Both editions use the same rasterizer, axis coordinates and baseline.
// The optional auto-hint comparison uses the current font twice with
// the same integer baseline. These reference canvases have no OS fallback.
const gjIndex=new Map(Array.from(gj,([n,u])=>[u,label(n)]));
const comparison={
  module:null,
  faces:null,
  files:[],
  opened:new Set(),
  init(){
    if(!this.module){
      const bytes=Uint8Array.from(atob('__WASM__'),c=>c.charCodeAt(0));
      this.module=new WebAssembly.Module(bytes);
    }
    const files=[false,true].map(prior=>registered.get(prior&&!autoHint?id(style,true):primary(style)).data);
    const policy=autoHint?(element('hintStyle').value==='light'?19:11):style==='Duo'?7:1;
    if(policy===this.policy&&files.every((f,i)=>this.files[i]===f))return;
    this.policy=policy;
    this.files=files;
    this.opened.clear();
    const {exports:api}=new WebAssembly.Instance(this.module,{
      fit:{read(file,offset,n,ptr){
        if(offset<0||n<0||offset+n>files[file].length)throw Error('不正なフォント範囲です。');
        new Uint8Array(api.memory.buffer,ptr,n).set(files[file].subarray(offset,offset+n));
        return n;
      }},
      wasi_snapshot_preview1:{
        environ_sizes_get(n,b){
          const view=new DataView(api.memory.buffer);
          view.setUint32(n,0,true);view.setUint32(b,0,true);return 0;
        },
        environ_get(){return 0;},
        proc_exit(){throw Error('FreeTypeの初期化に失敗しました。');}
      }
    });
    api._initialize();
    this.faces=api;
  },
  lookup(codes){
    this.init();
    const counts=style==='Duo'?[61360,9422]:[65471,9422,51002];
    for(let g=0;g<counts.length;g++){
      const n=counts[g];
      const slot=g*2;
      const open=f=>{
        if(!this.opened.has(slot+f)){
          const ok=this.faces.open_face(slot+f,f,this.files[f].length,g,this.policy!==1?(f?this.policy:3):1);
          if(ok!==n)throw Error('フォント面を開けませんでした。');
          this.opened.add(slot+f);
        }
        return this.faces.lookup(slot+f,codes[0],codes[1]||0);
      };
      const glyph=open(0);
      if(!glyph)continue;
      if(open(1)!==glyph)throw Error('新旧の文字の対応を確認できません。');
      return {g,glyph};
    }
    throw Error('指定した文字列は比較できません。漢字を1字入力してください。');
  },
  render(slot,gid,w,px){
    const pos=this.faces.draw(slot,gid,w,px);
    if(!pos)throw Error('この字形は空白、または描画できない文字です。');
    const buf=this.faces.memory.buffer;
    const [ptr,width,height,x,y]=new Int32Array(buf,pos,5);
    const ink=new Uint8Array(buf,ptr,width*height).slice();
    return {width,height,x,y,ink,at(u,v){
      u-=x;v-=y;
      if(u<0||v<0||u>=width||v>=height)return 0;
      return ink[v*width+u];
    }};
  }
};
function chars(text){
  const out=[];
  for(const ch of text){
    const cp=ch.codePointAt(0);
    if(cp>=0xfe00&&cp<=0xfe0f||cp>=0xe0100&&cp<=0xe01ef){
      if(out.length)out[out.length-1]+=ch;
    }else if(ch.trim())out.push(ch);
  }
  return out;
}
function enclosed(mask){
  const {width,height,ink}=mask;
  const seen=new Uint8Array(ink.length);
  const pending=[];
  let count=0;
  const consider=i=>{
    if(!seen[i]&&ink[i]<128){seen[i]=1;pending.push(i);}
  };
  for(let start=0;start<ink.length;start++){
    if(ink[start]>=128||seen[start])continue;
    let border=false;
    consider(start);
    while(pending.length){
      const i=pending.pop(),x=i%width,y=Math.floor(i/width);
      if(!x||!y||x===width-1||y===height-1)border=true;
      if(x)consider(i-1);
      if(y)consider(i-width);
      if(x<width-1)consider(i+1);
      if(y<height-1)consider(i+width);
    }
    if(!border)count++;
  }
  return count;
}
// Put each character in its own em so both versions share a pen origin.
// The sample below this comparison uses the browser's actual shaping.
function compareLine(px,w){
  const section=element('bodyProof');
  const list=chars(element('text').value).slice(0,32);
  section.hidden=px>96||!list.length;
  if(section.hidden)return;
  const pad=Math.ceil(px*.13);
  const width=px*list.length+2*pad,height=px+2*pad;
  const canvases=Array.from(section.querySelectorAll('canvas'));
  const contexts=canvases.map(canvas=>{
    canvas.width=width;canvas.height=height;
    canvas.style.width=(width/devicePixelRatio)+'px';
    canvas.style.height=(height/devicePixelRatio)+'px';
    canvas.onclick=event=>{
      const rect=canvas.getBoundingClientRect();
      const i=Math.floor(((event.clientX-rect.left)*width/rect.width-pad)/px);
      if(list[i])focusOn(list[i]);
    };
    return canvas.getContext('2d');
  });
  const planes=contexts.map(ctx=>ctx.createImageData(width,height));
  let skipped=0;
  list.forEach((ch,i)=>{
    let masks;
    try{
      const {g,glyph}=comparison.lookup(Array.from(ch,c=>c.codePointAt(0)));
      masks=[0,1].map(j=>comparison.render(2*g+j,glyph,w,px));
    }catch(e){skipped++;return;}
    masks.forEach((mask,j)=>{
      const data=planes[j].data;
      for(let y=0;y<mask.height;y++){
        const line=y+pad+mask.y;
        if(line<0||line>=height)continue;
        for(let x=0;x<mask.width;x++){
          const col=x+pad+px*i+mask.x;
          if(col<0||col>=width)continue;
          const pos=4*(width*line+col);
          data[pos]=19;data[pos+1]=43;data[pos+2]=45;
          data[pos+3]=Math.max(data[pos+3],mask.ink[mask.width*y+x]);
        }
      }
    });
  });
  contexts.forEach((ctx,j)=>ctx.putImageData(planes[j],0,0));
  element('lineNote').textContent=px+'実ピクセル（この画面で約'+(px/devicePixelRatio).toFixed(1)+' CSS px）で先頭'+list.length+'字を等幅で比較。空白は省いています。字を押すと拡大できます。'+(skipped?'　比較できない'+skipped+'字は空欄です。':'');
}
// Small ranked lists come from the complete native scans. Do not
// interpolate a ranking when the weight or pixel size is off the grid.
let rankingKey='';
function ranked(){
  if(style==='Duo')return;
  const mode=autoHint?element('hintStyle').value:'old';
  const w=+element('w').value,px=+element('proofSize').value;
  const g=element('sampleGroup').value;
  const key=[style,g,mode,px,w].join('/');
  if(key===rankingKey)return;
  rankingKey=key;
  const list=measured[style]?.[g]?.[[mode,px,w].join('-')];
  element('axisExamples').hidden=autoHint||!g.startsWith('GJ');
  const info=element('sampleNote'),tray=element('ranked');
  tray.replaceChildren();
  element('sampleDefault').hidden=!!list;
  if(!list){
    info.textContent='この条件は未集計です。1字ずつの比較図は選択中の条件で描画します。';
    return;
  }
  info.textContent=autoHint
    ?'自動補正で囲まれた白い領域の数が変わった例。増減は補正なしとの差で、品質の良し悪しを表す値ではありません。'
    :'同じ位置で旧版と重ねたときに、濃度の重なりが小さい順です。'+(g.startsWith('GJ')?'24 pxと128 pxではすべての整数ウェイトで選べます。':'');
  if(!list.length)info.textContent='この条件では内白の数が増減した字がありません。';
  for(const [gid,codes,value] of list){
    const ch=String.fromCodePoint(...codes);
    const btn=create('button');
    const tag=g.startsWith('GJ')?gjIndex.get(codes[0]):unicode(ch);
    const detail=autoHint?'内白 '+(value>0?'+':'')+value:'IoU '+(value/65534).toFixed(5);
    btn.append(create('span','proof',ch),create('small','',tag),create('small','',detail));
    btn.title=g+'　GID '+gid+'　'+unicode(ch);
    btn.dataset.gid=gid;
    btn.onclick=()=>focusOn(ch);
    tray.append(btn);
  }
}
// Every integer weight of GJ was measured at these two sizes. Ties
// use the smallest weight, then the lowest GID, as in the QA table.
for(const px of [24,128]){
  element('worst'+px).onclick=()=>{
    const set=measured[style]?.[element('sampleGroup').value];
    if(autoHint||!set)return;
    let best;
    for(let w=300;w<=700;w++){
      const first=set['old-'+px+'-'+w]?.[0];
      if(!first)return;
      if(!best||first[2]<best.score)best={w,codes:first[1],score:first[2]};
    }
    element('proofSize').value=String(px);
    element('w').value=String(best.w);
    element('focusChar').value=String.fromCodePoint(...best.codes);
    adjust();
  };
}
element('sampleGroup').onchange=ranked;
element('sampleDefault').onclick=()=>{
  element('w').value=400;
  element('proofSize').value='24';
  if(!measured[style]?.[element('sampleGroup').value])element('sampleGroup').value='GJ';
  adjust();
};

function paintPair(holder,mini,px,a,b){
  const x0=Math.min(0,a.x,b.x),y0=Math.min(0,a.y,b.y);
  const width=Math.max(px,a.x+a.width,b.x+b.width)-x0;
  const height=Math.max(px,a.y+a.height,b.y+b.height)-y0;
  let common=0,total=0,peak=0,binary=0;
  const views=Array.from(holder.querySelectorAll('canvas'),canvas=>{
    canvas.width=width;canvas.height=height;
    return canvas.getContext('2d').createImageData(width,height);
  });
  const ink=(i,p,n,color)=>{
    const data=views[i].data;
    for(let c=0;c<3;c++)data[p+c]=255+(color[c]-255)*n/255;
    data[p+3]=255;
  };
  const base=[19,43,45],red=[184,54,20],blue=[26,110,174];
  for(let j=0;j<height;j++)for(let i=0;i<width;i++){
    const v=a.at(i+x0,j+y0),u=b.at(i+x0,j+y0),p=4*(j*width+i);
    common+=Math.min(v,u);total+=Math.max(v,u);
    ink(0,p,v,base);ink(1,p,u,base);
    const delta=v-u;
    peak=Math.max(peak,Math.abs(delta));
    if((v>=128)!==(u>=128))binary++;
    ink(2,p,Math.min(255,Math.abs(delta)*5),delta>0?red:blue);
  }
  holder.querySelectorAll('canvas').forEach((c,i)=>c.getContext('2d').putImageData(views[i],0,0));
  mini.hidden=px>48;
  mini.querySelectorAll('canvas').forEach((canvas,j)=>{
    canvas.width=width;canvas.height=height;
    canvas.style.width=(width/devicePixelRatio)+'px';
    canvas.style.height=(height/devicePixelRatio)+'px';
    canvas.getContext('2d').putImageData(views[j],0,0);
  });
  return {common,total,peak,binary};
}

// A separate measurement initiated by the reader. This uses the
// browser's own text stack. Unlike the reference masks above, it can
// include platform rounding, fallback, and canvas privacy protections.
function browserSample(text,font,w,px,columns){
  const view=create('canvas');
  view.width=(columns+1)*px;
  view.height=2*px;
  view.style.width=(view.width/devicePixelRatio)+'px';
  view.style.height=(view.height/devicePixelRatio)+'px';
  const ctx=view.getContext('2d',{alpha:false,willReadFrequently:true});
  ctx.fillStyle='#fff';
  ctx.fillRect(0,0,view.width,view.height);
  ctx.fillStyle='#000';
  ctx.font=w+' '+px+'px '+font;
  ctx.textBaseline='alphabetic';
  if(ctx.measureText(text).width>view.width-px/2)throw Error('文を短くするか、漢字を1字選んでください。');
  ctx.fillText(text,Math.floor(px/2),Math.round(1.375*px));
  const data=ctx.getImageData(0,0,view.width,view.height).data;
  if(!data.some(x=>x<255))throw Error('文字の表示を確認できません。');
  return {view,data};
}
function browserDifference(a,b){
  let count=0,peak=0;
  for(let i=0;i<a.length;i+=4){
    const d=Math.max(Math.abs(a[i]-b[i]),Math.abs(a[i+1]-b[i+1]),Math.abs(a[i+2]-b[i+2]));
    if(d)count++;
    if(d>peak)peak=d;
  }
  return count?count+'画素に差　／　最大差 '+peak+'/255':'全画素が一致';
}
function browserEditions(){
  const block=element('browserDuo');
  block.hidden=style!=='Duo'||!registered.has(id('Duo',false))||!registered.has(id('Duo',true));
  if(block.hidden||!block.open)return;
  const rows=element('browserDuoRows'),report=element('browserDuoNote');
  rows.replaceChildren();
  try{
    const px=+element('proofSize').value,w=+element('w').value;
    const text=element('browserInput').value==='focus'?element('focusChar').value:element('text').value;
    const letters=chars(text).slice(0,element('browserInput').value==='focus'?1:24);
    if(!letters.length)throw Error('比較する文字を入力してください。');
    for(const ch of letters)comparison.lookup(Array.from(ch,c=>c.codePointAt(0)));
    const values=[false,true].map(old=>{
      const name=old?'画面版':'軽量版',key=id('Duo',old);
      const {view,data}=browserSample(letters.join(''),key+'MJ,'+key+'GJ',w,px,letters.length);
      view.setAttribute('aria-label',name+'　'+letters.join(''));
      rows.append(create('small','',name),view);
      return data;
    });
    report.textContent=px+'実ピクセル　／　wght '+w+'　／　'+browserDifference(...values);
  }catch(e){
    rows.replaceChildren();
    report.textContent='ブラウザで比較できません。'+e.message;
  }
}
function browserVariants(left,right,px,w){
  const block=element('browserTwins'),rows=element('browserTwinRows');
  block.hidden=false;
  if(!block.open)return;
  rows.replaceChildren();
  try{
    const pairs=style==='Duo'?[[false,'軽量版'],[true,'画面版']]:[[false,labelOf(registered.get(primary(style)))]];
    for(const [old,name] of pairs){
      if(!registered.has(id(style,old)))continue;
      const line=create('div','browserPair');
      const values=[left,right].map(sel=>{
        const ch=sel.selectedOptions[0].dataset.text;
        const {view,data}=browserSample(ch,id(style,old)+'MJ',w,px,1);
        view.setAttribute('aria-label',name+'　'+unicode(ch));
        line.append(view);
        return data;
      });
      rows.append(create('small','',name),line,create('span','note',browserDifference(...values)));
    }
  }catch(e){rows.textContent='ブラウザで比較できません。'+e.message;}
}
element('browserDuo').ontoggle=browserEditions;
element('browserInput').onchange=browserEditions;
element('browserTwins').ontoggle=twins;

// The scores below belong to a fixed comparison across the complete
// GJ set, not to the single character currently in the main preview.
let lastGuide='';
function updateGuide(){
  const panel=element('guide'),data=guideData[style];
  const duo=style==='Duo';
  panel.hidden=!data||(!autoHint&&!duo);
  if(panel.hidden)return;
  const screen=duo&&registered.has(id(style,true));
  const name=style+'/'+screen;
  if(lastGuide!==name){
    lastGuide=name;
    const body=element('guideRows');
    body.replaceChildren();
    element('guideScreen').hidden=!duo;
    element('guideMissing').hidden=!duo||screen;
    for(const [px,scores] of Object.entries(data)){
      const row=create('tr');
      const caption=create('th','',px+' px');
      caption.scope='row';
      row.append(caption,create('td','',scores[0].toFixed(3)));
      for(const [i,mode] of (duo?['normal','light','native']:['normal','light']).entries()){
        const cell=create('td'),b=create('button','',scores[i+1].toFixed(3));
        const label=['Normal','Light','画面版'][i];
        b.title=px+' px・太さ400で補正なしと'+label+'を比較';
        b.setAttribute('aria-label',b.title+'　F1 '+b.textContent);
        b.dataset.px=px;b.dataset.policy=mode;
        b.disabled=mode==='native'&&!screen;
        b.onclick=()=>{
          const selected=chars(element('focusChar').value)[0];
          if(!selected||!gjIndex.has(selected.codePointAt(0)))element('focusChar').value=gjChar(5213);
          element('w').value='400';element('proofSize').value=px;
          autoHint=mode!=='native';compare=!autoHint;
          if(autoHint)element('hintStyle').value=mode;
          update();
        };
        cell.append(b);row.append(cell);
      }
      body.append(row);
    }
  }
  const active=autoHint?element('hintStyle').value:'native';
  for(const b of element('guideRows').querySelectorAll('button')){
    pressed(b,b.dataset.px===element('proofSize').value&&element('w').value==='400'&&b.dataset.policy===active);
  }
}

function compareGlyph(){
  if(!compare&&!autoHint)return;
  ranked();
  updateGuide();
  twins();
  browserEditions();
  const note=element('measure');
  const holder=element('difference');
  try{
    const ch=chars(element('focusChar').value)[0];
    if(!ch)throw Error('比較する文字を1字入力してください。');
    const {g,glyph}=comparison.lookup(Array.from(ch,c=>c.codePointAt(0)));
    const px=+element('proofSize').value,w=+element('w').value;
    holder.classList.toggle("low",px<=48);
    const a=comparison.render(2*g,glyph,w,px);
    const b=comparison.render(2*g+1,glyph,w,px);
    const {common,total}=paintPair(holder,element('actualProof'),px,a,b);
    compareLine(px,w);
    holder.hidden=false;
    note.textContent=(g===1?gjIndex.get(ch.codePointAt(0))||groups[g]:groups[g])+'　GID '+glyph+'　'+unicode(ch)+'　／　wght '+w+'　／　IoU '+(total?common/total:1).toFixed(5);
    if(autoHint||style==='Duo'){
      const sum=m=>m.ink.reduce((n,p)=>n+p,0);
      const delta=100*(sum(b)/sum(a)-1);
      note.textContent+='　／　内白 '+enclosed(a)+' → '+enclosed(b)+'　／　墨量 '+(delta>=0?'+':'')+delta.toFixed(1)+'%';
    }
  }catch(e){holder.hidden=true;element('actualProof').hidden=true;element('bodyProof').hidden=true;note.textContent=e.message;}
}
function focusOn(ch){
  element('focusChar').value=ch;
  compareGlyph();
}
function choices(){
  const tray=element('focusChoices');
  tray.replaceChildren();
  const list=new Set([...chars(element('text').value).slice(0,18),...chars(style==='Duo'?duoVariants:mj),...examples,...(style==='Duo'?[]:ex)]);
  for(const ch of list){
    const action=create('button','proof',ch);
    action.title=unicode(ch);
    action.onclick=()=>focusOn(ch);
    tray.append(action);
  }
}
element('focusChar').addEventListener('input',compareGlyph);
element('proofSize').onchange=compareGlyph;
element('hintStyle').onchange=compareGlyph;
element('focusChar').value=chars(mj)[0];

// Distinct glyphs in the MJ face, grouped by base scalar. The browser's
// fallback and normalization are deliberately excluded from this panel.
function mjVariants(ch){
  if(!ch)return [];
  const scalar=ch.codePointAt(0);
  const {g}=comparison.lookup(Array.from(ch,c=>c.codePointAt(0)));
  if(g!==0)return [];
  const choices=new Map();
  const add=selector=>{
    const gid=comparison.faces.lookup(0,scalar,selector);
    if(!gid||choices.has(gid))return;
    if(gid!==comparison.faces.lookup(1,scalar,selector))throw Error('異体字の対応が異なります。');
    const text=String.fromCodePoint(scalar)+(selector?String.fromCodePoint(selector):'');
    choices.set(gid,text);
  };
  add(Array.from(ch)[1]?.codePointAt(0)||0);
  add(0);
  for(let i=0xfe00;i<=0xfe0f;i++)add(i);
  for(let i=0xe0100;i<=0xe01ef;i++)add(i);
  return Array.from(choices);
}
let variantKey='';
function twins(){
  if(!element('twins').open||!compare&&!autoHint)return;
  const parent=element('twinGrid'),note=element('twinNote');
  const left=element('leftVar'),right=element('rightVar');
  const ch=chars(element('focusChar').value)[0];
  const controls=element('twinChoices');
  element('twelve').hidden=style!=='Duo'||!registered.has(id('Duo',true));
  parent.replaceChildren();
  element('browserTwins').hidden=true;
  try{
    if(ch)comparison.lookup(Array.from(ch,c=>c.codePointAt(0)));
    const key=style+':'+ch;
    if(variantKey!==key){
      controls.hidden=true;
      const items=mjVariants(ch);
      if(items.length<2){
        note.textContent='MJで異なる字形を選べる漢字を「比較する字」に入力するか、上の例を選んでください。';
        variantKey='';
        return;
      }
      for(const list of [left,right]){
        list.replaceChildren();
        for(const [gid,text] of items){
          const option=create('option','',text+'　'+unicode(text)+'　GID '+gid);
          option.value=String(gid);option.dataset.text=text;list.append(option);
        }
      }
      right.selectedIndex=1;
      variantKey=key;
    }
    controls.hidden=false;
    if(left.value===right.value){note.textContent='左右の字形が同じです。異なるGIDを選んでください。';return;}
    const px=+element('proofSize').value,w=+element('w').value;
    note.textContent='「'+String.fromCodePoint(ch.codePointAt(0))+'」のMJ '+left.options.length+'字形　／　'+px+'実ピクセル　／　wght '+w;
    for(const [slot,which] of [[0,'.firstName'],[1,'.secondName']]){
      const line=create('section','twinLine');
      const name=document.querySelector(which).textContent;
      const real=create('span','real'),zoom=create('div','twinZoom');
      for(const tag of ['左','右','差分 ×5']){
        const label=create('small','',tag),view=create('canvas');
        view.setAttribute('aria-label',name+' '+tag);
        label.prepend(view);zoom.append(label);
        if(tag!=='差分 ×5')real.append(view.cloneNode());
      }
      const a=comparison.render(slot,+left.value,w,px);
      const b=comparison.render(slot,+right.value,w,px);
      const {peak,binary}=paintPair(zoom,real,px,a,b);
      const stats=create('div','twinDetails',peak?'最大差 '+peak+'/255　／　二値化で '+binary+' 画素の差':'全画素が一致');
      stats.classList.toggle('duplicate',!peak);
      line.dataset.peak=peak;line.dataset.binary=binary;
      line.append(create('strong','',name),real,stats,zoom);parent.append(line);
    }
    browserVariants(left,right,px,w);
  }catch(e){controls.hidden=true;variantKey='';parent.replaceChildren();note.textContent=e.message;}
}
element('twins').ontoggle=twins;
for(const name of ['leftVar','rightVar'])element(name).onchange=twins;
for(const [key,example] of [['pairA','博'],['pairB','葛'],['pairC','直']])element(key).onclick=()=>focusOn(example);
function smallExample(){
  if(style!=='Duo'||!registered.has(id(style,true)))return;
  compare=true;autoHint=false;
  element('twins').open=true;
  element('proofSize').value='12';element('w').value=400;
  element('focusChar').value='博\u{E0106}';
  update();
  element('leftVar').value='9618';
  element('rightVar').value='59730';
  twins();
}
element('twelve').onclick=smallExample;
