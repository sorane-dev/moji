// Run after building Studio, Fit-Gap, and the review engine and index.
import { readFileSync } from "node:fs";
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
  const evaluate = (row, _, config) => JSON.parse(compare(JSON.stringify({
    original: row.kage, style: "Mincho", dependencies: pack.dependencies, config: { ...config, style: "Mincho" },
  }), sheet, slot % 32));
  const { before, trials, after } = await selectTrial(item, evaluate);
  rows.push({ before, first: trials[0], second: trials[1], selected: after });
}
for (const pass of ["before", "first", "second", "selected"]) {
  const count = predicate => rows.filter(r => predicate(r[pass], r.before)).length;
  const sum = fn => rows.reduce((s, row) => s + fn(row[pass]), 0);
  console.log(JSON.stringify({
    pass, n: rows.length, mean_iou: sum(q => q.iou)/rows.length,
    higher: count((a,b) => a.iou > b.iou), lower: count((a,b) => a.iou < b.iou),
    errors: sum(errors), fewer_errors: count((a,b) => errors(a) < errors(b)),
    more_errors: count((a,b) => errors(a) > errors(b)),
    higher_but_more_errors: count((a,b) => a.iou > b.iou && errors(a) > errors(b)),
  }));
}
