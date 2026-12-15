"use strict";
// Input is supplied by the editor. Neither branch fetches data or
// references the file system. Each job gets a new short-lived worker.
self.onmessage=async e=>{
  const {module,net,card,files,brush,file,index,skip=[]}=e.data;
  try{
    const core=(await WebAssembly.instantiate(module,{})).instance.exports;
    if(file){
      openFace(core,file,index);
      postMessage({sheet:craftRead(core,index,card,new Set(skip))});
      return;
    }
    const model=pressNet(net),output=[];
    for(const [c,text,raw] of files)output.push([c,craftDraft(core,model,card,text,raw,brush)]);
    postMessage({output});
  }catch(error){
    postMessage({error:error instanceof WebAssembly.RuntimeError?
      "手本と原稿を確認してください。":String(error.message||error)});
  }
};
