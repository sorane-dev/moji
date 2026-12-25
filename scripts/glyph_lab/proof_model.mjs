export const pageSize = 48;

export function filterGlyphs(rows, query, kind) {
  const search = query.normalize("NFKC").trim().toUpperCase();
  const size = /^size-([1-9][0-9]*)$/.exec(kind);
  const match = size ? r => r.changed.includes(+size[1]) || r.extra?.includes(+size[1]) : {
    all: () => true,
    changed: r => r.changed.length > 0,
    large: r => r.changed.some(s => s >= 128),
    lost: r => r.lost.length > 0,
    stable: r => !r.changed.length,
    low: r => r.low,
    missed: r => r.low && r.changed.length > 0,
    edited: r => r.edit,
    cursive: r => r.cursive,
    regular: r => !r.cursive,
    extra: r => r.extra?.length > 0,
    extraStable: r => r.extra?.length === 0,
  }[kind];
  return rows.filter(r => match(r) && (r.id.includes(search) || r.pua.includes(search)));
}

export function parseLines(rows, input) {
  const index = new Map(rows.map(r => [r.id, r]));
  const missing = [];
  const text = input.normalize("NFKC").trim().toUpperCase().split(/\r?\n/).map(line =>
    line.split(/[\s,、]+/).filter(Boolean).map(token => {
      const m = /^(?:GJ)?([0-9]{1,6})$/.exec(token);
      const glyph = m && index.get("GJ" + m[1].padStart(6,"0"));
      if (!glyph) {
        missing.push(token);
        return "";
      }
      return String.fromCodePoint(glyph.cp);
    }).join("")
  ).join("\n");
  return {text, missing};
}
