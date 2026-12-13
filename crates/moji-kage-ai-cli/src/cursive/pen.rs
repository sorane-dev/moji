//! Infer pen-down runs from ordered strokes. Use 128 px for the base fit.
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
    fit_parameters(paths, reference, false);
}

pub(super) fn fit_parameters(paths: &mut [BrushPath], reference: &[u8], widths_only: bool) {
    adjust(paths, reference, widths_only, &[3., 2., 1.2, 0.7, 0.4, 0.2]);
}

// An independent candidate for tight turns. Keep the smaller movements local
// and re-evaluate against the simpler alternatives after quantization.
pub(super) fn fine(paths: &[BrushPath], reference: &[u8]) -> Vec<BrushPath> {
    let mut trial = paths.to_vec();
    for path in &mut trial {
        subdivide(path, 22.);
    }
    adjust(&mut trial, reference, false, &[1., 0.6, 0.3, 0.2, 0.1]);
    quantize(&mut trial);
    trial
}

// A poor starting skeleton can place whole strokes outside the local search
// radius. Rebuild a separate brush only, keeping the original KAGE intact.
pub(super) fn retrace(t: &TargetGlyph, reference: &[u8]) -> Option<Vec<BrushPath>> {
    let glyph = moji_kage_ai::skeleton_trace::trace_target_to_kage(t);
    if glyph.entries.is_empty() {
        return None;
    }
    let mut paths = infer(t, &glyph, reference, true);
    fit(&mut paths, reference);
    prune(&mut paths, reference, t);
    quantize(&mut paths);
    refine(&mut paths, t, reference);
    Some(fine(&paths, reference))
}

// Recover detached marks and gaps without rebuilding well aligned strokes.
// Bound the extra paths and require a nontrivial region of missing ink.
pub(super) fn fill(
    t: &TargetGlyph,
    reference: &[u8],
    base: &[BrushPath],
) -> Option<Vec<BrushPath>> {
    let ink = draw(base, 128);
    let missing: Vec<f32> = reference
        .iter()
        .zip(&ink)
        .map(|(&r, &i)| if r >= 160 && i < 96 { 1. } else { 0. })
        .collect();
    if missing.iter().sum::<f32>() < 16. {
        return None;
    }
    let features = moji_glyph_io::extract_features_from_ink(&missing, 128);
    let strokes =
        moji_kage_ai::skeleton_trace::extract_strokes_from_features(&features, t.script_hint, 4);
    let mut extras: Vec<_> = strokes.iter().map(|s| convert(t, s)).collect();
    extras.sort_by(|a, b| {
        let len = |p: &BrushPath| p.start.dist(p.curves.last().unwrap().end);
        len(b).total_cmp(&len(a))
    });
    extras.retain(|p| p.start.dist(p.curves.last().unwrap().end) >= 5.);
    if extras.is_empty() {
        return None;
    }
    let mut trial = base.to_vec();
    trial.extend(extras.into_iter().take(4));
    adjust(&mut trial, reference, false, &[1.5, 1., 0.6, 0.3, 0.2, 0.1]);
    quantize(&mut trial);
    prune(&mut trial, reference, t);
    Some(trial)
}

// The sweep uses max alpha. Keep a prefix of already updated paths and
// suffixes of paths still to update, rather than repainting the glyph for
// every coordinate. Large inputs fall back to one path at a time.
fn coordinate_pass(
    paths: &mut [BrushPath],
    size: usize,
    mut update: impl FnMut(usize, &mut BrushPath, &[u8]),
) {
    if size * size * paths.len() > 16 * 1024 * 1024 {
        for i in 0..paths.len() {
            let mut rest = draw(&paths[..i], size);
            paint(&paths[i + 1..], size, &mut rest).unwrap();
            update(i, &mut paths[i], &rest);
        }
        return;
    }
    let mut suffix = Vec::with_capacity(paths.len());
    let mut mask = vec![0; size * size];
    for path in paths.iter().rev() {
        suffix.push(mask.clone());
        paint(std::slice::from_ref(path), size, &mut mask).unwrap();
    }
    mask.fill(0);
    for (i, path) in paths.iter_mut().enumerate() {
        let mut other = suffix.pop().unwrap();
        for (x, &y) in other.iter_mut().zip(&mask) {
            *x = (*x).max(y);
        }
        update(i, path, &other);
        paint(std::slice::from_ref(path), size, &mut mask).unwrap();
    }
}

