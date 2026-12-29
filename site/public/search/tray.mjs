/**
 * Cross-site character tray ("作業かご / 文選トレイ") for moji search pages:
 * - Persisted in localStorage (`moji.search.tray.v1`, max 64 items)
 * - Strictly CSP compliant (no inline scripts/styles, DOM API only — no innerHTML)
 * - Cross-tab synchronization via the `storage` event
 * - One-click handoff to /search (compare), /check (preflight), Markdown, CSV/TSV
 */

import { loadBunsenGlyphs } from "./bunsen-font.mjs";

export const TRAY_STORAGE_KEY = "moji.search.tray.v1";
export const MAX_TRAY_ITEMS = 64;
const MAX_NOTE_LEN = 120;

function sanitizeItem(raw) {
  if (!raw || typeof raw !== "object") return null;
  const id = typeof raw.id === "string" ? raw.id.trim() : "";
  if (!id) return null;
  return {
    id: id.slice(0, 80),
    glyph: typeof raw.glyph === "string" ? raw.glyph.slice(0, 16) : "",
    cp932: typeof raw.cp932 === "string" ? raw.cp932.slice(0, 80) : "",
    jis: typeof raw.jis === "string" ? raw.jis.slice(0, 80) : "",
    note: typeof raw.note === "string" ? raw.note.slice(0, MAX_NOTE_LEN) : "",
    addedAt: Number.isFinite(raw.addedAt) ? raw.addedAt : 0,
  };
}

