//! Contextual Mincho terminal design. All source positions, shape codes
//! and reference edges belong to the unchanged KAGE definition.
pub mod cues;
#[cfg(feature = "ink-models")]
pub mod crossbar;
pub mod cut;
mod decode;
pub mod enclosure;
#[cfg(feature = "ink-models")]
pub mod feet;
pub use decode::{Mode, Pen};
mod guard;
mod layout;
mod release;
pub use guard::Decision;
pub use layout::Mark;
#[cfg(feature = "raster")]
mod paper;

#[cfg(feature = "ink-models")]
pub const BOOK: &[u8] = include_bytes!("book.json");
#[cfg(feature = "ink-models")]
pub const WIDE: &[u8] = include_bytes!("wide.json");