// Partial sums reproduce compute_ious on the full image. Only the bounding
// box of the moving curves needs to be cleared and scored on each trial.
#[derive(Clone, Copy, Default)]
struct Overlap {
    inter: u32,
    union: u32,
    soft_inter: u32,
    soft_union: u32,
}
impl Overlap {
    fn add(&mut self, row: &[u8], target: &[u8]) {
        let (mut a, mut b, mut c, mut d) = (0, 0, 0, 0);
        for (&x, &y) in row.iter().zip(target) {
            a += u32::from((x & y) >> 7);
            b += u32::from((x | y) >> 7);
            c += u32::from(x.min(y));
            d += u32::from(x.max(y));
        }
        self.inter += a;
        self.union += b;
        self.soft_inter += c;
        self.soft_union += d;
    }
    fn value(self) -> f64 {
        let ratio = |a: u32, b: u32| if b == 0 { 1. } else { a as f64 / b as f64 };
        0.25 * ratio(self.inter, self.union) + 0.75 * ratio(self.soft_inter, self.soft_union)
    }
}

#[derive(Clone, Copy)]
enum Search {
    All,
    Widths,
    FixedStart,
}

fn optimize_path(
    path: &mut BrushPath,
    indices: &[usize],
    rest: &[u8],
    reference: &[u8],
    size: usize,
    search: Search,
    step: f32,
) {
    let mut ink = rest.to_vec();
    let mut cost = f64::INFINITY;
    let mut trial = BrushPath {
        start: path.start,
        radius: path.radius,
        curves: Vec::with_capacity(2),
    };
    // Endpoints influence the next curve too. Reuse all other curves in
    // this path for the whole group of parameters.
    for k in 0..path.curves.len() {
        let end = (k + 2).min(path.curves.len());
        let mut fixed = rest.to_vec();
        if k > 0 {
            let left = BrushPath {
                start: path.start,
                radius: path.radius,
                curves: path.curves[..k].to_vec(),
            };
            paint(&[left], size, &mut fixed).unwrap();
        }
        if end < path.curves.len() {
            let right = BrushPath {
                start: path.curves[end - 1].end,
                radius: path.curves[end - 1].end_radius,
                curves: path.curves[end..].to_vec(),
            };
            paint(&[right], size, &mut fixed).unwrap();
        }
        let start = if k == 0 {
            path.start
        } else {
            path.curves[k - 1].end
        };
        let mut lo = start;
        let mut hi = start;
        let mut maxr = if k == 0 {
            path.radius
        } else {
            path.curves[k - 1].end_radius
        };
        for c in &path.curves[k..end] {
            maxr = maxr.max(c.mid_radius).max(c.end_radius);
            for v in [c.c1, c.c2, c.end] {
                lo.x = lo.x.min(v.x);
                lo.y = lo.y.min(v.y);
                hi.x = hi.x.max(v.x);
                hi.y = hi.y.max(v.y);
            }
        }
        let scale = size as f32 / 200.;
        let margin = (maxr + 2. * step + 1.) * scale + 2.;
        let x0 = ((lo.x * scale - margin) as usize).min(size);
        let x1 = ((hi.x * scale + margin) as usize).min(size);
        let y0 = ((lo.y * scale - margin) as usize).min(size);
        let y1 = ((hi.y * scale + margin) as usize).min(size);
        let mut outer = Overlap::default();
        outer.add(&fixed[..y0 * size], &reference[..y0 * size]);
        for y in y0..y1 {
            let line = y * size;
            outer.add(&fixed[line..line + x0], &reference[line..line + x0]);
            outer.add(
                &fixed[line + x1..line + size],
                &reference[line + x1..line + size],
            );
        }
        outer.add(&fixed[y1 * size..], &reference[y1 * size..]);
        let mut loss = |p: &BrushPath| {
            trial.start = if k == 0 { p.start } else { p.curves[k - 1].end };
            trial.radius = if k == 0 {
                p.radius
            } else {
                p.curves[k - 1].end_radius
            };
            trial.curves.clear();
            trial.curves.extend_from_slice(&p.curves[k..end]);
            for y in y0..y1 {
                let range = y * size + x0..y * size + x1;
                ink[range.clone()].copy_from_slice(&fixed[range]);
            }
            paint(std::slice::from_ref(&trial), size, &mut ink).unwrap();
            let mut total = outer;
            for y in y0..y1 {
                let range = y * size + x0..y * size + x1;
                total.add(&ink[range.clone()], &reference[range]);
            }
            #[cfg(test)]
            {
                let mut full = rest.to_vec();
                paint(std::slice::from_ref(p), size, &mut full).unwrap();
                assert_eq!(total.value(), score(&full, reference));
            }
            penalty(p, indices) - total.value()
        };
        if k == 0 {
            cost = loss(path);
        }
        let first = if k == 0 && !matches!(search, Search::FixedStart) {
            0
        } else {
            3 + 8 * k
        };
        for n in first..3 + 8 * (k + 1) {
            let (x, width) = param(path, n);
            if matches!(search, Search::Widths) && !width {
                continue;
            }
            let orig = *x;
            let mut best = orig;
            for sign in [1., -1.] {
                let value = orig + sign * step * if width { 0.65 } else { 1. };
                *param(path, n).0 = if width {
                    value.clamp(0.6, 10.)
                } else {
                    (10. * value).round().clamp(-8000., 8000.) / 10.
                };
                let score = loss(path);
                if score + 1e-8 < cost {
                    cost = score;
                    best = *param(path, n).0;
                }
            }
            *param(path, n).0 = best;
        }
    }
}

