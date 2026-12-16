// Exercise the distributable module, the entire skeleton book, inputs
// typed directly and parser failures, without a web server or a GPU.
import fs from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"
import { createHash } from "node:crypto"
import { createInterface } from "node:readline"
import assert from "node:assert/strict"

const here = path.dirname(fileURLToPath(import.meta.url))
const src = fs.readFileSync(path.join(here, "web/pen.js"), "utf-8")
const { makePen, skeleton } = await import("data:text/javascript;base64," +
  Buffer.from(src + "\nexport {makePen, skeleton}").toString("base64"))
const [root, proof, comparison] = process.argv.slice(2)
const book = fs.readFileSync(path.join(root, "bank.json"))
const bin = fs.readFileSync(path.join(proof, "terminal.wasm"))
const sha = input => createHash("sha256").update(input).digest("hex")
const bank = JSON.parse(book)
const mod = new WebAssembly.Module(bin)
const draw = makePen(mod)
assert.equal(WebAssembly.Module.imports(mod).length, 0)
const count = (b, name) => { b[name] = (b[name] || 0) + 1 }

if (comparison) {
  const rows = {}
  let total = 0
  const different = []
  const delta = (a,b,key) => {
    const stats = rows[key]
    if (a===b) return
    stats.outline++
    if (a.replace(/[0-9., -]/g,"")!==b.replace(/[0-9., -]/g,"")) {
      stats.structure++
      return
    }
    const nums = path => (path.match(/-?[0-9]+(?:\.[0-9]+)?/g)||[]).map(Number)
    const u=nums(a),v=nums(b)
    if (u.length!==v.length) {
      stats.structure++
      return
    }
    for(let i=0;i<u.length;i++) {
      stats.max=Math.max(stats.max,Math.abs(u[i]-v[i]))
      if(u[i]!==v[i])stats.coordinates++
    }
  }
  function bucket(key) {
    return rows[key] ||= {compared:0,decision:0,retries:0,outline:0,structure:0,coordinates:0,max:0}
  }
  for await (const row of createInterface({input:fs.createReadStream(comparison)})) {
    const [ch, list] = JSON.parse(row)
    const data = skeleton(bank, ch)
    for (const [w, baseline, cuts] of list) {
      const q = draw(data, "LRM"[w+1])
      assert.equal(q.faces.source.paths.length, baseline.length)
      const original="LRM"[w+1]+"/source"
      for (let j=0;j<baseline.length;j++) {
        bucket(original).compared++
        delta(q.faces.source.paths[j],baseline[j],original)
      }
      const faces = ["bookFixed","book","wideFixed","wide"]
      for (const [i,k,x,designs] of cuts) {
        for (const [h, [tries, geometry, decision]] of designs.entries()) {
          const key = "LRM"[w+1] + "/" + faces[h]
          const face = q.faces[faces[h]]
          const mark = face.marks.find(m => m.index === i)
          const stats = bucket(key)
          stats.compared++
          const ok = mark.kind === k && mark.decision === decision
          if (!ok) stats.decision++
          if (mark.retries !== tries) stats.retries++
          if (face.paths[i] !== (geometry || baseline[i])) {
            delta(face.paths[i],geometry || baseline[i],key)
            if(different.length<15) different.push([ch,key,i,mark.decision,decision])
          }
        }
      }
    }
    if (++total % 500 === 0) console.log(total)
  }
  console.log(rows, different.slice(0,3))
  const stem = path.basename(comparison, ".jsonl")
  fs.writeFileSync(path.join(proof, stem+"-compare.json"),
    JSON.stringify({hash:sha(bin),bank:sha(book),total,rows,different},null,2)+"\n")
} else {
  for (const bad of ["","1:0:0:20:30:NaN:10","99:0:0:0:0:200:200:absent","a | | 99:0:0:0:0:200:200:a",
     "a | | 1:0:0:20:60:165:60\na | | 1:0:0:20:60:165:60","0".repeat(131072)]) {
    assert.throws(()=>draw(bad))
  }
  const hand = "1:0:0:18:35:160:35\n1:0:4:90:45:90:172"
  assert.equal(draw(hand).guides.length,2)
  assert.equal(draw(hand,"L").faces.wide,undefined)
  const reports={}
  for (const key of ["kanji","catalog"]) {
    const result = {seen:0,strokes:0,faces:{},errors:[],characters:[]}
    for (const ch of Object.keys(bank[key])) {
      if (++result.seen % 1000 === 0) console.log(key,result.seen, result.errors.length)
      const raw = skeleton(bank,ch)
      try {
        const q = draw(raw)
        result.strokes += q.guides.length
        assert.equal(q.name, bank[key][ch])
        const faceLog = {}
        for (const [name,v] of Object.entries(q.faces)) {
          assert.equal(v.paths.length,q.guides.length)
          assert.ok(v.paths.every(d=>typeof d==="string" && !/(?:NaN|Inf)/i.test(d)))
          if (!v.marks) continue
          const a=result.faces[name] ||= {changed:0,unchanged:0,kinds:[{},{},{},{}],retries:0}
          const ids = new Set()
          let edited = 0
          for (const m of v.marks) {
            assert(!ids.has(m.index))
            ids.add(m.index)
            count(a.kinds[m.kind],m.decision)
            if(m.decision==="Changed") {
              edited++
              if(m.retries)a.retries++
            }else assert.equal(v.paths[m.index],q.faces.source.paths[m.index])
          }
          v.paths.forEach((d,i)=>{if(!ids.has(i)) assert.equal(d,q.faces.source.paths[i])})
          a[edited?"changed":"unchanged"]++
          faceLog[name]=edited
        }
        if(!faceLog.book)result.characters.push(ch)
      } catch (err) {
        if(result.errors.length<10)console.error(ch,err.message.slice(0,138))
        result.errors.push([ch,err.message.slice(0,138)])
      }
    }
    reports[key]=result
    console.log(key,"done",result.seen,result.errors.length)
  }
  fs.writeFileSync(path.join(proof,"reader.json"),
    JSON.stringify({hash:sha(bin),bank:sha(book),reports},null,2)+"\n")
  assert.equal(reports.kanji.errors.length+reports.catalog.errors.length,0)
}
