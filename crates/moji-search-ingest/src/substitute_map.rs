//! Parser for Digital Agency `JIS X 0213への代替マップ 1.0版` (令和6年3月29日付け事務連絡).
//!
//! Strict license separation:
//! - `substitute_jisx0213_gj_1.0.txt` (GJ -> JIS X 0213, Digital Agency original definition,
//!   Copyright Act Art. 13(2)) -> **`base` layer**.
//!   Populates `search_variant_edges` (`gj_substitution` / `gj_approximation`),
//!   `search_shrinkmaps` (`scheme = 'gj'`), and `search_hentaigana` + `search_hentaigana_onka`
//!   for hiragana targets (`U+3040..=U+309F`, 113 official GJ hentaigana entries).
//! - `substitute_jisx0213_mj_1.0.txt` (MJ -> JIS X 0213, includes 97.7% adopted from IPA
//!   `MJSU.1.2.0.json`, CC BY-SA 2.1 JP) -> **`mj-cc-by-sa` layer ONLY**.
//!   Populates `search_variant_edges` (`mj_substitution` / `mj_approximation`).

use std::fs;
use std::path::Path;

use moji_search_core::detect::{format_codepoint, format_hex};
use moji_search_core::license::LicenseLayer;
use rusqlite::{Connection, params};

use crate::{
    Result, ensure_identifier, ensure_namespace, ensure_snapshot, register_attribution,
    synthetic_sha256,
};

#[derive(Debug, Default, Clone)]
pub struct GjSubStats {
    pub shrinkmaps: usize,
    pub edges: usize,
    pub hentaigana: usize,
}

fn parse_u_plus_cp(raw: &str) -> Option<u32> {
    let trimmed = raw.trim();
    let hex = trimmed
        .strip_prefix("U+")
        .or_else(|| trimmed.strip_prefix("u+"))?;
    let cp = u32::from_str_radix(hex, 16).ok()?;
    char::from_u32(cp)?;
    Some(cp)
}

fn parse_mj_source_value(raw: &str) -> Option<String> {
    let trimmed = raw.trim();
    if let Some(inner) = trimmed.strip_prefix('<').and_then(|s| s.strip_suffix('>')) {
        let mut parts = Vec::new();
        for tok in inner.split(',') {
            let cp = parse_u_plus_cp(tok)?;
            parts.push(format_codepoint(cp));
        }
        if parts.is_empty() {
            return None;
        }
        Some(parts.join(" "))
    } else {
        let cp = parse_u_plus_cp(trimmed)?;
        Some(format_codepoint(cp))
    }
}

fn ensure_base_unicode_char(conn: &Connection, publication_key: &str, cp: u32) -> Result<i64> {
    let ident_id = ensure_identifier(conn, "unicode", &format_codepoint(cp))?;
    let ch_text = char::from_u32(cp).map(|c| c.to_string());
    conn.prepare_cached(
        "INSERT OR IGNORE INTO search_characters
         (publication_key, identifier_id, codepoint, hex, char_text, plane, license_layer)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6, 'base')",
    )?
    .execute(params![
        publication_key,
        ident_id,
        i64::from(cp),
        format_hex(cp),
        ch_text,
        i64::from(cp >> 16),
    ])?;
    Ok(ident_id)
}

