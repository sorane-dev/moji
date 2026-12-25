import assert from "node:assert/strict";
import { readFileSync, statSync } from "node:fs";
import { test } from "node:test";
import {
  BUNSEN_FONT_FAMILY,
  BUNSEN_GOTHIC_FAMILY,
  chunkGlyphs,
  collectGlyphs,
  loadBunsenGlyphs,
  splitGlyphTokens,
} from "./public/search/bunsen-font.mjs";
import { applyGlyphFont } from "./public/search/char-actions.mjs";
import {
  edgeKindClass,
  edgeKindLabel,
  filterGraphBySources,
  formatPathExplanation,
  runForceLayout,
  sourceLabel,
} from "./public/search/variant-graph.mjs";

test("splitGlyphTokens pairs IVS variation selectors with base codepoints", () => {
  assert.deepEqual(splitGlyphTokens("斎\u{36A2}\u{E0100}\u{100000}"), [
    "斎",
    "\u{36A2}\u{E0100}",
    "\u{100000}",
  ]);
  assert.deepEqual(splitGlyphTokens("\u{E0100}斎"), ["斎"]);
  assert.deepEqual(splitGlyphTokens(""), []);
});

test("collectGlyphs deduplicates tokens and chunkGlyphs splits at bound", () => {
  const fakeRoot = {
    querySelectorAll() {
      return [
        { getAttribute: () => "斎\u{100000}" },
        { getAttribute: () => "斎\u{36A2}\u{E0100}" },
      ];
    },
  };
  const glyphs = collectGlyphs(fakeRoot);
  assert.deepEqual(glyphs, ["斎", "\u{100000}", "\u{36A2}\u{E0100}"]);
  assert.deepEqual(chunkGlyphs(glyphs, 2), [
    ["斎", "\u{100000}"],
    ["\u{36A2}\u{E0100}"],
  ]);
});

test("loadBunsenGlyphs fetches WOFF2 subsets and registers FontFace for Mincho and Gothic", async () => {
  const calls = [];
  const added = [];
  class MockFontFace {
    constructor(family, source, descriptors) {
      this.family = family;
      this.source = source;
      this.descriptors = descriptors;
      this.loaded = false;
    }
    async load() {
      this.loaded = true;
      return this;
    }
  }
  const fakeRoot = {
    querySelectorAll() {
      return [{ getAttribute: () => "\u{100000}\u{658E}" }];
    },
  };
  const fetchImpl = async (url) => {
    calls.push(url);
    return new Response(new Uint8Array([0x77, 0x4f, 0x46, 0x32]), {
      status: 200,
      headers: { "Content-Type": "font/woff2" },
    });
  };
  const result = await loadBunsenGlyphs(fakeRoot, {
    skipCache: true,
    FontFace: MockFontFace,
    fonts: { add: (face) => added.push(face) },
    fetchImpl,
  });

  assert.deepEqual(result, { requested: 2, loadedChunks: 1 });
  assert.equal(calls.length, 1);
  assert.ok(calls[0].startsWith("/api/v1/font/subset?text="));
  assert.equal(added.length, 1);
  assert.equal(added[0].family, BUNSEN_FONT_FAMILY);
  assert.equal(added[0].loaded, true);

  const gothic = await loadBunsenGlyphs(fakeRoot, {
    skipCache: true,
    style: "gothic",
    FontFace: MockFontFace,
    fonts: { add: (face) => added.push(face) },
    fetchImpl,
  });
  assert.deepEqual(gothic, { requested: 2, loadedChunks: 1 });
  assert.ok(calls[1].endsWith("&style=gothic"));
  assert.equal(added[1].family, BUNSEN_GOTHIC_FAMILY);
});

test("applyGlyphFont normalizes style and sets data-glyph-font attribute", () => {
  const attrs = new Map();
  const root = { setAttribute: (k, v) => attrs.set(k, v) };
  assert.equal(applyGlyphFont("gothic", root), "gothic");
  assert.equal(attrs.get("data-glyph-font"), "gothic");
  assert.equal(applyGlyphFont("unknown", root), "mincho");
  assert.equal(attrs.get("data-glyph-font"), "mincho");
});

