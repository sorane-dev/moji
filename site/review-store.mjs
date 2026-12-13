export const statuses = ["needs_review", "abstain", "approved"];
export const styles = ["Mincho", "Gothic", "Wireframe"];
const glyph = /^[A-Za-z0-9][A-Za-z0-9_.@+-]{0,127}$/;
const object = x => x && typeof x === "object" && !Array.isArray(x);
const string = (x, max) => typeof x === "string" && x.length <= max && !x.includes("\0");

function snapshot(r) {
  if (!object(r) || !string(r.id, 128) || !glyph.test(r.id) ||
      !string(r.event_id, 36) || !/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(r.event_id) ||
      !statuses.includes(r.reviewer_status) || !styles.includes(r.style) ||
      !string(r.note, 4000) || !string(r.kage, 32768) || !r.kage.trim() ||
      !object(r.dependencies) || !Object.entries(r.dependencies).every(([k,v]) => string(k, 256) && string(v, 32768)) ||
      (r.quality != null && !object(r.quality))) return null;
  const data = { kage: r.kage, dependencies: r.dependencies, quality: r.quality ?? null };
  for (const key of ["figure_name", "provisional_codepoint_hex", "script_hint", "base_kage",
    "catalog_version", "reference", "source_reference"]) {
    if (r[key] != null && !string(r[key], key === "base_kage" ? 32768 : 512)) return null;
    data[key] = r[key] ?? null;
  }
  return JSON.stringify(data);
}

export async function saveReview(db, actor, r, response) {
  const data = snapshot(r);
  if (!data) return response({ error: "review" }, 400);
  const [insert, result] = await db.batch([
    db.prepare(`INSERT INTO reviews(member,event_id,glyph,style,status,note,snapshot)
      SELECT id,?,?,?,?,?,? FROM members WHERE id=? AND active=1
      ON CONFLICT(member,event_id) DO NOTHING`)
      .bind(r.event_id, r.id, r.style, r.reviewer_status, r.note, data, actor.id),
    db.prepare(`SELECT seq,reviewed_at FROM reviews WHERE member=? AND event_id=?
      AND glyph=? AND style=? AND status=? AND note=? AND snapshot=?`)
      .bind(actor.id, r.event_id, r.id, r.style, r.reviewer_status, r.note, data),
  ]);
  if (!result.results.length) return response({ error: "conflict" }, 409);
  return response(result.results[0], insert.meta.changes ? 201 : 200);
}

export async function listReviews(db, team, options) {
  const { id, status, style, before, mode = "latest", limit = 10 } = options;
  if (Object.keys(options).some(k => !["id","status","style","before","mode","limit"].includes(k)) ||
      (id !== undefined && (typeof id !== "string" || !glyph.test(id))) ||
      (status !== undefined && !statuses.includes(status)) ||
      (style !== undefined && !styles.includes(style)) ||
      !["latest", "history"].includes(mode) ||
      (before !== undefined && (!Number.isSafeInteger(+before) || +before < 1)) ||
      !Number.isInteger(+limit) || +limit < 1 || +limit > 20) return null;
  const where = ["m.team=?"];
  const values = [team];
  for (const [clause, value] of [["r.glyph=?",id], ["r.status=?",status], ["r.style=?",style], ["r.seq<?",before]]) {
    if (value === undefined) continue;
    where.push(clause);
    values.push(clause === "r.seq<?" ? Number(value) : value);
  }
  // The newer event can be outside the status filter or on an earlier page.
  if (mode === "latest") where.push(`NOT EXISTS (SELECT 1 FROM reviews newer WHERE
    newer.member=r.member AND newer.glyph=r.glyph AND newer.style=r.style AND newer.seq>r.seq)`);
  const { results } = await db.prepare(`SELECT r.seq,r.event_id,r.glyph AS id,r.style,r.status AS reviewer_status,
    r.note,r.snapshot,r.reviewed_at,m.name AS reviewer,r.responds_to,
    EXISTS(SELECT 1 FROM reinspections p WHERE p.source_seq=r.seq) AS has_proposal FROM reviews r JOIN members m ON m.id=r.member
    WHERE ${where.join(" AND ")} ORDER BY r.seq DESC LIMIT ?`).bind(...values, +limit + 1).all();
  const rows = results.slice(0, +limit).map(({snapshot, ...row}) => ({ ...JSON.parse(snapshot), ...row }));
  return { rows, next_before: results.length > rows.length ? rows.at(-1).seq : null };
}
