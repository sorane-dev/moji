import { strict as assert } from "node:assert";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { pixelCell } from "./public/bunsen/study/pixels.mjs";
import {
  code, createCatalog, inkMargins, origins, picks, pixelRevision, readState, reviewFlags, specimens, writeState,
} from "./public/bunsen/study/catalog.mjs";

const base = new URL("public/bunsen/study/", import.meta.url);
const read = file => readFileSync(new URL(file, base), "utf8");
const tiny = {
  methods: ["base", "hentaigana", "gj-original", "gj-cursive", "kana-mark"],
  proofs: [
    ["MJ090001", 1, 1, 0], ["GJ000632", 2, 3, 2], ["MJ006373", 0, 0, 0],
    ["MJ006372", 0, 0, 0], ["MJ090023_3099", 4, 4, 0], ["MJ010000", 0, 0, 0],
  ],
  rows: [
    [0x4e42, 0, 2, "MJ006372"], [0x4e42, 0xe0101, 3], [0x4e42, 0xe0102, 2],
    [0x1b002, 0, 0], [0x100243, 0, 4, 1], [0x100518, 0, 1], [0x101000, 0, 5, 1],
  ],
  pairs: [[0x1b017, 0x3099, 0x100243]],
};
const catalog = createCatalog(tiny);

