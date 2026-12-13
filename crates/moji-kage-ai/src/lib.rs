#[cfg(feature = "native")]
pub mod deriver;
pub mod eval;
#[cfg(feature = "native")]
pub mod index;
#[cfg(feature = "burn-ml")]
pub mod neural;
pub mod optimizer;
mod landmarks;
mod ranker;
mod reconstruct;
mod repair;
pub mod skeleton_trace;
#[cfg(feature = "native")]
pub mod strategies;
mod topology;

#[cfg(feature = "native")]
pub use deriver::{DerivationResult, HybridKageDeriver};
pub use eval::{
    compute_diff_rgba, count_tiny_strokes, evaluate_kage, evaluate_rendered_128,
    evaluate_rendered_128_detailed, QualityReport, TriageStatus,
};
#[cfg(feature = "native")]
pub use index::{
    classify_glyphwiki_name, compute_descriptor_64, merge_approved_into_dataset, quantize_unit_emb,
    GlyphCategory, GlyphIndex, IndexEntry, IndexSearchHit,
};
pub use optimizer::{optimize_kage, polish_final_mincho_v2, OptimizeConfig};
pub use landmarks::{Connectivity, LandmarkErrors};
pub use ranker::ReviewRanker;
pub use reconstruct::reconstruct;
pub use skeleton_trace::{
    derive_skeleton_candidates, effective_script_hint, extract_strokes_from_features,
    extract_strokes_from_mask, fill_residual_holes, refine_connected_endpoints,
    trace_target_to_kage, trace_target_with_hint,
};
#[cfg(feature = "native")]
pub use strategies::{fit_component_box_to_region, DerivationStrategy, DerivedCandidate};
pub use topology::Topology;
