import assert from "node:assert/strict";
import { test } from "node:test";
import {
  createMojiTools,
  getModelContext,
  registerMojiWebMcpTools,
} from "./public/search/webmcp.mjs";

const EXPECTED_TOOLS = [
  "lookup_character",
  "search_characters",
  "get_variant_graph",
  "explain_variant_path",
  "search_components",
  "search_hentaigana",
  "search_ivs",
  "get_claim_provenance",
  "get_database_stats",
  "check_text",
  "compare_publications",
];

const DECLARATIVE_TOOL_NAMES = [
  "open_character_search",
  "open_component_search",
  "open_hentaigana_search",
  "open_text_check",
];

function createMockFetch(responder = () => ({ ok: true })) {
  const calls = [];
  const fetchImpl = async (url, init) => {
    calls.push({ url: String(url), init });
    const result = await responder(String(url), init);
    if (result instanceof Response) return result;
    return Response.json(result);
  };
  return { calls, fetchImpl };
}

function createMockContext() {
  const tools = new Map();
  const waited = [];
  return {
    tools,
    waited,
    context: {
      registerTool(tool) {
        tools.set(tool.name, tool);
        return `reg:${tool.name}`;
      },
      waitForToolsUntil(promise) {
        waited.push(promise);
      },
    },
  };
}

test("getModelContext prefers document.modelContext, falls back to navigator.modelContext, else null", () => {
  const origDoc = globalThis.document;
  const origNav = globalThis.navigator;
  const setGlobal = (key, value) => {
    Object.defineProperty(globalThis, key, { value, configurable: true, writable: true });
  };

  try {
    const docCtx = { registerTool() {} };
    const navCtx = { registerTool() {} };

    setGlobal("document", { modelContext: docCtx });
    setGlobal("navigator", { modelContext: navCtx });
    assert.equal(getModelContext(), docCtx);

    setGlobal("document", {});
    setGlobal("navigator", { modelContext: navCtx });
    assert.equal(getModelContext(), navCtx);

    setGlobal("document", undefined);
    setGlobal("navigator", {});
    assert.equal(getModelContext(), null);
  } finally {
    if (origDoc === undefined) delete globalThis.document;
    else setGlobal("document", origDoc);
    if (origNav === undefined) delete globalThis.navigator;
    else setGlobal("navigator", origNav);
  }
});

test("registerMojiWebMcpTools registers all 11 read-only tools without collisions", async () => {
  const { tools, waited, context } = createMockContext();
  const { fetchImpl } = createMockFetch();
  const result = registerMojiWebMcpTools({
    context,
    fetchImpl,
    origin: "https://moji.sorane.dev",
  });

  await Promise.all(result.registrations);

  assert.equal(result.supported, true);
  assert.deepEqual(result.registered, EXPECTED_TOOLS);
  assert.equal(waited.length, EXPECTED_TOOLS.length);
  assert.equal(tools.size, EXPECTED_TOOLS.length);

  for (const name of EXPECTED_TOOLS) {
    assert.ok(!DECLARATIVE_TOOL_NAMES.includes(name), `collision with declarative ${name}`);
    const tool = tools.get(name);
    assert.equal(tool.annotations.readOnlyHint, true);
    assert.equal(tool.inputSchema.type, "object");
    assert.equal(tool.inputSchema.additionalProperties, false);
  }
});

test("registerMojiWebMcpTools is a graceful no-op when modelContext is absent", () => {
  const result = registerMojiWebMcpTools({ context: null });
  assert.deepEqual(result, { supported: false, registered: [], registrations: [] });
});

test("lookup_character encodes identifier, forwards version, and adds canonical url", async () => {
  const { calls, fetchImpl } = createMockFetch(() => ({
    identifier: { namespace: "unicode", value: "U+36A2 U+E0100" },
    relations: [],
  }));
  const [lookup] = createMojiTools({
    fetchImpl,
    origin: "https://moji.sorane.dev",
    defaultVersion: "2026-12-20",
  });

  const out = await lookup.execute({ query: "U+36A2 U+E0100", layer: "base" });
  assert.equal(
    calls[0].url,
    "https://moji.sorane.dev/api/v1/characters/U%2B36A2%20U%2BE0100?layer=base&version=2026-12-20",
  );
  assert.equal(calls[0].init.headers.Accept, "application/json");
  assert.equal(out.url, "https://moji.sorane.dev/char/U%2B36A2%20U%2BE0100");
});