test("MJ/GJ names and scalar strings keep user order, including repeated letters", () => {
  const { results, missing } = catalog.search("mj090001 GJ632,𛀂 U+100518");
  assert.deepEqual(results.map(code), ["U+1B002", "U+100518", "U+1B002", "U+100518"]);
  assert.deepEqual(missing, []);
  assert.deepEqual(catalog.search("MJ010000").results, [[0x101000, 0, 5, 1]]);
  assert.deepEqual(catalog.groups.cursive, catalog.groups.changes);
  assert.deepEqual(catalog.groups.gj, [[0x100518, 0, 1]]);
});
test("input, named figures, combining aliases and explicit IVSes are distinguished", () => {
  assert.equal(catalog.search("乂").results[0][3], "MJ006372");
  assert.equal(code(catalog.search("MJ006373").results[0]), "U+4E42 U+E0102");
  assert.equal(code(catalog.search("MJ006372").results[0]), "U+4E42 U+E0101");
  assert.deepEqual(catalog.search("乂\u{E0101}"), catalog.search("U+4E42 U+E0101"));
  assert.deepEqual(catalog.search("U+1B017 U+3099"), catalog.search("MJ090023_3099"));
  assert.deepEqual(catalog.search("\u{1B017}\u3099"), catalog.search("U+100243"));
  assert.equal(catalog.siblings(catalog.search("乂").results[0]).length, 3);
});
test("unavailable shapes are reported without fallback to a base, next ID or system font", () => {
  const input = "乂\u{E01EF} GJ999999 U+110000 MJ090001";
  assert.deepEqual(catalog.search(input), {
    results: [[0x1b002, 0, 0]],
    missing: ["U+4E42 U+E01EF", "GJ999999", "U+110000"],
  });
  assert.deepEqual(catalog.search("U+💡").results, []);
});
test("standalone accents are given clearance across the whole row", () => {
  const square = { x: 0, y: 0, width: 4096, height: 4096 };
  const under = { x: 1836, y: 3714, width: 610, height: 1032 }; // U+0319
  assert.deepEqual(inkMargins([square, square, square]), { above: false, below: false, wide: false });
  assert.deepEqual(inkMargins([under, square, square]), { above: false, below: true, wide: false });
  const over = { ...square, y: -700 };
  const across = { ...square, width: 5000 };
  assert.deepEqual(inkMargins([over, across, square]), { above: true, below: false, wide: true });
});
test("share links preserve the literal U+ syntax, selectors and viewer controls", () => {
  const initial = readState("");
  assert.equal(readState("#U+100518").query, "U+100518");
  assert.equal(readState("#pair").pair, true);
  assert.equal(readState("#changes").group, "changes");
  assert.equal(readState("#group=__proto__&page=-2").group, "picks");
  const state = {
    ...initial, query: "U+1B002 乂\u{E0101} GJ000632", page: 2, pair: true, grid: true,
    overlay: true, target: true, size: "large",
  };
  assert.deepEqual(readState(writeState(state)), state);
  assert.equal(writeState(initial), "");
});
test("sweep comparisons preserve aliases, controls and explicit toggles", () => {
  const edits = createCatalog({ ...tiny, harai: [[[2, 3], [[53, 901]]]] });
  assert.deepEqual(edits.groups.harai.map(code), ["U+4E42 U+E0102"]);
  assert.equal(edits.edits.get(2), edits.edits.get(3));
  assert.equal(edits.edits.has(4), false);
  assert.deepEqual(catalog.groups.harai, []);
  assert.equal(readState("#harai").trial, "harai");
  assert.equal(readState("#group=harai&harai=0").trial, "");
  assert.equal(readState("#group=changes&mark=1").mark, false);
  for (const hash of ["#harai", "#group=harai&harai=0", "#q=GJ89&harai=1&mark=1&overlay=1&view=pair"]) {
    const state = readState(hash);
    assert.deepEqual(readState(writeState(state)), state);
  }
});
test("each view inherits missing outlines from the right revision", () => {
  const base = ["original", "serif", "v4", "other"];
  assert.deepEqual(specimens(base, 0, "", "v5", "v6"), ["original", "serif", "v6"]);
  assert.deepEqual(specimens(base, 0, "", "v5"), ["original", "serif", "v5"]);
  assert.deepEqual(specimens(base, 3, "harai", "v5", "v6"), ["other", "v4", "v5"]);
  assert.deepEqual(specimens(base, 0, "joins", "v5", "v6"), ["original", "v5", "v6"]);
  assert.deepEqual(specimens(base, 0, "joins", null, "v6"), ["original", "v4", "v6"]);
  assert.deepEqual(specimens(base, 3, "joins", "v5"), ["other", "v5", "v5"]);
  assert.deepEqual(specimens(base, 0, "joins"), ["original", "v4", "v4"]);
  assert.deepEqual(specimens(base, 0, ""), base.slice(0, 3));
  assert.deepEqual(specimens(base, 0, "", "v5", "v6", "v7"), ["original", "serif", "v7"]);
  assert.deepEqual(specimens(base, 3, "contacts", "v5", "v6", "v7"), ["other", "v6", "v7"]);
  assert.deepEqual(specimens(base, 0, "contacts", "v5", null, "v7"), ["original", "v5", "v7"]);
  assert.deepEqual(specimens(base, 0, "contacts", null, null, "v7"), ["original", "v4", "v7"]);
  assert.deepEqual(specimens(base, 0, "contacts", "v5", "v6"), ["original", "v6", "v6"]);
  assert.deepEqual(specimens(base, 0, "joins", "v5", "v6", "v7"), ["original", "v5", "v6"]);
  assert.deepEqual(specimens(base, 0, "harai", "v5", "v6", "v7"), ["original", "v4", "v5"]);
});
test("the GJ comparison can be shared, switched or turned off independently", () => {
  const link = "#q=GJ000255+GJ000407&joins=1&mark=1&size=large";
  assert.equal(readState(link).query, "GJ000255 GJ000407");
  assert.equal(readState(link).trial, "joins");
  assert.equal(readState("#joins").group, "joins");
  assert.equal(readState("#joins&mark=1").mark, true);
  assert.equal(readState("#group=joins&joins=0&mark=1").mark, false);
  assert.equal(readState("#group=joins&harai=1").trial, "harai");
  for (const hash of [link, "#joins", "#group=joins&joins=0", "#group=joins&harai=1&mark=1",
    "#group=harai&joins=1&overlay=1", "#group=joins&mark=1&view=pair&size=small&page=4"]) {
    const state = readState(hash);
    assert.deepEqual(readState(writeState(state)), state);
  }
});
test("the contact review includes previous corrections and only the selected warnings", () => {
  const joint = { flags: 8 }, contact = { flags: 0 };
  assert.equal(reviewFlags(4, "harai", joint, contact), 4);
  assert.equal(reviewFlags(4, "joins", joint, contact), 8);
  assert.equal(reviewFlags(4, "contacts", joint, contact), 0);
  assert.equal(reviewFlags(4, "", joint, contact), 0);
  assert.equal(reviewFlags(4, "", joint), 8);
  assert.equal(reviewFlags(4, "contacts"), 4);
  assert.equal(readState("#priority").trial, "contacts");
  assert.equal(readState("#contacts&mark=1").mark, true);
  for (const hash of ["#priority", "#contacts", "#priority&contacts=0", "#contacts&joins=1",
    "#group=joins&contacts=1", "#q=GJ6625+GJ6623&contacts=1&mark=1&size=large&overlay=1"]) {
    const state = readState(hash);
    assert.deepEqual(readState(writeState(state)), state);
  }
});

