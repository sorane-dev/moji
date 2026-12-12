pub mod error;
pub mod font;
#[cfg(feature = "native-io")]
pub mod gj;
#[cfg(feature = "native-io")]
pub mod glyphwiki;
pub mod raster_input;
pub mod target;

pub use error::GlyphIoError;
pub use font::{
    extract_font_glyph_by_codepoint, extract_font_glyph_by_codepoint_opts,
    extract_font_glyph_by_id, extract_font_glyph_by_id_opts, list_font_codepoints, FontAlignMode,
    FontGlyphCatalogEntry,
};
#[cfg(feature = "native-io")]
pub use gj::{
    audit_missing_gj, extract_acgjm_ttf_from_zip, gj_to_glyphwiki_name, load_gj_codes_csv,
    load_missing_gj_jsonl, write_audit_outputs, GjAuditEntry, GjAuditReport, GjCodeEntry,
    GjGlyphStatus,
};
#[cfg(feature = "native-io")]
pub use glyphwiki::{is_non_empty_kage, load_glyphwiki_dump, parse_glyphwiki_reader, GlyphWikiDataset};
pub use raster_input::load_image_bytes;
pub use target::{
    build_target_glyph, compute_orientation_field, compute_signed_distance, connected_components,
    downsample_ink_half, edt_2d, encode_ink_to_png_data_url, extract_features_from_ink,
    largest_blob_area, normalize_points_to_kage, zhang_suen_thinning, GlyphFeatures, ScriptHint,
    TargetGlyph,
};
