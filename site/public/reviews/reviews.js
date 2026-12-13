const el = id => document.getElementById(id);
const labels = { approved: "承認", needs_review: "要確認", abstain: "保留" };
let user, filters, cursor;
function element(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}
async function api(path, data) {
  const r = await fetch("/api/reviews/" + path, data ? {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...data, actor: user?.id }),
  } : { cache: "no-store" });
  if (r.status === 401 && path === "me") return null;
  if (!r.ok) {
    if (r.status === 401) throw Error("コードが無効か、ログイン期限が切れました。");
    if (r.status === 409) throw Error("表示名の重複またはログインの変更を確認してください。");
    throw Error("処理に失敗しました。入力内容と接続を確認してください。");
  }
  return r.json();
}

function action(node, fn) {
  node.addEventListener(node.tagName === "FORM" ? "submit" : "click", async event => {
    event.preventDefault();
    el("notice").textContent = "";
    const button = event.submitter || node;
    button.disabled = true;
    try { await fn(); }
    catch (err) { el("notice").textContent = err.message; }
    finally { button.disabled = false; }
  });
}
function button(label, fn) {
  const b = element("button", label);
  action(b, fn);
  return b;
}
function reveal(title, { token }) {
  el("title").textContent = title;
  el("value").value = token;
  el("secret").showModal();
}
action(el("copy"), async () => {
  await navigator.clipboard.writeText(el("value").value);
  el("copy").textContent = "コピー済み";
});
action(el("close"), () => el("secret").close());
el("secret").onclose = () => { el("value").value = ""; el("copy").textContent = "コピー"; };

action(el("login"), async () => {
  await api("login", { code: el("code").value.trim() });
  location.reload();
});
action(el("logout"), async () => {
  if (!confirm("再ログインには新しい招待コードが必要です。ログアウトしますか？")) return;
  await api("logout", {});
  location.reload();
});
action(el("device"), async () => reveal("自分の別端末用コード", await api("device", {})));
action(el("key"), async () => {
  if (confirm("以前のキーがあれば失効します。発行しますか？")) reveal("MCP 読み取り専用キー", await api("key", {}));
});
action(el("revoke"), async () => {
  if (!confirm("自分のMCPキーを失効しますか？")) return;
  await api("revoke", {});
  el("notice").textContent = "キーを失効しました。";
});
action(el("invite"), async () => {
  const name = el("member").value.trim();
  reveal(name + " の招待コード", await api("invite", { name }));
  el("member").value = "";
  await members();
});
async function members() {
  const rows = await api("members");
  el("members").replaceChildren(...rows.map(({ id, name, active, admin }) => {
    const item = element("div", name + (admin ? "（管理者）" : active ? "" : "（停止中）"));
    item.className = "bar";
    if (active && !admin) item.append(
      button("再発行", async () => reveal(name + " の招待コード", await api("reissue", { id }))),
      button("利用停止", async () => {
        if (!confirm(name + " のログインとMCPキーをすべて失効しますか？")) return;
        await api("disable", { id });
        await members();
      }),
    );
    return item;
  }));
}
function card(row) {
  const item = document.createElement("article");
  const title = element("strong", [row.id, labels[row.reviewer_status], row.style, row.reviewer,
    row.reviewed_at && new Date(row.reviewed_at).toLocaleString("ja-JP")].filter(Boolean).join(" · "));
  const details = document.createElement("details");
  details.append(element("summary", "定義と部品を見る"), element("pre", JSON.stringify(row, null, 2)));
  item.append(title, element("p", row.note || "メモなし"), details);
  return item;
}
async function list(append = false) {
  if (!append) {
    filters = new URLSearchParams(new FormData(el("filters")));
    for (const k of [...filters.keys()]) if (!filters.get(k)) filters.delete(k);
    el("rows").replaceChildren();
    el("more").hidden = true;
  }
  const params = new URLSearchParams(filters);
  if (append) params.set("before", cursor);
  const page = await api("list?" + params);
  if (!page.rows.length && !append) el("rows").textContent = "該当する判定はありません。";
  for (const row of page.rows) {
    const item = card(row);
    if (/^GJ\d{6}$/.test(row.id)) {
      const link = element("a", "KAGE Studio で確認");
      link.href = "/kage-editor/?gj=" + row.id + "&style=" + row.style;
      item.append(link);
    }
    el("rows").append(item);
  }
  cursor = page.next_before;
  el("more").hidden = !cursor;
}
action(el("filters"), () => list());
action(el("more"), () => list(true));

async function localRows() {
  // A read-only inspection must not create an empty v1 database before Studio migrates it.
  return new Promise((resolve, reject) => {
    const req = indexedDB.open("moji-kage-reviews");
    req.onupgradeneeded = () => req.transaction.abort();
    req.onerror = () => req.error.name === "AbortError" ? resolve([]) : reject(req.error);
    req.onsuccess = () => {
      const db = req.result;
      const rows = db.transaction("history").objectStore("history").getAll();
      rows.onsuccess = () => resolve(rows.result);
      rows.onerror = () => reject(rows.error);
      db.close();
    };
  });
}
action(el("local"), async () => {
  const rows = await localRows();
  el("history").replaceChildren(...rows.reverse().map(row => {
    const item = card(row);
    if (!row.style) item.append("旧形式のため、Studio で再確認してください。");
    else {
      const share = button("この判定を共有", async () => {
        if (!confirm(row.id + " の定義・依存部品・メモをチーム全員に共有しますか？")) return;
        await api("save", { review: row });
        share.replaceWith("共有済み");
        await list();
      });
      item.append(share);
    }
    return item;
  }));
  if (!rows.length) el("history").textContent = "この端末に判定はありません。";
});

async function start() {
  user = await api("me");
  el("login").hidden = !!user;
  el("team").hidden = !user;
  if (!user) return;
  el("name").textContent = user.name;
  await list();
  if (user.admin) {
    el("admin").hidden = false;
    await members();
  }
}
window.addEventListener("pageshow", event => { if (event.persisted) location.reload(); });
start().catch(err => { el("notice").textContent = err.message; });
