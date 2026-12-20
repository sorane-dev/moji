//! Parser for 行政事務標準文字 (GJ) figure names and provisional Plane 16 PUA codes.
//!
//! Mirrors `scripts/extract_gj_codes.py` 1:1 using Poppler `pdftotext -enc UTF-8 -layout`:
//! - `gj-repertoire/character-specification.pdf` -> `GJ000001`..`GJ009420` (`listed_glyph`)
//! - `gj-reference-font/acgjm-20260818.zip` (`*/characters-map.pdf`) -> `U+100000`..`U+10FFFD`
//!   under private-use namespace `gj-pua-20260818` (`provisional_encoding`).
//! - Also supports `gj-repertoire/gj-codes.csv` fallback for fast hermetic tests.

use std::collections::{BTreeMap, BTreeSet};
use std::fs::{self, File};
use std::io::{Read, Write};
use std::path::Path;
use std::process::{Command, Stdio};

use moji_search_core::charset::BIT_GJ;
use moji_search_core::license::LicenseLayer;
use rusqlite::{Connection, params};
use zip::ZipArchive;

use crate::{
    IngestError, Result, ensure_identifier, ensure_namespace, ensure_snapshot,
    register_attribution, synthetic_sha256,
};

const GJ_PUA_NS: &str = "gj-pua-20260818";

#[derive(Debug, Clone)]
struct GjEntry {
    name: String,
    codepoint: String,
    repertoire_page: usize,
    encoding_page: usize,
}

fn run_pdftotext_bytes(pdf_bytes: &[u8]) -> Result<String> {
    let mut child = Command::new("pdftotext")
        .arg("-enc")
        .arg("UTF-8")
        .arg("-layout")
        .arg("-")
        .arg("-")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| IngestError::Invalid(format!("failed to spawn pdftotext: {e}")))?;

    if let Some(mut stdin) = child.stdin.take() {
        stdin.write_all(pdf_bytes)?;
    }
    let output = child.wait_with_output()?;
    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        return Err(IngestError::Invalid(format!("pdftotext failed: {stderr}")));
    }
    String::from_utf8(output.stdout)
        .map_err(|e| IngestError::Invalid(format!("pdftotext output was not valid UTF-8: {e}")))
}

fn is_gj_name_at(bytes: &[u8], i: usize) -> bool {
    if i + 8 > bytes.len() {
        return false;
    }
    if bytes[i] != b'G' || bytes[i + 1] != b'J' {
        return false;
    }
    if !bytes[i + 2..i + 8].iter().all(|b| b.is_ascii_digit()) {
        return false;
    }
    let prev_ok = i == 0 || !bytes[i - 1].is_ascii_alphanumeric();
    let next_ok = i + 8 == bytes.len() || !bytes[i + 8].is_ascii_digit();
    prev_ok && next_ok
}

fn extract_repertoire_pages(pdf_text: &str) -> Result<BTreeMap<String, usize>> {
    let mut map = BTreeMap::new();
    for (page_idx, page) in pdf_text.split('\x0c').enumerate() {
        let page_no = page_idx + 1;
        let bytes = page.as_bytes();
        let mut i = 0;
        while i + 8 <= bytes.len() {
            if is_gj_name_at(bytes, i) {
                let name = String::from_utf8_lossy(&bytes[i..i + 8]).into_owned();
                if map.insert(name.clone(), page_no).is_some() {
                    return Err(IngestError::Invalid(format!(
                        "duplicate figure name in GJ repertoire: {name}"
                    )));
                }
                i += 8;
            } else {
                i += 1;
            }
        }
    }
    Ok(map)
}

fn is_upper_hex(b: u8) -> bool {
    b.is_ascii_digit() || (b'A'..=b'F').contains(&b)
}

