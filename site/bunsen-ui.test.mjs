import assert from "node:assert/strict";
import { test } from "node:test";
import {
  BUNSEN_FONT_FAMILY,
  chunkGlyphs,
  collectGlyphs,
  loadBunsenGlyphs,
  splitGlyphTokens,
} from "./public/search/bunsen-font.mjs";
import {
  edgeKindClass,
  edgeKindLabel,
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

test("loadBunsenGlyphs fetches WOFF2 subsets and registers FontFace", async () => {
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
  const result = await loadBunsenGlyphs(fakeRoot, {
    skipCache: true,
    FontFace: MockFontFace,
    fonts: { add: (face) => added.push(face) },
    fetchImpl: async (url) => {
      calls.push(url);
      return new Response(new Uint8Array([0x77, 0x4f, 0x46, 0x32]), {
        status: 200,
        headers: { "Content-Type": "font/woff2" },
      });
    },
  });

  assert.deepEqual(result, { requested: 2, loadedChunks: 1 });
  assert.equal(calls.length, 1);
  assert.ok(calls[0].startsWith("/api/v1/font/subset?text="));
  assert.equal(added.length, 1);
  assert.equal(added[0].family, BUNSEN_FONT_FAMILY);
  assert.equal(added[0].loaded, true);
});

test("variant-graph metadata and force layout produce finite bounded positions", () => {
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
    { from: "U+9F4B", to: "U+658E" },
    { from: "GJ009142", to: "U+9F4B" },
  ];
  const laid = runForceLayout(nodes, edges, 600, 360, 80);
  assert.equal(laid.length, 3);
  for (const n of laid) {
    assert.ok(Number.isFinite(n.x) && n.x >= 36 && n.x <= 564);
    assert.ok(Number.isFinite(n.y) && n.y >= 36 && n.y <= 324);
  }
});
