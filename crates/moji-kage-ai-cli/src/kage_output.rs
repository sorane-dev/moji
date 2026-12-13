use std::collections::{BTreeMap, HashMap, HashSet};
use std::path::Path;

use moji_glyph_io::{
    FontAlignMode, GjAuditEntry, ScriptHint, encode_ink_to_png_data_url,
    extract_font_glyph_by_codepoint_opts,
};
use moji_kage_ai::{DerivedCandidate, QualityReport};
use moji_kage_engine::raster::{iou_masks, rasterize_path_f32};
use moji_kage_engine::{MinchoParams, RenderOptions, render_kage};
use moji_kage_font::{FontBuildOptions, GlyphEntry, build_ttf};
use moji_kage_format::GlyphStore;
use moji_kage_format::doc::{KageEntry, parse_kage_lossy};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};

use crate::server::{ExportBundle, SavedDraftRecord, canonical_gj_glyphwiki_name};

struct OverlayGlyphStore<'a, S: GlyphStore + Sync + ?Sized> {
    base: &'a S,
    extra: HashMap<String, String>,
}

impl<'a, S: GlyphStore + Sync + ?Sized> GlyphStore for OverlayGlyphStore<'a, S> {
    fn get(&self, name: &str) -> Option<&str> {
        self.extra
            .get(name)
            .map(|s| s.as_str())
            .or_else(|| self.base.get(name))
    }
}

pub fn parse_provisional_codepoint(hex: &str) -> Option<char> {
    let s = hex.trim();
    let stripped = s
        .strip_prefix("U+")
        .or_else(|| s.strip_prefix("u+"))
        .or_else(|| s.strip_prefix("0x"))
        .or_else(|| s.strip_prefix("0X"))
        .unwrap_or(s);
    if stripped.is_empty() {
        return None;
    }
    let val = u32::from_str_radix(stripped, 16).ok()?;
    char::from_u32(val)
}