test("variant-graph metadata, source filters, path formatter, and force layout", () => {
  assert.equal(edgeKindClass("japanese_new_form"), "japanese_new_form");
  assert.equal(edgeKindClass("unknown_kind"), "default");
  assert.equal(edgeKindLabel("gj_substitution"), "GJ 代替変換（異体字）");
  assert.equal(sourceLabel("unicode-unihan"), "Unihan");

  const nodes = [
    { id: "U+658E", hop: 0 },
    { id: "U+9F4B", hop: 1 },
    { id: "GJ009142", hop: 2 },
  ];
  const edges = [
    { from: "U+9F4B", to: "U+658E", source_key: "unicode-unihan", kind: "japanese_new_form", directed: 1 },
    { from: "GJ009142", to: "U+9F4B", source_key: "gj-substitute-map", kind: "gj_substitution", directed: 1 },
  ];
  const filtered = filterGraphBySources({ center: "U+658E", nodes, edges }, new Set(["unicode-unihan"]));
  assert.equal(filtered.edges.length, 1);
  assert.deepEqual(filtered.nodes.map((n) => n.id), ["U+658E", "U+9F4B"]);

  const summary = formatPathExplanation({
    from: "U+58F9",
    to: "U+58F1",
    connected: true,
    separated: false,
    hops: 1,
    edges: [{ from: "U+58F9", to: "U+58F1", kind: "japanese_new_form", source_key: "joyo", directed: 1 }],
  });
  assert.ok(summary.includes("最短 1 hop"));
  assert.ok(summary.includes("常用漢字表"));

  const sepSummary = formatPathExplanation({
    from: "U+621D",
    to: "U+8CA1",
    connected: false,
    separated: true,
  });
  assert.ok(sepSummary.includes("別字として分離"));

  const laid = runForceLayout(nodes, edges, 600, 360, 80);
  assert.equal(laid.length, 3);
  for (const n of laid) {
    assert.ok(Number.isFinite(n.x) && n.x >= 36 && n.x <= 564);
    assert.ok(Number.isFinite(n.y) && n.y >= 36 && n.y <= 324);
  }
});

test("search-suggest builds bounded URLs and preserves version query parameters", async () => {
  const { buildSuggestUrl, appendVersionToHref } = await import("./public/search/search-suggest.mjs");
  assert.equal(buildSuggestUrl("   "), null);
  assert.equal(
    buildSuggestUrl("かん", "", 10),
    "/api/v1/suggest?q=%E3%81%8B%E3%82%93&limit=10",
  );
  assert.equal(
    buildSuggestUrl("85.11", "2026-12-20", 50),
    "/api/v1/suggest?q=85.11&limit=20&version=2026-12-20",
  );
  assert.equal(appendVersionToHref("/char/U%2B658E", ""), "/char/U%2B658E");
  assert.equal(
    appendVersionToHref("/char/U%2B658E", "2026-12-20"),
    "/char/U%2B658E?version=2026-12-20",
  );
  assert.equal(
    appendVersionToHref("/search?radical=85", "2026-12-20"),
    "/search?radical=85&version=2026-12-20",
  );
});


const familyBase = new URL("./public/bunsen/", import.meta.url);
const pageText = name => readFileSync(new URL(name, familyBase), "utf8");

function measurement(name) {
  const source = pageText("plates/" + name + ".js").trim();
  assert.match(source, /^window\.bunsen\w+=\{.*\};$/u);
  return JSON.parse(source.slice(source.indexOf("=") + 1, -1));
}

function checkPlate(file) {
  const size = statSync(new URL("plates/" + file, familyBase)).size;
  assert.ok(size > 0 && size < 1024 * 1024, file);
}

