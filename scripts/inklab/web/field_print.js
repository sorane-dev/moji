// March a single isovalue on the whole column. Every edge owns just
// one vertex. In a saddle, use the bilinear asymptotic decider. Outer
// loops run clockwise on the sheet. All TrueType points are off-curve.
function fieldTrim(result,level=0.5,detail=1){
  const {ink,pitch}=result,w=64,h=ink.length/w;
  if(!Number.isInteger(h)||h!==64*pitch.length||!(level>=.18&&level<=.82&&detail>=.5&&detail<=2))throw new Error('印面の設定を確認してください');
  const pts=new Map(),next=new Map();
  const val=(x,y)=>x>=0&&y>=0&&x<w&&y<h?ink[y*w+x]-level:-level;
  const at=(x,y)=>2*((y+1)*(w+2)+x+1);
  for(let y=-1;y<h;y++)for(let x=-1;x<w;x++){
    const a=val(x,y),b=val(x+1,y),c=val(x+1,y+1),d=val(x,y+1);
    const mask=+(a>=0)+2*(b>=0)+4*(c>=0)+8*(d>=0);
    if(!mask||mask===15)continue;
    const v=[a,b,c,d],idx=[at(x,y),at(x+1,y)+1,at(x,y+1),at(x,y)+1];
    const X=[x,x+1,x+1,x],Y=[y,y,y+1,y+1];
    const start=[],stop=[];
    for(let r=0;r<4;r++){
       const s=(r+1)%4;
       if((v[r]>=0)===(v[s]>=0))continue;
       (v[r]>=0?start:stop).push(r);
       if(pts.has(idx[r]))continue;
       const t=v[r]/(v[r]-v[s]);
       pts.set(idx[r],[X[r]+.5+t*(X[s]-X[r]),Y[r]+.5+t*(Y[s]-Y[r])])
    }
    const high=mask===5?a*c>=b*d:b*d>=a*c;
    for(const r of start){
       const end=stop.length===1?stop[0]:(r+(high?1:3))%4;
       if(next.has(idx[r]))throw new Error('重複した輪郭です');
       next.set(idx[r],idx[end]);
    }
  }
  const paths=[],edges=[.04];
  for(const v of pitch)edges.push(edges.at(-1)+v);
  const advance=Math.round((edges.at(-1)+.04)*1000);
  if(advance>32600)throw new Error('文字の送りを短くしてください');
  function point(x,y){
    const r=Math.max(0,Math.min(pitch.length-1,Math.floor(y/64)));
    const top=edges[r]+(y/64-r)*pitch[r];
    return [Math.min(998,Math.max(2,Math.round(x*15.625))),Math.min(advance-2,Math.max(2,Math.round(top*1000)))]
  }
  for(const start of pts.keys()){
    if(!next.has(start))continue;
    const layer=[];let token=start;
    do{
      if(!next.has(token))throw new Error('閉じていない輪郭です');
      layer.push(pts.get(token));
      const p=next.get(token);next.delete(token);token=p
    }while(token!==start);
    let len=0,area=0;
    const ends=[];
    for(let i=0;i<layer.length;i++){
       const [x,y]=layer[i],[u,v]=layer[(i+1)%layer.length];
       area+=x*v-y*u;
       len+=Math.hypot(x-u,y-v);ends.push(len)
    }
    if(Math.abs(area)<1.36||len<2)continue;
    const count=Math.max(6,Math.ceil(len*detail/1.9));
    const body=[];let j=0;
    for(let i=0;i<count;i++){
       const s=len*i/count;while(j<ends.length-1&&ends[j]<=s)j++;
       const from=j?ends[j-1]:0;
       const t=(s-from)/Math.max(1e-9,ends[j]-from);
       const [x,y]=layer[j],[u,v]=layer[(j+1)%layer.length];
       body.push([x+(u-x)*t,y+(v-y)*t])
    }
    // Approximate the inverse of [1/8, 3/4, 1/8] at the middle
    // of a uniform quadratic spline. Interpolate in cell coordinates.
    const ring=[];
    for(let i=0;i<count;i++){
       const [a,b]=body[(i+count-1)%count],[x,y]=body[i],[c,d]=body[(i+1)%count];
       const p=point(x+.14*(x+x-a-c),y+.14*(y+y-b-d));
       if(!ring.length||p[0]!==ring.at(-1)[0]||p[1]!==ring.at(-1)[1])ring.push(p)
    }
    if(ring.length>3)paths.push(ring)
  }
  if(!paths.length)throw new Error('残る線がありません。閾値を下げてください');
  const points=paths.reduce((a,v)=>a+v.length,0);
  if(points>32000)throw new Error('節点を少なくしてください');
  return {paths,points,edges,advance}
}

function fieldPath(sheet){
  const mid=(a,b)=>((a[0]+b[0])/2)+' '+((a[1]+b[1])/2);
  return sheet.paths.map(ring=>'M'+mid(ring.at(-1),ring[0])+
    ring.map((a,j)=>'Q'+a.join(' ')+' '+mid(a,ring[(j+1)%ring.length])).join('')+'Z').join('')
}

