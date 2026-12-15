pub mod audit;
pub mod corpus;
pub mod eval;
pub mod optimize;

use std::collections::BTreeMap;

use moji_kage_engine::GothicParams;
use moji_kage_format::ExpandedStroke;
use serde::{Deserialize, Serialize};

use crate::metrics::{AggregateSummary, GapCause, IvsPairResult};

pub use audit::{run_gothic_audit, run_gothic_audit_with_catalog};
pub use corpus::{build_gothic_corpus, resolve_jp_kage_name};
pub use eval::{evaluate_gothic_corpus, write_gothic_eval_outputs};
pub use optimize::tune_gothic_params;

#[derive(Clone)]
pub struct GothicCorpusEntry {
    pub id: String,
    pub ref_name: String,
    pub stratum: String,
    pub split: String,
    pub label: String,
    pub strokes: Vec<ExpandedStroke>,
    pub stroke_count: usize,
    pub is_kana: bool,
    pub has_quad: bool,
    pub has_bend_otsu: bool,
    pub has_cubic: bool,
    pub has_vert_sweep: bool,
    pub ref_128: Vec<u8>,
    pub ref_24: Vec<u8>,
}

#[derive(Clone)]
pub struct GothicIvsPair {
    pub base_char: String,
    pub glyph_a: String,
    pub glyph_b: String,
    pub strokes_a: Vec<ExpandedStroke>,
    pub strokes_b: Vec<ExpandedStroke>,
    pub ref_a_128: Vec<u8>,
    pub ref_b_128: Vec<u8>,
}

