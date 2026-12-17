//! Geometric veto in native KAGE coordinates (200/em). No reference
//! outline here. A neighbouring stroke can prevent the *local* change,
//! without discarding valid work on the rest of the glyph.
use super::cut::Cut;
use kurbo::{BezPath, PathEl, Point, Rect, Shape, flatten};

#[derive(Clone, Copy, Debug, PartialEq, Eq, serde::Serialize)]
pub enum Decision {
    Changed,
    NoCut,
    Unsupported,
    Fold,
    Bounds,
    Contact,
    Gap,
    Paper,
}

#[derive(Clone, Copy)]
pub(super) struct Edge {
    pub(super) a: Point,
    pub(super) b: Point,
    pub(super) rect: Rect,
}

impl Edge {
    fn new(a: Point, b: Point) -> Self {
        Self {
            a,
            b,
            rect: Rect::from_points(a, b),
        }
    }
    fn distance2(self, p: Point) -> f64 {
        let v = self.b - self.a;
        let t = (p - self.a).dot(v) / v.hypot2().max(1e-12);
        p.distance_squared(self.a + v * t.clamp(0., 1.))
    }
    fn gap2(self, q: Self) -> f64 {
        self.distance2(q.a)
            .min(self.distance2(q.b))
            .min(q.distance2(self.a))
            .min(q.distance2(self.b))
    }
    fn hit(self, q: Self) -> Option<Point> {
        let v = self.b - self.a;
        let w = q.b - q.a;
        let d = v.cross(w);
        if d.abs() < 1e-12 {
            return None;
        }
        let h = q.a - self.a;
        let (s, t) = (h.cross(w) / d, h.cross(v) / d);
        if (-1e-8..=1.00000001).contains(&s) && (-1e-8..=1.00000001).contains(&t) {
            Some(self.a + v * s)
        } else {
            None
        }
    }
    fn trim(self, cut: &Cut) -> Option<Self> {
        let p = (cut.matrix * self.a).x;
        let q = (cut.matrix * self.b).x;
        if p.max(q) <= 1e-5 {
            return None;
        }
        if p.min(q) >= 0. {
            return Some(self);
        }
        let split = self.a.lerp(self.b, p / (p - q));
        Some(if p < 0. {
            Self::new(split, self.b)
        } else {
            Self::new(self.a, split)
        })
    }
}

fn near(a: Rect, b: Rect, r: f64) -> bool {
    !(b.x0 > a.x1 + r || a.x0 > b.x1 + r || b.y0 > a.y1 + r || a.y0 > b.y1 + r)
}

pub(super) fn edges(path: &BezPath, tol: f64) -> Vec<Edge> {
    let mut out = vec![];
    let (mut first, mut last) = (Point::ZERO, Point::ZERO);
    flatten(path.iter(), tol, |op| {
        let p = match op {
            PathEl::MoveTo(x) => {
                first = x;
                last = x;
                return;
            }
            PathEl::LineTo(x) => x,
            PathEl::ClosePath => first,
            _ => unreachable!(),
        };
        if last.distance_squared(p) > 1e-12 {
            out.push(Edge::new(last, p))
        }
        last = p;
    });
    out
}

fn simple(line: &[Edge]) -> bool {
    for (i, &a) in line.iter().enumerate() {
        for &b in line.iter().skip(i + 2) {
            if near(a.rect, b.rect, 0.) && (a.hit(b).is_some() || a.gap2(b) < 1e-12) {
                return false;
            }
        }
    }
    true
}

pub(super) struct Layer {
    bounds: Rect,
    path: BezPath,
    outline: std::cell::OnceCell<Vec<Edge>>,
}
impl Layer {
    pub(super) fn new(path: BezPath) -> Self {
        Self {
            bounds: path.bounding_box(),
            path,
            outline: std::cell::OnceCell::new(),
        }
    }
    pub(super) fn edges(&self) -> &[Edge] {
        self.outline.get_or_init(|| edges(&self.path, 0.035))
    }
    pub(super) fn path(&self) -> &BezPath {
        &self.path
    }
}

const AIR: f64 = 2.25;

