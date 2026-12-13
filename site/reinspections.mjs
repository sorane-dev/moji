import { statuses } from "./review-store.mjs";

// Each human decision is an immutable input to at most one proposal. A new
// decision by that reviewer invalidates an unanswered request for the old one.
const current = `NOT EXISTS (SELECT 1 FROM reviews n WHERE n.member=r.member
  AND n.glyph=r.glyph AND n.style=r.style AND n.seq>r.seq)`;
const joins = `FROM reinspections p JOIN reviews r ON r.seq=p.source_seq
  JOIN members m ON m.id=r.member JOIN members a ON a.id=p.agent
  LEFT JOIN reviews reply ON reply.responds_to=p.source_seq LEFT JOIN members h ON h.id=reply.member`;
const state = `CASE WHEN reply.seq IS NOT NULL THEN reply.status
  WHEN ${current} THEN 'pending' ELSE 'superseded' END`;

export async function listRequests(db, team, filters, images = false) {
  const { status, id, source_seq, before, limit = 10 } = filters;
  if (Object.keys(filters).some(k => !["id","status","before","limit","source_seq"].includes(k)) ||
      (id !== undefined && (typeof id !== "string" || !id || id.length>128)) ||
      (status !== undefined && ![...statuses, "pending", "superseded"].includes(status)) ||
      (before !== undefined && (!Number.isSafeInteger(+before) || +before < 1)) ||
      !Number.isInteger(+limit) || +limit < 1 || +limit > 20) return null;
  const where = ["m.team=?"];
  const args = [team];
  if (source_seq !== undefined) {
    if (!Number.isSafeInteger(+source_seq) || +source_seq < 1) return null;
    where.push("p.source_seq=?"); args.push(+source_seq);
  }
  if (id) { where.push("r.glyph=?"); args.push(id); }
  if (status) { where.push(`(${state})=?`); args.push(status); }
  if (before) { where.push("p.source_seq<?"); args.push(+before); }
  const { results } = await db.prepare(`SELECT p.source_seq,p.created_at,p.request,
    ${images ? "p.comparison" : "json_remove(p.comparison,'$.images')"} AS comparison,
    a.name AS agent_owner, r.glyph AS id,r.style,r.note AS feedback,r.responds_to AS previous_source_seq,
    m.name AS reviewer,h.name AS respondent,reply.seq AS response_seq,reply.note AS response_note,${state} AS status
    ${joins} WHERE ${where.join(" AND ")} ORDER BY p.source_seq DESC LIMIT ?`).bind(...args, +limit+1).all();
  const rows = results.slice(0, +limit).map(({ request, comparison, ...row }) =>
    ({ ...row, ...JSON.parse(request), ...JSON.parse(comparison) }));
  return { rows, next_before: results.length > rows.length ? rows.at(-1).source_seq : null };
}

// Compare both passes against the original human review. Raising aggregate
// overlap cannot compensate for a lost mark or a newly closed counter.
export async function selectTrial(row, evaluate) {
  const first = { max_rounds: 1, global_align: true, optimize_components: true,
    optimize_strokes: true, optimize_ornaments: false, prune_redundant_strokes: false };
  const second = { ...first, max_rounds: 2, optimize_ornaments: true };
  const one = await evaluate(row, null, first);
  const two = await evaluate({ ...row, kage: one.kage }, null, second);
  const before = one.before;
  let best = { before, after: before, kage: row.kage, changed: false, engine_revision: one.engine_revision };
  let passes = [];
  for (const [candidate, settings] of [[one, [first]], [two, [first, second]]]) {
    const after = candidate.after;
    if (after.iou > best.after.iou && after.stroke_count === before.stroke_count &&
        Object.keys(before.topology).every(k => after.topology[k] <= before.topology[k])) {
      best = { ...candidate, before };
      passes = settings;
    }
  }
  return { ...best, parameters: { passes }, trials: [one.after, two.after] };
}