test("spacing uses the previous outline and preserves historical comparisons", () => {
  const cells = ["original", "serif", "v4", "other"];
  const versions = ["v5", "v6", "v7", "v8"];
  assert.deepEqual(specimens(cells, 3, "", ...versions), ["other", "serif", "v8"]);
  assert.deepEqual(specimens(cells, 0, "contacts", ...versions), ["original", "v6", "v7"]);
  assert.deepEqual(specimens(cells, 0, "spacing", ...versions), ["original", "v7", "v8"]);
  for (const [a, b, c] of [["v5", "v6"], ["v5"], [], [null, null, "v7"]]) {
    const old = c ?? b ?? a ?? "v4";
    assert.deepEqual(specimens(cells, 0, "spacing", a, b, c), ["original", old, old]);
    assert.deepEqual(specimens(cells, 3, "spacing", a, b, c, "v8"), ["other", old, "v8"]);
  }
  for (const group of ["spacing", "crowded", "dense", "smalltype", "weight", "fine"]) {
    assert.equal(readState("#" + group).trial, "spacing");
    for (const suffix of ["", "&mark=1&overlay=1", "&spacing=0", "&contacts=1", "&joins=1"]) {
      const state = readState("#" + group + suffix);
      assert.deepEqual(readState(writeState(state)), state);
    }
  }
  const flags = [{ flags: 4 }, { flags: 8 }, { flags: 0 }];
  assert.equal(reviewFlags(16, "contacts", ...flags), 8);
  assert.equal(reviewFlags(16, "spacing", ...flags), 0);
  assert.equal(reviewFlags(16, "", ...flags), 0);
  assert.equal(reviewFlags(16, "", null, null, { flags: 8 }), 8);
});

test("stroke corrections inherit the last drawing and preserve historical views", () => {
  const cells = ["original", "serif", "v4", "default"];
  const series = ["v5", "v6", null, null, "v9"];
  assert.deepEqual(specimens(cells, 0, "", ...series), ["original", "serif", "v9"]);
  assert.deepEqual(specimens(cells, 0, "strokes", ...series), ["original", "v6", "v9"]);
  assert.deepEqual(specimens(cells, 0, "joins", ...series), ["original", "v5", "v6"]);
  assert.deepEqual(specimens(cells, 0, "spacing", ...series), ["original", "v6", "v6"]);
  assert.deepEqual(specimens(cells, 3, "strokes", null, null, "v7", "v8"), ["default", "v8", "v8"]);
  assert.equal(reviewFlags(4, "spacing", null, null, null, { flags: 0 }), 4);
  assert.equal(reviewFlags(4, "strokes", null, null, null, { flags: 0 }), 0);
  assert.equal(reviewFlags(4, "", null, null, null, { flags: 8 }), 8);
  for (const group of ["strokes", "anchors", "ink", "counter"]) {
    assert.equal(readState("#" + group).trial, "strokes");
    for (const suffix of ["", "&mark=1", "&strokes=0", "&spacing=1", "&joins=1"]) {
      const state = readState("#" + group + suffix);
      assert.deepEqual(readState(writeState(state)), state);
    }
  }
  assert.equal(readState("#q=GJ000255+GJ000407&strokes=1&mark=1").trial, "strokes");
});

