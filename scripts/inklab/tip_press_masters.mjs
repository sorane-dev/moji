// A separate, read-only comparison booklet. Load it only after the drafts
// exist. Neither press nor pen receives the demonstration contours.
import {createHash} from "node:crypto";
import {readFileSync,writeFileSync} from "node:fs";
import {compileFunction} from "node:vm";
import {join} from "node:path";
import {inflateSync} from "node:zlib";

const [page,root]=process.argv.slice(2);
const read=file=>JSON.parse(readFileSync(join(root,file),"utf8"));
const inputs=read("wide/inputs.json"),gallery=read("practice/gallery.json");
const reader=JSON.parse(readFileSync(page,"utf8").split('<script id="tip-data" type="application/json">')[1].split("</script>")[0]).reader;
const sha=x=>createHash("sha256").update(x).digest("hex");
const unzip=b=>inflateSync(Buffer.from(b,"base64"));
const wasm=unzip(reader.wasm),src=unzip(reader.script);
if(sha(wasm)!==reader.engine||sha(src)!==reader.parser)throw Error("reader mismatch");
const impl=compileFunction(src.toString("utf8")+"\nreturn {openFace,readFace,takeInterval,packRing};",["self"])({});
const letters=new Set([..."木水寺永林森大人冬風小月本校鱗払跳心思花息悲回泳点氷馬烈聱艗雫泉飛電見光元札巴必女夜沐魚清夕愛恋志気視菜空読浪録紙和田旅行遠間窓景雪印刷活字明朝書体新春雨雪東京一三青山川教言朝日光語海機歯襷岵",
  ...gallery.records.map(r=>r.c)]);
const references={};
for(const [name,path,,digest] of inputs.fonts.slice(0,4)){
  if(!/^BIZUD(Gothic|Mincho)-(Regular|Bold)$/.test(name))throw Error("unrecognized master");
  const bytes=readFileSync(path);
  if(sha(bytes)!==digest)throw Error("master mismatch");
  const core=(await WebAssembly.instantiate(wasm,{})).instance.exports;
  impl.openFace(core,bytes,0);
  const glyphs={};
  for(const c of letters){
    const rings=impl.readFace(core,c,0);
    if(rings.length)glyphs[c]=rings.map(r=>impl.packRing(impl.takeInterval(r,0,r.curves.length)));
  }
  if(![..."木藿柗煐擋"].every(c=>glyphs[c]))throw Error("proof missing");
  console.log(name,Object.keys(glyphs).length);
  references[name]={sha:digest,glyphs};
}
writeFileSync(join(root,"press/masters.json"),JSON.stringify(references)+"\n");
