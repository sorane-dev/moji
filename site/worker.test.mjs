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
    const response = worker.fetch(new Request(url), { ...environment, SEARCH });
    assert.equal(await response.text(), url);
  }
  const mcpRes = worker.fetch(
    new Request("https://moji.sorane.dev/mcp/search", { method: "POST", body: "{}" }),
    { ...environment, SEARCH },
  );
  assert.equal(await mcpRes.text(), "https://moji.sorane.dev/mcp/search");
  assert.equal((await fetch("/mcp/reviews", "POST")).status, 503);
  assert.equal(fetch("/search").status, 404);
  assert.equal(worker.fetch(new Request("https://moji.sorane.dev/search-other"), { ...environment, SEARCH }).status, 404);
  assert.equal(worker.fetch(new Request("https://moji.sorane.dev/api/v2/search"), { ...environment, SEARCH }).status, 404);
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
