import module from "./generated/engine_bg.wasm";
import { initSync, compare } from "./generated/engine.js";
import index from "./generated/targets.json";
import worker from "./worker.mjs";
import { digest } from "./reviews.mjs";

initSync({ module });

async function evaluate(env, row, candidate, parameters, pairs) {
  const target = index.targets[row.id];
  let sheet = new Uint8Array(), slot = 0;
  if (row.catalog_version && (!Array.isArray(target) || row.catalog_version !== index.phase ||
      await digest(row.base_kage) !== target[1])) throw Error("catalog");
  if (Array.isArray(target) && row.style === "Mincho") {
    slot = target[0];
    const file = "s" + String(Math.floor(slot / 32)).padStart(4, "0") + ".png";
    const r = await env.ASSETS.fetch("https://moji.sorane.dev/fit-gap/data/sheets/" + file);
    if (!r.ok) throw Error("reference");
    sheet = new Uint8Array(await r.arrayBuffer());
  } else if (!candidate) {
    throw Error("reference");
  }
  const result = JSON.parse(compare(JSON.stringify({
    original: row.kage, dependencies: row.dependencies, style: row.style, candidate,
    library: row.style === "Mincho" && Array.isArray(target) ? index.dependencies : {},
    ...(parameters?.reconstruct ? { parts: index.parts, pairs }
      : { config: candidate ? null : { ...parameters, style: row.style } }),
  }), sheet, slot % 32));
  if (!result) throw Error("definition");
  return { ...result, engine_revision: env.VERSION_METADATA.tag };
}

export default {
  fetch(request, env, ctx) {
    return worker.fetch(request, env, (...args) => evaluate(env, ...args), ctx);
  },
};