export async function propose(db, actor, args, evaluate, trial) {
  const { source_seq, kage, model, parameters, rationale } = args;
  const source = await db.prepare(`SELECT r.seq,r.glyph AS id,r.style,r.status,r.snapshot,
    ${current} AS fresh, p.request,p.agent FROM reviews r JOIN members m ON m.id=r.member
    LEFT JOIN reinspections p ON p.source_seq=r.seq WHERE r.seq=? AND m.team=?`)
    .bind(source_seq, actor.team).first();
  if (!source || source.status === "approved") return { error: "No eligible feedback" };
  const request = JSON.stringify({ model, parameters, rationale });
  const receipt = { source_seq, id: source.id, url: "https://moji.sorane.dev/reviews/#request-" + source_seq };
  if (source.request) {
    const old = await db.prepare("SELECT json_extract(comparison,'$.kage') AS kage FROM reinspections WHERE source_seq=?")
      .bind(source_seq).first();
    if (!trial && source.agent === actor.id && source.request === request && old.kage === kage) return receipt;
    return { error: "Feedback already has a proposal. Read its response first." };
  }
  if (!source.fresh) return { error: "Superseded feedback" };
  const row = { ...JSON.parse(source.snapshot), id: source.id, style: source.style };
  let result;
  try {
    result = trial && !parameters ? await selectTrial(row, evaluate) : await evaluate(row, kage, parameters);
  } catch (err) {
    if (err.message === "catalog") return { error: "Catalog changed. Obtain a fresh review." };
    if (err.message === "reference") return { error: "Tuning requires a Mincho GJ reference. Submit an external candidate for visual inspection." };
    return { error: "Cannot render or optimize this KAGE with the original dependencies." };
  }
  const { images, ...scores } = result;
  if (trial) return { source_seq, model: "moji-kage-ai/optimize_kage", parameters, ...scores };
  if (!result.changed) return { error: "The proposed glyph renders identically." };
  const saved = await db.prepare(`INSERT INTO reinspections(source_seq,agent,request,comparison)
    SELECT r.seq,c.member,?,? FROM reviews r JOIN members m ON m.id=r.member
    JOIN credentials c ON c.digest=? JOIN members a ON a.id=c.member AND a.team=m.team
    JOIN proposal_grants g ON g.digest=c.digest
    WHERE r.seq=? AND c.kind='mcp' AND c.expires>unixepoch() AND a.active=1 AND ${current}
    ON CONFLICT(source_seq) DO NOTHING RETURNING source_seq`)
    .bind(request, JSON.stringify(result), actor.digest, source_seq).first();
  return saved ? { ...receipt, ...scores } : { error: "Review or authorization changed. Refresh the queue." };
}

export async function answer(db, actor, body, response) {
  const { source_seq, status, note } = body;
  if (!Number.isSafeInteger(source_seq) || !statuses.includes(status) ||
      typeof note !== "string" || note.length > 4000 || note.includes("\0") ||
      (status !== "approved" && !note.trim())) return response({ error: "feedback" }, 400);
  // Never accept replacement KAGE, metrics, author or timestamps from the form.
  const [_, result] = await db.batch([
    db.prepare(`INSERT INTO reviews(member,event_id,glyph,style,status,note,snapshot,responds_to)
      SELECT ?,?,r.glyph,r.style,?,?,json_set(r.snapshot,
        '$.kage',json_extract(p.comparison,'$.kage'),'$.quality',p.comparison->'$.after'),r.seq
      ${joins} WHERE p.source_seq=? AND m.team=? AND reply.seq IS NULL AND ${current}
      AND EXISTS (SELECT 1 FROM members WHERE id=? AND active=1)`)
      .bind(actor.id, crypto.randomUUID(), status, note.trim(), source_seq, actor.team, actor.id),
    db.prepare("SELECT seq FROM reviews WHERE responds_to=? AND member=? AND status=? AND note=?")
      .bind(source_seq, actor.id, status, note.trim()),
  ]);
  return result.results.length ? response(result.results[0]) : response({ error: "closed" }, 409);
}
