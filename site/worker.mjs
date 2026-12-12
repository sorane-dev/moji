export default {
  fetch(request, env) {
    if (new URL(request.url).pathname !== "/_moji/health") {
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
