// Measure only; use the detector packaged in the tested HTML.
// The reader is never supplied with a KAGE path or a stroke hint.
import {createHash} from "node:crypto";
import {readFileSync,writeFileSync,renameSync,openSync,closeSync,writeSync} from "node:fs";
import {compileFunction} from "node:vm";
import {join} from "node:path";
import {inflateSync} from "node:zlib";

const [page,root,first,stride,trace="",limit="0"]=process.argv.slice(2);
const raw=readFileSync(page,"utf8");
const plan=JSON.parse(readFileSync(join(root,"inputs.json"),"utf8"));
const hash=b=>createHash("sha256").update(b).digest("hex");
const data=JSON.parse(raw.split('<script id="tip-data" type="application/json">')[1].split("</script>")[0]);
const unpack=b=>inflateSync(Buffer.from(b,"base64"));
const wasm=unpack(data.reader.wasm),worker=unpack(data.reader.script);
if(hash(wasm)!==data.reader.engine||hash(worker)!==data.reader.parser)throw Error("reader mismatch");
const impl=compileFunction(worker.toString("utf8")+"\nreturn {openFace,readFace,locateTips,readSelector};",["self"])({});
const payload=unpack(data.finder.data);
if(hash(payload)!==data.finder.sha)throw Error("selector mismatch");
const model={cut:data.finder.cut,score:impl.readSelector(Uint8Array.from(payload).buffer,data.finder.layers)};
for(let j=+first;j<Math.min(plan.fonts.length,Number(limit)||plan.fonts.length);j+=+stride){
  const [name,input,sans,sha]=plan.fonts[j];
  const source=readFileSync(input),timer=performance.now();
  if(hash(source)!==sha)throw Error(name);
  const face=(await WebAssembly.instantiate(wasm,{})).instance.exports;
  impl.openFace(face,source,0);
  const dest=trace&&trace!=="same"?trace:root;
  const tmp=join(dest,name+".tmp"),file=join(dest,name+".f32"),fd=openSync(tmp,"w");
  const turns=[];
  const log={name,sans,sha,reader:data.reader.parser,finder:data.finder.sha,cut:model.cut,
             glyphs:0,active:0,counts:[0,0,0,0],skipped:[]};
  for(const c of plan.letters){
    const rings=impl.readFace(face,c,0);
    if(!rings.length)continue;
    log.glyphs++;
    let sites;
    try{({sites}=impl.locateTips(rings,model))}
    catch(err){
      if(!/筆端の候補が多すぎます|輪郭が複雑/.test(err.message))throw err;
      log.skipped.push(c);continue;
    }
    if(sites.length)log.active++;
    for(const t of sites){
      const row=new Float32Array([c.codePointAt(0),t.kind,t.layer,t.confidence,...t.f,...t.arc.flat()]);
      if(row.length!==206||!row.every(Number.isFinite))throw Error(name+" "+c);
      if(writeSync(fd,row)!==row.byteLength)throw Error("short write");
      log.counts[t.kind]++;
      if(trace)turns.push(t.turns.map(([where,angle])=>[where,angle]));
    }
  }
  closeSync(fd);renameSync(tmp,file);
  log.archive=hash(readFileSync(file));
  if(trace){
    if(trace!=="same"&&hash(readFileSync(join(root,name+".f32")))!==log.archive)throw Error("different target contours");
    const program=join(dest,name+".turns.json");
    writeFileSync(program,JSON.stringify(turns)+"\n");log.turns=hash(readFileSync(program));
  }
  writeFileSync(join(dest,name+".json"),JSON.stringify(log)+"\n");
  console.log(name,log.glyphs,log.active,log.counts,log.skipped.length,Math.round((performance.now()-timer)*.001));
}
