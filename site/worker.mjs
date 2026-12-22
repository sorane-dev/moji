import { reviewEndpoint } from "./reviews.mjs";

const SEARCH_EXACT_PATHS = new Set([
  "/search",
  "/search/style.css",
  "/check",
  "/radicals",
  "/components",
  "/handwriting",
  "/hentaigana",
  "/codemap",
  "/internals",
  "/mcp/search",
  "/sitemap.xml",
]);

export default {
  fetch(request, env, evaluate) {
    const url = new URL(request.url);
    const path = url.pathname;

    if (path.startsWith("/api/reviews/") || path === "/mcp" || path === "/mcp/reviews") {
      return reviewEndpoint(request, env.KAGE_REVIEWS, evaluate);
    }

    if (env.SEARCH && (SEARCH_EXACT_PATHS.has(path) ||
        path.startsWith("/api/v1/") || path.startsWith("/char/") ||
        path.startsWith("/sitemap/"))) {
      return env.SEARCH.fetch(request);
    }

    if (path === "/bunsenbako" || path === "/bunsenbako/") {
      return new Response(null, {
        status: 302,
        headers: { Location: `/kage-editor/${url.search}` },
      });
    }

    if (path !== "/_moji/health") {
      return new Response("Not found", { status: 404 });
    }

    if (request.method !== "GET") {
      return new Response(null, { status: 405, headers: { Allow: "GET" } });
    }

    return Response.json(
      { revision: env.VERSION_METADATA.tag, version: env.VERSION_METADATA.id },
      { headers: { "Cache-Control": "no-store" } },
    );
  },
};