test("a later outline update inherits the current cells and keeps older samples accessible", () => {
  const cells = ["original", "serif", "v4", "other"];
  const series = ["v5", null, null, "v8", null, "v10"];
  assert.deepEqual(specimens(cells, 0, "", ...series), ["original", "serif", "v10"]);
  assert.deepEqual(specimens(cells, 3, "contours", ...series), ["other", "v8", "v10"]);
  assert.deepEqual(specimens(cells, 0, "strokes", ...series), ["original", "v8", "v8"]);
  assert.deepEqual(specimens(cells, 0, "contours", "v5"), ["original", "v5", "v5"]);
  const flags = [null, null, null, { flags: 8 }, { flags: 0 }];
  assert.equal(reviewFlags(4, "strokes", ...flags), 8);
  assert.equal(reviewFlags(4, "contours", ...flags), 0);
  assert.equal(reviewFlags(4, "", ...flags), 0);
  const sample = createCatalog({
    ...tiny,
    strokes: [[1, [], "first", 8, "ink"]],
    contours: [[1, [], "next", 0, true]],
    strokesPixels: { pad: 4 },
    contoursPixels: { pad: 4, prefix: "v-" },
  });
  assert.equal(sample.groups.check.length, 0);
  assert.equal(pixelRevision(sample, 1, ""), "contours");
  assert.equal(pixelRevision(sample, 1, "strokes"), "strokes");
  assert.equal(pixelRevision(sample, 1, "spacing"), "");
  assert.equal(pixelRevision(sample, 0, ""), "");
  for (const group of ["contours", "crossings"]) {
    assert.equal(readState("#" + group).trial, "contours");
    for (const suffix of ["", "&mark=1", "&contours=0", "&strokes=1", "&joins=1"]) {
      const state = readState("#" + group + suffix);
      assert.deepEqual(readState(writeState(state)), state);
    }
  }
  const link = "#q=GJ005242+GJ005243&contours=1&mark=1&size=large";
  assert.equal(writeState(readState(link)), link);
});

test("pixel samples separate the three faces, sizes and both shift directions", () => {
  const samples = { sizes: [24, 40], pad: 4, shifts: [0, 16, 32, 48] };
  assert.deepEqual(pixelCell(samples, { size: 24, x: 0, y: 0 }, 0), { left: 0, top: 0, side: 32 });
  const view = { size: 40, x: 32, y: 16 };
  assert.deepEqual(pixelCell(samples, view, 1), { left: 336, top: 240, side: 48 });
  assert.deepEqual(pixelCell(samples, view, 2), { left: 384, top: 240, side: 48 });
});

