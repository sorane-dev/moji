//! In-context calibration. The whole face is allowed *one* correction,
//! estimated solely on the 16 reference characters. The output contains
//! numbers in the design space, no glyphs, IDs or images.
use crate::{
    draft::Proposal,
    expand,
    features::TARGET_SCALE,
    measure::{Metrics, reference},
    model::Designer,
    profile::{PROBES, Profile},
    proof::resolve,
};
use moji_kage_engine::StyleParams;
use moji_kage_format::GlyphStore;
use serde::{Deserialize, Serialize};
use ttf_parser::Face;

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct Calibration {
    /// Bias in units of TARGET_SCALE, estimated with shrinkage toward zero.
    pub correction: [f32; 9],
    /// Breadth / height of an open horizontal serif in 一.
    pub serif_aspect: f32,
    /// Width near the foot of the left sweep of 大 / nominal stem width.
    pub sweep_cut: f32,
    /// Top edge slope of the free vertical in 中.
    pub stem_slope: f32,
}

impl Calibration {
    pub fn valid(&self) -> bool {
        self.correction.iter().all(|x| (-1.0..=1.).contains(x))
            && (1.3..=3.).contains(&self.serif_aspect)
            && (0.08..=1.18).contains(&self.sweep_cut)
            && (0.0..=0.60).contains(&self.stem_slope)
    }

    /// Keep the calibration prior unchanged: the neural net was trained
    /// relative to that renderer. Only change the pen used for new outlines.
    pub fn apply(self, p: &mut StyleParams) {
        let m = &mut p.mincho;
        m.uroko_w = m.uroko_h * self.serif_aspect as f64;
        m.vert_head_extra_y = (2. * m.vert_half_w * self.stem_slope as f64 / 1.35).clamp(0.9, 5.);
        let g = &mut p.gothic;
        g.sweep_tip_w = (self.sweep_cut as f64 * 0.91).clamp(0.15, 1.05);
    }

    // Do not change the sharp, extended foot of a Mincho *right* sweep.
    pub fn left_sweep(self, vertical: f32) -> f64 {
        f64::from(vertical * (self.sweep_cut * 0.37 - 0.03)).max(0.4)
    }
}

// The bar of 一 is unobscured. Read the crest just above the straight edge.
// Fixed diagnostic characters avoid assigning a junction to the wrong stroke.
fn serif_aspect(pixels: &[u8]) -> Option<f32> {
    let top = |x: usize| (0..200).find(|&y| pixels[y * 200 + x] >= 128);
    let y = top(86)?;
    let peak = (105..200).filter_map(top).min()?;
    let height = y.checked_sub(peak)?;
    if !(4..=30).contains(&height) {
        return None;
    }
    let row = &pixels[(y - 2) * 200 + 105..(y - 1) * 200];
    let ink = |&a: &u8| a >= 128;
    let breadth = row.iter().rposition(ink)? - row.iter().position(ink)? + 2;
    Some((breadth as f32 / (height - 1) as f32).clamp(1.3, 3.))
}

// Integrate a 5-unit strip near the supporting line of 大 in the lower left.
// A broad Gothic cut and a pointed Mincho sweep differ even when their stems
// have identical weight. No paired outlines or fitted curves are needed.
fn sweep_cut(pixels: &[u8], v: f32) -> Option<f32> {
    let samples = || {
        pixels.iter().enumerate().filter_map(|(i, &a)| {
            let x = i % 200;
            let y = i / 200;
            (a != 0 && x < 90 && y > 90).then(|| {
                let d = (x as f32 - 0.65 * y as f32) / 1.0f32.hypot(0.65);
                (d, a)
            })
        })
    };
    let edge = samples()
        .filter_map(|(d, a)| (a >= 128).then_some(d))
        .reduce(f32::min)?;
    let mass: u32 = samples()
        .filter_map(|(d, a)| ((2.5..7.5).contains(&(d - edge))).then_some(a as u32))
        .sum();
    let ratio = mass as f32 / (255. * 5. * v);
    (0.05..=1.5)
        .contains(&ratio)
        .then_some(ratio.clamp(0.08, 1.18))
}

fn slope(pixels: &[u8]) -> Option<f32> {
    let row = &pixels[24 * 200 + 76..24 * 200 + 124];
    let dark = |&a: &u8| a >= 128;
    let l = row.iter().position(dark)? + 76;
    let r = row.iter().rposition(dark)? + 76;
    if !(4..=31).contains(&(r - l)) {
        return None;
    }
    let top = |x| {
        let y = (1..24).find(|&y| pixels[y * 200 + x] >= 128)?;
        Some(y as f32 + 1. - (pixels[y * 200 + x] as f32 + pixels[(y - 1) * 200 + x] as f32) / 255.)
    };
    let a = l + (r - l) / 4;
    let b = r - (r - l) / 4;
    Some(((top(b)? - top(a)?) / (b - a) as f32).clamp(0., 0.60))
}

fn shrink(deltas: &[f32]) -> f32 {
    if deltas.len() < 4 {
        return 0.;
    }
    let n = deltas.len() as f32;
    let mean = deltas.iter().sum::<f32>() / n;
    let noise = deltas.iter().map(|&x| (x - mean).powi(2)).sum::<f32>() / (n * (n - 1.));
    let strength = mean * mean / (mean * mean + 2. * noise + 0.03f32.powi(2));
    (mean * strength).clamp(-1., 1.)
}

impl Profile {
    /// Calibrate the signed, face-wide residuals against the same probe set.
    /// No target character is required. Even a font subset of 16 is sufficient.
    pub fn for_drafting(
        db: &impl GlyphStore,
        font: &Face<'_>,
        mincho: bool,
        net: &Designer,
    ) -> Result<Self, String> {
        let mut p = Self::sample(db, font, mincho)?;
        let mut c = Calibration {
            correction: [0.; 9],
            serif_aspect: 2.13,
            sweep_cut: if mincho { 0.25 } else { 0.95 },
            stem_slope: 0.20,
        };
        let mut errors: [Vec<f32>; 9] = std::array::from_fn(|_| vec![]);
        for (i, ch) in PROBES.chars().enumerate() {
            let g = expand(db, &resolve(db, ch)?.1)?;
            let img = reference(font, ch).ok_or_else(|| format!("採寸用の字がありません {ch}"))?;
            match ch {
                '一' if mincho => c.serif_aspect = serif_aspect(&img).unwrap_or(c.serif_aspect),
                '中' if mincho => c.stem_slope = slope(&img).unwrap_or(c.stem_slope),
                '大' => c.sweep_cut = sweep_cut(&img, p.vertical).unwrap_or(c.sweep_cut),
                _ => {}
            }
            let proposal = Proposal::new(&g, p, net, 0);
            let b = proposal.base.array();
            let m = Metrics::measure(&img).array();
            for k in 0..9 {
                let dx = if k == 0 {
                    // Omit the small ink masses of the first, sparse probes.
                    if i < 8 || b[0] < 1. || m[0] < 1. {
                        continue;
                    }
                    (m[0] / b[0]).ln()
                } else {
                    let axis = (k - 1) % 2;
                    if b[3 + axis] < 62. || (k >= 7 && (m[k] <= 0. || b[k] <= 0.)) {
                        continue;
                    }
                    m[k] - b[k]
                };
                let discrepancy =
                    dx / TARGET_SCALE[k] - proposal.prediction.flow[k].clamp(-2.6, 2.6);
                errors[k].push(discrepancy.clamp(-1.6, 1.6));
            }
        }
        c.correction = errors.map(|d| shrink(&d));
        p.calibration = Some(c);
        p.check()?;
        Ok(p)
    }
}
