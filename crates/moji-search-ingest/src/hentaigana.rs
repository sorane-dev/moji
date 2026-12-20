use std::fs::{self, File};
use std::io::Read;
use std::path::Path;

use moji_search_core::detect::format_codepoint;
use moji_search_core::license::LicenseLayer;
use rusqlite::{Connection, params};
use zip::ZipArchive;

use crate::xlsx::read_xlsx_rows_from_bytes;
use crate::{Result, ensure_identifier, ensure_snapshot, register_attribution, synthetic_sha256};

fn parse_cp_hex(raw: &str) -> Option<u32> {
    let trimmed = raw.trim();
    let hex = trimmed
        .strip_prefix("U+")
        .or_else(|| trimmed.strip_prefix("u+"))
        .or_else(|| trimmed.strip_prefix("0x"))
        .unwrap_or(trimmed);
    let cp = u32::from_str_radix(hex, 16).ok()?;
    char::from_u32(cp)?;
    Some(cp)
}

fn cell(row: &[String], col: Option<usize>) -> Option<&str> {
    col.and_then(|i| row.get(i))
        .map(|s| s.trim())
        .filter(|s| !s.is_empty())
}

fn register_hentaigana_source(conn: &Connection, publication_key: &str, artifact: &str) -> Result<()> {
    let sha = synthetic_sha256(&format!("mj-hentaigana:002.01:{artifact}"));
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
    Ok(())
}

fn import_hentaigana_xlsx_zip(
    conn: &Connection,
    publication_key: &str,
    zip_path: &Path,
) -> Result<usize> {
    let file = File::open(zip_path)?;
    let mut archive = ZipArchive::new(file)?;
    let mut xlsx_bytes: Option<Vec<u8>> = None;
    for i in 0..archive.len() {
        let mut entry = archive.by_index(i)?;
        let name = entry.name()?.into_owned();
        if name.ends_with(".xlsx") && !name.contains("__MACOSX") {
            let mut buf = Vec::new();
            entry.read_to_end(&mut buf)?;
            xlsx_bytes = Some(buf);
            break;
        }
    }
    let Some(bytes) = xlsx_bytes else {
        return Ok(0);
    };

    register_hentaigana_source(conn, publication_key, "MJIH00201-xlsx.zip")?;
    let rows = read_xlsx_rows_from_bytes(&bytes)?;
    let Some(header_pos) = rows
        .iter()
        .take(5)
        .position(|r| r.iter().any(|c| c.trim() == "MJ文字図形名"))
    else {
        return Ok(0);
    };
    let header = &rows[header_pos];
    let find_col = |names: &[&str]| -> Option<usize> {
        header
            .iter()
            .position(|h| names.iter().any(|n| h.trim() == *n))
    };

    let c_mj = find_col(&["MJ文字図形名"]);
    let c_name = find_col(&["CharacterName"]);
    let c_ucs = find_col(&["UCS符号位置"]);
    let c_src_ucs = find_col(&["字母のUCS符号位置"]);
    let c_onka1 = find_col(&["音価１", "音価1"]);
    let c_onka2 = find_col(&["音価２", "音価2"]);
    let c_onka3 = find_col(&["音価３", "音価3"]);
    let c_koseki = find_col(&["戸籍統一文字番号"]);
    let c_gakujutsu = find_col(&["学術用変体仮名番号"]);
    let c_url = find_col(&["国語研URL"]);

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

    for row in &rows[header_pos + 1..] {
        let Some(mj_code) = cell(row, c_mj) else {
            continue;
        };
        if !mj_code.starts_with("MJ") {
            continue;
        }
        let Some(sound_value) = cell(row, c_onka1) else {
            continue;
        };
        let ident_id = if let Some(cp) = cell(row, c_ucs).and_then(parse_cp_hex) {
            ensure_identifier(conn, "unicode", &format_codepoint(cp))?
        } else {
            ensure_identifier(conn, "mj", mj_code)?
        };
        let source_kanji_id = cell(row, c_src_ucs)
            .and_then(parse_cp_hex)
            .map(|cp| ensure_identifier(conn, "unicode", &format_codepoint(cp)))
            .transpose()?;

        insert.execute(params![
            publication_key,
            mj_code,
            ident_id,
            sound_value,
            source_kanji_id,
            cell(row, c_name),
            cell(row, c_koseki),
            cell(row, c_gakujutsu),
            cell(row, c_url),
        ])?;

        for col in [c_onka1, c_onka2, c_onka3] {
            if let Some(onka) = cell(row, col) {
                insert_onka.execute(params![publication_key, mj_code, onka])?;
            }
        }
        count += 1;
    }

    Ok(count)
}

/// Imports MJ hentaigana records from `mj-hentaigana/MJIH00201-xlsx.zip`
/// (primary pinned archive), falling back to `mj-hentaigana/hentaigana.tsv`
/// (`mj_code\tsound_value\tcodepoint_hex?\tsource_kanji_hex?\tunicode_name?\tkoseki_code?\tgakujutsu_code?\tninjal_url?\textra_onka_csv?`)
/// under `license_layer = 'mj-cc-by-sa'` (CC BY-SA 2.1 JP).
pub fn import_hentaigana(
    conn: &Connection,
    publication_key: &str,
    originals: &Path,
) -> Result<usize> {
    let zip_path = originals.join("mj-hentaigana/MJIH00201-xlsx.zip");
    if zip_path.exists() {
        return import_hentaigana_xlsx_zip(conn, publication_key, &zip_path);
    }

    let tsv_path = originals.join("mj-hentaigana/hentaigana.tsv");
    if !tsv_path.exists() {
        return Ok(0);
    }
    register_hentaigana_source(conn, publication_key, "hentaigana.tsv")?;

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
        let ident_id = if let Some(cp) = cols
            .get(2)
            .map(|s| s.trim())
            .filter(|s| !s.is_empty())
            .and_then(parse_cp_hex)
        {
            ensure_identifier(conn, "unicode", &format_codepoint(cp))?
        } else {
            ensure_identifier(conn, "mj", mj_code)?
        };
        let source_kanji_id = cols
            .get(3)
            .map(|s| s.trim())
            .filter(|s| !s.is_empty())
            .and_then(parse_cp_hex)
            .map(|cp| ensure_identifier(conn, "unicode", &format_codepoint(cp)))
            .transpose()?;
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
        insert_onka.execute(params![publication_key, mj_code, sound_value])?;
        if let Some(extra) = opt(8) {
            for s in extra.split(',').map(str::trim).filter(|s| !s.is_empty()) {
                insert_onka.execute(params![publication_key, mj_code, s])?;
            }
        }
        count += 1;
    }

    Ok(count)
}
