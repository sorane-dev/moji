// Take the worker-produced layers through the actual practice pen.
// Neither side consults the evaluated letter in the reference typeface.
import {readFileSync, openSync, closeSync, createReadStream, writeFileSync, writeSync, renameSync} from "node:fs";
import {compileFunction} from "node:vm";
import {createHash} from "node:crypto";
import {createInterface} from "node:readline";
const [folder,face,page]=process.argv.slice(2);
const sha=x=>createHash("sha256").update(x).digest("hex");
const html=readFileSync(page,"utf8"),input=html.split('<script id="tip-data" type="application/json">')[1].split("</script>")[0];
const code=html.split("<script>")[1].split("const $=id=>document.getElementById(id);")[0];
const setup=`
let pen;
return async function(){
  pen=await TipPen.create(tipsData);
  const {nib}=await twoLetters(),practice=await ensurePractice();
  return {hand:id=>pen.hands.get(id)||nib.hands.get(id),practice,designSlots,keepContacts,tipsData};
}`;
const {hand,practice,designSlots,keepContacts,tipsData}=await compileFunction(code+setup,["document"])({
  querySelector:()=>({textContent:input})
})();
const h=hand(face),threshold=h.joins.every((x,k)=>k%4!==3||x===0)?1.01:.57;
const path=folder+"/"+face;
const meta=JSON.parse(readFileSync(path+".json"));
if(meta.input!==tipsData.pressure.sha||meta.script!==tipsData.pressure.parser||
    meta.failures.length||meta.face!==face||!h)throw Error("draft mismatch");
const scan=()=>createInterface({input:createReadStream(path+".jsonl"),crlfDelay:Infinity});
const refs=new Map(),order=Array.from(tipsData.practice.letters.slice(0,16));
for await(const line of scan()){
  const [c,row]=JSON.parse(line);
  if(order.includes(c))refs.set(c,row);
  if(refs.size===order.length)break;
}
if(refs.size!==16)throw Error("calibration");
const adj=practice.atWidth(h,order.map(c=>[c,refs.get(c)]));
const start=performance.now(),stream=openSync(path+".ink.tmp","w");
const parent=createHash("sha256"),out=createHash("sha256");
let n=0,total=0;
for await(const line of scan()){
  parent.update(line+"\n");
  const [c,row]=JSON.parse(line);
  const plan=designSlots(adj,h,row,[],threshold);
  keepContacts(plan,adj,h,row,{threshold});
  const ends=plan.cuts.map(t=>[t.layer,t.kind,t.ok?t.alt:null,t.reason||(t.ok?"draw":"guard")]);
  total+=ends.length;n++;
  const body=JSON.stringify([c,ends])+"\n";
  if(writeSync(stream,body)!==Buffer.byteLength(body))throw Error("incomplete write");
  out.update(body);
  if(n%1000===0)console.log(face,n,total,Math.round((performance.now()-start)/1000));
}
closeSync(stream);
if(total!==meta.count||n!==meta.n||meta.sha!==parent.digest("hex"))throw Error("basis");
renameSync(path+".ink.tmp",path+".ink.jsonl");
const info={parent:meta.sha,hand:h.id,page:sha(html),n,total,sha:out.digest("hex"),pen:tipsData.practice.sha};
writeFileSync(path+".ink.json",JSON.stringify(info)+"\n");
console.log(face,n,total,info.sha);
