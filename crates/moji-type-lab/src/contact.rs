//! Which strokes belong to the same connected mark? Supervision is weak:
//! track votes in actual typefaces can be ambiguous, especially for dense kanji.
//! No font image or glyph identity is passed into the link predictor.
use crate::{features::Structure, profile::Profile};
use kurbo::{ParamCurve, Point};
use moji_kage_engine::stroke_centerline;
use moji_kage_format::{ExpandResult, ExpandedStroke};
use serde::Serialize;

#[derive(Clone, Copy)]
struct Closest {
    d: f32,
    a: f32,
    b: f32,
    dx: f32,
    dy: f32,
}
impl Closest {
    fn nearest(a: &Track, b: &Track) -> Self {
        let mut best = Self {
            d: f32::INFINITY,
            a: 0.,
            b: 0.,
            dx: 0.,
            dy: 0.,
        };
        // Check both orders so an endpoint on the interior of a bar gives zero.
        for swap in [false, true] {
            let (x, y) = if swap { (b, a) } else { (a, b) };
            for (i, &p) in x.0.iter().enumerate() {
                for (j, pair) in y.0.windows(2).enumerate() {
                    let v = pair[1] - pair[0];
                    let t = ((p - pair[0]).dot(v) / v.hypot2().max(0.00001)).clamp(0., 1.);
                    let delta = p - (pair[0] + t * v);
                    let d = delta.hypot2() as f32;
                    if d < best.d {
                        let a = i as f32 / (x.0.len() - 1) as f32;
                        let b = (j as f32 + t as f32) / (y.0.len() - 1) as f32;
                        let (a, b, delta) = if swap { (b, a, -delta) } else { (a, b, delta) };
                        best = Self {
                            d,
                            a,
                            b,
                            dx: delta.x as f32,
                            dy: delta.y as f32,
                        };
                    }
                }
            }
        }
        best.d = best.d.sqrt();
        best
    }
}

pub struct Track(Vec<Point>);

impl Track {
    fn new(s: &ExpandedStroke) -> Self {
        let path = stroke_centerline(s);
        let mut points = vec![];
        for segment in path.segments() {
            let n = if matches!(segment, kurbo::PathSeg::Line(_)) {
                2
            } else {
                8
            };
            for i in 0..n {
                points.push(segment.eval(i as f64 / n as f64));
            }
        }
        let end = s.end_point();
        points.push(Point::new(end.x, end.y));
        Self(points)
    }

    pub fn samples(&self) -> impl Iterator<Item = Point> + '_ {
        (1..=13).map(|i| {
            let t = i as f64 * (self.0.len() - 1) as f64 / 14.;
            let j = t as usize;
            self.0[j].lerp(self.0[j + 1], t.fract())
        })
    }
}

#[derive(Serialize)]
pub struct Link {
    pub i: usize,
    pub j: usize,
    pub features: Vec<f32>,
}

pub fn style(p: Profile) -> [f32; 8] {
    [
        p.mincho as u8 as f32,
        p.horizontal / 12.,
        p.vertical / 16.,
        p.uroko / 14.,
        p.texture[0] * 10.,
        p.texture[1] * 10.,
        p.texture[4] * 0.5,
        p.texture[5] * 0.5,
    ]
}

pub fn links(g: &ExpandResult, structure: &Structure) -> (Vec<Track>, Vec<Link>) {
    let n = g.strokes.len();
    let tracks: Vec<_> = g.strokes.iter().map(Track::new).collect();
    let mut close = vec![];
    let mut dist = vec![f32::INFINITY; n * n];
    for i in 0..n {
        for j in 0..i {
            // Canonical order independent of the KAGE serialization order.
            let key = |i: usize| {
                let a = g.strokes[i].start_point();
                let b = g.strokes[i].end_point();
                (
                    a.x,
                    a.y,
                    b.x,
                    b.y,
                    g.strokes[i].head().base,
                    g.strokes[i].tail().base,
                )
            };
            let (i, j) = if key(i) < key(j) { (i, j) } else { (j, i) };
            let c = Closest::nearest(&tracks[i], &tracks[j]);
            dist[i * n + j] = c.d;
            dist[j * n + i] = c.d;
            if c.d <= 32. {
                close.push((i, j, c));
            }
        }
    }
    // Smallest bottleneck on any chain of intermediate strokes. Two bars
    // need not touch locally to be part of the same enclosing mark.
    for k in 0..n {
        for i in 0..n {
            for j in 0..n {
                dist[i * n + j] = dist[i * n + j].min(dist[i * n + k].max(dist[k * n + j]));
            }
        }
    }
    let pairs = close
        .into_iter()
        .map(|(i, j, c)| {
            let mut features = Vec::with_capacity(88);
            let a = &structure.tokens[i];
            let b = &structure.tokens[j];
            for t in [a, b] {
                features.extend_from_slice(&t[..26]);
                features.extend_from_slice(&t[28..33]);
                features.push(t[46]);
            }
            let r = structure.relations[i * n + j];
            features.extend([
                c.d / 20.,
                dist[i * n + j] / 20.,
                (c.d - dist[i * n + j]) / 20.,
                c.a,
                c.b,
                c.dx / 20.,
                c.dy / 20.,
                c.dx.abs() / 20.,
                c.dy.abs() / 20.,
                (r & 1) as f32,
                ((r >> 1) & 1) as f32,
                ((r >> 2) & 1) as f32,
                c.a.min(1. - c.a),
                c.b.min(1. - c.b),
                a[28] - b[28],
                a[29] - b[29],
                a[30] - b[30],
                a[31] - b[31],
                a[41],
                a[42],
                b[41],
                b[42],
                a[45].min(b[45]),
                a[47],
            ]);
            Link { i, j, features }
        })
        .collect();
    (tracks, pairs)
}
