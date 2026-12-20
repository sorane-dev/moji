-- Derived, versioned public Kanji search index tables.
-- All tables are strictly reproducible from the editorial ledger (0001..0006)
-- and keyed by publication_key so multiple versions coexist for diff & rollback.
-- FTS5 virtual tables are intentionally excluded to preserve D1 SQL export portability.
--
-- license_layer values:
--   'base'        : SA-free base data layer (Unicode License V3, CC0 1.0, CC BY 4.0, public notices/OSS)
--   'mj-cc-by-sa' : MJ-derived CC BY-SA 2.1 JP layer (MJ list, MJ hentaigana, MJSU, TKSU, etc.)
--
-- charset_mask bits on search_characters:
--   1  = joyo     (常用漢字)
--   2  = jinmei   (人名用漢字)
--   4  = jisx0213 (JIS X 0213)
--   8  = mj       (MJ 文字図形)
--   16 = gj       (行政事務標準文字 GJ)

CREATE TABLE search_publication_attributions (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    license_layer TEXT NOT NULL CHECK (license_layer IN ('base', 'mj-cc-by-sa')),
    source_key TEXT NOT NULL,
    source_version TEXT NOT NULL,
    terms TEXT NOT NULL,
    attribution_text TEXT NOT NULL,
    landing_url TEXT,
    PRIMARY KEY (publication_key, license_layer, source_key)
) STRICT;

CREATE TABLE search_unicode_blocks (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    block_id INTEGER NOT NULL,
    block_name TEXT NOT NULL,
    start_cp INTEGER NOT NULL,
    end_cp INTEGER NOT NULL CHECK (end_cp >= start_cp),
    plane INTEGER NOT NULL CHECK (plane BETWEEN 0 AND 16),
    char_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (publication_key, block_id)
) STRICT;

CREATE INDEX search_unicode_blocks_range
ON search_unicode_blocks (publication_key, start_cp, end_cp);

CREATE TABLE search_radicals (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    radical_id INTEGER NOT NULL CHECK (radical_id BETWEEN 1 AND 214),
    radical_char TEXT NOT NULL,
    stroke_count INTEGER NOT NULL CHECK (stroke_count > 0),
    name_ja TEXT,
    name_en TEXT,
    PRIMARY KEY (publication_key, radical_id)
) STRICT;

CREATE INDEX search_radicals_name_ja
ON search_radicals (publication_key, name_ja);

CREATE INDEX search_radicals_name_en
ON search_radicals (publication_key, name_en);

CREATE TABLE search_characters (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    identifier_id INTEGER NOT NULL REFERENCES identifiers (id),
    codepoint INTEGER,
    hex TEXT NOT NULL,
    char_text TEXT,
    plane INTEGER CHECK (plane IS NULL OR plane BETWEEN 0 AND 16),
    block_id INTEGER,
    radical_id INTEGER CHECK (radical_id IS NULL OR radical_id BETWEEN 1 AND 214),
    stroke_count INTEGER CHECK (stroke_count IS NULL OR stroke_count BETWEEN 1 AND 64),
    freq_score REAL NOT NULL DEFAULT 0.0,
    charset_mask INTEGER NOT NULL DEFAULT 0,
    jis_level INTEGER NOT NULL DEFAULT 99,
    license_layer TEXT NOT NULL DEFAULT 'base' CHECK (license_layer IN ('base', 'mj-cc-by-sa')),
    PRIMARY KEY (publication_key, identifier_id),
    FOREIGN KEY (publication_key, block_id) REFERENCES search_unicode_blocks (publication_key, block_id),
    FOREIGN KEY (publication_key, radical_id) REFERENCES search_radicals (publication_key, radical_id)
) STRICT;

CREATE INDEX search_characters_codepoint
ON search_characters (publication_key, codepoint);

CREATE INDEX search_characters_hex
ON search_characters (publication_key, hex);

