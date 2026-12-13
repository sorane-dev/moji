// Score the serialized definitions with the same WASM and tiles as the Worker.
// The default is a read-only deployment gate. --write refreshes the source
// packs after changing definitions, without manufacturing human reviews.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { compare, initSync } from "../site/generated/engine.js";

const write = process.argv[2] === "--write";
assert.equal(process.argv.length, write ? 3 : 2);
const read = path => readFileSync(new URL("../" + path, import.meta.url));
const json = path => JSON.parse(read(path));
const hash = data => createHash("sha256").update(data).digest("hex");
const dir = write ? "crates/moji-kage-editor/public/" : "site/public/kage-editor/";
const catalog = json(dir + "gj-catalog.json");
const showcase = json(dir + "gj-showcase.json");
const index = json("site/generated/targets.json");
const data = "site/public/fit-gap/data/";
const meta = json(data + "meta.json");
const preset = meta.build_info.preset;
assert.match(preset, /^mincho-v[0-9]+$/);
const font = json("data/sources.json").sources.find(s => s.id === "gj-reference-font").artifacts[0];
const evaluation = {
  preset, preset_sha256: hash(read("presets/" + preset + ".json")),
  reference: font.name, reference_sha256: font.sha256, tile_px: 128, reference_bits: 4, threshold: 0.4,
};
initSync({ module: read("site/generated/engine_bg.wasm") });

const items = new Map(catalog.items.map(item => [item.figure_name, item]));
assert.equal(items.size, catalog.total_missing_gj);
assert.equal(items.size, catalog.items.length);
if (!write) {
  assert.equal(catalog.generated_phase, index.phase);
  assert.deepEqual(catalog.dependencies, index.dependencies);
  assert.ok(meta.build_info.ai_catalog_note.endsWith("(" + catalog.generated_phase + ")"));
  const rows = read(data + "index.tsv").toString().trimEnd().split("\n");
  const header = rows.shift().split("\t");
  const shards = new Map();
  for (const item of items.values()) {
    const [slot] = index.targets[item.figure_name];
    const row = rows[slot].split("\t");
    const kind = meta.dicts.match_kinds[Number(row[header.indexOf("mk")])];
    assert.equal(row[header.indexOf("kage")], item.glyphwiki_name);
    if (kind === "post_jgj") continue; // An existing official definition takes priority.
    const expected = item.quality.status === "HighConfidence" ? "ai_jgj_high" : "ai_jgj_review";
    assert.equal(kind, expected, item.figure_name);
    const size = meta.sprite.detail_shard_size;
    const shard = String(Math.floor(slot / size)).padStart(3, "0");
    if (!shards.has(shard)) shards.set(shard, json(data + "details/d" + shard + ".json"));
    const detail = shards.get(shard)[slot % size];
    assert.equal(detail.raw_kage, item.kage, item.figure_name);
    assert.ok(Math.abs(detail.review_iou - item.quality.iou) < 1e-6, item.figure_name);
    for (const ref of detail.direct_refs) {
      assert.equal(ref.kage, catalog.dependencies[ref.name], item.figure_name + " " + ref.name);
    }
    for (const [name, raw] of Object.entries(detail.nested_refs ?? {})) {
      assert.equal(raw, catalog.dependencies[name], item.figure_name + " " + name);
    }
  }
}
const sheets = new Map();
function score(item, raw, dependencies) {
  const [slot, digest] = index.targets[item.figure_name];
  if (!write) assert.equal(hash(item.kage), digest, item.figure_name);
  const name = "s" + String(Math.floor(slot / 32)).padStart(4, "0") + ".png";
  if (!sheets.has(name)) sheets.set(name, read(data + "sheets/" + name));
  const result = JSON.parse(compare(JSON.stringify({
    style: "Mincho", original: raw, candidate: raw, dependencies,
  }), sheets.get(name), slot % 32));
  assert.ok(result?.after, "Cannot render " + item.figure_name);
  return result.after;
}

const statuses = { HighConfidence: "high_confidence", NeedsReview: "needs_review", Abstain: "abstain" };
const counts = {};
for (const item of items.values()) {
  const q = score(item, item.kage, catalog.dependencies);
  const status = statuses[q.status];
  assert.ok(status);
  const automatic = Object.values(statuses).includes(item.reviewer_status) || item.reviewer_status === "ai_draft";
  if (write) {
    item.quality = q;
    if (automatic) item.reviewer_status = status;
  } else {
    assert.deepEqual(item.quality, q, item.figure_name);
    if (automatic) assert.equal(item.reviewer_status, status, item.figure_name);
  }
  counts[status] = (counts[status] ?? 0) + 1;
}

// Sample entries retain their reference previews and alternative candidates.
if (write) {
  showcase.generated_phase = catalog.generated_phase;
  Object.assign(showcase.dependencies, catalog.dependencies);
}
assert.equal(showcase.generated_phase, catalog.generated_phase);
for (const sample of showcase.items) {
  const main = items.get(sample.figure_name);
  const { candidates, ref_png_data_url } = sample;
  if (write) {
    Object.assign(sample, main, { candidates, ref_png_data_url });
    if (candidates.length) {
      candidates[0].kage = main.kage;
      candidates[0].source_reference = main.source_reference;
    }
  }
  for (const key of ["kage", "reviewer_status", "quality"]) {
    assert.deepEqual(sample[key], main[key], sample.figure_name);
  }
  assert.deepEqual(score(sample, sample.kage, showcase.dependencies), main.quality, sample.figure_name);
  for (const candidate of candidates) {
    const q = score(sample, candidate.kage, showcase.dependencies);
    if (write) candidate.quality = q;
    else assert.deepEqual(candidate.quality, q, sample.figure_name);
  }
}
for (const [file, pack] of [["gj-catalog.json", catalog], ["gj-showcase.json", showcase]]) {
  if (write) {
    pack.evaluation = evaluation;
    writeFileSync(new URL("../" + dir + file, import.meta.url), JSON.stringify(pack));
  } else {
    assert.deepEqual(pack.evaluation, evaluation, file);
  }
}
console.log(catalog.generated_phase, preset, items.size, counts);
