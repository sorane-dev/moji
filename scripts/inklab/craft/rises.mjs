// Post-generation only. This program never sees any generated shapes.
// Use the return on the actual print, even if it has another turn pattern.
import {readFileSync as read,writeFileSync as write} from "node:fs";
import {join} from "node:path";
import {createHash} from "node:crypto";
import {compileFunction} from "node:vm";

const [d]=process.argv.slice(2);
const sha=v=>createHash("sha256").update(v).digest("hex");
const load=f=>JSON.parse(read(join(d,f)));
const plan=load("plan.json"),pack=load("../press/input.json"),pen=load("pen.json");
const sets=load("reserved.json");
const source=read(join(d,"craft.js"),"utf8"),wasm=read(join(d,"../type/tip_face.wasm"));
if(sha(source)!==pen.parser||sha(wasm)!==pen.reader)throw Error("version");
const api=compileFunction(source+`
return {openFace,readFace,pressModule,larkMap,larkExamples,larkScore};`,["self"])({});
const core=(await WebAssembly.instantiate(Buffer.from(pack.wasm,"base64"))).instance.exports;
const targets=[];
for(const [split,letters] of Object.entries(sets)){
  for(const c of letters){
    if(plan.panel.includes(c))throw Error("included support");
    const query=api.larkMap(api.pressModule(core,pack.samples[c]));
    if(query.length)targets.push({split,c,query});
  }
}
for(const [name,path,digest]of plan.fonts.slice(0,4)){
  const data=read(path);
  if(sha(data)!==digest)throw Error("changed font");
  const face=(await WebAssembly.instantiate(wasm)).instance.exports;
  api.openFace(face,data,0);
  const rows=[];
  for(const {split,c,query}of targets){
    const loops=api.readFace(face,c,0);
    // No KanjiVG directions for most of the extension. Use each KAGE
    // axis once to find the same region of the print in all three arms.
    const hints=split==="test"?plan.guides[c].rises:query.map(t=>[t.i,0,t.a,t.b,t.x,t.y]);
    const found=api.larkExamples(loops,hints);
    const pairs=api.larkScore(query,found);
    const sample=pen.banks[name].risers;
    const usable=pairs.map(({i,id,style})=>{
      const {pivot,path}=found.find(t=>t.i===i).b;
      return {id,pivot,path,style,same:style===sample?.style};
    });
    rows.push({c,split,present:!!loops.length,regions:query.map(t=>[t.i,t.x,t.y]),usable});
  }
  write(join(d,name+".rises.json"),JSON.stringify({name,sha:digest,parser:pen.parser,rows})+"\n");
  console.log(name,rows.length,rows.reduce((n,t)=>n+t.usable.length,0));
}
