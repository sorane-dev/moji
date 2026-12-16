/* Same renderer in the browser and in the native/wasm comparison. */
function skeleton(bank, key) {
  const own = (object, name) => Object.hasOwn(object, name)
  const ai = own(bank.catalog, key)
  const index = ai ? bank.catalog : bank.kanji
  if (!own(index, key)) return null
  const source = ai ? bank.frozen : bank.forms
  const seen = new Set()
  const output = []
  function visit(id) {
    if (seen.has(id)) return
    seen.add(id)
    if (!own(source, id)) throw new Error("原稿の参照先を取得できません。")
    const [raw, refs] = source[id]
    output.push(id + " | | " + raw)
    for (const name of refs) visit(name)
  }
  visit(index[key])
  return output.join("\n")
}

function makePen(module) {
  let api = new WebAssembly.Instance(module, {}).exports
  const encoder = new TextEncoder()
  const decoder = new TextDecoder()
  return function shape(raw, weight = "R") {
    const data = encoder.encode(weight + raw)
    if (data.length > 131072) throw new Error("原稿は128 KB未満にしてください。")
    try {
      const input = api.reserve(data.length)
      new Uint8Array(api.memory.buffer, input, data.length).set(data)
      const output = api.render()
      const result = JSON.parse(decoder.decode(new Uint8Array(api.memory.buffer, output, api.count())))
      if (result.error) throw new Error(result.error)
      return result
    } catch (err) {
      if (!(err instanceof WebAssembly.RuntimeError)) throw err
      api = new WebAssembly.Instance(module, {}).exports
      throw new Error("この原稿を描画できません。座標と部品を確認してください。")
    }
  }
}
