// Append-only, per-team pen revisions. Ordinary review approvals remain separate.
const verdicts = ["approved", "needs_review", "abstain"];
const validId = id => typeof id === "string" && /^jmj-\d{6}$/.test(id);
const exact = (v, names) => v && typeof v === "object" && !Array.isArray(v) &&
  Object.keys(v).length === names.length && names.every(n => Object.hasOwn(v,n));
const radius = v => Number.isFinite(v) && v >= 0.1 && v <= 32;
const point = p => exact(p, ["x","y"]) && [p.x,p.y].every(v => Number.isFinite(v) && v >= -100 && v <= 300);

export function validBrush(b) {
  if (!exact(b, ["version","paths"]) || b.version !== 1 || !Array.isArray(b.paths) ||
      !b.paths.length || b.paths.length > 64) return false;
  let total = 0;
  return b.paths.every(p => exact(p, ["start","radius","curves"]) && point(p.start) && radius(p.radius) &&
    Array.isArray(p.curves) && p.curves.length > 0 && (total += p.curves.length) <= 128 &&
    p.curves.every(c => exact(c, ["c1","c2","end","mid_radius","end_radius"]) &&
      point(c.c1) && point(c.c2) && point(c.end) && radius(c.mid_radius) && radius(c.end_radius)));
}

const latest = `FROM cursive_sources s LEFT JOIN cursive_events e
  ON e.team=s.team AND e.glyph=s.glyph AND e.revision=(
    SELECT max(v.revision) FROM cursive_events v WHERE v.team=s.team AND v.glyph=s.glyph)`;
const fields = `s.glyph AS id,s.cp,s.priority,s.score,s.source_hash,
  coalesce(e.revision,0) AS revision,coalesce(e.status,'pending') AS status`;

export async function cursiveList(db, team, status) {
  if (status && !["draft","pending",...verdicts].includes(status)) return null;
  const { results } = await db.prepare(`SELECT ${fields} ${latest}
    WHERE s.team=? AND (?='' OR coalesce(e.status,'pending')=?)
    ORDER BY s.priority DESC,s.score,s.glyph`).bind(team,status || "",status || "").all();
  return { rows: results };
}

export async function cursiveHistory(db, team, id, before) {
  if (!validId(id) || (before != null && (!Number.isSafeInteger(before) || before < 1))) return null;
  const row = await db.prepare(`SELECT ${fields},s.source ${latest} WHERE s.team=? AND s.glyph=?`).bind(team,id).first();
  if (!row) return null;
  const { results } = await db.prepare(`SELECT e.revision,e.status,e.channel,e.model,e.note,e.brush,
    m.name AS author,e.created_at FROM cursive_events e JOIN members m ON e.member=m.id
    WHERE e.team=? AND e.glyph=? AND e.revision<=? ORDER BY e.revision DESC LIMIT 11`)
    .bind(team,id,Math.min(row.revision,(before ?? Number.MAX_SAFE_INTEGER)-1)).all();
  row.source = JSON.parse(row.source);
  row.next_before = results.length > 10 ? results[9].revision : null;
  row.events = results.slice(0,10).map(r => ({...r, brush: JSON.parse(r.brush)}));
  return row;
}

export async function revise(db, actor, body, agent=false) {
  const { id, revision, source_hash, status, note, brush } = body;
  const decision = verdicts.includes(status);
  if (!validId(id) || !Number.isSafeInteger(revision) || revision < 0 ||
      typeof source_hash !== "string" || !/^[0-9a-f]{64}$/.test(source_hash) ||
      typeof note !== "string" || note.includes("\0") || note.length > 4000 ||
      (status !== "approved" && !note.trim()) ||
      (decision ? brush !== undefined : !["draft","pending"].includes(status) || !validBrush(brush)) ||
      (agent && (status !== "pending" || typeof body.model !== "string" || !body.model.trim() ||
        body.model.length > 160 || body.model.includes("\0")))) return { error: "invalid" };

  const row = await cursiveHistory(db,actor.team,id);
  if (!row || revision !== row.revision || source_hash !== row.source_hash) return { error: "conflict" };
  const current = row.events[0]?.brush ?? row.source.brush;
  if (decision && row.status !== "pending") return { error: "closed" };
  if (agent && !["needs_review","abstain"].includes(row.status)) return { error: "closed" };
  if (!decision && (agent || row.status !== "draft" || status !== "pending") &&
      JSON.stringify(brush, brushKeys) === JSON.stringify(current, brushKeys)) return { error: "unchanged" };
  // The revision predicate and unique constraint arbitrate concurrent writes.
  // Re-check membership, token and proposal grant at the point of insertion.
  const saved = await db.prepare(`INSERT INTO cursive_events(team,glyph,revision,member,channel,status,note,model,brush)
    SELECT s.team,s.glyph,?,m.id,?,?,?,?,? FROM cursive_sources s
    JOIN members m ON m.team=s.team JOIN credentials c ON c.member=m.id
    WHERE s.team=? AND s.glyph=? AND s.source_hash=? AND m.id=? AND m.active=1
      AND c.digest=? AND c.kind=? AND c.expires>unixepoch()
      AND (c.kind='session' OR EXISTS(SELECT 1 FROM proposal_grants g WHERE g.digest=c.digest))
      AND coalesce((SELECT max(revision) FROM cursive_events WHERE team=s.team AND glyph=s.glyph),0)=?
    ON CONFLICT(team,glyph,revision) DO NOTHING RETURNING revision,status`)
    .bind(revision+1,agent?"agent":"human",status,note.trim(),agent?body.model:null,
      JSON.stringify(decision ? current : brush),actor.team,id,source_hash,actor.id,actor.digest,
      agent?"mcp":"session",revision).first();
  return saved ? { ...saved,id } : { error: "conflict" };
}
const brushKeys = ["version","paths","start","radius","curves","c1","c2","end","mid_radius","end_radius","x","y"];
