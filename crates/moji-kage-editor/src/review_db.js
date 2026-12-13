// Review history is private to this browser profile and origin.
function openReviews() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open("moji-kage-reviews", 1);
    req.onupgradeneeded = () => {
      const store = req.result.createObjectStore("history", { keyPath: "seq", autoIncrement: true });
      store.createIndex("event_id", "event_id", { unique: true });
      store.createIndex("glyph", "id");
      // Run the migration once, in the same atomic upgrade transaction.
      let old;
      try { old = JSON.parse(localStorage.getItem("moji_kage_reviews_v1") || "{}"); }
      catch { return; } // Leave unreadable legacy data intact.
      for (const entry of Object.values(old || {})) {
        if (!entry?.id || !entry.kage || !entry.reviewer_status) continue;
        store.add({ ...entry, event_id: crypto.randomUUID(), legacy: true, reviewed_at: null });
      }
    };
    req.onerror = () => reject(req.error);
    req.onsuccess = () => resolve(req.result);
  });
}

async function transaction(mode, operation) {
  const db = await openReviews();
  try {
    return await new Promise((resolve, reject) => {
      const tx = db.transaction("history", mode);
      const request = operation(tx.objectStore("history"));
      tx.onabort = () => reject(tx.error || new Error("review transaction aborted"));
      tx.oncomplete = () => resolve(request.result);
    });
  } finally {
    db.close();
  }
}

export async function appendReview(json) {
  const row = { ...JSON.parse(json), event_id: crypto.randomUUID(), reviewed_at: new Date().toISOString() };
  const seq = await transaction("readwrite", store => store.add(row));
  return JSON.stringify({ ...row, seq });
}

export async function readReviews(latestOnly) {
  const rows = await transaction("readonly", store => store.getAll());
  if (!latestOnly) return JSON.stringify(rows);
  return JSON.stringify(Object.fromEntries(rows.map(row => [row.id, row])));
}
