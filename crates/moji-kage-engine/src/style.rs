use serde::{Deserialize, Serialize};

use crate::params::MinchoParams;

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
    /// Typographic parameters used when rendering in `FontStyle::Mincho`.
    pub mincho: MinchoParams,
    /// Uniform half-width for Gothic strokes.
    pub gothic_half_width: f64,
    /// Wireframe stroke half-width when rasterized or exported as SVG fills.
    pub wireframe_half_width: f64,
}

impl StyleParams {
    pub fn mincho() -> Self {
        Self {
            style: FontStyle::Mincho,
            mincho: MinchoParams::default(),
            gothic_half_width: 4.8,
            wireframe_half_width: 1.6,
        }
    }

    pub fn gothic() -> Self {
        Self {
            style: FontStyle::Gothic,
            mincho: MinchoParams::default(),
            gothic_half_width: 4.8,
            wireframe_half_width: 1.6,
        }
    }

    pub fn wireframe() -> Self {
        Self {
            style: FontStyle::Wireframe,
            mincho: MinchoParams::default(),
            gothic_half_width: 4.8,
            wireframe_half_width: 1.6,
        }
    }

    pub fn for_style(style: FontStyle) -> Self {
        match style {
            FontStyle::Mincho => Self::mincho(),
            FontStyle::Gothic => Self::gothic(),
            FontStyle::Wireframe => Self::wireframe(),
        }
    }
}
