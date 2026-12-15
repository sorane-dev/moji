// Explore a combination of two already trained models.
// Strictly read-only with respect to the standalone publication.
import {compileFunction} from "node:vm";
import {readFileSync, writeFileSync} from "node:fs";
import {createHash} from "node:crypto";
import {basename} from "node:path";
const [source,page="presets/ink-lab/nibs.html",paper,destination]=process.argv.slice(2);
const name=basename(source,".json"),text=readFileSync(page,"utf8");
const field=text.split('<script id="tip-data" type="application/json">')[1].split("</script>")[0];
const code=text.split("<script>")[1].split('const $=id=>document.getElementById(id);')[0];
const setup=`
let pen;
return async()=>{
  pen=await TipPen.create(tipsData);
  const {nib}=await twoLetters();
  return {data:tipsData,hand:key=>(pen.hands.get(key)||nib.hands.get(key)),
   unpress,practice:await ensurePractice(),tipPacket,readPractice,practiceDeck,designSlots,keepContacts,strokePaths};
};
`;
const ui=await compileFunction(code+setup,["document"])({querySelector:()=>({textContent:field})})();
const {practice,data}=ui,h=ui.hand(name);
if(!h)throw Error(name);
const worker=await ui.unpress(data.reader.script);
if(createHash("sha256").update(Buffer.from(worker)).digest("hex")!==data.reader.parser)throw Error("reader");
const api=compileFunction(new TextDecoder().decode(worker)+"\nreturn {readSavedLoops,describeOutline,readSelector};",["self"])({});
const model={cut:data.finder.cut,score:api.readSelector(await ui.unpress(data.finder.data),data.finder.layers)};
const threshold=h.joins.every((v,i)=>i%4!==3||v===0)?1.01:.57;
let current=null,configure=()=>{};
const job=JSON.parse(readFileSync(source,"utf8"));
if(paper){
  const results=JSON.parse(readFileSync(paper,"utf8"));
  const book=await ui.tipPacket(data.practice);
  const samples=await ui.readPractice(book.samples[name]),fade=new Float32Array(await ui.unpress(book.taper));
  const rehearse=key=>{
    const blank=Array.from(book.letters).flatMap((c,letter)=>results[c]["stock-"+key][1].map(
      ([,kind,f,ink])=>({letter,kind,f,ink})
    ));
    const {panel}=practice.coach(h),fits=ui.practiceDeck(Object.getPrototypeOf(practice),h,panel,samples,blank,fade);
    console.log(key,JSON.stringify(fits.map(f=>f?.count)),fits[0]&&Array.from(fits[0].cost,c=>c.toFixed(2)));
    return {panel,fits};
  };
  const coaches={};
  for(const key of ["base","guard","shift","fixed"])coaches[key]=rehearse(key);
  const earlier=practice.coach;
  practice.coach=(hand,native)=>current||earlier(hand,native);
  for(const entry of Object.values(job)){
    const proposed=entry["stock-guard"];
    for(const mode of ["fixed","shift","project","preserve"])delete entry["stock-"+mode];
    for(const mode of ["fixed","shift","guard"])entry["stock-with-"+mode]=proposed;
  }
  configure=key=>{current=coaches[key.slice(11)]};
}
const result={};
let n=0,drawn=0,blocked=0;
for(const [c,options] of Object.entries(job)){
  const row={};
  for(const [key,paths] of Object.entries(options)){
    if(key==="reference")continue;
    configure(key);
    const raw=key.startsWith("stock-")?paths:api.describeOutline(api.readSavedLoops(paths),model);
    const plan=ui.designSlots(practice,h,raw,[],threshold);
    ui.keepContacts(plan,practice,h,raw,{threshold});
    const loops=ui.strokePaths(plan,()=>true);
    if(!loops.every(p=>p.every(Number.isFinite)&&p[0]===p.at(-2)&&p[1]===p.at(-1)))throw Error(c);
    const cuts=plan.cuts.map(t=>[t.layer,t.kind,t.f,t.ok?t.alt:null,t.reason||"center",t.end,t.stroke]);
    row[key]={loops,cuts};
    n++;drawn+=cuts.filter(t=>t[3]).length;blocked+=cuts.filter(t=>!t[3]).length;
  }
  result[c]=row;
}
writeFileSync(destination||source.replace(/\.json$/,"-ends.json"),JSON.stringify(result));
console.log(name,n,drawn,blocked);
