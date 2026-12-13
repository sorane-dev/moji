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
    if (r.status === 409 && path === "answer") throw Error("すでに回答済みか、元の指摘が更新されました。依頼を更新してください。");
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
action(el("proposal-key"), async () => {
  if (confirm("以前のキーを失効し、agent に調整と再検査依頼を許可しますか？"))
    reveal("MCP 調整・再検査依頼用キー", await api("key", { propose: true }));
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
  if (row.responds_to) title.append(" · 再検査 #" + row.responds_to);
  if (row.has_proposal) title.append(" · 提案あり #" + row.seq);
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
  await Promise.all([list(), requests(false, location.hash.match(/^#request-(\d+)$/)?.[1])]);
  if (user.admin) {
    el("admin").hidden = false;
    await members();
  }
}
window.addEventListener("pageshow", event => { if (event.persisted) location.reload(); });
start().catch(err => { el("notice").textContent = err.message; });

const states = { ...labels, pending: "再検査待ち", superseded: "元の判定が更新済み", needs_review: "差し戻し" };
function proposal(row) {
  const item = document.createElement("article");
  item.id = "request-" + row.source_seq;
  const label = [row.id, row.style, "#" + row.source_seq, states[row.status]].join(" · ");
  item.append(element("strong", label),
    element("p", row.reviewer + " の指摘　" + (row.feedback || "メモなし")),
    element("p", row.agent_owner + " の agent（" + row.model + "）　" + row.rationale));
  const comparison = element("div", "");
  comparison.className = "comparison";
  for (const [key, caption] of [["before","変更前"],["reference","参照字形"],["after","提案"]]) {
    if (!row.images[key]) continue;
    const fig = document.createElement("figure");
    const image = document.createElement("img");
    image.alt = caption;
    image.width = image.height = 128;
    image.src = row.images[key];
    fig.append(element("figcaption", caption), image);
    if (row[key]) {
      const q = row[key];
      const errors = Object.values(q.topology).reduce((a,b) => a+b, 0);
      fig.append(element("div", "IoU " + q.iou.toFixed(4) + " · 欠落と囲みの差 " + errors));
      if (q.connectivity) fig.append(element("div", `分断 ${q.connectivity.breaks} · 誤接続 ${q.connectivity.joins}`));
      if (q.landmarks) {
        const l = q.landmarks;
        fig.append(element("small", `推定差　交差 ${l.crossings} · 接続 ${l.junctions} · 折れ ${l.bends} · 払い ${l.sweeps} · その他の端点 ${l.ends}`));
      }
    }
    comparison.append(fig);
  }
  item.append(comparison);
  if (!row.images.reference) item.append(element("p", "参照画像がないため自動採点はありません。"));
  const details = document.createElement("details");
  const { images, ...data } = row;
  details.append(element("summary", "調整条件・定義・評価を見る"), element("pre", JSON.stringify(data, null, 2)));
  item.append(details);
  if (row.status !== "pending") {
    if (row.response_seq) item.append(element("p", row.respondent + " の回答 #" + row.response_seq + "　" + (row.response_note || states[row.status])));
    return item;
  }
  const note = document.createElement("textarea");
  note.maxLength = 4000;
  note.placeholder = "検査結果と次に直してほしい箇所";
  note.setAttribute("aria-label", "再検査の理由");
  const bar = element("div", "");
  bar.className = "bar";
  for (const status of ["approved", "needs_review", "abstain"]) {
    bar.append(button(states[status], async () => {
      if (!note.value.trim() && status !== "approved") { note.focus(); throw Error("理由を入力してください。"); }
      if (!confirm(row.id + " の提案を「" + states[status] + "」で回答しますか？")) return;
      bar.inert = true;
      try {
        await api("answer", { source_seq: row.source_seq, status, note: note.value });
        item.replaceChildren(element("strong", row.id + " の再検査結果を保存しました（" + states[status] + "）"));
        await list();
      } finally { bar.inert = false; }
    }));
  }
  item.append(note, bar);
  return item;
}
let requestCursor;
async function requests(append = false, seq) {
  const params = new URLSearchParams();
  if (seq) params.set("source_seq", seq);
  else if (el("request-status").value) params.set("status", el("request-status").value);
  if (append) params.set("before", requestCursor);
  const page = await api("requests?" + params);
  if (!append) el("requests").replaceChildren();
  if (!page.rows.length && !append) el("requests").textContent = "該当する依頼はありません。";
  el("requests").append(...page.rows.map(proposal));
  if (seq) el("request-" + seq)?.scrollIntoView();
  requestCursor = page.next_before;
  el("more-requests").hidden = !requestCursor;
}
action(el("refresh-requests"), () => requests());
action(el("more-requests"), () => requests(true));
el("request-status").onchange = () => el("refresh-requests").click();
window.addEventListener("hashchange", () => {
  if (user) requests(false, location.hash.match(/^#request-(\d+)$/)?.[1])
    .catch(err => { el("notice").textContent = err.message; });
});
