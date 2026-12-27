const WEIGHTS = [300, 400, 500, 600, 700];
const STORAGE_KEY = "bunsen_compare_v020_reviews";
let MJ = [], GJ = [], JP90 = [];
let tab = "all", page = 1;
let reviews = JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}");
const loadedChunks = new Map();

function saveReviews() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(reviews));
  document.getElementById("chkCount").textContent = Object.keys(reviews).length;
}

async function ensureChunk(style, faceGroup, cid) {
  const cidStr = typeof cid === "number" ? String(cid).padStart(3, "0") : String(cid);
  const key = `${style}-${faceGroup}-${cidStr}`;
  if (loadedChunks.has(key)) return loadedChunks.get(key);
  const fam = `BunsenCmp_${style}_${faceGroup}_${cidStr}`;
  const url = `/bunsen/compare/woff2/${key}.woff2`;
  const face = new FontFace(fam, `url(${url})`, { weight: "300 700", style: "normal" });
  const p = face.load().then((loaded) => {
    document.fonts.add(loaded);
    return fam;
  });
  loadedChunks.set(key, p);
  return p;
}

async function loadPageFonts(slice, isGj) {
  const fg = isGj ? "gj" : "mj";
  const cids = [...new Set(slice.map((it) => it.cid))];
  const st = document.getElementById("fontStatus");
  st.textContent = `WOFF2読込中 (${cids.map(c => `#${c}`).join(",")})...`;
  const tasks = [];
  for (const cid of cids) {
    tasks.push(ensureChunk("mincho", fg, cid));
    tasks.push(ensureChunk("gothic", fg, cid));
  }
  if (isGj && slice.some((it) => it.useMinchoPup)) {
    tasks.push(ensureChunk("mincho", "gj", "pup"));
  }
  await Promise.all(tasks);
  st.textContent = `WOFF2読込済 (${tasks.length} subset)`;
}

function getFiltered() {
  const q = document.getElementById("search").value.trim().toLowerCase();
  let list = [];
  if (tab === "gj") {
    list = GJ.map(([gn, ch, code, cid, useMinchoPup]) => ({
      key: `gj:${gn}`, gid: gn, name: gn, cat: "gj", text: ch, code, cid, isGj: true,
      feat: "", useMinchoPup: Boolean(useMinchoPup),
    }));
  } else if (tab === "jp90") {
    list = JP90.map(([ch, code, fromN, toN, cid]) => ({
      key: `jp90:${code}`, gid: `${fromN}→${toN}`, name: `${fromN}→${toN}`, cat: "t2", text: ch, code, cid, isGj: false,
      feat: "", useMinchoPup: false,
    }));
  } else {
    for (const [gid, gn, cat, text, code, hasIvs, isJp90, cid, feat] of MJ) {
      if (tab === "orphan") {
        if (cat !== "orphan") continue;
      } else if (tab !== "checked") {
        if (cat === "orphan") continue;
        if (tab === "t1" && cat !== "t1") continue;
        if (tab === "t2" && cat !== "t2") continue;
        if (tab === "ivs" && !hasIvs) continue;
      }
      const key = `mj:${gid}`;
      if (tab === "checked" && !reviews[key]) continue;
      list.push({ key, gid, name: gn, cat, text, code, cid, isGj: false, feat: feat || "", useMinchoPup: false });
    }
  }
  if (q) {
    list = list.filter((it) =>
      it.text.toLowerCase().includes(q) ||
      it.code.toLowerCase().includes(q) ||
      String(it.gid).toLowerCase().includes(q) ||
      it.name.toLowerCase().includes(q)
    );
  }
  return list;
}

function buildWeightStrip(fam, text, px, jp90, vert, feat) {
  const strip = document.createElement("div");
  strip.className = "weights-strip";
  for (const w of WEIGHTS) {
    const cell = document.createElement("div");
    cell.className = "w-cell";
    const lbl = document.createElement("span");
    lbl.className = "w-label";
    lbl.textContent = String(w);
    const glyph = document.createElement("span");
    glyph.className = `glyph w-${w}` + (jp90 ? " jp90" : "") + (vert ? " vert" : "") + (feat ? ` feat-${feat}` : "");
    glyph.style.fontFamily = `'${fam}', sans-serif`;
    glyph.style.fontSize = `${px}px`;
    glyph.textContent = text || "□";
    cell.appendChild(lbl);
    cell.appendChild(glyph);
    strip.appendChild(cell);
  }
  return strip;
}

