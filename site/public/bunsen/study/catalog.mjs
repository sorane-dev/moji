// [scalar, selector or 0, specimen, optional reference exception]
// [original PostScript label, serif method, sans method, GJ review flags]
export const picks = ["MJ090002", "GJ000632", "MJ090014", "GJ000683", "MJ090003", "GJ000541"];
export const categories = {
  picks: "選んだ6字",
  strokes: "横画と点",
  anchors: "横画を比べる2字",
  ink: "点や払いの位置",
  counter: "囲みの位置",
  spacing: "画の間隔",
  crowded: "画を分けた字",
  dense: "接触の多い字",
  smalltype: "小サイズの修正",
  weight: "線幅の調整",
  fine: "細部の微調整",
  contacts: "画の接触",
  priority: "接触が目立った39字",
  joins: "横画と接点",
  harai: "払いの修正案",
  changes: "崩し字の引き直し",
  kana: "変体仮名など",
  cursive: "GJの崩し字候補",
  marks: "濁点・半濁点",
  sans: "部品から組んだゴシック",
  serif: "部品から組んだ明朝",
  check: "要確認のGJ",
  gj: "GJ全体",
  mj: "MJ面の単独符号",
  variants: "異体字列",
  defaults: "既定の図形が異なる字",
};
export const origins = {
  base: "文選KAGE",
  body: "Noto CJK",
  linked: "Noto CJKの異体字",
  variant: "Noto CJKの選択字形",
  "variant-parts": "異体字の部品を再構成",
  terminal: "画端と間隔を補正",
  parts: "Notoの部品を再構成",
  "parts-manual": "Notoの部品を個別調整",
  kana: "Notoの仮名",
  hentaigana: "Noto Hentaigana",
  "kana-mark": "Notoの仮名と濁点類",
  "gj-original": "GJ追加明朝から",
  "gj-proof": "文選ゴシック校正版から",
  "gj-cursive": "GJ原字から引き直し",
  hint: "制御用の空白",
};
export const point = cp => "U+" + cp.toString(16).toUpperCase().padStart(4, "0");
export const code = ([cp, vs]) => point(cp) + (vs ? " " + point(vs) : "");
export function isSelector(c) {
  return (c >= 0xfe00 && c <= 0xfe0f) || (c >= 0xe0100 && c <= 0xe01ef);
}
const pairKey = (cp, vs) => cp * 0x110000 + vs;
const isPart = m => m === "parts" || m === "parts-manual";

// Keep true VS pairs and combining PUP aliases intact, including unsupported IVSes.
// An unknown suffix must never fall through to a plausible-looking default.
function tokens(text) {
  const items = [];
  for (const word of text.trim().split(/[\s,，]+/u).filter(Boolean)) {
    if (/^(MJ|GJ)\d{1,6}(_[\da-f]{4,6})?$/i.test(word)) {
      const [, face, id, mark = ""] = word.toUpperCase().match(/^(..)(\d+)(.*)$/);
      items.push(face + id.padStart(6, "0") + mark);
    } else if (/^(AJ\d+|IDC[0-9A-F]+|REIWA01)$/i.test(word)) {
      items.push(word.toUpperCase());
    } else if (/^U\+/i.test(word)) {
      if (/^(U\+[a-f\d]{1,6})+$/i.test(word)) {
        for (const m of word.matchAll(/U\+([a-f\d]{1,6})/gi)) items.push(parseInt(m[1], 16));
      } else items.push(word);
    } else {
      for (const c of word) items.push(c.codePointAt(0));
    }
  }
  return items;
}

