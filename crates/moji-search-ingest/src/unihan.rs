use std::collections::HashMap;
use std::fs::{self, File};
use std::io::Read;
use std::path::Path;

use moji_search_core::charset::{BIT_JINMEI, BIT_JISX0213};
use moji_search_core::detect::{format_codepoint, format_hex, normalize_kana};
use moji_search_core::license::LicenseLayer;
use rusqlite::{Connection, params};
use zip::ZipArchive;

use crate::{Result, ensure_identifier, ensure_snapshot, register_attribution, synthetic_sha256};

#[derive(Debug, Default)]
pub struct UnihanStats {
    pub characters: usize,
    pub readings: usize,
    pub meanings: usize,
    pub admin_codes: usize,
    pub dict_refs: usize,
    pub variant_edges: usize,
}

fn parse_u_plus(token: &str) -> Option<u32> {
    let hex = token.strip_prefix("U+")?.split('<').next()?;
    let cp = u32::from_str_radix(hex, 16).ok()?;
    char::from_u32(cp)?;
    Some(cp)
}

fn ensure_char_row(
    conn: &Connection,
    publication_key: &str,
    cp: u32,
    cache: &mut HashMap<u32, i64>,
) -> Result<i64> {
    if let Some(&id) = cache.get(&cp) {
        return Ok(id);
    }
    let id_value = format_codepoint(cp);
    let ident_id = ensure_identifier(conn, "unicode", &id_value)?;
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
    cache.insert(cp, ident_id);
    Ok(ident_id)
}

#[allow(clippy::too_many_arguments)]
fn insert_claim_and_edge(
    conn: &Connection,
    publication_key: &str,
    snapshot_id: i64,
    locator: &str,
    raw_line: &str,
    predicate: &str,
    kind: &str,
    from_cp: u32,
    to_cp: u32,
    directed: bool,
    source_key: &str,
    cache: &mut HashMap<u32, i64>,
) -> Result<bool> {
    let from_id = ensure_char_row(conn, publication_key, from_cp, cache)?;
    let to_id = ensure_char_row(conn, publication_key, to_cp, cache)?;
    let from_val = format_codepoint(from_cp);
    let to_val = format_codepoint(to_cp);

    conn.prepare_cached(
        "INSERT OR IGNORE INTO source_records (snapshot_id, locator, raw_text)
         VALUES (?1, ?2, ?3)",
    )?
    .execute(params![snapshot_id, locator, raw_line])?;
    let record_id: i64 = conn
        .prepare_cached("SELECT id FROM source_records WHERE snapshot_id = ?1 AND locator = ?2")?
        .query_row(params![snapshot_id, locator], |r| r.get(0))?;
    let claim_key = format!("{predicate}:{from_val}:{to_val}");
    conn.prepare_cached(
        "INSERT OR IGNORE INTO source_claims
         (record_id, parser_version, claim_key, source_predicate, literal_subject, literal_object, kind, subject_id, object_id)
         VALUES (?1, 'unihan-v1', ?2, ?3, ?4, ?5, ?6, ?7, ?8)",
    )?
    .execute(params![record_id, claim_key, predicate, from_val, to_val, kind, from_id, to_id])?;
    let claim_id: i64 = conn
        .prepare_cached("SELECT id FROM source_claims WHERE record_id = ?1 AND parser_version = 'unihan-v1' AND claim_key = ?2")?
        .query_row(params![record_id, claim_key], |r| r.get(0))?;
    conn.prepare_cached(
        "INSERT OR IGNORE INTO publication_claims (publication_key, claim_id, status)
         VALUES (?1, ?2, 'included')",
    )?
    .execute(params![publication_key, claim_id])?;
    let inserted = conn
        .prepare_cached(
            "INSERT OR IGNORE INTO search_variant_edges
             (publication_key, from_id, to_id, kind, claim_id, directed, source_key, license_layer)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, 'base')",
        )?
        .execute(params![
            publication_key,
            from_id,
            to_id,
            kind,
            claim_id,
            i32::from(directed),
            source_key,
        ])?;
    Ok(inserted > 0)
}