fn extract_encoding_map(pdf_text: &str) -> Result<BTreeMap<String, (String, usize)>> {
    let mut map = BTreeMap::new();
    let mut seen_cps = BTreeSet::new();

    for (page_idx, page) in pdf_text.split('\x0c').enumerate() {
        let page_no = page_idx + 1;
        let bytes = page.as_bytes();
        let mut i = 0;
        while i + 8 <= bytes.len() {
            if bytes[i] == b'U'
                && bytes[i + 1] == b'+'
                && bytes[i + 2..i + 8].iter().all(|&b| is_upper_hex(b))
                && (i == 0 || !bytes[i - 1].is_ascii_alphanumeric())
            {
                let cp_str = &page[i..i + 8];
                let mut j = i + 8;
                while j < bytes.len() && (bytes[j] == b' ' || bytes[j] == b'\t') {
                    j += 1;
                }
                if j + 8 <= bytes.len()
                    && bytes[j] == b'G'
                    && bytes[j + 1] == b'J'
                    && bytes[j + 2..j + 8].iter().all(|b| b.is_ascii_digit())
                    && (j + 8 == bytes.len() || !bytes[j + 8].is_ascii_digit())
                {
                    let hex = &cp_str[2..];
                    let cp_val = u32::from_str_radix(hex, 16)
                        .map_err(|e| IngestError::Invalid(format!("invalid PUA hex {cp_str}: {e}")))?;
                    if !(0x100000..=0x10FFFD).contains(&cp_val) {
                        return Err(IngestError::Invalid(format!(
                            "GJ provisional code outside Plane 16 private use: {cp_str}"
                        )));
                    }
                    let name = page[j..j + 8].to_owned();
                    if map.contains_key(&name) || !seen_cps.insert(cp_str.to_owned()) {
                        return Err(IngestError::Invalid(format!(
                            "duplicate figure name or code in GJ encoding map: {name} {cp_str}"
                        )));
                    }
                    map.insert(name, (cp_str.to_owned(), page_no));
                    i = j + 8;
                    continue;
                }
            }
            i += 1;
        }
    }
    Ok(map)
}

fn load_from_pdfs(repertoire_pdf: &Path, font_zip: &Path) -> Result<Vec<GjEntry>> {
    let rep_bytes = fs::read(repertoire_pdf)?;
    let rep_text = run_pdftotext_bytes(&rep_bytes)?;
    let repertoire = extract_repertoire_pages(&rep_text)?;
    if repertoire.is_empty() {
        return Err(IngestError::Invalid(
            "no GJ figure names found in character-specification.pdf".to_owned(),
        ));
    }

    let zfile = File::open(font_zip)?;
    let mut archive = ZipArchive::new(zfile)?;
    let mut map_pdf_bytes: Option<Vec<u8>> = None;
    for i in 0..archive.len() {
        let mut entry = archive.by_index(i)?;
        let name = entry.name()?.into_owned();
        if name == "characters-map.pdf" || name.ends_with("/characters-map.pdf") {
            let mut buf = Vec::new();
            entry.read_to_end(&mut buf)?;
            map_pdf_bytes = Some(buf);
            break;
        }
    }
    let Some(enc_bytes) = map_pdf_bytes else {
        return Err(IngestError::Invalid(
            "characters-map.pdf not found in acgjm-20260818.zip".to_owned(),
        ));
    };

    let enc_text = run_pdftotext_bytes(&enc_bytes)?;
    let encoding = extract_encoding_map(&enc_text)?;

    if repertoire.len() != encoding.len() || !repertoire.keys().all(|k| encoding.contains_key(k)) {
        return Err(IngestError::Invalid(format!(
            "GJ PDF figure name mismatch: repertoire={} encoding={}",
            repertoire.len(),
            encoding.len()
        )));
    }

    let mut entries = Vec::with_capacity(repertoire.len());
    for (name, rep_page) in repertoire {
        let (codepoint, enc_page) = encoding[&name].clone();
        entries.push(GjEntry {
            name,
            codepoint,
            repertoire_page: rep_page,
            encoding_page: enc_page,
        });
    }
    Ok(entries)
}

fn load_from_csv(csv_path: &Path) -> Result<Vec<GjEntry>> {
    let text = fs::read_to_string(csv_path)?;
    let mut entries = Vec::new();
    for line in text.lines() {
        let trimmed = line.trim();
        if trimmed.is_empty() || trimmed.starts_with('#') || trimmed.starts_with("figure_name,") {
            continue;
        }
        let cols: Vec<&str> = trimmed.split(',').collect();
        if cols.len() < 4 {
            continue;
        }
        let name = cols[0].trim();
        let codepoint = cols[1].trim();
        if name.is_empty() || codepoint.is_empty() {
            continue;
        }
        let repertoire_page = cols[2].trim().parse::<usize>().unwrap_or(1);
        let encoding_page = cols[3].trim().parse::<usize>().unwrap_or(1);
        entries.push(GjEntry {
            name: name.to_owned(),
            codepoint: codepoint.to_owned(),
            repertoire_page,
            encoding_page,
        });
    }
    Ok(entries)
}

