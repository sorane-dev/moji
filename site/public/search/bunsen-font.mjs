/**
 * Dynamic Bunsen Mincho WOFF2 subset loader for moji search pages.
 * Scans `[data-bunsen-glyph]` elements, batches unique glyph tokens (keeping
 * IVS/SVS variation selectors paired with their base scalar), fetches minimal
 * WOFF2 subsets from `/api/v1/font/subset`, and registers them into
 * `document.fonts` under the `BunsenMinchoSubset` family.
 */

export const BUNSEN_FONT_FAMILY = "BunsenMinchoSubset";
export const BUNSEN_GOTHIC_FAMILY = "BunsenGothicSubset";
const MAX_CHUNK_GLYPHS = 96;
const MAX_CONCURRENT = 3;

const loadedByStyle = {
  mincho: new Set(),
  gothic: new Set(),
};
const pendingByStyle = {
  mincho: new Set(),
  gothic: new Set(),
};

function normalizeStyle(style) {
  return style === "gothic" ? "gothic" : "mincho";
}

export function fontFamilyForStyle(style) {
  return normalizeStyle(style) === "gothic" ? BUNSEN_GOTHIC_FAMILY : BUNSEN_FONT_FAMILY;
}

function isVariationSelector(cp) {
  return (cp >= 0xfe00 && cp <= 0xfe0f) || (cp >= 0xe0100 && cp <= 0xe01ef);
}

/**
 * Splits a string into glyph tokens, keeping Unicode Variation Selectors attached
 * to their preceding base scalar.
 */
export function splitGlyphTokens(text) {
  if (typeof text !== "string" || !text) return [];
  const cps = Array.from(text);
  const tokens = [];
  for (let i = 0; i < cps.length; i++) {
    const ch = cps[i];
    const cp = ch.codePointAt(0);
    if (isVariationSelector(cp)) continue;
    const next = cps[i + 1];
    if (next !== undefined && isVariationSelector(next.codePointAt(0))) {
      tokens.push(ch + next);
      i += 1;
    } else {
      tokens.push(ch);
    }
  }
  return tokens;
}

/**
 * Collects unique glyph tokens from all `[data-bunsen-glyph]` descendants.
 */
export function collectGlyphs(root) {
  if (!root || typeof root.querySelectorAll !== "function") return [];
  const out = new Set();
  for (const el of root.querySelectorAll("[data-bunsen-glyph]")) {
    const raw = el.getAttribute("data-bunsen-glyph") || el.textContent || "";
    for (const token of splitGlyphTokens(raw)) {
      if (token.trim()) out.add(token);
    }
  }
  return [...out];
}

/**
 * Groups glyph tokens into bounded request chunks for `/api/v1/font/subset`.
 */
export function chunkGlyphs(tokens, maxChunk = MAX_CHUNK_GLYPHS) {
  const size = Math.max(1, Math.min(128, Math.floor(maxChunk) || MAX_CHUNK_GLYPHS));
  const chunks = [];
  for (let i = 0; i < tokens.length; i += size) {
    chunks.push(tokens.slice(i, i + size));
  }
  return chunks;
}

/**
 * Loads Bunsen Mincho or Gothic WOFF2 subsets for all glyphs inside `root`.
 */
export async function loadBunsenGlyphs(root, options = {}) {
  const fetchImpl = options.fetchImpl ?? globalThis.fetch?.bind(globalThis);
  const fontFaceCtor = options.FontFace ?? globalThis.FontFace;
  const fontSet = options.fonts ?? globalThis.document?.fonts;
  const endpoint = options.endpoint ?? "/api/v1/font/subset";
  const maxChunk = options.maxChunk ?? MAX_CHUNK_GLYPHS;
  const skipCache = options.skipCache === true;
  const style = normalizeStyle(options.style);
  const family = fontFamilyForStyle(style);
  const loadedTokens = loadedByStyle[style];
  const pendingTokens = pendingByStyle[style];

  if (typeof fetchImpl !== "function" || typeof fontFaceCtor !== "function" || !fontSet) {
    return { requested: 0, loadedChunks: 0 };
  }

  const all = collectGlyphs(root);
  const missing = skipCache
    ? all
    : all.filter((token) => !loadedTokens.has(token) && !pendingTokens.has(token));

  if (missing.length === 0) {
    return { requested: 0, loadedChunks: 0 };
  }

  if (!skipCache) {
    for (const token of missing) pendingTokens.add(token);
  }

  const chunks = chunkGlyphs(missing, maxChunk);
  let loadedChunks = 0;
  let nextIdx = 0;

  async function worker() {
    while (nextIdx < chunks.length) {
      const idx = nextIdx++;
      const chunk = chunks[idx];
      const text = chunk.join("");
      const styleSuffix = style === "gothic" ? "&style=gothic" : "";
      const url = `${endpoint}?text=${encodeURIComponent(text)}${styleSuffix}`;
      try {
        const res = await fetchImpl(url, {
          method: "GET",
          headers: { Accept: "font/woff2" },
        });
        if (res.status === 204) {
          if (!skipCache) {
            for (const token of chunk) loadedTokens.add(token);
          }
          continue;
        }
        if (!res.ok) continue;
        const buf = await res.arrayBuffer();
        if (!buf || buf.byteLength === 0) continue;
        const verHeader = res.headers?.get?.("x-font-version");
        const docEl = root?.ownerDocument?.documentElement ?? globalThis.document?.documentElement;
        if (verHeader && docEl?.dataset) {
          if (style === "gothic") {
            docEl.dataset.bunsenGothicVersion = verHeader;
          } else {
            docEl.dataset.bunsenMinchoVersion = verHeader;
          }
        }
        const face = new fontFaceCtor(family, buf, {
          weight: "400",
          style: "normal",
          display: "swap",
        });
        await face.load();
        fontSet.add(face);
        loadedChunks += 1;
        if (!skipCache) {
          for (const token of chunk) loadedTokens.add(token);
        }
      } catch (err) {
        console.warn("[moji] Failed to load Bunsen font subset", err);
      } finally {
        if (!skipCache) {
          for (const token of chunk) pendingTokens.delete(token);
        }
      }
    }
  }

  const concurrency = Math.min(MAX_CONCURRENT, chunks.length);
  await Promise.all(Array.from({ length: concurrency }, () => worker()));
  return { requested: missing.length, loadedChunks };
}

if (typeof window !== "undefined" && typeof document !== "undefined") {
  loadBunsenGlyphs(document);
}
