// Static, unhinted TrueType from the editor's actual quadratic nodes.
// Tables that do not depend on point coordinates come from a FontTools
// template in outline_viewer.py. No downloaded library or remote upload.
function editFont(rows,seed,weight,familyId,license,copyright) {
  const data=n=>new Uint8Array(n);
  const view=b=>new DataView(b.buffer,b.byteOffset,b.length);
  const u16=(b,o,n)=>view(b).setUint16(o,n);
  const u32=(b,o,n)=>view(b).setUint32(o,n);
  const padded=n=>(n+3)&~3;
  const words=w=>{const b=data(2*w.length);w.forEach((x,i)=>u16(b,2*i,x));return b};
  const longs=w=>{const b=data(4*w.length);w.forEach((x,i)=>u32(b,4*i,x));return b};
  function join(...pieces){
    const b=data(pieces.reduce((n,x)=>n+x.length,0));
    let offset=0;
    for(const p of pieces){b.set(p,offset);offset+=p.length}
    return b;
  }
  const pow2=n=>2**Math.floor(Math.log2(n));
  const order=[...rows].sort((a,b)=>a.cp-b.cp);
  if(!order.length||order.length>4000||new Set(order.map(r=>r.cp)).size!==order.length)throw Error('文字の割り当てを確認してください');
  const count=order.length+2;
  const tables={};
  for(const [k,v] of Object.entries(seed))tables[k]=Uint8Array.from(atob(v),c=>c.charCodeAt(0));
  let left=0,right=0,top=0,bottom=0,most=0,loops=0;
  const locations=[0,0,0],outlines=[],metrics=[1000,0,500,0],vertical=[1000,0,1000,0];
  let lsb=0,rsb=0,tsb=0,bsb=0;
  let h=2166136261;
  for(const row of order){
    const {cp,xy,flags}=row;
    if(cp<33||cp>=0x110000||xy.length!==2*flags.length||!flags.length||flags.length>16000||!(flags.at(-1)&2))throw Error('文字に不足があります');
    const stops=[],bits=[],dx=[],dy=[];
    let x=0,y=0,lo=Infinity,hi=-Infinity,low=Infinity,high=-Infinity;
    for(let k=0;k<flags.length;k++){
      const xx=Math.round(xy[2*k]),yy=Math.round(xy[2*k+1]);
      if(!Number.isFinite(xx+yy)||Math.max(Math.abs(xx),Math.abs(yy))>4000)throw Error('点を枠に近づけてください');
      if(flags[k]&2)stops.push(k);
      bits.push(flags[k]&1);dx.push(xx-x);dy.push(yy-y);
      x=xx;y=yy;
      lo=Math.min(lo,x);hi=Math.max(hi,x);low=Math.min(low,y);high=Math.max(high,y);
    }
    const pieces=join(words([stops.length,lo,low,hi,high,...stops,0]),Uint8Array.from(bits),words(dx),words(dy));
    const bytes=data(padded(pieces.length));bytes.set(pieces);
    h=Math.imul(h^cp,16777619);
    for(const c of bytes)h=Math.imul(h^c,16777619);
    outlines.push(bytes);
    locations.push(locations.at(-1)+bytes.length);
    metrics.push(1000,lo);vertical.push(1000,880-high);
    left=Math.min(left,lo);right=Math.max(right,hi);top=Math.max(top,high);bottom=Math.min(bottom,low);
    lsb=Math.min(lsb,lo);rsb=Math.min(rsb,1000-hi);
    tsb=Math.min(tsb,880-high);bsb=Math.min(bsb,120+low);
    most=Math.max(most,flags.length);loops=Math.max(loops,stops.length);
  }
  tables.glyf=join(...outlines);tables.loca=longs(locations);
  tables.hmtx=words(metrics);tables.vmtx=words(vertical);
  const head=tables.head;
  u32(head,8,0);
  head.set(words([left,bottom,right,top]),36);
  u16(head,44,weight>=700?1:0);
  u16(head,50,1);
  tables.maxp.set(words([count,most,loops]),4);
  tables.hhea.set(words([1000,lsb,rsb,right]),10);u16(tables.hhea,34,count);
  tables.vhea.set(words([1000,tsb,bsb,880-bottom]),10);u16(tables.vhea,34,count);
  const os=tables['OS/2'];
  u16(os,2,Math.round((1000*order.length+500)/(order.length+1)));u16(os,4,weight);
  u16(os,62,weight>=700?32:64);
  u16(os,64,32);u16(os,66,Math.min(65535,order.at(-1).cp));
  u16(os,74,Math.max(1160,top));u16(os,76,Math.max(330,-bottom));
  // OS/2 Unicode ranges used by this specimen (space, kana, CJK and SMP).
  const ranges=[1,0,0,0];
  for(const {cp} of order){
    const bit=cp>=0x3040&&cp<=0x309f?49:cp>=0x30a0&&cp<=0x30ff?50:cp>65535?57:59;
    ranges[bit>>5]|=1<<(bit&31);
  }
  os.set(longs(ranges),42);
  const points=[32,...order.map(r=>r.cp)];
  const bmp=points.filter(v=>v<65535).concat(65535);
  const cnt=bmp.length,span=pow2(cnt);
  const four=words([4,16+8*cnt,0,2*cnt,2*span,Math.log2(span),2*(cnt-span),
      ...bmp,0,...bmp,...bmp.map((v,j)=>v===65535?1:j+1-v),...bmp.map(()=>0)]);
  const full=join(words([12,0]),longs([16+12*points.length,0,points.length]),longs(points.flatMap((v,k)=>[v,v,k+1])));
  const offset=36;
  tables.cmap=join(words([0,4]),words([0,3]),longs([offset]),words([0,4]),longs([offset+four.length]),
    words([3,1]),longs([offset]),words([3,10]),longs([offset+four.length]),four,full);
  const mark=(h>>>0).toString(16).padStart(8,'0');
  const family='Ink Lab Edit '+familyId+' W'+weight+' '+mark;
  const style=weight>=700?'Bold':'Regular',ps=family.replaceAll(' ','')+'-'+style;
  const names={0:copyright,1:family,2:style,3:ps+'-0.101',4:family+' '+style,5:'Version 0.101',6:ps,
     10:'User-adjustable static proof. Check before use.',13:license,14:'https://openfontlicense.org/'};
  const strings=[],records=[];
  let size=0;
  for(const [k,val] of Object.entries(names)){
    const a=words(Array.from({length:val.length},(_,i)=>val.charCodeAt(i)));
    records.push(3,1,0x409,Number(k),a.length,size);
    strings.push(a);size+=a.length;
  }
  tables.name=join(words([0,strings.length,6+strings.length*12,...records]),...strings);
  const tags=Object.keys(tables).sort(),n=tags.length,s=pow2(n);
  const result=data(12+16*n+tags.reduce((z,t)=>z+padded(tables[t].length),0));
  result.set(words([1,0,n,s*16,Math.log2(s),16*(n-s)]));
  function checksum(start,len){
    let v=0;const r=view(result);
    for(let pos=start;pos<start+len;pos+=4)v+=r.getUint32(pos);
    return v>>>0;
  }
  let cursor=12+16*n,adjust=0;
  tags.forEach((tag,j)=>{
    const block=tables[tag],entry=12+j*16;
    result.set(block,cursor);
    if(tag==='head')adjust=cursor+8;
    result.set(new TextEncoder().encode(tag),entry);
    result.set(longs([checksum(cursor,padded(block.length)),cursor,block.length]),entry+4);
    cursor+=padded(block.length);
  });
  u32(result,adjust,0xb1b0afba-checksum(0,result.length));
  return result;
}
