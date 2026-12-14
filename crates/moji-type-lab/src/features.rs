//! A set of stroke tokens + relations. Their order only identifies the
//! corresponding editable strokes. There is no codepoint or lookup embedding.
use crate::{
    measure::{Metrics, axis},
    profile::Profile,
};
use moji_kage_format::{ExpandResult, ExpandedStroke, StrokeKind};
use serde::Serialize;

pub const TOKEN: usize = 56;
pub const GLOBAL: usize = 41;
pub const TARGET_SCALE: [f32; 9] = [0.12, 4., 4., 10., 10., 3., 3., 5., 5.];

#[derive(Default, Serialize)]
pub struct Structure {
    pub tokens: Vec<Vec<f32>>,
    pub relations: Vec<u8>,
    summary: [f32; 9],
}

#[derive(Clone, Copy)]
struct Bounds {
    lo: [f32; 2],
    hi: [f32; 2],
}

impl Bounds {
    fn of(s: &ExpandedStroke) -> Self {
        let mut b = Self {
            lo: [f32::INFINITY; 2],
            hi: [f32::NEG_INFINITY; 2],
        };
        for p in s.all_points() {
            for (k, v) in [p.x as f32, p.y as f32].into_iter().enumerate() {
                b.lo[k] = b.lo[k].min(v);
                b.hi[k] = b.hi[k].max(v);
            }
        }
        b
    }

    fn gap(self, b: Self, k: usize) -> f32 {
        self.lo[k].max(b.lo[k]) - self.hi[k].min(b.hi[k])
    }
}

fn length(s: &ExpandedStroke) -> f32 {
    s.all_points()
        .windows(2)
        .map(|p| (p[1].x - p[0].x).hypot(p[1].y - p[0].y) as f32)
        .sum()
}

