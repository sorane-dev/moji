// Construct weak training labels from KanjiVG only AFTER proposing all
// terminals and extracting features from the actual font outline.
import {readFileSync,closeSync,openSync,writeSync,renameSync} from "node:fs";
import {join} from "node:path";
import {compileFunction} from "node:vm";
const [dest,first,stride,subset]=process.argv.slice(2);
const root=join(dest,"..");
const plan=JSON.parse(readFileSync(join(dest,"inputs.json"),"utf8"));
const guides=JSON.parse(readFileSync(join(root,"hints.json"),"utf8")).hints;
const code=["tip_input","tip_hands","tip_spots"].map(p=>readFileSync(new URL("web/"+p+".js",import.meta.url),"utf8")).join("\n");
const impl=compileFunction(code+"\nreturn {openFace,readFace,findSamples,candidatesForOutline,keyForCut,outlineFeature,observeCut};",["self"])({});
const wasm=readFileSync(join(root,"type/tip_face.wasm"));
for(let j=+first;j<plan.fonts.length;j+=+stride){
  const [name,file,development]=plan.fonts[j];
  if(subset&&j>=+subset)break;
  const tmp=join(dest,name+".tmp"),result=join(dest,name+".f32");
  const pen=(await WebAssembly.instantiate(wasm,{})).instance.exports;
  impl.openFace(pen,readFileSync(file),0);
  const fd=openSync(tmp,"w");
  let active=0,hits=0,chars=0,possible=0;
  const clk=performance.now();
  for(const [ch,split] of Object.entries(plan.letters)){
    if(development&&split!==1)continue;
    const rings=impl.readFace(pen,ch,0);
    if(!rings.length)continue;
    const sites=impl.candidatesForOutline(rings);
    const inputs=sites.map(t=>impl.outlineFeature(rings,t,sites));
    const targets=impl.findSamples(rings,guides[ch]?.[1]||[]);
    const truth=new Set(targets.map(impl.keyForCut));
    let matched=0;
    const a=new Float32Array(sites.length*(8+144+448));
    for(const [q,t] of sites.entries()){
      const good=+truth.has(impl.keyForCut(t));
      const meta=[ch.codePointAt(0),split,j,q,t.kind,t.layer,good,t.rank];
      matched+=good;
      a.set(meta.concat(inputs[q],impl.observeCut(rings,t)),q*600);
    }
    if(matched!==truth.size||targets.length!==truth.size)throw Error("ambiguous id "+name+" "+ch+" "+[matched,truth.size,targets.length,[...truth].filter(x=>!sites.some(t=>impl.keyForCut(t)===x))]);
    if(!a.every(Number.isFinite))throw Error("nonfinite shape");
    if(a.length&&writeSync(fd,a)!==a.byteLength)throw Error("short write");
    possible+=truth.size;chars++;active+=sites.length;hits+=matched;
  }
  closeSync(fd);renameSync(tmp,result);
  console.log(j,name,chars,active,hits,possible,Math.round(performance.now()-clk)/1000);
}
