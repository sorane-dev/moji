// Run the externally installed engine only as a separate benchmark process.
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
function upstream(directory) {
  const sandbox = vm.createContext(Object.create(null), {
    codeGeneration: { strings: false, wasm: false },
  });
  for (const file of [
    "2d",
    "buhin",
    "curve",
    "kage",
    "kagecd",
    "kagedf",
    "polygon",
    "polygons",
  ]) {
    vm.runInContext(
      fs.readFileSync(path.join(directory, file + ".js"), "utf8"),
      sandbox,
      { displayErrors: false },
    );
  }
  const draw = new vm.Script(`(function(row){
    const engine = new Kage();
    for (const name of Object.keys(row.deps)) engine.kBuhin.push(name,row.deps[name]);
    const polygons = new Polygons();
    engine.kBuhin.push(row.kage,row.raw);
    engine.makeGlyph(polygons,row.kage);
    return polygons.generateSVG();
  })(JSON.parse(input))`);
  return (row) => {
    sandbox.input = JSON.stringify({
      deps: row.deps,
      kage: row.kage,
      raw: row.raw,
    });
    return draw.runInContext(sandbox, { displayErrors: false });
  };
}
function fork(row) {
  const { Kage, Polygons } = require("@kurgm/kage-engine");
  const engine = new Kage();
  for (const [name, raw] of Object.entries(row.deps))
    engine.kBuhin.push(name, raw);
  const polygons = new Polygons();
  engine.makeGlyph2(polygons, row.raw);
  return polygons.generateSVG();
}
const original = process.env.KAGE_ORIGINAL;
const render = original ? upstream(original) : fork;
const { Resvg } = require("@resvg/resvg-js");
const [dir, worker = "0", jobs = "1"] = process.argv.slice(2);
if (
  !dir ||
  !Number.isInteger(+jobs) ||
  +jobs <= 0 ||
  !Number.isInteger(+worker) ||
  +worker < 0 ||
  +worker >= +jobs
)
  throw Error("usage: reference.cjs root [worker jobs]");
const dest = path.join(dir, original ? "original" : "legacy");
fs.mkdirSync(dest, { recursive: true });
const size = 256;
// Diagnostics use separate inputs and never replace a failed benchmark glyph.
function diagnose(row) {
  const fails = (raw) => {
    try {
      render({ ...row, raw });
      return false;
    } catch {
      return true;
    }
  };
  const strokes = row.raw.split("$").filter(fails);
  const integer = row.raw
    .split("$")
    .map((s) =>
      s
        .split(":")
        .map((v, i) =>
          i > 2 && /^-?\d+\.\d+$/.test(v) ? Math.round(Number(v)) : v,
        )
        .join(":"),
    )
    .join("$");
  return {
    name: row.kage,
    strokes,
    round: fails(integer),
    flat: fails(row.raw.replace(/(^|\$)([26]):22:/g, "$1$2:0:")),
  };
}
const files = fs
  .readdirSync(path.join(dir, "chunks"))
  .filter((f) => /^\d{3}\.json$/.test(f))
  .sort();
for (let n = Number(worker); n < files.length; n += Number(jobs)) {
  const file = files[n];
  const rows = JSON.parse(fs.readFileSync(path.join(dir, "chunks", file)));
  const errors = Object.create(null);
  const failures = [];
  const data = Buffer.alloc(size * size * rows.length);
  for (const [i, row] of rows.entries()) {
    let svg;
    try {
      svg = render(row);
    } catch (e) {
      errors[row.kage] = String(e);
      if (original) failures.push(diagnose(row));
      continue;
    }
    const mask = new Resvg(svg, {
      font: { loadSystemFonts: false },
      fitTo: { mode: "width", value: size },
    }).render().pixels;
    if (mask.length !== 4 * size * size) throw Error(row.kage);
    for (let j = 0; j < size * size; j++)
      data[i * size * size + j] = mask[j * 4 + 3];
  }
  if (failures.length) console.log(JSON.stringify(failures));
  fs.writeFileSync(path.join(dest, file), JSON.stringify(errors));
  fs.writeFileSync(path.join(dest, file.replace(".json", ".bin")), data);
  console.log(file, Date.now());
}
