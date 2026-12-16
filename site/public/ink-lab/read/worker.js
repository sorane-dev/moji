"use strict";
// No image is ever sent to an endpoint. Static assets are read once,
// from the worker's own directory, before accepting any input.
let engine;
const encode = new TextEncoder(), decode = new TextDecoder("utf-8", {fatal:true});
function from64(s) {
  if (typeof Uint8Array.fromBase64 === "function") return Uint8Array.fromBase64(s);
  const str = atob(s), out = new Uint8Array(str.length);
  for (let i = 0; i < out.length; i++) out[i] = str.charCodeAt(i);
  return out;
}

async function asset(file, inline, digest, size) {
  let bytes;
  if (inline) {
    bytes = from64(inline);
  } else {
    const res = await fetch(file,{credentials:"omit",redirect:"error",referrerPolicy:"no-referrer"});
    if (!res.ok) throw Error("推定用ファイルを読み込めません。");
    bytes = new Uint8Array(await res.arrayBuffer());
  }
  if (bytes.length !== size || !self.crypto?.subtle) throw Error("ファイルを確認できません。HTTPSか保存版をお使いください。");
  const actual = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  if (Array.from(actual, x=>x.toString(16).padStart(2,"0")).join("") !== digest)
    throw Error("辞書か描画エンジンの版が違います。再読み込みしてください。");
  return bytes;
}
function call(op, bytes, layout=0, skip=0) {
  const addr = engine.prepare(bytes.length);
  if (!addr) throw Error("入力を小さくしてください。");
  new Uint8Array(engine.memory.buffer, addr, bytes.length).set(bytes);
  const length = engine.run(op, layout, skip);
  const result = JSON.parse(decode.decode(new Uint8Array(engine.memory.buffer, engine.output(),length)));
  if (result.error) throw Error(result.error);
  return result;
}
async function init({spec,local}) {
  if (engine) throw Error("辞書は読み込み済みです。");
  if (!self.DecompressionStream) throw Error("圧縮辞書に対応する新しいブラウザで開いてください。");
  const [binary, pack] = await Promise.all(["wasm","pack"].map(key => {
    const c = spec[key];
    return asset(c.file,local?.[key],c.hash,c.size);
  }));
  const module = await WebAssembly.compile(binary);
  if (WebAssembly.Module.imports(module).length) throw Error("外部関数を必要とする版です。");
  engine = new WebAssembly.Instance(module,{}).exports;
  // Use memory chunks directly. A blob stream in a file: worker can fail
  // with an I/O error when reading a large local dictionary in WebKit.
  let cursor = 0;
  const stream = new ReadableStream({
    pull(controller) {
      const end = Math.min(pack.length, cursor + 65536);
      if (cursor < end) controller.enqueue(pack.subarray(cursor, end));
      cursor = end;
      if (end === pack.length) controller.close();
    }
  }).pipeThrough(new DecompressionStream("gzip"));
  const data = new Uint8Array(await new Response(stream).arrayBuffer());
  if (data.length !== spec.bytes) throw Error("部品データを復元できません。");
  const result = call(0,data);
  if (result.components !== spec.count || (result.extras||0) !== (spec.extras||0)) throw Error("部品数が一致しません。");
  return result;
}
self.onmessage = async event => {
  const {id,op,data} = event.data;
  try {
    let result;
    if (op === 0) result = await init(data);
    else if (!engine) throw Error("辞書の準備ができていません。");
    else if (op === 1 || op === 6 || op === 11 || op === 12) result = call(op,data.pixels,data.layout,data.exclude);
    else if (op === 4) {
      const bytes=new Uint8Array(4);
      new DataView(bytes.buffer).setUint32(0,data.scalar,true);
      result=call(op,bytes,data.slot);
    }
    else if (op === 10 || op === 13) result=call(op,new Uint8Array());
    else if (op === 5) result = call(op,data.pixels);
    else if ([2,3,7,8,9].includes(op)) result = call(op,encode.encode(JSON.stringify(data)));
    else throw Error("操作を確認してください。");
    self.postMessage({id,result});
  } catch(err) {
    const error = err instanceof WebAssembly.RuntimeError ? "処理が中断しました。再読み込みして別の字を試してください。" : err.message;
    self.postMessage({id,error});
  }
};
