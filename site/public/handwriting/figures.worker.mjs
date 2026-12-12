import init, { HandwritingIndex } from "./figures_engine.mjs";

let index;

async function get(path) {
  const response = await fetch(new URL(path, import.meta.url));
  if (!response.ok) throw new Error("Figure source unavailable");
  return response;
}

async function loadFont(parts) {
  const chunks = await Promise.all(parts.map(async part => (await get(`./fonts/${part}`)).arrayBuffer()));
  const stream = new Blob(chunks).stream().pipeThrough(new DecompressionStream("gzip"));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

async function loadIndex() {
  const [{ revision, fonts }] = await Promise.all([
    get("./fonts/parts.json").then(response => response.json()),
    init(),
  ]);
  const key = new URL(`./fonts/local-index/${revision}`, import.meta.url);
  let cache;
  try {
    cache = await caches.open("moji-handwriting-figures");
    const saved = await cache.match(key);
    if (saved) return new HandwritingIndex(new Uint8Array(await saved.arrayBuffer()));
  } catch {
    // Storage may be unavailable or the saved index unreadable.
  }
  const [mj, gj] = await Promise.all(fonts.map(loadFont));
  const ready = HandwritingIndex.from_fonts(mj, gj);
  if (cache) saveIndex(cache, key, ready).catch(() => {});
  return ready;
}

async function saveIndex(cache, key, ready) {
  const older = await cache.keys();
  await cache.put(key, new Response(ready.to_bytes()));
  await Promise.all(older.filter(request => request.url !== key.href).map(request => cache.delete(request)));
}

self.addEventListener("message", async ({ data: { request, drawing } }) => {
  try {
    index ??= loadIndex().catch(error => {
      index = undefined;
      throw error;
    });
    const matches = JSON.parse((await index).search_figures(drawing));
    self.postMessage({ request, matches });
  } catch {
    self.postMessage({ request });
  }
});
