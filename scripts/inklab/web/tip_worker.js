"use strict";
// This worker has no network or DOM dependencies. Its only input is
// the in-memory wasm module and the text the user chose to load.
const axes=[[1,0],[-.8,.6],[.8,.6],[0,1]];
const clamp=(x,lo,hi)=>Math.max(lo,Math.min(hi,x));
function paintInput(pen,text){
  const input=new TextEncoder().encode(text);
  if(input.byteLength>131072)throw Error("一字の記述は128 KiBまでです。");
  const start=pen.reserve(input.byteLength);
  new Uint8Array(pen.memory.buffer,start,input.byteLength).set(input);
  const result=pen.render(),size=pen.count();
  if(!size||size>4*1024*1024)throw Error("展開後の輪郭が複雑すぎます。");
  const packet=JSON.parse(new TextDecoder().decode(new Uint8Array(pen.memory.buffer,result,size)));
  if(packet.error)throw Error(packet.error);
  return {id:packet.id,sources:packet.sources,count:packet.strokes.length,
    row:[readStrokes(packet.strokes,false),readStrokes(packet.strokes,true)]};
}
self.onmessage=async event=>{
  try{
    const {wasm,files}=event.data;
    const pen=(await WebAssembly.instantiate(wasm,{})).instance.exports;
    const rows=[];
    for(const [c,text] of files){
      rows.push([c,{text,...paintInput(pen,text)}]);
    }
    postMessage({rows});
  }catch(e){
    postMessage({error:e instanceof WebAssembly.RuntimeError?"骨格を展開できません。記法と座標を確認してください。":String(e.message||e)});
  }
};
