import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { gunzipSync } from "node:zlib";
import { HandwritingIndex, initSync } from "./public/handwriting/engine.mjs";
import { HandwritingIndex as FigureIndex, initSync as initFigures } from "./public/handwriting/figures_engine.mjs";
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

test("compiled Wasm searches the original MJ and GJ font bytes by figure ID", () => {
  const { fonts, revision } = JSON.parse(asset("fonts/parts.json"));
  assert.match(revision, /^[a-f0-9]{64}$/);
  const [mj, gj] = fonts.map(parts => {
    const bytes = parts.map(part => asset(`fonts/${part}`));
    assert(bytes.every(part => part.length < 25 * 1024 * 1024));
    return gunzipSync(Buffer.concat(bytes));
  });
  const hash = data => createHash("sha256").update(data).digest("hex");
  assert.equal(hash(mj), "a3e84f495f3c388db7a1473bf1985c1c076d0c814100f10a027ca6853eb1e8cb");
  assert.equal(hash(gj), "8e660718fb4480a044f0848a83d718d16cd016b53ada4476e587f328ae39dd85");
  initFigures({ module: asset("figures_engine_bg.wasm") });
  const index = FigureIndex.from_fonts(mj, gj);
  assert.equal(index.glyph_count(), 68_581);
  const drawing = [[[90, 45], [10, 45]], [[50, 95], [50, 8]]];
  const results = JSON.parse(index.search_shapes(JSON.stringify(drawing)));
  assert(results.some(([id]) => id.startsWith("MJ")));
  assert(results.some(([id]) => id.startsWith("GJ")));
  assert(results.every(([id, rows]) => /^(MJ|GJ)\d{6}$/.test(id) && rows.length === 32 && rows.some(Boolean)));
  assert.deepEqual(JSON.parse(index.search_shapes(JSON.stringify(drawing.reverse().map(stroke => stroke.reverse())))), results);
  const cached = new FigureIndex(index.to_bytes());
  assert.deepEqual(JSON.parse(cached.search_shapes(JSON.stringify(drawing))), results);
  cached.free();
  index.free();
});

test("the Unicode CJK index reports coverage and keeps KanjiVG shapes", () => {
  const coverage = JSON.parse(asset("cjk/coverage.json"));
  assert.equal(coverage.cjk_total, 102_999);
  assert.equal(coverage.unicode_data, "18.0.0");
  assert.match(coverage.glyphwiki_sha256, /^[a-f0-9]{64}$/);
  if (coverage.glyphwiki_sha256 === "0435d7ba6152fa5bda47f83fe06f54eb6cc4b704e2c847d00fed794ed33ad841") {
    assert.deepEqual(coverage.missing, []);
    assert.deepEqual(coverage.incomplete, []);
    assert(coverage.recovered.includes("U+250D1"));
  }
  assert.match(asset("cjk/LICENSE-GlyphWiki.txt").toString("utf8"), /GlyphWiki Project/);
  const compressed = asset("cjk/index.bin.gz");
  assert(compressed.length < 25 * 1024 * 1024);
  const index = new HandwritingIndex(gunzipSync(compressed));
  assert.equal(index.glyph_count(), coverage.indexed + 6703);
  const drawing = [[[90, 45], [10, 45]], [[50, 95], [50, 8]]];
  const results = JSON.parse(index.search_shapes(JSON.stringify(drawing)));
  assert(results.some(([id, rows]) => id === "十" && rows.length === 32 && rows.some(Boolean)));
  assert.deepEqual(JSON.parse(index.search_shapes(JSON.stringify(drawing.reverse().map(stroke => stroke.reverse())))), results);
  index.free();
});
