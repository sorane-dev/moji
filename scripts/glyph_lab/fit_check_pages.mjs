// Exercise random access via the same lazy byte reader used in Chrome.
// Probe middle values and switch between 24px and 128px on consecutive rows.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import {createHash} from "node:crypto";
import {gunzipSync} from "node:zlib";
import {engine} from "../../site/public/fit-gap/compare/engine.mjs";
import {pairs, fixedIoU, coverage, stride} from "../../site/public/fit-gap/compare/raster.mjs";
import {counters} from "../../site/public/fit-gap/compare/study.mjs";

const root = process.argv[2];
const load = name => fs.readFileSync(path.join(root,name));
const hash = b => createHash("sha256").update(b).digest("hex");
const roster = gunzipSync(load("roster.bin"));
const layout = JSON.parse(gunzipSync(load("layout.bin")));
const {rows} = JSON.parse(roster);
const wasm = load("fit.wasm");
assert.equal(hash(roster),layout.roster);
assert.equal(hash(wasm),layout.wasm);
const pages = new Map();
async function get(digest) {
  if (!pages.has(digest)) {
    const raw = load("pages/" + digest + ".bin");
    assert.equal(hash(raw),digest);
    pages.set(digest,gunzipSync(raw));
  }
  return pages.get(digest);
}
const glyph = engine(layout,new WebAssembly.Module(wasm),get);
const frames = new Map();
const weights = [301,333,400,473,500,600,650,700,300];
const sizes = layout.dimensions || [24,128];
for (const px of sizes) for (const w of weights) {
  frames.set(px*1000+w,load("metrics/"+px+"/"+w+".bin"));
}

let seed = 4609;
const rand = n => (seed = (Math.imul(seed,1664525) + 1013904223) >>> 0) % n;
const order = rows.map((_,i)=>i);
for (let i=order.length-1; i>=1; i--) {
  const j=rand(i+1);
  [order[j],order[i]] = [order[i],order[j]];
}
let compared=0;
for (const [j,i] of order.entries()) {
  const row = rows[i];
  const draw = await glyph(row);
  const px = sizes[j%sizes.length];
  const w = weights[rand(weights.length)];
  const data = frames.get(px*1000+w);
  const live = [0,1,2,3].map(f => draw(f,w,px));
  const values = pairs.map(([a,b]) => fixedIoU(live[a],live[b]));
  for (const f of [1,2,3]) values.push(fixedIoU(live[f],draw(f,400,px)));
  values.push(...live.map(coverage),...live.map(m=>counters(m)??255));
  const start = i*stride*2;
  for (const [k,v] of values.entries()) {
    const expected = k<13 ? data.readUInt16LE(start+k*2) : data[start+26+k-13];
    assert.equal(v, expected, [row[3],px,w,k,v,expected].join("/"));
    compared++;
  }
  if (j%10000===9999) console.log(new Date(),j+1,pages.size);
}
console.log("rows",order.length,"verified",compared,"pages",pages.size);
