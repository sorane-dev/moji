use rusqlite::Connection;

use crate::Result;

const MIGRATIONS: &[&str] = &[
    include_str!("../../../db/migrations/0001_character_register.sql"),
    include_str!("../../../db/migrations/0002_search_preview.sql"),
    include_str!("../../../db/migrations/0003_editorial_context.sql"),
    include_str!("../../../db/migrations/0004_editorial_authorization.sql"),
    include_str!("../../../db/migrations/0005_editorial_users.sql"),
    include_str!("../../../db/migrations/0006_editorial_solo_confirmation.sql"),
    include_str!("../../../db/migrations/0007_search_index.sql"),
    include_str!("../../../db/migrations/0008_search_shrinkmaps_gj.sql"),
    include_str!("../../../db/migrations/0009_search_query_indexes.sql"),
    include_str!("../../../db/migrations/0010_search_meanings_fts.sql"),
];

/// Applies migrations `0001`..`0010` on a fresh SQLite connection with FK checks enabled.
pub fn apply_all(conn: &Connection) -> Result<()> {
    conn.execute_batch("PRAGMA foreign_keys = ON;")?;
    for sql in MIGRATIONS {
        conn.execute_batch(sql)?;
    }
    Ok(())
}
