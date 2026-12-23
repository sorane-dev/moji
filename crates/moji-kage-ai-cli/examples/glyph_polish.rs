//! Fit a traced outline to coverage residuals measured on its compiled font.
//! The derivative of ink area with respect to a control point is the boundary
//! integral of the outward normal times that point's Bernstein basis. The
//! caller re-renders each proposal. The linearization is never used for QA.
//!
//! Input is a single JSON header followed by glyph-major little-endian f32
//! residual planes. A NaN masks an unconstrained site. Output is SVG path data
//! in the same units as the input, one JSON string per glyph in a JSON array.

#[path = "glyph_polish/compact.rs"]
mod compact;
use kurbo::{Affine, BezPath, PathEl, Point, Shape, Vec2};
use serde::Deserialize;
use std::io::{self, BufRead, Read};

#[derive(Deserialize)]
struct Request {
    paths: Vec<String>,
    side: u32,
    grid: u32,
    simplify: f64,
    angle: f64,
    straighten: f64,
    levels: Vec<(usize, f64)>,
    /// Additional planes at the end use the integral canvas baseline.
    /// They may duplicate a requested FreeType size with a different phase.
    #[serde(default)]
    canvas_levels: usize,
    damping: f64,
    smoothing: f64,
    step: f64,
    limit: f64,
    iterations: usize,
}

#[derive(Clone, Copy)]
struct Piece {
    ids: [usize; 4],
    cubic: bool,
}

fn basis(t: f64, cubic: bool) -> [f64; 4] {
    let u = 1.0 - t;
    if cubic {
        [u * u * u, 3.0 * u * u * t, 3.0 * u * t * t, t * t * t]
    } else {
        [u, t, 0., 0.]
    }
}

impl Piece {
    fn line(a: usize, b: usize) -> Self {
        Self {
            ids: [a, b, b, b],
            cubic: false,
        }
    }
    fn eval(&self, points: &[Point], t: f64) -> Point {
        let mut v = Vec2::ZERO;
        for (id, w) in self.ids.into_iter().zip(basis(t, self.cubic)) {
            v += points[id].to_vec2() * w;
        }
        v.to_point()
    }
}

#[derive(Default)]
struct Geometry {
    points: Vec<Point>,
    pieces: Vec<Piece>,
    links: Vec<(usize, usize)>,
}

fn flat(start: Point, a: Point, b: Point, end: Point, tolerance: f64) -> bool {
    let d = end - start;
    let len = d.hypot();
    if tolerance <= 0. || len < 1e-8 {
        return false;
    }
    let u = d / len;
    let x = (a - start).dot(u);
    let y = (b - start).dot(u);
    x >= 0.
        && x <= y
        && y <= len
        && (a - start).cross(u).abs().max((b - start).cross(u).abs()) <= tolerance
}

impl Geometry {
    fn from_path(path: &BezPath, tolerance: f64) -> Result<Self, &'static str> {
        let mut g = Self::default();
        let mut first = None;
        let mut current = 0;
        for e in path.elements() {
            match *e {
                PathEl::MoveTo(p) => {
                    if first.is_some() {
                        return Err("open contour");
                    }
                    current = g.points.len();
                    first = Some(current);
                    g.points.push(p);
                }
                PathEl::ClosePath => {
                    let id = first.take().ok_or("unexpected close")?;
                    if current != id {
                        g.pieces.push(Piece::line(current, id));
                    }
                }
                _ => {
                    let id = first.ok_or("missing move")?;
                    let start = g.points[current];
                    let (end, controls) = match *e {
                        PathEl::LineTo(c) => (c, None),
                        PathEl::CurveTo(a, b, c) => (c, Some((a, b))),
                        PathEl::QuadTo(q, c) => (
                            c,
                            Some((start + (q - start) * (2. / 3.), c + (q - c) * (2. / 3.))),
                        ),
                        _ => unreachable!(),
                    };
                    let target = if (end - g.points[id]).hypot2() < 1e-14 {
                        id
                    } else {
                        g.points.push(end);
                        g.points.len() - 1
                    };
                    if let Some((a, b)) =
                        controls.filter(|&(a, b)| !flat(start, a, b, end, tolerance))
                    {
                        let k = g.points.len();
                        g.points.extend([a, b]);
                        g.pieces.push(Piece {
                            ids: [current, k, k + 1, target],
                            cubic: true,
                        });
                    } else if current != target {
                        g.pieces.push(Piece::line(current, target));
                    }
                    current = target;
                }
            }
        }
        if first.is_some() || g.pieces.is_empty() {
            return Err("empty or open outline");
        }
        for p in &g.pieces {
            for ids in p.ids.windows(2) {
                if ids[0] != ids[1] {
                    g.links.push((ids[0], ids[1]));
                }
            }
        }
        Ok(g)
    }

    fn path(&self) -> BezPath {
        let mut p = BezPath::new();
        let mut first = None;
        for item in &self.pieces {
            let [a, b, c, z] = item.ids;
            if first.is_none() {
                p.move_to(self.points[a]);
                first = Some(a);
            }
            if item.cubic {
                p.curve_to(self.points[b], self.points[c], self.points[z]);
            } else if Some(z) != first {
                p.line_to(self.points[z]);
            }
            if Some(z) == first {
                p.close_path();
                first = None;
            }
        }
        p
    }
}

