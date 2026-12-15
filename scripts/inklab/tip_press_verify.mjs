// Standalone worker test. Do not load target contours or text from a web page.
import { readFileSync, writeFileSync } from "node:fs";
import { compileFunction } from "node:vm";
const [folder,face,letters,task="graph"]=process.argv.slice(2);
const pack=JSON.parse(readFileSync(folder+"/input.json","utf8"));
const js=name=>readFileSync(new URL("./web/"+name+".js",import.meta.url),"utf8");
const code=js("tip_input")+"\n"+js("tip_press_graph")+"\n";
const source=task==="graph"?code:readFileSync(folder+"/worker.js","utf8");
const api=compileFunction(source+"\nreturn {pressModule,pressNet,form:typeof formDraft==='function'?formDraft:null};",["self"])({});
const {instance}=await WebAssembly.instantiate(Buffer.from(pack.wasm,"base64"));
const net=api.pressNet(pack.net),result={},card=pack.card[face];
let strokes=0;
const start=performance.now();
for(const c of Array.from(letters)){
  if(api.form){
    result[c]=api.form(instance.exports,net,card,pack.samples[c],null);
    strokes+=result[c].stats.strength.length;
    continue;
  }
  const line=api.pressModule(instance.exports,pack.samples[c]);
  const {adjustments}=net(line,card);
  result[c]=adjustments;
  const layers=api.pressModule(instance.exports,JSON.stringify(adjustments.map(n=>n.slice(0,2))),!!card[7],8);
  if(layers.length!==9||layers[0].length!==line.length)throw Error("strokes");
  strokes+=line.length;
}
console.log(face,Array.from(letters).length,strokes, Math.round(performance.now()-start));
writeFileSync(folder+"/"+face+"-"+task+".json",JSON.stringify(result));
