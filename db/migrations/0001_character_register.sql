CREATE TABLE namespaces (
    key TEXT PRIMARY KEY,
    scheme TEXT NOT NULL,
    owner_key TEXT NOT NULL DEFAULT '',
    collection TEXT NOT NULL DEFAULT '',
    version TEXT NOT NULL DEFAULT '',
    is_public INTEGER NOT NULL CHECK (is_public IN (0, 1)),
    UNIQUE (scheme, owner_key, collection, version),
    CHECK (scheme <> 'private-use' OR (collection <> '' AND version <> '')),
    CHECK (scheme <> 'local' OR (owner_key <> '' AND collection <> '' AND version <> '' AND is_public = 0))
) STRICT;

CREATE TABLE identifiers (
    id INTEGER PRIMARY KEY,
    namespace_key TEXT NOT NULL REFERENCES namespaces (key),
    value TEXT NOT NULL CHECK (value <> ''),
    UNIQUE (namespace_key, value)
) STRICT;

CREATE TABLE source_snapshots (
    id INTEGER PRIMARY KEY,
    source_key TEXT NOT NULL,
    version TEXT NOT NULL,
    artifact TEXT NOT NULL,
    uri TEXT,
    sha256 TEXT NOT NULL CHECK (length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
    terms TEXT NOT NULL,
    permits_public_index INTEGER NOT NULL CHECK (permits_public_index IN (0, 1)),
    UNIQUE (source_key, version, artifact, sha256)
) STRICT;

CREATE TABLE source_records (
    id INTEGER PRIMARY KEY,
    snapshot_id INTEGER NOT NULL REFERENCES source_snapshots (id),
    locator TEXT NOT NULL,
    raw_text TEXT NOT NULL,
    UNIQUE (snapshot_id, locator)
) STRICT;

-- One record can make several claims. The raw values survive failed resolution.
CREATE TABLE source_claims (
    id INTEGER PRIMARY KEY,
    record_id INTEGER NOT NULL REFERENCES source_records (id),
    parser_version TEXT NOT NULL,
    claim_key TEXT NOT NULL,
    source_predicate TEXT NOT NULL,
    qualifier TEXT,
    literal_subject TEXT NOT NULL,
    literal_object TEXT,
    kind TEXT NOT NULL,
    subject_id INTEGER REFERENCES identifiers (id),
    object_id INTEGER REFERENCES identifiers (id),
    UNIQUE (record_id, parser_version, claim_key),
    CHECK (literal_object IS NOT NULL OR object_id IS NULL)
) STRICT;

CREATE INDEX source_claims_subject ON source_claims (subject_id, kind);
CREATE INDEX source_claims_object ON source_claims (object_id, kind);

CREATE TABLE proposals (
    id INTEGER PRIMARY KEY,
    proposer_key TEXT NOT NULL
) STRICT;

CREATE TABLE proposal_revisions (
    id INTEGER PRIMARY KEY,
    proposal_id INTEGER NOT NULL REFERENCES proposals (id),
    revision INTEGER NOT NULL CHECK (revision > 0),
    claim_id INTEGER REFERENCES source_claims (id),
    first_id INTEGER REFERENCES identifiers (id),
    second_id INTEGER REFERENCES identifiers (id),
    purpose TEXT,
    action TEXT NOT NULL,
    reason TEXT NOT NULL CHECK (reason <> ''),
    UNIQUE (proposal_id, revision),
    CHECK (
        (claim_id IS NOT NULL AND first_id IS NULL AND second_id IS NULL AND purpose IS NULL
         AND action IN ('include', 'exclude'))
        OR
        (claim_id IS NULL AND first_id IS NOT NULL AND second_id IS NOT NULL AND first_id < second_id
         AND purpose IS NOT NULL AND purpose = 'variant_cluster' AND action IN ('separate', 'withdraw'))
    )
) STRICT;

CREATE TRIGGER proposal_revisions_cluster_pair
BEFORE INSERT ON proposal_revisions
WHEN NEW.purpose = 'variant_cluster' AND 2 <> (
    SELECT count(*) FROM identifiers
    WHERE id IN (NEW.first_id, NEW.second_id) AND namespace_key = 'unicode' AND instr(value, ' ') = 0
)
BEGIN
    SELECT RAISE(ABORT, 'cluster pair must contain two Unicode scalar identifiers');
END;

CREATE TABLE reviews (
    id INTEGER PRIMARY KEY,
    revision_id INTEGER NOT NULL UNIQUE REFERENCES proposal_revisions (id),
    reviewer_key TEXT NOT NULL,
    verdict TEXT NOT NULL CHECK (verdict IN ('approved', 'returned', 'rejected')),
    reason TEXT NOT NULL CHECK (reason <> ''),
    reviewed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

CREATE TRIGGER reviews_current_revision
BEFORE INSERT ON reviews
WHEN EXISTS (
    SELECT 1
    FROM proposal_revisions AS target
    JOIN proposal_revisions AS newer ON newer.proposal_id = target.proposal_id
    WHERE target.id = NEW.revision_id AND newer.revision > target.revision
)
BEGIN
    SELECT RAISE(ABORT, 'proposal revision is stale');
END;

CREATE TABLE review_evidence (
    review_id INTEGER NOT NULL REFERENCES reviews (id),
    record_id INTEGER NOT NULL REFERENCES source_records (id),
    PRIMARY KEY (review_id, record_id)
) STRICT;

CREATE TABLE publications (
    key TEXT PRIMARY KEY,
    policy_version TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

CREATE TABLE publication_inputs (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    snapshot_id INTEGER NOT NULL REFERENCES source_snapshots (id),
    parser_version TEXT NOT NULL,
    PRIMARY KEY (publication_key, snapshot_id, parser_version)
) STRICT;

CREATE TABLE publication_claims (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    claim_id INTEGER NOT NULL REFERENCES source_claims (id),
    status TEXT NOT NULL CHECK (status IN ('included', 'excluded', 'pending')),
    review_id INTEGER REFERENCES reviews (id),
    PRIMARY KEY (publication_key, claim_id),
    CHECK (status <> 'pending' OR review_id IS NULL)
) STRICT;

CREATE TRIGGER publication_claims_pinned_input
BEFORE INSERT ON publication_claims
WHEN NOT EXISTS (
    SELECT 1
    FROM source_claims AS claim
    JOIN source_records AS record ON record.id = claim.record_id
    JOIN publication_inputs AS input
      ON input.snapshot_id = record.snapshot_id AND input.parser_version = claim.parser_version
    WHERE claim.id = NEW.claim_id AND input.publication_key = NEW.publication_key
)
BEGIN
    SELECT RAISE(ABORT, 'claim is outside the publication inputs');
END;

CREATE TRIGGER publication_claims_matching_review
BEFORE INSERT ON publication_claims
WHEN NEW.review_id IS NOT NULL AND NOT EXISTS (
    SELECT 1
    FROM reviews AS review
    JOIN proposal_revisions AS revision ON revision.id = review.revision_id
    WHERE review.id = NEW.review_id AND review.verdict = 'approved'
      AND revision.claim_id = NEW.claim_id
      AND ((revision.action = 'include' AND NEW.status = 'included')
        OR (revision.action = 'exclude' AND NEW.status = 'excluded'))
)
BEGIN
    SELECT RAISE(ABORT, 'review does not approve this publication decision');
END;

CREATE INDEX publication_claims_reverse ON publication_claims (claim_id, publication_key);

CREATE TABLE publication_pair_reviews (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    first_id INTEGER NOT NULL REFERENCES identifiers (id),
    second_id INTEGER NOT NULL REFERENCES identifiers (id),
    purpose TEXT NOT NULL,
    review_id INTEGER NOT NULL REFERENCES reviews (id),
    PRIMARY KEY (publication_key, first_id, second_id, purpose),
    CHECK (first_id < second_id)
) STRICT;

CREATE TRIGGER publication_pair_reviews_matching_review
BEFORE INSERT ON publication_pair_reviews
WHEN NOT EXISTS (
    SELECT 1
    FROM reviews AS review
    JOIN proposal_revisions AS revision ON revision.id = review.revision_id
    WHERE review.id = NEW.review_id AND review.verdict = 'approved'
      AND revision.first_id = NEW.first_id AND revision.second_id = NEW.second_id
      AND revision.purpose = NEW.purpose
)
BEGIN
    SELECT RAISE(ABORT, 'review does not approve this pair decision');
END;

-- One row per admitted source claim. Shared endpoints can have several sources.
CREATE VIEW published_relations AS
SELECT result.publication_key, claim.id AS claim_id, claim.kind,
       subject_ns.key AS subject_namespace, subject.value AS subject_value,
       object_ns.key AS object_namespace, object.value AS object_value,
       snapshot.source_key, snapshot.version AS source_version, snapshot.artifact,
       snapshot.uri, snapshot.sha256, record.locator, result.review_id
FROM publication_claims AS result
JOIN source_claims AS claim ON claim.id = result.claim_id
JOIN source_records AS record ON record.id = claim.record_id
JOIN source_snapshots AS snapshot ON snapshot.id = record.snapshot_id
JOIN identifiers AS subject ON subject.id = claim.subject_id
JOIN namespaces AS subject_ns ON subject_ns.key = subject.namespace_key
LEFT JOIN identifiers AS object ON object.id = claim.object_id
LEFT JOIN namespaces AS object_ns ON object_ns.key = object.namespace_key
WHERE result.status = 'included'
  AND snapshot.permits_public_index = 1
  AND subject_ns.is_public = 1
  AND (claim.literal_object IS NULL OR object_ns.is_public = 1);

-- The initial cluster policy admits explicit equivalence and Japanese new forms.
CREATE VIEW variant_cluster_edges AS
SELECT publication_key, claim_id, subject_value AS first_value, object_value AS second_value
FROM published_relations
WHERE kind IN ('variant_equivalent', 'japanese_new_form')
  AND subject_namespace = 'unicode' AND object_namespace = 'unicode'
  AND instr(subject_value, ' ') = 0 AND instr(object_value, ' ') = 0;

CREATE VIEW variant_cluster_separations AS
SELECT pinned.publication_key, pinned.review_id,
       first.value AS first_value, second.value AS second_value
FROM publication_pair_reviews AS pinned
JOIN reviews AS review ON review.id = pinned.review_id
JOIN proposal_revisions AS revision ON revision.id = review.revision_id
JOIN identifiers AS first ON first.id = pinned.first_id
JOIN identifiers AS second ON second.id = pinned.second_id
WHERE pinned.purpose = 'variant_cluster' AND revision.action = 'separate'
  AND first.namespace_key = 'unicode' AND second.namespace_key = 'unicode'
  AND instr(first.value, ' ') = 0 AND instr(second.value, ' ') = 0;
