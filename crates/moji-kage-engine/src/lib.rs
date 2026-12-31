//! Clean-room cubic-Bezier KAGE glyph outline synthesizer.
//!
//! Renders expanded KAGE stroke primitives into closed `kurbo::BezPath` outlines
//! suitable for SVG export, rasterization, and OpenType/TrueType font compilation.

pub mod analyze;
pub mod aperture;
pub mod boolean;
pub mod brush;
pub mod finish;
pub(crate) mod geometry;
pub mod gothic;
pub mod mincho;
#[cfg(feature = "optical-weights")]
pub mod optical;
pub mod params;
#[cfg(feature = "optical-weights")]
mod preserve;
#[cfg(feature = "raster")]
pub mod raster;
pub mod ribbon;
pub mod style;
pub mod styled;
pub mod svg;
pub mod variable;

pub use analyze::{
    AnalyzedStroke, DensityConfig, GlyphTopology, analyze_strokes, analyze_strokes_with_density,
    analyze_strokes_with_global_thin, analyze_strokes_with_topology,
    analyze_strokes_with_topology_and_thin_override, classify_glyph_topology,
};
pub use boolean::{OutlineStats, inspect_outline, remove_overlaps, remove_overlaps_checked};
pub use gothic::{
    GothicRenderOptions, render_gothic_glyph, render_gothic_kage, render_gothic_strokes,
    render_gothic_strokes_for_source_entry, render_gothic_strokes_per_stroke,
};
pub use mincho::{
    RenderOptions, render_glyph, render_kage, render_strokes, render_strokes_for_source_entry,
    render_strokes_per_stroke,
};
pub use params::{GothicParamSpec, GothicParams, MinchoParams, ParamSpec};
#[cfg(feature = "raster")]
pub use raster::{
    StrokeRasterCache, iou_masks, rasterize_doc_glyph, rasterize_path_f32, rasterize_path_u8,
    rasterize_rendered, rasterize_rendered_strokes,
};
pub use style::{FontStyle, StyleParams};
pub use styled::{
    RenderedGlyph, RenderedStroke, centerline_to_svg_path, render_doc_glyph,
    render_expanded_doc_strokes, render_styled_strokes, rendered_to_svg, stroke_centerline,
    stroke_to_svg_path,
};
pub use svg::{to_svg_document, to_svg_path, write_svg_path};

use thiserror::Error;

#[derive(Debug, Error)]
pub enum EngineError {
    #[error("boolean overlap removal failed: {0}")]
    BooleanOp(String),
    #[error("invalid JSON parameters: {0}")]
    ParamsJson(#[from] serde_json::Error),
}
