use std::fs;
use std::path::Path;

use moji_kage_eval::public_patches::PublicKagePatchPack;
use moji_kage_format::MemoryGlyphStore;

#[derive(Debug, Clone)]
pub struct OverlayEntry {
    pub name: String,
    pub codepoint: Option<char>,
}

#[derive(Debug, Clone, Default)]
pub struct OverlayLoadReport {
    pub applied: usize,
    pub skipped_upstream_changed: usize,
    pub entries: Vec<OverlayEntry>,
}

fn parse_codepoint_token(tok: &str) -> Option<char> {
    let s = tok.trim();
    let hex = s
        .strip_prefix("U+")
        .or_else(|| s.strip_prefix("u+"))
        .or_else(|| s.strip_prefix("0x"))
        .or_else(|| s.strip_prefix("0X"))?;
    let val = u32::from_str_radix(hex, 16).ok()?;
    char::from_u32(val)
}

pub fn load_kage_overlay(
    store: &mut MemoryGlyphStore,
    path: &Path,
) -> Result<OverlayLoadReport, Box<dyn std::error::Error>> {
    let raw = fs::read_to_string(path)?;
    let trimmed_all = raw.trim_start();
    let is_json = path
        .extension()
        .and_then(|e| e.to_str())
        .is_some_and(|e| e.eq_ignore_ascii_case("json"))
        || trimmed_all.starts_with('{');

    let mut report = OverlayLoadReport::default();
    if is_json {
        let pack: PublicKagePatchPack = serde_json::from_str(&raw)?;
        for patch in pack.patches {
            let kage_name = patch.kage_name.trim().to_string();
            let after_kage = patch.after_kage.trim().to_string();
            if kage_name.is_empty() || after_kage.is_empty() {
                continue;
            }
            if let Some(cur) = store.get_exact(&kage_name)
                && !patch.before_kage.trim().is_empty()
                && cur.trim() != patch.before_kage.trim()
            {
                report.skipped_upstream_changed += 1;
                continue;
            }
            store.insert(kage_name.clone(), after_kage);
            report.applied += 1;
            report.entries.push(OverlayEntry {
                name: kage_name,
                codepoint: None,
            });
        }
        return Ok(report);
    }

    for line in raw.lines() {
        let trimmed = line.trim();
        if trimmed.is_empty()
            || trimmed.starts_with('#')
            || trimmed.starts_with("---")
            || (trimmed.contains('|')
                && trimmed.contains("name")
                && trimmed.contains("related")
                && trimmed.contains("data"))
        {
            continue;
        }
        let (name, kage, cp_opt) = if trimmed.contains('\t') {
            let cols: Vec<&str> = trimmed.split('\t').collect();
            if cols.len() < 2 {
                continue;
            }
            let cp = cols.get(2).and_then(|c| parse_codepoint_token(c));
            (cols[0].trim().to_string(), cols[1].trim().to_string(), cp)
        } else if trimmed.contains('|') {
            let cols: Vec<&str> = trimmed.split('|').collect();
            if cols.len() < 3 {
                continue;
            }
            let cp = cols.get(3).and_then(|c| parse_codepoint_token(c));
            (cols[0].trim().to_string(), cols[2].trim().to_string(), cp)
        } else {
            continue;
        };
        if name.is_empty() || kage.is_empty() {
            continue;
        }
        store.insert(name.clone(), kage);
        report.applied += 1;
        report.entries.push(OverlayEntry {
            name,
            codepoint: cp_opt,
        });
    }
    Ok(report)
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_format::GlyphStore;
    use std::path::PathBuf;

    #[test]
    fn json_patch_applies_on_exact_match_and_skips_when_upstream_changed() {
        let mut store = MemoryGlyphStore::new();
        store.insert("u9e7f-jn", "1:0:0:10:10:100:10");
        store.insert("changed-up", "1:0:0:99:99:180:99");

        let tmp = std::env::temp_dir().join(format!(
            "moji-kage-overlay-json-{}.json",
            std::process::id()
        ));
        let json = r#"{
          "schema_version": 1,
          "generated_date": "2026-12-15",
          "patches": [
            {
              "kage_name": "u9e7f-jn",
              "category": "declared_t_gap",
              "upstream_url": "https://glyphwiki.org/wiki/u9e7f-jn",
              "before_kage": "1:0:0:10:10:100:10",
              "after_kage": "1:0:2:10:10:110:10",
              "reason": "snap gap",
              "affected_targets": 2,
              "sample_targets": ["jmj-000001"],
              "metrics": {
                "mincho_iou_delta_mean": 0.01,
                "mincho_iou_delta_min": 0.0,
                "opened_counters_before": 1,
                "opened_counters_after": 0,
                "new_counters_before": 0,
                "new_counters_after": 0,
                "missing_marks_before": 0,
                "missing_marks_after": 0,
                "declared_t_gaps_before": 1,
                "declared_t_gaps_after": 0,
                "t_gaps_before": 1,
                "t_gaps_after": 0,
                "gothic_t_gaps_before": 0,
                "gothic_t_gaps_after": 0,
                "gothic_zero_ctr_before": 0,
                "gothic_zero_ctr_after": 0,
                "mincho_zero_ctr_before": 0,
                "mincho_zero_ctr_after": 0,
                "oob_before": 0,
                "oob_after": 0
              }
            },
            {
              "kage_name": "changed-up",
              "category": "declared_t_gap",
              "upstream_url": "https://glyphwiki.org/wiki/changed-up",
              "before_kage": "1:0:0:20:20:100:20",
              "after_kage": "1:0:2:20:20:110:20",
              "reason": "stale patch",
              "affected_targets": 1,
              "sample_targets": [],
              "metrics": {
                "mincho_iou_delta_mean": 0.0,
                "mincho_iou_delta_min": 0.0,
                "opened_counters_before": 0,
                "opened_counters_after": 0,
                "new_counters_before": 0,
                "new_counters_after": 0,
                "missing_marks_before": 0,
                "missing_marks_after": 0,
                "declared_t_gaps_before": 1,
                "declared_t_gaps_after": 0,
                "t_gaps_before": 1,
                "t_gaps_after": 0,
                "gothic_t_gaps_before": 0,
                "gothic_t_gaps_after": 0,
                "gothic_zero_ctr_before": 0,
                "gothic_zero_ctr_after": 0,
                "mincho_zero_ctr_before": 0,
                "mincho_zero_ctr_after": 0,
                "oob_before": 0,
                "oob_after": 0
              }
            }
          ]
        }"#;
        fs::write(&tmp, json).unwrap();

        let rep = load_kage_overlay(&mut store, &tmp).unwrap();
        let _ = fs::remove_file(&tmp);
        assert_eq!(rep.applied, 1);
        assert_eq!(rep.skipped_upstream_changed, 1);
        assert_eq!(store.get("u9e7f-jn"), Some("1:0:2:10:10:110:10"));
        assert_eq!(store.get("changed-up"), Some("1:0:0:99:99:180:99"));
    }

    #[test]
    fn tsv_and_pipe_overlays_still_parse_codepoints() {
        let mut store = MemoryGlyphStore::new();
        let tmp =
            std::env::temp_dir().join(format!("moji-kage-overlay-text-{}.txt", std::process::id()));
        let txt = "\
# comment
custom-tab\t1:0:0:20:50:180:50\tU+3400
name | related | data | codepoint
--- | --- | ---
custom-pipe | u3401 | 1:0:0:20:60:180:60 | 0x3401
";
        fs::write(&tmp, txt).unwrap();

        let rep = load_kage_overlay(&mut store, &tmp).unwrap();
        let _ = fs::remove_file(&tmp);
        assert_eq!(rep.applied, 2);
        assert_eq!(rep.skipped_upstream_changed, 0);
        assert_eq!(rep.entries.len(), 2);
        assert_eq!(rep.entries[0].codepoint, Some('\u{3400}'));
        assert_eq!(rep.entries[1].codepoint, Some('\u{3401}'));
        assert_eq!(store.get("custom-tab"), Some("1:0:0:20:50:180:50"));
        assert_eq!(store.get("custom-pipe"), Some("1:0:0:20:60:180:60"));
    }

    #[test]
    fn real_public_kage_patches_json_is_valid_and_clean() {
        let path =
            PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../data/public-kage-patches.json");
        let raw = fs::read_to_string(&path).expect("data/public-kage-patches.json must exist");
        let pack: PublicKagePatchPack = serde_json::from_str(&raw).expect("valid patch pack JSON");
        assert_eq!(pack.schema_version, 1);
        assert!(
            pack.patches.len() >= 6,
            "expected at least 6 verified patches, got {}",
            pack.patches.len()
        );
        let mut seen_names = std::collections::HashSet::new();
        for patch in &pack.patches {
            assert!(
                seen_names.insert(patch.kage_name.clone()),
                "duplicate kage_name in patch pack: {}",
                patch.kage_name
            );
            assert!(
                !patch.before_kage.trim().is_empty() && !patch.after_kage.trim().is_empty(),
                "empty kage strings on {}",
                patch.kage_name
            );
            assert_ne!(
                patch.before_kage.trim(),
                patch.after_kage.trim(),
                "no-op patch on {}",
                patch.kage_name
            );
            moji_kage_format::doc::parse_kage_doc(&patch.before_kage).unwrap_or_else(|e| {
                panic!("invalid before_kage on {}: {e}", patch.kage_name);
            });
            moji_kage_format::doc::parse_kage_doc(&patch.after_kage).unwrap_or_else(|e| {
                panic!("invalid after_kage on {}: {e}", patch.kage_name);
            });
            assert!(
                patch.metrics.new_counters_after <= patch.metrics.new_counters_before,
                "new_counters regression on {}",
                patch.kage_name
            );
            assert!(
                patch.metrics.missing_marks_after <= patch.metrics.missing_marks_before,
                "missing_marks regression on {}",
                patch.kage_name
            );
            assert!(
                patch.metrics.opened_counters_after <= patch.metrics.opened_counters_before,
                "opened_counters regression on {}",
                patch.kage_name
            );
        }

        let mut store = MemoryGlyphStore::new();
        for patch in &pack.patches {
            store.insert(patch.kage_name.clone(), patch.before_kage.clone());
        }
        let rep = load_kage_overlay(&mut store, &path).unwrap();
        assert_eq!(rep.applied, pack.patches.len());
        assert_eq!(rep.skipped_upstream_changed, 0);
        for patch in &pack.patches {
            assert_eq!(
                store.get_exact(&patch.kage_name),
                Some(patch.after_kage.as_str())
            );
        }
    }
}