struct Sample {
    pixel: usize,
    ids: [usize; 4],
    gradient: [Vec2; 4],
}

// Integrate each short chord up to the exact grid intersections. An integral
// is associated with a pixel so the two sides of a narrow counter interact.
struct Plane<'a> {
    side: usize,
    offset: usize,
    gain: f64,
    residuals: &'a [f64],
}

impl Plane<'_> {
    fn chord(
        &self,
        samples: &mut Vec<Sample>,
        piece: &Piece,
        start: Point,
        end: Point,
        t0: f64,
        dt: f64,
    ) {
        let v = end - start;
        if v.hypot2() < 1e-18 {
            return;
        }
        let mut t = 0.0;
        let normal = Vec2::new(v.y, -v.x) * self.gain;
        while t < 1. - 1e-10 {
            let point = start + v * (t + 1e-10);
            let x = point.x.floor();
            let y = point.y.floor();
            let next = |pos: f64, base: f64, diff: f64| {
                if diff.abs() < 1e-10 {
                    1.
                } else {
                    (base + f64::from(diff > 0.) - pos) / diff
                }
            };
            let u = next(start.x, x, v.x).min(next(start.y, y, v.y)).min(1.);
            if u <= t {
                break;
            }
            if x >= 0. && y >= 0. && x < self.side as f64 && y < self.side as f64 {
                let pixel = self.offset + y as usize * self.side + x as usize;
                if self.residuals[pixel].is_finite() {
                    let weights = basis(t0 + dt * (t + u) * 0.5, piece.cubic);
                    samples.push(Sample {
                        pixel,
                        ids: piece.ids,
                        gradient: weights.map(|w| normal * (w * (u - t))),
                    });
                }
            }
            t = u;
        }
    }
}

fn derivatives(geom: &Geometry, req: &Request, resid: &[f64]) -> Vec<Sample> {
    let mut output = Vec::new();
    let area = geom.path().area();
    let grid = f64::from(req.grid);
    let factor = grid / 256.;
    let mut offset = 0;
    for (i, &(side, weight)) in req.levels.iter().enumerate() {
        let n = side as f64;
        let scale = n / 256.;
        let plane = Plane {
            side,
            offset,
            gain: area.signum() * weight.sqrt() * scale,
            residuals: resid,
        };
        offset += side * side;
        // Mirror CFF coordinate rounding and the 26.6 baseline used by the
        // FreeType audit. Only the proposal needs this approximate geometry.
        let canvas = i >= req.levels.len() - req.canvas_levels;
        let origin = if canvas {
            (0.88 * n).round()
        } else {
            (0.88 * n).round() - (((0.88 * n).round() - 0.88 * n) * 64.).round() / 64.
        };
        let quant: Vec<_> = geom
            .points
            .iter()
            .map(|p| {
                let x = (p.x * factor).round();
                let y = (0.88 * grid).round() - (p.y * factor).round();
                if canvas {
                    Point::new(x * n / grid, origin - y * n / grid)
                } else {
                    Point::new(
                        (x * n / grid * 64.).round() / 64.,
                        origin - (y * n / grid * 64.).round() / 64.,
                    )
                }
            })
            .collect();
        for piece in &geom.pieces {
            let [a, b, c, z] = piece.ids;
            let mut start = quant[a];
            let steps = if piece.cubic {
                let bend = (quant[b] - start - (quant[c] - quant[b]))
                    .hypot()
                    .max((quant[c] - quant[b] - (quant[z] - quant[c])).hypot());
                ((10. * bend).sqrt().ceil() as usize).clamp(2, 192)
            } else {
                1
            };
            let dt = 1. / steps as f64;
            for k in 0..steps {
                let t = k as f64 * dt;
                let end = piece.eval(&quant, t + dt);
                plane.chord(&mut output, piece, start, end, t, dt);
                start = end;
            }
        }
    }
    output
}

