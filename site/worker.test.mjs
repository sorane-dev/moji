import assert from "node:assert/strict";
import { test } from "node:test";
import worker from "./worker.mjs";

const environment = { VERSION_METADATA: { tag: "test-revision", id: "test-version" } };

function fetch(path, method = "GET") {
  return worker.fetch(new Request(`https://moji.sorane.dev${path}`, { method }), environment);
}

test("legacy URLs preserve the path and query and target gjs temporarily", () => {
  for (const path of [
    "/datasets/variant-clusters",
    "/datasets/variant-clusters/",
    "/datasets/variant-clusters/dict20261129d/full/NOTICE.md?download=1",
    "/kage-drafts?name=GJ000001",
    "/kage-drafts/",
  ]) {
    for (const method of ["GET", "HEAD"]) {
      const response = fetch(path, method);
      assert.equal(response.status, 302);
      assert.equal(response.headers.get("Location"), `https://gjs-9w9.pages.dev${path}`);
      assert.equal(response.headers.get("Cache-Control"), "no-store");
    }
  }
});

test("the redirects match only the documented legacy paths and read methods", () => {
  assert.equal(fetch("/datasets/variant-clusters-other").status, 404);
  assert.equal(fetch("/kage-drafts/edit").status, 404);
  assert.equal(fetch("/api/v1/search?q=GJ000001").status, 404);
  const response = fetch("/kage-drafts", "POST");
  assert.equal(response.status, 405);
  assert.equal(response.headers.get("Allow"), "GET, HEAD");
});

test("the existing health endpoint still reports the deployed revision", async () => {
  const response = fetch("/_moji/health");
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { revision: "test-revision", version: "test-version" });
});

test("the search service receives only the intended paths with the original URL", async () => {
  const SEARCH = { fetch: request => new Response(request.url) };
  for (const path of ["/search?q=%E5%A3%B9", "/search/style.css", "/api/v1/search?q=GJ000001", "/char/GJ000001", "/sitemap.xml"]) {
    const url = `https://moji.sorane.dev${path}`;
    const response = worker.fetch(new Request(url), { ...environment, SEARCH });
    assert.equal(await response.text(), url);
  }
  assert.equal(fetch("/search").status, 404);
  assert.equal(worker.fetch(new Request("https://moji.sorane.dev/search-other"), { ...environment, SEARCH }).status, 404);
});

test("editorial requests are routed only in the local site configuration", async () => {
  const url = "http://127.0.0.1:8874/editorial/propose";
  const request = new Request(url, { method: "POST" });
  const SEARCH = { fetch: forwarded => Response.json([forwarded.url, forwarded.method]) };
  assert.equal(worker.fetch(request, { ...environment, SEARCH }).status, 404);
  const response = worker.fetch(request, { ...environment, SEARCH, EDITORIAL_PREVIEW: "1" });
  assert.deepEqual(await response.json(), [url, "POST"]);
});