pub fn rasterize_bezpath_128(path: &kurbo::BezPath) -> Vec<f32> {
    rasterize_path_f32(path, 128)
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TtfBuildSummary {
    pub ttf_path: String,
    pub compiled_glyphs: usize,
    pub skipped_glyphs: usize,
    pub ttf_bytes: usize,
    pub mean_mincho_v2_iou: Option<f32>,
    pub verified_by_ttf_parser: bool,
}

pub fn build_bundle_ttf<S: GlyphStore + Sync + ?Sized>(
    bundle: &ExportBundle,
    drafts_by_gw: &HashMap<String, &SavedDraftRecord>,
    store: &S,
    acgjm_ttf: Option<&[u8]>,
    out_ttf: &Path,
) -> Result<TtfBuildSummary, String> {
    let mut extra = HashMap::new();
    for (gw, &rec) in drafts_by_gw {
        extra.insert(gw.clone(), rec.kage.clone());
    }
    let overlay = OverlayGlyphStore { base: store, extra };
    let render_opts = RenderOptions {
        params: MinchoParams::default(),
        max_depth: 12,
        remove_overlaps: false,
    };

    enum RenderOutcome {
        Entry {
            name: String,
            path: kurbo::BezPath,
            cp: Option<char>,
            iou: Option<f32>,
        },
        Skipped,
    }

    let outcomes: Vec<RenderOutcome> = bundle
        .manifest
        .par_iter()
        .map(|item| {
            let Some(rec) = drafts_by_gw.get(&item.glyphwiki_name) else {
                return RenderOutcome::Skipped;
            };
            let Ok(path) = render_kage(&overlay, &rec.kage, &render_opts) else {
                return RenderOutcome::Skipped;
            };
            if path.elements().is_empty() {
                return RenderOutcome::Skipped;
            }

            let cp = item
                .provisional_codepoint_hex
                .as_deref()
                .and_then(parse_provisional_codepoint);

            let mut iou = None;
            if let (Some(ttf_bytes), Some(ch)) = (acgjm_ttf, cp) {
                if let Ok(target) = extract_font_glyph_by_codepoint_opts(
                    &item.id,
                    ttf_bytes,
                    ch as u32,
                    FontAlignMode::EmBox,
                    Some(item.script_hint),
                    false,
                ) {
                    let rendered_128 = rasterize_bezpath_128(&path);
                    iou = Some(iou_masks(&target.features_128.ink, &rendered_128, 0.35));
                }
            }

            RenderOutcome::Entry {
                name: item.glyphwiki_name.clone(),
                path,
                cp,
                iou,
            }
        })
        .collect();

    let mut entries: Vec<GlyphEntry> = Vec::with_capacity(bundle.manifest.len());
    let mut used_codepoints: HashSet<char> = HashSet::new();
    let mut skipped_glyphs = 0usize;
    let mut iou_sum = 0.0f32;
    let mut iou_count = 0usize;

    for outcome in outcomes {
        match outcome {
            RenderOutcome::Skipped => skipped_glyphs += 1,
            RenderOutcome::Entry {
                name,
                path,
                cp,
                iou,
            } => {
                if let Some(v) = iou {
                    iou_sum += v;
                    iou_count += 1;
                }
                let codepoints = match cp {
                    Some(ch) if used_codepoints.insert(ch) => vec![ch],
                    _ => Vec::new(),
                };
                entries.push(GlyphEntry {
                    name,
                    path,
                    codepoints,
                    advance_width: None,
                    advance_height: None,
                });
            }
        }
    }

    let font_opts = FontBuildOptions {
        family_name: "Moji GJ KAGE Mincho".to_string(),
        style_name: "Regular".to_string(),
        has_overlaps: true,
        ..Default::default()
    };
    let ttf_bytes = build_ttf(&entries, &[], &font_opts).map_err(|e| e.to_string())?;

    if let Some(parent) = out_ttf.parent() {
        std::fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    std::fs::write(out_ttf, &ttf_bytes).map_err(|e| e.to_string())?;

    let face = ttf_parser::Face::parse(&ttf_bytes, 0)
        .map_err(|e| format!("ttf_parser verification failed: {e}"))?;
    let verified_by_ttf_parser = face.number_of_glyphs() >= entries.len() as u16 + 1;
    if !verified_by_ttf_parser {
        return Err(format!(
            "unexpected glyph count in TTF: got {}, expected >= {}",
            face.number_of_glyphs(),
            entries.len() + 1
        ));
    }

    let mean_mincho_v2_iou = if iou_count > 0 {
        Some(iou_sum / iou_count as f32)
    } else {
        None
    };

    Ok(TtfBuildSummary {
        ttf_path: out_ttf.display().to_string(),
        compiled_glyphs: entries.len(),
        skipped_glyphs,
        ttf_bytes: ttf_bytes.len(),
        mean_mincho_v2_iou,
        verified_by_ttf_parser,
    })
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GjShowcaseItem {
    pub figure_name: String,
    pub glyphwiki_name: String,
    pub provisional_codepoint_hex: String,
    pub script_hint: ScriptHint,
    pub curve_ratio: f32,
    pub repertoire_pdf_page: u32,
    pub encoding_pdf_page: u32,
    pub reviewer_status: String,
    pub kage: String,
    pub quality: QualityReport,
    pub source_reference: Option<String>,
    pub strategy: Option<String>,
    #[serde(default)]
    pub candidates: Vec<DerivedCandidate>,
    #[serde(default)]
    pub ref_png_data_url: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GjShowcasePack {
    pub generated_phase: String,
    pub total_missing_gj: usize,
    pub items: Vec<GjShowcaseItem>,
    pub dependencies: BTreeMap<String, String>,
}

fn improves(base: &QualityReport, trial: &QualityReport) -> bool {
    trial.iou >= base.iou
        && trial.composite_score > base.composite_score
        && trial.topology.missing_marks <= base.topology.missing_marks
        && trial.topology.opened_counters <= base.topology.opened_counters
        && trial.topology.new_counters <= base.topology.new_counters
}

fn prefer_draft(base: &QualityReport, trial: &QualityReport) -> bool {
    use moji_kage_ai::TriageStatus::*;
    improves(base, trial)
        && trial.chamfer_kage <= base.chamfer_kage
        && !matches!(
            (base.status, trial.status),
            (HighConfidence, NeedsReview | Abstain) | (NeedsReview, Abstain)
        )
        // Keep reusable components unless replacing them fixes a structural discrepancy.
        && (base.component_count == 0 || trial.component_count > 0 || trial.topology != base.topology)
}

pub fn refine_catalog(
    pack: &mut GjShowcasePack,
    font: &[u8],
    drafts: &BTreeMap<String, SavedDraftRecord>,
    mut store: moji_kage_format::MemoryGlyphStore,
) -> Result<usize, String> {
    use moji_kage_ai::{evaluate_kage, polish_final_mincho_v2};
    use moji_kage_engine::FontStyle;
    use moji_kage_format::doc::{expand_doc_glyph, parse_kage_doc};

    // Both versions must render with the definitions the catalog will ship.
    for (name, raw) in &pack.dependencies {
        store.insert(name, raw);
    }
    let changes: Result<Vec<_>, String> = pack
        .items
        .par_iter_mut()
        .map(|item| {
            if !matches!(
                item.reviewer_status.as_str(),
                "high_confidence" | "needs_review" | "ai_draft" | "abstain"
            ) {
                return Ok(false);
            }
            let cp = crate::parse_codepoint(&item.provisional_codepoint_hex)?;
            let target = extract_font_glyph_by_codepoint_opts(
                &item.figure_name,
                font,
                cp,
                FontAlignMode::EmBox,
                Some(item.script_hint),
                false,
            )
            .map_err(|e| e.to_string())?;
            let parse = |raw: &str| {
                let glyph = parse_kage_doc(raw).map_err(|e| e.to_string())?;
                let expanded = expand_doc_glyph(&glyph, &store, 16);
                if expanded.truncated_depth
                    || !expanded.missing_refs.is_empty()
                    || expanded.strokes.is_empty()
                {
                    return Err(format!("Incomplete definition for {}", item.figure_name));
                }
                Ok(glyph)
            };
            let glyph = parse(&item.kage)?;
            let style = FontStyle::Mincho;
            item.quality = evaluate_kage(&target, &glyph, &store, style);
            let mut changed = false;
            if item.quality.topology.errors() > 0 {
                let (trial, _) = polish_final_mincho_v2(&target, &glyph, &store, style);
                let raw = trial.to_kage_string();
                let saved = parse(&raw)?;
                let q = evaluate_kage(&target, &saved, &store, style);
                if improves(&item.quality, &q) {
                    item.kage = raw;
                    item.quality = q;
                    item.source_reference
                        .get_or_insert_with(String::new)
                        .push_str("+refine");
                    changed = true;
                }
            }
            if let Some(draft) = drafts.get(&item.figure_name) {
                if let Some(hex) = &draft.provisional_codepoint_hex
                    && crate::parse_codepoint(hex)? != cp
                {
                    return Err(format!("Mismatched codepoint for {}", item.figure_name));
                }
                let other = parse(&draft.kage)?;
                let q = evaluate_kage(&target, &other, &store, style);
                if prefer_draft(&item.quality, &q) {
                    item.kage.clone_from(&draft.kage);
                    item.source_reference.clone_from(&draft.source_reference);
                    item.strategy.clone_from(&draft.strategy);
                    item.quality = q;
                    changed = true;
                }
            }
            item.reviewer_status = item.quality.status.as_str().into();
            Ok(changed)
        })
        .collect();
    let mut visited = HashSet::new();
    let mut changed = 0;
    for (item, updated) in pack.items.iter().zip(changes?) {
        if updated {
            changed += 1;
            collect_transitive_deps_into(
                &item.kage,
                &store,
                &mut pack.dependencies,
                &mut visited,
                0,
            );
        }
    }
    pack.generated_phase = "GJ structural refinement".into();
    Ok(changed)
}

fn collect_transitive_deps_into(
    kage: &str,
    store: &dyn GlyphStore,
    deps: &mut BTreeMap<String, String>,
    visited: &mut HashSet<String>,
    depth: usize,
) {
    if depth >= 16 {
        return;
    }
    let (parsed, _) = parse_kage_lossy(kage);
    for entry in parsed.entries {
        if let KageEntry::Component(c) = entry {
            if !visited.insert(c.name.clone()) {
                continue;
            }
            if let Some(def) = store.get(&c.name) {
                let def_str = def.to_string();
                collect_transitive_deps_into(&def_str, store, deps, visited, depth + 1);
                deps.insert(c.name, def_str);
            }
        }
    }
}

pub fn build_showcase_pack(
    drafts: &[SavedDraftRecord],
    missing_entries: &[GjAuditEntry],
    acgjm_ttf: Option<&[u8]>,
    store: &dyn GlyphStore,
    phase_label: &str,
    include_ref_png: bool,
    max_candidates: usize,
) -> GjShowcasePack {
    let missing_map: HashMap<&str, &GjAuditEntry> = missing_entries
        .iter()
        .map(|e| (e.figure_name.as_str(), e))
        .collect();

    let mut matched: Vec<(&SavedDraftRecord, &GjAuditEntry)> = drafts
        .iter()
        .filter_map(|rec| {
            let key = rec.figure_name.as_deref().unwrap_or(rec.id.as_str());
            missing_map.get(key).map(|entry| (rec, *entry))
        })
        .collect();
    matched.sort_by(|a, b| a.1.figure_name.cmp(&b.1.figure_name));

    let ttf_ref = if include_ref_png { acgjm_ttf } else { None };
    let mut dependencies = BTreeMap::new();
    let mut visited = HashSet::new();
    let mut items = Vec::with_capacity(matched.len());

    for (rec, entry) in matched {
        let ref_png_data_url = if let Some(ttf_bytes) = ttf_ref {
            let Ok(target) = extract_font_glyph_by_codepoint_opts(
                &entry.figure_name,
                ttf_bytes,
                entry.provisional_codepoint,
                FontAlignMode::EmBox,
                Some(entry.script_hint),
                false,
            ) else {
                continue;
            };
            encode_ink_to_png_data_url(&target.features_64.ink, 64, [34, 211, 238])
        } else {
            String::new()
        };

        let cands: Vec<DerivedCandidate> = rec
            .candidates
            .iter()
            .take(max_candidates)
            .cloned()
            .collect();
        collect_transitive_deps_into(&rec.kage, store, &mut dependencies, &mut visited, 0);
        for c in &cands {
            collect_transitive_deps_into(&c.kage, store, &mut dependencies, &mut visited, 0);
        }

        items.push(GjShowcaseItem {
            figure_name: entry.figure_name.clone(),
            glyphwiki_name: canonical_gj_glyphwiki_name(&entry.figure_name),
            provisional_codepoint_hex: entry.provisional_codepoint_hex.clone(),
            script_hint: entry.script_hint,
            curve_ratio: entry.curve_ratio,
            repertoire_pdf_page: entry.repertoire_pdf_page,
            encoding_pdf_page: entry.encoding_pdf_page,
            reviewer_status: rec.reviewer_status.clone(),
            kage: rec.kage.clone(),
            quality: rec.quality.clone(),
            source_reference: rec.source_reference.clone(),
            strategy: rec.strategy.clone(),
            candidates: cands,
            ref_png_data_url,
        });
    }

    GjShowcasePack {
        generated_phase: phase_label.to_string(),
        total_missing_gj: missing_entries.len(),
        items,
        dependencies,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_ai::TriageStatus;
    use moji_kage_format::MemoryGlyphStore;
    use ttf_parser::OutlineBuilder;

    struct CountOutlineOps(usize);
    impl OutlineBuilder for CountOutlineOps {
        fn move_to(&mut self, _: f32, _: f32) {
            self.0 += 1;
        }
        fn line_to(&mut self, _: f32, _: f32) {
            self.0 += 1;
        }
        fn quad_to(&mut self, _: f32, _: f32, _: f32, _: f32) {
            self.0 += 1;
        }
        fn curve_to(&mut self, _: f32, _: f32, _: f32, _: f32, _: f32, _: f32) {
            self.0 += 1;
        }
        fn close(&mut self) {
            self.0 += 1;
        }
    }

    fn dummy_quality() -> QualityReport {
        QualityReport {
            iou: 0.90,
            dice: 0.94,
            chamfer_kage: 0.12,
            max_missing_blob: 2,
            max_extra_blob: 2,
            cc_diff: 0,
            topology: Default::default(),
            landmarks: Default::default(),
            connectivity: Default::default(),
            stroke_count: 2,
            component_count: 1,
            tiny_stroke_count: 0,
            structural_score: 0.95,
            composite_score: 0.92,
            status: TriageStatus::HighConfidence,
        }
    }

    #[test]
    fn new_draft_cannot_buy_a_broken_counter_or_flatten_components_with_higher_iou() {
        let base = dummy_quality();
        let mut other = base.clone();
        other.iou += 0.01;
        other.composite_score += 0.01;
        assert!(prefer_draft(&base, &other));
        other.topology.opened_counters = 1;
        assert!(!prefer_draft(&base, &other));
        other.topology.opened_counters = 0;
        other.status = TriageStatus::NeedsReview;
        assert!(!prefer_draft(&base, &other));
        other.status = TriageStatus::HighConfidence;
        other.component_count = 0;
        assert!(!prefer_draft(&base, &other));
        let mut broken = base;
        broken.topology.missing_marks = 1;
        assert!(prefer_draft(&broken, &other));
    }

    #[test]
    fn parse_provisional_codepoint_handles_u_plus_and_plane16() {
        assert_eq!(
            parse_provisional_codepoint("U+10030B"),
            char::from_u32(0x10030B)
        );
        assert_eq!(
            parse_provisional_codepoint("u+5b57"),
            char::from_u32(0x5B57)
        );
        assert_eq!(
            parse_provisional_codepoint("0x10030F"),
            char::from_u32(0x10030F)
        );
        assert_eq!(parse_provisional_codepoint(""), None);
        assert_eq!(parse_provisional_codepoint("U+D800"), None);
    }

    #[test]
    fn export_bundle_compiles_valid_mincho_v2_ttf_and_parses_with_ttf_parser() {
        let mut store = MemoryGlyphStore::new();
        store.insert("u4e00", "1:0:2:20:100:180:100");

        let rec_direct = SavedDraftRecord {
            id: "GJ000557".into(),
            figure_name: Some("GJ000557".into()),
            provisional_codepoint_hex: Some("U+10030B".into()),
            script_hint: ScriptHint::Kanji,
            kage: "1:0:2:20:60:180:60$1:32:7:100:25:100:180".into(),
            reviewer_status: "approved".into(),
            note: None,
            quality: dummy_quality(),
            source_reference: None,
            strategy: Some("whole_glyph_edit".into()),
            candidates: Vec::new(),
        };
        let rec_comp = SavedDraftRecord {
            id: "GJ000559".into(),
            figure_name: Some("GJ000559".into()),
            provisional_codepoint_hex: Some("U+10030F".into()),
            script_hint: ScriptHint::Kanji,
            kage: "99:0:0:20:20:180:180:u4e00$1:32:0:100:20:100:180".into(),
            reviewer_status: "approved".into(),
            note: None,
            quality: dummy_quality(),
            source_reference: None,
            strategy: Some("component_compose".into()),
            candidates: Vec::new(),
        };

        let drafts = vec![rec_direct.clone(), rec_comp.clone()];
        let bundle = crate::server::collect_export_bundle(&drafts, &store, "approved");
        assert_eq!(bundle.exported_count, 2);
        assert_eq!(bundle.dependency_count, 1);

        let mut by_gw = HashMap::new();
        by_gw.insert("jgj-000557".to_string(), &rec_direct);
        by_gw.insert("jgj-000559".to_string(), &rec_comp);

        let out_path = std::env::temp_dir().join("moji_phase4_test_mincho_v2.ttf");
        let _ = std::fs::remove_file(&out_path);
        let summary = build_bundle_ttf(&bundle, &by_gw, &store, None, &out_path).unwrap();
        assert_eq!(summary.compiled_glyphs, 2);
        assert_eq!(summary.skipped_glyphs, 0);
        assert!(summary.verified_by_ttf_parser);

        let bytes = std::fs::read(&out_path).unwrap();
        let face = ttf_parser::Face::parse(&bytes, 0).unwrap();
        for cp in [0x10030Bu32, 0x10030Fu32] {
            let ch = char::from_u32(cp).unwrap();
            let gid = face
                .glyph_index(ch)
                .expect("expected Plane-16 glyph in cmap");
            assert_ne!(gid.0, 0);
            let mut ops = CountOutlineOps(0);
            assert!(face.outline_glyph(gid, &mut ops).is_some());
            assert!(ops.0 > 0);
        }
        let _ = std::fs::remove_file(&out_path);
    }

    #[test]
    fn export_showcase_no_ref_png_and_zero_candidates_omits_blobs() {
        let mut store = MemoryGlyphStore::new();
        store.insert("u4e00", "1:0:2:20:100:180:100");
        let rec = SavedDraftRecord {
            id: "GJ000559".into(),
            figure_name: Some("GJ000559".into()),
            provisional_codepoint_hex: Some("U+10030F".into()),
            script_hint: ScriptHint::Kanji,
            kage: "99:0:0:20:20:180:180:u4e00".into(),
            reviewer_status: "high_confidence".into(),
            note: None,
            quality: dummy_quality(),
            source_reference: Some("u4e00".into()),
            strategy: Some("whole_glyph_edit".into()),
            candidates: vec![DerivedCandidate {
                strategy: moji_kage_ai::DerivationStrategy::WholeGlyphEdit,
                kage: "1:0:2:20:100:180:100".into(),
                source_reference: Some("u4e00".into()),
                quality: dummy_quality(),
            }],
        };
        let entry = GjAuditEntry {
            figure_name: "GJ000559".into(),
            glyphwiki_name: "jgj-000559".into(),
            provisional_codepoint: 0x10030F,
            provisional_codepoint_hex: "U+10030F".into(),
            repertoire_pdf_page: 574,
            encoding_pdf_page: 7,
            status: moji_glyph_io::GjGlyphStatus::MissingInGlyphWiki,
            script_hint: ScriptHint::Kanji,
            curve_ratio: 0.91,
            contour_count: 2,
            ink_ratio: 0.12,
            existing_kage: None,
        };
        let pack =
            build_showcase_pack(&[rec], &[entry], None, &store, "Phase 6B Catalog", false, 0);
        assert_eq!(pack.items.len(), 1);
        assert!(pack.items[0].ref_png_data_url.is_empty());
        assert!(pack.items[0].candidates.is_empty());
        assert_eq!(
            pack.dependencies.get("u4e00").map(String::as_str),
            Some("1:0:2:20:100:180:100")
        );
    }
}