pub struct GothicCorpus {
    pub entries: Vec<GothicCorpusEntry>,
    pub ivs_pairs: Vec<GothicIvsPair>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GothicGlyphEval {
    pub id: String,
    pub ref_name: String,
    pub stratum: String,
    pub split: String,
    pub label: String,
    pub stroke_count: usize,
    pub is_kana: bool,
    pub has_quad: bool,
    pub has_bend_otsu: bool,
    pub has_cubic: bool,
    pub has_vert_sweep: bool,
    pub iou: f64,
    pub soft_iou: f64,
    pub aligned_iou: f64,
    pub chamfer_px: f64,
    pub hausdorff95_px: f64,
    pub ssim: f64,
    pub ink_gen: f64,
    pub ink_ref: f64,
    pub ink_diff: f64,
    pub centroid_dx: f64,
    pub centroid_dy: f64,
    pub bbox_dw: f64,
    pub bbox_dh: f64,
    pub counters_gen_128: usize,
    pub counters_ref_128: usize,
    pub counters_gen_24: usize,
    pub counters_ref_24: usize,
    pub counter_preservation: f64,
    pub gap_cause: GapCause,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GothicEvalReport {
    pub overall: AggregateSummary,
    pub tuning: AggregateSummary,
    pub holdout: AggregateSummary,
    pub specimens: AggregateSummary,
    pub kana: AggregateSummary,
    pub kana_tuning: AggregateSummary,
    pub kana_holdout: AggregateSummary,
    pub kanji_tuning: AggregateSummary,
    pub kanji_holdout: AggregateSummary,
    pub by_bucket: BTreeMap<String, AggregateSummary>,
    pub ivs_pairs: Vec<IvsPairResult>,
    pub ivs_preservation_rate: f64,
    pub items: Vec<GothicGlyphEval>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GothicTuneProvenance {
    pub dump_path: String,
    pub dump_sha256: String,
    pub ref_font_path: String,
    pub ref_font_sha256: String,
    pub tuning_glyphs: usize,
    pub holdout_glyphs: usize,
    pub kana_tuning_glyphs: usize,
    pub kana_holdout_glyphs: usize,
    pub scope: String,
    pub rounds: usize,
    pub objective_before: f64,
    pub objective_after: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GothicTuneResult {
    pub initial_params: GothicParams,
    pub tuned_params: GothicParams,
    pub provenance: GothicTuneProvenance,
    pub before: GothicEvalReport,
    pub after: GothicEvalReport,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GothicCoverageSummary {
    pub source: String,
    pub cmap_cps: usize,
    pub ivs_mappings: usize,
    pub distinct_reachable_gids: usize,
    pub matched_total: usize,
    pub evaluated: usize,
    pub ref_empty: usize,
    pub kage_empty: usize,
    pub with_missing_refs: usize,
    pub unmatched: usize,
    pub match_kind_counts: BTreeMap<String, usize>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GothicAiGjIntrinsicSummary {
    pub total_targets: usize,
    pub clean_rendered: usize,
    pub kage_empty: usize,
    pub with_missing_refs: usize,
    pub with_oob_coords: usize,
    pub non_finite_or_empty_path: usize,
    pub mean_ink: f64,
    pub p95_ink: f64,
    pub max_ink: f64,
    pub over_dark_count: usize,
    pub dense_count: usize,
    pub dense_mean_ink: f64,
    pub counters_128_nonzero: usize,
    pub counters_24_retained: usize,
    pub counter_24_retention_rate: f64,
    pub zero_counter_128_when_ref_nonzero: usize,
    pub counter_loss_ge2_count: usize,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GothicIntrinsicAuditSummary {
    pub total_targets: usize,
    pub clean_rendered: usize,
    pub kage_empty: usize,
    pub with_missing_refs: usize,
    pub truncated_depth: usize,
    pub with_oob_coords: usize,
    pub non_finite_or_empty_path: usize,
    pub mean_ink: f64,
    pub p95_ink: f64,
    pub max_ink: f64,
    pub over_dark_count: usize,
    pub dense_count: usize,
    pub dense_mean_ink: f64,
    pub counters_128_nonzero: usize,
    pub counters_24_retained: usize,
    pub counter_24_retention_rate: f64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ai_gj_summary: Option<GothicAiGjIntrinsicSummary>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GothicAuditReport {
    pub tier1_coverage: GothicCoverageSummary,
    pub tier1_overall: AggregateSummary,
    pub tier1_kanji: AggregateSummary,
    pub tier1_kana: AggregateSummary,
    pub tier1_high_density: AggregateSummary,
    pub tier1_nonkanji: AggregateSummary,
    pub tier1_fullwidth_all: AggregateSummary,
    pub tier2_intrinsic: Option<GothicIntrinsicAuditSummary>,
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::raster::rasterize_kage_path;
    use moji_kage_engine::{GothicRenderOptions, render_gothic_strokes};
    use moji_kage_format::{MemoryGlyphStore, expand_glyph};

    #[test]
    fn resolve_jp_kage_name_prefers_j_variant_then_base() {
        let mut store = MemoryGlyphStore::new();
        store.insert("u6f22", "1:0:0:40:40:160:40");
        store.insert("u6f22-j", "1:0:0:42:42:158:42");
        store.insert("u3042", "7:0:7:60:40:60:90:50:150");

        assert_eq!(
            resolve_jp_kage_name(&store, '漢'),
            Some("u6f22-j".to_string())
        );
        assert_eq!(
            resolve_jp_kage_name(&store, 'あ'),
            Some("u3042".to_string())
        );
        assert_eq!(resolve_jp_kage_name(&store, '字'), None);
    }

    #[test]
    fn gothic_corpus_eval_scores_identical_mouth_high_and_detects_counters() {
        let mut store = MemoryGlyphStore::new();
        store.insert(
            "u53e3-j",
            "1:12:13:42:46:42:154$1:2:2:42:46:158:46$1:22:23:158:46:158:154$1:2:2:42:154:158:154",
        );
        let entry = GothicCorpusEntry {
            id: "u53e3-j".into(),
            ref_name: "U+53E3".into(),
            stratum: "low".into(),
            split: "tuning".into(),
            label: "口".into(),
            strokes: expand_glyph(&store, "u53e3-j", 12).strokes,
            stroke_count: 4,
            is_kana: false,
            has_quad: false,
            has_bend_otsu: false,
            has_cubic: false,
            has_vert_sweep: false,
            ref_128: {
                let p = render_gothic_strokes(
                    &expand_glyph(&store, "u53e3-j", 12).strokes,
                    &GothicRenderOptions::default(),
                )
                .unwrap();
                rasterize_kage_path(&p, 128)
            },
            ref_24: {
                let p = render_gothic_strokes(
                    &expand_glyph(&store, "u53e3-j", 12).strokes,
                    &GothicRenderOptions::default(),
                )
                .unwrap();
                rasterize_kage_path(&p, 24)
            },
        };
        let corpus = GothicCorpus {
            entries: vec![entry],
            ivs_pairs: Vec::new(),
        };
        let rep = evaluate_gothic_corpus(&corpus, &GothicParams::default(), false);
        assert_eq!(rep.tuning.count, 1);
        assert!((rep.tuning.mean_iou - 1.0).abs() < 1e-6);
        assert_eq!(rep.items[0].counters_gen_128, 1);
        assert_eq!(rep.items[0].counters_gen_24, 1);
    }

    #[test]
    fn catalog_gothic_mask_renders_doc_glyph() {
        let mut store = MemoryGlyphStore::new();
        store.insert(
            "u53e3-ai",
            "1:12:13:42.5:46.5:42.5:153.5$1:2:2:42.5:46.5:157.5:46.5$1:22:23:157.5:46.5:157.5:153.5$1:2:2:42.5:153.5:157.5:153.5",
        );
        let m128 = crate::audit::catalog_gothic_mask(
            &store,
            "u53e3-ai",
            moji_kage_engine::GothicParams::default(),
            128,
        )
        .expect("mask rendered");
        assert_eq!(m128.len(), 128 * 128);
        assert!(m128.iter().any(|&v| v >= 128));
        let (ctrs, _) = crate::metrics::count_enclosed_counters(&m128, 128);
        assert_eq!(ctrs, 1);
    }

    #[test]
    fn gothic_ai_gj_summary_roundtrips_json() {
        let ai = GothicAiGjIntrinsicSummary {
            total_targets: 2706,
            clean_rendered: 2700,
            kage_empty: 0,
            with_missing_refs: 0,
            with_oob_coords: 6,
            non_finite_or_empty_path: 0,
            mean_ink: 0.24,
            p95_ink: 0.38,
            max_ink: 0.56,
            over_dark_count: 3,
            dense_count: 1500,
            dense_mean_ink: 0.29,
            counters_128_nonzero: 2500,
            counters_24_retained: 2400,
            counter_24_retention_rate: 0.96,
            zero_counter_128_when_ref_nonzero: 12,
            counter_loss_ge2_count: 45,
        };
        let v = serde_json::to_value(&ai).unwrap();
        let back: GothicAiGjIntrinsicSummary = serde_json::from_value(v).unwrap();
        assert_eq!(back.total_targets, 2706);
        assert_eq!(back.zero_counter_128_when_ref_nonzero, 12);
    }
}