/// Imports `gj-substitute-map/substitute_jisx0213_gj_1.0.txt` into the `base` layer.
pub fn import_gj_substitute_map(
    conn: &Connection,
    publication_key: &str,
    originals: &Path,
) -> Result<GjSubStats> {
    let path = originals.join("gj-substitute-map/substitute_jisx0213_gj_1.0.txt");
    if !path.exists() {
        return Ok(GjSubStats::default());
    }

    ensure_namespace(conn, "gj", "gj", true)?;
    let sha = synthetic_sha256("gj-substitute-map:1.0:substitute_jisx0213_gj_1.0.txt");
    let snapshot_id = ensure_snapshot(
        conn,
        "gj-substitute-map",
        "1.0",
        "substitute_jisx0213_gj_1.0.txt",
        Some("https://www.digital.go.jp/policies/local_governments/character-specification"),
        &sha,
        "著作権法13条2号（デジタル庁事務連絡・独自定義）",
        true,
    )?;
    conn.execute(
        "INSERT OR IGNORE INTO publication_inputs (publication_key, snapshot_id, parser_version)
         VALUES (?1, ?2, 'gj-sub-v1')",
        params![publication_key, snapshot_id],
    )?;
    register_attribution(
        conn,
        publication_key,
        LicenseLayer::Base,
        "gj-substitute-map",
        "1.0",
        "著作権法13条2号",
        "デジタル庁 — JIS X 0213への代替マップ 1.0版（GJ表・令和6年3月29日付け事務連絡）",
        Some("https://www.digital.go.jp/policies/local_governments/character-specification"),
    )?;

    let text = fs::read_to_string(&path)?;
    let mut stats = GjSubStats::default();

    for (idx, line) in text.lines().enumerate() {
        let trimmed = line.trim_end_matches('\r');
        if trimmed.is_empty() || trimmed.starts_with("代替元") || trimmed.starts_with('\u{feff}') {
            continue;
        }
        let mut cols = trimmed.split('\t');
        let (Some(gj_raw), Some(dst_raw), Some(cat_raw)) = (cols.next(), cols.next(), cols.next())
        else {
            continue;
        };
        let gj_name = gj_raw.trim();
        let cat = cat_raw.trim();
        if gj_name.is_empty() || cat == "3" {
            continue;
        }
        let (kind, predicate, remark) = match cat {
            "1" => (
                "gj_substitution",
                "代替変換区分1（異体字変換）",
                "代替変換区分1（異体字変換）",
            ),
            "2" => (
                "gj_approximation",
                "代替変換区分2（非異体字変換）",
                "代替変換区分2（非異体字変換）",
            ),
            _ => continue,
        };
        let Some(dst_cp) = parse_u_plus_cp(dst_raw) else {
            continue;
        };

        let gj_id = ensure_identifier(conn, "gj", gj_name)?;
        let dst_id = ensure_base_unicode_char(conn, publication_key, dst_cp)?;
        let dst_val = format_codepoint(dst_cp);
        let locator = format!("substitute_jisx0213_gj_1.0.txt:line:{}", idx + 1);

        conn.prepare_cached(
            "INSERT OR IGNORE INTO source_records (snapshot_id, locator, raw_text)
             VALUES (?1, ?2, ?3)",
        )?
        .execute(params![snapshot_id, locator, trimmed])?;
        let record_id: i64 = conn
            .prepare_cached(
                "SELECT id FROM source_records WHERE snapshot_id = ?1 AND locator = ?2",
            )?
            .query_row(params![snapshot_id, locator], |r| r.get(0))?;
        let claim_key = format!("{gj_name}:{dst_val}");
        conn.prepare_cached(
            "INSERT OR IGNORE INTO source_claims
             (record_id, parser_version, claim_key, source_predicate, literal_subject, literal_object, kind, subject_id, object_id)
             VALUES (?1, 'gj-sub-v1', ?2, ?3, ?4, ?5, ?6, ?7, ?8)",
        )?
        .execute(params![
            record_id, claim_key, predicate, gj_name, dst_val, kind, gj_id, dst_id
        ])?;
        let claim_id: i64 = conn
            .prepare_cached(
                "SELECT id FROM source_claims
                 WHERE record_id = ?1 AND parser_version = 'gj-sub-v1' AND claim_key = ?2",
            )?
            .query_row(params![record_id, claim_key], |r| r.get(0))?;
        conn.prepare_cached(
            "INSERT OR IGNORE INTO publication_claims (publication_key, claim_id, status)
             VALUES (?1, ?2, 'included')",
        )?
        .execute(params![publication_key, claim_id])?;

        stats.edges += conn
            .prepare_cached(
                "INSERT OR IGNORE INTO search_variant_edges
                 (publication_key, from_id, to_id, kind, claim_id, directed, source_key, license_layer)
                 VALUES (?1, ?2, ?3, ?4, ?5, 1, 'gj-substitute-map', 'base')",
            )?
            .execute(params![publication_key, gj_id, dst_id, kind, claim_id])?;

        stats.shrinkmaps += conn
            .prepare_cached(
                "INSERT OR REPLACE INTO search_shrinkmaps
                 (publication_key, figure_code, scheme, jisx0213_kuten, ucs_codepoint, remark, claim_id, license_layer)
                 VALUES (?1, ?2, 'gj', '', ?3, ?4, ?5, 'base')",
            )?
            .execute(params![
                publication_key,
                gj_name,
                i64::from(dst_cp),
                remark,
                claim_id,
            ])?;

        // Hiragana substitution targets identify official GJ hentaigana entries.
        if (0x3040..=0x309F).contains(&dst_cp)
            && let Some(ch) = char::from_u32(dst_cp)
        {
            let sound_value = ch.to_string();
            let unicode_name = format!("GJ HENTAIGANA {gj_name}");
            let inserted = conn
                .prepare_cached(
                    "INSERT OR IGNORE INTO search_hentaigana
                     (publication_key, mj_code, identifier_id, sound_value, source_kanji_id, unicode_name, koseki_code, gakujutsu_code, ninjal_url, claim_id, license_layer)
                     VALUES (?1, ?2, ?3, ?4, NULL, ?5, NULL, NULL, NULL, ?6, 'base')",
                )?
                .execute(params![
                    publication_key,
                    gj_name,
                    gj_id,
                    sound_value,
                    unicode_name,
                    claim_id,
                ])?;
            conn.prepare_cached(
                "INSERT OR IGNORE INTO search_hentaigana_onka
                 (publication_key, mj_code, sound_value)
                 VALUES (?1, ?2, ?3)",
            )?
            .execute(params![publication_key, gj_name, sound_value])?;
            stats.hentaigana += inserted;
        }
    }

    Ok(stats)
}