fn measure(ink: &[Edge], other: &Layer) -> (f64, Vec<Point>) {
    let mut gap2 = AIR * AIR;
    let mut hits = vec![];
    if !ink.iter().any(|v| near(v.rect, other.bounds, AIR)) {
        return (AIR, hits);
    }
    for &v in ink {
        if !near(v.rect, other.bounds, AIR) {
            continue;
        }
        for &e in other.edges() {
            if !near(v.rect, e.rect, AIR) {
                continue;
            }
            if let Some(p) = v.hit(e) {
                if hits.iter().all(|q: &Point| q.distance_squared(p) > 0.0064) {
                    hits.push(p)
                }
                gap2 = 0.;
            } else if gap2 > 0. {
                gap2 = gap2.min(v.gap2(e))
            }
        }
    }
    (gap2.sqrt(), hits)
}

fn contact(before: &[Point], after: &[Point]) -> bool {
    if before.len() != after.len() {
        return false;
    }
    let mut rest = after.to_vec();
    for p in before {
        let Some((j, d)) = rest
            .iter()
            .enumerate()
            .map(|(i, q)| (i, p.distance(*q)))
            .min_by(|a, b| a.1.total_cmp(&b.1))
        else {
            return false;
        };
        if d > 1.2 {
            return false;
        }
        rest.swap_remove(j);
    }
    true
}

fn covers(point: Point, edges: &[Edge]) -> bool {
    let mut count = 0;
    for &Edge { a, b, .. } in edges {
        if (a.y > point.y) == (b.y > point.y) {
            continue;
        }
        let t = (point.y - a.y) / (b.y - a.y);
        if a.x + (b.x - a.x) * t > point.x {
            count += if a.y < b.y { 1 } else { -1 }
        }
    }
    count != 0
}

pub(super) fn examine(
    idx: usize,
    cut: &Cut,
    cap: &BezPath,
    next: &Layer,
    all: &[Layer],
) -> Decision {
    use Decision::*;
    let old = &all[idx];
    let a = old.bounds;
    let b = next.bounds;
    // Do not authorize a new incursion outside the em square.
    if b.x0 < a.x0.min(0.) - 0.05
        || b.y0 < a.y0.min(0.) - 0.05
        || b.x1 > a.x1.max(200.) + 0.05
        || b.y1 > a.y1.max(200.) + 0.05
    {
        return Bounds;
    }
    let bb = cap.bounding_box();
    if bb.x0 < -0.00001 || bb.x1 > cut.depth + 9. || cap.area() >= 0. {
        return Fold;
    }
    let dest = cut.matrix.inverse() * cap.clone();
    let after = edges(&dest, 0.022);
    if after.is_empty() || !simple(&after) {
        return Fold;
    }
    let before: Vec<Edge> = old.edges().iter().filter_map(|e| e.trim(cut)).collect();
    let box_of = |line: &[Edge]| line.iter().map(|e| e.rect).reduce(|a, b| a.union(b));
    let Some(bounds) = box_of(&before).zip(box_of(&after)).map(|(a, b)| a.union(b)) else {
        return NoCut;
    };
    for (j, other) in all.iter().enumerate() {
        if idx == j || !near(bounds, other.bounds, AIR) {
            continue;
        }
        let (g0, h0) = measure(&before, other);
        let (g1, h1) = measure(&after, other);
        if !contact(&h0, &h1) {
            return Contact;
        }
        // New tangency, or narrowing a tight gap. Let at most one
        // flattening interval of numerical noise through.
        if h0.is_empty() && g1 + 0.085 < g0 {
            return Gap;
        }
        if h0.is_empty()
            && other.edges().iter().any(|e| {
                bounds.contains(e.a) && covers(e.a, old.edges()) != covers(e.a, next.edges())
            })
        {
            return Contact;
        }
    }
    Changed
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn no_loop() {
        let mut p = BezPath::new();
        p.move_to((0., -1.));
        p.line_to((4., 1.));
        p.line_to((1., 1.));
        p.line_to((3., -1.));
        assert!(!simple(&edges(&p, 0.05)));
    }
    #[test]
    fn displaced_or_lost_contact() {
        let a = Point::new(1., 2.);
        let b = Point::new(9., 7.);
        assert!(contact(&[a, b], &[b, a]));
        assert!(!contact(&[a, b], &[a, a]));
        assert!(!contact(&[a], &[]));
    }
}
