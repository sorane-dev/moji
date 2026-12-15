// Compare the actual wasm reader and the local reference atlas on
// identical inputs. Only the packaged application code runs as JS.
// The text of a glyph is *always* data, never interpolated into code.
import {readFileSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {compileFunction} from "node:vm";
const root=process.argv[2]||"work/inklab/nibs";
const script=p=>readFileSync(new URL("web/"+p,import.meta.url),"utf8");
const paint=compileFunction(script("tip_input.js")+"\n"+script("tip_worker.js")+"\nreturn paintInput;",["self"])({});
const input=new Map(readFileSync(join(root,"alphabet/archive.jsonl"),"utf8").trim().split("\n").map(v=>JSON.parse(v)));
const file=readFileSync(join(root,"port/tip_port.wasm"));
let pen;
const errors={};
const make=()=>({total:0,common:0,missing:0,extra:0,newTips:[],top:[],pos:[],width:[],context:[]});
const audit=[make(),make()];
function byOwner(row){
  return new Map(row[1].map(([layer,kind,f,image])=>[row[0][layer][0]*4+kind,[f,image]]));
}
function compare(item,base,live,c){
  const x=byOwner(base),y=byOwner(live);
  item.total+=x.size;
  for(const k of y.keys())if(!x.has(k)){item.extra++;item.newTips.push([c,k])}
  for(const [k,[f,image]] of x){
    if(!y.has(k)){item.missing++;continue}
    const [query,b]=y.get(k);
    item.common++;
    const shift=Math.hypot(query[0]-f[0],query[1]-f[1]);
    const width=Math.abs(query[3]-f[3]);
    const a=Buffer.from(image,"hex");
    let delta=0;
    if(a.length!==b.length)throw Error("bad context width");
    for(let j=0;j<a.length;j++)delta+=Math.abs(a[j]-b[j]);
    item.pos.push(shift);item.width.push(width);item.context.push(delta/a.length);
    if(shift>1||width>1)item.top.push([c,k,shift,width]);
  }
}
let seen=0;
for(const row of readFileSync(join(root,"atlas.jsonl"),"utf8").trim().split("\n")){
  if(!pen)pen=(await WebAssembly.instantiate(file,{})).instance.exports;
  const [c,base]=JSON.parse(row);
  if(!input.has(c))throw Error("no input for "+c);
  let live;
  try{live=paint(pen,input.get(c))}
  catch(e){errors[c]=String(e.message||e);pen=null;continue}
  for(let i=0;i<2;i++)compare(audit[i],base[i],live.row[i],c);
  if(++seen%1000===0)console.log(seen,Object.keys(errors).length);
}
for(const item of audit){
  for(const key of ["pos","width","context"]){
    const sorted=item[key].sort((a,b)=>a-b);
    item[key]=[.5,.9,.95,.99,1].map(q=>+sorted[Math.floor((sorted.length-1)*q)].toFixed(6));
  }
  item.deviations=item.top.length;
  item.top.sort((a,b)=>b[2]-a[2]);
  item.top=item.top.slice(0,6);
  console.log(item.total,item.common,item.missing,item.extra,item.pos,item.width,item.context);
}
writeFileSync(join(root,"port/check.json"),JSON.stringify({total:input.size,ok:seen,errors,quantiles:[.5,.9,.95,.99,1],audit},null,1)+"\n");
console.log("ok",seen,"fail",Object.keys(errors).length);
