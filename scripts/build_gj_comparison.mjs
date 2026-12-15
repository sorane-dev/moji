// Offline study of the Mincho v5 catalog. Requires the same generated assets as
// benchmark_review_tuning.mjs. The previous catalog supplies approved edits.
// git show 9e90881:crates/moji-kage-editor/public/gj-catalog.json > /tmp/gj-prev.json
// node scripts/build_gj_comparison.mjs /tmp/gj-prev.json target/gj-comparison.html
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { initSync, compare } from "../site/generated/engine.js";
import { selectTrial } from "../site/reinspections.mjs";

const [previousFile, output] = process.argv.slice(2);
if (!previousFile || !output) throw Error("Expected previous catalog JSON and output HTML paths");
const asset = path => readFileSync(new URL("../site/" + path, import.meta.url));
const hash = text => createHash("sha256").update(text).digest("hex");
const catalog = JSON.parse(asset("public/kage-editor/gj-catalog.json"));
const index = JSON.parse(asset("generated/targets.json"));
const previous = JSON.parse(readFileSync(previousFile));
assert.equal(catalog.generated_phase, "GJ-2026-12-13.3");
assert.equal(previous.generated_phase, "GJ-2026-12-13.2");
assert.equal(index.phase, catalog.generated_phase);
assert.deepEqual(index.dependencies, catalog.dependencies);
const dependencies = { ...previous.dependencies, ...catalog.dependencies };
for (const [key, value] of Object.entries(previous.dependencies)) {
  assert.equal(dependencies[key], value);
}
initSync({ module: asset("generated/engine_bg.wasm") });

function evaluator(item) {
  const [slot, checksum] = index.targets[item.figure_name];
  assert.equal(checksum, hash(item.kage));
  const sheetName = "s" + String(Math.floor(slot / 32)).padStart(4, "0") + ".png";
  const sheet = asset("public/fit-gap/data/sheets/" + sheetName);
  return (row, candidate, config, pairs = []) => {
    const job = { original: row.kage, style: "Mincho", dependencies: catalog.dependencies };
    if (candidate) {
      job.dependencies = dependencies;
      job.candidate = candidate;
    } else if (config.reconstruct) {
      job.parts = index.parts;
      job.pairs = pairs;
    } else {
      job.config = { ...config, style: job.style };
    }
    const result = JSON.parse(compare(JSON.stringify(job), sheet, slot % 32));
    assert.ok(result?.after, item.figure_name);
    return result;
  };
}

const old = new Map(previous.items.map(item => [item.figure_name, item]));
const approvals = catalog.items.filter(item => item.source_reference.endsWith("+mincho-v5-review"));
const pairs = approvals.map(item => {
  const result = evaluator(item)(old.get(item.figure_name), item.kage);
  assert.deepEqual(result.after, item.quality);
  assert.ok(result.changed && item.reviewer_status === "high_confidence");
  return [result.after, result.before];
});
assert.equal(pairs.length, 120);

// Reconsider the two intermediate renders alongside the final selection.
// Use the published glyph as the reference for every regression check.
function alternative(original, steps, final) {
  const base = original.after;
  const choices = steps.filter(step => step.after.stroke_count === base.stroke_count);
  choices.push(final);
  let best = original;
  for (const option of choices) {
    const q = option.after;
    if (q.iou <= base.iou ||
        Object.keys(base.topology).some(key => q.topology[key] > base.topology[key]) ||
        q.connectivity.breaks > base.connectivity.breaks ||
        q.connectivity.joins > base.connectivity.joins ||
        (q.max_missing_blob > 18 && base.max_missing_blob <= 18) ||
        (q.max_extra_blob > 22 && base.max_extra_blob <= 22)) continue;
    const high = q.status === "HighConfidence";
    const bestHigh = best.after.status === "HighConfidence";
    if (high !== bestHigh ? high : q.iou > best.after.iou) best = option;
  }
  return best;
}

const tasks = [];
function add(group, item, original, left, right) {
  // selectTrial returns just the input and its metrics if no change qualifies.
  if (left.kage === original.kage) left = original;
  if (right.kage === original.kage) right = original;
  if (left.images.after === right.images.after) return false;
  const option = result => ({
    image: result.images.after, definition: result.kage, metrics: result.after,
  });
  tasks.push({
    id: item.figure_name, group, reference: original.images.reference,
    options: [option(left), option(right)],
  });
  return true;
}

async function evaluateGlyph(item, group) {
  const run = evaluator(item);
  const steps = [];
  const current = await selectTrial(item, (row, candidate, config) => {
    const trial = run(row, candidate, config);
    if (!config.reconstruct) steps.push(trial);
    return trial;
  });
  assert.deepEqual(current.before, item.quality, item.figure_name);
  const original = {
    kage: item.kage, after: item.quality,
    images: { after: steps[0].images.before, reference: steps[0].images.reference },
  };
  if (group) return add(group, item, original, original, current);

  const alt = alternative(original, steps, current);
  // The ranker is only used in reconstruction. Replay the exact initial passes.
  let pass = 0;
  const ranked = await selectTrial(item, (row, candidate, config, examples) =>
    config.reconstruct ? run(row, candidate, config, examples) : steps[pass++], pairs);
  add("selection", item, original, current, alt);
  add("ranking", item, original, current, ranked);
}

const review = catalog.items.filter(item => item.reviewer_status === "needs_review");
assert.equal(review.length, 365);
for (const item of review) await evaluateGlyph(item);
assert.equal(tasks.filter(task => task.group === "selection").length, 38);
assert.equal(tasks.filter(task => task.group === "ranking").length, 4);
const included = new Set(tasks.map(task => task.id));
assert.equal(included.size, 41);

// Take fixed, nonoverlapping contrasts among glyphs where the optimizer
// actually changes ink. These are diagnostic strata, not a prevalence sample.
const high = catalog.items.filter(item => item.reviewer_status === "high_confidence" &&
  item.render_fit.applies_to_item && !approvals.includes(item));
const contacts = item => item.quality.connectivity.breaks + item.quality.connectivity.joins;
async function controls(group, pool, count) {
  const ordered = [...pool].sort((a, b) => hash(a.figure_name).localeCompare(hash(b.figure_name)));
  for (const item of ordered) {
    if (included.has(item.figure_name)) continue;
    if (await evaluateGlyph(item, group)) {
      included.add(item.figure_name);
      if (--count === 0) return;
    }
  }
  throw Error("Insufficient distinct controls for " + group);
}
await controls("curves", high.filter(item => item.render_fit.method === "brush"), 10);
await controls("contacts", high.filter(item => contacts(item) >= 3), 20);
await controls("clear", high.filter(item => contacts(item) === 0), 10);
await controls("complex", review.filter(item => item.quality.stroke_count > 22), 19);
assert.equal(included.size, 100);
const payload = JSON.stringify({
  phase: catalog.generated_phase, evaluation: catalog.evaluation, tasks,
  dependencies: catalog.dependencies,
});
const template = readFileSync(new URL("gj_comparison.html", import.meta.url), "utf8");
const html = template.replace("STUDY_HASH", hash(payload))
  .replace("STUDY_DATA", () => payload.replaceAll("<", "\\u003c"));
writeFileSync(output, html);
console.log(included.size, "glyphs,", tasks.length, "comparisons in", output);
