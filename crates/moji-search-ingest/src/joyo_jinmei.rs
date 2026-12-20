//! Parsers for official Japanese character lists in the `base` (SA-free) layer:
//! - `joyo`: 常用漢字表 (`joyokanjihyo_20101130.pdf` via Poppler `pdftotext`, or `joyokanjihyo.txt`)
//! - `jinmei`: 戸籍法施行規則 第六十条関係別表 (`family-register-rules.json`, or `jinmei.txt`)
//!
//! Note on `jinmei` (2026-06-26施行版 e-Gov API v2 JSON):
//! In `322M40000010094_20260626_508M60000010043`, the 人名用漢字 table is `別表第三`
//! (`（第六十条、第六十八条の四関係）`) and embeds the character grid purely as
//! JPEG `<Fig>` references (`./pict/2JH00000270415.jpg`, ...). This parser inspects
//! any `AppdxTable` whose `RelatedArticleNum` mentions `第六十条`: if text CJK
//! ideographs exist, it imports them under `license_layer = 'base'`; if only
//! `<Fig>` image references are present, it records the snapshot and returns `Ok(0)`.

use std::collections::BTreeSet;
use std::fs;
use std::path::Path;
use std::process::Command;

use moji_search_core::charset::{BIT_JINMEI, BIT_JOYO};
use moji_search_core::detect::{format_codepoint, format_hex};
use moji_search_core::license::LicenseLayer;
use rusqlite::{Connection, params};
use serde_json::Value;

use crate::{
    IngestError, Result, ensure_identifier, ensure_snapshot, register_attribution, synthetic_sha256,
};

fn is_cjk_ideograph(c: char) -> bool {
    let cp = c as u32;
    (0x3400..=0x4DBF).contains(&cp)
        || (0x4E00..=0x9FFF).contains(&cp)
        || (0xF900..=0xFAFF).contains(&cp)
        || (0x20000..=0x2EBEF).contains(&cp)
        || (0x2F800..=0x2FA1F).contains(&cp)
        || (0x30000..=0x323AF).contains(&cp)
}

fn is_kana_or_open_paren(c: char) -> bool {
    matches!(c, '\u{3041}'..='\u{3096}' | '\u{30A1}'..='\u{30FA}' | '（')
}