export function createCatalog(data) {
  const { rows, proofs, pairs, methods } = data;
  const byCode = new Map(), byName = new Map(), byBase = new Map();
  const combinations = new Map(), combined = new Map();
  const groups = Object.fromEntries(Object.keys(categories).map(k => [k, []]));
  const representatives = new Map(), edits = new Map(), joins = new Map(), contacts = new Map();
  function drawings(rows = []) {
    return new Map(rows.map(([id, tips, note, flags, group], index) =>
      [id, { index, tips, note, flags, group }]));
  }
  const spacing = drawings(data.spacing), strokes = drawings(data.strokes);
  for (const [index, [id, tips, note, flags, priority]] of (data.contacts || []).entries()) {
    contacts.set(id, { index, tips, note, flags, priority });
  }
  for (const [index, [id, tips, note, flags]] of (data.joins || []).entries()) {
    joins.set(id, { index, tips, note, flags });
  }
  for (const [a, b, pup] of pairs) {
    combinations.set(pairKey(a, b), pup);
    combined.set(pup, [a, b]);
  }
  // Prefer the native single scalar, then an explicit variant, then a PUP.
  // For ID searches prefer the actual figure over another font's default.
  function register(label, row, rank) {
    const old = byName.get(label);
    if (!old || old.rank > rank) byName.set(label, { row, rank });
  }
  for (const row of rows) {
    const [cp, vs, id, reference] = row;
    const [label, serif, sans, flags] = proofs[id];
    const gj = label.startsWith("GJ");
    byCode.set(pairKey(cp, vs), row);
    register(label, row, reference ? 2 : vs ? 1 : 0);
    if (typeof reference === "string") {
      register(reference, row, 3);
      groups.defaults.push(row);
    }
    if (vs) {
      groups.variants.push(row);
      if (!byBase.has(cp)) byBase.set(cp, []);
      byBase.get(cp).push(row);
    } else {
      groups[gj ? "gj" : "mj"].push(row);
    }
    if (representatives.has(id)) {
      if (representatives.get(id)[3] && !reference) representatives.set(id, row);
      continue;
    }
    representatives.set(id, row);
    if (flags & 3) groups.cursive.push(row);
    if (reviewFlags(flags, "", joins.get(id), contacts.get(id), spacing.get(id), strokes.get(id)) & 28) groups.check.push(row);
    if (methods[sans] === "gj-cursive") groups.changes.push(row);
    if (methods[sans] === "hentaigana") groups.kana.push(row);
    if (methods[sans] === "kana-mark") groups.marks.push(row);
    if (isPart(methods[sans])) groups.sans.push(row);
    if (isPart(methods[serif])) groups.serif.push(row);
  }
  for (const group of [groups.gj, groups.check, groups.cursive, groups.changes]) {
    group.sort((a, b) => proofs[a[2]][0].localeCompare(proofs[b[2]][0]));
  }
  for (const [id, { group }] of strokes) {
    const row = representatives.get(id);
    groups.strokes.push(row);
    groups[group].push(row);
  }
  for (const [id, { group }] of spacing) {
    const row = representatives.get(id);
    groups.spacing.push(row);
    groups[group].push(row);
    if (group === "dense") groups.crowded.push(row);
  }
  groups.contacts = Array.from(contacts.keys(), id => representatives.get(id));
  groups.priority = groups.contacts.filter(row => contacts.get(row[2]).priority);
  groups.joins = Array.from(joins.keys(), id => representatives.get(id));
  groups.picks = picks.map(name => byName.get(name)?.row).filter(Boolean);
  // Different originals can share the exact same Sans outline. List each
  // correction once but show it for every corresponding search result.
  for (const [index, [ids, tips, ...parts]] of (data.harai || []).entries()) {
    const edit = { index, tips, parts };
    for (const id of ids) edits.set(id, edit);
    groups.harai.push(representatives.get(ids[0]));
  }

  function search(text) {
    const results = [], missing = [];
    const words = tokens(text);
    for (let i = 0; i < words.length; i++) {
      const token = words[i];
      if (typeof token === "string") {
        const found = byName.get(token);
        if (!found) missing.push(token);
        else results.push(found.row);
        continue;
      }
      const next = words[i + 1];
      const vs = isSelector(next) ? words[++i] : 0;
      const pup = !vs && typeof next === "number" && combinations.get(pairKey(token, next));
      if (pup) i++;
      const row = byCode.get(pairKey(pup || token, vs));
      if (row) results.push(row);
      else missing.push(code([token, vs]));
    }
    return { results, missing };
  }

  function siblings(row) {
    const [cp] = row;
    return [byCode.get(pairKey(cp, 0)), ...(byBase.get(cp) || [])].filter(Boolean);
  }
  return { data, groups, edits, joins, contacts, spacing, strokes, combined, search, siblings };
}

