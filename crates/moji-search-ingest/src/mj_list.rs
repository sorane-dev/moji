//! Parser for IPA `MJ文字情報一覧表` (`mji.00602.xlsx`, CC BY-SA 2.1 JP).
//!
//! Strictly gated behind `opts.include_mj_cc_by_sa` (`--layer all`). All rows
//! inserted here carry `license_layer = 'mj-cc-by-sa'`. Existing `base` rows in
//! `search_characters` retain `license_layer = 'base'` because we insert new
//! character rows with `INSERT OR IGNORE` and only OR `charset_mask` bits /
//! fill `NULL` `radical_id` / `stroke_count` columns.

use std::collections::HashMap;
use std::path::Path;

use moji_search_core::charset::{BIT_JINMEI, BIT_JISX0213, BIT_JOYO, BIT_MJ};
use moji_search_core::detect::{format_codepoint, format_hex, format_ivs, normalize_kana};
use moji_search_core::license::LicenseLayer;
use rusqlite::{Connection, params};

use crate::xlsx::for_each_xlsx_row;
use crate::{Result, ensure_identifier, ensure_snapshot, register_attribution, synthetic_sha256};

#[derive(Debug, Default, Clone)]
pub struct MjListStats {
    pub mj_entries: usize,
    pub admin_codes: usize,
    pub ivs_admin_codes: usize,
    pub readings: usize,
    pub dict_refs: usize,
}

#[derive(Default)]
struct ColumnMap {
    mj_code: Option<usize>,
    ucs: Option<usize>,
    impl_ucs: Option<usize>,
    ivs: Option<usize>,
    koseki: Option<usize>,
    juki: Option<usize>,
    nyukan_seiji: Option<usize>,
    nyukan_gaiji: Option<usize>,
    kanji_shisaku: Option<usize>,
    x0213: Option<usize>,
    x0212: Option<usize>,
    toki: Option<usize>,
    radical1: Option<usize>,
    total_strokes: Option<usize>,
    readings: Option<usize>,
    daikanwa: Option<usize>,
    nihongo_kanji_jiten: Option<usize>,
    shindaijiten: Option<usize>,
    daijigen: Option<usize>,
    daikangorin: Option<usize>,
}

impl ColumnMap {
    fn from_header(cells: &[String]) -> Self {
        let mut map = Self::default();
        for (idx, raw) in cells.iter().enumerate() {
            let h = raw.trim();
            match h {
                "MJ文字図形名" => map.mj_code = Some(idx),
                "対応するUCS" => map.ucs = Some(idx),
                "実装したUCS" => map.impl_ucs = Some(idx),
                "実装したMoji_JohoコレクションIVS" => map.ivs = Some(idx),
                "戸籍統一文字番号" => map.koseki = Some(idx),
                "住基ネット統一文字コード" => map.juki = Some(idx),
                "入管正字コード" => map.nyukan_seiji = Some(idx),
                "入管外字コード" => map.nyukan_gaiji = Some(idx),
                "漢字施策" => map.kanji_shisaku = Some(idx),
                "X0213" => map.x0213 = Some(idx),
                "X0212" => map.x0212 = Some(idx),
                "登記統一文字番号(参考)" | "登記統一文字番号" => map.toki = Some(idx),
                "部首1(参考)" | "部首1" => map.radical1 = Some(idx),
                "総画数(参考)" | "総画数" => map.total_strokes = Some(idx),
                "読み(参考)" | "読み" => map.readings = Some(idx),
                "大漢和" => map.daikanwa = Some(idx),
                "日本語漢字辞典" => map.nihongo_kanji_jiten = Some(idx),
                "新大字典" => map.shindaijiten = Some(idx),
                "大字源" => map.daijigen = Some(idx),
                "大漢語林" => map.daikangorin = Some(idx),
                _ => {}
            }
        }
        map
    }
}

fn cell(row: &[String], col: Option<usize>) -> Option<&str> {
    col.and_then(|i| row.get(i))
        .map(|s| s.trim())
        .filter(|s| !s.is_empty())
}

fn parse_ucs_codepoint(raw: &str) -> Option<u32> {
    let hex = raw
        .strip_prefix("U+")
        .or_else(|| raw.strip_prefix("u+"))
        .or_else(|| raw.strip_prefix("0x"))
        .unwrap_or(raw);
    let cp = u32::from_str_radix(hex, 16).ok()?;
    char::from_u32(cp)?;
    Some(cp)
}

fn parse_mj_ivs(raw: &str) -> Option<(u32, u32)> {
    let (base_s, vs_s) = raw.split_once('_')?;
    let base_cp = parse_ucs_codepoint(base_s.trim())?;
    let vs_cp = parse_ucs_codepoint(vs_s.trim())?;
    Some((base_cp, vs_cp))
}

