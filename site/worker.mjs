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

const BLOCKED_BOT_RE =
  /GPTBot|OAI-SearchBot|ChatGPT-User|ClaudeBot|Claude-Web|anthropic-ai|Amazonbot|Bytespider|CCBot|Meta-ExternalAgent|Meta-ExternalFetcher|FacebookBot|PerplexityBot|Applebot-Extended|PetalBot|SemrushBot|AhrefsBot|MJ12bot|DotBot|BLEXBot|DataForSeoBot|Scrapy|ImagesiftBot|Diffbot|Omgilibot|YouBot|Timpibot/i;

const NON_CACHEABLE_SEARCH_PATHS = new Set([
  "/api/v1/query",
  "/internals",
  "/mcp/search",
]);

export function isBlockedBot(userAgent) {
  return Boolean(userAgent) && BLOCKED_BOT_RE.test(userAgent);
}

function selectRateLimit(env, path) {
  if (path === "/api/v1/font/subset") return env.RL_FONT;
  if (path.startsWith("/char/") || path === "/sitemap.xml" || path.startsWith("/sitemap/")) {
    return env.RL_CHAR;
  }
  return env.RL_SEARCH;
}

const SECURITY_HEADERS = {
  "Strict-Transport-Security": "max-age=63072000; includeSubDomains; preload",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
};

async function handleSearch(request, env, ctx, url, path) {
  if (isBlockedBot(request.headers.get("user-agent"))) {
    return new Response("Forbidden", {
      status: 403,
      headers: {
        ...SECURITY_HEADERS,
        "Cache-Control": "no-store",
        "X-Robots-Tag": "noindex",
      },
    });
  }

  const cacheable = request.method === "GET" && !NON_CACHEABLE_SEARCH_PATHS.has(path);
  const cache = cacheable ? globalThis.caches?.default : undefined;
  const cacheKey = cache ? new Request(url.toString(), { method: "GET" }) : undefined;

  if (cache && cacheKey) {
    try {
      const cached = await cache.match(cacheKey);
      if (cached) return cached;
    } catch {
      // Cache lookup failed; fall through to rate-limit + origin.
    }
  }

  const limiter = selectRateLimit(env, path);
  if (limiter && typeof limiter.limit === "function") {
    let allowed = true;
    try {
      const ip = request.headers.get("cf-connecting-ip") ?? "unknown";
      ({ success: allowed } = await limiter.limit({ key: ip }));
    } catch {
      // Fail open on rate limiter errors so the site stays available.
    }
    if (!allowed) {
      return new Response("Too many requests", {
        status: 429,
        headers: {
          "Retry-After": "60",
          "Cache-Control": "no-store",
        },
      });
    }
  }

  const response = await env.SEARCH.fetch(request);
  if (cache && cacheKey && response.status === 200 && !response.headers.has("Set-Cookie")) {
    const cc = response.headers.get("Cache-Control") ?? "";
    if (cc.includes("public") && !cc.includes("no-store")) {
      const putPromise = Promise.resolve(cache.put(cacheKey, response.clone())).catch(() => {});
      if (ctx?.waitUntil) {
        ctx.waitUntil(putPromise);
      } else {
        await putPromise;
      }
    }
  }
  return response;
}

async function handleCompareWoff2(request, ctx, url, filename, version) {
  if (request.method !== "GET" && request.method !== "HEAD") {
    return new Response("Method not allowed", { status: 405, headers: { Allow: "GET, HEAD" } });
  }
  const cache = globalThis.caches?.default;
  const cacheKey = cache ? new Request(url.toString(), { method: "GET" }) : undefined;
  if (cache && cacheKey) {
    try {
      const hit = await cache.match(cacheKey);
      if (hit) return hit;
    } catch {}
  }
  const upstream = `https://github.com/sorane-dev/moji/releases/download/bunsen-v${version}/${filename}`;
  const res = await fetch(upstream, { redirect: "follow" });
  if (!res.ok) return new Response("Not found", { status: res.status === 404 ? 404 : 502 });
  const out = new Response(res.body, {
    status: 200,
    headers: {
      "Content-Type": "font/woff2",
      "Cache-Control": "public, max-age=31536000, immutable",
      "Access-Control-Allow-Origin": "*",
    },
  });
  if (cache && cacheKey) {
    const putP = Promise.resolve(cache.put(cacheKey, out.clone())).catch(() => {});
    if (ctx?.waitUntil) ctx.waitUntil(putP); else await putP;
  }
  return out;
}

export default {
  fetch(request, env, evaluate, ctx) {
    const url = new URL(request.url);
    const path = url.pathname;

    if (path.startsWith("/api/reviews/") || path === "/mcp" || path === "/mcp/reviews") {
      return reviewEndpoint(request, env.KAGE_REVIEWS, evaluate, env);
    }

    if (env.SEARCH && (SEARCH_EXACT_PATHS.has(path) ||
        path.startsWith("/api/v1/") || path.startsWith("/char/") ||
        path.startsWith("/sitemap/"))) {
      return handleSearch(request, env, ctx, url, path);
    }

    if (path === "/bunsenbako" || path === "/bunsenbako/") {
      return new Response(null, {
        status: 302,
        headers: { Location: `/kage-editor/${url.search}` },
      });
    }

    const auditFontMatch = /^\/bunsen\/audit\/fonts\/(Bunsen(?:Mincho|Gothic)-(?:MJ|GJ)-VF\.woff2)$/.exec(path);
    if (auditFontMatch) {
      return handleCompareWoff2(request, ctx, url, auditFontMatch[1], "0.24.0");
    }
    const compareFontMatch = /^\/bunsen\/compare\/woff2\/((?:mincho|gothic)-(?:mj|gj)-(?:\d{3}|pup)\.woff2)$/.exec(path);
    if (compareFontMatch) {
      return handleCompareWoff2(request, ctx, url, compareFontMatch[1], "0.20.0");
    }

    if (path !== "/_moji/health") {
      return new Response("Not found", { status: 404, headers: SECURITY_HEADERS });
    }

    if (request.method !== "GET") {
      return new Response(null, { status: 405, headers: { ...SECURITY_HEADERS, Allow: "GET" } });
    }

    return Response.json(
      { revision: env.VERSION_METADATA.tag, version: env.VERSION_METADATA.id },
      { headers: { ...SECURITY_HEADERS, "Cache-Control": "no-store" } },
    );
  },
};
