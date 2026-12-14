//! Local spacing is a constraint on the generated proof, not a target image fit.
//! Treat strokes touching at a lighter weight as a unit. Keep that unit rigid
//! when finding room for a terminal or a dot at the requested weight.
use crate::measure::axis;
use kurbo::{Affine, BezPath};
use moji_kage_engine::{GothicParams, rasterize_path_u8};
use moji_kage_format::{ExpandedStroke, Point2};

/// Connect a full upright flush to the top of its bar. The renderer normally
/// estimates the neighbouring weight using the current stroke's density. That
/// breaks once a different width has been chosen for *each* bar.
pub fn corner(
    strokes: &[ExpandedStroke],
    pens: &[[f32; 3]],
    i: usize,
    p: &mut GothicParams,
) -> Option<f64> {
    let s = &strokes[i];
    let a = axis(s)?;
    let start = s.start_point();
    let end = s.end_point();
    let h = |q: Point2| {
        strokes.iter().enumerate().find_map(|(j, r)| {
            let l = r.start_point();
            let u = r.end_point();
            if axis(r) == Some(0)
                && (l.y - q.y).abs() < 0.5
                && (u.y - q.y).abs() < 0.5
                && l.x.min(u.x) - 1. <= q.x
                && q.x <= l.x.max(u.x) + 1.
            {
                Some(
                    f64::from(pens[j][0])
                        * if r.modifier() > 0 {
                            p.modifier_thin_scale
                        } else {
                            1.
                        },
                )
            } else {
                None
            }
        })
    };
    if a == 0 {
        p.connect_overlap = 0.54;
        return None;
    }
    if start.y >= end.y {
        return None;
    }
    let top = h(start);
    let bottom = h(end);
    if matches!(s.tail().base, 13 | 23 | 24)
        && let Some(bottom) = bottom
    {
        let length = (end.y - start.y).hypot(end.x - start.x);
        let factor = if s.tail().base != 13 {
            0.98
        } else if s.tail().opt > 0 {
            1.15
        } else {
            1.
        };
        let scale = f64::from(pens[i][1]) * (length / 28.).clamp(0.55, 1.) * factor;
        p.box_bottom_overhang = (p.horiz_half_w * bottom + 2.45) / scale.max(0.05);
    }
    if top.is_some() || bottom.is_some() {
        p.connect_overlap = 0.42;
    }
    if matches!(s.head().base, 12 | 22) {
        p.corner_overhang = 0.;
        top
    } else {
        None
    }
}

const DIM: usize = 128;
const UNIT: f32 = 200. / DIM as f32;
struct Ink {
    rows: [u128; DIM],
    expanded: [u128; DIM],
    start: usize,
    end: usize,
    mass: f32,
}

impl Ink {
    fn new(path: &BezPath) -> Self {
        let px = rasterize_path_u8(path, DIM as u32);
        let mut ys = DIM;
        let mut ye = 0;
        let mut mass = 0;
        let mut rows = [0u128; DIM];
        let mut expanded = [0u128; DIM];
        for (y, p) in px.as_chunks::<DIM>().0.iter().enumerate() {
            let mut bits = 0;
            for (x, &v) in p.iter().enumerate() {
                if v >= 112 {
                    bits |= 1u128 << x;
                }
            }
            if bits == 0 {
                continue;
            }
            ys = ys.min(y);
            ye = y + 1;
            rows[y] = bits;
            mass += bits.count_ones();
            for item in &mut expanded[y.saturating_sub(1)..=(y + 1).min(DIM - 1)] {
                *item |= bits | (bits << 1) | (bits >> 1);
            }
        }
        Self {
            rows,
            expanded,
            start: ys,
            end: ye,
            mass: mass.max(10) as f32,
        }
    }

    fn near(&self, other: &Self, x: i32, y: i32) -> bool {
        let lo = (self.start as i32).max(other.start as i32 - y - 1).max(-y);
        let hi = (self.end as i32)
            .min(other.end as i32 - y + 1)
            .min(DIM as i32 - y);
        (lo..hi).any(|i| {
            let bits = self.rows[i as usize];
            let shifted = if x < 0 { bits >> (-x) } else { bits << x };
            shifted & other.expanded[(i + y) as usize] != 0
        })
    }

