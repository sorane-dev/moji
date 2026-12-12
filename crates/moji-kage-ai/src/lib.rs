#[cfg(feature = "native")]
pub mod deriver;
pub mod eval;
#[cfg(feature = "native")]
pub mod index;
#[cfg(feature = "burn-ml")]
pub mod neural;
pub mod optimizer;
pub mod skeleton_trace;
#[cfg(feature = "native")]
pub mod strategies;

#[cfg(feature = "native")]
pub use deriver::{DerivationResult, HybridKageDeriver};
pub use eval::{
    compute_diff_rgba, count_tiny_strokes, evaluate_kage, evaluate_rendered_128,
    evaluate_rendered_128_detailed, QualityReport, TriageStatus,
};
#[cfg(feature = "native")]
pub use index::{
    classify_glyphwiki_name, compute_descriptor_64, quantize_unit_emb, GlyphCategory, GlyphIndex,
    IndexEntry, IndexSearchHit,
};
pub use optimizer::{optimize_kage, OptimizeConfig};
pub use skeleton_trace::{
    effective_script_hint, extract_strokes_from_features, extract_strokes_from_mask,
    trace_target_to_kage, trace_target_with_hint,
};
#[cfg(feature = "native")]
pub use strategies::{DerivationStrategy, DerivedCandidate};
