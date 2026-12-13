-- Private review material. The reference, original KAGE and initial brush
-- remain immutable across all human and agent edits.
CREATE TABLE cursive_sources (
  team TEXT NOT NULL,
  glyph TEXT NOT NULL,
  source_hash TEXT NOT NULL,
  cp TEXT NOT NULL,
  priority INTEGER NOT NULL,
  score REAL NOT NULL,
  source TEXT NOT NULL CHECK(json_valid(source)),
  PRIMARY KEY(team,glyph)
) STRICT;

CREATE TABLE cursive_events (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  team TEXT NOT NULL,
  glyph TEXT NOT NULL,
  revision INTEGER NOT NULL CHECK(revision>0),
  member TEXT NOT NULL REFERENCES members(id),
  channel TEXT NOT NULL CHECK(channel IN ('human','agent')),
  status TEXT NOT NULL CHECK(status IN ('draft','pending','approved','needs_review','abstain')),
  note TEXT NOT NULL,
  model TEXT,
  brush TEXT NOT NULL CHECK(json_valid(brush)),
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  FOREIGN KEY(team,glyph) REFERENCES cursive_sources(team,glyph),
  UNIQUE(team,glyph,revision),
  CHECK(channel='human' OR status='pending')
) STRICT;
