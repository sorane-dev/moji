// Measure the exact pen in the released page. Alternate packets can be
// used for parity checks before including them in an offline edition.
import {createReadStream,readFileSync,writeFileSync,openSync,writeSync,closeSync,renameSync} from "node:fs";
import {compileFunction} from "node:vm";
import {createInterface} from "node:readline";
import {createHash} from "node:crypto";

const [folder,face,page,packet="-",check="",mode="fit"]=process.argv.slice(2);
const hash=d=>createHash("sha256").update(d).digest("hex");
const html=readFileSync(page,"utf8");
const input=html.split('<script id="tip-data" type="application/json">')[1].split("</script>")[0];
const code=html.split("<script>")[1].split("const $=id=>document.getElementById(id);")[0];
const setup=`
let pen;
return async function(){
  pen=await TipPen.create(tipsData);
  const {nib}=await twoLetters(),practice=await ensurePractice();
  return {hand:id=>pen.hands.get(id)||nib.hands.get(id),practice,designSlots,keepContacts,
    tipsData,edgePractice,tipPacket,queryFor};
}`;
const {hand,practice,designSlots,keepContacts,tipsData,edgePractice,tipPacket,queryFor}=
  await compileFunction(code+setup,["document"])({querySelector:()=>({textContent:input})})();
const h=hand(face);
const base=folder+"/"+face;
const meta=JSON.parse(readFileSync(base+".json","utf8"));
const script=meta.craft?tipsData.craft?.parser:tipsData.pressure.parser;
if(meta.craft&&meta.craft!==tipsData.craft?.sha)throw Error("craft model mismatch");
if(!h||meta.input!==tipsData.pressure.sha||meta.script!==script||
    meta.failures.length||meta.face!==face)throw Error("unrecognized stock");
const threshold=h.joins.every((x,k)=>k%4!==3||x===0)?1.01:.57;
const scan=()=>createInterface({input:createReadStream(base+".jsonl"),crlfDelay:Infinity});
const order=Array.from(tipsData.practice.letters),refs=new Map();
for await(const line of scan()){
  const [c,row]=JSON.parse(line);
  if(order.includes(c))refs.set(c,row);
  if(refs.size===order.length)break;
}
if(refs.size!==32)throw Error("missing practice letters");
const raw=packet!=="-"?JSON.parse(readFileSync(packet,"utf8")):await tipPacket(tipsData.edge);
const edge=packet!=="-"?hash(readFileSync(packet)):tipsData.edge.sha;
const now=performance.now();
const controls=order.map(c=>[c,refs.get(c)]);
const adj=edgePractice(raw,practice,h,controls,{adapt:mode==="fit"});
const time=performance.now()-now;
const {count,usable,offset}=adj.sheet;
console.log(face,count,usable,"sheet ms",time.toFixed(1));
if(check){
  const parent=practice.atWidth(h,controls.slice(0,16));
  const output=[];
  let rowId=0;
  for await(const line of scan()){
    const [c,row]=JSON.parse(line);
    if(order.includes(c)||++rowId<6400)continue;
    const q=row[1].map(mark=>queryFor(mark,0));
    const a=parent.infer(h,q),b=adj.infer(h,q);
    const polished=adj.polish(h,q,b,threshold);
    for(let i=0;i<q.length;i++){
      const [layer,k]=row[1][i];
      output.push([c,row[0][layer][0],k,Array.from(a[i].code),Array.from(b[i].code),
        polished[i].ordered?polished[i].path:null]);
    }
    if(output.length>=512)break;
  }
  writeFileSync(check,JSON.stringify({hand:h.id,output,count,usable,offset:offset?.map(v=>Array.from(v)),
    programs:adj.sheet.programs?.map(r=>r&&[r.n,r.signs,r.span,r.mu])})+"\n");
}else{
  const out=openSync(base+".ink.tmp","w"),prior=createHash("sha256"),finished=createHash("sha256");
  let n=0,total=0;
  for await(const line of scan()){
    const [c,row,stats]=JSON.parse(line);
    if(meta.craft){
      if(!stats.variants)throw Error("missing variants");
      row.variants=stats.variants;
    }
    prior.update(line+"\n");
    const plan=designSlots(adj,h,row,[],threshold);
    keepContacts(plan,adj,h,row,{threshold});
    const ends=plan.cuts.map(t=>[t.layer,t.kind,t.ok?t.alt:null,t.reason||(t.ok?"draw":"guard")]);
    const record=JSON.stringify([c,ends])+"\n";
    if(writeSync(out,record)!==Buffer.byteLength(record))throw Error("incomplete write");
    finished.update(record);n++;total+=ends.length;
    if(n%1000===0)console.log(face,n,total,Math.round((performance.now()-now)/1000));
  }
  closeSync(out);
  if(n!==meta.n||total!==meta.count||meta.sha!==prior.digest("hex"))throw Error("stock checksum");
  renameSync(base+".ink.tmp",base+".ink.jsonl");
  const sha=finished.digest("hex");
  const info={parent:meta.sha,hand:h.id,page:hash(html),n,total,sha,pen:tipsData.practice.sha,
    edge,mode,count,usable};
  writeFileSync(base+".ink.json",JSON.stringify(info)+"\n");
  console.log(face,n,total,sha);
}
