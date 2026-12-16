//! Measure a corridor of white paper in the outlines that will actually print.
//!
//! The diameter of a sliding disk is expressed in the caller's coordinates.
//! No reference glyph, fixed raster size or stroke order is needed.
//! Compare the intersection-graph method of Cabello & Kerber,
//! <https://arxiv.org/abs/1502.03690>. Here the obstacles are the capsules
//! swept by the flattened edges. We process their contacts in order of
//! diameter and retain the edge pair that first separates the two probes.
use kurbo::{BezPath, PathEl, Point};
use serde::Serialize;
use std::collections::BTreeMap;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Limit {
    /// At least one probe starts in ink or on an outline.
    Ink,
    /// There is no path even for a point.
    Separated,
    /// Two edges close the last remaining route.
    Neck,
    /// Ink reaches the first or second probe before any neck closes.
    Start,
    End,
    /// The requested maximum diameter was reached.
    AtLeast,
}

#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Passage {
    pub limit: Limit,
    pub diameter: f64,
    /// Two points of contact in the flattened outlines for a neck.
    /// For Start/End, the limiting probe and its closest point in ink.
    pub witness: Option<[[f64; 2]; 2]>,
    /// Indices into the supplied layers. One index is repeated when
    /// the witness lies in one layer.
    pub layers: Option<[usize; 2]>,
}

fn bare(limit: Limit, diameter: f64) -> Passage {
    Passage {
        limit,
        diameter,
        witness: None,
        layers: None,
    }
}

#[derive(Clone, Copy)]
struct Probes {
    start: Point,
    end: Option<Point>,
}

impl Probes {
    // Signed intersection with a horizontal half-ray. Include one end
    // only, so a vertex on the ray is counted exactly once.
    fn crossings(self, a: Point, b: Point) -> i32 {
        winding(a, b, self.start) - self.end.map_or(0, |p| winding(a, b, p))
    }
}

fn winding(a: Point, b: Point, p: Point) -> i32 {
    if a.y <= p.y && b.y > p.y && (b - a).cross(p - a) > 0. {
        1
    } else if b.y <= p.y && a.y > p.y && (b - a).cross(p - a) < 0. {
        -1
    } else {
        0
    }
}

fn project(p: Point, a: Point, b: Point) -> Point {
    let d = b - a;
    let u = d.hypot2();
    if u == 0. {
        a
    } else {
        a + d * ((p - a).dot(d) / u).clamp(0., 1.)
    }
}

#[derive(Clone, Copy)]
struct Edge {
    a: Point,
    b: Point,
    layer: usize,
    ring: usize,
    // Crossings along the contour from its first vertex to a.
    lift: i32,
}

impl Edge {
    fn left(self) -> f64 {
        self.a.x.min(self.b.x)
    }
    fn closest(self, other: Edge) -> (Point, Point) {
        let (a, b, c, d) = (self.a, self.b, other.a, other.b);
        let (v, w) = (b - a, d - c);
        let det = v.cross(w);
        if det != 0. {
            let t = (c - a).cross(w) / det;
            let u = (c - a).cross(v) / det;
            if (0. ..=1.).contains(&t) && (0. ..=1.).contains(&u) {
                let p = a + v * t;
                return (p, p);
            }
        }
        // This also handles collinear and overlapping segments.
        [
            (a, project(a, c, d)),
            (b, project(b, c, d)),
            (project(c, a, b), c),
            (project(d, a, b), d),
        ]
        .into_iter()
        .min_by(|(a, b), (c, d)| a.distance_squared(*b).total_cmp(&c.distance_squared(*d)))
        .unwrap()
    }
}

const MAX_EDGES: usize = 32_768;
const MAX_PAIRS: usize = 12_000_000;

