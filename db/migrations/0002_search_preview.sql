CREATE TABLE search_versions (
    publication_key TEXT PRIMARY KEY REFERENCES publications (key),
    label TEXT NOT NULL
) STRICT;

CREATE TABLE search_active_version (
    slot INTEGER PRIMARY KEY CHECK (slot = 1),
    publication_key TEXT NOT NULL REFERENCES search_versions (publication_key)
) STRICT;

CREATE TABLE search_cluster_members (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    member_value TEXT NOT NULL,
    representative_value TEXT NOT NULL,
    PRIMARY KEY (publication_key, member_value)
) STRICT;

CREATE INDEX search_cluster_members_by_representative
ON search_cluster_members (publication_key, representative_value, member_value);
