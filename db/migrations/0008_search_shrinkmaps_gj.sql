-- Widen search_shrinkmaps.scheme CHECK constraint to include 'gj'
-- for Digital Agency's JIS X 0213 substitution map (substitute_jisx0213_gj_1.0.txt).

CREATE TABLE search_shrinkmaps_new (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    figure_code TEXT NOT NULL,
    scheme TEXT NOT NULL CHECK (scheme IN ('mj', 'tk', 'gj')),
    jisx0213_kuten TEXT NOT NULL,
    ucs_codepoint INTEGER NOT NULL,
    remark TEXT,
    claim_id INTEGER REFERENCES source_claims (id),
    license_layer TEXT NOT NULL DEFAULT 'mj-cc-by-sa' CHECK (license_layer IN ('base', 'mj-cc-by-sa')),
    PRIMARY KEY (publication_key, scheme, figure_code)
) STRICT;

INSERT INTO search_shrinkmaps_new (
    publication_key, figure_code, scheme, jisx0213_kuten, ucs_codepoint, remark, claim_id, license_layer
)
SELECT publication_key, figure_code, scheme, jisx0213_kuten, ucs_codepoint, remark, claim_id, license_layer
FROM search_shrinkmaps;

DROP TABLE search_shrinkmaps;
ALTER TABLE search_shrinkmaps_new RENAME TO search_shrinkmaps;

CREATE INDEX search_shrinkmaps_by_ucs
ON search_shrinkmaps (publication_key, ucs_codepoint, scheme);
