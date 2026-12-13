import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";
import { compare, initSync } from "./generated/engine.js";

const read = path => readFileSync(new URL(path, import.meta.url));
initSync({ module: read("./generated/engine_bg.wasm") });
const input = {
  original: "1:0:0:12:10:30:110", candidate: "1:0:0:19:10:30:110", style: "Gothic", dependencies: {},
};

test("the same WASM engine renders external proposals and rejects incomplete components", () => {
  const render = args => JSON.parse(compare(JSON.stringify(args), new Uint8Array(), 0));
  const result = render(input);
  assert.ok(result.changed);
  assert.equal(result.before, null);
  assert.match(result.images.after, /^data:image\/png;base64,/);
  assert.equal(render({ ...input, candidate: "not a glyph" }), null);
  const candidate = "99:0:0:0:0:200:200:loop";
  assert.equal(render({ ...input, candidate }), null);
  assert.equal(render({ ...input, candidate, dependencies: { loop: candidate } }), null);
});

if (process.env.TEST_REVIEW_SPRITES) test("the deployed reference sheet, tuning, and rescoring agree", () => {
  const catalog = JSON.parse(read("./public/kage-editor/gj-catalog.json"));
  const index = JSON.parse(read("./generated/targets.json"));
  assert.equal(index.phase, catalog.generated_phase);
  const [slot] = index.targets.GJ008905;
  const path = "./public/fit-gap/data/sheets/s" + String(Math.floor(slot/32)).padStart(4,"0") + ".png";
  const job = {
    original: catalog.items.find(g => g.figure_name === "GJ008905").kage,
    style: "Mincho", dependencies: catalog.dependencies, config: {
      style: "Mincho", max_rounds: 1, global_align: true, optimize_components: true,
      optimize_strokes: true, optimize_ornaments: false, prune_redundant_strokes: false,
    },
  };
  const run = args => JSON.parse(compare(JSON.stringify(args), read(path), slot % 32));
  const trial = run(job);
  assert.ok(trial.before.iou > 0.7 && trial.after.iou > 0.7);
  assert.deepEqual(run({ ...job, candidate: trial.kage }).after, trial.after);
});

test("new catalog dependencies round-trip transitively without replacing frozen definitions", () => {
  const candidate = "99:0:0:0:0:200:200:outer";
  const outer = "99:0:0:0:0:200:200:inner";
  const library = { outer, inner: input.candidate, unused: input.original };
  const render = args => JSON.parse(compare(JSON.stringify({ ...input, candidate, ...args }), new Uint8Array(), 0));
  const proposal = render({ library });
  assert.deepEqual(proposal.added_dependencies, { outer, inner: input.candidate });
  assert.deepEqual(render({ dependencies: proposal.added_dependencies }).images, proposal.images);
  assert.equal(render({ library, dependencies: { inner: input.original } }).changed, false);
  assert.equal(render({ library, original: candidate }), null);
});

if (process.env.TEST_REVIEW_SPRITES) test("GJ006500 recovers the missing dividers in the serialized KAGE", () => {
  const catalog = JSON.parse(read("./public/kage-editor/gj-catalog.json"));
  const index = JSON.parse(read("./generated/targets.json"));
  const [slot] = index.targets.GJ006500;
  const sheet = read("./public/fit-gap/data/sheets/s" + String(Math.floor(slot/32)).padStart(4,"0") + ".png");
  const job = { original: catalog.items.find(g => g.figure_name === "GJ006500").kage,
    dependencies: catalog.dependencies, style: "Mincho", parts: index.parts };
  const run = args => JSON.parse(compare(JSON.stringify(args), sheet, slot % 32));
  const result = run(job);
  assert.ok(result.edits.filter(op => op === "add").length >= 2);
  assert.equal(result.after.topology.opened_counters, 0);
  assert.ok(result.after.iou > result.before.iou);
  assert.deepEqual(run({ ...job, candidate: result.kage }).after, result.after);
});
