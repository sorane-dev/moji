import {missing, stride, overlap, ink} from "./raster.mjs";

export let compact = false;
const standardNames = ["原字", "文選明朝", "文選KAGE明朝", "旧KAGE"];
export let names = standardNames;
export function useProfile(profile) {
  compact = profile === "compact";
  names = compact ? ["原字", "軽量版", "v0.10", "画面版"] : standardNames;
}
export function scopes() {
  if (!compact) return filters;
  const {pan, kage, mj, ...rest} = filters;
  return {...rest, full: ["MJ 全体", filters.full[1]], mj: ["MJ 共通（v0.10）", mj[1]]};
}
export const modes = {ref: "原字との重なり", own: "400との重なり", pair: "2書体の重なり"};
export const versions = {
  current: [1,2], old: [1,3], pan: [2,3],
};
export const filters = {
  mj: ["MJ 共通", r => r[0] === 0 && r[6] === "common"],
  ivs: ["MJ 異体字", r => r[0] === 0 && r[1] && r[2] && r[4].some(s => s.includes(" "))],
  gj: ["GJ 全体", r => r[0] === 1],
  ai: ["GJ AI補完", r => r[6] === "ai" || r[6] === "review"],
  review: ["GJ 要確認", r => r[6] === "review"],
  plain: ["GJ 公式対応", r => r[0] === 1 && r[6] === "common"],
  vertical: ["MJ 縦用", r => r[6] === "vertical"],
  duo: ["MJ 文選明朝のみ", r => r[6] === "duo"],
  pan: ["MJ 文選KAGE明朝のみ", r => r[6] === "pan"],
  full: ["MJ 文選明朝全体", r => r[0] === 0 && r[1]],
  kage: ["MJ 文選KAGE明朝全体", r => r[0] === 0 && r[2]],
  all: ["すべて", () => true],
};
export const category = row => ({common: row[0] ? "gj" : "mj", ai:"ai", review:"review",
  vertical:"vertical", duo:"duo", pan:"pan"})[row[6]];

export function pair(row, version) {
  return !compact && row[0] ? versions.old : versions[version];
}
export function label(row, f) {
  if (!f) return row[0] ? "追加文字行政事務標準明朝" : "IPAmj明朝";
  if (!compact && row[0] && f === 1) return "明朝2書体共通";
  return names[f];
}
export function auditKey(r) {
  return r[5] ? (r[0] ? "acgjm:" : "IPAmj:") + r[1] : "";
}
export function sequence(s) {
  return String.fromCodePoint(...s.split(" ").map(n => Number.parseInt(n,16)));
}
export function code(s) {
  return "U+" + s.replaceAll(" ", " U+");
}

// Names, code sequences and typed text (including variation selectors).
// Match a single base with its variants, a full sequence with that IVS only.
export function query(q) {
  const value = q.trim();
  if (!value) return () => true;
  let target = value.toUpperCase().replaceAll("U+", "").replace(/\s+/g," ");
  if (/^[0-9A-F]{4,6}( [0-9A-F]{4,6})?$/.test(target)) {
    target = target.split(" ").map(c => parseInt(c,16).toString(16).toUpperCase().padStart(4,"0")).join(" ");
  } else if ([...value].length === 1 || /[^\x00-\x7f]/.test(value)) {
    target = [...value].map(ch => ch.codePointAt(0).toString(16).toUpperCase().padStart(4,"0")).join(" ");
  } else {
    const key = value.toLowerCase();
    return r => r[3].includes(target) || r[5].includes(key) || auditKey(r).toLowerCase() === key;
  }
  return r => r[4].some(s => s === target || s.startsWith(target + " "));
}

export function counters(mask) {
  if (!mask) return null;
  if (mask.count !== undefined) return mask.count;
  const width = mask.w+2, height = mask.h+2;
  const paper = new Uint8Array(width*height).fill(1);
  for (let y=0; y<mask.h; y++) for (let x=0; x<mask.w; x++) {
    if (mask.data[y*mask.w+x] >= 128) paper[(y+1)*width+x+1] = 0;
  }
  const stack = new Int32Array(paper.length);
  let count = -1;
  for (let i=0; i<paper.length; i++) {
    if (!paper[i]) continue;
    count++;
    let n = 1;
    stack[0] = i;
    paper[i] = 0;
    while (n) {
      const t = stack[--n];
      for (const d of [t-1,t+1,t-width,t+width]) if (paper[d]) {
        stack[n++] = d;
        paper[d] = 0;
      }
    }
  }
  return mask.count = count;
}

export function compare(a,b) {
  if (!a || !b) return null;
  return {value:overlap(a,b), holes:counters(a)-counters(b), area:(ink(a)-ink(b))/(a.px*a.px*255)};
}

export function measure(frame, base, i, a, b, mode) {
  // In 'own' mode, b is the same slot as a in the weight 400 matrix.
  const j = i * stride, k = j * 2 + 26;
  const col = mode === "own" ? a+5 : !b ? a-1 : a===2 ? 4 : b===2 ? 3 : 5;
  const value = frame.score[j + col];
  if (value === missing) return null;
  return {
    value: value / 65534,
    holes: frame.bytes[k+a] - base.bytes[k+b],
    area: (frame.score[j+9+a] - base.score[j+9+b]) / 32768,
  };
}

export function report(rows, ids, frame, regular, version, mode, sort, flag) {
  const records = [];
  const summary = [0,1].map(() => ({n:0, total:0, changed:0, size:0}));
  for (const i of ids) {
    const [a,b] = pair(rows[i],version);
    const judge = f => mode === "own" ? measure(frame,regular,i,f,f,mode)
      : measure(frame,frame,i,f,0,mode);
    // The rightmost card shows B minus A. Use that sign for sorting and filters too.
    let x = mode === "pair" ? measure(frame,frame,i,a,b,mode) : judge(a);
    if (mode === "pair" && x) x = {value:x.value,holes:-x.holes,area:-x.area};
    const y = mode === "pair" ? null : judge(b);
    if (flag === "diff" && !x?.holes && !y?.holes) continue;
    if (flag === "less" && !(x?.holes<0 || y?.holes<0)) continue;
    if (flag === "more" && !(x?.holes>0 || y?.holes>0)) continue;
    if (flag === "same" && ((!x && !y) || x?.holes || y?.holes)) continue;
    for (const [j, v] of [x,y].entries()) if (v) {
      const slot = summary[j];
      slot.n++;
      slot.total += v.value;
      slot.changed += +(v.holes !== 0);
      slot.size += v.area;
    }
    let rank = i;
    if (sort === "a") rank = x?.value ?? 2;
    if (sort === "b") rank = y?.value ?? 2;
    if (sort === "close") rank = -Math.max(x?.value ?? -1, y?.value ?? -1);
    if (sort === "gap") rank = x && y ? -Math.abs(x.value-y.value) : 2;
    if (sort === "counter") rank = -Math.max(Math.abs(x?.holes ?? 0), Math.abs(y?.holes ?? 0));
    if (sort === "area") rank = -Math.max(Math.abs(x?.area ?? 0), Math.abs(y?.area ?? 0));
    records.push({i,x,y,rank});
  }
  if (sort !== "id") records.sort((a,b) => a.rank-b.rank || a.i-b.i);
  return {records,summary};
}
