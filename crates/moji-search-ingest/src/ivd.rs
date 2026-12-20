use std::fs;
use std::path::Path;

use moji_search_core::detect::format_ivs;
use moji_search_core::license::LicenseLayer;
use rusqlite::{Connection, params};

use crate::{Result, ensure_identifier, ensure_snapshot, register_attribution, synthetic_sha256};

pub fn import_ivd(
    conn: &Connection,
    publication_key: &str,
    ivd_dir: &Path,
) -> Result<(usize, usize)> {
    let mut collections = 0usize;
    let mut sequences = 0usize;

    let sha = synthetic_sha256("unicode-ivd:2026-08-03:IVD_Sequences.txt");
    let _snapshot_id = ensure_snapshot(
        conn,
        "unicode-ivd",
        "2026-08-03",
        "IVD_Sequences.txt",
        Some("https://www.unicode.org/ivd/data/2026-08-03/"),
        &sha,
        "Unicode-3.0",
        true,
    )?;
    register_attribution(
        conn,
        publication_key,
        LicenseLayer::Base,
        "unicode-ivd",
        "2026-08-03",
        "Unicode-3.0",
        "Unicode, Inc. — Ideographic Variation Database (Unicode License V3)",
        Some("https://www.unicode.org/ivd/"),
    )?;

    let cols_path = ivd_dir.join("IVD_Collections.txt");
    if cols_path.exists() {
        let text = fs::read_to_string(cols_path)?;
        let mut stmt = conn.prepare(
            "INSERT OR REPLACE INTO search_ivd_collections
             (publication_key, name, version, source_url)
             VALUES (?1, ?2, ?3, ?4)",
        )?;
        for line in text.lines() {
            let trimmed = line.trim();
            if trimmed.is_empty() || trimmed.starts_with('#') {
                continue;
            }
            let fields: Vec<&str> = trimmed.split(';').map(str::trim).collect();
            if let Some(name) = fields.first().filter(|n| !n.is_empty()) {
                let source_url = fields.get(1).copied().filter(|u| !u.is_empty());
                stmt.execute(params![publication_key, *name, "2026-08-03", source_url])?;
                collections += 1;
            }
        }
    }

    let seqs_path = ivd_dir.join("IVD_Sequences.txt");
    if seqs_path.exists() {
        let text = fs::read_to_string(seqs_path)?;
        let mut insert_col = conn.prepare(
            "INSERT OR IGNORE INTO search_ivd_collections (publication_key, name, version)
             VALUES (?1, ?2, '2026-08-03')",
        )?;
        let mut insert_seq = conn.prepare(
            "INSERT OR REPLACE INTO search_ivd_sequences
             (publication_key, base_cp, vs_cp, collection, identifier_id, figure_code, license_layer)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6, 'base')",
        )?;
        for line in text.lines() {
            let trimmed = line.trim();
            if trimmed.is_empty() || trimmed.starts_with('#') {
                continue;
            }
            let fields: Vec<&str> = trimmed.split(';').map(str::trim).collect();
            if fields.len() < 3 {
                continue;
            }
            let mut cp_tokens = fields[0].split_ascii_whitespace();
            let (Some(base_s), Some(vs_s)) = (cp_tokens.next(), cp_tokens.next()) else {
                continue;
            };
            let (Ok(base_cp), Ok(vs_cp)) = (
                u32::from_str_radix(base_s, 16),
                u32::from_str_radix(vs_s, 16),
            ) else {
                continue;
            };
            let collection = fields[1];
            let figure_code = fields[2];
            insert_col.execute(params![publication_key, collection])?;
            let ivs_value = format_ivs(base_cp, vs_cp);
            let ident_id = ensure_identifier(conn, "unicode", &ivs_value)?;
            insert_seq.execute(params![
                publication_key,
                i64::from(base_cp),
                i64::from(vs_cp),
                collection,
                ident_id,
                figure_code,
            ])?;
            sequences += 1;
        }
    }

    Ok((collections, sequences))
}
