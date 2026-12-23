// The first three classes describe a baseline error, not likeness.
export function labelOf(o) {
  if (o.lost) return "独立した点の消失";
  if (o.ink < 0) return "墨の領域が結合";
  if (o.ink > 0) return "墨の領域が分離";
  if (o.holes < 0) return "囲みが開く・埋まる";
  if (o.holes > 0) return "余分な囲み";
  return "領域の重なり不足";
}
export function bucket(r) {
  if (r.fail.length) return r.old.length ? "remaining" : "worse";
  return r.old.length ? "fixed" : "steady";
}
export function listOf(rows, category, query) {
  const key = query.normalize("NFKC").replace(/[\s-]/g, "").toUpperCase();
  const matches = r => {
    if (!key) return true;
    const clean = key.replace(/^GJ/, "");
    if (/^\d+$/.test(clean))
      return r.name.slice(2).includes(clean);
    return r.name.includes(key) || ("U+" + (0xF0000 + r.index).toString(16).toUpperCase()) === key;
  };
  const result = rows.filter(r => {
    if (!matches(r)) return false;
    switch(category) {
      case "all": return true;
      case "tiny": return r.sizes.some(s => s.lost);
      case "cursive": return r.cursive;
      case "kanji": return !r.cursive;
      case "counters": return r.sizes.some(s => s.holes !== 0);
      case "single": return !r.inputs.length;
      case "failed": return !!r.fail.length;
      case "overlap": return r.sizes.some(s => !s.ink && !s.holes);
      default: return bucket(r) === category;
    }
  });
  if (["fixed","tiny","overlap","counters","failed"].includes(category))
    result.sort((a,b) => Number(b.sizes.some(x=>x.lost))-Number(a.sizes.some(x=>x.lost)) || a.index-b.index);
  return result;
}
export function position(rows, current, offset) {
  if (!rows.length) return -1;
  const i = rows.findIndex(r => r.index === current);
  if (i < 0) return rows[0].index;
  return rows[((i+offset)%rows.length+rows.length)%rows.length].index;
}
export function colors(values, index, area, face, mode) {
  const value = values[index+area*face], base = values[index], older = values[index+area];
  if (mode === "tone") return [255-value,255-value,255-value];
  if (mode === "fix" && face === 2 && (older >= 128) !== (value >= 128))
    return value >= 128 ? [0,121,105] : [198,69,35];
  if (mode === "guide" && face !== 0 && (base >= 128) !== (value >= 128))
    return value >= 128 ? [198,69,35] : [0,121,105];
  return value >= 128 ? [29,36,38] : [255,255,255];
}
