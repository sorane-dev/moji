// Validate the WebAssembly renderer against the native FreeType scan, then
// index the byte ranges each outline actually read. Run with Node >= 20.
import fs from "node:fs";
import path from "node:path";
import {createHash} from "node:crypto";
import {gzipSync} from "node:zlib";
import {faces, grain, reader, pairs, coverage, fixedIoU, glyphId, glyphSlot, stride}
  from "../../site/public/fit-gap/compare/raster.mjs";

const [directory, root, preview] = process.argv.slice(2);
const file = name => path.join(root, name);
const hash = data => createHash("sha256").update(data).digest("hex");
const roster = JSON.parse(fs.readFileSync(file("roster.json")));
const {profile}=roster;
const slots=faces(profile);
const compact=profile==="compact";
const blobs = Object.keys(roster.fonts).map(name => {
  const data = fs.readFileSync(path.join(directory, name));
  if (hash(data) !== roster.fonts[name]) throw Error("unverified source " + name);
  return data;
});
const sizes = blobs.map(b => b.length);
const wasm = fs.readFileSync(file("fit.wasm"));
const code = new WebAssembly.Module(wasm);
const traces = slots.map(([, , count]) => ({
  init: new Set(), per: Array.from({length: count}, () => new Set()),
}));
let record;
const ft = reader(code, sizes, (fd, offset, buffer) => {
  const end = offset + buffer.length;
  for (let i = Math.floor(offset / grain); i * grain < end; i++) record.add(i);
  buffer.set(blobs[fd].subarray(offset, end));
},profile);
const count = preview ? Number(preview) : roster.rows.length;
const samples = preview ? [400, 473] : [400, 473, 300, 700];
const tests = [];
const dimensions=compact?[16,24,32,128]:[24,128];
for (const px of dimensions) {
  for (const w of samples) {
    const data = fs.readFileSync(file("metrics/" + px + "/" + w + ".bin"));
    if (data.byteLength !== stride * 2 * roster.rows.length) throw Error("wrong size");
    tests.push([px, w, new Uint16Array(data.buffer, data.byteOffset, data.byteLength/2)]);
  }
}
for (let i = 0; i < slots.length; i++) {
  record = traces[i].init;
  ft.init(i);
}
let misses = 0, peak = 0;
const opened = new Set();
const masksHash = createHash('sha256');
let comparisons = 0;
for (let j = 0; j < count; j++) {
  const ix = preview ? Math.floor(j*roster.rows.length/count) : j;
  const row = roster.rows[ix];
  let base;
  for (const [px, w, measurements] of tests) {
    const masks = [];
    for (const f of [0, 1, 2, 3]) {
      const id = glyphId(row, f);
      if (!id) { masks.push(null); continue; }
      if (!compact && row[0] && f === 2) { masks.push(masks[1]); continue; }
      if (w !== 400 && !f) { masks.push(base[0]); continue; }
      const s = glyphSlot(row[0], f,profile);
      record = traces[s].per[id];
      const m = ft.draw(s, id, w, px);
      if (!opened.has(s)) {
        // The first variation change can load the variation tables once.
        if (w !== 400 || s === 0 || s === 4) opened.add(s);
        for (const p of record) traces[s].init.add(p);
      }
      masksHash.update(m.data);
      masks.push(m);
    }
    if (w === 400) base = masks;
    const values = pairs.map(([a,b]) => fixedIoU(masks[a],masks[b]));
    for (const f of [1,2,3]) values.push(fixedIoU(masks[f],base[f]));
    values.push(...masks.map(coverage));
    for (let i = 0; i < values.length; i++) {
      const expected = measurements[ix*stride+i], actual = values[i];
      if (expected !== actual) {
        if (misses < 10) console.log("mismatch", ix, row.slice(0,4), px, w, i, expected, actual);
        misses++;
        peak = Math.max(peak,Math.abs(expected-actual));
      }
      comparisons++;
    }
  }
  if (j%5000===4999) console.log(new Date(),j+1,"mismatches",misses,peak);
}
const maskDigest = masksHash.digest("hex");
console.log("masks sha256",maskDigest);
console.log("compared",comparisons,"mismatches",misses,peak);
if (misses) throw Error("Browser disagrees with native index");
if (preview) process.exit(0);

const dest = file("pages");
fs.mkdirSync(dest,{recursive:true});
function pack(data) {
  const bytes = gzipSync(data,{level:3});
  const digest = hash(bytes);
  fs.writeFileSync(path.join(dest,digest+".bin"), bytes);
  return digest;
}
const part = (f, page) => blobs[f].subarray(page * grain, (page + 1) * grain);
const chunks = blobs.map(()=>({}));
const index = traces.map(({init,per},slot) => {
  const totals=new Map();
  for (const row of per) for (const page of row) totals.set(page,(totals.get(page)||0)+1);
  for (const [page,n] of totals) if (n>=512) init.add(page);
  const fileId = slots[slot][0];
  for (const page of totals.keys()) if (!init.has(page)) chunks[fileId][page] = true;
  const usage = per.map(row => Array.from(row).filter(p => !init.has(p)));
  console.log("slot",slot,"warm",init.size,"chunks",totals.size,"extra",Math.max(...usage.map(v=>v.length)));
  // Batch the common tables for each face into one request.
  const warm = pack(Buffer.concat([...init].map(p => part(fileId,p))));
  return {init:[...init],warm,per:usage};
});
for (const [f, pages] of chunks.entries()) {
  for (const page of Object.keys(pages)) {
    pages[page] = pack(part(f, Number(page)));
  }
}
const raw = fs.readFileSync(file("roster.json"));
const data = {version:1, profile,dimensions,sizes, files:Object.keys(roster.fonts), wasm:hash(wasm), roster:hash(raw),
              grain, slots:index, chunks, samples, comparisons, maskDigest};
const layout = JSON.stringify(data);
fs.writeFileSync(file("layout.json"), layout);
fs.writeFileSync(file("layout.bin"), gzipSync(layout));
fs.writeFileSync(file("roster.bin"), gzipSync(raw));
console.log("assets",fs.readdirSync(dest).length);
