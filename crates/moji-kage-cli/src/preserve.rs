//! Guard changes in connectivity relative to the unmodified Regular.
//! No external font, post name, reference mark or target mask is available
//! here. Two white regions separated by ink at the thicker setting should
//! not communicate through a short breach at the thinner one.
//!
//! The scan grid (200 cells/em) differs from quality-audit and from the
//! final FreeType trials. It is a design constraint, not a correctness proof.
use crate::optical::{CHANNELS, assembled, draw};
use kurbo::{BezPath, PathEl, Point, Shape, flatten};
use moji_kage_engine::{AnalyzedStroke, MinchoParams, raster::rasterize_path_u8};

const SIDE: usize = 200;
const STRIDE: usize = SIDE + 2;
const N: usize = STRIDE * STRIDE;

fn white_links(thick: &[u8], thin: &[u8], level: u8, found: &mut Vec<Point>) {
    // Give paper islands four-way connectivity and ink the dual adjacency.
    // Implicit off-page paper joins all components touching the boundary.
    let mut label = vec![0_u16; N];
    let mut band = Vec::new();
    let mut area = vec![0, 0];
    for y in 0..SIDE {
        for x in 0..SIDE {
            let j = y * SIDE + x;
            let k = (y + 1) * STRIDE + x + 1;
            if thick[j] < level {
                label[k] = 1
            } else if thin[j] < level {
                band.push(k)
            }
        }
    }
    if band.is_empty() {
        return;
    }
    let mut stack = vec![];
    let neighbors = |k: usize| [k - 1, k + 1, k - STRIDE, k + STRIDE];
    for root in STRIDE..N - STRIDE {
        if label[root] != 1 {
            continue;
        }
        let id = area.len() as u16;
        stack.push(root);
        label[root] = id;
        let mut count = 0;
        let mut boundary = false;
        while let Some(k) = stack.pop() {
            count += 1;
            boundary |=
                k < 2 * STRIDE || k >= N - 2 * STRIDE || k % STRIDE == 1 || k % STRIDE == SIDE;
            for adj in neighbors(k) {
                if label[adj] == 1 {
                    label[adj] = id;
                    stack.push(adj);
                }
            }
        }
        area.push(if boundary { usize::MAX } else { count })
    }
    // Project labels into the newly exposed paper by at most 5 pixels.
    // Synchronous waves avoid a bias toward left or top neighbours.
    for _ in 0..5 {
        let mut updates = Vec::new();
        for &k in &band {
            if label[k] != 0 {
                continue;
            }
            let mut id = 0;
            for j in neighbors(k) {
                let q = label[j];
                if q != 0 && (id == 0 || q < id) {
                    id = q
                }
            }
            if id != 0 {
                updates.push((k, id))
            }
        }
        if updates.is_empty() {
            break;
        }
        for (k, id) in updates {
            label[k] = id
        }
    }
    for k in band {
        let a = label[k] as usize;
        if area[a] < 36 {
            continue;
        }
        for adj in neighbors(k) {
            let b = label[adj] as usize;
            if a == b || area[b] < 36 || area[a].min(area[b]) == usize::MAX {
                continue;
            }
            let mid = Point::new(
                ((k % STRIDE + adj % STRIDE) as f64 - 1.) / 2.,
                ((k / STRIDE + adj / STRIDE) as f64 - 1.) / 2.,
            );
            if found.iter().all(|q| mid.distance_squared(*q) > 16.) {
                found.push(mid)
            }
        }
    }
}

pub fn locations(base: &[u8], result: &[u8], side: usize) -> Vec<Point> {
    assert_eq!(base.len(), SIDE * SIDE);
    assert_eq!(result.len(), SIDE * SIDE);
    let (a, b) = if side == 0 {
        (base, result)
    } else {
        (result, base)
    };
    let mut found = vec![];
    for level in [108, 77, 139] {
        white_links(a, b, level, &mut found)
    }
    found
}

fn distance(p: Point, a: Point, b: Point) -> f64 {
    let ab = b - a;
    p.distance(a.lerp(b, ((p - a).dot(ab) / ab.hypot2().max(1e-9)).clamp(0., 1.)))
}
fn near(path: &BezPath, refpts: &[Point]) -> Vec<Point> {
    let bounds = path.bounding_box().inflate(4.6, 4.6);
    let mut pts: Vec<_> = refpts
        .iter()
        .copied()
        .filter(|p| bounds.contains(*p))
        .collect();
    if pts.is_empty() {
        return pts;
    }
    let mut ranges = vec![];
    let (mut first, mut last) = (Point::ZERO, Point::ZERO);
    flatten(path.iter(), 0.1, |op| match op {
        PathEl::MoveTo(a) => {
            first = a;
            last = a;
        }
        PathEl::LineTo(a) => {
            ranges.push((last, a));
            last = a
        }
        PathEl::ClosePath => ranges.push((last, first)),
        _ => unreachable!(),
    });
    pts.retain(|&p| ranges.iter().any(|&(a, b)| distance(p, a, b) < 4.6));
    pts
}

