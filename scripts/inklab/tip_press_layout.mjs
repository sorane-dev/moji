// Reconstruct the actual print frame from committed, immutable decisions.
// The original layer order is also used by the SVG and CFF exporters.
import {readFileSync,createReadStream,writeFileSync} from "node:fs";
import {compileFunction} from "node:vm";
import {createHash} from "node:crypto";
import {createInterface} from "node:readline";
const [root,face,page]=process.argv.slice(2);
const sha=x=>createHash("sha256").update(x).digest("hex");
const html=readFileSync(page,"utf8"),source=html.split("<script>")[1].split("const $=id=>document.getElementById(id);")[0];
const input=html.split('<script id="tip-data" type="application/json">')[1].split("</script>")[0];
const {contours,strokePaths,printPlacement}=compileFunction(source+"\nreturn {contours,strokePaths,printPlacement};",["document"])({
  querySelector:()=>({textContent:input})
});
const base=root+"/"+face;
const ink=JSON.parse(readFileSync(base+".ink.json"));
const drafts=JSON.parse(readFileSync(base+".json"));
const scan=path=>createInterface({input:createReadStream(base+path),crlfDelay:Infinity});
const ends=scan(".ink.jsonl")[Symbol.asyncIterator]();
const old=createHash("sha256"),pen=createHash("sha256");
const decisions=[];
let moved=0,fit=0,issues=0;
for await(const line of scan(".jsonl")){
  const other=(await ends.next()).value;
  old.update(line+"\n");pen.update(other+"\n");
  const [c,raw]=JSON.parse(line),[d,marks]=JSON.parse(other);
  if(c!==d||marks.length!==raw[1].length)throw Error("letter");
  const parts=contours(raw);
  const cuts=marks.map(([layer,k,alt],slot)=>{
    if(raw[1][slot][0]!==layer||raw[1][slot][1]!==k)throw Error("slot");
    parts[layer].slot=slot;return {alt,ok:!!alt};
  });
  const strokes=parts.map(p=>p.stroke);
  const figure=on=>printPlacement(strokePaths({parts,cuts},()=>on),strokes);
  const final=figure(true);
  decisions.push([c,figure(false),final]);
  if(final[0]<1)fit++;else if(final[1]||final[2])moved++;
  if(final[3])issues++;
}
if(!(await ends.next()).done||drafts.sha!==old.digest("hex")||ink.sha!==pen.digest("hex")||
    drafts.sha!==ink.parent||ink.n!==decisions.length)throw Error("input");
writeFileSync(base+".frame.json",JSON.stringify({hand:face,pen:ink.sha,page:sha(html),moved,fit,issues,decisions})+"\n");
console.log(face,decisions.length,moved,fit,issues);
