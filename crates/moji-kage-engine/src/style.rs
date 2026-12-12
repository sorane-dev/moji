use serde::{Deserialize, Serialize};

use crate::params::{GothicParams, MinchoParams};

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
#[serde(default)]
pub struct StyleParams {
    pub style: FontStyle,
    /// Typographic parameters used when rendering in `FontStyle::Mincho`.
    pub mincho: MinchoParams,
    /// Typographic parameters used when rendering in `FontStyle::Gothic`.
    pub gothic: GothicParams,
    /// Legacy uniform half-width kept for deserialization backwards compatibility.
    pub gothic_half_width: f64,
    /// Wireframe stroke half-width when rasterized or exported as SVG fills.
    pub wireframe_half_width: f64,
}

impl Default for StyleParams {
    fn default() -> Self {
        Self::mincho()
    }
}

impl StyleParams {
    pub fn mincho() -> Self {
        Self {
            style: FontStyle::Mincho,
            mincho: MinchoParams::default(),
            gothic: GothicParams::default(),
            gothic_half_width: 4.8,
            wireframe_half_width: 1.6,
        }
    }

    pub fn gothic() -> Self {
        Self {
            style: FontStyle::Gothic,
            mincho: MinchoParams::default(),
            gothic: GothicParams::default(),
            gothic_half_width: 4.8,
            wireframe_half_width: 1.6,
        }
    }

    pub fn wireframe() -> Self {
        Self {
            style: FontStyle::Wireframe,
            mincho: MinchoParams::default(),
            gothic: GothicParams::default(),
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
