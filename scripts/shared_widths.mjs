// Separate width data for integer, expanded standard KAGE. No changes to the KAGE parser.
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import assert from "node:assert/strict";

const digest = (raw) => createHash("sha256").update(raw).digest("hex");
const f = Math.fround;
const lerp = (a, b, t) => ({ x: f(a.x + f(f(b.x - a.x) * f(t))), y: f(a.y + f(f(b.y - a.y) * f(t))) });
function cubics(stroke) {
  const [type, , , ...xy] = stroke.split(":").map(Number);
  const line = (a, b) => [a, lerp(a, b, 1 / 3), lerp(a, b, 2 / 3), b];
  const quad = (a, b, c) => [a, lerp(a, b, 2 / 3), lerp(c, b, 2 / 3), c];
  if (xy.length !== { 1: 4, 2: 6, 3: 6, 6: 8, 7: 8 }[type] || !xy.every(Number.isInteger))
    throw Error("unsupported stroke");
  const [a, b, c, d] = xy.flatMap((x, i) => (i % 2 ? [] : [{ x, y: xy[i + 1] }]));
  switch (type) {
    case 1:
      return [line(a, b)];
    case 2:
      return [quad(a, b, c)];
    case 3:
      return [line(a, b), line(b, c)];
    case 6:
      return [[a, b, c, d]];
    case 7:
      return [line(a, b), quad(b, c, d)];
  }
}
function split([a, b, c, d]) {
  const x = lerp(a, b, 0.5),
    y = lerp(b, c, 0.5),
    z = lerp(c, d, 0.5);
  const u = lerp(x, y, 0.5),
    v = lerp(y, z, 0.5),
    m = lerp(u, v, 0.5);
  return [
    [a, x, u, m],
    [m, v, z, d],
  ];
}
export function applyWidths(raw, profile) {
  const strokes = raw.split("$");
  if (
    profile.version !== 1 ||
    digest(raw) !== profile.sha256 ||
    ![0, 1, 2].includes(profile.splits) ||
    strokes.length !== profile.radii.length
  )
    throw Error("incompatible width profile");
  const paths = strokes.map((s, i) => {
    let segments = cubics(s);
    for (let j = 0; j < profile.splits; j++) segments = segments.flatMap(split);
    const radii = profile.radii[i];
    if (
      radii.length !== 1 + 2 * segments.length ||
      !radii.every((x) => Number.isFinite(x) && x > 0 && x <= 10)
    )
      throw Error("invalid radius data");
    return {
      start: segments[0][0],
      radius: radii[0],
      curves: segments.map(([, c1, c2, end], j) => ({
        c1,
        c2,
        end,
        mid_radius: radii[2 * j + 1],
        end_radius: radii[2 * j + 2],
      })),
    };
  });
  return { version: 1, paths };
}

function pack(dir) {
  const read = (file) => JSON.parse(readFileSync(join(dir, file)));
  const results = read("results.json");
  const inputs = new Map(read("inputs.json").map((r) => [r.kage, r]));
  const standard = {},
    widths = {},
    refined = {};
  for (const row of results) {
    const id = row.id,
      raw = row.fallback;
    if (inputs.get(id)?.raw !== raw || inputs.get(id).cp !== row.cp || id in standard)
      throw Error("wrong base: " + id);
    standard[id] = raw;
    const sha256 = digest(raw);
    const radii = row.width_only_brush.paths.map((p) => [
      p.radius,
      ...p.curves.flatMap((c) => [c.mid_radius, c.end_radius]),
    ]);
    widths[id] = { version: 1, sha256, splits: row.width_splits, radii };
    assert.deepEqual(applyWidths(raw, widths[id]), row.width_only_brush, id);
    assert.throws(() => applyWidths(raw + " ", widths[id]), /incompatible/);
    refined[id] = { sha256, brush: row.brush };
  }
  assert.equal(inputs.size, results.length);
  for (const [name, data] of Object.entries({ standard, widths, refined }))
    writeFileSync(join(dir, name + ".bundle.json"), JSON.stringify(data));
  console.log("Verified geometry, radii and version mismatch rejection:", results.length);
}
if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) pack(process.argv[2]);