fn ensure_base_char(conn: &Connection, publication_key: &str, cp: u32) -> Result<i64> {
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

/// Parses a single `pdftotext -layout` line from 常用漢字表 本表.
///
/// Handles all 3 official line shapes:
/// 1. Standard: `<headword> [（<old>）] <spaces> <reading>`
/// 2. Empty paren / bracketed 許容字体: `<headword>（   ）<reading>` or `<headword>［<alt>］ <reading>`
/// 3. Space-separated old form: `<headword>   <old>   <reading>` (e.g. `弁   辨   ベン`)
fn parse_joyo_line(line: &str, require_indent: bool) -> Option<(char, Option<char>)> {
    let lead_chars = line.chars().take_while(|c| *c == ' ' || *c == '\t').count();
    if require_indent && !(10..=20).contains(&lead_chars) {
        return None;
    }
    let trimmed = &line[line
        .char_indices()
        .nth(lead_chars)
        .map_or(line.len(), |(idx, _)| idx)..];
    let mut chars = trimmed.chars();
    let head = chars.next()?;
    if !is_cjk_ideograph(head) {
        return None;
    }

    let mut rest = chars.as_str();
    let mut old_form: Option<char> = None;

    if let Some(after_open) = rest.strip_prefix('（') {
        let close_idx = after_open.find('）')?;
        let inside = after_open[..close_idx].trim();
        if !inside.is_empty() {
            let mut ic = inside.chars();
            let first = ic.next()?;
            if !is_cjk_ideograph(first) || ic.next().is_some() {
                return None;
            }
            old_form = Some(first);
        }
        rest = &after_open[close_idx + '）'.len_utf8()..];
        let rest_trimmed = rest.trim_start_matches([' ', '\t']);
        let next_ch = rest_trimmed.chars().next()?;
        if !is_kana_or_open_paren(next_ch) {
            return None;
        }
        return Some((head, old_form));
    }

    if let Some(after_open) = rest.strip_prefix('［') {
        let close_idx = after_open.find('］')?;
        let inside = after_open[..close_idx].trim();
        let mut ic = inside.chars();
        let first = ic.next()?;
        if !is_cjk_ideograph(first) || ic.next().is_some() {
            return None;
        }
        if first != head {
            old_form = Some(first);
        }
        rest = &after_open[close_idx + '］'.len_utf8()..];
        let rest_trimmed = rest.trim_start_matches([' ', '\t']);
        let next_ch = rest_trimmed.chars().next()?;
        if !is_kana_or_open_paren(next_ch) {
            return None;
        }
        return Some((head, old_form));
    }

    // Must have at least one space/tab after headword.
    let after_ws = rest.strip_prefix([' ', '\t'])?;
    let after_ws = after_ws.trim_start_matches([' ', '\t']);
    let mut rchars = after_ws.chars();
    let next_ch = rchars.next()?;
    if is_kana_or_open_paren(next_ch) {
        return Some((head, None));
    }
    // Space-separated old form: `弁   辨            ベン`
    if is_cjk_ideograph(next_ch) {
        let tail = rchars.as_str();
        if let Some(tail_ws) = tail.strip_prefix([' ', '\t']) {
            let tail_trimmed = tail_ws.trim_start_matches([' ', '\t']);
            if let Some(reading_ch) = tail_trimmed.chars().next()
                && is_kana_or_open_paren(reading_ch)
            {
                let old = (next_ch != head).then_some(next_ch);
                return Some((head, old));
            }
        }
    }

    None
}

fn is_joyo_hontai_start(page_text: &str) -> bool {
    page_text.lines().take(5).any(|l| {
        let compact: String = l.chars().filter(|c| !c.is_whitespace()).collect();
        compact == "本表"
    })
}

fn is_joyo_fuhyo_start(page_text: &str) -> bool {
    page_text.lines().take(5).any(|l| {
        let compact: String = l.chars().filter(|c| !c.is_whitespace()).collect();
        compact == "付表"
    })
}

fn run_pdftotext_layout(pdf_path: &Path) -> Result<String> {
    let output = Command::new("pdftotext")
        .arg("-enc")
        .arg("UTF-8")
        .arg("-layout")
        .arg(pdf_path)
        .arg("-")
        .output()
        .map_err(|e| IngestError::Invalid(format!("failed to execute pdftotext: {e}")))?;
    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        return Err(IngestError::Invalid(format!(
            "pdftotext failed on {}: {stderr}",
            pdf_path.display()
        )));
    }
    String::from_utf8(output.stdout)
        .map_err(|e| IngestError::Invalid(format!("pdftotext output was not valid UTF-8: {e}")))
}

#[derive(Debug, Default, Clone)]
pub struct JoyoStats {
    pub characters: usize,
    pub old_form_edges: usize,
}

