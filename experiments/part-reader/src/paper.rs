//! Learn whether a small gap or a join is usual for a particular print.
//! Only ink and its proposed split are observed. The target character,
//! part names and the original KAGE must not be consulted here.
use crate::{
    Check, Reader,
    image::{self, N, SIDE},
};

/// Measure directional space in a row and in a small neighbourhood
/// of adjacent rows. A side dot can limit how far two pieces can come
/// together even when both have wide margins elsewhere.
fn profile(a: &[u8], b: &[u8], axis: usize, threshold: u8, out: &mut Vec<f64>) {
    let index = |x: usize, y: usize| {
        if axis == 0 {
            y * SIDE + x
        } else {
            x * SIDE + y
        }
    };
    let mut end = [-1i32; SIDE];
    let mut begin = [SIDE as i32; SIDE];
    let mut left = 0;
    let mut right = 0;
    let mut runs = 0;
    let mut crosses = 0;
    for y in 0..SIDE {
        let mut prev = 0u8;
        for x in 0..SIDE {
            let k = index(x, y);
            let state = if a[k] >= threshold {
                left += 1;
                end[y] = x as i32;
                1
            } else if b[k] >= threshold {
                right += 1;
                begin[y] = begin[y].min(x as i32);
                2
            } else {
                0
            };
            if state != prev && state > 0 {
                runs += 1;
                if prev > 0 {
                    crosses += 1
                }
            }
            prev = state;
        }
    }
    let hi = *end.iter().max().unwrap();
    let lo = *begin.iter().min().unwrap();
    out.extend([
        left as f64,
        right as f64,
        runs as f64,
        crosses as f64,
        (lo - hi - 1) as f64,
    ]);
    let available = |z| z >= 0 && z < SIDE as i32;
    for radius in [0usize, 1, 3, 8] {
        let mut gaps = Vec::with_capacity(SIDE);
        for (i, &edge) in end.iter().enumerate() {
            if !available(edge) {
                continue;
            }
            let first = i.saturating_sub(radius);
            let last = (i + radius).min(SIDE - 1);
            let gap = begin[first..=last]
                .iter()
                .enumerate()
                .filter_map(|(k, &x)| {
                    if available(x) {
                        let dy = i.abs_diff(first + k) as i32;
                        Some((x - edge - 1).max(dy - 1))
                    } else {
                        None
                    }
                })
                .min();
            if let Some(g) = gap {
                gaps.push(g)
            }
        }
        gaps.sort_unstable();
        let n = gaps.len();
        out.push(n as f64);
        for p in [0, 5, 20, 50, 85] {
            out.push(gaps.get(p * n / 100).copied().unwrap_or(32).clamp(-1, 32) as f64);
        }
        for r in [0, 1, 2, 4, 8, 16] {
            out.push((gaps.partition_point(|&v| v <= r) as f64).ln_1p());
        }
    }
}

pub(crate) fn describe(a: &[u8], b: &[u8], axis: usize) -> Vec<f64> {
    let mut output = vec![axis as f64];
    for threshold in [64, 164] {
        profile(a, b, axis, threshold, &mut output);
    }
    output
}

/// This is the logit of contact in the source proofs. It is not a
/// probability of a valid placement or a recommendation to add strokes.
#[derive(serde::Deserialize)]
pub(crate) struct Contact {
    linear: Vec<f64>,
    bias: f64,
}
impl Contact {
    pub fn load() -> Check<Self> {
        let model: Self =
            serde_json::from_slice(include_bytes!("contact.json")).map_err(|_| "contact model")?;
        if model.linear.len() != 337 {
            return Err("contact dimensions".into());
        }
        Ok(model)
    }
    fn compare(&self, features: &[f64]) -> Check<f64> {
        if features.len() != self.linear.len() || !features.iter().all(|x| x.is_finite()) {
            return Err("invalid spacing features".into());
        }
        let z: f64 = self.bias
            + self
                .linear
                .iter()
                .zip(features)
                .map(|(a, b)| a * b)
                .sum::<f64>();
        Ok(1. / (1. + (-z).exp()))
    }
}
impl Reader {
    pub fn contact_score(
        &self,
        src: &[u8],
        item: &crate::Draft,
        axis: usize,
        skip: Option<u32>,
    ) -> Check<f64> {
        if src.len() != N || axis > 1 {
            return Err("invalid image".into());
        }
        let (_, field) = self.model.divide(&image::down(src));
        let [a, b] = image::split(src, &field, axis)?;
        let mut feature = describe(&a.ink, &b.ink, axis);
        feature.extend(self.proposal_features(item, axis, skip)?);
        self.seam.compare(&feature)
    }