    /// Find the cheapest horizontal or vertical move. Prefer an inward
    /// correction in weight to pushing outlines beyond the frame.
    fn offset(&self, other: &Self) -> [f32; 2] {
        for d in 1..=7 {
            for [x, y] in [[d, 0], [-d, 0], [0, d], [0, -d]] {
                if !self.near(other, x, y) {
                    return [x as f32 * UNIT, y as f32 * UNIT];
                }
            }
        }
        [0.; 2]
    }
}

pub struct Spacing {
    pub shifts: Vec<[f32; 2]>,
    pub relief: Vec<f32>,
    pub pairs: Vec<[usize; 2]>,
}

impl Spacing {
    pub fn from_proofs(
        thin: &[BezPath],
        proof: &[BezPath],
        strokes: &[ExpandedStroke],
        links: &[f32],
    ) -> Self {
        let n = strokes.len();
        let mut groups: Vec<_> = (0..n).collect();
        let guide: Vec<_> = thin.iter().map(Ink::new).collect();
        let full: Vec<_> = proof.iter().map(Ink::new).collect();
        let mut pairs = vec![];
        for i in 0..n {
            for j in 0..i {
                let prior = links.get(i * n + j).copied().unwrap_or(0.5);
                let present = full[i].near(&full[j], 0, 0);
                if (prior > 0.29 && guide[i].near(&guide[j], 0, 0)) || (prior > 0.82 && present) {
                    let (a, b) = (groups[i], groups[j]);
                    if a != b {
                        for g in &mut groups {
                            if *g == a {
                                *g = b;
                            }
                        }
                    }
                } else if present {
                    pairs.push([j, i]);
                }
            }
        }
        let mut mass = vec![0.; n];
        for (g, p) in groups.iter().zip(&full) {
            mass[*g] += p.mass;
        }
        let mut motion = vec![[0f32; 2]; n];
        let mut count = vec![0f32; n];
        let mut relief = vec![1f32; n];
        for &[i, j] in &pairs {
            let (a, b) = (groups[i], groups[j]);
            let mut moved = 0.;
            if a != b {
                let delta = full[i].offset(&full[j]);
                let w = mass[b] / (mass[a] + mass[b]);
                for k in 0..2 {
                    motion[a][k] += delta[k] * w;
                    motion[b][k] -= delta[k] * (1. - w);
                }
                count[a] += 1.;
                count[b] += 1.;
                moved = delta[0].hypot(delta[1]);
            }
            for k in [i, j] {
                let light = if axis(&strokes[k]).is_some() {
                    0.085
                } else {
                    0.17
                };
                let amt = if moved > 0. && moved < 4. { 0.25 } else { 1. };
                relief[k] = (relief[k] * (1. - light * amt)).max(0.70);
            }
        }
        let shifts = groups
            .iter()
            .map(|&g| motion[g].map(|x| (x / count[g].max(1.).sqrt()).clamp(-4.8, 4.8)))
            .collect();
        Self {
            shifts,
            relief,
            pairs,
        }
    }
}

pub fn shift(paths: &mut [BezPath], shifts: &[[f32; 2]]) {
    for (p, delta) in paths.iter_mut().zip(shifts) {
        p.apply_affine(Affine::translate((delta[0] as f64, delta[1] as f64)));
    }
}

/// Surface suspected false joins to the human designer, even when
/// automatic spacing is disabled. A warning is not an identity judgement.
pub fn contacts(paths: &[BezPath], probs: &[f32]) -> Vec<[usize; 2]> {
    let n = paths.len();
    let ink: Vec<_> = paths.iter().map(Ink::new).collect();
    let mut pairs = vec![];
    for i in 0..n {
        for j in 0..i {
            if probs[i * n + j] < 0.2 && ink[i].near(&ink[j], 0, 0) {
                pairs.push([j, i]);
            }
        }
    }
    pairs
}
