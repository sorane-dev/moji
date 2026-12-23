// The seven independent inputs in released Mincho fonts. GJ in both new
// collections is bit-identical except for the OpenType checksum adjustment.
export const slots = [
  [0, 0, 61360], [2, 0, 61360], [3, 0, 65471], [4, 0, 65471],
  [1, 0, 9422], [2, 1, 9422], [4, 1, 9422],
];
export const faces = profile => profile==="compact" ? [
  [0,0,61360],[2,0,61360],[3,0,61360],[4,0,61360],
  [1,0,9422],[2,1,9422],[3,1,9422],[4,1,9422],
] : slots;
export const grain = 65536;
export const missing = 65535;
export const stride = 15;
export const pairs = [[1, 0], [2, 0], [3, 0], [1, 2], [2, 3], [1, 3]];
export const glyphSlot = (group, index, profile) => group ? profile==='compact' ? 4+index : [4,5,5,6][index] : index;
export const glyphId = (row, index) => index < 2 ? row[1] : row[2];

export function reader(wasm, sizes, read, profile) {
  const compact = profile==='compact';
  const {exports: api} = new WebAssembly.Instance(wasm, {
    fit: {
      read(file, offset, size, ptr) {
        if (offset < 0 || size < 0 || offset + size > sizes[file]) throw Error("書体範囲外の読み取り");
        read(file, offset, new Uint8Array(api.memory.buffer, ptr, size));
        return size;
      },
    },
    wasi_snapshot_preview1: {
      environ_sizes_get(count, bytes) {
        const mem = new DataView(api.memory.buffer);
        mem.setUint32(count, 0, true);
        mem.setUint32(bytes, 0, true);
        return 0;
      },
      environ_get() { return 0; },
      proc_exit(code) { throw Error("FreeType aborted " + code); },
    },
  });
  api._initialize();
  return {
    init(slot) {
      const [file, face, count] = faces(profile)[slot];
      const flags = +(file >= 2) | (compact ? 2 : 0) | (compact && file === 4 ? 4 : 0);
      const actual = api.open_face(slot, file, sizes[file], face, flags);
      if (actual !== count) throw Error("利用できないフォント面 " + slot + " (" + actual + ")");
    },
    draw(slot, gid, weight, px) {
      const at = api.draw(slot, gid, weight, px);
      if (!at) throw Error("字形を描画できません " + [slot, gid, weight, px].join("/"));
      const [ptr, w, h, x, y, advance] = new Int32Array(api.memory.buffer, at, 6);
      return {w, h, x, y, px, advance, data: new Uint8Array(api.memory.buffer, ptr, w * h).slice()};
    },
  };
}

// Compare the full grayscale masks on a common baseline, even for overhangs
// and combining signs outside the em. Never recenter or crop before scoring.
export function ink(mask) {
  if (mask.sum === undefined) {
    const data = mask.data;
    let s = 0;
    for (let i = 0; i < data.length; i++) s += data[i];
    mask.sum = s;
  }
  return mask.sum;
}

export function overlap(a, b) {
  if (!a || !b) return null;
  if (a.px !== b.px) throw Error("異なる描画サイズ");
  if (a === b) return 1;
  const x = Math.max(a.x, b.x), right = Math.min(a.x + a.w, b.x + b.w);
  const yEnd = Math.min(a.y + a.h, b.y + b.h);
  let common = 0;
  for (let y = Math.max(a.y, b.y); y < yEnd; y++) {
    const ia = (y - a.y) * a.w - a.x, ib = (y - b.y) * b.w - b.x;
    for (let k = x; k < right; k++) common += Math.min(a.data[ia + k], b.data[ib + k]);
  }
  const total = ink(a) + ink(b) - common;
  return total ? common / total : null;
}

export function fixedIoU(a, b) {
  const score = overlap(a, b);
  return score === null ? missing : Math.round(score * 65534);
}

export function coverage(mask) {
  return mask ? Math.round(ink(mask) * 32768 / (255 * mask.px * mask.px)) : missing;
}
