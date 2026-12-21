pub mod canonicalize;
pub mod cross_style_repair;
#[cfg(feature = "native")]
pub mod deriver;
pub mod endpoint;
pub mod eval;
#[cfg(feature = "native")]
pub mod index;
mod landmarks;
#[cfg(feature = "burn-ml")]
pub mod neural;
pub mod optimizer;
mod ranker;
mod reconstruct;
mod repair;
pub mod skeleton_trace;
#[cfg(feature = "native")]
pub mod strategies;
mod topology;

pub use canonicalize::{
    KagePathologies, canonicalize_if_acceptable, canonicalize_kage_glyph, count_kage_pathologies,
    gothic_acute_and_valid, gothic_acute_and_valid_with_params, repair_stubborn_p0_with_repolish,
};
pub use cross_style_repair::{
    CrossStyleEval, CrossStyleRepairStats, accepts_cross_style_edit, count_enclosed_counters_128,
    detect_t_junction_gaps_detailed, evaluate_cross_style, evaluate_cross_style_with_params,
    is_better_cross_style, repair_cross_style_junctions_and_counters,
};
#[cfg(feature = "native")]
pub use deriver::{DerivationResult, HybridKageDeriver, effective_rank_score};
#[cfg(feature = "native")]
pub use eval::bunsen_production_style_params;
pub use eval::{
    QualityReport, TriageStatus, compute_diff_rgba, compute_local_worst_tile_error,
    count_tiny_strokes, evaluate_kage, evaluate_kage_with_params, evaluate_rendered_128,
    evaluate_rendered_128_detailed, evaluate_rendered_128_with_naturalness,
};
pub use moji_kage_format::{
    DefectKind, DefectSeverity, NaturalnessReport, NaturalnessSummary, StrokeDefect,
    analyze_expanded_strokes, analyze_kage_doc,
};
#[cfg(feature = "native")]
pub use index::{
    GlyphCategory, GlyphIndex, IndexEntry, IndexSearchHit, classify_glyphwiki_name,
    compute_descriptor_64, merge_approved_into_dataset, quantize_unit_emb,
};
pub use landmarks::{Connectivity, LandmarkErrors};
pub use optimizer::{OptimizeConfig, optimize_kage, polish_final_mincho_v2};
pub use ranker::ReviewRanker;
pub use reconstruct::reconstruct;
pub use skeleton_trace::{
    derive_skeleton_candidates, effective_script_hint, extract_strokes_from_features,
    extract_strokes_from_mask, fill_residual_holes, refine_connected_endpoints,
    trace_target_to_kage, trace_target_with_hint,
};
#[cfg(feature = "native")]
pub use strategies::{
    DerivationStrategy, DerivedCandidate, derive_clean_base_ref, derive_from_base_refs,
    fit_component_box_to_region, reabsorb_base_components,
};
pub use topology::{Topology, TopologyReference};
