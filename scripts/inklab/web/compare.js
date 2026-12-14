// Each record owns a local PNG strip. No external glyph lookup.
function swatch(row,method,caption,small,onpick,current=false){
  const b=document.createElement("button");
  const picture=document.createElement('span');
  picture.className='swatch';
  const m=row.methods[method];
  if(m){
    picture.style.backgroundImage='url("'+img64(row.images)+'")';
    picture.style.backgroundSize=(row.total*100)+'% 100%';
    picture.style.backgroundPosition=(100*m.index/Math.max(1,row.total-1))+'% 0';
  }else{b.disabled=true;picture.textContent='適用外'}
  b.append(picture,document.createTextNode(caption));
  if(small){
    const note=document.createElement('small');
    note.textContent=small;b.append(note);
  }
  b.setAttribute('aria-pressed',String(current));
  b.onclick=onpick;
  return b;
}
function gallery(el,rows,method,focus,pick){
  if(el.watch)el.watch.disconnect();
  el.watch=new IntersectionObserver(entries=>{
    for(const entry of entries){
      if(!entry.isIntersecting)continue;
      const item=entry.target;
      item.style.backgroundImage=item.dataset.image;
      el.watch.unobserve(item);
    }
  },{root:el,rootMargin:'100px'});
  el.replaceChildren(...rows.map(row=>{
    const b=swatch(row,method,'','',()=>pick(row),row===focus);
    const tile=b.firstChild;
    if(row!==focus && tile.style.backgroundImage){
      tile.dataset.image=tile.style.backgroundImage;
      tile.style.backgroundImage='none';
      el.watch.observe(tile);
    }
    b.setAttribute('aria-label',row.letter);
    b.title=row.letter+'　'+(row.formula||'');return b;
  }));
  const cur=el.querySelector('[aria-pressed="true"]');
  if(cur){
    const d=cur.getBoundingClientRect().top-el.getBoundingClientRect().top;
    if(d<0||d+cur.offsetHeight>el.clientHeight)el.scrollTop+=d-(el.clientHeight-cur.offsetHeight)/2;
  }
}
// Composite opaque grayscale plates without reading pixels. That keeps
// the difference view usable when files have separate local origins.
function raster(m,index){
  const canvas=document.createElement('canvas');
  canvas.width=canvas.height=128;
  canvas.getContext('2d').drawImage(m,index*128,0,128,128,0,0,128,128);
  return canvas;
}
function blend(a,op,b){
  const panel=document.createElement('canvas');
  panel.width=panel.height=128;
  const ctx=panel.getContext('2d');
  ctx.drawImage(a,0,0);
  ctx.globalCompositeOperation=op;
  if(typeof b==='string'){
    ctx.fillStyle=b;ctx.fillRect(0,0,128,128);
  }else ctx.drawImage(b,0,0);
  return panel;
}
function overprint(ink,goal){
  // Paper = minimum brightness, shared ink = 1 - maximum brightness.
  const paper=blend(ink,'darken',goal),ctx=paper.getContext('2d');
  const shared=blend(blend(ink,'lighten',goal),'difference','#fff');
  const a=blend(goal,'difference',paper),b=blend(ink,'difference',paper);
  ctx.globalCompositeOperation='lighter';
  for(const [layer,color] of [[a,'#008981'],[b,'#cd5125'],[shared,'#1a2526']]){
    ctx.drawImage(blend(layer,'multiply',color),0,0);
  }
  return paper;
}
let latestPrint=0;
async function drawPrint(canvas,row,key,comparison,show,decorate){
  const update=++latestPrint;
  const img=await imageOf(img64(row.images));if(update!==latestPrint)return;
  const ink=raster(img,row.methods[key].index);
  const panel=show?overprint(ink,raster(img,row.methods[comparison].index)):ink;
  const ctx=canvas.getContext('2d');ctx.imageSmoothingEnabled=false;
  ctx.drawImage(panel,0,0,canvas.width,canvas.height);
  if(decorate)decorate(ctx,canvas.width);
}
function addRow(table,items,flag=false){
  const r=table.insertRow();if(flag)r.classList.add('on');
  for(const v of items){const cell=r.insertCell();if(v instanceof Node)cell.append(v);else cell.textContent=v}
  return r;
}
function clickLabel(caption,f){
  const b=document.createElement('button');b.textContent=caption;b.onclick=f;return b;
}
function friendly(x,n=3){return x==null?'—':x.toFixed(n)}