test("search_characters dispatches all 8 modes to expected /api/v1 endpoints", async () => {
  const { calls, fetchImpl } = createMockFetch();
  const tools = createMojiTools({ fetchImpl, origin: "https://moji.sorane.dev" });
  const search = tools.find((t) => t.name === "search_characters");

  await search.execute({ mode: "reading", query: "さい", reading_type: "on", charset: "joyo", limit: 10 });
  await search.execute({ mode: "meaning", query: "water", offset: 5 });
  await search.execute({ mode: "stroke", stroke: 11, charset: "jisx0213" });
  await search.execute({ mode: "reading_stroke", query: "かん", stroke: 12, layer: "mj-cc-by-sa" });
  await search.execute({ mode: "dict", dict: "morohashi", query: "12345" });
  await search.execute({ mode: "code", system: "koseki", query: "123450" });
  await search.execute({ mode: "radical", radical: 85, limit: 25 });
  await search.execute({ mode: "radical_name", query: "さんずい" });

  assert.equal(calls.length, 8);
  assert.equal(
    calls[0].url,
    "https://moji.sorane.dev/api/v1/search/reading?q=%E3%81%95%E3%81%84&type=on&charset=joyo&limit=10&offset=0",
  );
  assert.equal(
    calls[1].url,
    "https://moji.sorane.dev/api/v1/search/meaning?q=water&limit=20&offset=5",
  );
  assert.equal(
    calls[2].url,
    "https://moji.sorane.dev/api/v1/search/stroke?count=11&charset=jisx0213&limit=20&offset=0",
  );
  assert.equal(
    calls[3].url,
    "https://moji.sorane.dev/api/v1/search/reading-stroke?reading=%E3%81%8B%E3%82%93&stroke=12&layer=mj-cc-by-sa&limit=20",
  );
  assert.equal(
    calls[4].url,
    "https://moji.sorane.dev/api/v1/search/dict?dict=morohashi&ref=12345&limit=20&offset=0",
  );
  assert.equal(
    calls[5].url,
    "https://moji.sorane.dev/api/v1/search/code?system=koseki&value=123450&limit=20&offset=0",
  );
  assert.equal(
    calls[6].url,
    "https://moji.sorane.dev/api/v1/radicals/85?limit=25",
  );
  assert.equal(
    calls[7].url,
    "https://moji.sorane.dev/api/v1/radicals/search?q=%E3%81%95%E3%82%93%E3%81%9A%E3%81%84",
  );
});

