//! Clean-room KAGE data format parser, component expander, and GlyphWiki dump loader.

pub mod doc;
#[cfg(feature = "native-io")]
pub mod dump;
pub mod expand;
pub mod parser;
pub mod types;

use thiserror::Error;

#[cfg(feature = "native-io")]
pub use dump::{
    DumpRow, load_dump_file, load_dump_history, load_dump_reader, load_dump_with_history,
    populate_dump_history, read_latest_dump, visit_dump_rows,
};
pub use expand::{
    ExpandResult, GlyphStore, MemoryGlyphStore, expand_glyph, expand_indexed_strokes, expand_kage,
    expand_strokes,
};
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
