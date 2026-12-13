-- Old bearer credentials remain read-only until explicitly replaced.
CREATE TABLE proposal_grants (
  digest TEXT PRIMARY KEY NOT NULL REFERENCES credentials(digest) ON DELETE CASCADE
) STRICT;

CREATE TABLE reinspections (
  source_seq INTEGER PRIMARY KEY REFERENCES reviews(seq),
  agent TEXT NOT NULL REFERENCES members(id),
  request TEXT NOT NULL CHECK(json_valid(request)),
  comparison TEXT NOT NULL CHECK(json_valid(comparison)),
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
) STRICT;

-- Only a new human review can answer a proposal. A returned review can itself
-- become the source of the next round, preserving the entire chain.
ALTER TABLE reviews ADD COLUMN responds_to INTEGER REFERENCES reinspections(source_seq);
CREATE UNIQUE INDEX reinspection_answer ON reviews(responds_to) WHERE responds_to IS NOT NULL;
