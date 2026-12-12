CREATE TABLE editorial_context (
    revision_id INTEGER PRIMARY KEY REFERENCES proposal_revisions (id),
    publication_key TEXT NOT NULL REFERENCES search_versions (publication_key),
    evidence_record_id INTEGER NOT NULL REFERENCES source_records (id)
) STRICT;