/// Imports `gj-substitute-map/substitute_jisx0213_mj_1.0.txt` strictly under
/// `license_layer = 'mj-cc-by-sa'` (97.7% of category-1 rows originate from IPA MJSU).
pub fn import_mj_substitute_map(
    conn: &Connection,
    publication_key: &str,
    originals: &Path,
) -> Result<usize> {
    let path = originals.join("gj-substitute-map/substitute_jisx0213_mj_1.0.txt");
    if !path.exists() {
        return Ok(0);
    }

    let sha = synthetic_sha256("gj-substitute-map-mj:1.0:substitute_jisx0213_mj_1.0.txt");
    let snapshot_id = ensure_snapshot(
        conn,
        "gj-substitute-map-mj",
        "1.0",
        "substitute_jisx0213_mj_1.0.txt",
        Some("https://www.digital.go.jp/policies/local_governments/character-specification"),
        &sha,
        "CC-BY-SA-2.1-JP（IPA MJSU 採用分を含むデジタル庁代替マップ MJ表）",
        true,
    )?;
    conn.execute(
        "INSERT OR IGNORE INTO publication_inputs (publication_key, snapshot_id, parser_version)
         VALUES (?1, ?2, 'mj-sub-v1')",
        params![publication_key, snapshot_id],
    )?;
    register_attribution(
        conn,
        publication_key,
        LicenseLayer::MjCcBySa,
        "gj-substitute-map-mj",
        "1.0",
        "CC-BY-SA-2.1-JP",
        "デジタル庁 / IPA — JIS X 0213への代替マップ 1.0版（MJ表・MJSU採用分は CC BY-SA 2.1 JP）",
        Some("https://www.digital.go.jp/policies/local_governments/character-specification"),
    )?;

    let text = fs::read_to_string(&path)?;
    let mut edges = 0usize;

    for (idx, line) in text.lines().enumerate() {
        let trimmed = line.trim_end_matches('\r');
        if trimmed.is_empty() || trimmed.starts_with("代替元") || trimmed.starts_with('\u{feff}') {
            continue;
        }
        let mut cols = trimmed.split('\t');
        let (Some(src_raw), Some(dst_raw), Some(cat_raw)) = (cols.next(), cols.next(), cols.next())
        else {
            continue;
        };
        let cat = cat_raw.trim();
        let (kind, predicate) = match cat {
            "1" => ("mj_substitution", "代替変換区分1（異体字変換）"),
            "2" => ("mj_approximation", "代替変換区分2（非異体字変換）"),
            _ => continue,
        };
        let Some(src_val) = parse_mj_source_value(src_raw) else {
            continue;
        };
        let Some(dst_cp) = parse_u_plus_cp(dst_raw) else {
            continue;
        };
        let dst_val = format_codepoint(dst_cp);
        if src_val == dst_val {
            continue;
        }

        let from_id = ensure_identifier(conn, "unicode", &src_val)?;
        let dst_id = ensure_identifier(conn, "unicode", &dst_val)?;
        let locator = format!("substitute_jisx0213_mj_1.0.txt:line:{}", idx + 1);

        conn.prepare_cached(
            "INSERT OR IGNORE INTO source_records (snapshot_id, locator, raw_text)
             VALUES (?1, ?2, ?3)",
        )?
        .execute(params![snapshot_id, locator, trimmed])?;
        let record_id: i64 = conn
            .prepare_cached(
                "SELECT id FROM source_records WHERE snapshot_id = ?1 AND locator = ?2",
            )?
            .query_row(params![snapshot_id, locator], |r| r.get(0))?;
        let claim_key = format!("{src_val}:{dst_val}");
        conn.prepare_cached(
            "INSERT OR IGNORE INTO source_claims
             (record_id, parser_version, claim_key, source_predicate, literal_subject, literal_object, kind, subject_id, object_id)
             VALUES (?1, 'mj-sub-v1', ?2, ?3, ?4, ?5, ?6, ?7, ?8)",
        )?
        .execute(params![
            record_id,
            claim_key,
            predicate,
            src_raw.trim(),
            dst_val,
            kind,
            from_id,
            dst_id
        ])?;
        let claim_id: i64 = conn
            .prepare_cached(
                "SELECT id FROM source_claims
                 WHERE record_id = ?1 AND parser_version = 'mj-sub-v1' AND claim_key = ?2",
            )?
            .query_row(params![record_id, claim_key], |r| r.get(0))?;
        conn.prepare_cached(
            "INSERT OR IGNORE INTO publication_claims (publication_key, claim_id, status)
             VALUES (?1, ?2, 'included')",
        )?
        .execute(params![publication_key, claim_id])?;

        edges += conn
            .prepare_cached(
                "INSERT OR IGNORE INTO search_variant_edges
                 (publication_key, from_id, to_id, kind, claim_id, directed, source_key, license_layer)
                 VALUES (?1, ?2, ?3, ?4, ?5, 1, 'gj-substitute-map-mj', 'mj-cc-by-sa')",
            )?
            .execute(params![publication_key, from_id, dst_id, kind, claim_id])?;
    }

    Ok(edges)
}
