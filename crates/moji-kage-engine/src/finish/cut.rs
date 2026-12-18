//! Cut the end of one stroke in its own frame. In every frame ink runs
//! towards +x. The cut uses an actual curve intersection, including when
//! it falls in the middle of a cubic. The rest of the stroke is unchanged.
use crate::ribbon::normalize_positive_winding;
use kurbo::{Affine, BezPath, ParamCurve, ParamCurveExtrema, PathSeg, Point, Shape, Vec2};
use moji_kage_format::{ExpandedStroke, TailShape};

pub const AXES: [(f64, f64); 4] = [(1., 0.), (-0.8, 0.6), (0.8, 0.6), (0., 1.)];
const DEPTHS: [&[f64]; 4] = [
    &[180., 155., 134., 110., 92., 207.],
    &[187., 151., 115., 95.],
    &[184., 146., 115., 95.],
    &[166., 139., 111., 194.],
];

pub fn role(s: &ExpandedStroke) -> Option<usize> {
    let start = s.start_point();
    let end = s.end_point();
    let (x, y) = (end.x - start.x, end.y - start.y);
    use ExpandedStroke::Straight;
    use TailShape::*;
    match (s, s.tail().tail_shape()) {
        (Straight { .. }, Open) if x > 21. && y.abs() < 0.16 * x => Some(0),
        (_, SweepSharp) if x < -11. && y > 10. => Some(1),
        (ExpandedStroke::QuadCurve { .. } | ExpandedStroke::CubicCurve { .. }, Open)
            if x > 14. && y > 8.4 && s.head().raw.unsigned_abs() % 100 == 7 =>
        {
            Some(2)
        }
        (_, HookLeft) if y > 17. => Some(3),
        _ => None,
    }
}

#[derive(Debug, Clone)]
pub struct Cut {
    pub kind: usize,
    /// Centre of the seam in global 1000/em, with y increasing down.
    pub origin: Point,
    pub depth: f64,
    pub width: f64,
    /// Directions into the removed part on the two sides of the seam.
    pub dir: [Vec2; 2],
    /// From the negative side of the seam back to the positive side.
    body: BezPath,
    pub matrix: Affine,
}

#[derive(Clone, Copy)]
struct Hit {
    segment: usize,
    time: f64,
}
impl Hit {
    fn tangent(self, path: &[PathSeg]) -> Vec2 {
        let s = path[self.segment];
        let lo = (self.time - 1e-5).max(0.);
        let hi = (self.time + 1e-5).min(1.);
        (s.eval(hi) - s.eval(lo)).normalize()
    }
}

fn crossings(path: &[PathSeg], gate: f64) -> Option<(Hit, Hit)> {
    let (mut low, mut high) = (None, None);
    for (segment, curve) in path.iter().enumerate() {
        // Include tangencies and gaps between the sampled stations. A
        // single transverse seam must have precisely two intersections.
        let mut a = 0.;
        for b in curve.extrema().iter().copied().chain([1.]) {
            let ascending = curve.eval(a).x <= gate;
            if ascending != (curve.eval(b).x <= gate) {
                let slot = if ascending { &mut low } else { &mut high };
                if slot.is_some() {
                    return None;
                }
                let (mut left, mut right) = (a, b);
                for _ in 0..38 {
                    let m = 0.5 * (left + right);
                    if (curve.eval(m).x <= gate) == ascending {
                        left = m
                    } else {
                        right = m
                    }
                }
                *slot = Some(Hit {
                    segment,
                    time: 0.5 * (left + right),
                });
            }
            a = b;
        }
    }
    Some((low?, high?))
}

fn section(path: &[PathSeg], a: Hit, b: Hit) -> BezPath {
    let mut out = BezPath::new();
    out.move_to(path[a.segment].eval(a.time));
    let last = if b.segment < a.segment || (b.segment == a.segment && b.time <= a.time) {
        b.segment + path.len()
    } else {
        b.segment
    };
    for j in a.segment..=last {
        let from = if j == a.segment { a.time } else { 0. };
        let to = if j == last { b.time } else { 1. };
        if to - from <= 1e-10 {
            continue;
        }
        let curve = path[j % path.len()];
        let sub = if from == 0. && to == 1. {
            curve
        } else {
            curve.subsegment(from..to)
        };
        out.push(sub.as_path_el());
    }
    out
}

