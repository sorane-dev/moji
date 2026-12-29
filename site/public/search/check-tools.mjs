/**
 * Progressive-enhancement tools for /check (character preflight):
 * - Local file loading (.txt/.csv/.tsv/.md) directly into #check-text
 * - Instant table row filtering by warning category
 * - CSV / TSV export with UTF-8 BOM
 * - Interactive replacement applying substitute / cluster candidates live
 * Strictly CSP compliant (no inline scripts or inline styles).
 */

const CP932_WARNINGS = new Set([
  "cp932_unsupported",
  "cp932_non_roundtrip",
  "cp932_vendor_ext",
]);
const DTP_WARNINGS = new Set([
  "jp90_diff",
  "ivs_moji_joho_only",
  "variant_mix",
]);
const DEV_WARNINGS = new Set([
  "cp932_unsupported",
  "cp932_non_roundtrip",
  "nfc_change",
  "nfkc_radical",
  "surrogate_pair",
  "pua",
  "invisible_or_nfd",
]);

export function matchesCheckFilter(warnings, filter) {
  if (!filter || filter === "all") return true;
  const list = Array.isArray(warnings) ? warnings.filter(Boolean) : [];
  if (filter === "warn") return list.length > 0;
  if (filter === "cp932") return list.some((w) => CP932_WARNINGS.has(w));
  if (filter === "outside_jisx0213") return list.includes("outside_jisx0213");
  if (filter === "dtp") return list.some((w) => DTP_WARNINGS.has(w));
  if (filter === "dev") return list.some((w) => DEV_WARNINGS.has(w));
  return list.includes(filter);
}

function escapeDelimitedCell(value, delimiter) {
  const s = value == null ? "" : String(value);
  if (delimiter === ",") {
    if (/[",\r\n]/.test(s)) {
      return `"${s.replaceAll('"', '""')}"`;
    }
    return s;
  }
  return s.replaceAll("\t", " ").replaceAll("\r", " ").replaceAll("\n", " ");
}

export function formatCheckDelimited(rows, delimiter = ",") {
  const header = [
    "番号",
    "文字",
    "識別子",
    "CP932",
    "JIS X 0213",
    "警告",
    "診断メモ",
    "提案置換",
  ];
  const lines = [header.map((c) => escapeDelimitedCell(c, delimiter)).join(delimiter)];
  for (const row of rows) {
    lines.push(row.map((c) => escapeDelimitedCell(c, delimiter)).join(delimiter));
  }
  return `\uFEFF${lines.join("\r\n")}\r\n`;
}

export function buildReplacedText(tokens, overrides = new Map()) {
  let out = "";
  for (let i = 0; i < tokens.length; i += 1) {
    const ov = overrides.has(i) ? overrides.get(i) : undefined;
    out += ov !== undefined ? ov : tokens[i];
  }
  return out;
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

export function initCheckTools(doc = globalThis.document) {
  if (!doc || typeof doc.querySelectorAll !== "function") return;

  // 1. Local text/CSV/TSV loader
  const fileInput = doc.getElementById?.("check-file-input");
  const textarea = doc.getElementById?.("check-text");
  if (fileInput && textarea) {
    fileInput.addEventListener("change", async () => {
      const file = fileInput.files?.[0];
      if (!file) return;
      try {
        const text = await file.text();
        textarea.value = text.slice(0, 4000);
        textarea.focus();
      } catch {
        // Ignore read failures gracefully
      }
    });
  }

  // 2. Table row filtering
  const rows = [...doc.querySelectorAll("#check-results-table tbody tr")];
  const filterBtns = [...doc.querySelectorAll("[data-check-filter]")];
  const countEl = doc.querySelector?.("[data-check-visible-count]");
  const tableSection = doc.querySelector?.("[data-check-table-section]");

  const applyFilter = (filterKey) => {
    let visible = 0;
    for (const tr of rows) {
      const raw = tr.getAttribute("data-check-warnings") || "";
      const list = raw ? raw.split(",") : [];
      const show = matchesCheckFilter(list, filterKey);
      tr.hidden = !show;
      if (show) visible += 1;
    }
    if (countEl) countEl.textContent = String(visible);
    for (const btn of filterBtns) {
      const active = btn.getAttribute("data-check-filter") === filterKey;
      btn.setAttribute("aria-pressed", active ? "true" : "false");
      btn.classList.toggle("is-active", active);
    }
  };

  for (const btn of filterBtns) {
    btn.addEventListener("click", () => {
      applyFilter(btn.getAttribute("data-check-filter") || "all");
    });
  }

  const initialFilter = tableSection?.getAttribute("data-initial-filter");
  if (initialFilter && initialFilter !== "all" && rows.length > 0) {
    const hasMatch = rows.some((tr) => {
      const raw = tr.getAttribute("data-check-warnings") || "";
      return matchesCheckFilter(raw ? raw.split(",") : [], initialFilter);
    });
    if (hasMatch) {
      applyFilter(initialFilter);
    }
  }

  // 3. CSV / TSV export (exports currently visible rows)
  for (const btn of doc.querySelectorAll("[data-check-export]")) {
    btn.addEventListener("click", () => {
      const fmt = btn.getAttribute("data-check-export") === "tsv" ? "tsv" : "csv";
      const delimiter = fmt === "tsv" ? "\t" : ",";
      const mime = fmt === "tsv" ? "text/tab-separated-values;charset=utf-8" : "text/csv;charset=utf-8";
      const exportRows = rows
        .filter((tr) => !tr.hidden)
        .map((tr) => [
          String(Number(tr.getAttribute("data-check-index") || "0") + 1),
          tr.getAttribute("data-check-token") || "",
          tr.getAttribute("data-check-id") || "",
          tr.getAttribute("data-check-cp932") || "",
          tr.getAttribute("data-check-jis") || "",
          tr.getAttribute("data-check-warnings") || "",
          tr.getAttribute("data-check-notes") || "",
          tr.getAttribute("data-check-suggested") || "",
        ]);
      const content = formatCheckDelimited(exportRows, delimiter);
      triggerDownload(doc, `moji-check.${fmt}`, mime, content);
    });
  }

  // 4. Interactive replacement preview
  const convertedBox = doc.getElementById?.("check-converted-box");
  const copyBtn = doc.querySelector?.("[data-check-converted-copy]");
  if (convertedBox && rows.length > 0) {
    const baseTokens = rows.map((tr) => tr.getAttribute("data-check-token") || "");
    const overrides = new Map();
    for (const tr of rows) {
      const idx = Number(tr.getAttribute("data-check-index"));
      const sug = tr.getAttribute("data-check-suggested") || "";
      if (Number.isInteger(idx) && sug) {
        overrides.set(idx, sug);
      }
    }
    for (const btn of doc.querySelectorAll("[data-replace-index][data-replace-text]")) {
      btn.addEventListener("click", () => {
        const idx = Number(btn.getAttribute("data-replace-index"));
        const text = btn.getAttribute("data-replace-text") || "";
        if (!Number.isInteger(idx) || !text) return;
        overrides.set(idx, text);
        const updated = buildReplacedText(baseTokens, overrides);
        convertedBox.textContent = updated;
        convertedBox.setAttribute("data-bunsen-glyph", updated);
        if (copyBtn) copyBtn.setAttribute("data-copy-text", updated);
        const tr = rows.find((r) => Number(r.getAttribute("data-check-index")) === idx);
        if (tr) tr.setAttribute("data-check-suggested", text);
      });
    }
  }
}

if (typeof window !== "undefined" && typeof document !== "undefined") {
  initCheckTools(document);
}
