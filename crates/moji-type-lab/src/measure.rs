//! The training signal consists of typesetting measurements. No reference paths,
//! glyph IDs, masks, or point-to-point correspondences enter the model.
use kurbo::{Affine, BezPath};
use moji_kage_engine::rasterize_path_u8;
use moji_kage_format::ExpandedStroke;
use serde::{Deserialize, Serialize};
use ttf_parser::{Face, OutlineBuilder};

const EM: usize = 200;
pub const DIM: usize = 9;

#[derive(Default)]
struct Pen(BezPath);

impl OutlineBuilder for Pen {
    fn move_to(&mut self, x: f32, y: f32) {
        self.0.move_to((x as f64, y as f64));
    }
    fn line_to(&mut self, x: f32, y: f32) {
        self.0.line_to((x as f64, y as f64));
    }
    fn quad_to(&mut self, x1: f32, y1: f32, x: f32, y: f32) {
        self.0.quad_to((x1 as f64, y1 as f64), (x as f64, y as f64));
    }
    fn curve_to(&mut self, x1: f32, y1: f32, x2: f32, y2: f32, x: f32, y: f32) {
        self.0.curve_to(
            (x1 as f64, y1 as f64),
            (x2 as f64, y2 as f64),
            (x as f64, y as f64),
        );
    }
    fn close(&mut self) {
        self.0.close_path();
    }
}

/// Use the font's em frame, never the individual ink bounding box.
pub fn reference(font: &Face<'_>, ch: char) -> Option<Vec<u8>> {
    let path = reference_path(font, ch)?;
    let pixels = rasterize_path_u8(&path, EM as u32);
    pixels.iter().any(|&a| a > 0).then_some(pixels)
}

/// Place a reference outline in the same em frame for local proofing.
pub(crate) fn reference_path(font: &Face<'_>, ch: char) -> Option<BezPath> {
    let gid = font.glyph_index(ch)?;
    if gid.0 == 0 {
        return None;
    }
    let mut pen = Pen::default();
    font.outline_glyph(gid, &mut pen)?;
    let em = font.units_per_em() as f64;
    let ascent = font
        .typographic_ascender()
        .zip(font.typographic_descender())
        .map(|(a, d)| (a as f64 / em, d as f64 / em))
        .filter(|(a, d)| (a - d - 1.).abs() < 0.05 && *a > 0.7 && *a <= 1.)
        .map_or(0.88, |(a, _)| a);
    let s = EM as f64 / em;
    pen.0
        .apply_affine(Affine::new([s, 0., 0., -s, 0., EM as f64 * ascent]));
    Some(pen.0)
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, Default)]
pub struct Metrics {
    /// Black coverage, in percentage points of a square em.
    pub ink: f32,
    pub center: [f32; 2],
    pub span: [f32; 2],
    pub spread: [f32; 2],
    /// Average internal white runs in the two directions, capped at 60 units.
    pub gap: [f32; 2],
}

impl Metrics {
    pub fn array(&self) -> [f32; DIM] {
        [
            self.ink,
            self.center[0],
            self.center[1],
            self.span[0],
            self.span[1],
            self.spread[0],
            self.spread[1],
            self.gap[0],
            self.gap[1],
        ]
    }

    pub fn of(path: &BezPath) -> Self {
        Self::measure(&rasterize_path_u8(path, EM as u32))
    }

    pub fn measure(pixels: &[u8]) -> Self {
        assert_eq!(pixels.len(), EM * EM);
        let mut sums = [[0u32; EM]; 2];
        let mut last_y = [None; EM];
        let mut gaps = [(0u32, 0u32); 2];
        let count = |g: &mut (u32, u32), prev: &mut Option<usize>, pos: usize| {
            if let Some(start) = prev.replace(pos) {
                let length = pos - start - 1;
                if length >= 2 {
                    g.0 += length.min(60) as u32;
                    g.1 += 1;
                }
            }
        };
        for (y, row) in pixels.as_chunks::<EM>().0.iter().enumerate() {
            let mut last_x = None;
            for (x, &alpha) in row.iter().enumerate() {
                if alpha == 0 {
                    continue;
                }
                sums[0][x] += u32::from(alpha);
                sums[1][y] += u32::from(alpha);
                if alpha >= 128 {
                    count(&mut gaps[0], &mut last_x, x);
                    count(&mut gaps[1], &mut last_y[x], y);
                }
            }
        }
        let mass = sums[0].iter().sum::<u32>() as f64;
        let mut m = Self {
            ink: (mass / (255. * 400.)) as f32,
            gap: gaps.map(|(sum, n)| sum as f32 / n.max(1) as f32),
            ..Self::default()
        };
        for (i, side) in sums.iter().enumerate() {
            let moment = |n: i32| {
                side.iter()
                    .enumerate()
                    .map(|(j, &a)| (j as f64 + 0.5).powi(n) * a as f64)
                    .sum::<f64>()
                    / mass.max(1.)
            };
            let center = moment(1);
            m.center[i] = center as f32;
            m.spread[i] = (moment(2) - center * center).max(0.).sqrt() as f32;
            if let Some(first) = side.iter().position(|&x| x >= 128) {
                let last = side.iter().rposition(|&x| x >= 128).unwrap();
                m.span[i] = (last - first + 1) as f32;
            }
        }
        m
    }
}

/// Index 0 denotes horizontal bars, 1 vertical stems. Ignore curves and
/// diagonals when estimating pen weight from black cross-sections.
pub fn axis(s: &ExpandedStroke) -> Option<usize> {
    if let ExpandedStroke::Straight { p1, p2, .. } = s {
        let dx = (p2.x - p1.x).abs();
        let dy = (p2.y - p1.y).abs();
        if dx >= 12. && dy < 0.08 * dx {
            return Some(0);
        }
        if dy >= 12. && dx < 0.08 * dy {
            return Some(1);
        }
    }
    None
}