async function render() {
  const px = document.getElementById("px").value;
  const jp90 = document.getElementById("jp90Chk").checked;
  const vert = document.getElementById("vertChk").checked;
  const ps = parseInt(document.getElementById("pageSize").value, 10);

  const items = getFiltered();
  const totalPages = Math.max(1, Math.ceil(items.length / ps));
  if (page > totalPages) page = totalPages;
  const slice = items.slice((page - 1) * ps, page * ps);

  document.getElementById("pageInfo").textContent =
    `全 ${items.length.toLocaleString()} 件中 ${items.length ? (page - 1) * ps + 1 : 0}〜${Math.min(page * ps, items.length)} 件 (${page} / ${totalPages} 頁)`;
  document.getElementById("jumpPage").value = page;

  const isGj = tab === "gj";
  if (slice.length > 0) {
    try { await loadPageFonts(slice, isGj); } catch (e) { console.error(e); }
  }

  const container = document.getElementById("rows");
  container.innerHTML = "";
  const frag = document.createDocumentFragment();
  const fg = isGj ? "gj" : "mj";

  for (const it of slice) {
    const rev = reviews[it.key];
    const row = document.createElement("div");
    row.className = "row" + (rev ? " checked" : "");
    const cidStr = String(it.cid).padStart(3, "0");
    const mFam = it.useMinchoPup ? "BunsenCmp_mincho_gj_pup" : `BunsenCmp_mincho_${fg}_${cidStr}`;
    const gFam = `BunsenCmp_gothic_${fg}_${cidStr}`;
    const badgeLabel = it.cat === "t1" ? "IPAex" : (it.cat === "t2" ? "IPAmj変換" : (it.cat === "orphan" ? "未参照" : "GJ"));

    const meta = document.createElement("div");
    meta.className = "meta-col";
    const badge = document.createElement("span");
    badge.className = `badge ${it.cat}`;
    badge.textContent = badgeLabel;
    const bold = document.createElement("b");
    bold.textContent = it.code || it.name;
    meta.appendChild(badge);
    meta.appendChild(document.createElement("br"));
    meta.appendChild(bold);
    meta.appendChild(document.createElement("br"));
    meta.appendChild(document.createTextNode(`GID/ID: ${it.gid} (${it.name})`));

    const mStrip = buildWeightStrip(mFam, it.text, px, jp90, vert, it.feat);
    const gStrip = buildWeightStrip(gFam, it.text, px, jp90, vert, it.feat);

    const revCol = document.createElement("div");
    revCol.className = "review-col";
    const lbl = document.createElement("label");
    const chk = document.createElement("input");
    chk.type = "checkbox";
    chk.checked = Boolean(rev);
    lbl.appendChild(chk);
    lbl.appendChild(document.createTextNode(" おかしい"));
    const note = document.createElement("input");
    note.type = "text";
    note.placeholder = "メモ（任意）";
    note.value = rev ? (rev.note || "") : "";
    revCol.appendChild(lbl);
    revCol.appendChild(note);

    chk.onchange = () => {
      if (chk.checked) {
        reviews[it.key] = { key: it.key, gid: it.gid, code: it.code, name: it.name, note: note.value };
        row.classList.add("checked");
      } else {
        delete reviews[it.key];
        row.classList.remove("checked");
      }
      saveReviews();
    };
    note.oninput = () => {
      if (!chk.checked && note.value.trim()) {
        chk.checked = true;
        row.classList.add("checked");
      }
      if (chk.checked) {
        reviews[it.key] = { key: it.key, gid: it.gid, code: it.code, name: it.name, note: note.value };
        saveReviews();
      }
    };

    row.appendChild(meta);
    row.appendChild(mStrip);
    row.appendChild(gStrip);
    row.appendChild(revCol);
    frag.appendChild(row);
  }
  container.appendChild(frag);
}

async function init() {
  const [mj, gj, jp90] = await Promise.all([
    fetch("data/mj.json").then((r) => r.json()),
    fetch("data/gj.json").then((r) => r.json()),
    fetch("data/jp90.json").then((r) => r.json()),
  ]);
  MJ = mj; GJ = gj; JP90 = jp90;
  saveReviews();
  render();
}

document.getElementById("tabs").onclick = (e) => {
  const btn = e.target.closest("button");
  if (!btn) return;
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.remove("active"));
  btn.classList.add("active");
  tab = btn.dataset.tab;
  page = 1;
  render();
};
document.getElementById("px").oninput = (e) => {
  document.getElementById("pxVal").textContent = e.target.value + "px";
  render();
};
["jp90Chk", "vertChk", "pageSize"].forEach((id) => {
  document.getElementById(id).onchange = () => { page = 1; render(); };
});
document.getElementById("search").oninput = () => { page = 1; render(); };
document.getElementById("prevBtn").onclick = () => { if (page > 1) { page--; render(); } };
document.getElementById("nextBtn").onclick = () => { page++; render(); };
document.getElementById("jumpPage").onchange = (e) => { page = Math.max(1, parseInt(e.target.value, 10) || 1); render(); };

document.getElementById("exportBtn").onclick = () => {
  const items = Object.values(reviews);
  const payload = {
    version: "0.20.0",
    reviewed_at: new Date().toISOString(),
    count: items.length,
    items,
  };
  const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "bunsen-v0.20.0-review.json";
  a.click();
};
document.getElementById("importBtn").onclick = () => document.getElementById("importFile").click();
document.getElementById("importFile").onchange = async (e) => {
  const f = e.target.files[0];
  if (!f) return;
  const data = JSON.parse(await f.text());
  if (Array.isArray(data.items)) {
    reviews = {};
    for (const item of data.items) reviews[item.key] = item;
    saveReviews();
    render();
  }
};

init();
