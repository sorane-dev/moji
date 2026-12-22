/**
 * Native WebMCP integration for moji public search pages.
 * Uses document.modelContext.registerTool (with navigator.modelContext fallback)
 * to expose read-only tools backed by moji's /api/v1/* endpoints.
 */

const LAYERS = ["all", "base", "mj-cc-by-sa"];
const READING_TYPES = ["on", "kun", "pinyin", "jyutping", "hangul", "hanviet", "tang", "bopomofo"];
const SEARCH_MODES = [
  "auto",
  "reading",
  "meaning",
  "stroke",
  "reading_stroke",
  "dict",
  "code",
  "radical",
  "radical_name",
];
const COMPONENT_SCHEMES = ["mjdc", "cns"];

const READ_ONLY_ANNOTATIONS = Object.freeze({
  readOnlyHint: true,
  untrustedContentHint: true,
});

export function getModelContext() {
  if (typeof document !== "undefined" && typeof document?.modelContext?.registerTool === "function") {
    return document.modelContext;
  }
  if (typeof navigator !== "undefined" && typeof navigator?.modelContext?.registerTool === "function") {
    return navigator.modelContext;
  }
  return null;
}

function assertObject(input, allowedKeys) {
  if (input === undefined || input === null) {
    return {};
  }
  if (typeof input !== "object" || Array.isArray(input)) {
    throw new TypeError("Input must be an object");
  }
  for (const key of Object.keys(input)) {
    if (!allowedKeys.includes(key)) {
      throw new TypeError(`Unexpected parameter: ${key}`);
    }
  }
  return input;
}

function readString(obj, key, max = 80) {
  const value = obj[key];
  if (typeof value !== "string") {
    throw new TypeError(`${key} must be a non-empty string`);
  }
  const trimmed = value.trim();
  if (!trimmed || trimmed.length > max) {
    throw new TypeError(`${key} must be a non-empty string of at most ${max} characters`);
  }
  return trimmed;
}

function readOptionalString(obj, key, max = 80) {
  if (obj[key] === undefined) return undefined;
  return readString(obj, key, max);
}

function readOptionalInt(obj, key, min, max, fallback) {
  const value = obj[key];
  if (value === undefined) return fallback;
  if (!Number.isInteger(value) || value < min || value > max) {
    throw new TypeError(`${key} must be an integer between ${min} and ${max}`);
  }
  return value;
}

function readRequiredInt(obj, key, min, max) {
  const value = obj[key];
  if (!Number.isInteger(value) || value < min || value > max) {
    throw new TypeError(`${key} must be an integer between ${min} and ${max}`);
  }
  return value;
}

function readOptionalEnum(obj, key, values, fallback) {
  const value = obj[key];
  if (value === undefined) return fallback;
  if (typeof value !== "string" || !values.includes(value)) {
    throw new TypeError(`${key} must be one of: ${values.join(", ")}`);
  }
  return value;
}

function readOptionalBool(obj, key, fallback = false) {
  const value = obj[key];
  if (value === undefined) return fallback;
  if (typeof value !== "boolean") {
    throw new TypeError(`${key} must be a boolean`);
  }
  return value;
}

function readOrigin(options) {
  if (options.origin) return String(options.origin).replace(/\/$/, "");
  if (typeof location !== "undefined" && location?.origin) {
    return location.origin;
  }
  return "https://moji.sorane.dev";
}

function readDefaultVersion(options) {
  if (options.defaultVersion) return options.defaultVersion;
  if (typeof location !== "undefined" && location?.search) {
    const version = new URLSearchParams(location.search).get("version");
    if (version && version.trim()) return version.trim();
  }
  return undefined;
}

