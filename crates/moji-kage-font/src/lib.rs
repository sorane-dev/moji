//! Pure-Rust OpenType (`glyf` TTF & `CFF ` OTF) font builder for KAGE glyph outlines.
//!
//! Emits standard SFNT `.ttf` / `.otf` fonts via `write-fonts` with `cmap` Format 4/12/14 (IVS),
//! `post` v2.0 / `CFF` glyph names, `vhea`/`vmtx` vertical metrics, `VORG` (CFF/OTF), and `GSUB` `vert`.

pub mod builder;
pub mod cff;
pub mod cff2;
pub(crate) mod cff2_subr;
pub mod cff_hint;
pub(crate) mod cff_simplify;
pub(crate) mod cff_subr;
pub mod collection;
pub mod glyph_shard;
pub mod gpos;
pub mod gvar_builder;
pub mod metrics;
pub mod outline;
pub mod tt_hint;
pub mod variable;
#[cfg(feature = "verify")]
pub mod verify;
pub mod vertical;
pub mod woff2;

pub use builder::{
    FontBuildOptions, FontFormat, GlyphEntry, IvsMapping, build_font, build_otf,
    build_otf_with_retrace_trim, build_ttf, build_variable_font, compute_unicode_ranges,
};
pub use cff::{
    CffGlyphData, CffKeying, bezpath_to_cff_glyph, bezpath_to_cff_glyph_configured,
    bezpath_to_cff_glyph_with_hinting,
};
pub use cff2::build_variable_otf;
pub use cff_simplify::simplify_em_subpaths_synced;
pub use cff_hint::{CffFdKind, CffHinting, CffPrivateHintParams, classify_glyph_fd};
pub use collection::build_sfnt_collection;
pub use gpos::{
    ClassPairPosRule, ClassPairPosTable, GPOS_SCRIPT_TAGS, GposSpec, GposValue, PairPosAdjustment,
    SinglePosAdjustment, build_gpos_table,
};
pub use gvar_builder::build_variable_ttf;
pub use metrics::FontMetrics;
pub use outline::bezpath_to_simple_glyph;
pub use tt_hint::TrueTypeHinting;
pub use variable::{
    MasterRegion, NamedInstanceSpec, VariableFontSpec, VariableGlyphEntry, VariationAxisSpec,
};
#[cfg(feature = "verify")]
pub use verify::{
    CffFdPrivateSummary, CffHintingReport, CollectionVerificationReport, FontVerificationReport,
    GposTableReport, VariableFontReport, VerticalTableReport, verify_collection, verify_font,
    verify_font_with_gids, verify_ttf,
};
#[cfg(feature = "verify-raster")]
pub use verify::{
    RasterParityReport, verify_font_raster_parity, verify_font_raster_parity_by_gid,
    verify_ttf_raster_parity,
};
pub use vertical::VerticalSubstitution;
pub use woff2::{
    pack_woff2_uncompressed, pack_woff2_with_compressor, unpack_woff2_with_decompressor,
};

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
