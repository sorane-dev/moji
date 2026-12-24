-- Add indexes for identifier value lookups and Unicode block coverage joins,
-- and populate SQLite query planner statistics (sqlite_stat1).

CREATE INDEX IF NOT EXISTS identifiers_value ON identifiers (value);
CREATE INDEX IF NOT EXISTS search_characters_block ON search_characters (publication_key, block_id);
ANALYZE;
