//! Compare the physical ink of two unhinted outlines on a common 1000/em grid.
//!
//! Flatten cubics and quadratics, split at intersections, and test non-zero
//! winding on both sides of each piece. Hidden segments inside overlapping
//! strokes must not count as visible edges. Area uses a boundary integral.
//! Distances use length-weighted samples and exact point-to-segment queries.

use kurbo::{Point, Vec2};
use serde::{Deserialize, Serialize};
use std::{fs, io, path::PathBuf};
use ttf_parser::{Face, GlyphId, OutlineBuilder};

const TOL: f64 = 0.0125;
const STEP: f64 = 1.25;
const EPS: f64 = 1e-7;

#[derive(Deserialize)]
struct Request {
    reference: PathBuf,
    candidate: PathBuf,
    #[serde(default)]
    reference_face: u32,
    #[serde(default)]
    candidate_face: u32,
    glyphs: Vec<[u16; 2]>,
}

#[derive(Clone, Copy, Debug)]
struct Edge {
    a: Point,
    b: Point,
}

fn cross(a: Vec2, b: Vec2) -> f64 {
    a.x * b.y - a.y * b.x
}

impl Edge {
    fn delta(self) -> Vec2 {
        self.b - self.a
    }
    fn at(self, t: f64) -> Point {
        self.a + self.delta() * t
    }
    fn closest(self, q: Point) -> (f64, Point) {
        let d = self.delta();
        let mag = d.dot(d);
        let t = if mag > 0.0 {
            (q - self.a).dot(d) / mag
        } else {
            0.0
        };
        let p = self.at(t.clamp(0., 1.));
        let r = p - q;
        (r.dot(r), p)
    }
    fn low(self) -> f64 {
        self.a.y.min(self.b.y)
    }
    fn high(self) -> f64 {
        self.a.y.max(self.b.y)
    }
    fn key(self) -> [i64; 4] {
        let quant = |v: f64| (v / EPS).round() as i64;
        let a = [quant(self.a.x), quant(self.a.y)];
        let b = [quant(self.b.x), quant(self.b.y)];
        let (p, q) = if a < b { (a, b) } else { (b, a) };
        [p[0], p[1], q[0], q[1]]
    }
}

#[derive(Default)]
struct Pen {
    edges: Vec<Edge>,
    scale: f64,
    current: Point,
    first: Option<Point>,
    curves: usize,
    lines: usize,
}
impl Pen {
    fn point(&self, x: f32, y: f32) -> Point {
        Point::new(x as f64 * self.scale, y as f64 * self.scale)
    }
    fn add(&mut self, p: Point) {
        if (p - self.current).hypot() > EPS {
            self.edges.push(Edge {
                a: self.current,
                b: p,
            });
        }
        self.current = p;
    }
    fn cubic(&mut self, u: Point, v: Point, b: Point, depth: usize) {
        let chord = Edge { a: self.current, b };
        if depth >= 20 || chord.closest(u).0.max(chord.closest(v).0) <= TOL * TOL {
            self.add(b);
        } else {
            let l = self.current.midpoint(u);
            let m = u.midpoint(v);
            let r = v.midpoint(b);
            let i = l.midpoint(m);
            let j = m.midpoint(r);
            self.cubic(l, i, i.midpoint(j), depth + 1);
            self.cubic(j, r, b, depth + 1);
        }
    }
    fn outline(face: &Face<'_>, gid: u16) -> Result<Self, String> {
        let mut p = Self {
            scale: 1000. / face.units_per_em() as f64,
            ..Self::default()
        };
        if gid == 0 || face.outline_glyph(GlyphId(gid), &mut p).is_none() || p.edges.is_empty() {
            return Err(format!("empty outline at glyph {gid}"));
        }
        p.close();
        Ok(p)
    }
}
impl OutlineBuilder for Pen {
    fn move_to(&mut self, x: f32, y: f32) {
        self.close();
        self.current = self.point(x, y);
        self.first = Some(self.current);
    }
    fn line_to(&mut self, x: f32, y: f32) {
        self.lines += 1;
        self.add(self.point(x, y));
    }
    fn quad_to(&mut self, x1: f32, y1: f32, x: f32, y: f32) {
        let q = self.point(x1, y1);
        let b = self.point(x, y);
        self.curves += 1;
        self.cubic(self.current.lerp(q, 2. / 3.), b.lerp(q, 2. / 3.), b, 0);
    }
    fn curve_to(&mut self, x1: f32, y1: f32, x2: f32, y2: f32, x: f32, y: f32) {
        self.curves += 1;
        self.cubic(self.point(x1, y1), self.point(x2, y2), self.point(x, y), 0);
    }
    fn close(&mut self) {
        if let Some(p) = self.first.take() {
            self.add(p);
        }
    }
}