fn protect(old: &BezPath, new: &BezPath, places: &[Point]) -> BezPath {
    use PathEl::*;
    if old.elements().len() != new.elements().len() {
        return old.clone();
    }
    let mut out = BezPath::new();
    // Fade to the proposed shape away from the intervention. For a long
    // side a contact can be near the chord but far from either endpoint.
    let mut vertices = Vec::new();
    for el in old {
        match el {
            MoveTo(p) | LineTo(p) => vertices.push(p),
            QuadTo(a, b) => vertices.extend([a, b]),
            CurveTo(a, b, c) => vertices.extend([a, b, c]),
            _ => (),
        }
    }
    let mut amount = vec![0_f64; vertices.len()];
    let mut start = 0;
    let mut i = 0;
    for el in old {
        let n = match el {
            MoveTo(_) => {
                start = i;
                1
            }
            LineTo(_) => 1,
            QuadTo(..) => 2,
            CurveTo(..) => 3,
            ClosePath => 0,
        };
        for &p in places {
            let gain = |d: f64| {
                let u = ((d - 5.) / 17.).clamp(0., 1.);
                1. - u * u * (3. - 2. * u)
            };
            for j in i..i + n {
                amount[j] = amount[j].max(gain(p.distance(vertices[j])));
            }
            if i > start {
                let q = i - 1;
                let r = if n > 0 { i + n - 1 } else { start };
                let a = vertices[q];
                let b = vertices[r];
                if distance(p, a, b) < 3.2 && p.distance(a).min(p.distance(b)) > 4. {
                    for idx in [q, r] {
                        amount[idx] = 1.
                    }
                    amount[i..i + n].fill(1.);
                }
            }
        }
        i += n;
    }
    i = 0;
    let mut adjust = |x: Point, y: Point| {
        let k = amount[i];
        i += 1;
        y.lerp(x, k)
    };
    for (a, b) in old.iter().zip(new.iter()) {
        out.push(match (a, b) {
            (MoveTo(x), MoveTo(y)) => MoveTo(adjust(x, y)),
            (LineTo(x), LineTo(y)) => LineTo(adjust(x, y)),
            (QuadTo(x, u), QuadTo(y, v)) => QuadTo(adjust(x, y), adjust(u, v)),
            (CurveTo(x, u, c), CurveTo(y, v, d)) => {
                CurveTo(adjust(x, y), adjust(u, v), adjust(c, d))
            }
            (ClosePath, ClosePath) => ClosePath,
            _ => return old.clone(),
        });
    }
    out
}

pub fn enforce(
    a: &[AnalyzedStroke],
    params: &MinchoParams,
    mut layers: Vec<BezPath>,
    side: usize,
) -> (Vec<BezPath>, Vec<Point>) {
    if layers.is_empty() {
        return (layers, vec![]);
    }
    let old: Vec<_> = a
        .iter()
        .map(|item| draw(item, params, [0.; CHANNELS]))
        .collect();
    let base = rasterize_path_u8(&assembled(&old), SIDE as u32);
    let ink = rasterize_path_u8(&assembled(&layers), SIDE as u32);
    let positions = locations(&base, &ink, side);
    if !positions.is_empty() {
        for (src, dst) in old.iter().zip(&mut layers) {
            if dst.is_empty() {
                continue;
            }
            let points = near(dst, &positions);
            if !points.is_empty() {
                *dst = protect(src, dst, &points)
            }
        }
    }
    (layers, positions)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn design_grid_noop_includes_controls_and_command_types() {
        let line = |dx: f64| {
            let mut p = BezPath::new();
            p.move_to((50., 50.));
            p.line_to((75., 100.));
            p.quad_to((100. + dx, 150.), (150., 175.));
            p.close_path();
            p
        };
        assert!(same_at_2048(&[line(0.)], &[line(0.04)]));
        assert!(!same_at_2048(&[line(0.)], &[line(0.06)]));
        assert!(!same_at_2048(&[], &[]));
        assert!(!same_at_2048(&[line(0.)], &[]));
        let other = BezPath::from_svg("M50 50 L75 100 L150 175Z").unwrap();
        assert!(!same_at_2048(&[line(0.)], &[other]));
    }

    #[test]
    fn localized_opening() {
        let mut closed = vec![0; SIDE * SIDE];
        for y in 25..175 {
            for x in 30..85 {
                if !(37..78).contains(&x) || !(31..169).contains(&y) {
                    closed[y * SIDE + x] = 255;
                }
            }
        }
        let mut open = closed.clone();
        for y in 25..31 {
            open[y * SIDE + 47] = 0;
        }
        let hits = locations(&closed, &open, 0);
        assert!(hits.iter().any(|p| p.distance(Point::new(47.5, 28.)) < 2.));
        assert_eq!(locations(&open, &closed, 1), hits);
        assert!(locations(&closed, &closed, 0).is_empty());
        assert!(locations(&open, &closed, 0).is_empty());
    }
}

