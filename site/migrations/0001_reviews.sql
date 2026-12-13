-- Dedicated moji-kage-reviews database. Never load into moji-public-search.
CREATE TABLE members (
  id TEXT PRIMARY KEY NOT NULL,
  team TEXT NOT NULL,
  name TEXT NOT NULL,
  admin INTEGER NOT NULL DEFAULT 0,
  active INTEGER NOT NULL DEFAULT 1,
  UNIQUE(team, name)
) STRICT;

CREATE TABLE credentials (
  digest TEXT PRIMARY KEY NOT NULL,
  member TEXT NOT NULL REFERENCES members(id),
  kind TEXT NOT NULL CHECK(kind IN ('invite','session','mcp')),
  expires INTEGER NOT NULL
) STRICT;
CREATE INDEX credentials_member ON credentials(member, kind);

CREATE TABLE reviews (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  member TEXT NOT NULL REFERENCES members(id),
  event_id TEXT NOT NULL,
  glyph TEXT NOT NULL,
  style TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('approved','needs_review','abstain')),
  note TEXT NOT NULL,
  snapshot TEXT NOT NULL CHECK(json_valid(snapshot)),
  reviewed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  UNIQUE(member, event_id)
) STRICT;
CREATE INDEX review_latest ON reviews(member, glyph, style, seq);
CREATE INDEX review_history ON reviews(glyph, seq);
CREATE INDEX review_status ON reviews(status, seq);