/// Imports 常用漢字表 (`joyokanjihyo_20101130.pdf` via `pdftotext`, or `joyokanjihyo.txt` fallback)
/// under `license_layer = 'base'`.
pub fn import_joyo(
    conn: &Connection,
    publication_key: &str,
    originals: &Path,
) -> Result<JoyoStats> {
    let pdf_path = originals.join("joyo/joyokanjihyo_20101130.pdf");
    let txt_path = originals.join("joyo/joyokanjihyo.txt");

    let (full_text, artifact, from_pdf) = if pdf_path.exists() {
        (
            run_pdftotext_layout(&pdf_path)?,
            "joyokanjihyo_20101130.pdf",
            true,
        )
    } else if txt_path.exists() {
        (fs::read_to_string(&txt_path)?, "joyokanjihyo.txt", false)
    } else {
        return Ok(JoyoStats::default());
    };

    let sha = synthetic_sha256("joyo:平成22年内閣告示第2号:joyokanjihyo_20101130.pdf");
    let snapshot_id = ensure_snapshot(
        conn,
        "joyo",
        "平成22年内閣告示第2号",
        artifact,
        Some("https://www.bunka.go.jp/kokugo_nihongo/sisaku/joho/joho/kijun/naikaku/kanji/"),
        &sha,
        "内閣告示本文",
        true,
    )?;
    conn.execute(
        "INSERT OR IGNORE INTO publication_inputs (publication_key, snapshot_id, parser_version)
         VALUES (?1, ?2, 'joyo-v1')",
        params![publication_key, snapshot_id],
    )?;
    register_attribution(
        conn,
        publication_key,
        LicenseLayer::Base,
        "joyo",
        "平成22年内閣告示第2号",
        "内閣告示本文",
        "内閣 / 文化庁 — 常用漢字表（平成22年内閣告示第2号）",
        Some("https://www.bunka.go.jp/kokugo_nihongo/sisaku/joho/joho/kijun/naikaku/kanji/"),
    )?;

    let mut seen_chars = BTreeSet::new();
    let mut stats = JoyoStats::default();

    let pages: Vec<&str> = full_text.split('\x0c').collect();
    let has_hontai_marker = pages.iter().any(|p| is_joyo_hontai_start(p));
    let mut in_hontai = !has_hontai_marker;

    for (page_idx, page_text) in pages.iter().enumerate() {
        let page_no = page_idx + 1;
        if has_hontai_marker && !in_hontai {
            if is_joyo_hontai_start(page_text) {
                in_hontai = true;
            } else {
                continue;
            }
        } else if in_hontai && has_hontai_marker && is_joyo_fuhyo_start(page_text) {
            break;
        }

        for line in page_text.lines() {
            let Some((head, old_form)) = parse_joyo_line(line, from_pdf) else {
                continue;
            };
            let head_cp = head as u32;
            let head_id = ensure_base_char(conn, publication_key, head_cp)?;
            if seen_chars.insert(head_cp) {
                conn.prepare_cached(
                    "UPDATE search_characters
                     SET charset_mask = charset_mask | ?1
                     WHERE publication_key = ?2 AND identifier_id = ?3",
                )?
                .execute(params![i64::from(BIT_JOYO), publication_key, head_id])?;
                conn.prepare_cached(
                    "INSERT OR IGNORE INTO search_admin_codes
                     (publication_key, system, value, identifier_id, license_layer)
                     VALUES (?1, 'joyo', '1', ?2, 'base')",
                )?
                .execute(params![publication_key, head_id])?;
                stats.characters += 1;
            }

            if let Some(old_ch) = old_form {
                let old_cp = old_ch as u32;
                if old_cp != head_cp {
                    let old_id = ensure_base_char(conn, publication_key, old_cp)?;
                    let locator = format!("page:{page_no}:{head}");
                    let old_val = format_codepoint(old_cp);
                    let head_val = format_codepoint(head_cp);
                    conn.prepare_cached(
                        "INSERT OR IGNORE INTO source_records (snapshot_id, locator, raw_text)
                         VALUES (?1, ?2, ?3)",
                    )?
                    .execute(params![snapshot_id, locator, line.trim()])?;
                    let record_id: i64 = conn
                        .prepare_cached(
                            "SELECT id FROM source_records WHERE snapshot_id = ?1 AND locator = ?2",
                        )?
                        .query_row(params![snapshot_id, locator], |r| r.get(0))?;
                    let claim_key = format!("parenthesized-form:{old_val}:{head_val}");
                    conn.prepare_cached(
                        "INSERT OR IGNORE INTO source_claims
                         (record_id, parser_version, claim_key, source_predicate, literal_subject, literal_object, kind, subject_id, object_id)
                         VALUES (?1, 'joyo-v1', ?2, '本表の括弧内の字体', ?3, ?4, 'japanese_new_form', ?5, ?6)",
                    )?
                    .execute(params![
                        record_id,
                        claim_key,
                        old_ch.to_string(),
                        head.to_string(),
                        old_id,
                        head_id,
                    ])?;
                    let claim_id: i64 = conn
                        .prepare_cached(
                            "SELECT id FROM source_claims
                             WHERE record_id = ?1 AND parser_version = 'joyo-v1' AND claim_key = ?2",
                        )?
                        .query_row(params![record_id, claim_key], |r| r.get(0))?;
                    conn.prepare_cached(
                        "INSERT OR IGNORE INTO publication_claims (publication_key, claim_id, status)
                         VALUES (?1, ?2, 'included')",
                    )?
                    .execute(params![publication_key, claim_id])?;
                    stats.old_form_edges += conn
                        .prepare_cached(
                            "INSERT OR IGNORE INTO search_variant_edges
                             (publication_key, from_id, to_id, kind, claim_id, directed, source_key, license_layer)
                             VALUES (?1, ?2, ?3, 'japanese_new_form', ?4, 1, 'joyo', 'base')",
                        )?
                        .execute(params![publication_key, old_id, head_id, claim_id])?;
                }
            }
        }
    }

    Ok(stats)
}

