use std::collections::{BTreeMap, HashMap};
use std::fs;
use std::path::Path;

use moji_kage_format::{GlyphStore, MemoryGlyphStore, expand_glyph};
use serde::Deserialize;

#[derive(Debug, Deserialize)]
struct AiCatalogPack {
    generated_phase: Option<String>,
    #[serde(default)]
    items: Vec<AiCatalogItem>,
    #[serde(default)]
    dependencies: BTreeMap<String, String>,
}

#[derive(Debug, Deserialize)]
struct AiCatalogItem {
    glyphwiki_name: String,
    kage: String,
    quality: Option<AiCatalogQuality>,
    reviewer_status: Option<String>,
}

#[derive(Debug, Deserialize)]
struct AiCatalogQuality {
    iou: Option<f64>,
    status: Option<String>,
}

#[derive(Debug)]
pub struct AiCatalogOverlay {
    pub phase: Option<String>,
    pub applied_count: usize,
    pub skipped_existing: usize,
    pub deps_added: usize,
    pub ai_match_kinds: HashMap<String, String>,
    pub review_ious: HashMap<String, f64>,
    // Only AI roots use these definitions. Ordinary GlyphWiki entries keep
    // their own history even if an identically named part has changed.
    pub frozen: MemoryGlyphStore,
}

fn classify_ai_match_kind(item: &AiCatalogItem) -> &'static str {
    if let Some(status) = item.quality.as_ref().and_then(|q| q.status.as_deref()) {
        if status == "HighConfidence" {
            return "ai_jgj_high";
        }
        return "ai_jgj_review";
    }
    match item.reviewer_status.as_deref() {
        Some("high_confidence") | Some("approved") => "ai_jgj_high",
        _ => "ai_jgj_review",
    }
}