CREATE INDEX search_characters_radical_rank
ON search_characters (publication_key, radical_id, jis_level, freq_score DESC, codepoint);

CREATE INDEX search_characters_stroke_rank
ON search_characters (publication_key, stroke_count, jis_level, freq_score DESC, codepoint);

CREATE INDEX search_characters_charset_rank
ON search_characters (publication_key, charset_mask, jis_level, freq_score DESC, codepoint);

CREATE TABLE search_readings (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    identifier_id INTEGER NOT NULL REFERENCES identifiers (id),
    reading_type TEXT NOT NULL CHECK (reading_type IN ('on', 'kun', 'pinyin', 'jyutping', 'hangul', 'hanviet', 'tang', 'bopomofo')),
    reading_value TEXT NOT NULL,
    normalized_value TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'ja',
    match_priority INTEGER NOT NULL DEFAULT 100,
    claim_id INTEGER REFERENCES source_claims (id),
    license_layer TEXT NOT NULL DEFAULT 'base' CHECK (license_layer IN ('base', 'mj-cc-by-sa')),
    PRIMARY KEY (publication_key, identifier_id, reading_type, reading_value),
    FOREIGN KEY (publication_key, identifier_id) REFERENCES search_characters (publication_key, identifier_id)
) STRICT;

CREATE INDEX search_readings_lookup
ON search_readings (publication_key, normalized_value, reading_type, match_priority, identifier_id);

CREATE INDEX search_readings_by_char
ON search_readings (publication_key, identifier_id, reading_type);

CREATE TABLE search_meanings (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    id INTEGER NOT NULL,
    identifier_id INTEGER NOT NULL REFERENCES identifiers (id),
    meaning_text TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'en',
    claim_id INTEGER REFERENCES source_claims (id),
    license_layer TEXT NOT NULL DEFAULT 'base' CHECK (license_layer IN ('base', 'mj-cc-by-sa')),
    PRIMARY KEY (publication_key, id),
    FOREIGN KEY (publication_key, identifier_id) REFERENCES search_characters (publication_key, identifier_id)
) STRICT;

CREATE INDEX search_meanings_by_char
ON search_meanings (publication_key, identifier_id);

CREATE INDEX search_meanings_text
ON search_meanings (publication_key, language, meaning_text);

CREATE TABLE search_admin_codes (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    system TEXT NOT NULL,
    value TEXT NOT NULL,
    identifier_id INTEGER NOT NULL REFERENCES identifiers (id),
    claim_id INTEGER REFERENCES source_claims (id),
    license_layer TEXT NOT NULL DEFAULT 'base' CHECK (license_layer IN ('base', 'mj-cc-by-sa')),
    PRIMARY KEY (publication_key, system, value, identifier_id)
) STRICT;

CREATE INDEX search_admin_codes_by_char
ON search_admin_codes (publication_key, identifier_id, system);

CREATE TABLE search_ivs_admin_codes (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    ivs_identifier_id INTEGER NOT NULL REFERENCES identifiers (id),
    system TEXT NOT NULL,
    value TEXT NOT NULL,
    claim_id INTEGER REFERENCES source_claims (id),
    license_layer TEXT NOT NULL DEFAULT 'mj-cc-by-sa' CHECK (license_layer IN ('base', 'mj-cc-by-sa')),
    PRIMARY KEY (publication_key, ivs_identifier_id, system, value)
) STRICT;

CREATE INDEX search_ivs_admin_codes_lookup
ON search_ivs_admin_codes (publication_key, system, value);

CREATE TABLE search_dict_refs (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    dict_code TEXT NOT NULL,
    ref_value TEXT NOT NULL,
    identifier_id INTEGER NOT NULL REFERENCES identifiers (id),
    claim_id INTEGER REFERENCES source_claims (id),
    license_layer TEXT NOT NULL DEFAULT 'base' CHECK (license_layer IN ('base', 'mj-cc-by-sa')),
    PRIMARY KEY (publication_key, dict_code, ref_value, identifier_id)
) STRICT;