fn collect_json_text(node: &Value, out: &mut String) {
    match node {
        Value::String(s) => out.push_str(s),
        Value::Array(arr) => {
            for item in arr {
                collect_json_text(item, out);
            }
        }
        Value::Object(map) => {
            if let Some(children) = map.get("children") {
                collect_json_text(children, out);
            }
        }
        _ => {}
    }
}

fn collect_jinmei_table_chars(node: &Value, chars: &mut BTreeSet<u32>) {
    match node {
        Value::Array(arr) => {
            for item in arr {
                collect_jinmei_table_chars(item, chars);
            }
        }
        Value::Object(map) => {
            let tag = map.get("tag").and_then(Value::as_str).unwrap_or("");
            if tag == "AppdxTable" {
                let is_art60 = map
                    .get("children")
                    .and_then(Value::as_array)
                    .is_some_and(|children| {
                        children.iter().any(|ch| {
                            ch.get("tag").and_then(Value::as_str) == Some("RelatedArticleNum")
                                && {
                                    let mut text = String::new();
                                    collect_json_text(ch, &mut text);
                                    text.contains("第六十条")
                                }
                        })
                    });
                if is_art60 {
                    extract_cjk_from_art60_table(node, chars);
                }
                return;
            }
            for v in map.values() {
                collect_jinmei_table_chars(v, chars);
            }
        }
        _ => {}
    }
}

fn extract_cjk_from_art60_table(node: &Value, chars: &mut BTreeSet<u32>) {
    match node {
        Value::String(s) => {
            for c in s.chars() {
                if is_cjk_ideograph(c) {
                    chars.insert(c as u32);
                }
            }
        }
        Value::Array(arr) => {
            for item in arr {
                extract_cjk_from_art60_table(item, chars);
            }
        }
        Value::Object(map) => {
            let tag = map.get("tag").and_then(Value::as_str).unwrap_or("");
            // Skip metadata/heading/note elements that contain prose or item numbers, not kanji entries.
            if matches!(
                tag,
                "AppdxTableTitle"
                    | "RelatedArticleNum"
                    | "ItemTitle"
                    | "ItemSentence"
                    | "Remarks"
                    | "RemarksLabel"
            ) {
                return;
            }
            if let Some(children) = map.get("children") {
                extract_cjk_from_art60_table(children, chars);
            }
        }
        _ => {}
    }
}

