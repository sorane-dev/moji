//! Infer pen-down runs from ordered strokes. Fit against 128 px only.
use super::*;
use moji_kage_format::doc::{Point as P, StrokeKind};

fn sub(a: P, b: P) -> P {
    P::new(a.x - b.x, a.y - b.y)
}
fn angle(a: P, b: P) -> f32 {
    (a.x * b.y - a.y * b.x)
        .abs()
        .atan2(a.x * b.x + a.y * b.y)
        .to_degrees()
}
fn radius(t: &TargetGlyph, p: P) -> f32 {
    let i = |x: f32| (x * 0.64).clamp(0., 127.) as usize;
    (-50. * t.features_128.sdf[128 * i(p.y) + i(p.x)] - 0.5).clamp(2., 7.)
}
fn segment(t: &TargetGlyph, start: P, c1: P, c2: P, end: P) -> BrushCurve {
    let mut c = BrushCurve {
        c1,
        c2,
        end,
        mid_radius: 4.,
        end_radius: radius(t, end),
    };
    c.mid_radius = radius(t, c.sample(start, 4., 0.5).0);
    c
}
fn convert(t: &TargetGlyph, s: &KageStroke) -> BrushPath {
    let p = &s.points;
    let line = |a: P, b: P| segment(t, a, a.lerp(b, 1. / 3.), a.lerp(b, 2. / 3.), b);
    let quad = |a: P, b: P, c: P| segment(t, a, a.lerp(b, 2. / 3.), c.lerp(b, 2. / 3.), c);
    let curves = match s.kind {
        StrokeKind::Cubic => vec![segment(t, p[0], p[1], p[2], p[3])],
        StrokeKind::Straight => vec![line(p[0], p[1])],
        StrokeKind::Curve => vec![quad(p[0], p[1], p[2])],
        StrokeKind::VertCurve => vec![line(p[0], p[1]), quad(p[1], p[2], p[3])],
        StrokeKind::Bend | StrokeKind::Otsu => vec![line(p[0], p[1]), line(p[1], p[2])],
    };
    BrushPath {
        start: p[0],
        radius: radius(t, p[0]),
        curves,
    }
}

fn turn(a: &BrushCurve, b: &BrushCurve) -> f32 {
    angle(sub(a.end, a.c2), sub(b.c1, a.end))
}
pub(super) fn infer(
    t: &TargetGlyph,
    g: &KageGlyph,
    reference: &[u8],
    merge: bool,
) -> Vec<BrushPath> {
    let mut paths: Vec<BrushPath> = vec![];
    for i in 0..g.entries.len() {
        let s = join::part(g, i);
        let next = convert(t, s);
        if merge && i > 0 && join::part(g, i - 1).tail == 8 && s.head == 32 {
            let prev = paths.last_mut().unwrap();
            let last = prev.curves.last_mut().unwrap();
            let a = last.end;
            let b = next.start;
            let on_ink = |p: P| {
                let k = |x: f32| (x * 0.64).clamp(0., 127.) as usize;
                reference[128 * k(p.y) + k(p.x)] >= 128
            };
            if a.dist(b) <= 12.
                && angle(sub(a, last.c2), sub(next.curves[0].c1, b)) <= 65.
                && (0..=4).all(|j| on_ink(a.lerp(b, j as f32 / 4.)))
            {
                last.end = a.lerp(b, 0.5);
                last.end_radius = radius(t, last.end);
                prev.curves.extend(next.curves);
                continue;
            }
        }
        paths.push(next);
    }
    paths
}

// Signed curvature at a cubic endpoint. Reverse orientation at the start.
fn curvature(a: P, b: P, c: P) -> f32 {
    let v = sub(c, b);
    let w = sub(b, a);
    (w.x * v.y - w.y * v.x) * 2. / (3. * v.x.hypot(v.y).max(1.).powi(3))
}
fn jump(a: &BrushCurve, b: &BrushCurve) -> f32 {
    (curvature(a.c1, a.c2, a.end) + curvature(b.c2, b.c1, a.end)).abs()
}
fn smooth_indices(p: &BrushPath) -> Vec<usize> {
    p.curves
        .windows(2)
        .enumerate()
        .filter_map(|(i, w)| (turn(&w[0], &w[1]) <= 65.).then_some(i))
        .collect()
}
pub(super) fn diagnostics(paths: &[BrushPath]) -> Value {
    let mut angles = vec![];
    let mut jumps = vec![];
    let mut width_slope = 0f32;
    for path in paths {
        let mut p = path.start;
        let mut r = path.radius;
        for c in &path.curves {
            let mid = c.sample(p, r, 0.5).0;
            for (a, b, x, y) in [
                (p, mid, r, c.mid_radius),
                (mid, c.end, c.mid_radius, c.end_radius),
            ] {
                width_slope = width_slope.max(2. * (x - y).abs() / a.dist(b).max(1.));
            }
            p = c.end;
            r = c.end_radius;
        }
        for a in path.curves.windows(2) {
            angles.push(turn(&a[0], &a[1]));
            jumps.push(jump(&a[0], &a[1]));
        }
    }
    json!({"angles":angles,"curvature_jumps":jumps,"max_width_slope":width_slope})
}
fn penalty(p: &BrushPath, indices: &[usize]) -> f64 {
    let mut cost = 0.;
    for &i in indices {
        let (a, b) = (&p.curves[i], &p.curves[i + 1]);
        cost += 0.002 * (turn(a, b) / 30.).powi(2) + 0.0003 * (jump(a, b) * 10.).min(3.).powi(2);
    }
    let mut r = p.radius;
    for c in &p.curves {
        cost += 0.000008 * ((r - c.mid_radius).powi(2) + (c.mid_radius - c.end_radius).powi(2));
        r = c.end_radius;
    }
    cost as f64
}

