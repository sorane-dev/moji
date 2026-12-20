use std::fs;
use std::path::Path;

use moji_search_core::detect::{format_codepoint, format_hex};
use moji_search_core::radicals::KANGXI_RADICALS;
use rusqlite::{Connection, params};

use crate::{Result, ensure_identifier};

pub fn seed_radicals(conn: &Connection, publication_key: &str) -> Result<()> {
    let mut stmt = conn.prepare(
        "INSERT OR REPLACE INTO search_radicals
         (publication_key, radical_id, radical_char, stroke_count, name_ja, name_en)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6)",
    )?;
    for rad in &KANGXI_RADICALS {
        stmt.execute(params![
            publication_key,
            i64::from(rad.number),
            rad.radical_char.to_string(),
            i64::from(rad.stroke_count),
            rad.name_ja,
            rad.name_en,
        ])?;
    }
    Ok(())
}

pub fn import_blocks(conn: &Connection, publication_key: &str, path: &Path) -> Result<usize> {
    let text = fs::read_to_string(path)?;
    let mut stmt = conn.prepare(
        "INSERT OR REPLACE INTO search_unicode_blocks
         (publication_key, block_id, block_name, start_cp, end_cp, plane, char_count)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)",
    )?;
    let mut count = 0usize;
    for line in text.lines() {
        let trimmed = line.trim();
        if trimmed.is_empty() || trimmed.starts_with('#') {
            continue;
        }
        let Some((range, name)) = trimmed.split_once(';') else {
            continue;
        };
        let Some((start_s, end_s)) = range.trim().split_once("..") else {
            continue;
        };
        let Ok(start_cp) = u32::from_str_radix(start_s.trim(), 16) else {
            continue;
        };
        let Ok(end_cp) = u32::from_str_radix(end_s.trim(), 16) else {
            continue;
        };
        count += 1;
        let plane = start_cp >> 16;
        let char_count = end_cp.saturating_sub(start_cp) + 1;
        stmt.execute(params![
            publication_key,
            count as i64,
            name.trim(),
            i64::from(start_cp),
            i64::from(end_cp),
            i64::from(plane),
            i64::from(char_count),
        ])?;
    }
    Ok(count)
}

pub fn import_unicode_data(conn: &Connection, publication_key: &str, path: &Path) -> Result<usize> {
    let text = fs::read_to_string(path)?;
    let mut blocks_stmt = conn.prepare(
        "SELECT block_id, start_cp, end_cp FROM search_unicode_blocks
         WHERE publication_key = ?1 ORDER BY start_cp",
    )?;
    let blocks: Vec<(i64, u32, u32)> = blocks_stmt
        .query_map(params![publication_key], |r| {
            Ok((r.get(0)?, r.get::<_, u32>(1)?, r.get::<_, u32>(2)?))
        })?
        .collect::<std::result::Result<Vec<_>, _>>()?;

    let mut insert = conn.prepare(
        "INSERT OR IGNORE INTO search_characters
         (publication_key, identifier_id, codepoint, hex, char_text, plane, block_id, license_layer)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, 'base')",
    )?;
    let mut count = 0usize;
    let mut range_start: Option<u32> = None;

    for line in text.lines() {
        let mut fields = line.split(';');
        let Some(cp_hex) = fields.next() else {
            continue;
        };
        let Some(name) = fields.next() else {
            continue;
        };
        let Ok(cp) = u32::from_str_radix(cp_hex.trim(), 16) else {
            continue;
        };
        if name.ends_with(", First>") {
            range_start = Some(cp);
            continue;
        }
        let cps: std::ops::RangeInclusive<u32> = if name.ends_with(", Last>") {
            let start = range_start.take().unwrap_or(cp);
            start..=cp
        } else {
            cp..=cp
        };
        for c in cps {
            let Some(ch) = char::from_u32(c) else {
                continue;
            };
            let id_value = format_codepoint(c);
            let ident_id = ensure_identifier(conn, "unicode", &id_value)?;
            let block_id = blocks
                .iter()
                .find(|(_, s, e)| c >= *s && c <= *e)
                .map(|(bid, _, _)| *bid);
            insert.execute(params![
                publication_key,
                ident_id,
                i64::from(c),
                format_hex(c),
                ch.to_string(),
                i64::from(c >> 16),
                block_id,
            ])?;
            count += 1;
        }
    }
    Ok(count)
}
