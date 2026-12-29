//! Core domain types, query detection, charset bitmasks, license layers,
//! and Kangxi radical metadata for moji Kanji search.
//!
//! Pure Rust (`std` + `serde`) and `wasm32-unknown-unknown` compatible.

pub mod api;
pub mod charset;
pub mod charset_diagram;
pub mod detect;
pub mod diagnostics;
mod diagnostics_tables;
pub mod license;
pub mod radicals;
pub mod sql_validator;