fn ink_mask(layers: &[BezPath]) -> Vec<u8> {
    rasterize_path_u8(&assembled(layers), SIDE as u32)
}
fn mass(data: &[u8]) -> f64 {
    data.iter().map(|&v| v as u32).sum::<u32>() as f64
}
fn project(old: &[BezPath], changed: &mut [BezPath], places: &[Point]) {
    for (src, dst) in old.iter().zip(changed) {
        if dst.is_empty() {
            continue;
        }
        let points = near(dst, places);
        if !points.is_empty() {
            *dst = protect(src, dst, &points)
        }
    }
}

// Detect a no-op on the font's design grid. A line can change area in a
// coverage raster even when both sides round back to the same integer.
// Only promote a move when *all* individual coordinates coincide. Curves
// with a different sequence of commands can never satisfy this predicate.
fn same_at_2048(old: &[BezPath], changed: &[BezPath]) -> bool {
    use PathEl::*;
    let cell = |p: Point| ((p.x * 10.24).round(), (1802. - p.y * 10.24).round());
    !old.is_empty()
        && old.len() == changed.len()
        && old.iter().zip(changed).all(|(a, b)| {
            a.elements().len() == b.elements().len()
                && a.iter().zip(b.iter()).all(|(x, y)| match (x, y) {
                    (MoveTo(i), MoveTo(j)) | (LineTo(i), LineTo(j)) => cell(i) == cell(j),
                    (QuadTo(i, a), QuadTo(j, b)) => cell(i) == cell(j) && cell(a) == cell(b),
                    (CurveTo(i, a, c), CurveTo(j, b, d)) => {
                        cell(i) == cell(j) && cell(a) == cell(b) && cell(c) == cell(d)
                    }
                    (ClosePath, ClosePath) => true,
                    _ => false,
                })
        })
}

/// Return part of the weight suppressed by the white-space guard to
/// unconstrained parts of the glyph. The target is the model's own ink
/// budget. No comparison with a reference is made at inference time.
pub fn balanced(
    a: &[AnalyzedStroke],
    p: &MinchoParams,
    ctrl: &[[crate::optical::Controls; 2]],
    which: usize,
) -> (Vec<BezPath>, Vec<Point>) {
    if a.is_empty() {
        return (vec![], vec![]);
    }
    let old: Vec<_> = a.iter().map(|s| draw(s, p, [0.; CHANNELS])).collect();
    let base = ink_mask(&old);
    let regular = mass(&base);
    // Keep a real move when the only responsive parameter is a hairline.
    // Even an unhinted TTF or CFF can round a sub-unit change to zero.
    let floor = 0.105 / p.horiz_half_w.max(0.45);
    let mut want = crate::optical::apply(ctrl, a, p, which);
    let mut ink = ink_mask(&want);
    let sign = if which == 0 { -1. } else { 1. };
    if sign * (mass(&ink) - regular) < 0.017 * regular || same_at_2048(&old, &want) {
        for ((item, row), dst) in a.iter().zip(ctrl).zip(&mut want) {
            let mut q = row[which];
            q[1] = sign * (sign * q[1]).max(floor.min(0.09));
            *dst = draw(item, p, q);
        }
        ink = ink_mask(&want);
    }
    let goal = mass(&ink) - regular;
    let (strong, light) = if which == 0 {
        (&base, &ink)
    } else {
        (&ink, &base)
    };
    let mut places = locations(&base, &ink, which);
    for level in [47, 184] {
        white_links(strong, light, level, &mut places)
    }
    if places.is_empty() {
        return (want, places);
    }
    project(&old, &mut want, &places);
    let actual = mass(&ink_mask(&want)) - regular;
    if actual * goal <= 0. || actual.abs() >= 0.985 * goal.abs() {
        return (want, places);
    }
    let gain = (goal / actual).clamp(1., 1.24);
    let mut proposal: Vec<_> = a
        .iter()
        .zip(ctrl)
        .map(|(item, row)| {
            let mut changes = row[which];
            // Leave length and taper alone. Only redistribute thickness.
            for v in &mut changes[..2] {
                *v = (*v * gain).clamp(-0.35, 0.42)
            }
            draw(item, p, changes)
        })
        .collect();
    let mut corrections = places.clone();
    for pt in locations(&base, &ink_mask(&proposal), which) {
        if corrections.iter().all(|q| pt.distance_squared(*q) > 12.) {
            corrections.push(pt)
        }
    }
    project(&old, &mut proposal, &corrections);
    let candidate = mass(&ink_mask(&proposal)) - regular;
    if (candidate - goal).abs() < (actual - goal).abs() {
        (proposal, corrections)
    } else {
        (want, places)
    }
}
