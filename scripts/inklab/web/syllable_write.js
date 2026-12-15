
// Keep the kana GIDs stable for GSUB. Mixed kanji enter at the end of
// the font; cmap groups are sorted by Unicode separately from the GIDs.
function proofFont(meta,rows,imports,authors){
  /* SHARED CFF PRIMITIVES */
  function delta(ops,x){
    if(Number.isInteger(x))return put(ops,x);
    const value=Math.round(x*65536);
    if(!Number.isSafeInteger(value)||Math.abs(value)>2147483647)throw Error("輪郭の相対座標が範囲外です。");
    ops.push(255,value>>>24,value>>>16&255,value>>>8&255,value&255);
  }
  const snap=x=>nearest(x*(1000/128)*65536)/65536;
  const order=[...rows,...imports];
  if(rows.length!==meta.cmap.length+meta.hidden.length||order.length>2400)throw Error("原稿の字数を確認してください。");
  let hash=2166136261;
  const update=x=>{hash=Math.imul(hash^x,16777619)};
  const chars=[[32,1]];
  let left=0,right=0,top=0,bottom=0;
  const hmtx=[1000,0,500,0],vmtx=[1000,0,1000,0];
  let lsb=0,rsb=0,hmax=0,tsb=0,bsb=0,vmax=0;
  const programs=[],namesById=[];
  const encode=width=>{const ops=[];put(ops,width);return ops};
  programs.push(raw([...encode(1000),14]),raw([...encode(500),14]));
  for(const [idx,row] of order.entries()){
    const gid=idx+2;
    const cp=idx<meta.cmap.length?meta.cmap.codePointAt(idx):idx>=rows.length?row.c.codePointAt(0):0;
    if(cp)chars.push([cp,gid]);
    update(cp);
    namesById.push(cp?(cp<65536?"uni":"u")+cp.toString(16).toUpperCase().padStart(4,"0"):"variant"+gid);
    const w=cp===0x3099||cp===0x309a?0:1000;
    const ops=encode(w);
    const box=rectangle();
    const {x,r}=row;
    let last=[0,0],start=0;
    const xy=j=>[snap(x[j]),880-snap(x[j+1])];
    function step(p){
      delta(ops,p[0]-last[0]);delta(ops,p[1]-last[1]);last=p;
    }
    for(const m of r){
      const here=xy(start);
      box.add(...here);step(here);ops.push(21);
      for(let i=0;i<m;i++){
        const j=start+i*6;
        const a=xy(j+2),b=xy(j+4),c=i===m-1?here:xy(j+6);
        box.curve(last,a,b,c);
        step(a);step(b);step(c);ops.push(8);
      }
      start+=m*6;
    }
    if(!r.length&&cp!==0x3000||start!==x.length)throw Error("空の輪郭を含みます。");
    ops.push(14);
    if(ops.length>65535)throw Error(row.c+" の輪郭が大きすぎます。");
    for(const v of ops)update(v);
    programs.push(raw(ops));
    const [x0,y0,x1,y1]=r.length?box.bounds():[0,0,0,0];
    if(!Number.isFinite(x0+y0+x1+y1))throw Error("有効な輪郭がありません。");
    left=Math.min(left,Math.floor(x0));right=Math.max(right,Math.ceil(x1));
    top=Math.max(top,Math.ceil(y1));bottom=Math.min(bottom,Math.floor(y0));
    const ll=nearest(x0),tt=880-nearest(y1);
    hmtx.push(w,ll);vmtx.push(w,tt);
    lsb=Math.min(lsb,ll);rsb=Math.min(rsb,w-Math.ceil(x1));hmax=Math.max(hmax,Math.ceil(x1));
    tsb=Math.min(tsb,tt);bsb=Math.min(bsb,w-880+Math.floor(y0));vmax=Math.max(vmax,880-Math.floor(y0));
  }
  chars.sort((a,b)=>a[0]-b[0]);
  if(new Set(chars.map(t=>t[0])).size!==chars.length)throw Error("同じ文字を二重に登録しようとしました。");
  const label=(hash>>>0).toString(16).toUpperCase().padStart(8,"0");
  const family="Ink Lab Kana "+label,ps="InkLabKana"+label+"-Regular";
  const strings=["0.110","Derived font. See copyright in the name table and the accompanying SIL OFL 1.1 notices.",
    family+" Regular",family,"Regular",...namesById];
  const tables={};
  for(const [key,raw64] of Object.entries(meta.template))tables[key]=Uint8Array.from(atob(raw64),c=>c.charCodeAt(0));
  const bmp=chars.filter(([cp])=>cp<65535),ends=[...bmp.map(t=>t[0]),65535];
  const n4=ends.length,k=2**Math.floor(Math.log2(n4));
  const short=words([4,16+8*n4,0,2*n4,2*k,Math.log2(k),2*(n4-k),
    ...ends,0,...ends,...bmp.map(([cp,gid])=>gid-cp),1,...ends.map(()=>0)]);
  const wide=join([words([12,0]),longs([16+12*chars.length,0,chars.length,...chars.flatMap(([cp,gid])=>[cp,cp,gid])])]);
  const dir=join([words([0,4,0,3]),longs([36]),words([0,4]),longs([36+short.length]),
    words([3,1]),longs([36]),words([3,10]),longs([36+short.length])]);
  tables.cmap=join([dir,short,wide]);
  tables.maxp.set(words([programs.length]),4);
  const os=tables["OS/2"],ranges=[1,0,0,0];
  const flag=bit=>{ranges[bit>>5]|=1<<(bit&31)};
  for(const bit of [31,48,49,50,59,68])flag(bit);
  for(const [cp] of chars){
    if(cp>65535)flag(57);
    if(cp>=0xe000&&cp<=0xf8ff)flag(60);
    if(cp>=0xf0000)flag(90);
    if(cp>=0xf900&&cp<=0xfaff||cp>=0x2f800&&cp<=0x2fa1f)flag(61);
  }
  os.set(longs(ranges),42);
  os.set(words([32,Math.min(65535,chars.at(-1)[0])]),64);
  os.set(words([Math.round(1000-500/(chars.length-2))]),2);
  os.set(words([Math.max(1160,top),Math.max(330,-bottom)]),74);
  if(os.length>=86)os.set(longs([1<<17,0]),78);
  if(os.length>=96)os.set(words([2]),94);
  const commands=index(programs);
  const charset=join([[0],words([1,...order.map((_,i)=>396+i)])]);
  const names=index([text(ps)]),stringsIndex=index(strings.map(text)),global=index([]);
  const header=[1,0,4,4];
  /* SHARED TOP DICT */
  tables.hmtx=words(hmtx);tables.vmtx=words(vmtx);
  tables.head.set(longs([Math.round(.110*65536),0]),4);
  tables.head.set(words([left,bottom,right,top]),36);
  tables.hhea.set(words([1000,lsb,rsb,hmax]),10);
  tables.vhea.set(words([1000,tsb,bsb,vmax]),10);
  for(const key of ["hhea","vhea"])tables[key].set(words([programs.length]),34);
  const namesOut={0:authors,1:family,2:"Regular",3:ps+"-0.110",4:family+" Regular",
    5:"Version 0.110",6:ps,10:"Experimental kana proof. Review shapes, spacing and sources.",
    13:"This Font Software is licensed under the SIL Open Font License, Version 1.1.",
    14:"https://openfontlicense.org/"};
  /* SHARED SFNT AND ZIP */


function fromTaggedCurve(c,points){
  const check=ok=>{if(!ok)throw Error(c+" の制御点の並びを確認してください。")};
  check(Array.isArray(points)&&points.length>0&&points.length<=12288&&points.length%3===0);
  const n=points.length/3;
  const flag=i=>points[i*3+2],v=i=>[points[3*i]*.128,points[3*i+1]*.128];
  const out=[],r=[];
  function line(p,q){
    if(p[0]===q[0]&&p[1]===q[1])return;
    const step=timesP(subP(q,p),1/3);
    out.push(...p,...addP(p,step),...subP(q,step));
  }
  let start=0;
  for(let j=0;j<n;j++){
    const x=points[3*j],y=points[3*j+1],f=flag(j);
    check(Number.isInteger(x)&&Number.isInteger(y)&&Math.abs(x)<=4096&&Math.abs(y)<=4096);
    check(Number.isInteger(f)&&f>=0&&f<=3);
    if(f<2)continue;
    const stop=j+1,mark=out.length;
    check(flag(start)&1);
    for(let i=start;i<stop;){
      const p=v(i);
      if(i+1===stop){line(p,v(start));break}
      if(flag(i+1)&1){line(p,v(i+1));i++;continue}
      check(i+3<=stop&&!(flag(i+2)&1)&&(i+3===stop||flag(i+3)&1));
      out.push(...p,...v(i+1),...v(i+2));
      i+=3;
    }
    if(out.length>mark)r.push((out.length-mark)/6);
    start=stop;
  }
  check(start===n&&r.length>0);
  return {c,r,x:Float64Array.from(out)};
}
function validCode(cp){
  return Number.isInteger(cp)&&cp>=0x21&&cp<=0x10fffd&&
    !(cp>=0xd800&&cp<=0xdfff)&&cp%65536<65534&&!(cp>=0x7f&&cp<=0x9f);
}
async function importedPaths(meta,doc){
  const check=ok=>{if(!ok)throw Error("漢字の輪郭か編集データの版を確認してください。")};
  let input,mode;
  if(doc?.format==="ink-lab-curves/1"){
    mode=doc.style;
    check(Array.isArray(doc.rows)&&doc.rows.length<=1500);
    input=doc.rows;
  }else if(doc?.format==="ink-lab-family/1"){
    const cfg=doc.config;
    check(meta.family.compatible.includes(doc.stamp)&&cfg);
    mode=cfg.style;
    check(["mincho","gothic"].includes(mode)&&Array.isArray(cfg.imported)&&Array.isArray(doc.positions));
    check(doc.positions.length<=1500&&cfg.imported.length<=1500);
    const flags=new Map(),slot=meta.family.masks[mode];
    const v=await unpack64(slot.flags);
    let i=0;
    for(const [j,c] of Array.from(meta.family.chars).entries()){
      flags.set(c,v.subarray(i,i+slot.n[j]));i+=slot.n[j];
    }
    for(const {cp,points} of cfg.imported){
      check(validCode(cp)&&Array.isArray(points)&&points.length<=12288);
      flags.set(String.fromCodePoint(cp),points.filter((_,k)=>k%3===2));
    }
    input=doc.positions.map(([c,x])=>{
      const f=flags.get(c);
      check(f&&Array.isArray(x)&&x.length===f.length*2);
      return {cp:c.codePointAt(0),points:Array.from(f,(k,j)=>[x[j*2],x[j*2+1],k]).flat()};
    });
  }else check(false);
  check(["mincho","gothic"].includes(mode));
  const seen=new Set(),rows=[],skipped=[];
  for(const {cp,points} of input){
    check(validCode(cp)&&!seen.has(cp));
    seen.add(cp);
    const c=String.fromCodePoint(cp);
    if(meta.cmap.includes(c)){skipped.push(c);continue}
    fromTaggedCurve(c,points);
    rows.push({cp,points});
  }
  check(rows.length<=1500);
  return {format:"ink-lab-curves/1",style:mode,rows,skipped};
}
function cubicD(row,scale=1,digits=4){
  if(!row)return "";
  const {x,r}=row;
  const pair=j=>Number((x[j]*scale).toFixed(digits))+" "+Number((x[j+1]*scale).toFixed(digits));
  let start=0,d="";
  for(const n of r){
    d+="M"+pair(start);
    for(let i=0;i<n;i++){
      const k=start+i*6;
      d+="C"+pair(k+2)+" "+pair(k+4)+" "+pair(i+1===n?start:k+6);
    }
    start+=n*6;d+="Z";
  }
  return d;
}
function syllableSVG(row){
  const d=cubicD(row,1000/128,6);
  return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 1000"><path d="'+d+'"/></svg>\n';
}
const codeName=c=>Array.from(c,t=>"U+"+t.codePointAt(0).toString(16).toUpperCase().padStart(4,"0")).join("-");