export function loadTray(storage = globalThis.localStorage) {
  if (!storage || typeof storage.getItem !== "function") return [];
  try {
    const raw = storage.getItem(TRAY_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    const out = [];
    const seen = new Set();
    for (const entry of parsed) {
      const clean = sanitizeItem(entry);
      if (clean && !seen.has(clean.id)) {
        seen.add(clean.id);
        out.push(clean);
      }
    }
    return out.slice(-MAX_TRAY_ITEMS);
  } catch {
    return [];
  }
}

export function saveTray(items, storage = globalThis.localStorage) {
  if (!storage || typeof storage.setItem !== "function") return false;
  try {
    storage.setItem(TRAY_STORAGE_KEY, JSON.stringify(items));
    return true;
  } catch {
    return false;
  }
}

export function upsertTrayItem(items, incoming, maxItems = MAX_TRAY_ITEMS) {
  const clean = sanitizeItem(incoming);
  if (!clean) return Array.isArray(items) ? [...items] : [];
  const next = Array.isArray(items) ? items.map((x) => ({ ...x })) : [];
  const idx = next.findIndex((x) => x.id === clean.id);
  if (idx >= 0) {
    const cur = next[idx];
    next[idx] = {
      ...cur,
      glyph: clean.glyph || cur.glyph,
      cp932: clean.cp932 || cur.cp932,
      jis: clean.jis || cur.jis,
      note: cur.note || clean.note,
    };
    return next;
  }
  next.push({
    ...clean,
    addedAt: clean.addedAt || Date.now(),
  });
  const cap = Math.max(1, Math.floor(maxItems) || MAX_TRAY_ITEMS);
  return next.length > cap ? next.slice(next.length - cap) : next;
}

export function removeTrayItem(items, id) {
  if (!Array.isArray(items)) return [];
  return items.filter((x) => x.id !== id);
}

export function updateTrayNote(items, id, note) {
  if (!Array.isArray(items)) return [];
  const trimmed = typeof note === "string" ? note.slice(0, MAX_NOTE_LEN) : "";
  return items.map((x) => (x.id === id ? { ...x, note: trimmed } : { ...x }));
}

export function charDetailHref(id) {
  return `/char/${encodeURIComponent(id)}`;
}

export function buildTrayCompareUrl(items, maxChars = 16) {
  if (!Array.isArray(items)) return null;
  const glyphs = [];
  for (const item of items) {
    if (item?.glyph) glyphs.push(item.glyph);
    if (glyphs.length >= maxChars) break;
  }
  if (glyphs.length < 2) return null;
  return `/search?q=${encodeURIComponent(glyphs.join(""))}`;
}

export function buildTrayCheckUrl(items) {
  if (!Array.isArray(items)) return null;
  const glyphs = items.filter((it) => it?.glyph).map((it) => it.glyph);
  if (glyphs.length === 0) return null;
  return `/check?text=${encodeURIComponent(glyphs.join(""))}`;
}

export function buildTrayTestString(items) {
  if (!Array.isArray(items)) return "";
  return items.map((it) => it?.glyph || it?.id || "").join("");
}

function escapeCsvCell(value, delimiter) {
  const s = value == null ? "" : String(value);
  if (delimiter === ",") {
    if (/[",\r\n]/.test(s)) {
      return `"${s.replaceAll('"', '""')}"`;
    }
    return s;
  }
  return s.replaceAll("\t", " ").replaceAll("\r", " ").replaceAll("\n", " ");
}

export function formatTrayDelimited(items, delimiter = ",") {
  const header = ["番号", "文字", "識別子", "CP932", "JIS/規格", "メモ"];
  const lines = [header.map((c) => escapeCsvCell(c, delimiter)).join(delimiter)];
  (items || []).forEach((item, idx) => {
    lines.push(
      [
        String(idx + 1),
        item.glyph || "",
        item.id || "",
        item.cp932 || "",
        item.jis || "",
        item.note || "",
      ]
        .map((c) => escapeCsvCell(c, delimiter))
        .join(delimiter),
    );
  });
  return `\uFEFF${lines.join("\r\n")}\r\n`;
}

function escapeMdCell(value) {
  return String(value ?? "")
    .replaceAll("|", "\\|")
    .replaceAll("\r", " ")
    .replaceAll("\n", " ");
}

export function formatTrayMarkdown(items) {
  const lines = [
    "| # | 文字 | 識別子 | CP932 | JIS/規格 | メモ |",
    "| --- | --- | --- | --- | --- | --- |",
  ];
  (items || []).forEach((item, idx) => {
    lines.push(
      `| ${idx + 1} | ${escapeMdCell(item.glyph)} | ${escapeMdCell(item.id)} | ${escapeMdCell(item.cp932)} | ${escapeMdCell(item.jis)} | ${escapeMdCell(item.note)} |`,
    );
  });
  return `${lines.join("\n")}\n`;
}

function triggerDownload(doc, filename, mime, content) {
  if (typeof Blob !== "function" || !globalThis.URL?.createObjectURL) return;
  const blob = new Blob([content], { type: mime });
  const url = globalThis.URL.createObjectURL(blob);
  const a = doc.createElement("a");
  a.setAttribute("href", url);
  a.setAttribute("download", filename);
  doc.body.appendChild(a);
  a.click();
  a.remove();
  globalThis.URL.revokeObjectURL(url);
}

async function copyText(clipboard, text, btn, doneLabel = "コピー済み") {
  if (!text) return;
  const orig = btn.getAttribute("data-orig-label") || btn.textContent || "";
  btn.setAttribute("data-orig-label", orig);
  try {
    if (clipboard && typeof clipboard.writeText === "function") {
      await clipboard.writeText(text);
      btn.textContent = doneLabel;
      btn.classList.add("is-copied");
      setTimeout(() => {
        btn.textContent = orig;
        btn.classList.remove("is-copied");
      }, 1400);
    }
  } catch {
    btn.textContent = "失敗";
    setTimeout(() => {
      btn.textContent = orig;
    }, 1400);
  }
}

function readButtonItem(btn) {
  return {
    id: btn.getAttribute("data-tray-id") || "",
    glyph: btn.getAttribute("data-tray-glyph") || "",
    cp932: btn.getAttribute("data-tray-cp932") || "",
    jis: btn.getAttribute("data-tray-jis") || "",
    note: "",
  };
}

export function initSearchTray(doc = globalThis.document, options = {}) {
  if (!doc || !doc.body || typeof doc.createElement !== "function") return;
  const storage = options.storage ?? globalThis.localStorage;
  const clipboard = options.clipboard ?? globalThis.navigator?.clipboard;
  const loadGlyphs = options.loadBunsenGlyphs ?? loadBunsenGlyphs;

  let items = loadTray(storage);
  let expanded = false;

  // Build persistent dock via DOM API (no innerHTML)
  const dock = doc.createElement("aside");
  dock.className = "moji-tray-dock";
  dock.setAttribute("aria-label", "作業かご（文選トレイ）");

  const bar = doc.createElement("div");
  bar.className = "tray-dock-bar";

  const toggleBtn = doc.createElement("button");
  toggleBtn.type = "button";
  toggleBtn.className = "tray-dock-toggle";
  toggleBtn.setAttribute("aria-expanded", "false");

  const previewSpan = doc.createElement("span");
  previewSpan.className = "tray-dock-preview bunsen-glyph";

  bar.appendChild(toggleBtn);
  bar.appendChild(previewSpan);
  dock.appendChild(bar);

  const panel = doc.createElement("div");
  panel.className = "tray-dock-panel";
  panel.hidden = true;

  const actions = doc.createElement("div");
  actions.className = "tray-dock-actions";

  const compareLink = doc.createElement("a");
  compareLink.className = "tool-link";
  compareLink.textContent = "並べて比較";

  const checkLink = doc.createElement("a");
  checkLink.className = "tool-link";
  checkLink.textContent = "まとめてチェック";

  const copyStrBtn = doc.createElement("button");
  copyStrBtn.type = "button";
  copyStrBtn.className = "secondary-btn";
  copyStrBtn.textContent = "文字列コピー";

  const copyMdBtn = doc.createElement("button");
  copyMdBtn.type = "button";
  copyMdBtn.className = "secondary-btn";
  copyMdBtn.textContent = "Markdown 表コピー";

  const csvBtn = doc.createElement("button");
  csvBtn.type = "button";
  csvBtn.className = "secondary-btn";
  csvBtn.textContent = "CSV";

  const tsvBtn = doc.createElement("button");
  tsvBtn.type = "button";
  tsvBtn.className = "secondary-btn";
  tsvBtn.textContent = "TSV";

  const clearBtn = doc.createElement("button");
  clearBtn.type = "button";
  clearBtn.className = "secondary-btn";
  clearBtn.textContent = "空にする";

  actions.appendChild(compareLink);
  actions.appendChild(checkLink);
  actions.appendChild(copyStrBtn);
  actions.appendChild(copyMdBtn);
  actions.appendChild(csvBtn);
  actions.appendChild(tsvBtn);
  actions.appendChild(clearBtn);

  const statusEl = doc.createElement("p");
  statusEl.className = "secondary tray-dock-status";
  statusEl.setAttribute("role", "status");

  const listEl = doc.createElement("ul");
  listEl.className = "tray-items";

  panel.appendChild(actions);
  panel.appendChild(statusEl);
  panel.appendChild(listEl);
  dock.appendChild(panel);
  doc.body.appendChild(dock);

  const syncAddButtons = () => {
    const idSet = new Set(items.map((x) => x.id));
    for (const btn of doc.querySelectorAll("[data-tray-add]")) {
      const id = btn.getAttribute("data-tray-id") || "";
      const inTray = idSet.has(id);
      const compact = btn.classList.contains("tray-add-btn-compact");
      const baseLabel = btn.getAttribute("data-tray-label") || btn.textContent || "+ かご";
      btn.setAttribute("data-tray-label", baseLabel);
      btn.classList.toggle("is-in-tray", inTray);
      btn.setAttribute("aria-pressed", inTray ? "true" : "false");
      if (inTray) {
        btn.textContent = compact ? "✓" : "かご済 ✓";
        btn.setAttribute("title", "作業かごから外す");
      } else {
        btn.textContent = baseLabel;
        btn.setAttribute("title", "作業かごに入れる");
      }
    }
  };

  const renderDock = () => {
    toggleBtn.textContent = `作業かご (${items.length})`;
    toggleBtn.setAttribute("aria-expanded", expanded ? "true" : "false");
    dock.classList.toggle("is-expanded", expanded);
    panel.hidden = !expanded;

    const previewChars = items
      .slice(-8)
      .map((x) => x.glyph || x.id)
      .join(" ");
    previewSpan.textContent = previewChars;
    if (previewChars) {
      previewSpan.setAttribute("data-bunsen-glyph", previewChars);
    } else {
      previewSpan.removeAttribute("data-bunsen-glyph");
    }

    const cmpUrl = buildTrayCompareUrl(items);
    if (cmpUrl) {
      compareLink.setAttribute("href", cmpUrl);
      compareLink.classList.remove("is-disabled");
      compareLink.removeAttribute("aria-disabled");
    } else {
      compareLink.removeAttribute("href");
      compareLink.classList.add("is-disabled");
      compareLink.setAttribute("aria-disabled", "true");
    }

    const ckUrl = buildTrayCheckUrl(items);
    if (ckUrl) {
      checkLink.setAttribute("href", ckUrl);
      checkLink.classList.remove("is-disabled");
      checkLink.removeAttribute("aria-disabled");
    } else {
      checkLink.removeAttribute("href");
      checkLink.classList.add("is-disabled");
      checkLink.setAttribute("aria-disabled", "true");
    }

    const empty = items.length === 0;
    copyStrBtn.disabled = empty;
    copyMdBtn.disabled = empty;
    csvBtn.disabled = empty;
    tsvBtn.disabled = empty;
    clearBtn.disabled = empty;

    listEl.textContent = "";
    if (empty) {
      const li = doc.createElement("li");
      li.className = "secondary tray-empty";
      li.textContent = "まだ文字がありません。検索結果や文字詳細の「+ かご」から追加できます。";
      listEl.appendChild(li);
    } else {
      for (const item of items) {
        const li = doc.createElement("li");
        li.className = "tray-item";

        const link = doc.createElement("a");
        link.className = "tray-item-glyph bunsen-glyph";
        link.setAttribute("href", charDetailHref(item.id));
        link.setAttribute("title", `${item.id} の詳細を開く`);
        if (item.glyph) {
          link.textContent = item.glyph;
          link.setAttribute("data-bunsen-glyph", item.glyph);
        } else {
          link.textContent = item.id;
          link.classList.add("tray-item-glyph-code");
        }

        const meta = doc.createElement("div");
        meta.className = "tray-item-meta";
        const idLine = doc.createElement("code");
        idLine.textContent = item.id;
        meta.appendChild(idLine);
        if (item.cp932) {
          const cpEl = doc.createElement("small");
          cpEl.textContent = `CP932: ${item.cp932}`;
          meta.appendChild(cpEl);
        }
        if (item.jis) {
          const jisEl = doc.createElement("small");
          jisEl.textContent = item.jis;
          meta.appendChild(jisEl);
        }

        const noteInput = doc.createElement("input");
        noteInput.type = "text";
        noteInput.className = "tray-item-note";
        noteInput.maxLength = MAX_NOTE_LEN;
        noteInput.placeholder = "メモ（用途・外字番号など）";
        noteInput.value = item.note || "";
        noteInput.setAttribute("aria-label", `${item.id} のメモ`);
        noteInput.addEventListener("change", () => {
          items = updateTrayNote(items, item.id, noteInput.value);
          saveTray(items, storage);
        });

        const removeBtn = doc.createElement("button");
        removeBtn.type = "button";
        removeBtn.className = "tray-item-remove";
        removeBtn.textContent = "×";
        removeBtn.setAttribute("aria-label", `${item.id} を作業かごから外す`);
        removeBtn.addEventListener("click", () => {
          items = removeTrayItem(items, item.id);
          saveTray(items, storage);
          renderDock();
          syncAddButtons();
        });

        li.appendChild(link);
        li.appendChild(meta);
        li.appendChild(noteInput);
        li.appendChild(removeBtn);
        listEl.appendChild(li);
      }
    }

    syncAddButtons();
    if (items.length > 0) {
      void loadGlyphs(dock);
    }
  };

  toggleBtn.addEventListener("click", () => {
    expanded = !expanded;
    renderDock();
  });

  copyStrBtn.addEventListener("click", () => {
    void copyText(clipboard, buildTrayTestString(items), copyStrBtn);
  });
  copyMdBtn.addEventListener("click", () => {
    void copyText(clipboard, formatTrayMarkdown(items), copyMdBtn);
  });
  csvBtn.addEventListener("click", () => {
    triggerDownload(
      doc,
      "moji-tray.csv",
      "text/csv;charset=utf-8",
      formatTrayDelimited(items, ","),
    );
  });
  tsvBtn.addEventListener("click", () => {
    triggerDownload(
      doc,
      "moji-tray.tsv",
      "text/tab-separated-values;charset=utf-8",
      formatTrayDelimited(items, "\t"),
    );
  });
  clearBtn.addEventListener("click", () => {
    items = [];
    saveTray(items, storage);
    statusEl.textContent = "作業かごを空にしました。";
    renderDock();
  });

  // Single-item toggle buttons on page
  for (const btn of doc.querySelectorAll("[data-tray-add]")) {
    btn.addEventListener("click", () => {
      const candidate = readButtonItem(btn);
      if (!candidate.id) return;
      const exists = items.some((x) => x.id === candidate.id);
      items = exists
        ? removeTrayItem(items, candidate.id)
        : upsertTrayItem(items, candidate);
      saveTray(items, storage);
      statusEl.textContent = exists
        ? `${candidate.id} を作業かごから外しました。`
        : `${candidate.id} を作業かごに追加しました。`;
      renderDock();
    });
  }

  // Bulk add flagged rows on /check
  for (const btn of doc.querySelectorAll("[data-tray-add-flagged]")) {
    btn.addEventListener("click", () => {
      const trs = [...doc.querySelectorAll("#check-results-table tbody tr")];
      let added = 0;
      for (const tr of trs) {
        if (tr.hidden) continue;
        const warnRaw = tr.getAttribute("data-check-warnings") || "";
        if (!warnRaw) continue;
        const id = tr.getAttribute("data-check-id") || "";
        if (!id) continue;
        const before = items.length;
        items = upsertTrayItem(items, {
          id,
          glyph: tr.getAttribute("data-check-token") || "",
          cp932: tr.getAttribute("data-check-cp932") || "",
          jis: tr.getAttribute("data-check-jis") || "",
          note: "",
        });
        if (items.length > before) added += 1;
      }
      saveTray(items, storage);
      expanded = true;
      statusEl.textContent = added > 0
        ? `警告のある ${added} 件を作業かごに追加しました。`
        : "追加対象の新規項目はありませんでした。";
      renderDock();
    });
  }

  // Bulk add all compared chars on /compare
  for (const btn of doc.querySelectorAll("[data-tray-add-all]")) {
    btn.addEventListener("click", () => {
      let added = 0;
      for (const addBtn of doc.querySelectorAll("[data-tray-add]")) {
        const candidate = readButtonItem(addBtn);
        if (!candidate.id) continue;
        const before = items.length;
        items = upsertTrayItem(items, candidate);
        if (items.length > before) added += 1;
      }
      saveTray(items, storage);
      expanded = true;
      statusEl.textContent = added > 0
        ? `${added} 件を作業かごに追加しました。`
        : "すでにすべて作業かごに入っています。";
      renderDock();
    });
  }

  // Sync across browser tabs
  if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
    window.addEventListener("storage", (ev) => {
      if (ev.key === TRAY_STORAGE_KEY) {
        items = loadTray(storage);
        renderDock();
      }
    });
  }

  renderDock();
}

if (typeof window !== "undefined" && typeof document !== "undefined") {
  initSearchTray(document);
}
