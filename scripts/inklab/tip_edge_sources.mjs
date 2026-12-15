// Take the frozen browser stroke model through the fitting split.
// Store only the stump descriptions: no need to retain a second copy of
// the generated ink, representation of each vector or the example font.
import {readFileSync,createReadStream,openSync,closeSync,writeFileSync,writeSync,renameSync} from "node:fs";
import {createHash} from "node:crypto";
import {compileFunction} from "node:vm";
import {createInterface} from "node:readline";

const [root,sheet,face]=process.argv.slice(2);
const base=root+"/edge/source/"+face;
const plan=JSON.parse(readFileSync(sheet,"utf8"))[face];
const digest=x=>createHash("sha256").update(x).digest("hex");
const src=readFileSync(root+"/press/worker.js","utf8");
const json=readFileSync(root+"/press/input.json","utf8");
if(digest(src)!==plan.worker||digest(json)!==plan.input)throw Error("worker or corpus version");
const {pressNet,formDraft}=compileFunction(src+"\nreturn {pressNet,formDraft};",["self"])({});
const pack=JSON.parse(json),model=pressNet(pack.net);
const {instance}=await WebAssembly.instantiate(Buffer.from(pack.wasm,"base64"));
const wanted=new Set(plan.letters);
const start=performance.now(),out=openSync(base+".tmp","w"),sha=createHash("sha256");
const {card}=plan;
let n=0,count=0;
for await(const line of createInterface({input:createReadStream(root+"/atlas.jsonl"),crlfDelay:Infinity})){
  const [c,all]=JSON.parse(line);
  if(!wanted.delete(c))continue;
  const {row:[parts,marks]}=formDraft(instance.exports,model,card,pack.samples[c],all[card[7]]);
  const items=marks.map(([layer,k,f,ink])=>[parts[layer][0],k,f,
    (typeof ink==="string"?Buffer.from(ink,"hex"):Buffer.from(ink)).toString("base64")]);
  const record=JSON.stringify([c,items])+"\n";
  if(writeSync(out,record)!==Buffer.byteLength(record))throw Error("partial write");
  sha.update(record);
  n++;count+=items.length;
  if(n%200===0)console.log(n,count,Math.round((performance.now()-start)/1000));
}
if(wanted.size)throw Error("missing "+Array.from(wanted).slice(0,5));
closeSync(out);renameSync(base+".tmp",base+".jsonl");
const info={face,letters:plan.letters,card,input:plan.input,script:plan.worker,n,count,sha:sha.digest("hex")};
writeFileSync(base+".json",JSON.stringify(info)+"\n");
console.log(face,n,count,Math.round((performance.now()-start)/1000));
