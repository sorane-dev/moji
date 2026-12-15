/* CFF2 writer. Base metrics, glyph order, variation regions and
   licensing metadata stay fixed. Only endpoint motion is editable. */
const WeightFont=(()=>{
  const unpack=s=>Uint8Array.from(atob(s),x=>x.charCodeAt(0));
  const join=rows=>{
    const a=new Uint8Array(rows.reduce((s,v)=>s+v.length,0));
    let p=0;
    for(const v of rows){a.set(v,p);p+=v.length}
    return a;
  };
  const big=x=>[x>>>24,x>>>16&255,x>>>8&255,x&255];
  const num=x=>[29,...big(x)];
  function put(a,x){
    if(!Number.isInteger(x)||Math.abs(x)>32767)throw Error("輪郭の座標が範囲外です。");
    if(x>=-107&&x<=107)a.push(x+139);
    else if(Math.abs(x)<=1131){
      const d=Math.abs(x)-108;
      a.push((x>0?247:251)+(d>>8),d&255);
    }else a.push(28,x>>8&255,x&255);
  }
  function commands(row,extra){
    // row.b and row.c are delta vectors in font design units.
    // Each operand has the main weight and the weight × closure delta.
    // No separate closure region applies to the regular master.
    const a=[],p=[0,0],b=[0,0],g=[0,0];
    const edit=extra||{};
    let cursor=0;
    for(const op of row.ops){
      if(op==="Z")continue;
      for(let k=0;k<(op==="C"?6:2);k++){
        const i=cursor++,j=i%2,sign=j?-1:1;
        const u=row.a[i]*sign+(j?880:0),v=(row.b[i]+(edit[i]||0))*sign,w=row.c?row.c[i]*sign:0;
        put(a,u-p[j]);
        if(v!==b[j]||w!==g[j]){put(a,v-b[j]);if(row.c)put(a,w-g[j]);a.push(140,16)}
        p[j]=u;b[j]=v;g[j]=w;
      }
      a.push(op==="M"?21:op==="L"?5:8);
    }
    if(cursor!==row.a.length||a.length>65535)throw Error("字形の長さが不正です。");
    return Uint8Array.from(a);
  }
  function index(rows){
    let p=1;
    const offsets=[p,...rows.map(r=>p+=r.length)];
    return join([big(rows.length),[4],offsets.flatMap(big),...rows]);
  }
  function cff(doc,edits){
    const programs=index([[],[],...Array.from(doc.order,c=>commands(doc.data[c],edits[c]))]);
    const regions=unpack(doc.regions);
    const top=(fd,cs,vs)=>[...num(fd),12,36,...num(cs),17,...num(vs),24];
    const size=top(0,0,0).length;
    const start=5+size+4,cs=start+regions.length,fd=cs+programs.length;
    const end=x=>index([[139,...num(x),18]]);
    return join([[2,0,5,size>>8,size&255],top(fd,cs,start),big(0),regions,programs,end(fd+end(0).length)]);
  }
  function patch(bytes,old,id){
    for(const wide of [false,true]){
      const encode=t=>Uint8Array.from(Array.from(t,c=>wide?[0,c.charCodeAt(0)]:[c.charCodeAt(0)]).flat());
      const match=encode(old),to=encode(id);
      outer:for(let i=0;i<=bytes.length-match.length;i++){
        for(let j=0;j<match.length;j++)if(bytes[i+j]!==match[j])continue outer;
        bytes.set(to,i);
      }
    }
  }
  function sum(bytes){
    const v=new DataView(bytes.buffer,bytes.byteOffset,bytes.length);
    let total=0;
    for(let i=0;i<bytes.length;i+=4)total=(total+v.getUint32(i))>>>0;
    return total;
  }
  function sfnt(tables){
    const keys=Object.keys(tables).sort(),n=keys.length,order=Math.floor(Math.log2(n)),k=2**order;
    const dir=new Uint8Array(12+n*16),v=new DataView(dir.buffer);
    dir.set([79,84,84,79]);
    [n,k*16,order,(n-k)*16].forEach((x,i)=>v.setUint16(4+i*2,x));
    let start=dir.length,head;
    const parts=[dir];
    for(const [i,key] of keys.entries()){
      const b=tables[key],offset=12+i*16;
      const tag=Array.from(key,c=>c.charCodeAt(0));
      const data=new Uint8Array((b.length+3)&~3);
      data.set(b);
      if(key==="head"){head=start;data.fill(0,8,12)}
      dir.set(tag,offset);v.setUint32(offset+4,sum(data));
      v.setUint32(offset+8,start);v.setUint32(offset+12,b.length);
      parts.push(data);start+=data.length;
    }
    const bytes=join(parts);
    new DataView(bytes.buffer).setUint32(head+8,(0xb1b0afba-sum(bytes))>>>0);
    return bytes;
  }
  function build(doc,edits){
    const tables=Object.fromEntries(Object.entries(doc.tables).map(([k,s])=>[k,unpack(s)]));
    const curves=tables.CFF2=cff(doc,edits);
    let h=2166136261;
    for(const byte of curves)h=Math.imul(h^byte,16777619);
    const id=doc.name.slice(0,4)+(h>>>0).toString(16).padStart(8,"0");
    patch(tables.name,doc.name,id);
    return {id,bytes:sfnt(tables)};
  }
  async function decode(entry){
    const stream=new Blob([unpack(entry.bytes)]).stream().pipeThrough(new DecompressionStream("deflate"));
    return JSON.parse(await new Response(stream).text());
  }
  return {build,decode};
})();