CREATE INDEX search_dict_refs_by_char
ON search_dict_refs (publication_key, identifier_id, dict_code);

CREATE TABLE search_ids (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    identifier_id INTEGER NOT NULL REFERENCES identifiers (id),
    ids_string TEXT NOT NULL,
    claim_id INTEGER REFERENCES source_claims (id),
    license_layer TEXT NOT NULL DEFAULT 'base' CHECK (license_layer IN ('base', 'mj-cc-by-sa')),
    PRIMARY KEY (publication_key, identifier_id, ids_string)
) STRICT;

CREATE INDEX search_ids_string
ON search_ids (publication_key, ids_string);

CREATE TABLE search_components (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    parent_id INTEGER NOT NULL REFERENCES identifiers (id),
    element_id INTEGER NOT NULL REFERENCES identifiers (id),
    scheme TEXT NOT NULL CHECK (scheme IN ('mjdc', 'cns')),
    claim_id INTEGER REFERENCES source_claims (id),
    license_layer TEXT NOT NULL DEFAULT 'base' CHECK (license_layer IN ('base', 'mj-cc-by-sa')),
    PRIMARY KEY (publication_key, parent_id, element_id, scheme)
) STRICT;

CREATE INDEX search_components_reverse
ON search_components (publication_key, element_id, scheme, parent_id);

CREATE TABLE search_ivd_collections (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    name TEXT NOT NULL,
    version TEXT,
    source_url TEXT,
    PRIMARY KEY (publication_key, name)
) STRICT;

CREATE TABLE search_ivd_sequences (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    base_cp INTEGER NOT NULL,
    vs_cp INTEGER NOT NULL,
    collection TEXT NOT NULL,
    identifier_id INTEGER REFERENCES identifiers (id),
    figure_code TEXT NOT NULL,
    claim_id INTEGER REFERENCES source_claims (id),
    license_layer TEXT NOT NULL DEFAULT 'base' CHECK (license_layer IN ('base', 'mj-cc-by-sa')),
    PRIMARY KEY (publication_key, base_cp, vs_cp, collection),
    FOREIGN KEY (publication_key, collection) REFERENCES search_ivd_collections (publication_key, name)
) STRICT;

CREATE INDEX search_ivd_sequences_figure
ON search_ivd_sequences (publication_key, figure_code);

CREATE INDEX search_ivd_sequences_identifier
ON search_ivd_sequences (publication_key, identifier_id);

CREATE TABLE search_shrinkmaps (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    figure_code TEXT NOT NULL,
    scheme TEXT NOT NULL CHECK (scheme IN ('mj', 'tk')),
    jisx0213_kuten TEXT NOT NULL,
    ucs_codepoint INTEGER NOT NULL,
    remark TEXT,
    claim_id INTEGER REFERENCES source_claims (id),
    license_layer TEXT NOT NULL DEFAULT 'mj-cc-by-sa' CHECK (license_layer IN ('base', 'mj-cc-by-sa')),
    PRIMARY KEY (publication_key, scheme, figure_code)
) STRICT;

CREATE INDEX search_shrinkmaps_by_ucs
ON search_shrinkmaps (publication_key, ucs_codepoint, scheme);

CREATE TABLE search_hentaigana (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    mj_code TEXT NOT NULL,
    identifier_id INTEGER REFERENCES identifiers (id),
    sound_value TEXT NOT NULL,
    source_kanji_id INTEGER REFERENCES identifiers (id),
    unicode_name TEXT,
    koseki_code TEXT,
    gakujutsu_code TEXT,
    ninjal_url TEXT,
    claim_id INTEGER REFERENCES source_claims (id),
    license_layer TEXT NOT NULL DEFAULT 'mj-cc-by-sa' CHECK (license_layer IN ('base', 'mj-cc-by-sa')),
    PRIMARY KEY (publication_key, mj_code)
) STRICT;