struct PreparedCut {
    kind: usize,
    shift: Affine,
    seg: Vec<PathSeg>,
    bb: kurbo::Rect,
    far: f64,
    rings: Vec<BezPath>,
}

impl PreparedCut {
    fn new(kind: usize, src: &BezPath) -> Option<Self> {
        let &(x, y) = AXES.get(kind)?;
        let shift = Affine::new([x * 5., -y * 5., y * 5., x * 5., 0., 0.]);
        let path = shift * src.clone();
        // A left hook consists of a separate flared polygon and the
        // downward bar. Only remove the former when wholly beyond the seam.
        let mut rings: Vec<_> = path
            .subpaths()
            .map(|p| BezPath::from_vec(p.to_vec()))
            .collect();
        if rings.is_empty() || rings.len() > if kind == 3 { 2 } else { 1 } {
            return None;
        }
        rings.sort_by(|a, b| {
            b.bounding_box()
                .width()
                .total_cmp(&a.bounding_box().width())
        });
        let mut main = rings.remove(0);
        if main.area() > 0. {
            main = main.reverse_subpaths()
        }
        let seg: Vec<_> = main.segments().collect();
        let bb = main.bounding_box();
        let far = path.bounding_box().x1;
        Some(Self {
            kind,
            shift,
            seg,
            bb,
            far,
            rings,
        })
    }

    fn at_depth(&self, depth: f64) -> Option<Cut> {
        let gate = self.far - depth;
        if gate < self.bb.x0 + 18.
            || self.rings.iter().any(|p| p.bounding_box().x0 < gate + 1.)
        {
            return None;
        }
        let (a, b) = crossings(&self.seg, gate)?;
        let enter = self.seg[a.segment].eval(a.time);
        let leave = self.seg[b.segment].eval(b.time);
        let width = enter.y - leave.y;
        if !([9., 8., 12., 16.][self.kind]..=[135., 163., 200., 185.][self.kind]).contains(&width) {
            return None;
        }
        let dir = [a.tangent(&self.seg), -b.tangent(&self.seg)];
        if dir
            .iter()
            .any(|d| !d.is_finite() || d.x < [0.982, 0.42, 0.38, 0.84][self.kind])
        {
            return None;
        }
        let center = enter.midpoint(leave);
        let matrix = Affine::translate(-center.to_vec2()) * self.shift;
        let body = Affine::translate(-center.to_vec2()) * section(&self.seg, b, a);
        Some(Cut {
            kind: self.kind,
            origin: Affine::scale(5.) * (self.shift.inverse() * center),
            depth,
            width,
            dir,
            body,
            matrix,
        })
    }
}

impl Cut {
    #[cfg(feature = "ink-models")]
    pub(super) fn depths(kind: usize) -> &'static [f64] {
        DEPTHS.get(kind).copied().unwrap_or(&[])
    }

    #[cfg(feature = "ink-models")]
    pub(super) fn body(&self) -> &BezPath {
        &self.body
    }

    #[cfg(feature = "ink-models")]
    pub(super) fn at_depth(kind: usize, src: &BezPath, depth: f64) -> Option<Self> {
        PreparedCut::new(kind, src)?.at_depth(depth)
    }

    pub fn new(kind: usize, src: &BezPath) -> Option<Self> {
        Self::limited(kind, src, f64::INFINITY)
    }

    pub(super) fn limited(kind: usize, src: &BezPath, limit: f64) -> Option<Self> {
        let prep = PreparedCut::new(kind, src)?;
        for &depth in DEPTHS[kind] {
            if depth > limit {
                continue;
            }
            if let Some(cut) = prep.at_depth(depth) {
                return Some(cut);
            }
        }
        None
    }

    pub fn points(&self) -> (Point, Point) {
        (
            Point::new(0., self.width / 2.),
            Point::new(0., -self.width / 2.),
        )
    }
    pub fn finish(&self, cap: &BezPath) -> Option<BezPath> {
        let (p, q) = self.points();
        let first = cap.segments().next()?.start();
        let last = cap.segments().last()?.end();
        if first.distance(p) > 1e-5 || last.distance(q) > 1e-5 {
            return None;
        }
        let mut dst = self.body.clone();
        dst.extend(cap.iter().skip(1));
        dst.close_path();
        if !dst.is_finite() || dst.area() >= 0. {
            return None;
        }
        dst.apply_affine(self.matrix.inverse());
        normalize_positive_winding(&mut dst);
        Some(dst)
    }
}