pub fn quantile(v: &mut [f32], q: f32) -> Option<f32> {
    if v.is_empty() {
        return None;
    }
    v.sort_unstable_by(f32::total_cmp);
    let u = (v.len() - 1) as f32 * q;
    let i = u as usize;
    Some(v[i] + (v[(i + 1).min(v.len() - 1)] - v[i]) * u.fract())
}

fn run(pixels: &[u8], axis: usize, at: i32, near: f32) -> Option<(f32, f32)> {
    let get = |j: i32| {
        if !(0..200).contains(&at) || !(0..200).contains(&j) {
            return 0;
        }
        pixels[if axis == 0 {
            (j * 200 + at) as usize
        } else {
            (at * 200 + j) as usize
        }]
    };
    let pos = near.floor() as i32;
    let j = (0..=13)
        .flat_map(|d| [pos - d, pos + d])
        .find(|&y| get(y) >= 128)?;
    let (mut start, mut end) = (j, j);
    while get(start - 1) >= 128 {
        start -= 1;
    }
    while get(end + 1) >= 128 {
        end += 1;
    }
    let a = start as f32 + 1. - (get(start) as f32 + get(start - 1) as f32) / 255.;
    let b = end as f32 + (get(end) as f32 + get(end + 1) as f32) / 255.;
    ((0.5 * (a + b) - near).abs() <= 14. && b - a <= 31.).then_some((a, b))
}

/// Robust, direction-specific local observations. Missing and ambiguous runs
/// are masked out of the loss. The returned dimensions are full width and
/// protrusion above an open bar (uroko), in 1/200 em. Zero means unobserved.
pub fn stroke_measures(pixels: &[u8], s: &ExpandedStroke) -> [f32; 2] {
    let Some(axis) = axis(s) else { return [0.; 2] };
    let coords = |p: moji_kage_format::Point2| {
        if axis == 0 {
            (p.x as f32, p.y as f32)
        } else {
            (p.y as f32, p.x as f32)
        }
    };
    let (x, y) = coords(s.start_point());
    let (x1, y1) = coords(s.end_point());
    let mut widths = vec![];
    let mut starts = vec![];
    for j in 0..15 {
        let t = 0.16 + 0.045 * j as f32;
        if let Some((a, b)) = run(pixels, axis, (x + t * (x1 - x)) as i32, y + t * (y1 - y)) {
            widths.push(b - a);
            starts.push(a);
        }
    }
    if widths.len() < 4 {
        return [0.; 2];
    }
    let w = quantile(&mut widths, 0.29).unwrap();
    let mut tip = 0.;
    if axis == 0 && s.tail().base == 0 && x1 - x >= 28. && (y1 - y).abs() < 1. {
        let top = quantile(&mut starts, 0.65).unwrap();
        let mut peaks = Vec::new();
        for at in (x1 as i32 - 23)..=(x1 as i32 + 9) {
            if let Some((a, b)) = run(pixels, axis, at, top + w * 0.5)
                && (b - top - w).abs() <= 2.5
                && top - a > 0.5
                && top - a < 24.
            {
                peaks.push(top - a);
            }
        }
        if peaks.len() >= 5 {
            tip = quantile(&mut peaks, 0.92).unwrap();
        }
    }
    [w, tip]
}

/// Eight-connected ink and four-connected white. Discard subpixel flecks
/// and do not count the exterior as a counter. Input is a 200 px em.
pub fn topology(pixels: &[u8]) -> [usize; 2] {
    regions(pixels).0
}

pub fn regions(pixels: &[u8]) -> ([usize; 2], Vec<u32>) {
    let mut marks = vec![0; pixels.len()];
    assert_eq!(pixels.len(), EM * EM);
    let mut seen = vec![false; pixels.len()];
    let mut todo = Vec::with_capacity(pixels.len() / 4);
    let mut result = [0; 2];
    for i in 0..pixels.len() {
        if seen[i] {
            continue;
        }
        let black = pixels[i] >= 128;
        let mut border = false;
        todo.clear();
        todo.push(i);
        seen[i] = true;
        let mut size = 0;
        let id = i as u32 + 1;
        while let Some(j) = todo.pop() {
            if black {
                marks[j] = id;
            }
            size += 1;
            let x = j % EM;
            let y = j / EM;
            border |= x == 0 || x == EM - 1 || y == 0 || y == EM - 1;
            for row in y.saturating_sub(1)..=(y + 1).min(EM - 1) {
                for col in x.saturating_sub(1)..=(x + 1).min(EM - 1) {
                    if !black && row != y && col != x {
                        continue;
                    }
                    let k = row * EM + col;
                    if !seen[k] && (pixels[k] >= 128) == black {
                        todo.push(k);
                        seen[k] = true;
                    }
                }
            }
        }
        if black && size >= 24 {
            result[0] += 1;
        }
        if !black && !border && size >= 10 {
            result[1] += 1;
        }
    }
    (result, marks)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn black_mass_and_white_space_are_distinct() {
        let mut p = vec![0; 40000];
        for y in 10..190 {
            for x in (65..75).chain(125..135) {
                p[y * 200 + x] = 255;
            }
        }
        let m = Metrics::measure(&p);
        assert_eq!(m.ink, 9.);
        assert_eq!(m.center, [100., 100.]);
        assert_eq!(m.gap, [50., 0.]);
        assert_eq!(m.span, [70., 180.]);
        assert_eq!(run(&p, 1, 85, 70.), Some((65., 75.)));
        assert_eq!(run(&p, 1, 85, 100.), None);
    }
}
