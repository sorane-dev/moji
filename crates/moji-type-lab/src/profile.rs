//! A compact, continuous reference style estimated from the same sixteen
//! characters for every typeface. Neither names nor font indices are features.
use crate::{
    expand, jp_name,
    measure::{Metrics, axis, quantile, reference, stroke_measures},
};
use kurbo::BezPath;
use moji_kage_engine::{StyleParams, render_styled_strokes};
use moji_kage_format::{ExpandResult, GlyphStore};
use serde::{Deserialize, Serialize};
use ttf_parser::Face;

pub const PROBES: &str = "一三川井口日中土大山青春海朝語機";

#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Profile {
    pub mincho: bool,
    pub horizontal: f32,
    pub vertical: f32,
    pub uroko: f32,
    /// Common scale and translation, estimated once for the whole set.
    pub frame: [f32; 4],
    /// Ink of sparse and dense examples, then residual spread and counter spacing.
    pub texture: [f32; 6],
    /// Median log width ratio per station (dot, left and right sweep).
    #[serde(default)]
    pub brush: [f32; 9],
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub calibration: Option<crate::calibration::Calibration>,
}

pub fn standard(glyph: &ExpandResult, params: StyleParams) -> BezPath {
    let rendered = render_styled_strokes(&glyph.strokes, &glyph.source_entry_indices, params);
    let mut path = BezPath::new();
    for stroke in rendered.strokes {
        path.extend(stroke.outline);
    }
    path
}

impl Profile {
    /// Reject malformed profiles before any divisions or rasterization.
    pub fn check(&self) -> Result<(), String> {
        if !(1.0..=30.).contains(&self.horizontal)
            || !(1.0..=30.).contains(&self.vertical)
            || !(0.0..=24.).contains(&self.uroko)
            || self.frame[..2].iter().any(|x| !(0.8..=1.2).contains(x))
            || self.frame[2..].iter().any(|x| !(-11.0..=11.).contains(x))
            || self.calibration.is_some_and(|c| !c.valid())
            || self.brush.iter().any(|x| !(-1.0..=1.).contains(x))
            || self.texture.iter().any(|x| !(-30.0..=30.).contains(x))
        {
            return Err(
                "書体の採寸値が範囲外です。漢字の揃った標準的な書体をお試しください".into(),
            );
        }
        Ok(())
    }

    pub fn sample(db: &impl GlyphStore, font: &Face<'_>, mincho: bool) -> Result<Self, String> {
        let mut widths = [vec![], vec![]];
        let mut tips = vec![];
        let mut pairs = vec![];
        let mut masks = vec![];
        for ch in PROBES.chars() {
            let key = jp_name(db, ch).ok_or_else(|| format!("採寸用の骨格がありません {ch}"))?;
            let glyph = expand(db, db.get(&key).unwrap())?;
            let img = reference(font, ch).ok_or_else(|| format!("採寸用の字がありません {ch}"))?;
            for s in &glyph.strokes {
                let [w, tip] = stroke_measures(&img, s);
                if let Some(a) = axis(s)
                    && (1.0..26.).contains(&w)
                {
                    widths[a].push(w);
                }
                if "一三".contains(ch) && tip > 1. {
                    tips.push(tip);
                }
            }
            pairs.push((glyph, Metrics::measure(&img)));
            masks.push(img);
        }
        let mut profile = Self {
            mincho,
            horizontal: quantile(&mut widths[0], 0.5).ok_or("横画を採寸できません")?,
            vertical: quantile(&mut widths[1], 0.5).ok_or("縦画を採寸できません")?,
            uroko: if mincho {
                quantile(&mut tips, 0.5).unwrap_or(10.)
            } else {
                0.
            },
            frame: [1., 1., 0., 0.],
            texture: [0.; 6],
            brush: [0.; 9],
            calibration: None,
        };
        let mut frame = [0.; 4];
        let mut n = [0.; 2];
        // Do not let a single short or very narrow component dominate the em.
        for (g, r) in &pairs {
            let b = Metrics::of(&standard(g, profile.params()));
            for k in 0..2 {
                if b.span[k] > 65. {
                    frame[k] += (r.span[k] / b.span[k]).clamp(0.85, 1.15);
                    frame[k + 2] += (r.center[k] - b.center[k]).clamp(-10., 10.);
                    n[k] += 1.;
                }
            }
        }
        profile.frame = std::array::from_fn(|i| frame[i] / n[i % 2]);
        for (i, (g, r)) in pairs.iter().enumerate() {
            let b = Metrics::of(&standard(g, profile.params()));
            profile.texture[usize::from(i >= 8)] += (r.ink / b.ink.max(0.1)).ln() / 8.;
            for k in 0..2 {
                profile.texture[k + 2] += (r.spread[k] - b.spread[k]) / 16.;
                if r.gap[k] > 0. && b.gap[k] > 0. {
                    profile.texture[k + 4] += (r.gap[k] - b.gap[k]).clamp(-12., 12.) / 16.;
                }
            }
        }
        let mut stats: [Vec<f32>; 9] = std::array::from_fn(|_| vec![]);
        for ((g, r), img) in pairs.iter().zip(&masks) {
            let prior = moji_kage_engine::rasterize_path_u8(&standard(g, profile.params()), 200);
            let base = Metrics::measure(&prior);
            let obs = crate::nib::observations(g, profile, base, *r, &prior, img);
            for (s, widths) in g.strokes.iter().zip(obs) {
                if let Some(role) = crate::nib::role(s) {
                    for (k, w) in widths.into_iter().enumerate() {
                        if w > 0. {
                            stats[3 * role + k].push(w.ln());
                        }
                    }
                }
            }
        }
        profile.brush = stats.map(|mut values| quantile(&mut values, 0.5).unwrap_or(0.));
        profile.check()?;
        Ok(profile)
    }

    pub fn params(&self) -> StyleParams {
        let [sx, sy, x, y] = self.frame.map(f64::from);
        let h = self.horizontal as f64 * 0.5;
        let v = self.vertical as f64 * 0.5;
        if self.mincho {
            let mut style = StyleParams::mincho();
            let p = &mut style.mincho;
            p.scale_x *= sx;
            p.scale_y *= sy;
            p.offset_x += x;
            p.offset_y += y;
            let factor = v / (p.vert_half_w * p.scale_x);
            p.vert_half_w = v / p.scale_x;
            p.horiz_half_w = h / p.scale_y;
            p.curve_half_w *= factor;
            p.right_sweep_max_w *= factor;
            p.right_sweep_start_w *= factor;
            p.dot_start_w *= factor;
            p.dot_end_w *= factor;
            p.uroko_h = self.uroko as f64 / p.scale_y;
            p.uroko_w = p.uroko_h * 2.13;
            style
        } else {
            let mut style = StyleParams::gothic();
            let p = &mut style.gothic;
            p.scale_x *= sx;
            p.scale_y *= sy;
            p.offset_x += x;
            p.offset_y += y;
            p.vert_half_w = v / p.scale_x;
            p.horiz_half_w = h / p.scale_y;
            p.curve_half_w = (p.vert_half_w + p.horiz_half_w) * 0.5;
            style
        }
    }
}
