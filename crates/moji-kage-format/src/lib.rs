//! Clean-room KAGE data format parser, component expander, and GlyphWiki dump loader.

pub mod dump;
pub mod expand;
pub mod parser;
pub mod types;

use thiserror::Error;

pub use dump::{load_dump_file, load_dump_reader};
pub use expand::{ExpandResult, GlyphStore, MemoryGlyphStore, expand_glyph, expand_kage};
pub use parser::parse_kage;
pub use types::{
    EndpointCode, ExpandedStroke, HeadShape, Point2, Stroke, StrokeKind, TailShape, TransformKind,
};

#[derive(Debug, Error)]
pub enum FormatError {
    #[error("I/O error: {0}")]
    Io(#[from] std::io::Error),
    #[error("dump archive does not contain dump_newest_only.txt")]
    MissingDumpEntry,
    #[error("unsupported dump file format: {0}")]
    UnsupportedFormat(String),
}