pub(super) fn draw(paths: &[BrushPath], size: usize) -> Vec<u8> {
    let mut ink = vec![0; size * size];
    paint(paths, size, &mut ink).expect("validated pen coordinates");
    ink
}
fn score(ink: &[u8], reference: &[u8]) -> f64 {
    let (iou, soft) = compute_ious(ink, reference);
    0.25 * iou + 0.75 * soft
}
pub(super) fn fixed(paths: &[BrushPath], reference: &[u8]) -> Vec<BrushPath> {
    (6..=36)
        .map(|i| {
            let r = i as f32 * 0.25;
            let mut test = paths.to_vec();
            for p in &mut test {
                p.radius = r;
                for c in &mut p.curves {
                    c.mid_radius = r;
                    c.end_radius = r
                }
            }
            (score(&draw(&test, 128), reference), test)
        })
        .max_by(|a, b| a.0.total_cmp(&b.0))
        .unwrap()
        .1
}
fn param(p: &mut BrushPath, i: usize) -> (&mut f32, bool) {
    match i {
        0 => (&mut p.start.x, false),
        1 => (&mut p.start.y, false),
        2 => (&mut p.radius, true),
        _ => {
            let c = &mut p.curves[(i - 3) / 8];
            match (i - 3) % 8 {
                0 => (&mut c.c1.x, false),
                1 => (&mut c.c1.y, false),
                2 => (&mut c.c2.x, false),
                3 => (&mut c.c2.y, false),
                4 => (&mut c.end.x, false),
                5 => (&mut c.end.y, false),
                6 => (&mut c.mid_radius, true),
                _ => (&mut c.end_radius, true),
            }
        }
    }
}
pub(super) fn fit(paths: &mut [BrushPath], reference: &[u8]) {
    let joins: Vec<_> = paths.iter().map(smooth_indices).collect();
    for step in [3., 2., 1.2, 0.7, 0.4, 0.2] {
        for (i, indices) in joins.iter().enumerate() {
            // Alpha is the max of pen sweeps. Cache the rest for coordinate descent.
            let mut rest = draw(&paths[..i], 128);
            paint(&paths[i + 1..], 128, &mut rest).unwrap();
            let path = &mut paths[i];
            let mut ink = rest.clone();
            let mut loss = |p: &BrushPath| {
                ink.copy_from_slice(&rest);
                paint(std::slice::from_ref(p), 128, &mut ink).unwrap();
                penalty(p, indices) - score(&ink, reference)
            };
            let mut cost = loss(path);
            for n in 0..3 + 8 * path.curves.len() {
                let (x, width) = param(path, n);
                let orig = *x;
                let mut best = orig;
                for sign in [1., -1.] {
                    let value = orig + sign * step * if width { 0.65 } else { 1. };
                    let value = if width {
                        value.clamp(0.6, 10.)
                    } else {
                        (10. * value).round().clamp(-8000., 8000.) / 10.
                    };
                    *param(path, n).0 = value;
                    let trial = loss(path);
                    if trial + 1e-8 < cost {
                        cost = trial;
                        best = value;
                    }
                }
                *param(path, n).0 = best;
            }
        }
    }
}

// Remove a short, covered run only if neither overlap nor structure regresses.
pub(super) fn prune(paths: &mut Vec<BrushPath>, reference: &[u8], t: &TargetGlyph) -> usize {
    let count = paths.len();
    let mut current = draw(paths, 128);
    for i in (0..paths.len()).rev() {
        let p = &paths[i];
        if paths.len() == 1 || p.curves.len() != 1 || p.start.dist(p.curves[0].end) > 40. {
            continue;
        }
        let mut trial = draw(&paths[..i], 128);
        paint(&paths[i + 1..], 128, &mut trial).unwrap();
        if score(&trial, reference) < score(&current, reference)
            || compute_ious(&trial, reference).0 < compute_ious(&current, reference).0
        {
            continue;
        }
        if prefer(t, reference, &trial, &current) {
            paths.remove(i);
            current = trial;
        }
    }
    count - paths.len()
}

/// Same centerline and round nib. Permit a different *constant* radius on
/// each cubic, including an abrupt width change at shared endpoints.
pub(super) fn per_segment(fixed: &[BrushPath], reference: &[u8]) -> Vec<BrushPath> {
    let mut parts = Vec::new();
    for path in fixed {
        let mut start = path.start;
        for &c in &path.curves {
            parts.push(BrushPath {
                start,
                radius: path.radius,
                curves: vec![c],
            });
            start = c.end;
        }
    }
    for i in 0..parts.len() {
        let mut rest = draw(&parts[..i], 128);
        paint(&parts[i + 1..], 128, &mut rest).unwrap();
        let p = &mut parts[i];
        let mut ink = rest.clone();
        let mut best = (f64::NEG_INFINITY, 0.);
        for j in 3..=40 {
            let r = j as f32 * 0.25;
            p.radius = r;
            p.curves[0].mid_radius = r;
            p.curves[0].end_radius = r;
            ink.copy_from_slice(&rest);
            paint(std::slice::from_ref(p), 128, &mut ink).unwrap();
            let value = score(&ink, reference);
            if value > best.0 {
                best = (value, r)
            }
        }
        p.radius = best.1;
        p.curves[0].mid_radius = best.1;
        p.curves[0].end_radius = best.1;
    }
    parts
}