fn split(a: Edge, b: Edge, u: &mut Vec<f64>, v: &mut Vec<f64>) {
    let r = a.delta();
    let s = b.delta();
    let d = cross(r, s);
    let p = b.a - a.a;
    if d.abs() > 1e-13 {
        let t = cross(p, s) / d;
        let h = cross(p, r) / d;
        if (-EPS..=1. + EPS).contains(&t) && (-EPS..=1. + EPS).contains(&h) {
            if t > 0. && t < 1. {
                u.push(t)
            }
            if h > 0. && h < 1. {
                v.push(h)
            }
        }
    } else if cross(p, r).abs() <= 1e-10 {
        // Collinear coincidence may be partial, including a shared dot edge.
        for q in [b.a, b.b] {
            let t = (q - a.a).dot(r) / r.dot(r);
            if t > 0. && t < 1. {
                u.push(t)
            }
        }
        for q in [a.a, a.b] {
            let h = (q - b.a).dot(s) / s.dot(s);
            if h > 0. && h < 1. {
                v.push(h)
            }
        }
    }
}

fn arrangement(a: &[Edge], b: &[Edge]) -> Vec<Edge> {
    let mut work: Vec<_> = a.iter().chain(b).copied().collect();
    work.sort_unstable_by(|u, v| u.low().total_cmp(&v.low()));
    let mut cuts = vec![Vec::new(); work.len()];
    for (i, &p) in work.iter().enumerate() {
        let (select, other) = cuts.split_at_mut(i + 1);
        for (j, &q) in work[i + 1..].iter().enumerate() {
            if q.low() > p.high() + EPS {
                break;
            }
            if q.a.x.min(q.b.x) > p.a.x.max(p.b.x) + EPS
                || p.a.x.min(p.b.x) > q.a.x.max(q.b.x) + EPS
            {
                continue;
            }
            split(p, q, &mut select[i], &mut other[j]);
        }
    }
    let mut result = Vec::with_capacity(work.len());
    for (p, mut points) in work.into_iter().zip(cuts) {
        points.sort_unstable_by(f64::total_cmp);
        let mut last = p.a;
        for t in points.into_iter().chain([1.]) {
            let q = p.at(t);
            if (q - last).hypot() > EPS {
                result.push(Edge { a: last, b: q });
                last = q;
            }
        }
    }
    result.sort_unstable_by_key(|p| p.key());
    result.dedup_by_key(|p| p.key());
    result
}

struct Winding {
    y0: i32,
    buckets: Vec<Vec<Edge>>,
}
impl Winding {
    fn new(paths: &[Edge]) -> Self {
        let idx = |v: f64| (v / 4.).floor() as i32;
        let y0 = paths.iter().map(|p| idx(p.low())).min().unwrap_or(0);
        let y1 = paths.iter().map(|p| idx(p.high())).max().unwrap_or(0);
        let mut buckets = vec![Vec::new(); (y1 - y0 + 1) as usize];
        for &p in paths {
            if p.high() == p.low() {
                continue;
            }
            for i in idx(p.low())..=idx(p.high()) {
                buckets[(i - y0) as usize].push(p);
            }
        }
        Self { y0, buckets }
    }
    fn contains(&self, q: Point) -> bool {
        let idx = ((q.y / 4.).floor() as i32 - self.y0) as usize;
        let Some(edges) = self.buckets.get(idx) else {
            return false;
        };
        let mut n = 0;
        for &p in edges {
            let left = cross(p.delta(), q - p.a);
            if p.a.y <= q.y && p.b.y > q.y && left > 0. {
                n += 1
            }
            if p.b.y <= q.y && p.a.y > q.y && left < 0. {
                n -= 1
            }
        }
        n != 0
    }
}

