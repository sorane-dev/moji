import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { HandwritingIndex, initSync } from "./public/handwriting/engine.mjs";

const asset = file => readFileSync(new URL(`./public/handwriting/${file}`, import.meta.url));
initSync({ module: asset("engine_bg.wasm") });

test("compiled Wasm searches the published KanjiVG index regardless of stroke order", () => {
  const index = new HandwritingIndex(asset("index.bin"));
  const drawing = [[[90, 45], [10, 45]], [[50, 95], [50, 8]]];
  const results = JSON.parse(index.search(JSON.stringify(drawing)));
  assert.equal(results[0], "十");
  const reversed = drawing.reverse().map(stroke => stroke.reverse());
  assert.deepEqual(JSON.parse(index.search(JSON.stringify(reversed))), results);
  assert.deepEqual(JSON.parse(index.search("[]")), []);
  index.free();
});

test("compiled Wasm reports invalid input as errors", () => {
  assert.throws(() => new HandwritingIndex(new Uint8Array()));
  const index = new HandwritingIndex(asset("index.bin"));
  assert.throws(() => index.search("[[[0,null]]]"));
  index.free();
});