async function fetchJson(path, params, { fetchImpl, origin, signal, defaultVersion }) {
  signal?.throwIfAborted?.();
  const url = new URL(path, origin);
  for (const [key, value] of Object.entries(params ?? {})) {
    if (value !== undefined && value !== null && value !== "") {
      url.searchParams.set(key, String(value));
    }
  }
  if (!url.searchParams.has("version") && defaultVersion) {
    url.searchParams.set("version", defaultVersion);
  }
  const response = await fetchImpl(url.toString(), {
    method: "GET",
    signal,
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    let detail = "";
    try {
      detail = (await response.text()).trim();
    } catch {
      detail = "";
    }
    const suffix = detail ? `: ${detail.slice(0, 200)}` : "";
    throw new Error(`moji API request failed (${response.status} ${response.statusText || ""})${suffix}`.trim());
  }
  return response.json();
}

export function createMojiTools(options = {}) {
  const fetchImpl = options.fetchImpl ?? globalThis.fetch?.bind(globalThis);
  if (typeof fetchImpl !== "function") {
    throw new TypeError("A fetch implementation is required");
  }
  const origin = readOrigin(options);
  const defaultVersion = readDefaultVersion(options);

  const request = (path, params, execOptions) =>
    fetchJson(path, params, {
      fetchImpl,
      origin,
      signal: execOptions?.signal,
      defaultVersion,
    });

  return [
    {
      name: "lookup_character",
      description:
        "Look up a character, Unicode codepoint (U+XXXX), IVS sequence, MJ code, or GJ figure code with relations, readings, meanings, administrative codes, dictionary references, and provenance.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["query"],
        properties: {
          query: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "Character, Unicode codepoint (e.g. U+658E), IVS, MJ000583, or GJ000001.",
          },
          layer: {
            type: "string",
            enum: LAYERS,
            description: "Optional license layer filter (all, base, or mj-cc-by-sa).",
          },
          version: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "Optional publication version key.",
          },
        },
      },
      execute: async (input, execOptions) => {
        const args = assertObject(input, ["query", "layer", "version"]);
        const query = readString(args, "query", 80);
        const layer = readOptionalEnum(args, "layer", LAYERS);
        const version = readOptionalString(args, "version", 80);
        const data = await request(
          `/api/v1/characters/${encodeURIComponent(query)}`,
          { layer, version },
          execOptions,
        );
        const canonicalValue = data?.identifier?.value ?? query;
        return {
          ...data,
          url: `${origin}/char/${encodeURIComponent(canonicalValue)}`,
        };
      },
    },
    {
      name: "search_characters",
      description:
        "Search characters by reading, meaning, stroke count, combined reading+stroke, dictionary reference, administrative code, Kangxi radical number, or radical name.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["mode"],
        properties: {
          mode: {
            type: "string",
            enum: SEARCH_MODES,
            description: "Search mode.",
          },
          query: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "Query text (reading, meaning, dict ref, code value, or radical name).",
          },
          reading_type: {
            type: "string",
            enum: READING_TYPES,
            description: "Optional reading type filter when mode is reading.",
          },
          stroke: {
            type: "integer",
            minimum: 1,
            maximum: 64,
            description: "Total (or residual) stroke count (1-64) when mode is stroke, reading_stroke, or radical.",
          },
          stroke_min: {
            type: "integer",
            minimum: 1,
            maximum: 64,
            description: "Optional minimum stroke count (1-64) when mode is stroke.",
          },
          stroke_max: {
            type: "integer",
            minimum: 1,
            maximum: 64,
            description: "Optional maximum stroke count (1-64) when mode is stroke.",
          },
          residual: {
            type: "boolean",
            description: "When mode is radical and stroke is set, interpret stroke as residual strokes instead of total strokes.",
          },
          dict: {
            type: "string",
            minLength: 1,
            maxLength: 64,
            description: "Dictionary code (e.g. morohashi, kangxi, nelson) when mode is dict.",
          },
          system: {
            type: "string",
            minLength: 1,
            maxLength: 64,
            description: "Administrative code system (e.g. koseki, juki, x0213) when mode is code.",
          },
          radical: {
            type: "integer",
            minimum: 1,
            maximum: 214,
            description: "Kangxi radical number (1-214) when mode is radical.",
          },
          charset: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "Optional charset filter (e.g. joyo, jinmei, jisx0213, mj, gj).",
          },
          layer: {
            type: "string",
            enum: LAYERS,
            description: "Optional license layer filter (all, base, or mj-cc-by-sa).",
          },
          limit: {
            type: "integer",
            minimum: 1,
            maximum: 100,
            default: 20,
            description: "Maximum results to return (1-100, default 20).",
          },
          offset: {
            type: "integer",
            minimum: 0,
            maximum: 1000000,
            default: 0,
            description: "Pagination offset (0-1000000, default 0).",
          },
          version: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "Optional publication version key.",
          },
        },
      },
      execute: async (input, execOptions) => {
        const args = assertObject(input, [
          "mode",
          "query",
          "reading_type",
          "stroke",
          "stroke_min",
          "stroke_max",
          "residual",
          "dict",
          "system",
          "radical",
          "charset",
          "layer",
          "limit",
          "offset",
          "version",
        ]);
        const mode = readOptionalEnum(args, "mode", SEARCH_MODES);
        if (!mode) throw new TypeError("mode is required");
        const query = readOptionalString(args, "query", 80);
        const readingType = readOptionalEnum(args, "reading_type", READING_TYPES);
        const stroke = readOptionalInt(args, "stroke", 1, 64);
        const strokeMin = readOptionalInt(args, "stroke_min", 1, 64);
        const strokeMax = readOptionalInt(args, "stroke_max", 1, 64);
        const residual = readOptionalBool(args, "residual", false);
        const dict = readOptionalString(args, "dict", 64);
        const system = readOptionalString(args, "system", 64);
        const radical = readOptionalInt(args, "radical", 1, 214);
        const charset = readOptionalString(args, "charset", 80);
        const layer = readOptionalEnum(args, "layer", LAYERS);
        const limit = readOptionalInt(args, "limit", 1, 100, 20);
        const offset = readOptionalInt(args, "offset", 0, 1000000, 0);
        const version = readOptionalString(args, "version", 80);

        switch (mode) {
          case "auto":
            if (!query) throw new TypeError("query is required for mode=auto");
            return request(
              "/api/v1/search",
              { q: query, auto: "1", charset, layer, limit, offset, version },
              execOptions,
            );
          case "reading":
            if (!query) throw new TypeError("query is required for mode=reading");
            return request(
              "/api/v1/search/reading",
              { q: query, type: readingType, charset, layer, limit, offset, version },
              execOptions,
            );
          case "meaning":
            if (!query) throw new TypeError("query is required for mode=meaning");
            return request(
              "/api/v1/search/meaning",
              { q: query, charset, limit, offset, version },
              execOptions,
            );
          case "stroke":
            if (strokeMin !== undefined && strokeMax !== undefined) {
              if (strokeMin > strokeMax) {
                throw new TypeError("stroke_min must be <= stroke_max");
              }
              return request(
                "/api/v1/search/stroke",
                { min: strokeMin, max: strokeMax, charset, limit, offset, version },
                execOptions,
              );
            }
            if (stroke === undefined) {
              throw new TypeError("stroke (1-64) or stroke_min/stroke_max is required for mode=stroke");
            }
            return request(
              "/api/v1/search/stroke",
              { count: stroke, charset, limit, offset, version },
              execOptions,
            );
          case "reading_stroke":
            if (!query || stroke === undefined) {
              throw new TypeError("query and stroke (1-64) are required for mode=reading_stroke");
            }
            return request(
              "/api/v1/search/reading-stroke",
              { reading: query, stroke, charset, layer, limit, version },
              execOptions,
            );
          case "dict":
            if (!dict || !query) {
              throw new TypeError("dict and query are required for mode=dict");
            }
            return request(
              "/api/v1/search/dict",
              { dict, ref: query, charset, limit, offset, version },
              execOptions,
            );
          case "code":
            if (!system && !charset) {
              throw new TypeError("system or charset is required for mode=code");
            }
            return request(
              "/api/v1/search/code",
              { system, value: query, charset, limit, offset, version },
              execOptions,
            );
          case "radical":
            if (radical === undefined) {
              throw new TypeError("radical (1-214) is required for mode=radical");
            }
            return request(
              `/api/v1/radicals/${radical}`,
              {
                stroke,
                residual: stroke !== undefined && residual ? "1" : undefined,
                charset,
                limit,
                version,
              },
              execOptions,
            );
          case "radical_name":
            if (!query) throw new TypeError("query is required for mode=radical_name");
            return request(
              "/api/v1/radicals/search",
              { q: query, version },
              execOptions,
            );
          default:
            throw new TypeError(`Unsupported search mode: ${mode}`);
        }
      },
    },
    {
      name: "get_variant_graph",
      description: "Get variant graph nodes and edges around a character (1-3 hops).",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["query"],
        properties: {
          query: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "Character, Unicode codepoint, MJ code, or GJ figure code.",
          },
          hops: {
            type: "integer",
            minimum: 1,
            maximum: 3,
            default: 2,
            description: "Traversal depth in hops (1-3, default 2).",
          },
          layer: {
            type: "string",
            enum: LAYERS,
            description: "Optional license layer filter.",
          },
          version: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "Optional publication version key.",
          },
        },
      },
      execute: async (input, execOptions) => {
        const args = assertObject(input, ["query", "hops", "layer", "version"]);
        const query = readString(args, "query", 80);
        const hops = readOptionalInt(args, "hops", 1, 3, 2);
        const layer = readOptionalEnum(args, "layer", LAYERS);
        const version = readOptionalString(args, "version", 80);
        return request(
          "/api/v1/graph/variants",
          { id: query, hops, layer, version },
          execOptions,
        );
      },
    },
    {
      name: "explain_variant_path",
      description:
        "Find the shortest variant path with per-edge provenance and separation status between two characters.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["from", "to"],
        properties: {
          from: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "Source character, Unicode codepoint, MJ, or GJ figure code.",
          },
          to: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "Target character, Unicode codepoint, MJ, or GJ figure code.",
          },
          hops: {
            type: "integer",
            minimum: 1,
            maximum: 4,
            default: 4,
            description: "Maximum traversal depth in hops (1-4, default 4).",
          },
          layer: {
            type: "string",
            enum: LAYERS,
            description: "Optional license layer filter.",
          },
          version: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "Optional publication version key.",
          },
        },
      },
      execute: async (input, execOptions) => {
        const args = assertObject(input, ["from", "to", "hops", "layer", "version"]);
        const from = readString(args, "from", 80);
        const to = readString(args, "to", 80);
        const hops = readOptionalInt(args, "hops", 1, 4, 4);
        const layer = readOptionalEnum(args, "layer", LAYERS);
        const version = readOptionalString(args, "version", 80);
        return request(
          "/api/v1/graph/path",
          { from, to, hops, layer, version },
          execOptions,
        );
      },
    },
    {
      name: "search_components",
      description:
        "Search characters by Ideographic Description Sequence (IDS) or reverse-lookup glyphs by component IDs.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        additionalProperties: false,
        properties: {
          ids: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "IDS expression (e.g. ⿰氵干).",
          },
          exact: {
            type: "boolean",
            description: "Require exact IDS match when searching by ids.",
          },
          elements: {
            type: "string",
            minLength: 1,
            maxLength: 120,
            description: "Comma-separated component element IDs (AND search, e.g. MJ006357,MJ006368).",
          },
          scheme: {
            type: "string",
            enum: COMPONENT_SCHEMES,
            default: "mjdc",
            description: "Component scheme (mjdc or cns, default mjdc).",
          },
          limit: {
            type: "integer",
            minimum: 1,
            maximum: 100,
            default: 30,
            description: "Maximum results to return (1-100, default 30).",
          },
          offset: {
            type: "integer",
            minimum: 0,
            maximum: 1000000,
            default: 0,
            description: "Pagination offset for elements lookup (default 0).",
          },
          version: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "Optional publication version key.",
          },
        },
      },
      execute: async (input, execOptions) => {
        const args = assertObject(input, [
          "ids",
          "exact",
          "elements",
          "scheme",
          "limit",
          "offset",
          "version",
        ]);
        const ids = readOptionalString(args, "ids", 80);
        const exact = readOptionalBool(args, "exact", false);
        const elements = readOptionalString(args, "elements", 120);
        const scheme = readOptionalEnum(args, "scheme", COMPONENT_SCHEMES, "mjdc");
        const limit = readOptionalInt(args, "limit", 1, 100, 30);
        const offset = readOptionalInt(args, "offset", 0, 1000000, 0);
        const version = readOptionalString(args, "version", 80);
        if (!ids && !elements) {
          throw new TypeError("Either ids or elements is required");
        }
        if (ids) {
          return request(
            "/api/v1/search/ids",
            { q: ids, match: exact ? "exact" : undefined, limit, version },
            execOptions,
          );
        }
        return request(
          `/api/v1/components/${encodeURIComponent(elements)}/characters`,
          { scheme, limit, offset, version },
          execOptions,
        );
      },
    },
    {
      name: "search_hentaigana",
      description:
        "Search historical kana variants (変体仮名) by phonetic sound value (hiragana) or source kanji.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        additionalProperties: false,
        properties: {
          sound: {
            type: "string",
            minLength: 1,
            maxLength: 16,
            description: "Phonetic sound value in hiragana (e.g. え).",
          },
          source_kanji: {
            type: "string",
            minLength: 1,
            maxLength: 16,
            description: "Source kanji (字母漢字, e.g. 衣).",
          },
          layer: {
            type: "string",
            enum: LAYERS,
            description: "Optional license layer filter.",
          },
          version: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "Optional publication version key.",
          },
        },
      },
      execute: async (input, execOptions) => {
        const args = assertObject(input, ["sound", "source_kanji", "layer", "version"]);
        const sound = readOptionalString(args, "sound", 16);
        const sourceKanji = readOptionalString(args, "source_kanji", 16);
        const layer = readOptionalEnum(args, "layer", LAYERS);
        const version = readOptionalString(args, "version", 80);
        return request(
          "/api/v1/hentaigana",
          { sound, source_kanji: sourceKanji, layer, version },
          execOptions,
        );
      },
    },
    {
      name: "search_ivs",
      description:
        "Search IVD sequences by MJ/CID figure code, or list indexed IVD collections when query is omitted.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        additionalProperties: false,
        properties: {
          query: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "Optional MJ/CID figure code query. Omit to list IVD collections.",
          },
          limit: {
            type: "integer",
            minimum: 1,
            maximum: 100,
            default: 30,
            description: "Maximum sequences to return (1-100, default 30).",
          },
          version: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "Optional publication version key.",
          },
        },
      },
      execute: async (input, execOptions) => {
        const args = assertObject(input, ["query", "limit", "version"]);
        const query = readOptionalString(args, "query", 80);
        const limit = readOptionalInt(args, "limit", 1, 100, 30);
        const version = readOptionalString(args, "version", 80);
        if (query) {
          return request(
            "/api/v1/ivd/search",
            { q: query, limit, version },
            execOptions,
          );
        }
        return request("/api/v1/ivd/collections", { version }, execOptions);
      },
    },
    {
      name: "get_claim_provenance",
      description:
        "Inspect the raw source record, SHA-256, locator, terms, and publication decision for a claim ID.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["claim_id"],
        properties: {
          claim_id: {
            type: "integer",
            minimum: 1,
            description: "Numeric claim ID.",
          },
          version: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "Optional publication version key.",
          },
        },
      },
      execute: async (input, execOptions) => {
        const args = assertObject(input, ["claim_id", "version"]);
        const claimId = readRequiredInt(args, "claim_id", 1, Number.MAX_SAFE_INTEGER);
        const version = readOptionalString(args, "version", 80);
        return request(`/api/v1/claims/${claimId}`, { version }, execOptions);
      },
    },
    {
      name: "get_database_stats",
      description: "Get row counts and attribution summary for the selected search publication.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        additionalProperties: false,
        properties: {
          layer: {
            type: "string",
            enum: LAYERS,
            description: "Optional license layer filter.",
          },
          version: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "Optional publication version key.",
          },
        },
      },
      execute: async (input, execOptions) => {
        const args = assertObject(input, ["layer", "version"]);
        const layer = readOptionalEnum(args, "layer", LAYERS);
        const version = readOptionalString(args, "version", 80);
        return request("/api/v1/stats", { layer, version }, execOptions);
      },
    },
    {
      name: "check_text",
      description:
        "Batch-check a Japanese string (up to 200 tokens including IVS) against Joyo, Jinmei, and JIS X 0213 character sets, returning official shrinkmap substitutes and a simulated JIS X 0213 converted text.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["text"],
        properties: {
          text: {
            type: "string",
            minLength: 1,
            maxLength: 200,
            description: "Japanese text string (up to 200 characters) to diagnose.",
          },
          layer: {
            type: "string",
            enum: LAYERS,
            description: "Optional license layer filter (all, base, or mj-cc-by-sa).",
          },
          version: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "Optional publication version key.",
          },
        },
      },
      execute: async (input, execOptions) => {
        const args = assertObject(input, ["text", "layer", "version"]);
        const text = readString(args, "text", 200);
        const layer = readOptionalEnum(args, "layer", LAYERS);
        const version = readOptionalString(args, "version", 80);
        return request("/api/v1/check", { text, layer, version }, execOptions);
      },
    },
    {
      name: "compare_publications",
      description:
        "Compare relations and variant cluster membership for an identifier across two search publication versions.",
      annotations: READ_ONLY_ANNOTATIONS,
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["query"],
        properties: {
          query: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "Character, Unicode codepoint, IVS, MJ, or GJ figure code.",
          },
          from: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "Optional baseline publication version key (defaults to active version).",
          },
          to: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "Optional target publication version key to compare against.",
          },
        },
      },
      execute: async (input, execOptions) => {
        const args = assertObject(input, ["query", "from", "to"]);
        const query = readString(args, "query", 80);
        const from = readOptionalString(args, "from", 80);
        const to = readOptionalString(args, "to", 80);
        return request("/api/v1/diff", { q: query, from, to }, execOptions);
      },
    },
  ];
}

export function registerMojiWebMcpTools(options = {}) {
  const context = options.context ?? getModelContext();
  if (!context || typeof context.registerTool !== "function") {
    return { supported: false, registered: [], registrations: [] };
  }
  const tools = createMojiTools(options);
  const registrations = tools.map((tool) => {
    const registration = Promise.resolve()
      .then(() => context.registerTool(tool))
      .catch((error) => {
        console.warn(`[moji] WebMCP tool registration failed for ${tool.name}`, error);
      });
    context.waitForToolsUntil?.(registration);
    return registration;
  });
  return {
    supported: true,
    registered: tools.map((tool) => tool.name),
    registrations,
  };
}

if (typeof window !== "undefined" && typeof document !== "undefined") {
  registerMojiWebMcpTools();
}
