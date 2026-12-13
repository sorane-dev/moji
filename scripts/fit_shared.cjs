// Run from fit_shared.py. Each line carries a single glyph with its two reference masks.
const { Kage, Polygons } = require("@kurgm/kage-engine");
const { Resvg } = require("@resvg/resvg-js");
const { parseGlyph, unparseGlyph } = require(process.env.KAGE_EDITOR);
const { createInterface } = require("node:readline");
const { deflateSync } = require("node:zlib");

const kage = new Kage();
const encode = (g) => g.map((stroke) => stroke.join(":")).join("$");
const parse = (s) => s.split("$").map((stroke) => stroke.split(":").map(Number));
function render(raw, n) {
  const pg = new Polygons();
  kage.makeGlyph2(pg, raw);
  const rgba = new Resvg(pg.generateSVG(), {
    font: { loadSystemFonts: false },
    fitTo: { mode: "width", value: n },
  }).render().pixels;
  const ink = new Uint8Array(n * n);
  for (let i = 0; i < ink.length; i++) ink[i] = rgba[4 * i + 3];
  return ink;
}

// Cheap 128px proxy for the two IoUs. Python independently verifies the full 256px metric.
const n = 128;
function aligned(ink) {
  let l = n,
    r = -1,
    t = n,
    b = -1;
  for (let i = 0; i < ink.length; i++) {
    if (ink[i] < 128) continue;
    const x = i % n,
      y = i >> 7;
    l = Math.min(l, x);
    r = Math.max(r, x);
    t = Math.min(t, y);
    b = Math.max(b, y);
  }
  if (r < 0) throw Error("empty mask");
  const out = new Uint8Array(n * n);
  const scale = 112 / Math.max(r - l + 1, b - t + 1);
  const w = Math.round((r - l + 1) * scale),
    h = Math.round((b - t + 1) * scale);
  const dx = (r - l + 1) / w,
    dy = (b - t + 1) / h;
  for (let y = 0; y < h; y++) {
    const sy = Math.max(0, (y + 0.5) * dy - 0.5),
      y0 = t + Math.floor(sy),
      y1 = Math.min(b, y0 + 1);
    const v = sy - Math.floor(sy),
      dst = (y + ((n - h) >> 1)) * n + ((n - w) >> 1);
    for (let x = 0; x < w; x++) {
      const sx = Math.max(0, (x + 0.5) * dx - 0.5),
        x0 = l + Math.floor(sx),
        x1 = Math.min(r, x0 + 1);
      const u = sx - Math.floor(sx);
      out[dst + x] = Math.round(
        (1 - v) * ((1 - u) * ink[y0 * n + x0] + u * ink[y0 * n + x1]) +
          v * ((1 - u) * ink[y1 * n + x0] + u * ink[y1 * n + x1]),
      );
    }
  }
  return out;
}

function measure(a, ipa, noto) {
  let x = 0,
    y = 0,
    s = 0,
    t = 0;
  for (let i = 0; i < a.length; i++) {
    x += Math.min(a[i], ipa[i]);
    y += Math.max(a[i], ipa[i]);
    s += Math.min(a[i], noto[i]);
    t += Math.max(a[i], noto[i]);
  }
  return [x / y, s / t];
}

function explore(seed, ipa, noto, save, weight) {
  const g = parse(seed);
  const ai = aligned(ipa),
    an = aligned(noto);
  function loss() {
    const ink = render(encode(g), n);
    const [i, j] = measure(ink, ipa, noto);
    const [u, v] = measure(aligned(ink), ai, an);
    return (1 - weight) * (0.38 * i + 0.62 * u) + weight * (0.38 * j + 0.62 * v);
  }
  let best = loss();
  // Keep exact continuation joints coincident. Do not enlarge small pre-existing seams.
  const groups = [],
    joints = [];
  for (let i = 0; i < g.length; i++) {
    const a = g[i],
      p = g[i - 1];
    const joint = p && a[1] === 32;
    const gap = () => Math.hypot(p.at(-2) - a[3], p.at(-1) - a[4]);
    if (joint) joints.push({ gap, limit: Math.max(1.5, gap()) });
    if (joint && gap() === 0) {
      groups.at(-2).push([a, 3]);
      groups.at(-1).push([a, 4]);
    }
    for (let j = joint && gap() === 0 ? 5 : 3; j < a.length; j++) groups.push([[a, j]]);
  }
  for (const step of [2, 1]) {
    for (const group of groups) {
      const start = group[0][0][group[0][1]];
      let winner = start;
      const set = (x) => {
        for (const [a, j] of group) a[j] = x;
      };
      for (const x of [start + step, start - step]) {
        if (x < 0 || x > 200) continue;
        set(x);
        if (joints.some((j) => j.gap() > j.limit)) continue;
        const value = loss();
        if (value > best + 0.00001) {
          best = value;
          winner = x;
        }
      }
      set(winner);
    }
    save(encode(g), weight, step);
  }
}

function fit({ id, seed, ipa, noto, skip }) {
  const candidates = [];
  function save(raw, weight, step) {
    if (unparseGlyph(parseGlyph(raw)) !== raw) throw Error("editor round trip failed: " + id);
    const pixels = deflateSync(render(raw, 256)).toString("base64");
    candidates.push({ raw, weight, step, pixels });
  }
  save(seed, null, 0);
  if (!skip) {
    const start = encode(
      parse(seed).map((a) => a.map((x, i) => (i < 3 ? x : Math.max(0, Math.min(200, x))))),
    );
    for (const w of [0, 0.35, 0.55, 0.75]) {
      explore(start, Buffer.from(ipa, "base64"), Buffer.from(noto, "base64"), save, w);
    }
  }
  return { id, candidates };
}

async function main() {
  for await (const line of createInterface({ input: process.stdin })) {
    console.log(JSON.stringify(fit(JSON.parse(line))));
  }
}
main().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
