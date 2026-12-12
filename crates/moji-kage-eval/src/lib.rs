//! Reference-font fit/gap evaluator, gap attribution, visual diagnostics, and parameter tuning loop.

pub mod audit;
pub mod corpus;
pub mod gothic;
pub mod metrics;
pub mod optimize;
pub mod raster;
pub mod ref_font;
pub mod report;

use thiserror::Error;

pub use audit::{
    AuditCohortStats, AuditCoverageReport, AuditRow, AuditSummaryReport, FontCoverageSummary,
    run_full_audit, run_full_audit_with_ai_kinds,
};
pub use corpus::{Corpus, CorpusEntry, IvsPair, SourceSet, build_corpus};
pub use metrics::{
    AggregateSummary, EvalReport, GapCause, GlyphEval, IvsPairResult, evaluate_corpus,
};
pub use optimize::{TuneConfig, TuneProvenance, TuneResult, TuneScope, tune_params};
pub use raster::{rasterize_kage_path, render_contact_sheet};
pub use ref_font::RefFont;
pub use report::write_eval_outputs;

#[derive(Debug, Error)]
pub enum EvalError {
    #[error("I/O error: {0}")]
    Io(#[from] std::io::Error),
    #[error("ZIP archive error: {0}")]
    Zip(#[from] zip::result::ZipError),
    #[error("no .ttf file found inside archive {0}")]
    MissingTtfInZip(String),
    #[error("font read error: {0}")]
    FontRead(String),
    #[error("KAGE engine error: {0}")]
    Engine(#[from] moji_kage_engine::EngineError),
    #[error("format error: {0}")]
    Format(#[from] moji_kage_format::FormatError),
    #[error("JSON error: {0}")]
    Json(#[from] serde_json::Error),
    #[error("PNG encoding error: {0}")]
    Png(String),
}
