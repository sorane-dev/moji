use thiserror::Error;

#[derive(Debug, Error)]
pub enum GlyphIoError {
    #[error("I/O error: {0}")]
    Io(#[from] std::io::Error),
    #[error("font parse error: {0}")]
    FontParse(String),
    #[error("image decode error: {0}")]
    Image(#[from] image::ImageError),
    #[error("glyph not found: {0}")]
    GlyphNotFound(String),
    #[error("invalid archive or CSV format: {0}")]
    Format(String),
}
