// Replay the actual packaged finder, generator, guards and CFF writer.
// No outlines are kept in the public measurement file.
import {createHash} from "node:crypto";
import {mkdirSync,readFileSync,writeFileSync,openSync,closeSync,writeSync} from "node:fs";
import {compileFunction} from "node:vm";
import {join} from "node:path";
const [page="presets/ink-lab/nibs.html",base="work/inklab/nibs",first=0,stride=1,cap=633]=process.argv.slice(2);
const root=join(base,"print-check");
mkdirSync(root,{recursive:true});
const plan=JSON.parse(readFileSync(join(base,"spots/inputs.json"),"utf8"));
const guide=JSON.parse(readFileSync(join(base,"hints.json"),"utf8")).hints;
const sha=u=>createHash("sha256").update(u).digest("hex");
const text=readFileSync(page,"utf8");
const field=text.split('<script id="tip-data" type="application/json">')[1].split("</script>")[0];
const code=text.split("<script>")[1].split('const $=id=>document.getElementById(id);')[0];
const ui=compileFunction(code+"\nreturn {tipsData,unpress,TipPen,designSlots,keepContacts,strokePaths,fontRow,formFont};",["document"])({querySelector:()=>({textContent:field})});
const data=ui.tipsData,pen=await ui.TipPen.create(data);
const file=await ui.unpress(data.reader.wasm),worker=await ui.unpress(data.reader.script);
if(sha(Buffer.from(file))!==data.reader.engine||sha(Buffer.from(worker))!==data.reader.parser)throw Error("worker bytes");
const proc=compileFunction(new TextDecoder().decode(worker)+"\nreturn {openFace,readFace,describeOutline,readSavedLoops,readSelector,findSamples};",["self"])({});
const selector=proc.readSelector(await ui.unpress(data.finder.data),data.finder.layers);
const held=plan.fonts.filter(([name])=>/^(HinaMincho|SawarabiMincho|BIZUD)/.test(name));
if(held.length!==6)throw Error(held);
const letters=Object.keys(plan.letters).filter(c=>plan.letters[c]===2).slice(0,+cap);
function assert(b,msg){if(!b)throw Error(msg)}
const header=sha(code);
const ident=t=>JSON.stringify([t.layer,t.kind,t.f]);
const tag=m=>JSON.stringify(m.slice(0,3));
for(let j=+first;j<held.length;j+=+stride){
  const [name,input]=held[j];
  const style=name.includes("Gothic")?"ZenMaruGothic-Regular":"KaiseiOpti-Regular";
  const h=pen.hands.get(style);
  const threshold=h.joins.every((v,i)=>i%4!==3||v===0)?1.01:.57;
  const face=(await WebAssembly.instantiate(file,{})).instance.exports;
  proc.openFace(face,readFileSync(input),0);
  const fd=openSync(join(root,name+".jsonl"),"w");
  let pack=[],stats=[0,0,0,0,0],batch=0;
  const tick=performance.now();
  function flush(){
    if(!pack.length)return;
    for(const version of ["original","auto","locked"]){
      const proof={dynamic:true,info:{values:pack.map(t=>t.c),style:h.sans?"gothic":"mincho",credit:data.credit,private:true},template:data.template};
      const rows=pack.map(t=>ui.fontRow(t.c,t[version]));
      const {bytes}=ui.formFont(proof,rows);
      writeFileSync(join(root,name+"-"+batch+"-"+version+".otf"),bytes);
    }
    batch++;pack=[];
  }
  const probabilities=[];
  const model={cut:data.finder.cut,score(x){const p=selector(x);probabilities.push(p);return p}};
  for(const c of letters){
    const rings=proc.readFace(face,c,0);
    if(!rings.length)continue;
    const raw=proc.describeOutline(rings,model);
    const original=raw[0].map(v=>v.full);
    const second=proc.readSavedLoops(original);
    assert(JSON.stringify(rings)===JSON.stringify(second),"saved outline changed "+c+" "+name);
    const design=ui.designSlots(pen,h,raw,[],threshold);
    const auto=ui.strokePaths(design,()=>true);
    const base=design.cuts.map(t=>t.ok);
    ui.keepContacts(design,pen,h,raw,{threshold});
    const locked=ui.strokePaths(design,()=>true);
    const no=ui.strokePaths(design,()=>false);
    assert(original.every((p,i)=>p===no[i]),"restore failed");
    const marks=raw[1];
    assert(new Set(marks.map(tag)).size===marks.length,"identity "+name+c);
    // Bring the weak reference back only after drawing is complete.
    const labels=proc.findSamples(rings,guide[c]?.[1]||[]);
    const truth=new Set(labels.map(ident));
    const edits=design.cuts.map((t,i)=>[t.layer,t.kind,+truth.has(tag(marks[i])),+base[i],+t.ok,t.reason||"center"]);
    for(const row of [auto,locked]){
      assert(row.every(p=>p.every(Number.isFinite)&&p[0]===p.at(-2)&&p[1]===p.at(-1)),"invalid outline");
    }
    const record={c,batch,edits,tested:raw.scanned,truth:labels.map(t=>t.kind),original,auto,locked};
    writeSync(fd,JSON.stringify(record)+"\n");
    stats[0]++;stats[1]+=raw.scanned;stats[2]+=edits.length;stats[3]+=edits.filter(t=>t[2]).length;
    stats[4]+=edits.filter(t=>t[4]).length;
    pack.push(record);if(pack.length===96)flush();
  }
  flush();closeSync(fd);
  writeFileSync(join(root,name+".scores"),new Float32Array(probabilities));
  const r={name,style,header,model:data.finder.sha,reader:data.reader.parser,stats};
  writeFileSync(join(root,name+".json"),JSON.stringify(r)+"\n");
  console.log(name,style,stats,Math.round((performance.now()-tick)/1000)+"s");
}
