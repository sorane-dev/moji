use std::collections::HashMap;
use std::fs::{self, File};
use std::io::{BufRead, BufReader};
use std::path::Path;

use moji_search_core::detect::format_codepoint;
use moji_search_core::license::LicenseLayer;
use rusqlite::{Connection, params};
use zip::ZipArchive;

use crate::{Result, ensure_identifier, ensure_snapshot, register_attribution, synthetic_sha256};

fn extract_mj_code(raw: &str) -> Option<&str> {
    let bytes = raw.as_bytes();
    for i in 0..bytes.len().saturating_sub(7) {
        if bytes[i] == b'M'
            && bytes[i + 1] == b'J'
            && bytes[i + 2..i + 8].iter().all(u8::is_ascii_digit)
        {
            return raw.get(i..i + 8);
        }
    }
    None
}

fn process_mjdc_lines(
    conn: &Connection,
    publication_key: &str,
    reader: impl BufRead,
) -> Result<usize> {
    let mut stmt = conn.prepare_cached(
        "INSERT OR IGNORE INTO search_components
         (publication_key, parent_id, element_id, scheme, license_layer)
         VALUES (?1, ?2, ?3, 'mjdc', 'base')",
    )?;
    let mut mj_cache: HashMap<String, i64> = HashMap::with_capacity(64_000);
    let mut parent_id: Option<i64> = None;
    let mut count = 0usize;

    for line_res in reader.lines() {
        let line = line_res?;
        let trimmed = line.trim();
        if trimmed.contains("MJ文字図形=") {
            if let Some(code) = extract_mj_code(trimmed) {
                let id = match mj_cache.get(code) {
                    Some(&cached) => cached,
                    None => {
                        let id = ensure_identifier(conn, "mj", code)?;
                        mj_cache.insert(code.to_owned(), id);
                        id
                    }
                };
                parent_id = Some(id);
            }
        } else if trimmed.contains("</mjdc:要素情報>") || trimmed.contains("</要素情報>") {
            parent_id = None;
        } else if let Some(pid) = parent_id
            && (trimmed.contains("<mjdc:要素図形>") || trimmed.contains("<要素図形>"))
            && let Some(code) = extract_mj_code(trimmed)
        {
            let eid = match mj_cache.get(code) {
                Some(&cached) => cached,
                None => {
                    let id = ensure_identifier(conn, "mj", code)?;
                    mj_cache.insert(code.to_owned(), id);
                    id
                }
            };
            count += stmt.execute(params![publication_key, pid, eid])?;
        }
    }
    Ok(count)
}

/// Imports IPA `mjdc.comp.xml` (MJ element decomposition) into `search_components`
/// under `scheme = 'mjdc'` and `license_layer = 'base'` (CC BY 4.0 per bundled XSD).
pub fn import_mj_components(
    conn: &Connection,
    publication_key: &str,
    originals: &Path,
) -> Result<usize> {
    let xml_path = originals.join("mj-components/mjdc.comp.xml");
    let zip_path = originals.join("mj-components/mjdc.zip");
    if !xml_path.exists() && !zip_path.exists() {
        return Ok(0);
    }

    let sha = synthetic_sha256("mj-components:005.01:mjdc.comp.xml");
    ensure_snapshot(
        conn,
        "mj-components",
        "005.01",
        "mjdc.zip",
        Some("https://moji.or.jp/wp-content/mojikiban/lab/"),
        &sha,
        "CC-BY-4.0 (per bundled mjdc.comp.xsd)",
        true,
    )?;
    register_attribution(
        conn,
        publication_key,
        LicenseLayer::Base,
        "mj-components",
        "005.01",
        "CC-BY-4.0",
        "IPA / 文字情報技術促進協議会 — MJ要素情報一覧（同梱 XSD に CC BY 4.0 明記）",
        Some("https://moji.or.jp/wp-content/mojikiban/lab/"),
    )?;

    if xml_path.exists() {
        let reader = BufReader::with_capacity(256 * 1024, File::open(xml_path)?);
        return process_mjdc_lines(conn, publication_key, reader);
    }

    let file = File::open(zip_path)?;
    let mut archive = ZipArchive::new(file)?;
    for i in 0..archive.len() {
        let entry = archive.by_index(i)?;
        if entry.name()?.ends_with(".xml") {
            let reader = BufReader::with_capacity(256 * 1024, entry);
            return process_mjdc_lines(conn, publication_key, reader);
        }
    }
    Ok(0)
}

/// Imports CJKVI `ids.txt` into `search_ids`.
/// Opt-in only (`--include-ids`) because `ids.txt` inherits CHISE upstream terms
/// (other files in `cjkvi-ids` are GPLv2).
pub fn import_cjkvi_ids(
    conn: &Connection,
    publication_key: &str,
    originals: &Path,
) -> Result<usize> {
    let ids_path = originals.join("cjkvi-ids/ids.txt");
    if !ids_path.exists() {
        return Ok(0);
    }
    let sha = synthetic_sha256("cjkvi-ids:86b4d161:ids.txt");
    ensure_snapshot(
        conn,
        "cjkvi-ids",
        "86b4d161",
        "ids.txt",
        Some("https://github.com/cjkvi/cjkvi-ids"),
        &sha,
        "CHISE upstream terms (non-ids-ext-cde files in repo are GPLv2)",
        true,
    )?;
    register_attribution(
        conn,
        publication_key,
        LicenseLayer::Base,
        "cjkvi-ids",
        "86b4d161",
        "CHISE-upstream",
        "CJKVI / CHISE IDS (opt-in; verify CHISE upstream terms before redistribution)",
        Some("https://github.com/cjkvi/cjkvi-ids"),
    )?;

    let text = fs::read_to_string(ids_path)?;
    let mut stmt = conn.prepare_cached(
        "INSERT OR IGNORE INTO search_ids
         (publication_key, identifier_id, ids_string, license_layer)
         VALUES (?1, ?2, ?3, 'base')",
    )?;
    let mut count = 0usize;

    for line in text.lines() {
        let trimmed = line.trim();
        if trimmed.is_empty() || trimmed.starts_with('#') {
            continue;
        }
        let cols: Vec<&str> = trimmed.split('\t').collect();
        if cols.len() < 3 {
            continue;
        }
        let Some(hex) = cols[0].trim().strip_prefix("U+") else {
            continue;
        };
        let Ok(cp) = u32::from_str_radix(hex, 16) else {
            continue;
        };
        let val = format_codepoint(cp);
        let ident_id = ensure_identifier(conn, "unicode", &val)?;
        for raw_ids in &cols[2..] {
            let ids = raw_ids.split('[').next().unwrap_or(raw_ids).trim();
            if !ids.is_empty() {
                count += stmt.execute(params![publication_key, ident_id, ids])?;
            }
        }
    }

    Ok(count)
}
