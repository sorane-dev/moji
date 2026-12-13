// Run after building Studio, Fit-Gap, and the review engine and index.
import { readFileSync, writeFileSync } from "node:fs";
import { initSync, compare } from "../site/generated/engine.js";
import { selectTrial } from "../site/reinspections.mjs";

const file = path => readFileSync(new URL("../site/" + path, import.meta.url));
initSync({ module: file("generated/engine_bg.wasm") });
const index = JSON.parse(file("generated/targets.json"));
const pack = JSON.parse(file("public/kage-editor/gj-catalog.json"));
if (index.phase !== pack.generated_phase) throw Error("Rebuild the review index for this catalog");
const errors = q => Object.values(q.topology).reduce((a,b) => a+b, 0);
const rows = [];
for (const item of pack.items.filter(i => i.reviewer_status === "needs_review")) {
  const [slot] = index.targets[item.figure_name];
  const name = "s" + String(Math.floor(slot / 32)).padStart(4, "0") + ".png";
  const sheet = file("public/fit-gap/data/sheets/" + name);
  const evaluate = (row, candidate, config) => JSON.parse(compare(JSON.stringify({
    original: row.kage, style: "Mincho", dependencies: pack.dependencies, candidate,
    ...(config?.reconstruct ? { parts: index.parts } : { config: { ...config, style: "Mincho" } }),
  }), sheet, slot % 32));
  const { before, trials, after, edits = [], kage } = await selectTrial(item, evaluate);
  const baseline = trials.slice(0,2).reduce((best, q) => q.iou > best.iou &&
    q.stroke_count === before.stroke_count &&
    Object.keys(before.topology).every(k => q.topology[k] <= before.topology[k]) ? q : best, before);
  rows.push({ id: item.figure_name, before, first: trials[0], second: trials[1],
    baseline, selected: after, edits, kage });
}
if (process.argv[2]) writeFileSync(process.argv[2], JSON.stringify(rows));
const landmarks = q => Object.values(q.landmarks).reduce((a,b) => a+b, 0);
for (const pass of ["before", "first", "second", "baseline", "selected"]) {
  const count = predicate => rows.filter(r => predicate(r[pass], r.before)).length;
  const sum = fn => rows.reduce((s, row) => s + fn(row[pass]), 0);
  console.log(JSON.stringify({
    pass, n: rows.length, mean_iou: sum(q => q.iou)/rows.length,
    higher: count((a,b) => a.iou > b.iou), lower: count((a,b) => a.iou < b.iou),
    breaks: sum(q => q.connectivity.breaks), joins: sum(q => q.connectivity.joins),
    landmarks: sum(landmarks), affected: count(q => errors(q) > 0),
    errors: sum(errors), fewer_errors: count((a,b) => errors(a) < errors(b)),
    more_errors: count((a,b) => errors(a) > errors(b)),
    higher_but_more_errors: count((a,b) => a.iou > b.iou && errors(a) > errors(b)),
  }));
}
const count = fn => rows.filter(r => fn(r.selected, r.baseline)).length;
console.log(JSON.stringify({
  higher_than_baseline: count((a,b) => a.iou > b.iou),
  lower_than_baseline: count((a,b) => a.iou < b.iou),
  fewer_errors: count((a,b) => errors(a) < errors(b)),
  more_errors: count((a,b) => errors(a) > errors(b)),
  more_breaks: count((a,b) => a.connectivity.breaks > b.connectivity.breaks),
  more_joins: count((a,b) => a.connectivity.joins > b.connectivity.joins),
  fewer_landmarks_unmatched: count((a,b) => landmarks(a) < landmarks(b)),
  more_landmarks_unmatched: count((a,b) => landmarks(a) > landmarks(b)),
  operations: Object.fromEntries(Object.entries(Object.groupBy(rows.flatMap(r => r.edits), op => op))
    .map(([key, edits]) => [key, edits.length])),
}));