/// Imports GJ figure names and provisional Plane 16 PUA encodings into the `base` layer.
pub fn import_gj(conn: &Connection, publication_key: &str, originals: &Path) -> Result<usize> {
    let rep_pdf = originals.join("gj-repertoire/character-specification.pdf");
    let font_zip = originals.join("gj-reference-font/acgjm-20260818.zip");
    let csv_path = originals.join("gj-repertoire/gj-codes.csv");

    let (entries, rep_artifact, font_artifact) = if rep_pdf.exists() && font_zip.exists() {
        (
            load_from_pdfs(&rep_pdf, &font_zip)?,
            "character-specification.pdf",
            "acgjm-20260818.zip",
        )
    } else if csv_path.exists() {
        (load_from_csv(&csv_path)?, "gj-codes.csv", "gj-codes.csv")
    } else {
        return Ok(0);
    };

    ensure_namespace(conn, "gj", "gj", true)?;
    conn.execute(
        "INSERT OR IGNORE INTO namespaces (key, scheme, owner_key, collection, version, is_public)
         VALUES (?1, 'private-use', '', 'gj-pua', '2026-08-18', 1)",
        params![GJ_PUA_NS],
    )?;

    let rep_sha = synthetic_sha256("gj-repertoire:2026-03-24:character-specification.pdf");
    let rep_snap = ensure_snapshot(
        conn,
        "gj-repertoire",
        "2026-03-24",
        rep_artifact,
        Some("https://www.digital.go.jp/policies/local_governments/character-specification"),
        &rep_sha,
        "告示・文字図形一覧表（MJ由来の記載にはCC-BY-SA-2.1-JPの注記）",
        true,
    )?;
    let font_sha = synthetic_sha256("gj-reference-font:2026-08-18:acgjm-20260818.zip");
    let font_snap = ensure_snapshot(
        conn,
        "gj-reference-font",
        "2026-08-18公開ZIP",
        font_artifact,
        Some("https://www.digital.go.jp/policies/local_governments/character-specification#mincho-font"),
        &font_sha,
        "SIL OFL 1.1 / 同梱ライセンス",
        true,
    )?;

    for snap_id in [rep_snap, font_snap] {
        conn.execute(
            "INSERT OR IGNORE INTO publication_inputs (publication_key, snapshot_id, parser_version)
             VALUES (?1, ?2, 'gj-v1')",
            params![publication_key, snap_id],
        )?;
    }

    register_attribution(
        conn,
        publication_key,
        LicenseLayer::Base,
        "gj-repertoire",
        "2026-03-24",
        "デジタル庁公開資料",
        "デジタル庁 — 行政事務標準文字の文字図形一覧表（2026-03-24）",
        Some("https://www.digital.go.jp/policies/local_governments/character-specification"),
    )?;
    register_attribution(
        conn,
        publication_key,
        LicenseLayer::Base,
        "gj-reference-font",
        "2026-08-18公開ZIP",
        "SIL OFL 1.1 / 同梱ライセンス",
        "デジタル庁 — 追加文字行政事務標準明朝フォント（characters-map.pdf, 2026-08-18）",
        Some("https://www.digital.go.jp/policies/local_governments/character-specification#mincho-font"),
    )?;

    let mut count = 0usize;
    for entry in entries {
        let gj_id = ensure_identifier(conn, "gj", &entry.name)?;
        let pua_id = ensure_identifier(conn, GJ_PUA_NS, &entry.codepoint)?;

        // listed_glyph claim on gj-repertoire
        let rep_loc = format!("page:{}:{}", entry.repertoire_page, entry.name);
        conn.prepare_cached(
            "INSERT OR IGNORE INTO source_records (snapshot_id, locator, raw_text)
             VALUES (?1, ?2, ?3)",
        )?
        .execute(params![rep_snap, rep_loc, entry.name])?;
        let rep_rec: i64 = conn
            .prepare_cached("SELECT id FROM source_records WHERE snapshot_id = ?1 AND locator = ?2")?
            .query_row(params![rep_snap, rep_loc], |r| r.get(0))?;
        conn.prepare_cached(
            "INSERT OR IGNORE INTO source_claims
             (record_id, parser_version, claim_key, source_predicate, literal_subject, literal_object, kind, subject_id, object_id)
             VALUES (?1, 'gj-v1', 'figure', '文字図形名', ?2, NULL, 'listed_glyph', ?3, NULL)",
        )?
        .execute(params![rep_rec, entry.name, gj_id])?;
        let listed_claim_id: i64 = conn
            .prepare_cached(
                "SELECT id FROM source_claims
                 WHERE record_id = ?1 AND parser_version = 'gj-v1' AND claim_key = 'figure'",
            )?
            .query_row(params![rep_rec], |r| r.get(0))?;
        conn.prepare_cached(
            "INSERT OR IGNORE INTO publication_claims (publication_key, claim_id, status)
             VALUES (?1, ?2, 'included')",
        )?
        .execute(params![publication_key, listed_claim_id])?;

        // provisional_encoding claim on gj-reference-font
        let enc_loc = format!("characters-map.pdf:page:{}:{}", entry.encoding_page, entry.name);
        let enc_raw = format!("{} {}", entry.codepoint, entry.name);
        conn.prepare_cached(
            "INSERT OR IGNORE INTO source_records (snapshot_id, locator, raw_text)
             VALUES (?1, ?2, ?3)",
        )?
        .execute(params![font_snap, enc_loc, enc_raw])?;
        let enc_rec: i64 = conn
            .prepare_cached("SELECT id FROM source_records WHERE snapshot_id = ?1 AND locator = ?2")?
            .query_row(params![font_snap, enc_loc], |r| r.get(0))?;
        conn.prepare_cached(
            "INSERT OR IGNORE INTO source_claims
             (record_id, parser_version, claim_key, source_predicate, literal_subject, literal_object, kind, subject_id, object_id)
             VALUES (?1, 'gj-v1', 'codepoint', '暫定符号', ?2, ?3, 'provisional_encoding', ?4, ?5)",
        )?
        .execute(params![enc_rec, entry.name, entry.codepoint, gj_id, pua_id])?;
        let enc_claim_id: i64 = conn
            .prepare_cached(
                "SELECT id FROM source_claims
                 WHERE record_id = ?1 AND parser_version = 'gj-v1' AND claim_key = 'codepoint'",
            )?
            .query_row(params![enc_rec], |r| r.get(0))?;
        conn.prepare_cached(
            "INSERT OR IGNORE INTO publication_claims (publication_key, claim_id, status)
             VALUES (?1, ?2, 'included')",
        )?
        .execute(params![publication_key, enc_claim_id])?;

        // search_characters row for GJ figure
        conn.prepare_cached(
            "INSERT OR IGNORE INTO search_characters
             (publication_key, identifier_id, codepoint, hex, char_text, plane, charset_mask, jis_level, license_layer)
             VALUES (?1, ?2, NULL, ?3, NULL, NULL, ?4, 99, 'base')",
        )?
        .execute(params![publication_key, gj_id, entry.name, i64::from(BIT_GJ)])?;
        conn.prepare_cached(
            "UPDATE search_characters
             SET charset_mask = charset_mask | ?1
             WHERE publication_key = ?2 AND identifier_id = ?3",
        )?
        .execute(params![i64::from(BIT_GJ), publication_key, gj_id])?;

        // search_admin_codes: gj + gj_pua
        conn.prepare_cached(
            "INSERT OR IGNORE INTO search_admin_codes
             (publication_key, system, value, identifier_id, claim_id, license_layer)
             VALUES (?1, 'gj', ?2, ?3, ?4, 'base')",
        )?
        .execute(params![publication_key, entry.name, gj_id, listed_claim_id])?;
        conn.prepare_cached(
            "INSERT OR IGNORE INTO search_admin_codes
             (publication_key, system, value, identifier_id, claim_id, license_layer)
             VALUES (?1, 'gj_pua', ?2, ?3, ?4, 'base')",
        )?
        .execute(params![publication_key, entry.codepoint, gj_id, enc_claim_id])?;

        count += 1;
    }

    Ok(count)
}