fn is_katakana(c: char) -> bool {
    ('\u{30A1}'..='\u{30F6}').contains(&c)
}

fn split_readings(raw: &str) -> Vec<&str> {
    raw.split(['・', ',', '、', '/', ';', '；', ' ', '\t', '\u{3000}'])
        .map(|tok| tok.trim_matches(|c: char| matches!(c, '(' | ')' | '（' | '）' | ' ' | '\t')))
        .filter(|tok| !tok.is_empty())
        .collect()
}

/// Imports `mj-list/mji.00602.xlsx` under `license_layer = 'mj-cc-by-sa'`.
pub fn import_mj_list(
    conn: &Connection,
    publication_key: &str,
    originals: &Path,
) -> Result<MjListStats> {
    let xlsx_path = originals.join("mj-list/mji.00602.xlsx");
    if !xlsx_path.exists() {
        return Ok(MjListStats::default());
    }

    let sha = synthetic_sha256("mj-list:006.02:mji.00602.xlsx");
    ensure_snapshot(
        conn,
        "mj-list",
        "006.02",
        "mji.00602.xlsx",
        Some("https://moji.or.jp/mojikiban/mjlist/"),
        &sha,
        "CC-BY-SA-2.1-JP",
        true,
    )?;
    register_attribution(
        conn,
        publication_key,
        LicenseLayer::MjCcBySa,
        "mj-list",
        "006.02",
        "CC-BY-SA-2.1-JP",
        "IPA / 文字情報技術促進協議会 — MJ文字情報一覧表（CC BY-SA 2.1 JP）",
        Some("https://moji.or.jp/mojikiban/mjlist/"),
    )?;

    let mut stats = MjListStats::default();
    let mut cols: Option<ColumnMap> = None;
    let mut cp_id_cache: HashMap<u32, i64> = HashMap::with_capacity(32_000);

    for_each_xlsx_row(&xlsx_path, |row_num, row| {
        if row_num == 1 || cols.is_none() {
            if row.iter().any(|c| c.trim() == "MJ文字図形名") {
                cols = Some(ColumnMap::from_header(row));
            }
            return Ok(());
        }
        let Some(map) = cols.as_ref() else {
            return Ok(());
        };
        let Some(mj_code) = cell(row, map.mj_code) else {
            return Ok(());
        };
        if !mj_code.starts_with("MJ") {
            return Ok(());
        }

        let ucs_cp = cell(row, map.ucs)
            .or_else(|| cell(row, map.impl_ucs))
            .and_then(parse_ucs_codepoint);

        let radical_id = cell(row, map.radical1)
            .and_then(|s| s.parse::<i64>().ok())
            .filter(|r| (1..=214).contains(r));
        let stroke_count = cell(row, map.total_strokes)
            .and_then(|s| s.parse::<i64>().ok())
            .filter(|s| (1..=64).contains(s));
        let shisaku = cell(row, map.kanji_shisaku);
        let x0213 = cell(row, map.x0213);

        let mut mask = BIT_MJ;
        if shisaku == Some("常用漢字") {
            mask |= BIT_JOYO;
        } else if shisaku == Some("人名用漢字") {
            mask |= BIT_JINMEI;
        }
        if x0213.is_some() {
            mask |= BIT_JISX0213;
        }

        let mj_ident_id = ensure_identifier(conn, "mj", mj_code)?;
        let target_id = if let Some(cp) = ucs_cp {
            let ident_id = if let Some(&cached) = cp_id_cache.get(&cp) {
                cached
            } else {
                let id = ensure_identifier(conn, "unicode", &format_codepoint(cp))?;
                cp_id_cache.insert(cp, id);
                id
            };
            let ch_text = char::from_u32(cp).map(|c| c.to_string());
            conn.prepare_cached(
                "INSERT OR IGNORE INTO search_characters
                 (publication_key, identifier_id, codepoint, hex, char_text, plane, radical_id, stroke_count, charset_mask, jis_level, license_layer)
                 VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, 99, 'mj-cc-by-sa')",
            )?
            .execute(params![
                publication_key,
                ident_id,
                i64::from(cp),
                format_hex(cp),
                ch_text,
                i64::from(cp >> 16),
                radical_id,
                stroke_count,
                i64::from(mask),
            ])?;
            conn.prepare_cached(
                "UPDATE search_characters
                 SET charset_mask = charset_mask | ?1,
                     radical_id = COALESCE(radical_id, ?2),
                     stroke_count = COALESCE(stroke_count, ?3)
                 WHERE publication_key = ?4 AND identifier_id = ?5",
            )?
            .execute(params![
                i64::from(mask),
                radical_id,
                stroke_count,
                publication_key,
                ident_id,
            ])?;
            ident_id
        } else {
            conn.prepare_cached(
                "INSERT OR IGNORE INTO search_characters
                 (publication_key, identifier_id, codepoint, hex, char_text, plane, radical_id, stroke_count, charset_mask, jis_level, license_layer)
                 VALUES (?1, ?2, NULL, ?3, NULL, NULL, ?4, ?5, ?6, 99, 'mj-cc-by-sa')",
            )?
            .execute(params![
                publication_key,
                mj_ident_id,
                mj_code,
                radical_id,
                stroke_count,
                i64::from(mask),
            ])?;
            mj_ident_id
        };

        stats.mj_entries += 1;

        let mut insert_admin = conn.prepare_cached(
            "INSERT OR IGNORE INTO search_admin_codes
             (publication_key, system, value, identifier_id, license_layer)
             VALUES (?1, ?2, ?3, ?4, 'mj-cc-by-sa')",
        )?;
        stats.admin_codes += insert_admin.execute(params![publication_key, "mj", mj_code, target_id])?;

        let koseki = cell(row, map.koseki);
        let juki = cell(row, map.juki);
        let nyukan_seiji = cell(row, map.nyukan_seiji);
        let nyukan_gaiji = cell(row, map.nyukan_gaiji);
        let x0212 = cell(row, map.x0212);
        let toki = cell(row, map.toki);

        for (sys, val) in [
            ("koseki", koseki),
            ("juki", juki),
            ("nyukan_seiji", nyukan_seiji),
            ("nyukan_gaiji", nyukan_gaiji),
            ("x0213", x0213),
            ("jisx0212", x0212),
            ("toki", toki),
        ] {
            if let Some(v) = val {
                stats.admin_codes += insert_admin.execute(params![publication_key, sys, v, target_id])?;
            }
        }
        if shisaku == Some("常用漢字") {
            stats.admin_codes += insert_admin.execute(params![publication_key, "joyo", "1", target_id])?;
        } else if shisaku == Some("人名用漢字") {
            stats.admin_codes += insert_admin.execute(params![publication_key, "jinmei", "1", target_id])?;
        }

        if let Some(readings_raw) = cell(row, map.readings) {
            let mut insert_reading = conn.prepare_cached(
                "INSERT OR IGNORE INTO search_readings
                 (publication_key, identifier_id, reading_type, reading_value, normalized_value, language, match_priority, license_layer)
                 VALUES (?1, ?2, ?3, ?4, ?5, 'ja', 20, 'mj-cc-by-sa')",
            )?;
            for tok in split_readings(readings_raw) {
                let norm = normalize_kana(tok);
                if norm.is_empty() {
                    continue;
                }
                let reading_type = if tok.chars().any(is_katakana) {
                    "on"
                } else {
                    "kun"
                };
                stats.readings += insert_reading.execute(params![
                    publication_key,
                    target_id,
                    reading_type,
                    tok,
                    norm,
                ])?;
            }
        }

        let mut insert_dict = conn.prepare_cached(
            "INSERT OR IGNORE INTO search_dict_refs
             (publication_key, dict_code, ref_value, identifier_id, license_layer)
             VALUES (?1, ?2, ?3, ?4, 'mj-cc-by-sa')",
        )?;
        for (dict_code, col_idx) in [
            ("morohashi", map.daikanwa),
            ("nihongo_kanji_jiten", map.nihongo_kanji_jiten),
            ("shindaijiten", map.shindaijiten),
            ("daijigen", map.daijigen),
            ("daikangorin", map.daikangorin),
        ] {
            if let Some(val) = cell(row, col_idx) {
                stats.dict_refs += insert_dict.execute(params![publication_key, dict_code, val, target_id])?;
            }
        }

        if let Some((base_cp, vs_cp)) = cell(row, map.ivs).and_then(parse_mj_ivs) {
            let ivs_id = ensure_identifier(conn, "unicode", &format_ivs(base_cp, vs_cp))?;
            let mut insert_ivs_admin = conn.prepare_cached(
                "INSERT OR IGNORE INTO search_ivs_admin_codes
                 (publication_key, ivs_identifier_id, system, value, license_layer)
                 VALUES (?1, ?2, ?3, ?4, 'mj-cc-by-sa')",
            )?;
            stats.ivs_admin_codes += insert_ivs_admin.execute(params![publication_key, ivs_id, "mj", mj_code])?;
            for (sys, val) in [
                ("x0213", x0213),
                ("jisx0212", x0212),
                ("juki", juki),
                ("koseki", koseki),
            ] {
                if let Some(v) = val {
                    stats.ivs_admin_codes += insert_ivs_admin.execute(params![publication_key, ivs_id, sys, v])?;
                }
            }
        }

        Ok(())
    })?;

    Ok(stats)
}
