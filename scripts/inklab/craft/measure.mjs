import {readFileSync as read,writeFileSync as write} from "node:fs";
import {join} from "node:path";
import {compileFunction} from "node:vm";
import {createHash} from "node:crypto";
const [folder,first="0",step="1",stop="25"]=process.argv.slice(2);
const d=join(folder,"aisles");
const code=read(join(folder,"craft.js"),"utf8");
const api=compileFunction(code+"\nreturn {sectionMeasure,pressModule,aisleMap};",["self"])({});
const pack=JSON.parse(read(join(folder,"../press/input.json")));
const core=(await WebAssembly.instantiate(Buffer.from(pack.wasm,"base64"))).instance.exports;
const sha=data=>createHash("sha256").update(data).digest("hex");
const guide=new Map();
for(const [c,text]of Object.entries(pack.samples)){
  const lines=api.pressModule(core,text);
  guide.set(c,api.aisleMap(lines));
}
for(let f=+first;f<+stop;f+=+step){
 const file=join(d,"hand"+String(f).padStart(2,"0"));
 const doc=JSON.parse(read(file+".json")),a=read(file+".bin");
 if(doc.raster!==sha(a)||doc.split.length*doc.n*doc.n!==a.length)throw Error(file);
 const now=Date.now(),data=[],n=doc.n;
 let observed=0,valid=0;
 for(const [idx,c]of Array.from(doc.chars).entries()){
   if(!guide.has(c))continue;
   const page={pixels:a.subarray(idx*n*n,(idx+1)*n*n),n,cache:[]};
   if(page.pixels.every(v=>v===0))continue;
   for(const [tag,probe]of guide.get(c).entries()){
      const row=api.sectionMeasure(page,probe);
      if(row[0]>=.27&&row[1]<=13)valid++;
      data.push(f,c.codePointAt(0),+doc.split[idx],tag,probe.i,probe.j,...doc.card,...probe.x,...row);
      observed++;
   }
 }
 if(data.length!==54*observed)throw Error("incomplete");
 const bytes=Buffer.from(new Float32Array(data).buffer);
 write(file+".samples",bytes);
 console.log(f,doc.name,observed,valid,(Date.now()-now)*.001,sha(bytes));
}
