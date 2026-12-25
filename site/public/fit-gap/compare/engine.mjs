// Read only the byte ranges used by the selected glyph. Pages are cut
// verbatim from verified release files before gzip, including OTC offsets.
import {grain, reader, faces, glyphId, glyphSlot, stride} from "./raster.mjs";

async function binary(path, signal) {
  const r = await fetch(path, {signal});
  if (!r.ok) throw Error(`${path} を取得できません（${r.status}）`);
  return new Uint8Array(await r.arrayBuffer());
}

async function unpack(bytes) {
  const data = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
  return new Uint8Array(await new Response(data).arrayBuffer());
}

const parse = bytes => JSON.parse(new TextDecoder().decode(bytes));
async function verify(bytes, expected) {
  const raw = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  if (Array.from(raw, n => n.toString(16).padStart(2, "0")).join("") !== expected) {
    throw Error("データの検証に失敗しました。ページを再読み込みしてください。");
  }
  return bytes;
}

async function readPage(hash) {
  return unpack(await verify(await binary("pages/" + hash + ".bin"), hash));
}

// Warm pages live for as long as a face is open. Each selected glyph keeps
// its own working set, even while the next selection loads in the background.
export function engine(layout, module, get = readPage) {
  const slots = faces(layout.profile);
  if (layout.grain !== grain || layout.slots.length !== slots.length) throw Error("分割形式が違います");
  const hot = layout.sizes.map(() => new Map());
  const recent = new Map();
  const init = new Map();
  let active = [];
  const length = (fd, n) => Math.min(grain, layout.sizes[fd] - n * grain);
  const ft = reader(module, layout.sizes, (fd, offset, target) => {
    let i = 0;
    while (i < target.length) {
      const page = Math.floor(offset / grain);
      const pos = offset % grain;
      const src = hot[fd].get(page) || active[fd]?.get(page);
      if (!src || pos >= src.length) throw Error(`未取得のフォントデータ ${fd}/${page}`);
      const n = Math.min(src.length - pos, target.length - i);
      target.set(src.subarray(pos,pos+n), i);
      offset += n;
      i += n;
    }
  }, layout.profile);
  async function start(s, fd) {
    const {warm, init} = layout.slots[s];
    const data = await get(warm);
    let pos = 0;
    for (const page of init) {
      const end = pos + length(fd,page);
      hot[fd].set(page, data.subarray(pos,end));
      pos = end;
    }
    if (pos !== data.length) throw Error("共通テーブルのサイズが違います");
    ft.init(s);
  }

  async function prepare(s, gid, work) {
    const [fd] = slots[s];
    if (!init.has(s)) init.set(s, start(s, fd).catch(e => { init.delete(s); throw e; }));
    await Promise.all([init.get(s), ...layout.slots[s].per[gid].map(async p => {
      if (hot[fd].has(p)) return;
      const hash = layout.chunks[fd][p];
      const item = recent.get(hash) || get(hash).catch(e => { recent.delete(hash); throw e; });
      recent.delete(hash);
      recent.set(hash, item);
      if (recent.size > 384) recent.delete(recent.keys().next().value);
      const bytes = await item;
      if (bytes.byteLength !== length(fd,p)) throw Error("字形データのサイズが違います");
      work[fd].set(p, bytes);
    })]);
  }

  return async (row, faces = [0,1,2,3]) => {
    const work = layout.sizes.map(() => new Map());
    const ids = new Map();
    for (const f of faces) {
      const gid = glyphId(row,f);
      if (gid) ids.set(glyphSlot(row[0],f,layout.profile),gid);
    }
    await Promise.all([...ids].map(([s,gid]) => prepare(s,gid,work)));
    const memo = new Map();
    return (f, w, px) => {
      const s = glyphSlot(row[0],f,layout.profile);
      const id = ids.get(s);
      if (!id) return null;
      if (f === 0) w = 400;
      const key = s*1000000 + w*1000 + px;
      if (!memo.has(key)) {
        active = work;
        memo.set(key, ft.draw(s,id,w,px));
        if (memo.size > 160) memo.delete(memo.keys().next().value);
      }
      return memo.get(key);
    };
  };
}

export async function openStudy() {
  if (!globalThis.crypto?.subtle || !globalThis.DecompressionStream) {
    throw Error("新しいブラウザで localhost または HTTPS から開いてください。");
  }
  const [layoutData, rosterData, wasm, manifest] = await Promise.all([
    binary("layout.bin").then(unpack), binary("roster.bin").then(unpack),
    binary("fit.wasm"), binary("metrics.json").then(parse),
  ]);
  await verify(layoutData, manifest.layout);
  const layout = parse(layoutData);
  if (manifest.version !== 1 || layout.version !== 1 || manifest.stride !== stride) {
    throw Error("測定データの版が違います");
  }
  await Promise.all([verify(rosterData, layout.roster), verify(wasm, layout.wasm)]);
  const {rows} = parse(rosterData);
  const glyph = engine(layout, await WebAssembly.compile(wasm));
  const cache = new Map();
  async function metrics(px, w, signal) {
    const key = px + "/" + w;
    if (cache.has(key)) return cache.get(key);
    const digest = manifest.frames[key];
    if (!digest) throw Error("この太さの集計は未作成です");
    const data = await verify(await binary("metrics/" + key + ".bin",signal), digest);
    if (data.length !== rows.length * stride * 2) throw Error("スコア件数が一致しません");
    const frame = {score: new Uint16Array(data.buffer), bytes: data};
    cache.set(key, frame);
    if (cache.size > 10) cache.delete(cache.keys().next().value);
    return frame;
  }
  return {rows,glyph,metrics,profile:layout.profile,sizes:layout.dimensions||[24,128],linked:!!manifest.linked};
}