fn lines(
    paths: &[BezPath],
    probes: Probes,
    tol: f64,
) -> Result<(Vec<Edge>, usize, Option<Limit>), &'static str> {
    let mut edges = Vec::new();
    let mut rings = 0;
    let mut separated = false;
    let mut in_ink = false;
    let error = tol * tol;
    for (layer, path) in paths.iter().enumerate() {
        if path.elements().len() > MAX_EDGES || !path.is_finite() {
            return Err("invalid aperture outline");
        }
        // Ink is nonzero-winding within each layer, then combined by
        // union. As with a filled SVG path, close every open subpath.
        let mut start_ink = 0;
        let mut end_ink = 0;
        let mut lift = 0;
        let mut first = None;
        let mut last = None;
        let mut line =
            |a: Point, b: Point, ring: usize, prefix: &mut i32| -> Result<(), &'static str> {
                if a == b {
                    return Ok(());
                }
                if edges.len() >= MAX_EDGES {
                    return Err("aperture outline too complex");
                }
                edges.push(Edge {
                    a,
                    b,
                    layer,
                    ring,
                    lift: *prefix,
                });
                let start = winding(a, b, probes.start);
                let end = probes.end.map_or(0, |p| winding(a, b, p));
                start_ink += start;
                end_ink += end;
                *prefix += start - end;
                Ok(())
            };
        for el in path.elements().iter().copied().chain([PathEl::ClosePath]) {
            if matches!(el, PathEl::MoveTo(_) | PathEl::ClosePath) {
                if let (Some(a), Some(b)) = (last, first) {
                    line(a, b, rings, &mut lift)?;
                    separated |= lift != 0;
                    rings += 1;
                    lift = 0;
                }
                first = if let PathEl::MoveTo(p) = el {
                    Some(p)
                } else {
                    None
                };
                last = first;
                continue;
            }
            let a = last.ok_or("outline must start with move")?;
            match el {
                PathEl::LineTo(b) => {
                    line(a, b, rings, &mut lift)?;
                    last = Some(b);
                }
                PathEl::QuadTo(c, b) => {
                    let arc = [a, a.lerp(c, 2. / 3.), b.lerp(c, 2. / 3.), b];
                    flatten(arc, error, 0, &mut |p, q| line(p, q, rings, &mut lift))?;
                    last = Some(b);
                }
                PathEl::CurveTo(c, d, b) => {
                    flatten([a, c, d, b], error, 0, &mut |p, q| {
                        line(p, q, rings, &mut lift)
                    })?;
                    last = Some(b);
                }
                _ => unreachable!(),
            }
        }
        in_ink |= start_ink != 0 || end_ink != 0;
    }
    let status = if in_ink {
        Some(Limit::Ink)
    } else if separated {
        Some(Limit::Separated)
    } else {
        None
    };
    Ok((edges, rings, status))
}

/// Bound the distance from the control polygon to its finite chord.
/// This also checks collinear curves that reverse at one of the ends.
fn flatten(
    [a, b, c, d]: [Point; 4],
    err: f64,
    depth: u8,
    line: &mut impl FnMut(Point, Point) -> Result<(), &'static str>,
) -> Result<(), &'static str> {
    if project(b, a, d).distance_squared(b) <= err && project(c, a, d).distance_squared(c) <= err {
        return line(a, d);
    }
    if depth >= 28 {
        return Err("aperture tolerance too small");
    }
    let p = a.midpoint(b);
    let q = b.midpoint(c);
    let r = c.midpoint(d);
    let u = p.midpoint(q);
    let v = q.midpoint(r);
    let m = u.midpoint(v);
    flatten([a, p, u, m], err, depth + 1, line)?;
    flatten([m, v, r, d], err, depth + 1, line)
}

/// Preserve the accumulated signed ray crossing to a common root.
/// A cycle with nonzero crossing separates our probes.
struct Walks {
    parent: Vec<usize>,
    height: Vec<u8>,
    offset: Vec<i64>,
}
impl Walks {
    fn new(n: usize) -> Self {
        Self {
            parent: (0..n).collect(),
            height: vec![0; n],
            offset: vec![0; n],
        }
    }
    fn find(&mut self, i: usize) -> (usize, i64) {
        let up = self.parent[i];
        if up != i {
            let (root, delta) = self.find(up);
            self.parent[i] = root;
            self.offset[i] += delta;
        }
        (self.parent[i], self.offset[i])
    }
    fn separates(&mut self, a: usize, b: usize, cross: i32) -> bool {
        let (x, l) = self.find(a);
        let (y, r) = self.find(b);
        let step = i64::from(cross) + l - r;
        if x == y {
            return step != 0;
        }
        if self.height[x] < self.height[y] {
            self.parent[x] = y;
            self.offset[x] = -step;
        } else {
            self.parent[y] = x;
            self.offset[y] = step;
            if self.height[x] == self.height[y] {
                self.height[x] += 1;
            }
        }
        false
    }
}

#[derive(Clone, Copy)]
struct Bridge {
    squared: f64,
    points: [Point; 2],
    layers: [usize; 2],
}

impl Bridge {
    fn finish(self, kind: Limit, scale: f64) -> Passage {
        Passage {
            diameter: self.squared.sqrt() * scale,
            witness: Some(self.points.map(|p| [p.x, p.y])),
            layers: Some(self.layers),
            limit: kind,
        }
    }
}