fn read_unihan_file(dir: &Path, filename: &str) -> Result<Option<String>> {
    let extracted = dir.join(filename);
    if extracted.exists() {
        return Ok(Some(fs::read_to_string(extracted)?));
    }
    let zip_path = dir.join("Unihan.zip");
    if zip_path.exists() {
        let file = File::open(zip_path)?;
        let mut archive = ZipArchive::new(file)?;
        if let Ok(mut entry) = archive.by_name(filename) {
            let mut buf = String::new();
            entry.read_to_string(&mut buf)?;
            return Ok(Some(buf));
        }
    }
    Ok(None)
}

pub fn import_unihan(
    conn: &Connection,
    publication_key: &str,
    unihan_dir: &Path,
) -> Result<UnihanStats> {
    let mut stats = UnihanStats::default();
    let mut cache: HashMap<u32, i64> = HashMap::with_capacity(110_000);
    let sha = synthetic_sha256("unicode-unihan:18.0.0:Unihan.zip");
    let snapshot_id = ensure_snapshot(
        conn,
        "unicode-unihan",
        "18.0.0",
        "Unihan.zip",
        Some("https://www.unicode.org/Public/18.0.0/ucd/Unihan.zip"),
        &sha,
        "Unicode-3.0",
        true,
    )?;
    conn.execute(
        "INSERT OR IGNORE INTO publication_inputs (publication_key, snapshot_id, parser_version)
         VALUES (?1, ?2, 'unihan-v1')",
        params![publication_key, snapshot_id],
    )?;
    register_attribution(
        conn,
        publication_key,
        LicenseLayer::Base,
        "unicode-unihan",
        "18.0.0",
        "Unicode-3.0",
        "Unicode, Inc. — Unihan Database (Unicode License V3)",
        Some("https://www.unicode.org/reports/tr38/"),
    )?;

    let mut meaning_id: i64 = conn.query_row(
        "SELECT COALESCE(MAX(id), 0) FROM search_meanings WHERE publication_key = ?1",
        params![publication_key],
        |r| r.get(0),
    )?;

    // 1. Readings & Meanings
    if let Some(text) = read_unihan_file(unihan_dir, "Unihan_Readings.txt")? {
        for line in text.lines() {
            if line.is_empty() || line.starts_with('#') {
                continue;
            }
            let mut parts = line.splitn(3, '\t');
            let (Some(cp_s), Some(field), Some(val)) = (parts.next(), parts.next(), parts.next())
            else {
                continue;
            };
            let Some(cp) = parse_u_plus(cp_s) else {
                continue;
            };
            let ident_id = ensure_char_row(conn, publication_key, cp, &mut cache)?;
            stats.characters += 1;

            if field == "kDefinition" {
                meaning_id += 1;
                conn.prepare_cached(
                    "INSERT OR REPLACE INTO search_meanings
                     (publication_key, id, identifier_id, meaning_text, language, license_layer)
                     VALUES (?1, ?2, ?3, ?4, 'en', 'base')",
                )?
                .execute(params![publication_key, meaning_id, ident_id, val.trim()])?;
                stats.meanings += 1;
                continue;
            }
            if field == "kJapanese" {
                for tok in val.split_ascii_whitespace() {
                    let has_katakana = tok
                        .chars()
                        .any(|c| (0x30A1..=0x30F6).contains(&(c as u32)));
                    let reading_type = if has_katakana { "on" } else { "kun" };
                    let norm = normalize_kana(tok);
                    if norm.is_empty() {
                        continue;
                    }
                    let inserted = conn
                        .prepare_cached(
                            "INSERT OR IGNORE INTO search_readings
                             (publication_key, identifier_id, reading_type, reading_value, normalized_value, language, match_priority, license_layer)
                             VALUES (?1, ?2, ?3, ?4, ?5, 'ja', 5, 'base')",
                        )?
                        .execute(params![publication_key, ident_id, reading_type, tok, norm])?;
                    stats.readings += inserted;
                }
                continue;
            }
            let (reading_type, lang) = match field {
                "kJapaneseOn" => ("on", "ja"),
                "kJapaneseKun" => ("kun", "ja"),
                "kMandarin" => ("pinyin", "zh"),
                "kCantonese" => ("jyutping", "yue"),
                "kKorean" => ("hangul", "ko"),
                "kVietnamese" => ("hanviet", "vi"),
                "kTang" => ("tang", "zh-tang"),
                _ => continue,
            };
            for tok in val.split_ascii_whitespace() {
                let norm = if lang == "ja" {
                    normalize_kana(tok)
                } else {
                    tok.to_lowercase()
                };
                let inserted = conn
                    .prepare_cached(
                        "INSERT OR IGNORE INTO search_readings
                         (publication_key, identifier_id, reading_type, reading_value, normalized_value, language, match_priority, license_layer)
                         VALUES (?1, ?2, ?3, ?4, ?5, ?6, 10, 'base')",
                    )?
                    .execute(params![publication_key, ident_id, reading_type, tok, norm, lang])?;
                stats.readings += inserted;
            }
        }
    }

    // 2. Radical, Stroke count, and Compatibility variants
    if let Some(text) = read_unihan_file(unihan_dir, "Unihan_IRGSources.txt")? {
        for (idx, line) in text.lines().enumerate() {
            if line.is_empty() || line.starts_with('#') {
                continue;
            }
            let mut parts = line.splitn(3, '\t');
            let (Some(cp_s), Some(field), Some(val)) = (parts.next(), parts.next(), parts.next())
            else {
                continue;
            };
            let Some(cp) = parse_u_plus(cp_s) else {
                continue;
            };
            let ident_id = ensure_char_row(conn, publication_key, cp, &mut cache)?;
            match field {
                "kRSUnicode" => {
                    if let Some(first) = val.split_ascii_whitespace().next()
                        && let Some((rad_s, _)) = first.split_once('.')
                        && let Ok(rad) = rad_s.trim_end_matches('\'').parse::<i64>()
                        && (1..=214).contains(&rad)
                    {
                        conn.prepare_cached(
                            "UPDATE search_characters SET radical_id = ?1
                             WHERE publication_key = ?2 AND identifier_id = ?3 AND radical_id IS NULL",
                        )?
                        .execute(params![rad, publication_key, ident_id])?;
                    }
                }
                "kTotalStrokes" => {
                    if let Some(first) = val.split_ascii_whitespace().next()
                        && let Ok(strokes) = first.parse::<i64>()
                        && (1..=64).contains(&strokes)
                    {
                        conn.prepare_cached(
                            "UPDATE search_characters SET stroke_count = ?1
                             WHERE publication_key = ?2 AND identifier_id = ?3 AND stroke_count IS NULL",
                        )?
                        .execute(params![strokes, publication_key, ident_id])?;
                    }
                }
                "kCompatibilityVariant" => {
                    let locator = format!("Unihan_IRGSources.txt:line:{}", idx + 1);
                    for tok in val.split_ascii_whitespace() {
                        if let Some(to_cp) = parse_u_plus(tok)
                            && to_cp != cp
                            && insert_claim_and_edge(
                                conn,
                                publication_key,
                                snapshot_id,
                                &locator,
                                line,
                                field,
                                "compatibility_variant",
                                cp,
                                to_cp,
                                true,
                                "unicode-unihan",
                                &mut cache,
                            )?
                        {
                            stats.variant_edges += 1;
                        }
                    }
                }
                _ => {}
            }
        }
    }

    // 3. Dictionary references, Cangjie, and frequency/grade signals
    for file in ["Unihan_DictionaryIndices.txt", "Unihan_DictionaryLikeData.txt"] {
        if let Some(text) = read_unihan_file(unihan_dir, file)? {
            for line in text.lines() {
                if line.is_empty() || line.starts_with('#') {
                    continue;
                }
                let mut parts = line.splitn(3, '\t');
                let (Some(cp_s), Some(field), Some(val)) =
                    (parts.next(), parts.next(), parts.next())
                else {
                    continue;
                };
                let Some(cp) = parse_u_plus(cp_s) else {
                    continue;
                };
                let ident_id = ensure_char_row(conn, publication_key, cp, &mut cache)?;
                if field == "kCangjie" {
                    let inserted = conn
                        .prepare_cached(
                            "INSERT OR IGNORE INTO search_admin_codes
                             (publication_key, system, value, identifier_id, license_layer)
                             VALUES (?1, 'cangjie', ?2, ?3, 'base')",
                        )?
                        .execute(params![publication_key, val.trim(), ident_id])?;
                    stats.admin_codes += inserted;
                    continue;
                }
                if field == "kFrequency" {
                    if let Ok(freq) = val.trim().parse::<u8>()
                        && (1..=5).contains(&freq)
                    {
                        let bonus = f64::from(6 - freq) * 10.0;
                        conn.prepare_cached(
                            "UPDATE search_characters
                             SET freq_score = freq_score + ?1
                             WHERE publication_key = ?2 AND identifier_id = ?3",
                        )?
                        .execute(params![bonus, publication_key, ident_id])?;
                    }
                    continue;
                }
                if field == "kGradeLevel" {
                    if let Ok(grade) = val.trim().parse::<u8>()
                        && (1..=6).contains(&grade)
                    {
                        let bonus = f64::from(7 - grade) * 2.5;
                        conn.prepare_cached(
                            "UPDATE search_characters
                             SET freq_score = freq_score + ?1
                             WHERE publication_key = ?2 AND identifier_id = ?3",
                        )?
                        .execute(params![bonus, publication_key, ident_id])?;
                    }
                    continue;
                }
                let dict_code = match field {
                    "kMorohashi" => "morohashi",
                    "kKangXi" => "kangxi",
                    "kNelson" => "nelson",
                    "kHanyu" => "hanyu",
                    "kMatthews" => "matthews",
                    "kKarlgren" => "karlgren",
                    "kSBGY" => "sbgy",
                    _ => continue,
                };
                for tok in val.split_ascii_whitespace() {
                    let inserted = conn
                        .prepare_cached(
                            "INSERT OR IGNORE INTO search_dict_refs
                             (publication_key, dict_code, ref_value, identifier_id, license_layer)
                             VALUES (?1, ?2, ?3, ?4, 'base')",
                        )?
                        .execute(params![publication_key, dict_code, tok, ident_id])?;
                    stats.dict_refs += inserted;
                }
            }
        }
    }

    // 4. JIS X 0213 mappings & kJinmeiyoKanji
    if let Some(text) = read_unihan_file(unihan_dir, "Unihan_OtherMappings.txt")? {
        for (idx, line) in text.lines().enumerate() {
            if line.is_empty() || line.starts_with('#') {
                continue;
            }
            let mut parts = line.splitn(3, '\t');
            let (Some(cp_s), Some(field), Some(val)) = (parts.next(), parts.next(), parts.next())
            else {
                continue;
            };
            let Some(cp) = parse_u_plus(cp_s) else {
                continue;
            };
            let ident_id = ensure_char_row(conn, publication_key, cp, &mut cache)?;
            if field == "kJinmeiyoKanji" {
                conn.prepare_cached(
                    "UPDATE search_characters
                     SET charset_mask = charset_mask | ?1
                     WHERE publication_key = ?2 AND identifier_id = ?3",
                )?
                .execute(params![i64::from(BIT_JINMEI), publication_key, ident_id])?;
                let inserted = conn
                    .prepare_cached(
                        "INSERT OR IGNORE INTO search_admin_codes
                         (publication_key, system, value, identifier_id, license_layer)
                         VALUES (?1, 'jinmei', '1', ?2, 'base')",
                    )?
                    .execute(params![publication_key, ident_id])?;
                stats.admin_codes += inserted;
                let locator = format!("Unihan_OtherMappings.txt:line:{}", idx + 1);
                for tok in val.split_ascii_whitespace() {
                    if let Some((_, target_tok)) = tok.split_once(':')
                        && let Some(to_cp) = parse_u_plus(target_tok)
                        && to_cp != cp
                        && insert_claim_and_edge(
                            conn,
                            publication_key,
                            snapshot_id,
                            &locator,
                            line,
                            field,
                            "japanese_new_form",
                            cp,
                            to_cp,
                            true,
                            "unicode-unihan",
                            &mut cache,
                        )?
                    {
                        stats.variant_edges += 1;
                    }
                }
                continue;
            }
            let level = match field {
                "kJIS0213" => {
                    for tok in val.split_ascii_whitespace() {
                        let inserted = conn
                            .prepare_cached(
                                "INSERT OR IGNORE INTO search_admin_codes
                                 (publication_key, system, value, identifier_id, license_layer)
                                 VALUES (?1, 'x0213', ?2, ?3, 'base')",
                            )?
                            .execute(params![publication_key, tok, ident_id])?;
                        stats.admin_codes += inserted;
                    }
                    if val.starts_with('1') { 3 } else { 4 }
                }
                "kJis0" => 1,
                "kJis1" => 2,
                _ => continue,
            };
            conn.prepare_cached(
                "UPDATE search_characters
                 SET charset_mask = charset_mask | ?1,
                     jis_level = MIN(jis_level, ?2)
                 WHERE publication_key = ?3 AND identifier_id = ?4",
            )?
            .execute(params![i64::from(BIT_JISX0213), level, publication_key, ident_id])?;
        }
    }

    // 5. Variants & Hans/Hant
    if let Some(text) = read_unihan_file(unihan_dir, "Unihan_Variants.txt")? {
        for (idx, line) in text.lines().enumerate() {
            if line.is_empty() || line.starts_with('#') {
                continue;
            }
            let mut parts = line.splitn(3, '\t');
            let (Some(cp_s), Some(field), Some(val)) = (parts.next(), parts.next(), parts.next())
            else {
                continue;
            };
            let Some(from_cp) = parse_u_plus(cp_s) else {
                continue;
            };
            let (kind, directed, hans_hant_dir) = match field {
                "kJapaneseNewVariant" => ("japanese_new_form", true, None),
                "kTraditionalVariant" => ("traditional_variant", true, Some("s2t")),
                "kSimplifiedVariant" => ("simplified_variant", true, Some("t2s")),
                "kSemanticVariant" => ("semantic_variant", false, None),
                "kSpecializedSemanticVariant" => ("specialized_semantic_variant", false, None),
                "kZVariant" => ("variant_equivalent", false, None),
                _ => continue,
            };
            let locator = format!("Unihan_Variants.txt:line:{}", idx + 1);
            for tok in val.split_ascii_whitespace() {
                let Some(to_cp) = parse_u_plus(tok) else {
                    continue;
                };
                if insert_claim_and_edge(
                    conn,
                    publication_key,
                    snapshot_id,
                    &locator,
                    line,
                    field,
                    kind,
                    from_cp,
                    to_cp,
                    directed,
                    "unicode-unihan",
                    &mut cache,
                )? {
                    stats.variant_edges += 1;
                }
                if let Some(dir) = hans_hant_dir {
                    let from_id = ensure_char_row(conn, publication_key, from_cp, &mut cache)?;
                    let to_id = ensure_char_row(conn, publication_key, to_cp, &mut cache)?;
                    conn.prepare_cached(
                        "INSERT OR IGNORE INTO search_hans_hant
                         (publication_key, from_id, to_id, direction, license_layer)
                         VALUES (?1, ?2, ?3, ?4, 'base')",
                    )?
                    .execute(params![publication_key, from_id, to_id, dir])?;
                }
            }
        }
    }

    Ok(stats)
}