test("remaining tools dispatch to expected endpoints", async () => {
  const { calls, fetchImpl } = createMockFetch();
  const byName = new Map(
    createMojiTools({ fetchImpl, origin: "https://moji.sorane.dev" }).map((t) => [t.name, t]),
  );

  await byName.get("get_variant_graph").execute({ query: "斎", hops: 3, layer: "base" });
  await byName.get("explain_variant_path").execute({ from: "壹", to: "壱", hops: 4, layer: "base" });
  await byName.get("search_components").execute({ ids: "⿰氵干", exact: true, limit: 15 });
  await byName.get("search_components").execute({ elements: "MJ006357,MJ006368", scheme: "cns", offset: 10 });
  await byName.get("search_hentaigana").execute({ sound: "え", source_kanji: "衣" });
  await byName.get("search_ivs").execute({ query: "MJ000583", limit: 5 });
  await byName.get("search_ivs").execute({});
  await byName.get("get_claim_provenance").execute({ claim_id: 42 });
  await byName.get("get_database_stats").execute({ layer: "base", version: "2026-12-20" });
  await byName.get("check_text").execute({ text: "葛飾髙橋", layer: "base", version: "2026-12-20" });
  await byName.get("compare_publications").execute({ query: "斎", from: "v1", to: "v2" });
  await byName.get("search_characters").execute({ mode: "stroke", stroke_min: 10, stroke_max: 12, charset: "joyo" });
  await byName.get("search_characters").execute({ mode: "radical", radical: 85, stroke: 11, residual: true });
  await byName.get("search_characters").execute({ mode: "auto", query: "85.11", charset: "joyo" });

  assert.equal(
    calls[0].url,
    "https://moji.sorane.dev/api/v1/graph/variants?id=%E6%96%8E&hops=3&layer=base",
  );
  assert.equal(
    calls[1].url,
    "https://moji.sorane.dev/api/v1/graph/path?from=%E5%A3%B9&to=%E5%A3%B1&hops=4&layer=base",
  );
  assert.equal(
    calls[2].url,
    "https://moji.sorane.dev/api/v1/search/ids?q=%E2%BF%B0%E6%B0%B5%E5%B9%B2&match=exact&limit=15",
  );
  assert.equal(
    calls[3].url,
    "https://moji.sorane.dev/api/v1/components/MJ006357%2CMJ006368/characters?scheme=cns&limit=30&offset=10",
  );
  assert.equal(
    calls[4].url,
    "https://moji.sorane.dev/api/v1/hentaigana?sound=%E3%81%88&source_kanji=%E8%A1%A3",
  );
  assert.equal(
    calls[5].url,
    "https://moji.sorane.dev/api/v1/ivd/search?q=MJ000583&limit=5",
  );
  assert.equal(calls[6].url, "https://moji.sorane.dev/api/v1/ivd/collections");
  assert.equal(calls[7].url, "https://moji.sorane.dev/api/v1/claims/42");
  assert.equal(
    calls[8].url,
    "https://moji.sorane.dev/api/v1/stats?layer=base&version=2026-12-20",
  );
  assert.equal(
    calls[9].url,
    "https://moji.sorane.dev/api/v1/check?text=%E8%91%9B%E9%A3%BE%E9%AB%99%E6%A9%8B&layer=base&version=2026-12-20",
  );
  assert.equal(
    calls[10].url,
    "https://moji.sorane.dev/api/v1/diff?q=%E6%96%8E&from=v1&to=v2",
  );
  assert.equal(
    calls[11].url,
    "https://moji.sorane.dev/api/v1/search/stroke?min=10&max=12&charset=joyo&limit=20&offset=0",
  );
  assert.equal(
    calls[12].url,
    "https://moji.sorane.dev/api/v1/radicals/85?stroke=11&residual=1&limit=20",
  );
  assert.equal(
    calls[13].url,
    "https://moji.sorane.dev/api/v1/search?q=85.11&auto=1&charset=joyo&limit=20&offset=0",
  );
});

test("tools reject invalid inputs, propagate HTTP errors, and respect AbortSignal", async () => {
  const { fetchImpl } = createMockFetch((url) => {
    if (url.includes("missing")) {
      return new Response("Not found", { status: 404, statusText: "Not Found" });
    }
    return { ok: true };
  });
  const byName = new Map(
    createMojiTools({ fetchImpl, origin: "https://moji.sorane.dev" }).map((t) => [t.name, t]),
  );

  await assert.rejects(
    () => byName.get("lookup_character").execute({ query: "斎", extra: true }),
    /Unexpected parameter: extra/,
  );
  await assert.rejects(
    () => byName.get("lookup_character").execute({ query: "   " }),
    /non-empty string/,
  );
  await assert.rejects(
    () => byName.get("search_characters").execute({ mode: "bogus" }),
    /mode must be one of/,
  );
  await assert.rejects(
    () => byName.get("search_characters").execute({ mode: "stroke", stroke: 99 }),
    /between 1 and 64/,
  );
  await assert.rejects(
    () => byName.get("search_characters").execute({ mode: "code" }),
    /system or charset is required/,
  );
  await assert.rejects(
    () => byName.get("search_components").execute({}),
    /Either ids or elements is required/,
  );
  await assert.rejects(
    () => byName.get("get_claim_provenance").execute({ claim_id: 0 }),
    /between 1 and/,
  );
  await assert.rejects(
    () => byName.get("lookup_character").execute({ query: "missing" }),
    /moji API request failed \(404 Not Found\): Not found/,
  );

  const controller = new AbortController();
  controller.abort(new Error("cancelled"));
  await assert.rejects(
    () => byName.get("get_database_stats").execute({}, { signal: controller.signal }),
    /cancelled/,
  );
});