fn transpose(samples: &[Sample], pixels: &[f64], out: &mut [Vec2]) {
    for row in samples {
        let value = pixels[row.pixel];
        for i in 0..4 {
            out[row.ids[i]] += row.gradient[i] * value;
        }
    }
}

fn inner(a: &[Vec2], b: &[Vec2]) -> f64 {
    a.iter().zip(b).map(|(x, y)| x.dot(*y)).sum()
}

fn displacement(g: &Geometry, req: &Request, residual: &[f64]) -> Vec<Vec2> {
    let samples = derivatives(g, req, residual);
    let n = g.points.len();
    let mut delta = vec![Vec2::ZERO; n];
    let mut r = delta.clone();
    let mut ap = delta.clone();
    let mut temp = vec![0.; residual.len()];
    transpose(&samples, residual, &mut r);
    let mut p = r.clone();
    let mut rr = inner(&r, &r);
    for _ in 0..req.iterations {
        if rr < 1e-14 {
            break;
        }
        temp.fill(0.);
        for s in &samples {
            for k in 0..4 {
                temp[s.pixel] += s.gradient[k].dot(p[s.ids[k]]);
            }
        }
        for i in 0..n {
            ap[i] = p[i] * req.damping;
        }
        for &(a, b) in &g.links {
            let v = (p[a] - p[b]) * req.smoothing;
            ap[a] += v;
            ap[b] -= v;
        }
        transpose(&samples, &temp, &mut ap);
        let alpha = rr / inner(&p, &ap);
        for i in 0..n {
            delta[i] += p[i] * alpha;
            r[i] -= ap[i] * alpha;
        }
        let next = inner(&r, &r);
        for i in 0..n {
            p[i] = r[i] + p[i] * (next / rr);
        }
        rr = next;
    }
    delta
}

