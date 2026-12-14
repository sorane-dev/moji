// The binding, model and dictionary are embedded in the HTML by demo.py.
let lab;
async function unpack(payload) {
  const data = Uint8Array.from(atob(payload), c => c.charCodeAt(0));
  const stream = new Blob([data]).stream().pipeThrough(new DecompressionStream("gzip"));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

self.onmessage = async ({ data: {id, method, args} }) => {
  try {
    if (method === "init") {
      const {wasm, optics, layout, rhythm, dictionary} = args[0];
      const [code, weights, positions, spacing, raw] = await Promise.all([wasm, optics, layout, rhythm, dictionary].map(unpack));
      await wasm_bindgen({module_or_path: code});
      lab = new wasm_bindgen.Lab(new TextDecoder().decode(raw), weights, positions, spacing);
      self.postMessage({id, result: true});
      return;
    }
    if (!["draw", "line", "surround", "sample", "font","teach","screen","fitting"].includes(method)) throw new Error("未知の操作です");
    const result = lab[method](...args);
    if (method === "font") self.postMessage({id, result}, [result.buffer]);
    else self.postMessage({id, result: JSON.parse(result)});
  } catch (e) {
    self.postMessage({id, error: e.message || String(e)});
  }
};
