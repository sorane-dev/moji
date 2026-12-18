#!/usr/bin/env node
// Fast batch WASM evaluator for visual-guided GJ KAGE patches.
// Reads a JSON array of { figure_name, kage, dependencies? } from stdin and
// emits per-glyph evaluation results (Mincho QualityReport + Gothic parity check).

import { readFileSync } from "node:fs";
import { compare, initSync } from "../site/generated/engine.js";

function parseArgs(argv) {
  let catalogPath = "crates/moji-kage-editor/public/gj-catalog.json";
  let includeImages = false;
  let runGothic = true;
  for (let i = 2; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === "--catalog" && i + 1 < argv.length) {
      catalogPath = argv[++i];
    } else if (arg === "--include-images") {
      includeImages = true;
    } else if (arg === "--no-gothic") {
      runGothic = false;
    } else {
      throw new Error(`Unknown or incomplete argument: ${arg}`);
    }
  }
  return { catalogPath, includeImages, runGothic };
}

function resolveRepoPath(relOrAbs) {
  if (relOrAbs.startsWith("/")) return relOrAbs;
  return new URL("../" + relOrAbs, import.meta.url);
}

const { catalogPath, includeImages, runGothic } = parseArgs(process.argv);
const stdinText = readFileSync(0, "utf8").trim();
const requests = stdinText ? JSON.parse(stdinText) : [];
if (!Array.isArray(requests)) {
  throw new Error("Expected JSON array on stdin");
}

initSync({ module: readFileSync(new URL("../site/generated/engine_bg.wasm", import.meta.url)) });
const catalog = JSON.parse(readFileSync(resolveRepoPath(catalogPath), "utf8"));
const index = JSON.parse(readFileSync(new URL("../site/generated/targets.json", import.meta.url), "utf8"));

const itemsByName = new Map(catalog.items.map(it => [it.figure_name, it]));
const sheetCache = new Map();
const emptySheet = new Uint8Array(0);

function getSheet(slot) {
  const shard = String(Math.floor(slot / 32)).padStart(4, "0");
  const name = `s${shard}.png`;
  let buf = sheetCache.get(name);
  if (!buf) {
    buf = readFileSync(new URL(`../site/public/fit-gap/data/sheets/${name}`, import.meta.url));
    sheetCache.set(name, buf);
  }
  return buf;
}

const results = [];
for (const entry of requests) {
  const figureName = entry?.figure_name;
  if (!figureName || typeof entry.kage !== "string") {
    results.push({ figure_name: figureName ?? null, ok: false, error: "invalid_request_entry" });
    continue;
  }
  const item = itemsByName.get(figureName);
  const targetMeta = index.targets[figureName];
  if (!item || !targetMeta) {
    results.push({ figure_name: figureName, ok: false, error: "unknown_figure_name" });
    continue;
  }
  const [slot] = targetMeta;
  const sheet = getSheet(slot);
  const dependencies = entry.dependencies && Object.keys(entry.dependencies).length > 0
    ? { ...catalog.dependencies, ...entry.dependencies }
    : catalog.dependencies;

  const minchoRaw = compare(
    JSON.stringify({
      style: "Mincho",
      original: item.kage,
      candidate: entry.kage,
      dependencies,
    }),
    sheet,
    slot % 32,
  );
  const minchoRes = JSON.parse(minchoRaw);

  let gothicRes = null;
  if (runGothic) {
    const gothicRaw = compare(
      JSON.stringify({
        style: "Gothic",
        original: item.kage,
        candidate: entry.kage,
        dependencies,
      }),
      emptySheet,
      0,
    );
    gothicRes = JSON.parse(gothicRaw);
  }

  if (!minchoRes || !minchoRes.after) {
    results.push({
      figure_name: figureName,
      ok: false,
      error: "mincho_compare_returned_null",
      gothic_ok: runGothic ? Boolean(gothicRes && gothicRes.images?.after) : true,
    });
    continue;
  }
  if (runGothic && (!gothicRes || !gothicRes.images?.after)) {
    results.push({
      figure_name: figureName,
      ok: false,
      error: "gothic_compare_returned_null",
      kage: minchoRes.kage,
      before: minchoRes.before,
      after: minchoRes.after,
      gothic_ok: false,
    });
    continue;
  }

  const out = {
    figure_name: figureName,
    ok: true,
    changed: Boolean(minchoRes.changed),
    kage: minchoRes.kage,
    before: minchoRes.before,
    after: minchoRes.after,
    added_dependencies: minchoRes.added_dependencies ?? {},
    gothic_ok: true,
    gothic_changed: runGothic ? Boolean(gothicRes.changed) : null,
  };
  if (includeImages) {
    out.images = {
      reference: minchoRes.images.reference,
      before: minchoRes.images.before,
      after: minchoRes.images.after,
      ...(runGothic ? {
        gothic_before: gothicRes.images.before,
        gothic_after: gothicRes.images.after,
      } : {}),
    };
  }
  results.push(out);
}

process.stdout.write(JSON.stringify(results));