fn apply(req: &Request, svg: &str, residual: &[f64]) -> Result<String, Box<dyn std::error::Error>> {
    let zoom = 256. / (10. * f64::from(req.side));
    let into_view = Affine::new([zoom, 0., 0., -zoom, 0., 256.]);
    let mut path = into_view * BezPath::from_svg(svg)?;
    if !path.is_finite()
        || path.is_empty()
        || path.bounding_box().width() > 512.
        || path.bounding_box().height() > 512.
    {
        return Err("invalid input path".into());
    }
    if req.simplify > 0. {
        path = compact::simplify(&path, req.simplify, req.angle);
    }
    let mut g = Geometry::from_path(&path, req.straighten)?;
    if !residual.is_empty() {
        let dx = displacement(&g, req, residual);
        for (p, d) in g.points.iter_mut().zip(dx) {
            let v = d * req.step;
            *p += v * (req.limit / v.hypot().max(req.limit));
        }
    }
    let mut out = into_view.inverse() * g.path();
    if !out.is_finite() {
        return Err("non-finite displacement".into());
    }
    out.apply_affine(Affine::scale(100.));
    let formatted = out
        .elements()
        .iter()
        .map(|e| match *e {
            PathEl::MoveTo(p) => PathEl::MoveTo((p.round().to_vec2() / 100.).to_point()),
            PathEl::LineTo(p) => PathEl::LineTo((p.round().to_vec2() / 100.).to_point()),
            PathEl::CurveTo(a, b, c) => PathEl::CurveTo(
                (a.round().to_vec2() / 100.).to_point(),
                (b.round().to_vec2() / 100.).to_point(),
                (c.round().to_vec2() / 100.).to_point(),
            ),
            _ => *e,
        })
        .collect::<BezPath>();
    Ok(formatted.to_svg())
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut input = io::stdin().lock();
    let mut line = String::new();
    input.read_line(&mut line)?;
    let req: Request = serde_json::from_str(&line)?;
    if req.side == 0
        || !matches!(req.grid, 2048 | 4096 | 8192 | 16000 | 16384)
        || req.damping <= 0.
        || req.smoothing < 0.
        || req.limit <= 0.
        || req.levels.len() > 48
        || req.canvas_levels > req.levels.len()
        || req.iterations > 128
        || req
            .levels
            .iter()
            .any(|(s, w)| *s == 0 || *s > 512 || *w <= 0.)
    {
        return Err("invalid fitting options".into());
    }
    let n: usize = req.levels.iter().map(|(s, _)| s * s).sum();
    let mut data = vec![0u8; 4 * n];
    let mut residual = vec![0.; n];
    let mut paths = Vec::new();
    for svg in &req.paths {
        input.read_exact(&mut data)?;
        let mut i = 0;
        for &(s, w) in &req.levels {
            for _ in 0..s * s {
                let value = f32::from_le_bytes(data[i * 4..i * 4 + 4].try_into()?);
                residual[i] = f64::from(value) * w.sqrt();
                i += 1;
            }
        }
        paths.push(apply(&req, svg, &residual)?);
    }
    serde_json::to_writer(io::stdout().lock(), &paths)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    fn setup() -> Request {
        Request {
            paths: Vec::new(),
            side: 256,
            grid: 4096,
            simplify: 0.,
            angle: 0.45,
            straighten: 0.,
            levels: vec![(256, 1.)],
            canvas_levels: 0,
            damping: 0.08,
            smoothing: 0.18,
            step: 0.8,
            limit: 0.23,
            iterations: 12,
        }
    }

    #[test]
    fn retains_closed_holes_and_removes_redundant_points() {
        let raw = "M100 100 L200 100 L800 100 L800 800 L100 800Z M300 300 V600 H600 V300 Z";
        let mut req = setup();
        req.simplify = 0.1;
        let before = BezPath::from_svg(raw).unwrap();
        let out = BezPath::from_svg(&apply(&req, raw, &[]).unwrap()).unwrap();
        assert!(out.elements().len() < before.elements().len());
        assert!((out.area() - before.area()).abs() < 1e-6);
        assert_eq!(out.winding(Point::new(400., 400.)), 0);
        assert_eq!(out.winding(Point::new(710., 410.)).abs(), 1);
    }

    #[test]
    fn increase_ink_on_either_side_of_a_hole() {
        let raw = "M100 100 L800 100 L800 800 L100 800Z M300 300 V600 H600 V300 Z";
        let req = setup();
        let before = BezPath::from_svg(raw).unwrap();
        let out = BezPath::from_svg(&apply(&req, raw, &vec![0.1; 65536]).unwrap()).unwrap();
        let pos = |p: &BezPath| {
            p.iter()
                .filter_map(|el| {
                    if let PathEl::MoveTo(a) = el {
                        Some(a)
                    } else {
                        None
                    }
                })
                .collect::<Vec<_>>()
        };
        let a = pos(&before);
        let b = pos(&out);
        assert!(out.area() > before.area());
        assert!(b[0].x < a[0].x && b[1].x > a[1].x);
        assert!((b[0] - a[0]).hypot() <= 10. * req.limit + 0.01);
    }

    #[test]
    fn ignores_masked_sites_and_never_opens_a_contour() {
        let raw = "M500 100 C700 100 900 120 900 150 L500 700 Z";
        let expected = BezPath::from_svg(raw).unwrap();
        let actual =
            BezPath::from_svg(&apply(&setup(), raw, &vec![f64::NAN; 65536]).unwrap()).unwrap();
        assert_eq!(expected, actual);
        assert!(apply(&setup(), "M0 0 L20 20", &[]).is_err());
    }

    #[test]
    fn solve_for_a_normal_shift_independent_of_winding() {
        for raw in ["M102 102h800v800h-800Z", "M102 102v800h800v-800Z"] {
            let req = setup();
            let mut residual = vec![0.; 65536];
            for row in 175..242 {
                residual[256 * row + 90] = 0.125;
            }
            let out = BezPath::from_svg(&apply(&req, raw, &residual).unwrap()).unwrap();
            let bounds = out.bounding_box();
            assert!(bounds.x1 > 902.5 && bounds.x1 < 903.5, "{bounds:?}");
            assert!((bounds.x0 - 102.).abs() < 0.2);
        }
    }
}