test("page runs without local fonts, inline scripting or local HTML injection", () => {
  const html = read("index.html");
  assert.match(read("../index.html"), /href="study\/index.html"/);
  assert.match(read("../../index.html"), /href="\/bunsen\/study\/"/);
  assert.match(html, /IPAmj明朝/);
  assert.match(html, /GJ追加明朝/);
  assert.doesNotMatch(html, /<style| on\w+=| style=|<script[^>]*>\s*\S[^<]+<\/script>/i);
  assert.doesNotMatch(read("study.mjs") + read("pixels.mjs"), /innerHTML|insertAdjacentHTML|document\.write\(/);
  assert.doesNotMatch(read("study.css"), /@font-face/);
});

if (process.env.TEST_STUDY_DATA === "1") {
  const data = JSON.parse(read("data/index.json"));
  const full = createCatalog(data);
  const first = createCatalog(JSON.parse(read("data/first.json")));
  test("the remaining outline warnings link to a distinct subset of the raster warnings", () => {
    const link = read("index.html").match(/href="(#q=[^"]+)">輪郭でも差が残る19字/)[1];
    const { query, trial } = readState(link.replaceAll("&amp;", "&"));
    const { results, missing } = full.search(query);
    assert.equal(trial, "");
    assert.deepEqual(missing, []);
    const pending = new Set(full.groups.check.map(r => r[2]));
    assert.equal(new Set(results.map(r => r[2])).size, 19);
    assert.ok(results.every(r => pending.has(r[2]) && !full.contours.has(r[2])));
  });
  test("complete search index and first page agree", () => {
    assert.deepEqual(Object.fromEntries(Object.entries(full.groups).map(([k,v]) => [k, v.length])), {
      picks: 6, contours: 19, crossings: 6, strokes: 33, anchors: 2, ink: 18, counter: 13,
      spacing: 113, crowded: 55, dense: 20, smalltype: 5, weight: 37, fine: 16,
      contacts: 61, priority: 39, joins: 170, harai: 20528, changes: 9, kana: 286, cursive: 161, marks: 177, sans: 489, serif: 549,
      check: 58, gj: 9420, mj: 64992, variants: 11482, defaults: 122,
    });
    assert.equal(data.rows.length, 85894);
    assert.deepEqual(first.groups.picks, full.groups.picks);
    assert.deepEqual(first.groups.picks.map(r => data.proofs[r[2]][0]), picks);
    assert.ok(first.groups.picks.every(r => r[2] < data.size));
    assert.ok(data.methods.every(m => Object.hasOwn(origins, m)));
    assert.equal(data.pairs.length, 202);
    assert.equal(data.rows.filter(r => r[3] === 1).length, 10411);
    assert.equal(data.rows.filter(r => r[3] === 2).length, 8);
    assert.equal(full.search("GJ000632").results[0][0], 0x100518);
    assert.equal(full.search("MJ090014").results[0][0], 0x1b001);
    assert.equal(full.search("U+7CA4 U+E0103").results[0][3], 2);
    assert.equal(full.search("U+4E42").results[0][3], "MJ006372");
  });
  test("every ID, scalar, variant and combining alias resolves", () => {
    for (const row of data.rows) assert.equal(full.search(code(row)).results[0], row);
    for (const [label] of data.proofs) {
      const row = full.search(label).results[0];
      assert.equal(data.proofs[row[2]][0], label);
    }
    for (const [a,b,pup] of data.pairs) assert.equal(full.search(String.fromCodePoint(a,b)).results[0][0], pup);
  });
  test("every changed Sans glyph has one complete cell for all its aliases", () => {
    assert.equal(data.haraiVersion, "0.005");
    assert.equal(full.edits.size, 20571);
    const labels = full.groups.harai.map(r => data.proofs[r[2]][0]);
    assert.deepEqual(labels.slice(0, 3), ["GJ000089", "MJ021790", "GJ000012"]);
    assert.equal(labels.filter(label => label.startsWith("GJ")).length, 598);
    assert.equal(data.harai.flatMap(row => row[1]).length, 34872 + 173);
    assert.equal(data.harai.filter(row => row.length > 2 && row[2] !== "横画").length, 173);
    for (const group of ["changes", "cursive", "kana", "marks", "sans"]) {
      assert.ok(full.groups[group].every(row => !full.edits.has(row[2])));
    }
    assert.ok(read("data/NOTICE-0.005.txt").includes("Study Sans 0.005"));
    for (let start = 0; start < data.harai.length; start += data.size) {
      const sheet = read("data/h" + start / data.size + ".svg");
      const rows = sheet.split('<g id="r').slice(1);
      assert.equal(rows.length, Math.min(data.size, data.harai.length - start));
      for (const [offset, group] of rows.entries()) {
        const index = start + offset;
        const [ids, tips] = data.harai[index];
        assert.equal(full.groups.harai[index][2], ids[0]);
        assert.ok(ids.every(id => full.edits.get(id).index === index));
        assert.ok(tips.length && tips.every(t => t.length === 2 && t.every(Number.isInteger)));
        assert.ok(group.startsWith(offset + '" '));
        assert.equal(group.split("<path ").length, 2);
        assert.match(group, /<path transform="translate\(0 3605\) scale\(1 -1\)" d="M/);
        assert.doesNotMatch(group, /NaN|Infinity/);
      }
    }
  });
  test("0.010 has a separate SVG and a 3-face pixel sheet for each of its 19 new drawings", () => {
    assert.equal(data.contoursVersion, "0.010");
    assert.ok(read("data/NOTICE-0.010.txt").includes("Study Sans 0.010"));
    const labels = full.groups.contours.map(r => data.proofs[r[2]][0]);
    assert.deepEqual(full.groups.crossings, full.groups.contours.slice(0, 6));
    assert.deepEqual(labels.slice(0, 6), [
      "GJ001820", "GJ006451", "GJ006643", "GJ007850", "GJ006628", "GJ007843",
    ]);
    assert.equal(new Set(labels).size, 19);
    assert.deepEqual(data.contoursPixels, { ...data.strokesPixels, prefix: "v-" });
    const { sizes, shifts, pad, prefix } = data.contoursPixels;
    const side = (Math.max(...sizes) + 2 * pad) * shifts.length;
    const cells = read("data/v0.svg").split('<g id="r').slice(1);
    assert.equal(cells.length, labels.length);
    for (const [index, [id, tips, note, flags, priority]] of data.contours.entries()) {
      const label = labels[index];
      assert.equal(full.search(label).results[0][2], id);
      assert.equal(data.methods[data.proofs[id][2]], "gj-proof");
      assert.equal(full.strokes.has(id) || full.spacing.has(id) || full.contacts.has(id), false);
      assert.deepEqual(full.contours.get(id), { index, tips, note, flags, priority });
      assert.equal(flags, 0);
      assert.equal(priority, index < 6);
      assert.ok(note && tips.length && tips.every(p => p.length === 2 && p.every(Number.isInteger)));
      assert.equal(pixelRevision(full, id, "strokes"), "");
      assert.equal(pixelRevision(full, id, ""), "contours");
      assert.ok(cells[index].startsWith(index + '" '));
      assert.match(cells[index], /<path transform="translate\(0 3605\) scale\(1 -1\)" d="M/);
      assert.doesNotMatch(cells[index], /NaN|Infinity/);
      const png = readFileSync(new URL("data/" + prefix + label + ".png", base));
      assert.equal(png.subarray(1, 4).toString(), "PNG");
      assert.equal(png.readUInt32BE(16), side * 3);
      assert.equal(png.readUInt32BE(20), side * sizes.length);
    }
  });
  test("the 33 saved 0.009 revisions have matching SVG and pixel samples", () => {
    assert.equal(data.strokesVersion, "0.009");
    assert.ok(read("data/NOTICE-0.009.txt").includes("Study Sans 0.009"));
    const labels = full.groups.strokes.map(r => data.proofs[r[2]][0]);
    assert.equal(new Set(labels).size, 33);
    assert.deepEqual(labels.slice(0, 4), ["GJ000255", "GJ000407", "GJ006342", "GJ005501"]);
    assert.deepEqual(full.groups.strokes, [...full.groups.anchors, ...full.groups.ink, ...full.groups.counter]);
    const { sizes, shifts, pad } = data.strokesPixels;
    assert.deepEqual(sizes, [16, 20, 24, 25, 26, 27, 28, 32, 40]);
    assert.deepEqual(shifts, [0, 16, 32, 48]);
    const height = (Math.max(...sizes) + 2 * pad) * shifts.length;
    const flagged = new Set(full.groups.check.map(r => r[2]));
    const warnings = {};
    const svg = read("data/p0.svg").split('<g id="r').slice(1);
    assert.equal(svg.length, 33);
    for (const [index, [id, tips, note, flags, group]] of data.strokes.entries()) {
      const label = labels[index];
      assert.equal(full.search(label).results[0][2], id);
      assert.equal(data.methods[data.proofs[id][2]], "gj-proof");
      assert.equal(full.spacing.has(id) || full.contacts.has(id), false);
      assert.deepEqual(full.strokes.get(id), { index, tips, note, flags, group });
      assert.ok(note && tips.length && tips.every(p => p.length === 2 && p.every(Number.isInteger)));
      assert.equal(flagged.has(id), !!flags);
      if (flags) warnings[label] = flags;
      assert.ok(svg[index].startsWith(index + '" '));
      assert.match(svg[index], /<path transform="translate\(0 3605\) scale\(1 -1\)" d="M/);
      assert.doesNotMatch(svg[index], /NaN|Infinity/);
      const png = readFileSync(new URL("data/" + label + ".png", base));
      assert.equal(png.subarray(1, 4).toString(), "PNG");
      assert.equal(png.readUInt32BE(16), height * 3);
      assert.equal(png.readUInt32BE(20), height * sizes.length);
    }
    assert.deepEqual(warnings, { GJ000407: 8, GJ004515: 8 });
  });
  test("0.008 has 55 new drawings and 58 revisions to the preceding contact proof", () => {
    assert.equal(data.spacingVersion, "0.008");
    assert.ok(read("data/NOTICE-0.008.txt").includes("Study Sans 0.008"));
    const labels = rows => rows.map(r => data.proofs[r[2]][0]);
    const changed = labels(full.groups.spacing);
    assert.equal(data.spacing.length, new Set(changed).size);
    assert.deepEqual(changed.slice(0, 3), ["GJ007466", "GJ000539", "GJ007634"]);
    assert.deepEqual(full.groups.dense, full.groups.crowded.slice(0, 20));
    assert.deepEqual(full.groups.spacing, [...full.groups.crowded, ...full.groups.smalltype, ...full.groups.weight, ...full.groups.fine]);
    assert.deepEqual(labels(full.groups.smalltype), ["GJ000224", "GJ000495", "GJ003537", "GJ006455", "GJ007180"]);
    const flagged = new Set(full.groups.check.map(r => r[2]));
    const warnings = {};
    for (let start = 0; start < data.spacing.length; start += data.size) {
      const sheet = read("data/s" + start / data.size + ".svg");
      const rows = sheet.split('<g id="r').slice(1);
      assert.equal(rows.length, Math.min(data.size, data.spacing.length - start));
      for (const [offset, cell] of rows.entries()) {
        const index = start + offset;
        const [id, tips, note, flags, group] = data.spacing[index];
        assert.equal(full.groups.spacing[index][2], id);
        assert.equal(full.search(changed[index]).results[0][2], id);
        assert.equal(data.methods[data.proofs[id][2]], "gj-proof");
        assert.equal(data.proofs[id][3] & 3, 0);
        assert.deepEqual(full.spacing.get(id), { index, tips, note, flags, group });
        assert.equal(full.contacts.has(id), ["smalltype", "weight", "fine"].includes(group));
        assert.equal(flagged.has(id), !!flags);
        if (flags) warnings[changed[index]] = flags;
        assert.ok(tips.length && tips.every(t => t.length === 2 &&
          t.every(x => Number.isInteger(x) && x >= 0 && x <= 1000)));
        assert.ok(note && cell.startsWith(offset + '" '));
        assert.equal(cell.split("<path ").length, 2);
        assert.match(cell, /<path transform="translate\(0 3605\) scale\(1 -1\)" d="M/);
        assert.doesNotMatch(cell, /NaN|Infinity/);
      }
    }
    assert.deepEqual(warnings, { GJ000539: 16, GJ007395: 16, GJ006455: 16, GJ007422: 8, GJ003803: 8, GJ008604: 16 });
  });
  test("0.007 drawings, priorities and the five counter warnings refer to the saved GJ cells", () => {
    assert.equal(data.contactsVersion, "0.007");
    assert.ok(read("data/NOTICE-0.007.txt").includes("Study Sans 0.007"));
    const labels = full.groups.contacts.map(r => data.proofs[r[2]][0]);
    assert.deepEqual(labels.slice(0, 4), ["GJ006625", "GJ006623", "GJ003192", "GJ005987"]);
    assert.equal(data.contacts.length, new Set(labels).size);
    assert.equal(data.contacts.filter(([id]) => full.edits.has(id)).length, 34);
    assert.equal(data.contacts.filter(([id]) => full.joins.has(id)).length, 12);
    const flagged = new Set(full.groups.check.map(r => r[2]));
    const warnings = {}, priorityIDs = [];
    for (let start = 0; start < data.contacts.length; start += data.size) {
      const sheet = read("data/c" + start / data.size + ".svg");
      const rows = sheet.split('<g id="r').slice(1);
      assert.equal(rows.length, Math.min(data.size, data.contacts.length - start));
      for (const [offset, group] of rows.entries()) {
        const index = start + offset;
        const [id, tips, note, flags, priority] = data.contacts[index];
        assert.equal(full.groups.contacts[index][2], id);
        assert.equal(full.search(labels[index]).results[0][2], id);
        assert.equal(data.methods[data.proofs[id][2]], "gj-proof");
        assert.equal(data.proofs[id][3] & 3, 0);
        assert.deepEqual(full.contacts.get(id), { index, tips, note, flags, priority });
        if (priority) {
          assert.equal(full.joins.get(id)?.flags ?? data.proofs[id][3], 0);
          priorityIDs.push(id);
        }
        if (flags) warnings[labels[index]] = flags;
        assert.equal(flagged.has(id), !!(full.strokes.get(id)?.flags ?? full.spacing.get(id)?.flags ?? flags));
        assert.ok(tips.length && tips.every(t => t.length === 2 &&
          t.every(x => Number.isInteger(x) && x >= 0 && x <= 1000)));
        assert.ok(note && group.startsWith(offset + '" '));
        assert.equal(group.split("<path ").length, 2);
        assert.match(group, /<path transform="translate\(0 3605\) scale\(1 -1\)" d="M/);
        assert.doesNotMatch(group, /NaN|Infinity/);
      }
    }
    assert.deepEqual(warnings, { GJ003082: 8, GJ003803: 8, GJ006455: 16, GJ007422: 8, GJ008604: 16 });
    assert.deepEqual(full.groups.priority.map(r => r[2]), priorityIDs);
  });
  test("GJ join sheets match each reviewed code and refresh only its own warnings", () => {
    assert.equal(data.joinsVersion, "0.006");
    assert.ok(read("data/NOTICE-0.006.txt").includes("Study Sans 0.006"));
    const labels = full.groups.joins.map(r => data.proofs[r[2]][0]);
    assert.equal(new Set(labels).size, 170);
    assert.deepEqual(labels.slice(0, 4), ["GJ000255", "GJ000407", "GJ002668", "GJ007161"]);
    assert.equal(data.joins.filter(([id]) => full.edits.has(id)).length, 92);
    assert.equal(data.joins.slice(9).flatMap(r => r[1]).length, 284);
    assert.equal(data.joins[0][3], 0);
    assert.equal(data.joins[1][3], 8);
    const flagged = new Set(full.groups.check.map(r => r[2]));
    for (let start = 0; start < data.joins.length; start += data.size) {
      const sheet = read("data/j" + start / data.size + ".svg");
      const rows = sheet.split('<g id="r').slice(1);
      assert.equal(rows.length, Math.min(data.size, data.joins.length - start));
      for (const [offset, group] of rows.entries()) {
        const index = start + offset;
        const [id, tips, note, flags] = data.joins[index];
        assert.equal(full.groups.joins[index][2], id);
        assert.equal(full.search(labels[index]).results[0][2], id);
        assert.equal(data.methods[data.proofs[id][2]], "gj-proof");
        assert.equal(data.proofs[id][3] & 3, 0);
        assert.equal(flags & ~data.proofs[id][3], 0);
        assert.equal(flagged.has(id), !!(full.strokes.get(id)?.flags ?? full.spacing.get(id)?.flags ?? full.contacts.get(id)?.flags ?? flags));
        assert.deepEqual(full.joins.get(id), { index, tips, note, flags });
        assert.ok(tips.length && tips.every(t => t.length === 2 &&
          t.every(x => Number.isInteger(x) && x >= 0 && x <= 1000)));
        assert.ok(note && group.startsWith(offset + '" '));
        assert.equal(group.split("<path ").length, 2);
        assert.match(group, /<path transform="translate\(0 3605\) scale\(1 -1\)" d="M/);
        assert.doesNotMatch(group, /NaN|Infinity/);
      }
    }
  });
  test("every SVG row contains three valid cells plus a fourth only for changed defaults", () => {
    const exceptions = new Set(full.groups.defaults.map(r => r[2]));
    const blank = [];
    for (let start = 0; start < data.proofs.length; start += data.size) {
      const svg = read("data/" + start / data.size + ".svg");
      const rows = svg.split('<g id="r').slice(1);
      assert.equal(rows.length, Math.min(data.size, data.proofs.length - start));
      for (const [j, group] of rows.entries()) {
        const id = start + j;
        assert.ok(group.startsWith(j + '" '));
        const cells = Array.from(group.matchAll(/<path transform="[^"]+" d="([^"]*)"/g), m => m[1]);
        assert.equal(cells.length, exceptions.has(id) ? 4 : 3);
        if (!cells[0]) blank.push(data.proofs[id][0]);
        assert.ok(cells.every(d => !cells[0] ? !d : d.startsWith("M") && !/NaN|Infinity/.test(d)));
      }
    }
    assert.deepEqual(blank, ["AJ1", "AJ231", "AJ633", "AJ15444", "AJ15445", "AJ15446", "AJ15447", "AJ15448"]);
  });
}
