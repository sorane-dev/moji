// Re-open the licensed BIZ UD originals only after the browser has
// committed its decisions. Read out the designated cut on its full ring.
import {createHash} from "node:crypto";
import {readFileSync,writeFileSync} from "node:fs";
import {compileFunction} from "node:vm";
import {join,dirname} from "node:path";
import {inflateSync} from "node:zlib";

const [page,root,file]=process.argv.slice(2);
const get=path=>JSON.parse(readFileSync(path,"utf8"));
const cards=get(file),inputs=get(join(root,"inputs.json"));
const hash=b=>createHash("sha256").update(b).digest("hex");
const data=JSON.parse(readFileSync(page,"utf8").split('<script id="tip-data" type="application/json">')[1].split("</script>")[0]);
if(cards.profiles[0]!==data.transfer.sha||cards.profiles[1]!==data.practice.sha)throw Error("pen version");
const unpack=b=>inflateSync(Buffer.from(b,"base64"));
const wasm=unpack(data.reader.wasm),worker=unpack(data.reader.script),weight=unpack(data.finder.data);
if(hash(wasm)!==data.reader.engine||hash(worker)!==data.reader.parser||hash(weight)!==data.finder.sha)throw Error("reader version");
const impl=compileFunction(worker.toString("utf8")+"\nreturn {openFace,readFace,describeOutline,packRing,readSelector};",["self"])({});
const model={cut:data.finder.cut,score:impl.readSelector(Uint8Array.from(weight).buffer,data.finder.layers)};
for(const [name,path,,sha] of inputs.fonts.slice(0,4)){
  if(!/^BIZUD(Gothic|Mincho)-(Regular|Bold)$/.test(name))throw Error("unexpected typeface");
  const face=(await WebAssembly.instantiate(wasm,{})).instance.exports;
  const source=readFileSync(path);
  if(hash(source)!==sha)throw Error("typeface changed");
  impl.openFace(face,source,0);
  for(const row of cards.records.filter(r=>r.face===name)){
    const raw=impl.describeOutline(impl.readFace(face,row.c,0),model);
    const selected=raw[1].filter(([j,k,f])=>j===row.part&&k===row.role&&f.every((v,i)=>Math.abs(v-row.cut[i])<.0002));
    if(selected.length!==1)throw Error("ambiguous target "+name+row.c);
    const mark=selected[0];
    row.master=raw[0].map(({full},j)=>j===row.part?[j,impl.packRing(mark[4]),impl.packRing(mark[5])]:[j,impl.packRing(full)]);
    delete row.cut;
  }
}
if(cards.records.length!==48||!cards.records.every(r=>r.master?.length>0))throw Error("missing page");
writeFileSync(join(dirname(file),"gallery.json"),JSON.stringify(cards)+"\n");