    /// Features of a proposed pair, re-rendered from its own component
    /// names and boxes. The exclusion only conceals a matching component.
    pub fn proposal_features(
        &self,
        draft: &crate::Draft,
        axis: usize,
        skip: Option<u32>,
    ) -> Check<Vec<f64>> {
        use crate::{
            optical::{self, Pressure, Treatment},
            rasterize_layers,
        };
        use moji_kage_engine::{GothicRenderOptions, render_gothic_strokes_per_stroke};
        if draft.parts.len() != 2 || axis > 1 {
            return Err("two parts required".into());
        }
        let root = draft.kage().ok_or("invalid rectangles")?;
        let library = self.library(skip);
        let (left, _) = root.split_once('$').ok_or("missing component")?;
        let split = library.expand(left).ok_or("first component")?.len();
        let strokes = library.expand(&root).ok_or("unknown component")?;
        let analysis = optical::analyze(&strokes, &self.mp);
        let ink = Pressure::Regular.layers(&analysis, &self.mp, Treatment::Balanced);
        let dark = render_gothic_strokes_per_stroke(
            &strokes,
            &GothicRenderOptions {
                params: self.gp,
                max_depth: 12,
                remove_overlaps: false,
            },
        )
        .map_err(|_| "gothic trial")?;
        let mut out = Vec::new();
        for layers in [&ink, &dark] {
            if split == 0 || split >= layers.len() {
                return Err("short component".into());
            }
            let (a, b) = layers.split_at(split);
            let [x, y] = [a, b].map(|z| rasterize_layers(z.iter(), SIDE as u32));
            out.extend(describe(&x, &y, axis));
            let mut overlap = 0.;
            let mut peak = 0_u8;
            for (&a, &b) in x.iter().zip(&y) {
                overlap += f64::from(a.min(b)) / 255.;
                peak = peak.max(a.min(b));
            }
            out.extend([overlap, f64::from(peak)]);
        }
        for part in &draft.parts {
            let [x, y, r, b] = part.rect;
            out.extend([x, y, r, b, r - x, b - y].map(f64::from));
        }
        Ok(out)
    }

    pub fn paper_features(&self, src: &[u8]) -> Check<Vec<f64>> {
        if src.len() != N {
            return Err("missing full print".into());
        }
        let (horizontal, field) = self.model.divide(&image::down(src));
        let axis = usize::from(horizontal < 0.5);
        let [a, b] = image::split(src, &field, axis)?;
        Ok(describe(&a.ink, &b.ink, axis))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn model_has_exactly_one_weight_per_measure_and_cannot_flip_pressure() {
        let m = Contact::load().unwrap();
        let f = vec![0.; 337];
        assert!((0.0..=1.0).contains(&m.compare(&f).unwrap()));
        assert!(m.compare(&f[..336]).is_err());
        assert!(m.compare(&[f64::NAN; 337]).is_err());
        assert_eq!(crate::arrange::contact_pressure(0.49), 1.);
        assert_eq!(crate::arrange::contact_pressure(0.5), 0.125);
    }
    #[test]
    fn ink_distances_are_invariant_under_transposition() {
        let pair = |axis, space| {
            let mut first = vec![0; N];
            let mut second = vec![0; N];
            for row in 25..75 {
                for j in 33..49 {
                    let pos = |x: usize| {
                        if axis == 0 {
                            row * SIDE + x
                        } else {
                            x * SIDE + row
                        }
                    };
                    first[pos(j)] = 255;
                    second[pos(j + 16 + space)] = 255;
                }
            }
            describe(&first, &second, axis)
        };
        let direct = pair(0, 5);
        assert_eq!(direct.len(), 107);
        assert_eq!(&direct[1..], &pair(1, 5)[1..]);
        assert_eq!(direct[5], 5.);
        assert_eq!(direct[7], 5.);
        assert_eq!(pair(0, 0)[4], 50.);
    }
}