/// Test a route to `end`, or to the exterior if `end` is `None`.
///
/// `tolerance` is the flattening error in the source units. A neck within
/// twice the tolerance of zero should be rechecked at finer precision.
/// `maximum` is a diameter, not a radius. Ink uses nonzero fill separately
/// in each layer. To test a completed font, supply all its contours together
/// in one layer. The original outline is never modified.
pub fn measure(
    paths: &[BezPath],
    start: Point,
    end: Option<Point>,
    tolerance: f64,
    maximum: f64,
) -> Result<Passage, &'static str> {
    if !start.is_finite()
        || end.is_some_and(|p| !p.is_finite())
        || !tolerance.is_finite()
        || tolerance <= 0.
        || !maximum.is_finite()
        || maximum <= 0.
    {
        return Err("invalid aperture probe");
    }
    let probes = Probes { start, end };
    let (mut edges, n, initial) = lines(paths, probes, tolerance)?;
    let mut answer = bare(Limit::AtLeast, maximum);
    for e in &edges {
        let mut limit = |p: Point, kind| {
            let q = project(p, e.a, e.b);
            let d = p.distance_squared(q);
            if d * 4. <= answer.diameter * answer.diameter {
                answer = Bridge {
                    squared: d,
                    points: [p, q],
                    layers: [e.layer; 2],
                }
                .finish(kind, 2.);
            }
        };
        limit(start, Limit::Start);
        if let Some(p) = end {
            limit(p, Limit::End);
        }
    }
    if answer.diameter <= f64::EPSILON || initial == Some(Limit::Ink) {
        return Ok(bare(Limit::Ink, 0.));
    }
    if initial == Some(Limit::Separated) {
        return Ok(bare(Limit::Separated, 0.));
    }
    // A capsule pair overlaps once its centre segments are at most one
    // diameter apart. The endpoints of the shortest bridge and the two
    // adjacent subsegments give a path through that pair. Keep only the
    // cheapest encounter for a given pair of rings and crossing difference.
    edges.sort_by(|a, b| a.left().total_cmp(&b.left()));
    let bound = answer.diameter;
    let mut tested = 0;
    let mut joins = BTreeMap::<(usize, usize, i32), Bridge>::new();
    for (i, &s) in edges.iter().enumerate() {
        let right = s.a.x.max(s.b.x) + bound;
        let bottom = s.a.y.max(s.b.y) + bound;
        let top = s.a.y.min(s.b.y) - bound;
        for &t in &edges[i + 1..] {
            if t.left() > right {
                break;
            }
            tested += 1;
            if tested > MAX_PAIRS {
                return Err("too many aperture edge pairs");
            }
            if t.a.y.max(t.b.y) < top || t.a.y.min(t.b.y) > bottom {
                continue;
            }
            let (a, b) = s.closest(t);
            let squared = a.distance_squared(b);
            if squared >= bound * bound {
                continue;
            }
            let cross = s.lift
                + probes.crossings(s.a, a)
                + probes.crossings(a, b)
                + probes.crossings(b, t.a)
                - t.lift;
            if s.ring == t.ring && cross == 0 {
                continue;
            }
            let key = if s.ring <= t.ring {
                (s.ring, t.ring, cross)
            } else {
                (t.ring, s.ring, -cross)
            };
            let bridge = Bridge {
                squared,
                points: [a, b],
                layers: [s.layer, t.layer],
            };
            if joins.len() > MAX_EDGES * 8 {
                return Err("too many aperture contacts");
            }
            joins
                .entry(key)
                .and_modify(|old| {
                    if squared < old.squared {
                        *old = bridge
                    }
                })
                .or_insert(bridge);
        }
    }
    let mut pairs: Vec<_> = joins.into_iter().collect();
    pairs.sort_by(|a, b| a.1.squared.total_cmp(&b.1.squared));
    let mut walks = Walks::new(n);
    for ((a, b, delta), event) in pairs {
        if walks.separates(a, b, delta) {
            return Ok(event.finish(
                if event.squared > 0. {
                    Limit::Neck
                } else {
                    Limit::Separated
                },
                1.,
            ));
        }
    }
    Ok(answer)
}

#[cfg(test)]
mod tests {
    use super::*;
    use kurbo::{Affine, Rect, Shape};

    fn block(x0: f64, y0: f64, x1: f64, y1: f64) -> BezPath {
        Rect::new(x0, y0, x1, y1).to_path(0.01)
    }
    fn wall(gap: f64) -> Vec<BezPath> {
        let s = gap * 0.5;
        vec![
            block(0., 0., 10., 100.),
            block(0., 0., 100., 10.),
            block(0., 90., 100., 100.),
            block(90., 0., 100., 50. - s),
            block(90., 50. + s, 100., 100.),
        ]
    }
    fn corridor(paths: &[BezPath], p: Point, end: Option<Point>) -> Passage {
        measure(paths, p, end, 0.001, 200.).unwrap()
    }

