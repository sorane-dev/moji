-- Add FTS5 trigram index for substring search on search_meanings.meaning_text
-- with triggers to keep external-content index in sync across rebuilds and edits.

CREATE VIRTUAL TABLE IF NOT EXISTS search_meanings_fts USING fts5(
    publication_key UNINDEXED,
    meaning_text,
    content='search_meanings',
    content_rowid='rowid',
    tokenize='trigram'
);

CREATE TRIGGER IF NOT EXISTS search_meanings_ai AFTER INSERT ON search_meanings BEGIN
    INSERT INTO search_meanings_fts(rowid, publication_key, meaning_text)
    VALUES (new.rowid, new.publication_key, new.meaning_text);
END;

CREATE TRIGGER IF NOT EXISTS search_meanings_ad AFTER DELETE ON search_meanings BEGIN
    INSERT INTO search_meanings_fts(search_meanings_fts, rowid, publication_key, meaning_text)
    VALUES ('delete', old.rowid, old.publication_key, old.meaning_text);
END;

CREATE TRIGGER IF NOT EXISTS search_meanings_au AFTER UPDATE ON search_meanings BEGIN
    INSERT INTO search_meanings_fts(search_meanings_fts, rowid, publication_key, meaning_text)
    VALUES ('delete', old.rowid, old.publication_key, old.meaning_text);
    INSERT INTO search_meanings_fts(rowid, publication_key, meaning_text)
    VALUES (new.rowid, new.publication_key, new.meaning_text);
END;

INSERT INTO search_meanings_fts(search_meanings_fts) VALUES ('rebuild');
ANALYZE;
