use std::fs;
use std::path::Path;

use moji_search_core::detect::format_codepoint;
use moji_search_core::license::LicenseLayer;
use rusqlite::{Connection, params};

use crate::{Result, ensure_identifier, ensure_snapshot, register_attribution, synthetic_sha256};

/// Imports MJ hentaigana records from `mj-hentaigana/hentaigana.tsv` (columns:
/// `mj_code\tsound_value\tcodepoint_hex?\tsource_kanji_hex?\tunicode_name?\tkoseki_code?\tgakujutsu_code?\tninjal_url?\textra_onka_csv?`)
/// under `license_layer = 'mj-cc-by-sa'` (CC BY-SA 2.1 JP).
pub fn import_hentaigana(
    conn: &Connection,
    publication_key: &str,
    originals: &Path,
) -> Result<usize> {
    let tsv_path = originals.join("mj-hentaigana/hentaigana.tsv");
    if !tsv_path.exists() {
        return Ok(0);
    }
    let sha = synthetic_sha256("mj-hentaigana:002.01:hentaigana.tsv");
    ensure_snapshot(
        conn,
        "mj-hentaigana",
        "002.01",
        "MJIH00201-xlsx.zip",
        Some("https://moji.or.jp/mojikiban/mjlist/"),
        &sha,
        "CC-BY-SA-2.1-JP",
        true,
    )?;
    register_attribution(
        conn,
        publication_key,
        LicenseLayer::MjCcBySa,
        "mj-hentaigana",
        "002.01",
        "CC-BY-SA-2.1-JP",
        "IPA / 文字情報技術促進協議会 — MJ文字情報一覧表 変体仮名編（CC BY-SA 2.1 JP）",
        Some("https://moji.or.jp/mojikiban/mjlist/"),
    )?;

    let text = fs::read_to_string(tsv_path)?;
    let mut insert = conn.prepare(
        "INSERT OR REPLACE INTO search_hentaigana
         (publication_key, mj_code, identifier_id, sound_value, source_kanji_id, unicode_name, koseki_code, gakujutsu_code, ninjal_url, license_layer)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, 'mj-cc-by-sa')",
    )?;
    let mut insert_onka = conn.prepare(
        "INSERT OR IGNORE INTO search_hentaigana_onka (publication_key, mj_code, sound_value)
         VALUES (?1, ?2, ?3)",
    )?;
    let mut count = 0usize;

    for line in text.lines() {
        let trimmed = line.trim();
        if trimmed.is_empty() || trimmed.starts_with('#') {
            continue;
        }
        let cols: Vec<&str> = trimmed.split('\t').collect();
        if cols.len() < 2 {
            continue;
        }
        let mj_code = cols[0].trim();
        let sound_value = cols[1].trim();
        if mj_code.is_empty() || sound_value.is_empty() {
            continue;
        }
        let ident_id = if let Some(cp_s) = cols.get(2).map(|s| s.trim()).filter(|s| !s.is_empty()) {
            let hex = cp_s.strip_prefix("U+").or_else(|| cp_s.strip_prefix("0x")).unwrap_or(cp_s);
            if let Ok(cp) = u32::from_str_radix(hex, 16) {
                Some(ensure_identifier(conn, "unicode", &format_codepoint(cp))?)
            } else {
                Some(ensure_identifier(conn, "mj", mj_code)?)
            }
        } else {
            Some(ensure_identifier(conn, "mj", mj_code)?)
        };
        let source_kanji_id = if let Some(sk) = cols.get(3).map(|s| s.trim()).filter(|s| !s.is_empty()) {
            let hex = sk.strip_prefix("U+").or_else(|| sk.strip_prefix("0x")).unwrap_or(sk);
            u32::from_str_radix(hex, 16)
                .ok()
                .map(|cp| ensure_identifier(conn, "unicode", &format_codepoint(cp)))
                .transpose()?
        } else {
            None
        };
        let opt = |idx: usize| cols.get(idx).map(|s| s.trim()).filter(|s| !s.is_empty());
        insert.execute(params![
            publication_key,
            mj_code,
            ident_id,
            sound_value,
            source_kanji_id,
            opt(4),
            opt(5),
            opt(6),
            opt(7),
        ])?;
        if let Some(extra) = opt(8) {
            for s in extra.split(',').map(str::trim).filter(|s| !s.is_empty()) {
                insert_onka.execute(params![publication_key, mj_code, s])?;
            }
        }
        count += 1;
    }

    Ok(count)
}
