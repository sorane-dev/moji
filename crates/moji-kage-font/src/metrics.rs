use serde::{Deserialize, Serialize};

/// OpenType design metrics for CJK fonts generated from KAGE 200x200 space.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct FontMetrics {
    pub units_per_em: u16,
    pub ascender: i16,
    pub descender: i16,
    pub line_gap: i16,
    pub default_advance_width: u16,
    pub default_advance_height: u16,
}

impl Default for FontMetrics {
    fn default() -> Self {
        Self {
            units_per_em: 2048,
            ascender: 1802,
            descender: -246,
            line_gap: 0,
            default_advance_width: 2048,
            default_advance_height: 2048,
        }
    }
}

impl FontMetrics {
    /// Standard 1000-UPEM OpenType/CFF vertical and advance metrics (`880` / `-120`).
    pub fn cff_default() -> Self {
        Self {
            units_per_em: 1000,
            ascender: 880,
            descender: -120,
            line_gap: 0,
            default_advance_width: 1000,
            default_advance_height: 1000,
        }
    }
}

impl FontMetrics {
    /// Convert a KAGE `[0, 200]` y-down point to font EM y-up coordinates.
    #[inline]
    pub fn kage_to_em(&self, x_kage: f64, y_kage: f64) -> kurbo::Point {
        let s = f64::from(self.units_per_em) / 200.0;
        kurbo::Point::new(x_kage * s, f64::from(self.ascender) - y_kage * s)
    }
}
