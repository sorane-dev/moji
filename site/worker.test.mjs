import assert from "node:assert/strict";
import { test } from "node:test";
import worker from "./worker.mjs";

const environment = { VERSION_METADATA: { tag: "test-revision", id: "test-version" } };

function fetch(path, method = "GET") {
  return worker.fetch(new Request(`https://moji.sorane.dev${path}`, { method }), environment);
}

test("legacy gjs redirects have been removed after cutover", () => {
  for (const path of [
    "/datasets/variant-clusters",
    "/datasets/variant-clusters/dict20261129d/full/NOTICE.md?download=1",
    "/kage-drafts",
    "/kage-drafts/",
  ]) {
    const response = fetch(path);
    assert.equal(response.status, 404);
  }
});

test("the existing health endpoint still reports the deployed revision", async () => {
  const response = fetch("/_moji/health");
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { revision: "test-revision", version: "test-version" });
});

test("Bunsen font routes keep compare subsets and proxy only the four v0.24 audit fonts", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url) => {
    calls.push(String(url));
    return new Response("font", { headers: { "Content-Type": "application/octet-stream" } });
  };
  try {
    for (const name of [
      "BunsenMincho-MJ-VF.woff2",
      "BunsenMincho-GJ-VF.woff2",
      "BunsenGothic-MJ-VF.woff2",
      "BunsenGothic-GJ-VF.woff2",
    ]) {
      const response = await fetch(`/bunsen/audit/fonts/${name}`);
      assert.equal(response.status, 200);
      assert.equal(response.headers.get("content-type"), "font/woff2");
      assert.equal(await response.text(), "font");
      assert.equal(calls.at(-1), `https://github.com/sorane-dev/moji/releases/download/bunsen-v0.24.0/${name}`);
    }
    assert.equal((await fetch("/bunsen/audit/fonts/other.woff2")).status, 404);
    const compare = await fetch("/bunsen/compare/woff2/mincho-mj-004.woff2");
    assert.equal(compare.status, 200);
    assert.equal(calls.at(-1), "https://github.com/sorane-dev/moji/releases/download/bunsen-v0.20.0/mincho-mj-004.woff2");
    assert.equal((await fetch("/bunsen/compare/woff2/other.woff2")).status, 404);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("the search service receives only the intended paths with the original URL", async () => {
  const SEARCH = { fetch: request => new Response(request.url) };
  for (const path of [
    "/search?q=%E5%A3%B9",
    "/search/style.css",
    "/check?text=%E8%91%9B",
    "/radicals?stroke=4",
    "/components?elements=MJ006357",
    "/handwriting",
    "/hentaigana?sound=%E3%81%88",
    "/codemap",
    "/internals",
    "/api/v1/search?q=GJ000001",
    "/api/v1/check?text=%E8%91%9B",
    "/api/v1/suggest?q=%E3%81%8B%E3%82%93",
    "/api/v1/radicals?stroke=4",
    "/api/v1/codemap/blocks/1",
    "/api/v1/diff?q=%E6%96%8E",
    "/api/v1/shrinkmaps/%E8%91%9B",
    "/api/v1/versions",
    "/api/v1/stats",
    "/api/v1/search/reading?q=%E3%81%8B%E3%82%93&charset=joyo",
    "/api/v1/search/ids?q=%E2%BF%B0",
    "/api/v1/components/MJ006357/characters",
    "/api/v1/graph/variants?id=U%2B58F9",
    "/api/v1/graph/path?from=%E5%A3%B9&to=%E5%A3%B1",
    "/api/v1/claims/1",
    "/api/v1/characters/U%2B58F9",
    "/api/v1/radicals/search?q=%E3%81%95%E3%82%93%E3%81%9A%E3%81%84",
    "/api/v1/ivd/collections",
    "/api/v1/variants/U%2B58F9/edges",
    "/api/v1/hentaigana?sound=%E3%81%88",
    "/api/v1/codemap/coverage",
    "/api/v1/tables",
    "/api/v1/query?sql=SELECT%201",
    "/char/GJ000001",
    "/sitemap.xml",
    "/sitemap/1.xml",
  ]) {
    const url = `https://moji.sorane.dev${path}`;
    const response = await worker.fetch(new Request(url), { ...environment, SEARCH });
    assert.equal(await response.text(), url);
  }
  const mcpRes = await worker.fetch(
    new Request("https://moji.sorane.dev/mcp/search", { method: "POST", body: "{}" }),
    { ...environment, SEARCH },
  );
  assert.equal(await mcpRes.text(), "https://moji.sorane.dev/mcp/search");
  assert.equal((await fetch("/mcp/reviews", "POST")).status, 503);
  assert.equal(fetch("/search").status, 404);
  assert.equal(worker.fetch(new Request("https://moji.sorane.dev/search-other"), { ...environment, SEARCH }).status, 404);
  assert.equal(worker.fetch(new Request("https://moji.sorane.dev/api/v2/search"), { ...environment, SEARCH }).status, 404);
});

test("blocked AI crawlers and SEO scrapers get 403 without hitting SEARCH", async () => {
  let called = 0;
  const SEARCH = {
    fetch: () => {
      called += 1;
      return new Response("ok");
    },
  };
  for (const ua of ["Mozilla/5.0 (compatible; GPTBot/1.0)", "ClaudeBot/1.0", "Bytespider", "AhrefsBot/7.0"]) {
    const res = await worker.fetch(
      new Request("https://moji.sorane.dev/char/GJ000001", { headers: { "user-agent": ua } }),
      { ...environment, SEARCH },
    );
    assert.equal(res.status, 403);
    assert.equal(res.headers.get("Cache-Control"), "no-store");
    assert.equal(res.headers.get("X-Robots-Tag"), "noindex");
  }
  assert.equal(called, 0);

  // curl and normal browsers/search engines pass through.
  for (const ua of ["curl/8.7.1", "Mozilla/5.0 Googlebot/2.1", "Mozilla/5.0"]) {
    const res = await worker.fetch(
      new Request("https://moji.sorane.dev/char/GJ000001", { headers: { "user-agent": ua } }),
      { ...environment, SEARCH },
    );
    assert.equal(res.status, 200);
  }
  assert.equal(called, 3);
});

test("rate limiting returns 429 on cache miss when limiter rejects", async () => {
  let searchCalls = 0;
  const seenKeys = [];
  const SEARCH = {
    fetch: () => {
      searchCalls += 1;
      return new Response("ok");
    },
  };
  const RL_CHAR = {
    limit: async ({ key }) => {
      seenKeys.push(key);
      return { success: false };
    },
  };
  const res = await worker.fetch(
    new Request("https://moji.sorane.dev/char/GJ000001", {
      headers: { "cf-connecting-ip": "203.0.113.7" },
    }),
    { ...environment, SEARCH, RL_CHAR },
  );
  assert.equal(res.status, 429);
  assert.equal(res.headers.get("Retry-After"), "60");
  assert.equal(searchCalls, 0);
  assert.deepEqual(seenKeys, ["203.0.113.7"]);
});

test("edge cache HIT bypasses both SEARCH and rate limiter", async () => {
  const store = new Map();
  const prevCaches = globalThis.caches;
  globalThis.caches = {
    default: {
      match: async req => store.get(req.url)?.clone() ?? undefined,
      put: async (req, res) => { store.set(req.url, res.clone()); },
    },
  };
  try {
    let searchCalls = 0;
    let limitCalls = 0;
    const SEARCH = {
      fetch: () => {
        searchCalls += 1;
        return new Response("cached-body", {
          headers: { "Cache-Control": "public, max-age=3600, s-maxage=86400" },
        });
      },
    };
    const RL_CHAR = {
      limit: async () => {
        limitCalls += 1;
        return { success: true };
      },
    };
    const first = await worker.fetch(
      new Request("https://moji.sorane.dev/char/GJ000001"),
      { ...environment, SEARCH, RL_CHAR },
    );
    assert.equal(await first.text(), "cached-body");
    assert.equal(searchCalls, 1);
    assert.equal(limitCalls, 1);

    const second = await worker.fetch(
      new Request("https://moji.sorane.dev/char/GJ000001"),
      { ...environment, SEARCH, RL_CHAR },
    );
    assert.equal(await second.text(), "cached-body");
    assert.equal(searchCalls, 1);
    assert.equal(limitCalls, 1);

    // Non-cacheable path must bypass cache.
    await worker.fetch(
      new Request("https://moji.sorane.dev/api/v1/query?sql=SELECT%201"),
      { ...environment, SEARCH, RL_SEARCH: RL_CHAR },
    );
    assert.equal(searchCalls, 2);
    assert.equal(limitCalls, 2);
  } finally {
    globalThis.caches = prevCaches;
  }
});

test("the search gateway does not route editorial requests", () => {
  const url = "http://127.0.0.1:8874/editorial/propose";
  const request = new Request(url, { method: "POST" });
  const SEARCH = { fetch: forwarded => Response.json([forwarded.url, forwarded.method]) };
  assert.equal(worker.fetch(request, { ...environment, SEARCH }).status, 404);
});

test("/bunsenbako redirects to /kage-editor/ preserving query parameters", () => {
  for (const [path, expected] of [
    ["/bunsenbako", "/kage-editor/"],
    ["/bunsenbako/", "/kage-editor/"],
    ["/bunsenbako/?gj=GJ008905", "/kage-editor/?gj=GJ008905"],
  ]) {
    const response = fetch(path);
    assert.equal(response.status, 302);
    assert.equal(response.headers.get("Location"), expected);
  }
});

test("POST /check and POST /api/v1/check forward to SEARCH without caching", async () => {
  const seen = [];
  const store = new Map();
  const prevCaches = globalThis.caches;
  globalThis.caches = {
    default: {
      match: async req => store.get(req.url)?.clone() ?? undefined,
      put: async (req, res) => { store.set(req.url, res.clone()); },
    },
  };
  try {
    const SEARCH = {
      fetch: async request => {
        seen.push(`${request.method} ${request.url}`);
        return new Response("ok", { headers: { "Cache-Control": "public, max-age=300" } });
      },
    };
    const r1 = await worker.fetch(
      new Request("https://moji.sorane.dev/check", {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: "text=%E8%91%9B",
      }),
      { ...environment, SEARCH },
    );
    const r2 = await worker.fetch(
      new Request("https://moji.sorane.dev/api/v1/check", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: "葛" }),
      }),
      { ...environment, SEARCH },
    );
    assert.equal(r1.status, 200);
    assert.equal(r2.status, 200);
    assert.deepEqual(seen, [
      "POST https://moji.sorane.dev/check",
      "POST https://moji.sorane.dev/api/v1/check",
    ]);
    assert.equal(store.size, 0);
  } finally {
    globalThis.caches = prevCaches;
  }
});
