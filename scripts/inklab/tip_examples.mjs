// Build small OFL print originals for readers without a local typeface.
import {readFileSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {compileFunction} from "node:vm";
const root=process.argv[2]||"work/inklab/nibs";
const {fonts}=JSON.parse(readFileSync(join(root,"spots/inputs.json"),"utf8"));
const src=["tip_input","tip_hands","tip_spots","tip_sheet"].map(p=>readFileSync(new URL("web/"+p+".js",import.meta.url),"utf8")).join("\n");
const run=compileFunction(src+"\nreturn {openFace,readFace,takeInterval,readSavedLoops};",["self"])({});
const wasm=readFileSync(join(root,"type/tip_face.wasm"));
const examples=[];
const labels=[["NotoSerifCJK-Regular","Noto 明朝"],["NotoSansCJK-Regular","Noto ゴシック"]];
for(const [key,label] of labels){
  const pen=(await WebAssembly.instantiate(wasm,{})).instance.exports;
  run.openFace(pen,readFileSync(fonts.find(r=>r[0]===key)[1]),0);
  const rows=[];
  for(const c of "木小三永水森寺泉風春"){
    const rings=run.readFace(pen,c,0);
    const data=rings.map(r=>run.takeInterval(r,0,r.curves.length));
    const loops=run.readSavedLoops(data);
    if(!loops.length||JSON.stringify(loops)!==JSON.stringify(rings))throw Error("nonreversible contour "+c);
    rows.push([c,data]);
  }
  examples.push({label,key,rows});
}
const s=JSON.stringify(examples);
writeFileSync(join(root,"type/examples.json"),s);
console.log(labels,s.length);
