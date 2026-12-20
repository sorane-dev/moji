use std::fs;
use std::path::Path;

use moji_search_core::api::CodemapBlockRow;
use rusqlite::{Connection, params};
use serde::Serialize;

use crate::Result;

#[derive(Debug, Serialize)]
pub struct CodemapExport {
    pub publication_key: String,
    pub blocks: Vec<CodemapBlockRow>,
}

/// Exports per-Unicode-block coverage counts as deterministic JSON.
pub fn export_codemap_json(
    conn: &Connection,
    publication_key: &str,
    out_path: &Path,
) -> Result<CodemapExport> {
    if let Some(parent) = out_path.parent()
        && !parent.as_os_str().is_empty()
    {
        fs::create_dir_all(parent)?;
    }
    let mut stmt = conn.prepare(
        "SELECT b.block_id, b.block_name, b.plane, b.start_cp, b.end_cp,
                COUNT(c.identifier_id) AS total,
                COALESCE(SUM(CASE WHEN (c.charset_mask & 1) <> 0 THEN 1 ELSE 0 END), 0) AS joyo,
                COALESCE(SUM(CASE WHEN (c.charset_mask & 2) <> 0 THEN 1 ELSE 0 END), 0) AS jinmei,
                COALESCE(SUM(CASE WHEN (c.charset_mask & 4) <> 0 THEN 1 ELSE 0 END), 0) AS jisx0213,
                COALESCE(SUM(CASE WHEN (c.charset_mask & 8) <> 0 THEN 1 ELSE 0 END), 0) AS mj,
                COALESCE(SUM(CASE WHEN (c.charset_mask & 16) <> 0 THEN 1 ELSE 0 END), 0) AS gj
         FROM search_unicode_blocks b
         LEFT JOIN search_characters c
           ON c.publication_key = b.publication_key AND c.block_id = b.block_id
         WHERE b.publication_key = ?1
         GROUP BY b.block_id
         ORDER BY b.start_cp",
    )?;
    let blocks: Vec<CodemapBlockRow> = stmt
        .query_map(params![publication_key], |r| {
            Ok(CodemapBlockRow {
                block_id: r.get(0)?,
                block_name: r.get(1)?,
                plane: r.get(2)?,
                start_cp: r.get(3)?,
                end_cp: r.get(4)?,
                total: r.get::<_, i64>(5)? as u64,
                joyo: r.get::<_, i64>(6)? as u64,
                jinmei: r.get::<_, i64>(7)? as u64,
                jisx0213: r.get::<_, i64>(8)? as u64,
                mj: r.get::<_, i64>(9)? as u64,
                gj: r.get::<_, i64>(10)? as u64,
            })
        })?
        .collect::<std::result::Result<Vec<_>, _>>()?;

    let export = CodemapExport {
        publication_key: publication_key.to_owned(),
        blocks,
    };
    fs::write(out_path, serde_json::to_string_pretty(&export)?)?;
    Ok(export)
}
