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
  const index = JSON.parse(read("./generated/targets.json"));
  const [slot] = index.targets.GJ006500;
  const sheet = read("./public/fit-gap/data/sheets/s" + String(Math.floor(slot/32)).padStart(4,"0") + ".png");
  // Freeze the broken GJ-2026-12-13.1 input and its component. Later
  // catalogs can already have closed counters or different reusable parts.
  const original = [
    "7:0:7:29.5:102.2:30.2:144.4:30.2:168.2:9.7:191.1",
    "1:22:4:58.5:106:58.5:181.1",
    "1:2:2:24.7:128.4:64.3:125.9",
    "1:2:2:29.2:147.6:59.3:148.4",
    "99:0:0:13.1:-0.9:192.1:217:u5402-03:0:0:0",
    "7:32:7:148.7:99.5:145.7:134.5:141.5:171.5:112.2:188.9",
    "1:0:2:146.5:86.5:162.2:94.5",
    "3:22:5:165.2:121.2:165.2:183.4:185.8:178.9",
    "1:0:0:133.1:123.9:151.6:119.9",
    "1:0:4:95.2:98.8:94.2:131.5",
    "1:0:0:73.9:113.2:119.4:113.5",
    "2:7:8:69.8:127.6:89.8:133:95.9:183.1",
    "2:0:7:120.8:123.1:103.7:130.6:96.4:166.6",
    "2:0:7:72.6:167.8:125.1:168.9:122.8:167",
    "1:0:2:95:13.2:110.5:14.8",
    "1:7:22:94.1:28.3:100.2:13.8",
    "1:0:2:18.5:31.1:38.8:32.7",
    "1:0:13:41.7:63.3:40.5:87",
    "2:0:0:160.6:89.8:59.6:83.9:38:93",
    "3:0:0:146.3:100.9:146.8:123.1:155.5:121.7",
    "1:0:0:31.5:107:65.7:107",
    "1:0:0:129.9:123.2:120:128.3",
    "2:2:2:168.3:66.9:90.6:69.1:34.6:67.3",
    "1:0:0:161.8:31:102.4:31.1",
    "1:0:0:38.1:32.4:101.4:30.6",
    "1:0:0:35.8:175.3:58.7:185.3",
    "1:2:0:70.7:66.8:122.7:76.3",
    "1:0:0:89.5:149.9:69.5:150.8",
    "1:0:0:125.5:150.2:94.1:150.8",
  ].join("$");
  const dependencies = {
    "u5402-03": "1:0:32:100:14:100:31$1:2:0:31:31:184:31$3:12:0:31:31:31:48:172:48$1:12:13:43:64:43:80$1:2:2:43:64:161:64$1:22:23:161:64:161:80$1:2:2:43:80:161:80",
  };
  const job = { original, dependencies, style: "Mincho", parts: [] };
  const run = args => JSON.parse(compare(JSON.stringify(args), sheet, slot % 32));
  const result = run(job);
  assert.ok(result.before.topology.opened_counters >= 2);
  assert.ok(result.edits.filter(op => op === "add").length >= 2);
  assert.equal(result.after.topology.opened_counters, 0);
  assert.ok(result.after.iou > result.before.iou);
  assert.deepEqual(run({ ...job, candidate: result.kage }).after, result.after);
});
