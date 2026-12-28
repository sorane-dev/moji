const VERSION = "0.24.0";
const STORAGE_KEY = `bunsen-glyph-audit-v${VERSION}`;
const WEIGHTS = [300, 400, 500, 600, 700];
const FONTS = {
  MJ: [["文選明朝 MJ", "BunsenAuditMinchoMJ"], ["文選ゴシック MJ", "BunsenAuditGothicMJ"]],
  GJ: [["文選明朝 GJ", "BunsenAuditMinchoGJ"], ["文選ゴシック GJ", "BunsenAuditGothicGJ"]],
};
const $ = (id) => document.getElementById(id);
let records = readStored();
let rendered = false;

function readStored() {
  try {
    const value = JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}");
    return value && typeof value === "object" && !Array.isArray(value) ? value : {};
  } catch { return {}; }
}

function glyphTokens(text) {
  const out = [];
  for (const cp of Array.from(text)) {
    if (/^[\uFE00-\uFE0F\u{E0100}-\u{E01EF}]$/u.test(cp) && out.length) out[out.length - 1] += cp;
    else out.push(cp);
  }
  return out.filter((cp) => !/^\s+$/u.test(cp)).slice(0, 128);
}

function codepoints(text) {
  return Array.from(text, (ch) => `U+${ch.codePointAt(0).toString(16).toUpperCase().padStart(4, "0")}`).join(" ");
}

function render() {
  const size = Number($("size").value);
  $("size-value").value = `${size}px`;
  const container = $("results");
  container.replaceChildren();
  const tokens = glyphTokens($("text").value);
  const fonts = FONTS[$("face").value];
  if (!tokens.length) {
    container.innerHTML = '<p class="empty">監査する文字を入力してください。</p>';
    return;
  }
  for (const glyph of tokens) {
    const key = codepoints(glyph);
    const prior = records[key] || { flagged: false, note: "" };
    const card = document.createElement("article");
    card.className = `glyph-card${prior.flagged ? " flagged" : ""}`;
    const head = document.createElement("div");
    head.className = "glyph-head";
    const sample = document.createElement("span");
    sample.className = "sample";
    sample.textContent = glyph;
    const code = document.createElement("strong");
    code.textContent = key;
    const label = document.createElement("small");
    label.textContent = `v${VERSION}`;
    head.append(sample, code, label);
    card.append(head);
    for (const [fontName, family] of fonts) {
      const row = document.createElement("div");
      row.className = "font-row";
      const name = document.createElement("div");
      name.className = "font-name";
      name.textContent = fontName;
      const weights = document.createElement("div");
      weights.className = "weights";
      for (const weight of WEIGHTS) {
        const cell = document.createElement("div");
        cell.className = "weight-cell";
        const caption = document.createElement("small");
        caption.textContent = String(weight);
        const value = document.createElement("span");
        value.style.fontFamily = `'${family}', sans-serif`;
        value.style.fontSize = `${size}px`;
        value.style.fontWeight = String(weight);
        value.textContent = glyph;
        cell.append(caption, value);
        weights.append(cell);
      }
      row.append(name, weights);
      card.append(row);
    }
    const fields = document.createElement("div");
    fields.className = "audit-fields";
    const flagLabel = document.createElement("label");
    const flag = document.createElement("input");
    flag.type = "checkbox";
    flag.checked = Boolean(prior.flagged);
    flagLabel.append(flag, document.createTextNode("要確認"));
    const note = document.createElement("textarea");
    note.rows = 2;
    note.maxLength = 1000;
    note.placeholder = "気づいた点（例: 700で白抜きが詰まる）";
    note.value = prior.note || "";
    const save = () => {
      records[key] = { flagged: flag.checked, note: note.value, glyph };
      localStorage.setItem(STORAGE_KEY, JSON.stringify(records));
      card.classList.toggle("flagged", flag.checked);
    };
    flag.addEventListener("change", save);
    note.addEventListener("input", save);
    fields.append(flagLabel, note);
    card.append(fields);
    container.append(card);
  }
}

async function checkFonts() {
  const status = $("font-status");
  try {
    const face = $("face").value;
    await Promise.all(FONTS[face].map(([, family]) => document.fonts.load(`400 24px '${family}'`, "文選")));
    status.textContent = `文選明朝・ゴシック v${VERSION} の${face}面フォントを読み込みました。`;
  } catch {
    status.textContent = `監査フォントを読み込めません。v${VERSION} のリリース資産公開後に利用できます。`;
  }
}

$("render").addEventListener("click", render);
$("size").addEventListener("input", () => { if (rendered) render(); });
$("render").addEventListener("click", () => { rendered = true; checkFonts(); });
$("face").addEventListener("change", () => { if (rendered) { render(); checkFonts(); } });
$("export").addEventListener("click", () => {
  const payload = { schema: "moji.bunsen-glyph-audit", version: VERSION, records };
  const blob = new Blob([`${JSON.stringify(payload, null, 2)}\n`], { type: "application/json" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = `bunsen-glyph-audit-v${VERSION}.json`;
  link.click();
  URL.revokeObjectURL(link.href);
});
$("import").addEventListener("change", async (event) => {
  const [file] = event.target.files || [];
  if (!file) return;
  try {
    const payload = JSON.parse(await file.text());
    if (payload.schema !== "moji.bunsen-glyph-audit" || !payload.records || typeof payload.records !== "object") throw new Error("schema");
    records = { ...records, ...payload.records };
    localStorage.setItem(STORAGE_KEY, JSON.stringify(records));
    render();
  } catch { $("font-status").textContent = "監査JSONを読み込めませんでした。"; }
  event.target.value = "";
});
$("results").innerHTML = '<p class="empty">文字を入力して「表示を更新」を押してください。</p>';