#[derive(Default)]
struct Shape {
    edges: Vec<Edge>,
    area: f64,
}
impl Shape {
    fn add(&mut self, left: bool, right: bool, p: Edge) {
        if left != right {
            let edge = if left { p } else { Edge { a: p.b, b: p.a } };
            self.area += 0.5 * (edge.a.x * edge.b.y - edge.a.y * edge.b.x);
            self.edges.push(edge);
        }
    }
}
fn visible(a: &[Edge], b: &[Edge]) -> [Shape; 3] {
    let mut x = Shape::default();
    let mut y = Shape::default();
    let mut joint = Shape::default();
    let p = Winding::new(a);
    let q = Winding::new(b);
    for edge in arrangement(a, b) {
        let mid = edge.at(0.5);
        let v = edge.delta();
        let normal = Vec2::new(-v.y, v.x) * (EPS / v.hypot());
        let (l, r) = (mid + normal, mid - normal);
        let (pl, pr) = (p.contains(l), p.contains(r));
        let (ql, qr) = (q.contains(l), q.contains(r));
        x.add(pl, pr, edge);
        y.add(ql, qr, edge);
        joint.add(pl && ql, pr && qr, edge);
    }
    [x, y, joint]
}

struct Index<'a> {
    lo: Point,
    hi: Point,
    data: &'a [Edge],
    children: Option<Box<[Index<'a>; 2]>>,
}

impl<'a> Index<'a> {
    fn build(edges: &'a mut [Edge]) -> Self {
        let mut lo = edges[0].a;
        let mut hi = lo;
        for e in edges.iter() {
            for p in [e.a, e.b] {
                lo.x = lo.x.min(p.x);
                lo.y = lo.y.min(p.y);
                hi.x = hi.x.max(p.x);
                hi.y = hi.y.max(p.y);
            }
        }
        if edges.len() <= 8 {
            return Self {
                lo,
                hi,
                data: edges,
                children: None,
            };
        }
        let x_axis = hi.x - lo.x >= hi.y - lo.y;
        let sort = |e: Edge| if x_axis { e.a.x + e.b.x } else { e.a.y + e.b.y };
        let n = edges.len() / 2;
        edges.select_nth_unstable_by(n, |a, b| sort(*a).total_cmp(&sort(*b)));
        let (l, r) = edges.split_at_mut(n);
        Self {
            lo,
            hi,
            data: &[],
            children: Some(Box::new([Self::build(l), Self::build(r)])),
        }
    }
    fn bound(&self, q: Point) -> f64 {
        let dx = 0f64.max(self.lo.x - q.x).max(q.x - self.hi.x);
        let dy = 0f64.max(self.lo.y - q.y).max(q.y - self.hi.y);
        dx * dx + dy * dy
    }
    fn search(&self, q: Point, best: &mut (f64, Edge)) {
        if let Some(children) = &self.children {
            let a = children[0].bound(q);
            let b = children[1].bound(q);
            let k = usize::from(b < a);
            if a.min(b) < best.0 {
                children[k].search(q, best)
            }
            if a.max(b) < best.0 {
                children[1 - k].search(q, best)
            }
        } else {
            for &edge in self.data {
                let d = edge.closest(q).0;
                if d < best.0 {
                    *best = (d, edge)
                }
            }
        }
    }
}