// Optimize the old cap and the added segments only, freezing the incoming stroke.
pub(super) fn fit_terminal(
    paths: &mut [BrushPath],
    index: usize,
    high: &[u8],
    extra: &[BrushCurve],
) {
    let size = high.len().isqrt();
    let path = &mut paths[index];
    let last = path.curves.pop().unwrap();
    let mut local = BrushPath {
        start: path.curves.last().map_or(path.start, |c| c.end),
        radius: path.curves.last().map_or(path.radius, |c| c.end_radius),
        curves: vec![last],
    };
    local.curves.extend_from_slice(extra);
    let mut rest = draw(&paths[..index], size);
    paint(&paths[index + 1..], size, &mut rest).unwrap();
    let path = &mut paths[index];
    if !path.curves.is_empty() {
        paint(std::slice::from_ref(path), size, &mut rest).unwrap();
    }
    for step in [1.5, 1., 0.6, 0.4, 0.2, 0.1] {
        optimize_path(&mut local, &[], &rest, high, size, Search::FixedStart, step);
    }
    quantize(std::slice::from_mut(&mut local));
    path.curves.extend(local.curves);
}

pub(super) fn adjust(paths: &mut [BrushPath], reference: &[u8], widths_only: bool, steps: &[f32]) {
    let size = reference.len().isqrt();
    let joins: Vec<_> = paths.iter().map(smooth_indices).collect();
    let search = if widths_only {
        Search::Widths
    } else {
        Search::All
    };
    for &step in steps {
        coordinate_pass(paths, size, |i, path, rest| {
            optimize_path(path, &joins[i], rest, reference, size, search, step)
        });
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

// A misplaced thin segment can be a local optimum: changing its radius or
// one handle in isolation adds ink in the wrong place. Move the whole run
// (or an endpoint with its handle) and reset width in the same trial.
fn relocate(paths: &mut [BrushPath], t: &TargetGlyph, reference: &[u8]) {
    for i in 0..paths.len() {
        let mut rest = draw(&paths[..i], 128);
        paint(&paths[i + 1..], 128, &mut rest).unwrap();
        let p = &mut paths[i];
        let mut ink = rest.clone();
        let mut loss = |trial: &BrushPath| {
            ink.copy_from_slice(&rest);
            if paint(std::slice::from_ref(trial), 128, &mut ink).is_err() {
                return f64::INFINITY;
            }
            1. - score(&ink, reference) + 0.00015 * distant_ink(t, &ink) as f64
        };
        let mut best = loss(p);
        let thin = p.radius < 1.6
            || p.curves
                .iter()
                .any(|c| c.mid_radius < 1.6 || c.end_radius < 1.6);
        if !thin && distant_ink(t, &draw(std::slice::from_ref(p), 128)) == 0 {
            continue;
        }
        for mode in 0..3 {
            let orig = p.clone();
            for d in [4., 9., 15., 23., 32.] {
                for (dx, dy) in [
                    (d, 0.),
                    (-d, 0.),
                    (0., d),
                    (0., -d),
                    (d, d),
                    (d, -d),
                    (-d, d),
                    (-d, -d),
                ] {
                    let shift = |p: &mut P| {
                        p.x += dx;
                        p.y += dy;
                    };
                    let mut q = orig.clone();
                    if mode == 0 {
                        shift(&mut q.start);
                        for c in &mut q.curves {
                            shift(&mut c.c1);
                            shift(&mut c.c2);
                            shift(&mut c.end);
                        }
                    } else if mode == 1 {
                        shift(&mut q.start);
                        shift(&mut q.curves[0].c1);
                    } else {
                        let c = q.curves.last_mut().unwrap();
                        shift(&mut c.c2);
                        shift(&mut c.end);
                    }
                    if thin {
                        q.radius = radius(t, q.start);
                        let mut start = q.start;
                        for c in &mut q.curves {
                            c.mid_radius = radius(t, c.sample(start, 1., 0.5).0);
                            c.end_radius = radius(t, c.end);
                            start = c.end;
                        }
                    }
                    let value = loss(&q);
                    if value + 1e-6 < best {
                        *p = q;
                        best = value;
                    }
                }
            }
        }
    }
}

// Exact de Casteljau subdivision supplies two additional independent handles
// at a long span's midpoint, retaining its original tangent and radius.
pub(super) fn subdivide(path: &mut BrushPath, min_length: f32) {
    let mut start = path.start;
    let mut r = path.radius;
    let mut curves = Vec::new();
    for &c in &path.curves {
        if min_length == 0. || start.dist(c.c1) + c.c1.dist(c.c2) + c.c2.dist(c.end) > min_length {
            let a = start.lerp(c.c1, 0.5);
            let b = c.c1.lerp(c.c2, 0.5);
            let d = c.c2.lerp(c.end, 0.5);
            curves.push(BrushCurve {
                c1: a,
                c2: a.lerp(b, 0.5),
                end: c.sample(start, r, 0.5).0,
                mid_radius: c.sample(start, r, 0.25).1,
                end_radius: c.mid_radius,
            });
            curves.push(BrushCurve {
                c1: b.lerp(d, 0.5),
                c2: d,
                end: c.end,
                mid_radius: c.sample(start, r, 0.75).1,
                end_radius: c.end_radius,
            });
        } else {
            curves.push(c)
        }
        start = c.end;
        r = c.end_radius;
    }
    path.curves = curves;
}

// Uniform splits keep the mapping from each KAGE stroke to its radii reversible.
// Never quantize the new control points or move the centerline during this pass.
pub(super) fn refine_widths(paths: &mut Vec<BrushPath>, t: &TargetGlyph, reference: &[u8]) -> u8 {
    let mut best = draw(paths, 128);
    let mut trial = paths.clone();
    let mut depth = 0;
    for split in 1..=2 {
        for path in &mut trial {
            subdivide(path, 0.);
        }
        fit_parameters(&mut trial, reference, true);
        let ink = draw(&trial, 128);
        if score(&ink, reference) > score(&best, reference) + 0.0001
            && prefer(t, reference, &ink, &best)
        {
            paths.clone_from(&trial);
            best = ink;
            depth = split;
        }
    }
    depth
}

pub(super) fn refine(paths: &mut Vec<BrushPath>, t: &TargetGlyph, reference: &[u8]) {
    let mut current = draw(paths, 128);
    for split in [false, true] {
        let mut trial = paths.clone();
        if split {
            for p in &mut trial {
                subdivide(p, 42.)
            }
        } else {
            relocate(&mut trial, t, reference)
        }
        fit(&mut trial, reference);
        quantize(&mut trial);
        let candidate = draw(&trial, 128);
        if score(&candidate, reference) > score(&current, reference) + 0.0001
            && prefer(t, reference, &candidate, &current)
        {
            *paths = trial;
            current = candidate;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn refit_recovers_a_displaced_hairline() {
        let line = |y, r| BrushPath {
            start: P::new(30., y),
            radius: r,
            curves: vec![BrushCurve {
                c1: P::new(75., y),
                c2: P::new(110., y),
                end: P::new(160., y),
                mid_radius: r,
                end_radius: r,
            }],
        };
        let reference = draw(&[line(100., 5.)], 128);
        let t = build_target_glyph(
            "test",
            floats(&reference),
            ScriptHint::Kuzushiji,
            0.95,
            1,
            false,
        );
        let mut paths = vec![line(77., 0.6)];
        assert_eq!(compute_ious(&draw(&paths, 128), &reference).0, 0.);
        refine(&mut paths, &t, &reference);
        assert!(compute_ious(&draw(&paths, 128), &reference).0 > 0.95);
        assert!(paths[0].curves[0].mid_radius > 4.);
    }

    #[test]
    fn local_scoring_matches_full_repaint_on_multi_curve_paths() {
        let curve = BrushCurve {
            c1: P::new(26., 12.),
            c2: P::new(38., -6.),
            end: P::new(50., 4.),
            mid_radius: 6.,
            end_radius: 3.,
        };
        let mut path = BrushPath {
            start: P::new(-1., 3.),
            radius: 4.,
            curves: vec![curve],
        };
        subdivide(&mut path, 0.);
        subdivide(&mut path, 0.);
        let mut second = path.clone();
        second.start = P::new(39., 32.);
        let mut paths = [path, second];
        for size in [128, 384] {
            let reference = draw(&paths, size);
            paths[0].curves[2].end.y += 2.;
            // The test build checks each trial against a full repaint.
            adjust(&mut paths, &reference, false, &[1., 0.4]);
            assert!(!draw(&paths, size).iter().all(|v| *v == 0));
        }
    }

    #[test]
    fn subdivision_preserves_geometry() {
        let c = BrushCurve {
            c1: P::new(11., 70.),
            c2: P::new(35., 140.),
            end: P::new(169., 150.),
            mid_radius: 5.,
            end_radius: 2.,
        };
        let mut p = BrushPath {
            start: P::new(50., 10.),
            radius: 1.,
            curves: vec![c],
        };
        subdivide(&mut p, 42.);
        assert_eq!(p.curves.len(), 2);
        for j in 0..=20 {
            let t = j as f32 / 20.;
            let q = if t < 0.5 {
                p.curves[0].sample(p.start, p.radius, 2. * t)
            } else {
                p.curves[1].sample(p.curves[0].end, c.mid_radius, 2. * t - 1.)
            };
            assert!(q.0.dist(c.sample(p.start, p.radius, t).0) < 0.0001);
        }
        assert_eq!(p.curves[0].end_radius, c.mid_radius);
    }
}
