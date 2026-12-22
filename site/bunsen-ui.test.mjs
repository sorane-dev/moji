import assert from "node:assert/strict";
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

