// Replay the exact browser worker over each letter, without target outlines.
import { readFileSync, createReadStream, writeFileSync, openSync, closeSync, writeSync, renameSync } from "node:fs";
import { createInterface } from "node:readline";
import { createHash } from "node:crypto";
import { compileFunction } from "node:vm";
const [root,where,face,extent="1",selection="all",mode="pressure"]=process.argv.slice(2);
const folder=root+"/press/";
const pack=JSON.parse(readFileSync(folder+"input.json","utf8"));
if(!["pressure","craft"].includes(mode))throw Error("unknown pen");
const sha=x=>createHash("sha256").update(x).digest("hex");
const source=readFileSync(mode==="craft"?root+"/craft/craft.js":folder+"worker.js","utf8");
const program=mode==="craft"?"craftDraft":"formDraft";
const make=compileFunction(source+"\nreturn {pressNet,generate:"+program+"};",["self"])({});
const args=[+extent],signature={};
if(mode==="craft"){
  const buf=readFileSync(root+"/craft/pen.json"),job=JSON.parse(buf);
  if(!job.banks[face]||+extent!==1||job.parser!==sha(source)||job.pressure!==sha(readFileSync(folder+"input.json")))
    throw Error("incompatible craft packet");
  args.unshift({...job.model,...job.banks[face]});
  signature.craft=sha(buf);
}
const card=pack.card[face],net=make.pressNet(pack.net);
const module=Buffer.from(pack.wasm,"base64");
const {instance}=await WebAssembly.instantiate(module);
const target=folder+where+"/"+face;
const sink=openSync(target+".tmp","w");
const hash=createHash("sha256");
const started=performance.now();
const failures=[];
const selected=selection==="all"?null:new Set(Array.from(selection));
let n=0,count=0,changed=0;
for(const base of ["","wide/nibs/"]){
  const src=createInterface({input:createReadStream(root+"/"+base+"atlas.jsonl"),crlfDelay:Infinity});
  for await (const line of src){
    const [c,records]=JSON.parse(line);
    if(selected&&!selected.has(c))continue;
    const raw=records[+card[7]];
    let output;
    try{
      output=make.generate(instance.exports,net,card,pack.samples[c],raw,...args);
      if(output.variants)output.stats.variants=output.variants;
    }catch(e){
      failures.push([c,e.message]);
      if(failures.length<8)console.error(c,String(e.stack).slice(0,430));
      output={row:raw,stats:null};
    }
    const {row,stats}=output;
    if(stats?.strength.some(q=>q>0))changed++;
    // Hex matches the transport of the original proof book.
    for(const m of row[1]){
      if(typeof m[3]!=="string")m[3]=Buffer.from(m[3]).toString("hex");
    }
    count+=row[1].length;
    const body=JSON.stringify([c,row,stats])+"\n";
    hash.update(body);
    if(writeSync(sink,body)!==Buffer.byteLength(body))throw Error("incomplete write");
    n++;
    if(n%500===0)console.log(face,n,count,failures.length,Math.round((performance.now()-started)/1000));
  }
}
closeSync(sink);
if(n!==(selected?.size??10049))throw Error(n);
const log={...signature,face,card,extent:+extent,n,count,changed,failures,sha:hash.digest("hex"),
  script:sha(source),program:sha(module),input:sha(readFileSync(folder+"input.json"))};
renameSync(target+".tmp",target+".jsonl");
writeFileSync(target+".json",JSON.stringify(log)+"\n");
console.log(face,n,count,changed,failures.length,Math.round((performance.now()-started)/1000));