test("family articles link to portable, self-contained specimens", () => {
  const home = pageText("../index.html");
  assert.ok(home.includes('href="/bunsen/mark.svg"'));
  assert.ok(statSync(new URL("mark.svg", familyBase)).isFile());
  const articles = ["", "weights/", "compact/", "hints/"];
  for (const route of articles) {
    assert.ok(home.includes('href="/bunsen/' + route + '"'));
    const path = route + "index.html";
    const html = pageText(path);
    assert.equal((html.match(/<h1>/g) || []).length, 1);
    for (const [, attr, value] of html.matchAll(/(src|href)="([^"]+)"/g)) {
      if (attr === "href" && /^(https:|#)/.test(value)) continue;
      assert.doesNotMatch(value, /^(?:[a-z]+:|\/)|\.(?:otc|woff2?|ttf|otf)$/i);
      assert.ok(statSync(new URL(value, new URL(path, familyBase))).isFile(), value);
    }
  }
});

test("all 401 weight positions come from the three named families", () => {
  const { families, letters, perSheet, samples, point } = measurement("plates");
  assert.deepEqual(families.map(f => f.name), ["文選明朝", "文選KAGE明朝", "文選KAGEゴシック"]);
  for (const f of families) {
    assert.ok(pageText("index.html").includes(f.name));
    assert.match(f.sha256, /^[a-f\d]{64}$/);
    assert.equal(f.glyphs.length, letters.length);
  }
  assert.deepEqual(point.base.map((v, i) => v + point.delta[i]), [1503, 191]);
  assert.equal(samples.length, 4);
  for (const [i, c] of [...letters].entries()) {
    assert.equal(samples[i].length, 401);
    for (const row of samples[i]) {
      assert.equal(row.length, c === "口" ? 9 : 3);
      assert.ok(row.every(v => Number.isFinite(v) && v > 0));
    }
    for (let sheet = 0; sheet < Math.ceil(401 / perSheet); sheet++) {
      checkPlate("u" + c.codePointAt(0).toString(16) + "-" + sheet + ".webp");
    }
  }
});

test("the compact and hinting examples have all advertised measurements", () => {
  const { comparison, point } = measurement("probes");
  assert.deepEqual(comparison.points, [626, 145]);
  assert.equal(point.shifts.length, 3);
  assert.equal(Object.keys(comparison.iou).length, 24);
  for (const px of comparison.sizes) {
    checkPlate("comparison-" + px + ".webp");
    for (const w of comparison.weights) {
      const v = comparison.iou[px + "-" + w];
      assert.ok(v > 0 && v <= 1);
    }
  }
  const d = measurement("hints");
  assert.equal(d.eligible, 8262);
  assert.equal(d.counts["12"][2][1], d.examples.length);
  assert.equal(d.counts["16"][2][1], 0);
  for (const [i, example] of d.examples.entries()) {
    checkPlate("variant-" + i + ".png");
    for (const px of d.sizes) checkPlate("hint-" + i + "-" + px + ".png");
    assert.equal(example.stats.length, d.sizes.length * d.weights.length * 3);
    assert.deepEqual(example.stats[d.weights.indexOf(400) * 3 + 2], [0, 0]);
  }
});

test("the integer weight sweep reproduces the article's Regular measurements", () => {
  const hints = measurement("hints");
  const baseline = JSON.parse(readFileSync(
    new URL("../scripts/glyph_lab/samples/screen-variants-v0.13.0.json", import.meta.url),
    "utf8",
  ));
  assert.equal(baseline.sha256, hints.sha256);
  assert.equal(baseline.eligible, hints.eligible);
  assert.deepEqual(baseline.weights, [300, 700]);
  assert.deepEqual(Object.keys(baseline.sizes), ["12", "14", "16"]);
  for (const [px, methods] of Object.entries(baseline.sizes)) {
    for (const [mode, index] of [["native", 2], ["none", 0]]) {
      const { binary_at_400, collisions } = methods[mode];
      const regular = collisions.filter(pair => pair.weights.some(([a, b]) => a <= 400 && b >= 400));
      assert.deepEqual([binary_at_400, regular.length], hints.counts[px][index]);
      if (px === "12" && mode === "native") {
        const ids = list => list.map(pair => pair.join("/")).sort();
        assert.deepEqual(ids(regular.map(c => c.gids)), ids(hints.examples.map(c => c.ids)));
      }
    }
  }
});

test("comparison profile switches preserve historical data keys and visible names", async () => {
  const study = await import("./public/fit-gap/compare/study.mjs");
  study.useProfile("compact");
  assert.deepEqual(study.names.slice(1), ["軽量版", "v0.10", "画面版"]);
  assert.equal(study.scopes().duo[1]([0, 1, 0, "", [], "", "duo"]), true);
  study.useProfile("current");
  assert.deepEqual(study.names.slice(1), ["文選明朝", "文選KAGE明朝", "旧KAGE"]);
  assert.deepEqual(study.pair([0], "current"), [1, 2]);
  assert.equal(study.label([1], 1), "明朝2書体共通");
});