#[derive(Serialize)]
struct Statistics {
    mean: f64,
    p95: f64,
    p99: f64,
    peak: f64,
    above_one: f64,
    above_two: f64,
    angle: f64,
    reference_length: f64,
    candidate_length: f64,
    reference_area: f64,
    candidate_area: f64,
    vector_iou: f64,
    commands: [usize; 2],
    worst: [f64; 2],
    reverse: bool,
}
#[derive(Default)]
struct Measure {
    mass: f64,
    sum: f64,
    angle: f64,
    worst: f64,
    point: Point,
    reverse: bool,
    events: Vec<(f64, f64)>,
}
impl Measure {
    fn run(&mut self, src: &[Edge], target: &mut [Edge], reverse: bool) {
        let table = Index::build(target);
        for &p in src {
            let d = p.delta();
            let length = d.hypot();
            let count = (length / STEP).ceil() as usize;
            let w = length / count as f64;
            for j in 0..count {
                let sample = p.at((j as f64 + 0.5) / count as f64);
                let mut best = (f64::INFINITY, p);
                table.search(sample, &mut best);
                let error = best.0.sqrt();
                let n = best.1.delta();
                let angle = cross(d, n).abs().atan2(d.dot(n));
                self.angle += w * angle.to_degrees();
                self.events.push((error, w));
                self.mass += w;
                self.sum += w * error;
                if self.worst < error {
                    self.worst = error;
                    self.point = sample;
                    self.reverse = reverse;
                }
            }
        }
    }
    fn above(&self, d: f64) -> f64 {
        self.events
            .iter()
            .filter(|x| x.0 > d)
            .map(|x| x.1)
            .sum::<f64>()
            / self.mass
    }
    fn quantile(&self, q: f64) -> f64 {
        let mut end = q * self.mass;
        for (d, w) in &self.events {
            end -= w;
            if end <= 0. {
                return *d;
            }
        }
        self.worst
    }
}