function fieldSVG(sheet,title,notice){
  const xml=t=>t.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
  return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 '+sheet.advance+'"><title>'+xml(title)+'</title><desc>'+xml(notice)+'</desc><path fill="#151818" fill-rule="nonzero" d="'+fieldPath(sheet)+'"/></svg>\n'
}

// Vertical Japanese text in a regular TrueType font. Each column has a
// dlig rule on the vert alternates only. Keep Unicode sequences untouched.
function fieldFont(singles,columns,seed,credit){
  const join=parts=>{
    const a=new Uint8Array(parts.reduce((s,x)=>s+x.length,0));let offset=0;
    for(const p of parts){a.set(p,offset);offset+=p.length}return a
  };
  const bytes=(...items)=>Uint8Array.from(items);
  const w=values=>Uint8Array.from(values.flatMap(x=>[x>>8,x]));
  const d=values=>Uint8Array.from(values.flatMap(x=>[x>>>24,x>>>16,x>>>8,x]));
  const ascii=s=>new TextEncoder().encode(s);
  const pad=n=>-n&3;
  const seq=t=>Array.from(t,c=>c.codePointAt(0));
  const chars=[...singles.keys()].sort((a,b)=>a-b);
  if(!chars.length||chars.length>24||columns.length>8)throw new Error('試作に含める字数を確認してください');
  const glyph=new Map([[32,1],...chars.map((c,j)=>[c,j+2])]);
  const vertical=new Map(chars.map((c,j)=>[c,2+chars.length+j]));
  const all=[null,null,...chars.map(c=>singles.get(c)),...chars.map(c=>singles.get(c)),...columns.map(c=>c.sheet)];
  const blocks=columns.map((r,i)=>({key:seq(r.text).map(c=>vertical.get(c)),id:all.length-columns.length+i}));
  const table=new Map();
  const set=(tag,...parts)=>table.set(tag,join(parts));
  function cmap(){
    const keys=[...glyph.keys()].sort((a,b)=>a-b);
    const short=keys.filter(c=>c<65535).concat([65535]);
    const m=short.length,p=Math.floor(Math.log2(m)),k=2<<p;
    const a=w([4,16+8*m,0,2*m,k,p,2*m-k,...short,0,...short,...short.map(c=>c===65535?1:glyph.get(c)-c),...short.map(()=>0)]);
    const b=join([w([12,0]),d([16+12*keys.length,0,keys.length,...keys.flatMap(c=>[c,c,glyph.get(c)])])]);
    set('cmap',w([0,4]),w([0,3]),d([36]),w([0,4]),d([36+a.length]),w([3,1]),d([36]),w([3,10]),d([36+a.length]),a,b)
  }
  const look=(k,sub)=>join([w([k,0,1,8]),sub]);
  const coverage=ids=>w([1,ids.length,...ids]);
  function gsub(){
    const tags=(entries)=>{
       const records=[],body=[];let off=2+6*entries.length;
       for(const [tag,data]of entries){records.push(ascii(tag),w([off]));body.push(data);off+=data.length}
       return join([w([entries.length]),...records,...body])
    };
    const table=(parts)=>{
       let offset=2+2*parts.length;
       const offsets=parts.map(b=>{const i=offset;offset+=b.length;return i});
       return join([w([parts.length,...offsets]),...parts])
    };
    const vert=look(1,join([w([1,6,chars.length]),coverage(chars.map(c=>glyph.get(c)))]));
    const starts=[...new Set(blocks.map(b=>b.key[0]))].sort((a,b)=>a-b);
    const sets=starts.map(k=>table(blocks.filter(r=>r.key[0]===k).sort((a,b)=>b.key.length-a.key.length)
        .map(({key,id})=>w([id,key.length,...key.slice(1)]))));
    let off=6+2*sets.length;
    const offsets=sets.map(q=>{const i=off;off+=q.length;return i});
    const lig=look(4,join([w([1,off,sets.length,...offsets]),...sets,coverage(starts)]));
    const scripts=tags(['DFLT','hani','kana'].map(t=>[t,w([4,0,0,65535,2,0,1])]));
    const feats=tags([['dlig',w([0,1,1])],['vert',w([0,1,0])]]);
    set('GSUB',d([65536]),w([10,10+scripts.length,10+scripts.length+feats.length]),scripts,feats,table([vert,lig]))
  }
  const boxes=[],lengths=[],parts=[],hints=[],vert=[];
  let maxPts=0,maxLoops=0,loc=0,hash=(seed|0)^0x811c9dc5;
  const feed=t=>{hash=Math.imul(hash^t,16777619)};
  for(const {id,key}of blocks){feed(id);for(const g of key)feed(chars[g-2-chars.length])}
  for(const [i,row] of all.entries()){
    lengths.push(loc);
    if(!row){hints.push(i?500:1000,0);vert.push(1000,880);continue}
    const xs=[],ys=[],ends=[];
    for(const r of row.paths){
       for(const [x,y]of r){xs.push(x);ys.push(880-y)}
       ends.push(xs.length-1)
    }
    const box=[Math.min(...xs),Math.min(...ys),Math.max(...xs),Math.max(...ys)];
    if(box[3]-box[1]>32767||box[1]<-32000||xs.length>32000)throw new Error('線の長さが範囲外です');
    const dif=v=>v.map((t,i)=>t-(i?v[i-1]:0));
    const q=join([w([ends.length,...box,...ends,0]),new Uint8Array(xs.length),w(dif(xs)),w(dif(ys))]);
    boxes.push(box);
    const height=i<2+2*chars.length?1000:row.advance;
    hints.push(1000,box[0]);vert.push(height,880-box[3]);feed(height);
    for(const v of q)feed(v);
    maxPts=Math.max(maxPts,xs.length);maxLoops=Math.max(maxLoops,ends.length);
    parts.push(q,new Uint8Array(pad(q.length)));loc+=q.length+pad(q.length)
  }

  const X=Math.min(...boxes.map(b=>b[0])),Y=Math.min(...boxes.map(b=>b[1])),
        R=Math.max(...boxes.map(b=>b[2])),T=Math.max(...boxes.map(b=>b[3]));
  const origin=880,stamp=3849984000;
  set('head',d([65536,6554,0,0x5f0f3cf5]),w([3,1000]),d([0,stamp,0,stamp]),
      w([X,Y,R,T,0,8,2,1,0]));
  set('hhea',d([65536]),w([880,-120,0,1000,Math.min(0,X),Math.min(500,1000-R),R,1,0,0,0,0,0,0,0,all.length]));
  const heights=all.map((_,j)=>vert[2*j]);
  const vmin=Math.min(...boxes.map((b,j)=>heights[j+2]-origin+b[1]));
  set('vhea',d([0x11000]),w([500,-500,0,Math.max(...heights),origin-T,Math.min(120,vmin),origin-Y,0,1,0,0,0,0,0,0,all.length]));
  set('hmtx',w(hints));set('vmtx',w(vert));
  set('glyf',...parts);set('loca',d([...lengths,loc]));
  set('maxp',d([65536]),w([all.length,maxPts,maxLoops,0,0,1,0,0,0,0,0,0,0,0]));
  set('post',d([3*65536,0]),w([-90,47]),d([0,0,0,0,0]));
  const astral=chars.some(x=>x>65535);
  const ranges=1<<(59-32)|1<<(49-32)|1<<(50-32)|(astral?1<<(57-32):0);
  set('OS/2',w([4,Math.round((1000*(chars.length+1)-500)/(chars.length+1)),400,5,0,
        650,600,0,75,650,600,0,350,50,300,0]),new Uint8Array(10),d([1,ranges,0,0]),ascii("NONE"),
        w([192,32,Math.min(65535,chars.at(-1)),880,-120,0,Math.max(1000,T),Math.max(200,-Y)]),
        d([1<<17,0]),w([0,0,0,32,Math.max(...blocks.map(b=>b.key.length))]));
  const token=(hash>>>0).toString(16).toUpperCase().padStart(8,'0');
  const family='Ink Lab Brush '+token,ps='InkLabBrush-'+token;
  const names=[[1,family],[2,'Regular'],[3,ps+'-0.100'],[4,family+' Regular'],[5,'Version 0.100'],[6,ps],
     [10,'Generated vertical ligatures. Use a continuous vertical run and dlig.'],[13,credit],
     [14,'https://creativecommons.org/licenses/by-sa/4.0/']];
  const labels=[],records=[];let p=0;
  for(const [key,value] of names){
     const s=w(value.split('').map(c=>c.charCodeAt(0)));
     records.push(3,1,0x409,key,s.length,p);labels.push(s);p+=s.length
  }
  set('name',w([0,names.length,6+12*names.length,...records]),...labels);
  cmap();gsub();
  const keys=[...table.keys()].sort();
  const count=keys.length,z=Math.floor(Math.log2(count)),span=16<<z;
  let size=12+16*count;for(const v of table.values())size+=v.length+pad(v.length);
  const output=new Uint8Array(size),view=new DataView(output.buffer);
  const sum=(offset,len)=>{let t=0;for(let i=offset;i<offset+len;i+=4)t=(t+view.getUint32(i))>>>0;return t};
  output.set(d([65536]));output.set(w([count,span,z,16*count-span]),4);
  let pos=12+count*16,last=0;
  for(const [j,key]of keys.entries()){
     const body=table.get(key);output.set(body,pos);
     output.set(ascii(key),12+16*j);output.set(d([sum(pos,body.length),pos,body.length]),16+16*j);
     if(key==='head')last=pos+8;
     pos+=body.length+pad(body.length)
  }
  view.setUint32(last,0xb1b0afba-sum(0,size));
  return {bytes:output,ps,family}
}
