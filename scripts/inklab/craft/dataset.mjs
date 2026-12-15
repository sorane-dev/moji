// Run from the repository root after python -m craft.labels and -m craft.program.
// The worker sees real outlines only while constructing support and labels.
// Assembly at inference time gets stroke data and an abstract support card.
import {readFileSync as read,writeFileSync as write,mkdirSync} from "node:fs";
import {join} from "node:path";
import {createHash} from "node:crypto";
import {compileFunction} from "node:vm";

const [d,...tasks]=process.argv.slice(2);
const sha=v=>createHash("sha256").update(v).digest("hex");
const load=f=>JSON.parse(read(join(d,f)));
const save=(f,v)=>write(join(d,f),JSON.stringify(v)+"\n");
const mkdir=f=>mkdirSync(join(d,f),{recursive:true});
const plan=load("plan.json"),pack=load("../press/input.json");
const source=read(join(d,"craft.js"),"utf8");
const api=compileFunction(source+`
return {pressModule,openFace,readFace,craftNotes,craftRead,craftObserve,
  quillRow};`,["self"])({});
const wasm=read(join(d,"../type/tip_face.wasm"));
const core=(await WebAssembly.instantiate(Buffer.from(pack.wasm,"base64"),{})).instance.exports;
const all=new Set(plan.panel),context={};
const panel=length=>plan.panel.slice(0,length);
const cols={doors:46,dots:104,serifs:90,risers:145,quills:129};
const sections={doors:"doors",dots:"beads",risers:"risers",serifs:"serifs",quills:"quills"};
const frame={letters:plan.panel,guides:{},context:{}};
function notes(c){
  const text=pack.samples[c];
  return context[c]??=api.craftNotes(text?api.pressModule(core,text):[]);
}
for(const c of all){
  frame.guides[c]=plan.guides[c];
  frame.context[c]=notes(c);
}
async function face([name,path,hash]){
  const file=read(path);
  if(sha(file)!==hash)throw Error("changed face "+name);
  const view=(await WebAssembly.instantiate(wasm,{})).instance.exports;
  api.openFace(view,file,0);
  return view;
}

function closeDoors(list,boxes,sheet){
  const rows=new Map();
  if(!sheet?.style)return [];
  for(const {k,b,h,error}of list){
    if(!k)continue;
    let best=116,winner;
    const [x,y]=b.start;
    for(const t of boxes){
      if(!t.low)continue;
      const X=1000*(k===2?t.low.right:t.low.x),Y=1000*t.low.y;
      const d=Math.hypot(x-X,y-Y);
      if(d>=best||Math.abs(y-Y)>102)continue;
      best=d;winner=t;
    }
    if(!winner)continue;
    const key=k+"/"+winner.low.i;
    if(rows.has(key)&&rows.get(key).best<=best)continue;
    const row=[winner.low.i,...winner.info[k-1],...sheet.style,h[2],y-1000*winner.low.y,best,error];
    rows.set(key,{best,row});
  }
  return Array.from(rows.values(),r=>r.row);
}

const stats=a=>a.reduce((n,v)=>n+v,0);
function floats(rows,width){
  if(rows.length%width||!rows.every(Number.isFinite))throw Error("invalid record or length "+width);
  return Buffer.from(new Float32Array(rows).buffer);
}
function eachSlot(fun){return Object.fromEntries(Object.keys(cols).map(k=>[k,fun(k)]))}
async function split(scope,letters){
  const split=scope==="val"?"validation":scope;
  mkdir("entry/"+split);
  const data=eachSlot(()=>[]),book=eachSlot(()=>({})),counts=eachSlot(()=>[]);
  const plates=[];
  for(const [j,font]of plan.fonts.entries()){
    if(scope==="test"?j>=4:scope==="train"?(j<4||j>=18):j<4)continue;
    const [name,,digest]=font,view=await face(font);
    const sheet=api.craftRead(view,0,frame);
    const slots=[],before=eachSlot(k=>data[k].length);
    for(const k in book){
      const page=sheet[sections[k]];
      if(page)book[k][name]=page;
    }
    for(const c of new Set(panel(32)+letters)){
      const cp=c.codePointAt(0),support=panel(32).includes(c);
      const rings=api.readFace(view,c,0),q=notes(c);
      const t=api.craftObserve(c,rings,plan.guides[c],q);
      for(const r of t.entries){r[3]=+support;slots.push(...r)}
      if(support)continue;
      for(const r of closeDoors(t.doors,q.boxes,sheet.doors))data.doors.push(j,cp,...r);
      for(const {i,k,x,y,d,w,h,shape,error}of t.dots){
        if(k===sheet.beads?.k&&!panel(48).includes(c))
          data.dots.push(j,cp,i,k,...x,...y,d,w,h,...shape,error);
      }
      for(const {i,id,k,n,...rest}of t.quills){
        if(sheet.quills[k]?.n===n)data.quills.push(j,cp,i,id,k,n,...api.quillRow(rest));
      }
      for(const {i,id,cue,f,dx,dy,arcs,flat}of t.serifs){
        if(!flat&&sheet.serifs&&!sheet.serifs.flat)data.serifs.push(j,cp,i,id,...cue,...f,dx,dy,...arcs);
      }
      for(const {i,id,cue,f,dx,dy,arcs,style}of t.risers){
        if(!all.has(c)&&style===sheet.risers?.style)data.risers.push(j,cp,i,id,...cue,...f,dx,dy,...arcs);
      }
    }
    const buf=floats(slots,84),n=slots.length/84;
    write(join(d,"entry",split,name+".read"),buf);
    plates.push([j,name,n,n,sha(buf),digest]);
    for(const k in cols)counts[k].push([j,name,(data[k].length-before[k])/cols[k],digest]);
    console.log(split,name,n,Object.values(counts).map(q=>q.at(-1)[2]).join("/"));
  }
  save("entry/"+split+"/read.json",{plates,program:sha(source)});
  for(const k in cols){
    mkdir(k);
    const buf=floats(data[k],cols[k]);
    write(join(d,k,split+".samples"),buf);
    save(k+"/"+split+".json",{counts:counts[k],code:sha(source),sha:sha(buf),n:stats(counts[k].map(t=>t[2]))});
    save(k+"/"+split+".book.json",book[k]);
  }
}
for(const task of tasks){
  if(task==="cards"){
    const banks={};
    for(const font of plan.builtins)banks[font[0]]=api.craftRead(await face(font),0,frame);
    save("supports.json",{frame,banks,program:sha(source),plan:sha(read(join(d,"plan.json")))});
  }else if(task==="join"){
    for(const k in cols){
      const pages={};
      for(const scope of ["train","validation","test"]){
        for(const [name,page]of Object.entries(load(k+"/"+scope+".book.json"))){
          if(pages[name]&&JSON.stringify(pages[name])!==JSON.stringify(page))throw Error("support changed");
          pages[name]=page;
        }
      }
      save(k+"/book.json",pages);
    }
  }else if(["train","val","test"].includes(task))await split(task,plan.sets[task]);
  else throw Error("expected craft directory and tasks: cards train val test join");
}
