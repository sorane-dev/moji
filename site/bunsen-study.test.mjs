import { strict as assert } from "node:assert";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import {
  code, createCatalog, inkMargins, origins, picks, readState, writeState,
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
  assert.equal(readState("#harai").harai, true);
  assert.equal(readState("#group=harai&harai=0").harai, false);
  assert.equal(readState("#group=changes&mark=1").mark, false);
  for (const hash of ["#harai", "#group=harai&harai=0", "#q=GJ89&harai=1&mark=1&overlay=1&view=pair"]) {
    const state = readState(hash);
    assert.deepEqual(readState(writeState(state)), state);
  }
});
test("page runs without local fonts, inline scripting or local HTML injection", () => {
  const html = read("index.html");
  assert.match(read("../index.html"), /href="study\/index.html"/);
  assert.match(read("../../index.html"), /href="\/bunsen\/study\/"/);
  assert.match(html, /IPAmj明朝/);
  assert.match(html, /GJ追加明朝/);
  assert.doesNotMatch(html, /<style| on\w+=| style=|<script[^>]*>\s*\S[^<]+<\/script>/i);
  assert.doesNotMatch(read("study.mjs"), /innerHTML|insertAdjacentHTML|document\.write\(/);
  assert.doesNotMatch(read("study.css"), /@font-face/);
});

if (process.env.TEST_STUDY_DATA === "1") {
  const data = JSON.parse(read("data/index.json"));
  const full = createCatalog(data);
  const first = createCatalog(JSON.parse(read("data/first.json")));
  test("complete search index and first page agree", () => {
    assert.deepEqual(Object.fromEntries(Object.entries(full.groups).map(([k,v]) => [k, v.length])), {
      picks: 6, harai: 20528, changes: 9, kana: 286, cursive: 161, marks: 177, sans: 489, serif: 549,
      check: 93, gj: 9420, mj: 64992, variants: 11482, defaults: 122,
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