pub fn overlay_ai_catalog(
    store: &mut MemoryGlyphStore,
    path: &Path,
) -> Result<AiCatalogOverlay, Box<dyn std::error::Error>> {
    let raw = fs::read_to_string(path)?;
    let pack: AiCatalogPack = serde_json::from_str(&raw)?;

    let mut frozen = MemoryGlyphStore::new();
    let mut review_ious = HashMap::new();
    let mut deps_added = 0usize;
    for (dep_name, dep_kage) in &pack.dependencies {
        if dep_name.trim().is_empty() || dep_kage.trim().is_empty() {
            continue;
        }
        frozen.insert(dep_name, dep_kage);
        if !store.contains_exact(dep_name) {
            store.insert(dep_name.clone(), dep_kage);
            deps_added += 1;
        }
    }

    let mut applied_count = 0usize;
    let mut skipped_existing = 0usize;
    let mut ai_match_kinds = HashMap::new();

    for item in &pack.items {
        let name = item.glyphwiki_name.trim();
        let kage = item.kage.trim();
        if name.is_empty() || kage.is_empty() {
            continue;
        }
        if store.get(name).is_some() && !expand_glyph(store, name, 12).strokes.is_empty() {
            skipped_existing += 1;
            continue;
        }
        store.insert(name, kage);
        frozen.insert(name, kage);
        if let Some(iou) = item.quality.as_ref().and_then(|q| q.iou) {
            review_ious.insert(name.to_string(), iou);
        }
        ai_match_kinds.insert(name.to_string(), classify_ai_match_kind(item).to_string());
        applied_count += 1;
    }

    // Older partial catalogs may depend on the dump for unbundled parts.
    // Copy the reachable closure without replacing any bundled definition.
    let mut pending: Vec<_> = frozen.names().map(str::to_owned).collect();
    while let Some(name) = pending.pop() {
        for stroke in moji_kage_format::parse_kage(frozen.get(&name).unwrap()) {
            if let moji_kage_format::Stroke::ComponentRef { name, .. } = stroke
                && !frozen.contains(&name)
                && let Some(raw) = store.get(&name)
            {
                frozen.insert(&name, raw);
                pending.push(name);
            }
        }
    }
    Ok(AiCatalogOverlay {
        frozen,
        review_ious,
        phase: pack.generated_phase,
        applied_count,
        skipped_existing,
        deps_added,
        ai_match_kinds,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    #[test]
    fn overlay_adds_missing_and_broken_aliases_without_overwriting_valid() {
        let tmp =
            std::env::temp_dir().join(format!("moji-ai-cat-test-{}.json", std::process::id()));
        let json = r#"{
          "generated_phase": "TestPhase",
          "items": [
            {
              "glyphwiki_name": "jgj-000557",
              "kage": "1:0:0:20:20:180:180",
              "quality": {"status": "HighConfidence"}
            },
            {
              "glyphwiki_name": "jgj-001808",
              "kage": "99:0:0:0:0:200:200:existing_dep",
              "quality": {"status": "NeedsReview"}
            },
            {
              "glyphwiki_name": "jgj-000001",
              "kage": "1:0:0:10:10:190:190",
              "quality": {"status": "HighConfidence"}
            }
          ],
          "dependencies": {
            "dep_part_1": "1:0:0:50:50:150:150",
            "existing_dep": "1:0:0:99:99:199:199"
          }
        }"#;
        fs::write(&tmp, json).unwrap();

        let mut store = MemoryGlyphStore::new();
        // Existing valid official GJ entry
        store.insert("jgj-000001", "1:0:0:30:30:170:170");
        // Existing broken alias pointing to missing target
        store.insert("jgj-001808", "99:0:0:0:0:200:200:u2ff0-broken-target");
        store.insert("existing_dep", "1:0:0:40:40:160:160");

        let ov = overlay_ai_catalog(&mut store, &tmp).unwrap();
        let _ = fs::remove_file(&tmp);

        assert_eq!(ov.phase.as_deref(), Some("TestPhase"));
        assert_eq!(ov.deps_added, 1);
        assert_eq!(ov.applied_count, 2);
        assert_eq!(ov.frozen.get("existing_dep"), Some("1:0:0:99:99:199:199"));
        assert!(ov.frozen.get("jgj-000001").is_none());
        assert_eq!(ov.skipped_existing, 1);
        let mask = |store| {
            moji_kage_eval::audit::catalog_mask(store, "jgj-001808", Default::default(), 128)
                .unwrap()
        };
        assert_ne!(mask(&ov.frozen), mask(&store));
        assert_eq!(
            store.get("jgj-000001"),
            Some("1:0:0:30:30:170:170"),
            "valid official entry must not be overwritten"
        );
        assert_eq!(
            store.get("existing_dep"),
            Some("1:0:0:40:40:160:160"),
            "existing dependency must not be overwritten"
        );
        assert_eq!(store.get("jgj-000557"), Some("1:0:0:20:20:180:180"));
        assert_eq!(
            ov.ai_match_kinds.get("jgj-000557").map(String::as_str),
            Some("ai_jgj_high")
        );
        assert_eq!(
            ov.ai_match_kinds.get("jgj-001808").map(String::as_str),
            Some("ai_jgj_review")
        );
        assert!(!expand_glyph(&store, "jgj-001808", 12).strokes.is_empty());
    }

    #[test]
    fn real_gj_catalog_parses_2709_entries_cleanly() {
        let path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("../moji-kage-editor/public/gj-catalog.json");
        let mut store = MemoryGlyphStore::new();
        let ov = overlay_ai_catalog(&mut store, &path).unwrap();

        assert_eq!(ov.applied_count, 2709);
        assert!(ov.phase.as_deref().is_some_and(|s| s.starts_with("GJ-")));
        assert_eq!(ov.review_ious.len(), ov.applied_count);
        for name in ov.ai_match_kinds.keys() {
            let glyph = expand_glyph(&ov.frozen, name, 12);
            assert!(!glyph.strokes.is_empty(), "empty {name}");
            assert!(glyph.missing_refs.is_empty(), "unresolved {name}");
        }
        let high = ov
            .ai_match_kinds
            .values()
            .filter(|v| v.as_str() == "ai_jgj_high")
            .count();
        let review = ov
            .ai_match_kinds
            .values()
            .filter(|v| v.as_str() == "ai_jgj_review")
            .count();
        assert_eq!(high + review, ov.applied_count);
        // Phase 1 naturalness P0 gate re-triaged the catalog to 227 HighConfidence / 2,482 NeedsReview.
        assert!(high > 0 && review > 0);
    }
}
