//! Clean-room KAGE data format parser, component expander, and GlyphWiki dump loader.

pub mod doc;
#[cfg(feature = "native-io")]
pub mod dump;
pub mod expand;
pub mod naturalness;
pub mod parser;
pub mod subst;
pub mod types;

use thiserror::Error;

#[cfg(feature = "native-io")]
pub use dump::{
    DumpRow, load_dump_file, load_dump_history, load_dump_reader, load_dump_with_history,
    populate_dump_history, populate_dump_history_for_refs, read_latest_dump, visit_dump_rows,
};
pub use expand::{
    ComponentLookup, ExpandResult, GlyphStore, MemoryGlyphStore, SubstitutionEvent, expand_glyph,
    expand_indexed_strokes, expand_kage, expand_strokes,
};
pub use naturalness::{
    DefectKind, DefectSeverity, NaturalnessReport, NaturalnessSummary, StrokeDefect,
    analyze_expanded_strokes, analyze_kage_doc,
};
pub use parser::parse_kage;
pub use subst::{
    AffectedGlyphEntry, PartSubstitutionConfig, PartSubstitutionProfile, PartSubstitutionRule,
    ProfileDiagnostic, ProfileValidationReport, ProfiledGlyphStore, ResolvedPartProfile,
    ResolvedVersionPair, RuleImpactEntry, SubstitutionConfigError, SubstitutionImpactBuilder,
    SubstitutionImpactSummary, VersionSelector, inspect_glyphs_with_profile, parse_glyph_ref,
    validate_profile,
};
pub use types::{
    EndpointCode, ExpandedStroke, FillShapeKind, HeadShape, Point2, Stroke, StrokeKind, TailShape,
    TransformKind,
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
