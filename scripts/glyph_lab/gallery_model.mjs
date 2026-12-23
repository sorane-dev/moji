export const sizes = [24, 48, 128, 256];

export function selectRows(rows, { query = "", filter = "all", sort = "default", size = 128 }) {
  const q = query.toUpperCase().trim();
  const predicates = {
    all: () => true,
    better: r => !r.before && r.after,
    worse: r => r.before && !r.after,
    lost: r => r.lost,
    review: r => r.review,
    corrected: r => r.corrected,
    persistent: r => r.persistent?.length > 0,
    missed: r => r.risk !== undefined && !r.review && !r.after,
    fail: r => !r.after,
    both: r => r.before && r.after,
    cursive: r => r.group === "崩し字候補",
    dense: r => r.dense
  };
  const order = [];
  rows.forEach((r, i) => {
    if (predicates[filter](r) && r.id.includes(q)) order.push(i);
  });
  const key = i => {
    const [a, b] = rows[i][size];
    return {default: i, gain: a - b, drop: b - a, low: b, risk: -(rows[i].risk ?? 0)}[sort];
  };
  return order.sort((a,b) => key(a) - key(b));
}

export function sourceRect(column, size, inputSide) {
  if (column < 0) return [1024, 0, inputSide, inputSide];
  if (!sizes.includes(size) || column > 3) throw RangeError("outside the atlas");
  const top = sizes.filter(s => s < size).reduce((a, b) => a + b, 0);
  return [column * size, top, size, size];
}