// BBoxes include the transforms into the common 4096-unit em square.
// A single accent must add room for all three faces, keeping baselines aligned.
export function inkMargins(bounds) {
  return {
    above: bounds.some(b => b.y < -64),
    below: bounds.some(b => b.y + b.height > 4160),
    wide: bounds.some(b => b.x < -256 || b.x + b.width > 4352),
  };
}

export const revisions = {
  harai: ["0.004", "0.005"],
  joins: ["0.005", "0.006"],
  contacts: ["0.006", "0.007"],
  spacing: ["0.007", "0.008"],
  strokes: ["0.008", "0.009"],
};

export function defaultTrial(group) {
  if (["anchors", "ink", "counter"].includes(group)) return "strokes";
  if (["crowded", "dense", "smalltype", "weight", "fine"].includes(group)) return "spacing";
  if (group === "priority") return "contacts";
  return Object.hasOwn(revisions, group) ? group : "";
}

export function reviewFlags(initial, trial, joint, contact, spacing, stroke) {
  if (trial === "harai") return initial;
  const v6 = joint?.flags ?? initial;
  if (trial === "joins") return v6;
  const v7 = contact?.flags ?? v6;
  if (trial === "contacts") return v7;
  const v8 = spacing?.flags ?? v7;
  return trial === "spacing" ? v8 : (stroke?.flags ?? v8);
}

// Unchanged cells inherit the preceding revision. Use the chosen reference
// for both kinds of comparison, including differing IPAmj defaults.
export function specimens(base, ref, trial, sweep, joint, contact, spacing, stroke) {
  const sans = base[2];
  const v5 = sweep ?? sans, v6 = joint ?? v5, v7 = contact ?? v6;
  if (trial === "harai") return [base[ref], sans, v5];
  if (trial === "joins") return [base[ref], v5, v6];
  if (trial === "contacts") return [base[ref], v6, v7];
  const v8 = spacing ?? v7;
  if (trial === "spacing") return [base[ref], v7, v8];
  const v9 = stroke ?? v8;
  if (trial === "strokes") return [base[ref], v8, v9];
  return [base[ref], base[1], v9];
}

export function readState(hash) {
  let h = hash.replace(/^#/, "");
  if (h === "pair") h = "view=pair";
  if (Object.hasOwn(categories, h.split("&")[0])) h = "group=" + h;
  if (h && !h.includes("=")) h = "q=" + h.replaceAll("+", "%2B");
  const params = new URLSearchParams(h);
  const group = params.get("group");
  const explicit = Object.keys(revisions).find(key => params.has(key));
  const trial = explicit ? (params.get(explicit) === "0" ? "" : explicit) : defaultTrial(group);
  return {
    query: (params.get("q") || "").slice(0, 1500).trim(),
    group: Object.hasOwn(categories, group) ? group : "picks",
    page: Math.max(1, Math.floor(Number(params.get("page"))) || 1),
    pair: params.get("view") === "pair",
    trial,
    mark: !!trial && params.has("mark"),
    overlay: params.has("overlay"),
    grid: params.has("grid"),
    size: ["small", "large"].includes(params.get("size")) ? params.get("size") : "normal",
    target: params.get("ref") === "figure",
  };
}

export function writeState(state) {
  const params = new URLSearchParams();
  if (state.query) params.set("q", state.query);
  else if (state.group !== "picks") params.set("group", state.group);
  if (state.page > 1) params.set("page", state.page);
  if (state.pair) params.set("view", "pair");
  const implicit = defaultTrial(state.query ? "" : state.group);
  if (state.trial !== implicit) params.set(state.trial || implicit, state.trial ? "1" : "0");
  if (state.trial && state.mark) params.set("mark", "1");
  if (state.overlay) params.set("overlay", "1");
  if (state.grid) params.set("grid", "1");
  if (state.size !== "normal") params.set("size", state.size);
  if (state.target) params.set("ref", "figure");
  return params.size ? "#" + params : "";
}