CREATE INDEX search_hentaigana_sound
ON search_hentaigana (publication_key, sound_value);

CREATE INDEX search_hentaigana_source_kanji
ON search_hentaigana (publication_key, source_kanji_id);

CREATE TABLE search_hentaigana_onka (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    mj_code TEXT NOT NULL,
    sound_value TEXT NOT NULL,
    PRIMARY KEY (publication_key, mj_code, sound_value),
    FOREIGN KEY (publication_key, mj_code) REFERENCES search_hentaigana (publication_key, mj_code)
) STRICT;

CREATE INDEX search_hentaigana_onka_sound
ON search_hentaigana_onka (publication_key, sound_value);

CREATE TABLE search_variant_edges (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    from_id INTEGER NOT NULL REFERENCES identifiers (id),
    to_id INTEGER NOT NULL REFERENCES identifiers (id),
    kind TEXT NOT NULL,
    claim_id INTEGER NOT NULL REFERENCES source_claims (id),
    directed INTEGER NOT NULL DEFAULT 0 CHECK (directed IN (0, 1)),
    source_key TEXT NOT NULL,
    license_layer TEXT NOT NULL DEFAULT 'base' CHECK (license_layer IN ('base', 'mj-cc-by-sa')),
    PRIMARY KEY (publication_key, from_id, to_id, kind, claim_id)
) STRICT;

CREATE INDEX search_variant_edges_to
ON search_variant_edges (publication_key, to_id, from_id);

CREATE INDEX search_variant_edges_layer
ON search_variant_edges (publication_key, license_layer);

CREATE TABLE search_variant_closures (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    source_id INTEGER NOT NULL REFERENCES identifiers (id),
    target_id INTEGER NOT NULL REFERENCES identifiers (id),
    hop_count INTEGER NOT NULL CHECK (hop_count > 0),
    PRIMARY KEY (publication_key, source_id, target_id)
) STRICT;

CREATE INDEX search_variant_closures_target
ON search_variant_closures (publication_key, target_id, hop_count);

CREATE TABLE search_confusables (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    source_id INTEGER NOT NULL REFERENCES identifiers (id),
    target_id INTEGER NOT NULL REFERENCES identifiers (id),
    claim_id INTEGER REFERENCES source_claims (id),
    license_layer TEXT NOT NULL DEFAULT 'base' CHECK (license_layer IN ('base', 'mj-cc-by-sa')),
    PRIMARY KEY (publication_key, source_id, target_id)
) STRICT;

CREATE INDEX search_confusables_target
ON search_confusables (publication_key, target_id);

CREATE TABLE search_hans_hant (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    from_id INTEGER NOT NULL REFERENCES identifiers (id),
    to_id INTEGER NOT NULL REFERENCES identifiers (id),
    direction TEXT NOT NULL CHECK (direction IN ('s2t', 't2s', 'both')),
    claim_id INTEGER REFERENCES source_claims (id),
    license_layer TEXT NOT NULL DEFAULT 'base' CHECK (license_layer IN ('base', 'mj-cc-by-sa')),
    PRIMARY KEY (publication_key, from_id, to_id, direction)
) STRICT;

CREATE INDEX search_hans_hant_to
ON search_hans_hant (publication_key, to_id, direction);

CREATE TABLE search_stroke_sequences (
    publication_key TEXT NOT NULL REFERENCES publications (key),
    identifier_id INTEGER NOT NULL REFERENCES identifiers (id),
    sequence TEXT NOT NULL,
    claim_id INTEGER REFERENCES source_claims (id),
    license_layer TEXT NOT NULL DEFAULT 'base' CHECK (license_layer IN ('base', 'mj-cc-by-sa')),
    PRIMARY KEY (publication_key, identifier_id)
) STRICT;
