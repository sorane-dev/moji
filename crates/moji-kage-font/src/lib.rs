//! Pure-Rust OpenType (`glyf` TTF & `CFF ` OTF) font builder for KAGE glyph outlines.
//!
//! Emits standard SFNT `.ttf` / `.otf` fonts via `write-fonts` with `cmap` Format 4/12/14 (IVS),
//! `post` v2.0 / `CFF` glyph names, and `vhea`/`vmtx` vertical metrics.

pub mod builder;
pub mod cff;
pub mod cff_hint;
pub mod metrics;
pub mod outline;
pub mod tt_hint;
#[cfg(feature = "verify")]
pub mod verify;

pub use builder::{
    FontBuildOptions, FontFormat, GlyphEntry, IvsMapping, build_font, build_otf,
    build_otf_with_retrace_trim, build_ttf, compute_unicode_ranges,
};
pub use cff::{CffGlyphData, bezpath_to_cff_glyph, bezpath_to_cff_glyph_with_hinting};
pub use cff_hint::{CffHinting, CffPrivateHintParams};
pub use metrics::FontMetrics;
pub use outline::bezpath_to_simple_glyph;
pub use tt_hint::TrueTypeHinting;
#[cfg(feature = "verify")]
pub use verify::{CffHintingReport, FontVerificationReport, verify_font, verify_ttf};
#[cfg(feature = "verify-raster")]
pub use verify::{RasterParityReport, verify_font_raster_parity, verify_ttf_raster_parity};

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
