use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize, Default)]
pub enum FontStyle {
    #[default]
    Mincho,
    Gothic,
    Wireframe,
}

impl FontStyle {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Mincho => "mincho",
            Self::Gothic => "gothic",
            Self::Wireframe => "wireframe",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct StyleParams {
    pub style: FontStyle,
    /// Half-width for horizontal strokes in Mincho (full width ~ 2 * min_half_h).
    pub min_half_h: f32,
    /// Half-width for vertical strokes in Mincho (full width ~ 2 * min_half_v).
    pub min_half_v: f32,
    /// Uniform half-width for Gothic strokes.
    pub gothic_half_width: f32,
    /// Wireframe stroke half-width when rasterized/exported.
    pub wireframe_half_width: f32,
    /// Scale multiplier for Mincho uroko triangles and entry serifs.
    pub serif_scale: f32,
}

impl StyleParams {
    pub const fn mincho() -> Self {
        Self {
            style: FontStyle::Mincho,
            min_half_h: 2.35,
            min_half_v: 5.65,
            gothic_half_width: 4.8,
            wireframe_half_width: 1.6,
            serif_scale: 1.0,
        }
    }

    pub const fn gothic() -> Self {
        Self {
            style: FontStyle::Gothic,
            min_half_h: 4.8,
            min_half_v: 4.8,
            gothic_half_width: 4.8,
            wireframe_half_width: 1.6,
            serif_scale: 0.0,
        }
    }

    pub const fn wireframe() -> Self {
        Self {
            style: FontStyle::Wireframe,
            min_half_h: 1.6,
            min_half_v: 1.6,
            gothic_half_width: 1.6,
            wireframe_half_width: 1.6,
            serif_scale: 0.0,
        }
    }

    pub const fn for_style(style: FontStyle) -> Self {
        match style {
            FontStyle::Mincho => Self::mincho(),
            FontStyle::Gothic => Self::gothic(),
            FontStyle::Wireframe => Self::wireframe(),
        }
    }
}
