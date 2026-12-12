import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { HandwritingIndex, initSync } from "./public/handwriting/engine.mjs";
import { parseClusters, relatedMatches } from "./public/handwriting/variants.mjs";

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

test("handwriting candidates can reach rarer forms in the pinned GJS full edition", () => {
  const clusters = parseClusters(asset("variants/clusters.csv").toString("utf8"));
  assert.equal(clusters.size, 34_312);
  assert.equal(new Set(clusters.values()).size, 9_657);
  const groups = relatedMatches(clusters, ["吉", "高", "長"]);
  assert.deepEqual(groups.map(group => group.matches), [["吉"], ["高"], ["長"]]);
  assert(groups[0].variants.includes("𠮷"));
  assert(groups[1].variants.includes("髙"));
  assert(groups[2].variants.includes("仧"));
  assert(!relatedMatches(clusters, ["柿"]).some(group => group.variants.includes("杮")));
  assert(relatedMatches(clusters, ["邊", "邉"]).every(group =>
    !group.variants.includes("邊") && !group.variants.includes("邉")));
  assert.deepEqual(relatedMatches(clusters, ["!"]), []);
  assert.match(asset("variants/NOTICE.md").toString("utf8"), /CC BY-SA 2\.1 JP/);
});