fn compare(a: &Pen, b: &Pen) -> Result<Statistics, String> {
    let [mut x, mut y, intersection] = visible(&a.edges, &b.edges);
    let joint = intersection.area;
    if !(x.area > 0. && y.area > 0. && joint >= -0.005 && joint <= x.area.min(y.area) + 0.005) {
        return Err(format!(
            "invalid ink areas {}, {}, {}",
            x.area, y.area, joint
        ));
    }
    let mut measure = Measure::default();
    measure.run(&x.edges, &mut y.edges, false);
    let reference_length = measure.mass;
    measure.run(&y.edges, &mut x.edges, true);
    measure.events.sort_unstable_by(|p, q| p.0.total_cmp(&q.0));
    Ok(Statistics {
        mean: measure.sum / measure.mass,
        p95: measure.quantile(0.95),
        p99: measure.quantile(0.99),
        peak: measure.worst,
        above_one: measure.above(1.),
        above_two: measure.above(2.),
        angle: measure.angle / measure.mass,
        reference_length,
        candidate_length: measure.mass - reference_length,
        reference_area: x.area,
        candidate_area: y.area,
        vector_iou: (joint / (x.area + y.area - joint)).clamp(0., 1.),
        commands: [a.curves + a.lines, b.curves + b.lines],
        worst: [measure.point.x, measure.point.y],
        reverse: measure.reverse,
    })
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Request = serde_json::from_reader(io::stdin().lock())?;
    let source = fs::read(args.reference)?;
    let candidate = fs::read(args.candidate)?;
    let reference = Face::parse(&source, args.reference_face)?;
    let output = Face::parse(&candidate, args.candidate_face)?;
    let mut rows = Vec::with_capacity(args.glyphs.len());
    for [a, b] in args.glyphs {
        let src = Pen::outline(&reference, a)?;
        let dst = Pen::outline(&output, b)?;
        rows.push(compare(&src, &dst).map_err(|e| format!("pair {a}/{b}: {e}"))?);
    }
    serde_json::to_writer(io::stdout().lock(), &rows)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    fn square(x: f32, y: f32, s: f32) -> Pen {
        let mut p = Pen {
            scale: 1.,
            ..Pen::default()
        };
        p.move_to(x, y);
        p.line_to(x + s, y);
        p.line_to(x + s, y + s);
        p.line_to(x, y + s);
        p.close();
        p
    }
    fn reverse(a: &mut Pen) {
        for edge in &mut a.edges {
            std::mem::swap(&mut edge.a, &mut edge.b);
        }
    }
    #[test]
    fn identity_and_reversal() {
        let a = square(0., 0., 10.);
        let mut b = square(0., 0., 10.);
        reverse(&mut b);
        let x = compare(&a, &b).unwrap();
        assert_eq!(x.vector_iou, 1.);
        assert_eq!(x.reference_area, 100.);
        assert!((x.reference_length - 40.).abs() < 1e-9);
        assert!(x.mean < 1e-10 && x.angle < 1e-10);
    }
    #[test]
    fn shared_partial_and_intersecting_edges() {
        let a = square(0., 0., 10.);
        for (dx, dy, expected) in [
            (5., 0., 1. / 3.),
            (8., 6., 8. / 192.),
            (10., 0., 0.),
            (12., 20., 0.),
        ] {
            let b = square(dx, dy, 10.);
            let x = compare(&a, &b).unwrap();
            assert!((x.vector_iou - expected).abs() < 1e-10);
            assert!((x.reference_length - 40.).abs() < 1e-10);
            assert!(x.mean > 0.);
        }
    }
    #[test]
    fn hidden_strokes_do_not_add_perimeter() {
        let mut a = square(0., 0., 10.);
        let mut b = square(0., 0., 10.);
        a.edges.extend(square(2., 2., 6.).edges);
        b.edges.extend(square(0., 0., 10.).edges);
        let x = compare(&a, &b).unwrap();
        assert_eq!(x.vector_iou, 1.);
        assert!((x.reference_length - 40.).abs() < 1e-9);
        assert!((x.candidate_length - 40.).abs() < 1e-9);
        assert_eq!(x.reference_area, 100.);
        assert_eq!(x.candidate_area, 100.);
    }
    #[test]
    fn holes_count_on_both_sides() {
        let mut a = square(0., 0., 10.);
        let b = square(0., 0., 10.);
        let mut hole = square(2., 2., 6.);
        reverse(&mut hole);
        a.edges.extend(hole.edges);
        let x = compare(&a, &b).unwrap();
        assert!((x.reference_length - 64.).abs() < 1e-9);
        assert!((x.candidate_length - 40.).abs() < 1e-9);
        assert_eq!(x.reference_area, 64.);
        assert_eq!(x.vector_iou, 0.64);
        assert!((x.mean - 48. / 104.).abs() < 1e-9);
        assert!((x.p95 - 2.).abs() < 1e-10);
    }
    #[test]
    fn overlapping_union_and_complement() {
        let mut a = square(0., 0., 10.);
        let mut b = square(5., 5., 10.);
        a.edges.extend(b.edges.iter().copied());
        reverse(&mut b);
        let result = compare(&a, &b).unwrap();
        assert_eq!(result.reference_area, 175.);
        assert!((result.reference_length - 60.).abs() < 1e-7);
        assert!((result.vector_iou - 100. / 175.).abs() < 1e-9);
    }
    #[test]
    fn equivalent_quadratic_and_cubic() {
        let mut a = Pen {
            scale: 1.,
            ..Pen::default()
        };
        let mut b = Pen {
            scale: 1.,
            ..Pen::default()
        };
        a.move_to(0., 0.);
        a.quad_to(30., 60., 60., 0.);
        a.close();
        b.move_to(0., 0.);
        b.curve_to(20., 40., 40., 40., 60., 0.);
        b.close();
        let x = compare(&a, &b).unwrap();
        assert!(x.peak < 1e-5);
        assert!((x.reference_area - 1200.).abs() < 1.);
    }
}