impl Structure {
    pub fn new(g: &ExpandResult) -> Self {
        let n = g.strokes.len();
        let boxes: Vec<_> = g.strokes.iter().map(Bounds::of).collect();
        let axes: Vec<_> = g.strokes.iter().map(axis).collect();
        let mut tokens = Vec::with_capacity(n);
        let mut relations = Vec::with_capacity(n * n);
        let mut summary = [0.; 9];
        summary[0] = n as f32 / 12.;
        for (i, s) in g.strokes.iter().enumerate() {
            let a = axes[i];
            let mut t = vec![0.; TOKEN];
            let kind = match s.kind() {
                StrokeKind::Straight => a.unwrap_or(2),
                StrokeKind::QuadCurve => 3,
                StrokeKind::Bend => 4,
                StrokeKind::OtsuCurve => 5,
                StrokeKind::CubicCurve => 6,
                StrokeKind::VertSweep => 7,
            };
            t[kind] = 1.;
            for (k, head) in [0, 2, 7, 12, 22, 27, 32].iter().enumerate() {
                t[8 + k] = (s.head().base == *head) as u8 as f32;
            }
            for (k, tail) in [0, 2, 4, 5, 7, 8, 13, 23, 24, 32].iter().enumerate() {
                t[15 + k] = (s.tail().base == *tail) as u8 as f32;
            }
            let len = length(s);
            let start = s.start_point();
            let end = s.end_point();
            let b = boxes[i];
            t[25] = (s.modifier() > 0) as u8 as f32;
            t[26] = (s.head().opt as f32 / 50.).clamp(-1., 2.);
            t[27] = (s.tail().opt as f32 / 10.).clamp(-1., 2.);
            t[28] = (start.x as f32 - 100.) / 100.;
            t[29] = (start.y as f32 - 100.) / 100.;
            t[30] = (end.x - start.x) as f32 / 100.;
            t[31] = (end.y - start.y) as f32 / 100.;
            t[32] = len / 100.;
            let mut group = b;
            let mut parallel = [60f32; 2];
            let mut side = [60f32; 2];
            let mut neighbors = 0.;
            let mut siblings = 0.;
            for (j, &other) in boxes.iter().enumerate() {
                let same = g.source_entry_indices[i] == g.source_entry_indices[j];
                let dx = b.gap(other, 0);
                let dy = b.gap(other, 1);
                let close = dx.max(dy) <= 5.;
                let aligned = a.is_some() && a == axes[j] && [dx, dy][a.unwrap_or(0)] <= 0.;
                let near = dx.max(0.).hypot(dy.max(0.)) < 32.;
                relations.push(same as u8 + 2 * close as u8 + 4 * aligned as u8 + 8 * near as u8);
                if same {
                    siblings += 1.;
                    for k in 0..2 {
                        group.lo[k] = group.lo[k].min(other.lo[k]);
                        group.hi[k] = group.hi[k].max(other.hi[k]);
                    }
                }
                if i == j {
                    continue;
                }
                if close {
                    neighbors += 1.;
                }
                if let Some(k) = a
                    && aligned
                {
                    let index = (b.lo[1 - k] < other.lo[1 - k]) as usize;
                    parallel[index] = parallel[index].min([dy, dx][k].max(0.));
                }
                if other.lo[0] <= end.x as f32 + 5. && other.hi[0] >= end.x as f32 - 22. {
                    let up = end.y as f32 - other.hi[1];
                    let down = other.lo[1] - end.y as f32;
                    if up >= 0. {
                        side[0] = side[0].min(up);
                    }
                    if down >= 0. {
                        side[1] = side[1].min(down);
                    }
                }
            }
            for k in 0..2 {
                t[33 + k] = (group.hi[k] + group.lo[k]) / 200. - 1.;
                t[35 + k] = (group.hi[k] - group.lo[k]) / 180.;
                t[37 + k] = parallel[k] / 60.;
                t[39 + k] = side[k] / 60.;
                t[41 + k] = (b.hi[k] - b.lo[k]) / 180.;
                t[43 + k] = (b.lo[k] - group.lo[k]) / (group.hi[k] - group.lo[k]).max(4.);
            }
            t[45] = siblings / 10.;
            t[46] = neighbors / 5.;
            t[47] = n as f32 / 20.;
            t[48..].copy_from_slice(&crate::nib::descriptors(s));
            summary[1 + a.unwrap_or(2)] += len / 600.;
            summary[4] += t[0] * t[15] / 6.;
            summary[5] += (t[17] + t[18]) / 3.;
            summary[6] += (t[19] + t[20]) / 6.;
            summary[7] += neighbors / (4. * n as f32);
            summary[8] += 1. / (4. * siblings);
            tokens.push(t);
        }
        Self {
            tokens,
            relations,
            summary,
        }
    }

    pub fn condition(&self, p: Profile, b: Metrics) -> [f32; GLOBAL] {
        let mut x = [0.; GLOBAL];
        x[..9].copy_from_slice(&self.summary);
        x[9..23].copy_from_slice(&[
            p.mincho as u8 as f32,
            p.horizontal / 12.,
            p.vertical / 16.,
            p.uroko / 14.,
            (p.frame[0] - 1.) * 20.,
            (p.frame[1] - 1.) * 20.,
            p.frame[2] / 2.,
            p.frame[3] / 2.,
            p.texture[0] * 10.,
            p.texture[1] * 10.,
            p.texture[2],
            p.texture[3],
            p.texture[4] * 0.5,
            p.texture[5] * 0.5,
        ]);
        x[32..].copy_from_slice(&p.brush.map(|v| v * 3.));
        x[23..32].copy_from_slice(&[
            b.ink / 30.,
            (b.center[0] - 100.) / 10.,
            (b.center[1] - 100.) / 10.,
            (b.span[0] - 170.) / 25.,
            (b.span[1] - 170.) / 25.,
            (b.spread[0] - 45.) / 10.,
            (b.spread[1] - 45.) / 10.,
            b.gap[0] / 30.,
            b.gap[1] / 30.,
        ]);
        x.map(|v| v.clamp(-3., 3.))
    }
}
