//! Pure-Rust OpenType/TrueType font builder for KAGE glyph outlines.
//!
//! Emits standard SFNT `.ttf` fonts via `write-fonts` with `cmap` Format 4/12/14 (IVS),
//! `post` v2.0 glyph names, and `vhea`/`vmtx` vertical metrics.

pub mod builder;
pub mod metrics;
pub mod outline;

pub use builder::{FontBuildOptions, GlyphEntry, IvsMapping, build_ttf};
pub use metrics::FontMetrics;
pub use outline::bezpath_to_simple_glyph;

use thiserror::Error;

#[derive(Debug, Error)]
pub enum FontBuildError {
    #[error("too many glyphs ({count}): TrueType maxp supports at most 65535 glyphs")]
    TooManyGlyphs { count: usize },
    #[error("glyph '{name}' failed outline conversion: {reason}")]
    InvalidGlyph { name: String, reason: String },
    #[error("cmap mapping conflict: {0}")]
    CmapConflict(String),
    #[error("font table compilation failed: {0}")]
    Build(String),
}