    #[test]
    fn tiled_walls_leave_a_gap_independent_of_path_order() {
        let p = Point::new(40., 50.);
        for width in [0.01, 1., 4., 15., 24.] {
            let mut cells = wall(width);
            let out = corridor(&cells, p, None);
            assert_eq!(out.limit, Limit::Neck);
            assert!((out.diameter - width).abs() < 1e-9);
            let [a, b] = out.witness.unwrap().map(|[x, y]| Point::new(x, y));
            assert!((a.distance(b) - width).abs() < 1e-9);
            let mut ids = out.layers.unwrap();
            ids.sort_unstable();
            assert_eq!(ids, [3, 4]);
            cells.reverse();
            let rotated = Affine::rotate(0.39) * Affine::scale_non_uniform(-1., 1.);
            for path in &mut cells {
                *path = rotated * &*path;
            }
            let out = corridor(&cells, rotated * p, None);
            assert_eq!(out.limit, Limit::Neck);
            assert!((out.diameter - width).abs() < 1e-9);
        }
    }

    #[test]
    fn a_counter_is_white_but_has_no_route_out() {
        let p = Point::new(50., 50.);
        let hole = BezPath::from_svg("M0 0 H100 V100 H0 Z M10 10 V90 H90 V10 Z").unwrap();
        let paths = std::slice::from_ref(&hole);
        assert_eq!(corridor(paths, p, None).limit, Limit::Separated);
        assert_eq!(corridor(paths, Point::new(5., 25.), None).limit, Limit::Ink);
        assert_eq!(
            corridor(paths, Point::new(10., 25.), None).limit,
            Limit::Ink
        );
        let q = Point::new(25., 35.);
        let inside = corridor(paths, p, Some(q));
        assert_eq!(inside.limit, Limit::End);
        assert_eq!(inside.diameter, 30.);
        let other = corridor(paths, q, Some(p));
        assert_eq!(other.limit, Limit::Start);
        assert_eq!(other.diameter, inside.diameter);
        for gap in [0., -0.4] {
            assert_eq!(corridor(&wall(gap), p, None).limit, Limit::Separated);
        }
    }

    #[test]
    fn two_inside_sites_may_be_separated_by_a_neck() {
        let ring = BezPath::from_svg("M0 0 H100 V100 H0 Z M10 10 V90 H90 V10 Z").unwrap();
        let paths = [ring, block(48., 1., 52., 44.), block(48., 56., 52., 97.)];
        let a = Point::new(27., 47.);
        let b = Point::new(74., 49.);
        assert_eq!(corridor(&paths, a, None).limit, Limit::Separated);
        let route = corridor(&paths, a, Some(b));
        assert_eq!(route.limit, Limit::Neck);
        assert_eq!(route.diameter, 12.);
        assert_eq!(corridor(&paths, b, Some(a)).diameter, 12.);
    }

    #[test]
    fn single_contour_and_smooth_sides() {
        for svg in [
            "M0 0 H100 V45 H90 V10 H10 V90 H90 V55 H100 V100 H0 Z",
            "M0 0 H100 V42 Q95 48 90 42 V10 H10 V90 H90 V58 Q95 52 100 58 V100 H0 Z",
            "M0 0 H100 V42 C99 46 91 46 90 42 V10 H10 V90 H90 V58 C91 54 99 54 100 58 V100 H0 Z",
        ] {
            let paths = [BezPath::from_svg(svg).unwrap()];
            let p = Point::new(50., 40.);
            let q = corridor(&paths, p, None);
            assert_eq!(q.limit, Limit::Neck);
            assert!((q.diameter - 10.).abs() < 0.003, "{q:?}");
            let capped = measure(&paths, p, None, 0.01, 6.).unwrap();
            assert_eq!(capped, bare(Limit::AtLeast, 6.));
        }
    }

    #[test]
    fn prefer_the_widest_of_two_exits() {
        let mut cells = wall(3.);
        cells[0] = block(0., 0., 10., 29.);
        cells.push(block(0., 40., 10., 100.));
        let result = corridor(&cells, Point::new(50., 50.), None);
        assert_eq!(result.diameter, 11.);
        assert_eq!(result.limit, Limit::Neck);
    }

    #[test]
    fn reject_bad_arguments_and_ignore_zero_length_segments() {
        let point = Point::new(1., 2.);
        assert!(measure(&[], point, None, 0., 1.).is_err());
        assert!(measure(&[], point, Some((f64::NAN, 2.).into()), 0.1, 1.).is_err());
        let mut path = BezPath::new();
        path.move_to(point);
        path.line_to(point);
        assert_eq!(corridor(&[path], point, None), bare(Limit::AtLeast, 200.));
    }
}
