import { reviewEndpoint } from "./reviews.mjs";

const legacyOrigin = "https://gjs-9w9.pages.dev";
const variantsPath = "/datasets/variant-clusters";

export default {
  fetch(request, env, evaluate) {
    const url = new URL(request.url);
    const path = url.pathname;

    if (path.startsWith("/api/reviews/") || path === "/mcp") {
      return reviewEndpoint(request, env.KAGE_REVIEWS, evaluate);
    }

    if (path === variantsPath || path.startsWith(`${variantsPath}/`) ||
        path === "/kage-drafts" || path === "/kage-drafts/") {
      if (request.method !== "GET" && request.method !== "HEAD") {
        return new Response(null, { status: 405, headers: { Allow: "GET, HEAD" } });
      }
      const target = new URL(legacyOrigin);
      target.pathname = path;
      target.search = url.search;
      return new Response(null, {
        status: 302,
        headers: { Location: target.href, "Cache-Control": "no-store" },
      });
    }

    if (env.SEARCH && (path === "/search" || path === "/search/style.css" || path === "/sitemap.xml" ||
        path === "/api/v1/search" || path.startsWith("/char/"))) {
      return env.SEARCH.fetch(request);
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
