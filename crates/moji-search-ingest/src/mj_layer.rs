use std::fs;
use std::path::Path;

use moji_search_core::license::LicenseLayer;
use rusqlite::{Connection, params};
use serde_json::Value;

use crate::{Result, ensure_snapshot, register_attribution, synthetic_sha256};

fn parse_ucs_field(value: &Value) -> Option<u32> {
    match value {
        Value::String(s) => {
            let trimmed = s.trim();
            let hex = trimmed
                .strip_prefix("U+")
                .or_else(|| trimmed.strip_prefix("u+"))
                .or_else(|| trimmed.strip_prefix("0x"))
                .unwrap_or(trimmed);
            u32::from_str_radix(hex, 16).ok()
        }
        Value::Number(n) => n.as_u64().and_then(|v| u32::try_from(v).ok()),
        _ => None,
    }
}

fn import_shrink_json(
    conn: &Connection,
    publication_key: &str,
    path: &Path,
    scheme: &str,
    source_key: &str,
    version: &str,
    landing_url: &str,
) -> Result<usize> {
    let text = fs::read_to_string(path)?;
    let value: Value = serde_json::from_str(&text)?;
    let sha = synthetic_sha256(&format!("{source_key}:{version}"));
    ensure_snapshot(
        conn,
        source_key,
        version,
        path.file_name()
            .and_then(|n| n.to_str())
            .unwrap_or("shrink.json"),
        Some(landing_url),
        &sha,
        "CC-BY-SA-2.1-JP",
        true,
    )?;
    register_attribution(
        conn,
        publication_key,
        LicenseLayer::MjCcBySa,
        source_key,
        version,
        "CC-BY-SA-2.1-JP",
        "IPA / 文字情報技術促進協議会（CC BY-SA 2.1 JP）",
        Some(landing_url),
    )?;

    let mut stmt = conn.prepare_cached(
        "INSERT OR REPLACE INTO search_shrinkmaps
         (publication_key, figure_code, scheme, jisx0213_kuten, ucs_codepoint, remark, license_layer)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6, 'mj-cc-by-sa')",
    )?;
    let mut count = 0usize;

    let Some(obj) = value.as_object() else {
        return Ok(0);
    };

    // Actual IPA MJSU / TKSU format: `{ "meta": ..., "content": [ { "MJ文字図形名"|"登記統一文字番号", "変換先": { "JIS X 0213", "UCS" }, "備考" }, ... ] }`
    if let Some(arr) = obj.get("content").and_then(Value::as_array) {
        for item in arr {
            let Some(rec) = item.as_object() else {
                continue;
            };
            let Some(code) = rec
                .get("MJ文字図形名")
                .or_else(|| rec.get("登記統一文字番号"))
                .and_then(Value::as_str)
            else {
                continue;
            };
            let target = rec.get("変換先").and_then(Value::as_object).unwrap_or(rec);
            let kuten = target
                .get("JIS X 0213")
                .or_else(|| target.get("JISX0213"))
                .or_else(|| target.get("jisx0213"))
                .or_else(|| target.get("kuten"))
                .and_then(Value::as_str)
                .unwrap_or("");
            let ucs = target
                .get("UCS")
                .or_else(|| target.get("ucs"))
                .and_then(parse_ucs_field);
            let remark = rec
                .get("備考")
                .or_else(|| rec.get("remark"))
                .and_then(Value::as_str);
            if let Some(ucs_cp) = ucs {
                stmt.execute(params![
                    publication_key,
                    code,
                    scheme,
                    kuten,
                    i64::from(ucs_cp),
                    remark,
                ])?;
                count += 1;
            }
        }
        return Ok(count);
    }

    // Map fallback format: `{ "content": { "<code >": { ... } } }` or flat `{ "<code>": { ... } }`
    let entries: Vec<(&str, &Value)> =
        if let Some(inner) = obj.get("content").and_then(Value::as_object) {
            inner.iter().map(|(k, v)| (k.as_str(), v)).collect()
        } else {
            obj.iter().map(|(k, v)| (k.as_str(), v)).collect()
        };

    for (code, entry) in entries {
        let Some(rec) = entry.as_object() else {
            continue;
        };
        let target = rec.get("変換先").and_then(Value::as_object).unwrap_or(rec);
        let kuten = target
            .get("JIS X 0213")
            .or_else(|| target.get("JISX0213"))
            .or_else(|| target.get("jisx0213"))
            .or_else(|| target.get("kuten"))
            .and_then(Value::as_str)
            .unwrap_or("");
        let ucs = target
            .get("UCS")
            .or_else(|| target.get("ucs"))
            .and_then(parse_ucs_field);
        let remark = rec
            .get("備考")
            .or_else(|| rec.get("remark"))
            .and_then(Value::as_str);
        if let Some(ucs_cp) = ucs {
            stmt.execute(params![
                publication_key,
                code,
                scheme,
                kuten,
                i64::from(ucs_cp),
                remark,
            ])?;
            count += 1;
        }
    }
    Ok(count)
}

/// Imports MJ-derived CC BY-SA 2.1 JP shrinkmaps (`MJSU.1.2.0.json` and `TKSU0930.json`).
pub fn import_mj_shrinkmaps(
    conn: &Connection,
    publication_key: &str,
    originals: &Path,
) -> Result<usize> {
    let mut total = 0usize;
    let mjsu = originals.join("mj-shrink/MJSU.1.2.0.json");
    if mjsu.exists() {
        total += import_shrink_json(
            conn,
            publication_key,
            &mjsu,
            "mj",
            "mj-shrink",
            "1.2.0",
            "https://moji.or.jp/mojikiban/map/",
        )?;
    }
    let tksu = originals.join("toki-shrink/TKSU0930.json");
    if tksu.exists() {
        total += import_shrink_json(
            conn,
            publication_key,
            &tksu,
            "tk",
            "toki-shrink",
            "2015-09-30",
            "https://moji.or.jp/wp-content/mojikiban/lab/",
        )?;
    }
    Ok(total)
}
