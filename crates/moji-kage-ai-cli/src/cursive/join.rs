use super::*;
use moji_kage_format::doc::{Point as P, StrokeKind};
pub(super) fn part(g: &KageGlyph, i: usize) -> &KageStroke {
    let KageEntry::Stroke(s) = &g.entries[i] else {
        unreachable!()
    };
    s
}
fn pts(g: &mut KageGlyph, i: usize) -> &mut Vec<P> {
    let KageEntry::Stroke(s) = &mut g.entries[i] else {
        unreachable!()
    };
    &mut s.points
}
fn add(p: P, x: f32, y: f32) -> P {
    P::new(p.x + x, p.y + y)
}
fn vector(a: P, b: P) -> P {
    P::new(b.x - a.x, b.y - a.y)
}
fn unit(v: P) -> P {
    let len = v.x.hypot(v.y).max(0.001);
    P::new(v.x / len, v.y / len)
}
fn joint(g: &KageGlyph, i: usize) -> (P, P, P, P) {
    let a = &part(g, i).points;
    let b = &part(g, i + 1).points;
    (a[a.len() - 2], a[a.len() - 1], b[0], b[1])
}
pub(super) fn measure(g: &KageGlyph, i: usize) -> (f32, f32) {
    let (u, a, b, v) = joint(g, i);
    let t = unit(vector(u, a));
    let q = unit(vector(b, v));
    (
        a.dist(b),
        (t.x * q.x + t.y * q.y).clamp(-1., 1.).acos().to_degrees(),
    )
}
fn project(g: &mut KageGlyph, i: usize, amount: f32) {
    let (u, a, b, v) = joint(g, i);
    let t = unit(vector(u, a));
    let q = unit(vector(b, v));
    let d = unit(t.lerp(q, 0.5));
    let p = a.lerp(b, 0.5);
    let m = u.dist(p).max(2.);
    let n = v.dist(p).max(2.);
    let x = pts(g, i);
    let k = x.len();
    x[k - 1] = a.lerp(p, amount);
    x[k - 2] = u.lerp(add(p, -d.x * m, -d.y * m), amount);
    let x = pts(g, i + 1);
    x[0] = b.lerp(p, amount);
    x[1] = v.lerp(add(p, d.x * n, d.y * n), amount);
}
// Only regularize explicit continuations which were already near-tangent
// in the original. Never classify a corner using the optimized geometry.
pub(super) fn selected(flat: &KageGlyph) -> Vec<usize> {
    (0..flat.entries.len().saturating_sub(1))
        .filter(|&i| {
            let a = part(flat, i);
            let b = part(flat, i + 1);
            let curve = |s: &KageStroke| matches!(s.kind, StrokeKind::Curve | StrokeKind::Cubic);
            let (d, angle) = measure(flat, i);
            curve(a) && curve(b) && a.tail == 8 && b.head == 32 && d <= 10. && angle <= 45.
        })
        .collect()
}
pub(super) fn run(selected: &[usize], original: &KageGlyph, reference: &[u8]) -> KageGlyph {
    if selected.is_empty() {
        return original.clone();
    }
    let mut active = vec![];
    for &i in selected {
        for k in i..=i + 1 {
            if !active.contains(&k) {
                active.push(k);
            }
        }
    }
    const PENALTY: f64 = 0.004;
    let loss = |g: &KageGlyph| {
        let strokes: Vec<_> = g
            .entries
            .iter()
            .enumerate()
            .map(|(i, _)| part(g, i).to_expanded_stroke().unwrap())
            .collect();
        let Ok(path) = render_strokes(&strokes, &RenderOptions::default()) else {
            return f64::INFINITY;
        };
        let mask = rasterize_kage_path(&path, 128);
        let (iou, soft) = compute_ious(&mask, reference);
        let residual = selected
            .iter()
            .map(|&k| {
                let (d, a) = measure(g, k);
                (a as f64 / 30.).min(3.).powi(2) + ((d as f64 - 2.).max(0.) / 6.).powi(2)
            })
            .sum::<f64>();
        1. - 0.45 * iou - 0.55 * soft + PENALTY * residual
    };
    let mut best = original.clone();
    let mut cost = loss(&best);
    for step in [3.0, 1.5, 0.7] {
        let mut test = |g: KageGlyph, b: &mut KageGlyph| {
            let e = loss(&g);
            if e + 1e-7 < cost {
                *b = g;
                cost = e
            }
        };
        for &i in selected {
            for amount in [1., 0.5, 0.25] {
                let mut g = best.clone();
                project(&mut g, i, amount);
                test(g, &mut best);
            }
            for (x, y) in [(step, 0.), (-step, 0.), (0., step), (0., -step)] {
                let mut g = best.clone();
                let p = pts(&mut g, i).last_mut().unwrap();
                *p = add(*p, x, y);
                let p = &mut pts(&mut g, i + 1)[0];
                *p = add(*p, x, y);
                test(g, &mut best);
            }
        }
        for &i in &active {
            for j in 0..part(&best, i).points.len() {
                for (x, y) in [(step, 0.), (-step, 0.), (0., step), (0., -step)] {
                    let mut g = best.clone();
                    let p = &mut pts(&mut g, i)[j];
                    *p = add(*p, x, y);
                    test(g, &mut best);
                }
            }
        }
    }
    best
}

/// Measure what moji's existing narrow flag and extended head tiers can
/// recover, keeping centerline geometry, stroke order and end style fixed.
pub(super) fn tiers(g: &KageGlyph, reference: &[u8]) -> KageGlyph {
    let score = |g: &KageGlyph| {
        let strokes: Vec<_> = g
            .entries
            .iter()
            .enumerate()
            .map(|(i, _)| part(g, i).to_expanded_stroke().unwrap())
            .collect();
        let Ok(path) = render_strokes(&strokes, &RenderOptions::default()) else {
            return f64::NEG_INFINITY;
        };
        let (iou, soft) = compute_ious(&rasterize_kage_path(&path, 128), reference);
        0.25 * iou + 0.75 * soft
    };
    let mut best = g.clone();
    let mut cost = score(g);
    for i in 0..g.entries.len() {
        let s = part(g, i);
        for tier in [0, 3, 6, 9] {
            for narrow in [false, true] {
                let mut trial = best.clone();
                let KageEntry::Stroke(ref mut stroke) = trial.entries[i] else {
                    unreachable!()
                };
                stroke.head = s.head % 1000 + 1000 * tier;
                stroke.narrow = narrow;
                let value = score(&trial);
                if value > cost + 1e-8 {
                    cost = value;
                    best = trial;
                }
            }
        }
    }
    best
}
