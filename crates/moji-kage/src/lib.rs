pub mod model;
pub mod parser;
pub mod raster;
pub mod render;
pub mod resolver;
pub mod style;
pub mod svg;

pub use model::{
    ComponentRef, KageEntry, KageError, KageGlyph, KageStroke, Point, StrokeKind,
    TransformDirective, KAGE_CANVAS_SIZE,
};
pub use parser::{parse_kage, parse_kage_lossy};
pub use raster::{iou_masks, rasterize_glyph, rasterize_rendered_strokes, StrokeRasterCache};
pub use render::{render_expanded_strokes, render_glyph, RenderedGlyph, RenderedStroke};
pub use resolver::{
    expand_single_component, resolve_glyph, ComponentStore, ExpandedStroke, MemoryComponentStore,
};
pub use style::{FontStyle, StyleParams};
pub use svg::{centerline_to_svg_path, stroke_to_svg_path, to_svg};
