//! Clean-room cubic-Bezier KAGE glyph outline synthesizer.
//!
//! Renders expanded KAGE stroke primitives into closed `kurbo::BezPath` outlines
//! suitable for SVG export, rasterization, and OpenType/TrueType font compilation.

pub mod analyze;
pub mod boolean;
pub mod mincho;
pub mod params;
pub mod ribbon;
pub mod svg;

pub use analyze::{AnalyzedStroke, analyze_strokes};
pub use boolean::{OutlineStats, inspect_outline, remove_overlaps};
pub use mincho::{RenderOptions, render_glyph, render_kage, render_strokes};
pub use params::{MinchoParams, ParamSpec};
pub use svg::{to_svg_document, to_svg_path};

use thiserror::Error;

#[derive(Debug, Error)]
pub enum EngineError {
    #[error("boolean overlap removal failed: {0}")]
    BooleanOp(String),
    #[error("invalid JSON parameters: {0}")]
    ParamsJson(#[from] serde_json::Error),
}