fn parse_jinmei_txt(text: &str) -> BTreeSet<u32> {
    let mut out = BTreeSet::new();
    for line in text.lines() {
        let trimmed = line.trim();
        if trimmed.is_empty() || trimmed.starts_with('#') {
            continue;
        }
        for tok in trimmed.split_ascii_whitespace() {
            if let Some(hex) = tok.strip_prefix("U+").or_else(|| tok.strip_prefix("u+")) {
                if let Ok(cp) = u32::from_str_radix(hex, 16)
                    && char::from_u32(cp).is_some()
                {
                    out.insert(cp);
                }
            } else {
                for c in tok.chars() {
                    if is_cjk_ideograph(c) {
                        out.insert(c as u32);
                    }
                }
            }
        }
    }
    out
}

/// Imports 人名用漢字 from `jinmei/family-register-rules.json` (or `jinmei/jinmei.txt` fallback)
/// under `license_layer = 'base'`.
///
/// For the real e-Gov API v2 JSON (`2026-06-26施行版`), `別表第三` (`第六十条関係`) contains
/// only JPEG `<Fig>` references; this function records the source snapshot and returns `Ok(0)`.
pub fn import_jinmei(
    conn: &Connection,
    publication_key: &str,
    originals: &Path,
) -> Result<usize> {
    let json_path = originals.join("jinmei/family-register-rules.json");
    let txt_path = originals.join("jinmei/jinmei.txt");

    let (cps, artifact) = if json_path.exists() {
        let sha = synthetic_sha256("jinmei:2026-06-26施行版:family-register-rules.json");
        ensure_snapshot(
            conn,
            "jinmei",
            "2026-06-26施行版",
            "family-register-rules.json",
            Some("https://laws.e-gov.go.jp/law/322M40000010094/20260626_508M60000010043"),
            &sha,
            "法令本文",
            true,
        )?;
        let raw = fs::read_to_string(&json_path)?;
        let val: Value = serde_json::from_str(&raw)?;
        let mut found = BTreeSet::new();
        collect_jinmei_table_chars(&val, &mut found);
        if found.is_empty() {
            // Real 2026-06-26 e-Gov JSON embeds 別表第三 as JPEG `<Fig>` images only.
            return Ok(0);
        }
        (found, "family-register-rules.json")
    } else if txt_path.exists() {
        let raw = fs::read_to_string(&txt_path)?;
        (parse_jinmei_txt(&raw), "jinmei.txt")
    } else {
        return Ok(0);
    };

    if cps.is_empty() {
        return Ok(0);
    }

    if artifact == "jinmei.txt" {
        let sha = synthetic_sha256("jinmei:2026-06-26施行版:jinmei.txt");
        ensure_snapshot(
            conn,
            "jinmei",
            "2026-06-26施行版",
            artifact,
            Some("https://laws.e-gov.go.jp/law/322M40000010094/20260626_508M60000010043"),
            &sha,
            "法令本文",
            true,
        )?;
    }

    register_attribution(
        conn,
        publication_key,
        LicenseLayer::Base,
        "jinmei",
        "2026-06-26施行版",
        "法令本文",
        "法務省 / e-Gov法令検索 — 戸籍法施行規則 第六十条関係別表（人名用漢字）",
        Some("https://laws.e-gov.go.jp/law/322M40000010094/20260626_508M60000010043"),
    )?;

    let mut count = 0usize;
    for cp in cps {
        let ident_id = ensure_base_char(conn, publication_key, cp)?;
        conn.prepare_cached(
            "UPDATE search_characters
             SET charset_mask = charset_mask | ?1
             WHERE publication_key = ?2 AND identifier_id = ?3",
        )?
        .execute(params![i64::from(BIT_JINMEI), publication_key, ident_id])?;
        conn.prepare_cached(
            "INSERT OR IGNORE INTO search_admin_codes
             (publication_key, system, value, identifier_id, license_layer)
             VALUES (?1, 'jinmei', '1', ?2, 'base')",
        )?
        .execute(params![publication_key, ident_id])?;
        count += 1;
    }

    Ok(count)
}
