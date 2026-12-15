//! Optical adjustments on real periodic Béziers, on the CPU or in Wasm.
//! Units are 128 per em. Closed cubic i stores P0,P1,P2 and reuses the next
//! P0. In the y-down plane the outer contours have negative signed area.
use std::{
    cell::RefCell,
    ops::{Add, Mul, Sub},
};

const E: f64 = 1e-9;
const EM: f64 = 128.;
const GRID: f64 = 0.128;
const GX: [f64; 6] = [
    0.033765242898423975,
    0.16939530676686776,
    0.38069040695840156,
    0.6193095930415985,
    0.8306046932331322,
    0.966234757101576,
];
const GW: [f64; 6] = [
    0.08566224618958517,
    0.1803807865240693,
    0.23395696728634552,
    0.23395696728634552,
    0.1803807865240693,
    0.08566224618958517,
];

#[derive(Default, Clone, Copy, Debug)]
struct P(f64, f64);
impl P {
    fn dot(self, q: P) -> f64 {
        self.0 * q.0 + self.1 * q.1
    }
    fn cross(self, q: P) -> f64 {
        self.0 * q.1 - self.1 * q.0
    }
    fn length(self) -> f64 {
        self.dot(self).sqrt()
    }
    fn turn(self) -> Self {
        P(-self.1, self.0)
    }
    fn norm(self) -> Self {
        self * self.length().max(E).recip()
    }
    fn snap(self) -> Self {
        P(
            (self.0 / GRID).round() * GRID,
            (self.1 / GRID).round() * GRID,
        )
    }
    fn times(self, q: P) -> Self {
        P(self.0 * q.0, self.1 * q.1)
    }
    fn max_abs(self) -> f64 {
        self.0.abs().max(self.1.abs())
    }
}
impl Add for P {
    type Output = Self;
    fn add(self, q: P) -> Self {
        P(self.0 + q.0, self.1 + q.1)
    }
}
impl Sub for P {
    type Output = Self;
    fn sub(self, q: P) -> Self {
        P(self.0 - q.0, self.1 - q.1)
    }
}
impl Mul<f64> for P {
    type Output = Self;
    fn mul(self, q: f64) -> Self {
        P(self.0 * q, self.1 * q)
    }
}

type Cubic = [P; 3];

#[derive(Debug)]
struct Order {
    next: Vec<usize>,
    prev: Vec<usize>,
    loops: Vec<std::ops::Range<usize>>,
}
impl Order {
    fn new(ns: &[usize]) -> Self {
        let mut next = vec![];
        let mut prev = vec![];
        let mut loops = vec![];
        for &n in ns {
            let i = next.len();
            loops.push(i..i + n);
            for j in 0..n {
                next.push(i + (j + 1) % n);
                prev.push(i + (j + n - 1) % n);
            }
        }
        Order { next, prev, loops }
    }
}

fn at([a, b, c]: Cubic, d: P, t: f64) -> (P, P) {
    let u = 1. - t;
    let p = a * (u * u * u) + b * (3. * t * u * u) + c * (3. * t * t * u) + d * (t * t * t);
    let h = ((b - a) * (u * u) + (c - b) * (2. * t * u) + (d - c) * (t * t)) * 3.;
    (p, h)
}

#[derive(Default, Clone, Copy, Debug)]
struct Body {
    area: f64,
    center: P,
    spread: P,
    tilt: f64,
}
impl Body {
    fn darkness(self) -> f64 {
        self.area / (self.spread.0 * self.spread.1 * (1. - self.tilt.powi(2)).sqrt())
    }
    fn target(y: &[f64]) -> Option<Self> {
        let body = Body {
            area: y[0].exp() * EM * EM,
            center: P(y[1], y[2]) * EM,
            spread: P(y[3].exp(), y[4].exp()) * EM,
            tilt: y[5].clamp(-0.97, 0.97),
        };
        (body.area > 1.
            && body.area < 1.3 * EM * EM
            && body.center.max_abs() < EM * 2.
            && body.spread.max_abs() < EM
            && body.spread.0 > 0.05
            && body.spread.1 > 0.05)
            .then_some(body)
    }
    fn write(self, out: &mut Vec<f64>) {
        out.extend([
            (self.area / (EM * EM)).ln(),
            self.center.0 / EM,
            self.center.1 / EM,
            (self.spread.0 / EM).ln(),
            (self.spread.1 / EM).ln(),
            self.tilt,
        ]);
    }
}

// For a homogeneous monomial f of degree n, its area integral equals
// integral f(x,y) (x dy - y dx)/(n+2). Six Gauss samples suffice for
// quadratics on a cubic, as the leading degree-five terms cancel.
fn body(g: &Order, shape: &[Cubic]) -> Option<Body> {
    let c = P(64., 64.);
    let (mut s, mut m, mut u, mut v, mut w) = (0., P::default(), 0., 0., 0.);
    for (j, &seg) in shape.iter().enumerate() {
        let d = shape[g.next[j]][0];
        for k in 0..6 {
            let (p, t) = at(seg, d, GX[k]);
            let x = p - c;
            let da = GW[k] * t.cross(x);
            s += da * 0.5;
            m = m + x * (da / 3.);
            u += da * x.0 * x.0 * 0.25;
            v += da * x.1 * x.1 * 0.25;
            w += da * x.0 * x.1 * 0.25;
        }
    }
    if !s.is_finite() || s.abs() < 0.05 {
        return None;
    }
    let mean = m * (1. / s);
    let x = u / s - mean.0 * mean.0;
    let y = v / s - mean.1 * mean.1;
    if x <= E || y <= E {
        return None;
    }
    let tilt = (w / s - mean.0 * mean.1) / (x * y).sqrt();
    if !tilt.is_finite() || tilt.abs() >= 1. {
        return None;
    }
    Some(Body {
        area: s.abs(),
        center: mean + c,
        spread: P(x.sqrt(), y.sqrt()),
        tilt,
    })
}

// Apply the unique positive-diagonal triangular transform matching the
// three covariances while retaining horizontal rows as horizontal.
fn place(g: &Order, mut curve: Vec<Cubic>, goal: Body) -> Option<(Vec<Cubic>, Body)> {
    let before = body(g, &curve)?;
    let sx = goal.spread.0 / before.spread.0
        * ((1. - goal.tilt.powi(2)) / (1. - before.tilt.powi(2))).sqrt();
    let sy = goal.spread.1 / before.spread.1;
    let skew = (goal.tilt * goal.spread.0 - sx * before.tilt * before.spread.0) / before.spread.1;
    if ![sx, sy].iter().all(|s| (0.25..=4.).contains(s)) || skew.abs() > 2. {
        return None;
    }
    for a in &mut curve {
        for b in a {
            let x = *b - before.center;
            *b = goal.center + P(x.0 * sx + skew * x.1, x.1 * sy);
        }
    }
    let after = Body {
        area: before.area * sx * sy,
        ..goal
    };
    Some((curve, after))
}

#[derive(Clone, Copy)]
struct Edge {
    j: usize,
    ring: usize,
    a: P,
    b: P,
    tangent: P,
    out: P,
    length: f64,
}

fn flatten(g: &Order, curve: &[Cubic], round: bool) -> Vec<Edge> {
    let mut edges = Vec::with_capacity(curve.len() * 6);
    for (ring, span) in g.loops.iter().enumerate() {
        for j in span.clone() {
            let [mut a, mut b, mut c] = curve[j];
            let mut d = curve[g.next[j]][0];
            if round {
                a = a.snap();
                b = b.snap();
                c = c.snap();
                d = d.snap();
            }
            let perimeter = (b - a).length() + (c - b).length() + (d - c).length();
            let accel = ((a - b) + (c - b))
                .length()
                .max(((b - c) + (d - c)).length());
            // Max error for a uniform piece is bounded by 1/8 of its second
            // derivative. Subdivide straight spans as well for normal probes.
            let steps = (perimeter / 3.4)
                .max((accel * if round { 27. } else { 12. }).sqrt())
                .ceil()
                .clamp(1., 44.) as usize;
            let mut left = a;
            for i in 1..=steps {
                let right = if i == steps {
                    d
                } else {
                    at([a, b, c], d, i as f64 / steps as f64).0
                };
                let tangent = right - left;
                let length = tangent.length();
                if length > E {
                    edges.push(Edge {
                        j,
                        ring,
                        a: left,
                        b: right,
                        tangent,
                        out: tangent.turn() * (1. / length),
                        length,
                    });
                }
                left = right;
            }
        }
    }
    edges
}

// One crossing test on a polygonal approximation to the integer outline.
// This is a guard on a draft, not an exact Bézier intersection algorithm.
fn clean(g: &Order, curve: &[Cubic], black: usize) -> bool {
    if curve
        .iter()
        .flatten()
        .any(|p| p.max_abs() > 250. || !p.0.is_finite() || !p.1.is_finite())
    {
        return false;
    }
    // Each piece in this library was fitted over a short arc. Require
    // monotone travel along its own chord on the *integer* CFF grid.
    // The projected derivative has Bernstein coefficients u,v,w. For
    // t/(1-t) >= 0 its sign is the sign of u + 2vr + wr^2.
    for (i, seg) in curve.iter().enumerate() {
        let [a, b, c] = seg.map(|p| p.snap());
        let d = curve[g.next[i]][0].snap();
        let chord = d - a;
        let u = chord.dot(b - a);
        let v = chord.dot(c - b);
        let w = chord.dot(d - c);
        if chord.dot(chord) < E || u < -E || w < -E || v + (u * w).max(0.).sqrt() < -E {
            return false;
        }
    }
    let edges = flatten(g, curve, true);
    let mut area = vec![0.; g.loops.len()];
    for e in &edges {
        area[e.ring] += e.b.cross(e.a) * 0.5;
    }
    let mut outer = 0;
    for (r, span) in g.loops.iter().enumerate() {
        if area[r].abs() < 0.12 {
            return false;
        }
        let fill = area[r] > 0.;
        if fill {
            outer += 1;
        }
        let p = curve[span.start][0].snap();
        let mut depth = 0;
        for edge in &edges {
            if edge.ring == r {
                continue;
            }
            let inside = edge.tangent.cross(p - edge.a);
            if edge.a.1 <= p.1 && p.1 < edge.b.1 && inside > 0. {
                depth += 1;
            }
            if edge.b.1 <= p.1 && p.1 < edge.a.1 && inside < 0. {
                depth -= 1;
            }
        }
        if depth != if fill { 0 } else { -1 } {
            return false;
        }
    }
    if outer != black {
        return false;
    }
    let mut sorted: Vec<usize> = (0..edges.len()).collect();
    sorted.sort_unstable_by(|&a, &b| {
        edges[a]
            .a
            .0
            .min(edges[a].b.0)
            .total_cmp(&edges[b].a.0.min(edges[b].b.0))
    });
    for (k, &i) in sorted.iter().enumerate() {
        let a = edges[i];
        let right = a.a.0.max(a.b.0);
        let low = a.a.1.min(a.b.1);
        let high = a.a.1.max(a.b.1);
        for &j in &sorted[k + 1..] {
            let b = edges[j];
            if b.a.0.min(b.b.0) > right {
                break;
            }
            if b.a.1.min(b.b.1) > high || b.a.1.max(b.b.1) < low {
                continue;
            }
            let d1 = a.tangent.cross(b.a - a.a);
            let d2 = a.tangent.cross(b.b - a.a);
            let e1 = b.tangent.cross(a.a - b.a);
            let e2 = b.tangent.cross(a.b - b.a);
            if d1 * d2 < -E && e1 * e2 < -E {
                return false;
            }
        }
    }
    true
}

// Distances are measured perpendicular to the contour. A direction that
// seldom has an opposed edge in this letter gets a weak prior on the
// common thickness rather than evidence for an infinitely fine stroke.
#[derive(Default, Clone, Copy, Debug)]
struct Widths {
    v: f64,
    h: f64,
    reliability: f64,
    v_change: P,
    h_change: P,
}
impl Widths {
    fn ratio(self) -> f64 {
        self.v - self.h
    }
    fn write(self, out: &mut Vec<f64>) {
        out.extend([self.v, self.h, self.reliability]);
    }
}

struct Gap {
    a: usize,
    b: usize,
    sign: f64,
    width: f64,
    direction: P,
}
struct Survey {
    widths: Widths,
    gaps: Vec<Gap>,
}

fn survey(g: &Order, shape: &[Cubic], contacts: bool) -> Survey {
    let mut edges = flatten(g, shape, false);
    // Some original fonts use inverted winding even after converting
    // from TrueType. Preserve the relation "negative distance is ink".
    if edges.iter().map(|e| e.a.cross(e.b)).sum::<f64>() > 0. {
        for edge in &mut edges {
            edge.out = edge.out * -1.;
        }
    }
    let mut support = [0.; 3];
    let mut profile = [0.; 3];
    let mut dif = [P::default(); 3];
    let mut gaps = vec![];
    for a in &edges {
        let p = (a.a + a.b) * 0.5;
        let dir = a.out;
        let mut found: [Option<&Edge>; 2] = [None, None];
        let mut radius = [45., 12.];
        // Traverse both signs at once. Hit the first edge even if its
        // orientation is unsuitable, so a ray cannot see through an obstruction.
        for b in &edges {
            let along = dir.cross(b.tangent);
            if along.abs() <= E {
                continue;
            }
            let delta = b.a - p;
            let q = delta.cross(dir);
            if (q < 0.) != (along < 0.) || q.abs() > along.abs() {
                continue;
            }
            let t = delta.cross(b.tangent) / along;
            let sign = usize::from(t > 0.);
            if t.abs() > 0.0001 && t.abs() < radius[sign] {
                found[sign] = Some(b);
                radius[sign] = t.abs();
            }
        }
        for (k, b) in found.into_iter().enumerate() {
            let Some(b) = b else { continue };
            let align = -dir.dot(b.out);
            let r = radius[k];
            if k == 0 && align > 0.52 && r > 0.45 {
                let confidence = (align - 0.52) / 0.48;
                let weight = a.length * confidence * confidence / (1. + (r / 25.).powi(4));
                let unit = P(dir.0.powi(2), dir.1.powi(2));
                // A small pressure change moves both sides. This first-order estimate
                // is remeasured after each update rather than used as a fixed width.
                for (i, t) in [1., unit.0.powi(2), unit.1.powi(2)].into_iter().enumerate() {
                    let mass = weight * t;
                    support[i] += mass;
                    profile[i] += mass * r.ln();
                    dif[i] = dif[i] + unit * (2. * mass / r.max(1.0));
                }
            }
            if contacts
                && r > 0.25
                && r < 12.
                && align > 0.38
                && a.j != b.j
                && g.next[a.j] != b.j
                && g.prev[a.j] != b.j
            {
                gaps.push(Gap {
                    a: a.j,
                    b: b.j,
                    sign: if k == 0 { -1. } else { 1. },
                    width: r,
                    direction: dir,
                });
            }
        }
    }
    if contacts {
        for (i, seg) in shape.iter().enumerate() {
            let j = g.next[i];
            let d = shape[j][0] - seg[0];
            // The two ends of a short turn may themselves exchange order.
            gaps.push(Gap {
                a: i,
                b: j,
                sign: 0.,
                width: d.length(),
                direction: d.norm(),
            });
        }
    }
    let bound = 2.75 + 0.04 * support[0];
    let mut out = Widths::default();
    if support[0] > 0.01 {
        out.reliability = (support[1].min(support[2]) / bound / 3.).clamp(0., 1.);
        for j in [1, 2] {
            let denom = support[j] + bound;
            let l = (profile[j] + profile[0] * bound / support[0]) / denom;
            let d = (dif[j] + dif[0] * (bound / support[0])) * (1. / denom);
            if j == 1 {
                out.v = l;
                out.v_change = d;
            } else {
                out.h = l;
                out.h_change = d;
            }
        }
    }
    Survey { widths: out, gaps }
}

fn offsets(g: &Order, p: &[Cubic]) -> Vec<P> {
    p.iter()
        .enumerate()
        .map(|(j, a)| {
            let before = p[g.prev[j]];
            let mut u = a[0] - before[2];
            let mut v = a[1] - a[0];
            if u.length() < 0.012 {
                u = a[0] - before[0];
            }
            if v.length() < 0.012 {
                v = p[g.next[j]][0] - a[0];
            }
            let s = u.norm().turn();
            let t = v.norm().turn();
            (s + t) * (1. / (1. + s.dot(t)).max(0.38))
        })
        .collect()
}

fn move_nodes(
    g: &Order,
    shape: &[Cubic],
    normals: &[P],
    pressure: P,
    gaps: &[Gap],
) -> (Vec<Cubic>, f64) {
    let mut shift: Vec<P> = normals.iter().map(|n| n.times(pressure)).collect();
    let n = shift.len();
    let mut alpha = vec![1.0f64; n];
    for pair in gaps {
        let i = pair.a;
        let j = pair.b;
        if pair.sign == 0. {
            let u = pair.direction;
            let advance = (shift[i] - shift[j]).dot(u);
            if advance > pair.width * 0.60 {
                let limit = 0.60 * pair.width / advance;
                alpha[i] = alpha[i].min(limit);
                alpha[j] = alpha[j].min(limit);
            }
            continue;
        }
        let u = pair.direction * pair.sign;
        // Project the worst approaching pair of neighboring knots. Taper
        // only around constrained strokes instead of thinning the whole word.
        let a = shift[i].dot(u).max(shift[g.next[i]].dot(u));
        let b = shift[j].dot(u).min(shift[g.next[j]].dot(u));
        let budget = pair.width * 0.58;
        if a - b > budget {
            let fraction = (budget / (a - b)).clamp(0., 1.);
            if a > 0. {
                alpha[i] = alpha[i].min(fraction);
                alpha[g.next[i]] = alpha[g.next[i]].min(fraction);
            }
            if b < 0. {
                alpha[j] = alpha[j].min(fraction);
                alpha[g.next[j]] = alpha[g.next[j]].min(fraction);
            }
        }
    }
    for _ in 0..2 {
        let old = alpha.clone();
        for i in 0..n {
            let v = old[g.prev[i]].min(old[g.next[i]]);
            alpha[i] = old[i].min(0.48 + 0.52 * v);
        }
    }
    let mean = alpha.iter().sum::<f64>() / n as f64;
    for j in 0..n {
        shift[j] = shift[j] * alpha[j];
    }
    // Transport tangents under a local change of the secant direction.
    // Two handles at a smooth join always receive the same rotation.
    let rotate: Vec<P> = if gaps.is_empty() {
        vec![P(1., 0.); n]
    } else {
        let spins: Vec<P> = (0..n)
            .map(|i| {
                let j = g.next[i];
                let d = shape[j][0] - shape[i][0];
                let q = (d + shift[j] - shift[i]).norm();
                let u = d.norm();
                P(u.dot(q).max(0.18), u.cross(q)).norm()
            })
            .collect();
        (0..n)
            .map(|j| (spins[g.prev[j]] + spins[j]).norm())
            .collect()
    };
    let spin = |p: P, d: P| p * d.0 + p.turn() * d.1;
    let result = shape
        .iter()
        .enumerate()
        .map(|(j, p)| {
            let k = g.next[j];
            let a = p[0] + shift[j];
            let b = shape[k][0] + shift[k];
            // Preserve the relative handle length within the segment.
            let change = ((b - a).length() + 0.25) / ((shape[k][0] - p[0]).length() + 0.25);
            let scale = change.clamp(0.45, 1.65);
            [
                a,
                a + spin(p[1] - p[0], rotate[j]) * scale,
                b + spin(p[2] - shape[k][0], rotate[k]) * scale,
            ]
        })
        .collect();
    (result, mean)
}

fn gradient(g: &Order, shape: &[Cubic], normals: &[P], pressure: P, gaps: &[Gap], value: f64) -> P {
    let mut slope = [0.; 2];
    for (k, bump) in [P(0.14, 0.), P(0., 0.14)].iter().enumerate() {
        let (m, _) = move_nodes(g, shape, normals, pressure + *bump, gaps);
        if let Some(test) = body(g, &m) {
            slope[k] = (test.darkness().ln() - value) / 0.14;
        }
    }
    P(slope[0], slope[1])
}

struct Print {
    points: Vec<Cubic>,
    props: Body,
    widths: Widths,
    pressure: P,
    applied: f64,
    safe: bool,
    steps: usize,
}
impl Print {
    fn report(&self, x: &mut Vec<f64>) {
        self.props.write(x);
        self.widths.write(x);
        x.extend([
            self.pressure.0,
            self.pressure.1,
            self.applied,
            if self.safe { 1. } else { 0. },
            self.steps as f64,
        ]);
    }
}

fn polish(
    g: &Order,
    p: &[Cubic],
    goal: Body,
    contrast: f64,
    black: usize,
    mode: usize,
    iters: usize,
) -> Option<Print> {
    let (start, initial) = if mode == 0 {
        (p.to_vec(), body(g, p)?)
    } else {
        place(g, p.to_vec(), goal)?
    };
    let base = survey(g, &start, mode >= 4);
    let limits = base.gaps;
    let normal = offsets(g, &start);
    let mut result = Print {
        points: start.clone(),
        props: initial,
        widths: base.widths,
        pressure: P::default(),
        applied: 1.,
        safe: clean(g, &start, black),
        steps: 0,
    };
    if mode <= 1 {
        return Some(result);
    }
    let mut pressure = P::default();
    let mut best = f64::INFINITY;
    let target = goal.darkness().ln();
    let rel = if mode > 2 {
        0.48 * base.widths.reliability.sqrt()
    } else {
        0.
    };
    let contrast = contrast.clamp(-1.4, 1.4);
    let mut points = start.clone();
    let mut props = initial;
    let mut width = base.widths;
    let mut applied = 1.;
    let mut safe = result.safe;
    for j in 0..=iters {
        let now = props.darkness().ln();
        let err = target - now;
        let balance = contrast - width.ratio();
        let score = err * err + (rel * balance).powi(2) + 0.00012 * pressure.dot(pressure);
        if (safe || !result.safe) && (score < best || (!result.safe && safe)) {
            best = score;
            result = Print {
                points: points.clone(),
                props,
                widths: width,
                pressure,
                applied,
                safe,
                steps: j,
            };
        }
        if j == iters || score < 2e-6 {
            break;
        }
        let gd = gradient(g, &start, &normal, pressure, &limits, now);
        let mut step;
        if rel < 0.001 {
            let d = (gd.0 + gd.1).max(0.03);
            step = P(err / d, err / d);
        } else {
            // Damped least squares on weight and contrast. The second estimate
            // deliberately does not treat the directions as orthogonal signals.
            let gc = (width.v_change - width.h_change) * rel;
            let a = gd.0 * gd.0 + gc.0 * gc.0 + 0.005;
            let b = gd.0 * gd.1 + gc.0 * gc.1;
            let c = gd.1 * gd.1 + gc.1 * gc.1 + 0.005;
            let rhs = gd * err + gc * (balance.clamp(-0.9, 0.9) * rel) - pressure * 0.0009;
            step = P(c * rhs.0 - b * rhs.1, a * rhs.1 - b * rhs.0) * (1. / (a * c - b * b).max(E));
        }
        step = step * (1.16 / step.max_abs().max(1.35));
        let previous = pressure;
        let mut found = false;
        for part in [1., 0.61, 0.32, 0.15, 0.0625] {
            pressure = previous + step * part;
            pressure = P(pressure.0.clamp(-3.5, 3.5), pressure.1.clamp(-3.5, 3.5));
            let (raw, factor) = move_nodes(g, &start, &normal, pressure, &limits);
            let Some((candidate, test)) = place(g, raw, goal) else {
                continue;
            };
            safe = clean(g, &candidate, black);
            if safe || mode < 4 || !result.safe {
                points = candidate;
                props = test;
                applied = factor;
                found = true;
                break;
            }
        }
        if !found {
            break;
        }
        width = survey(g, &points, false).widths;
    }
    Some(result)
}

thread_local! {
 static BURIN: RefCell<Vec<f64>> = const {RefCell::new(Vec::new())};
}

#[unsafe(no_mangle)]
pub extern "C" fn reserve(length: usize) -> *mut f64 {
    if length > 65536 {
        return std::ptr::null_mut();
    }
    BURIN.with_borrow_mut(|data| {
        data.resize(length, 0.);
        data.as_mut_ptr()
    })
}

fn calculate(
    input: &[f64],
    count: usize,
    black: usize,
    mode: usize,
    steps: usize,
) -> Option<Vec<f64>> {
    if !(1..=256).contains(&count)
        || input.len() < 7 + count + 6
        || !input.iter().all(|v| v.is_finite() && v.abs() <= 4096.)
        || mode > 6
        || steps > 12
    {
        return None;
    }
    let mut rings = Vec::with_capacity(count);
    for &v in &input[7..7 + count] {
        if v.fract() != 0. || v < 1. {
            return None;
        }
        rings.push(v as usize);
    }
    let total: usize = rings.iter().sum();
    if total > 4096 || input.len() != 7 + count + 6 * total {
        return None;
    }
    let order = Order::new(&rings);
    let p: Vec<_> = input[7 + count..]
        .chunks_exact(6)
        .map(|x| [P(x[0], x[1]), P(x[2], x[3]), P(x[4], x[5])])
        .collect();
    let mut output = Vec::with_capacity(14 + total * 6);
    if mode == 5 {
        body(&order, &p)?.write(&mut output);
        survey(&order, &p, false).widths.write(&mut output);
    } else if mode == 6 {
        output.push(if clean(&order, &p, black) { 1. } else { 0. });
    } else {
        let goal = Body::target(input)?;
        let result = polish(&order, &p, goal, input[6], black, mode, steps)?;
        result.report(&mut output);
        for v in result.points.iter().flatten() {
            output.extend([v.0, v.1]);
        }
    }
    output.iter().all(|v| v.is_finite()).then_some(output)
}

#[unsafe(no_mangle)]
pub extern "C" fn solve(count: usize, black: usize, mode: usize, steps: usize) -> *const f64 {
    BURIN.with_borrow_mut(|data| {
        let Some(out) = calculate(data, count, black, mode, steps) else {
            return std::ptr::null();
        };
        *data = out;
        data.as_ptr()
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    fn frame(x: f64, y: f64, w: f64, h: f64, reverse: bool) -> Vec<Cubic> {
        let mut corners = [P(x, y), P(x, y + h), P(x + w, y + h), P(x + w, y)];
        if reverse {
            corners.reverse();
        }
        (0..4)
            .map(|j| {
                let a = corners[j];
                let b = corners[(j + 1) % 4];
                [a, a + (b - a) * (1. / 3.), a + (b - a) * (2. / 3.)]
            })
            .collect()
    }
    #[test]
    fn rectangle() {
        let g = Order::new(&[4]);
        let p = frame(18., 32., 16., 56., false);
        let b = body(&g, &p).unwrap();
        assert!((b.area - 896.).abs() < 1e-7);
        assert!((b.center - P(26., 60.)).length() < E);
        assert!((b.spread - P(16., 56.) * 12_f64.sqrt().recip()).length() < E);
        assert!(b.tilt.abs() < E);
        assert!(clean(&g, &p, 1));
        let cut = survey(&g, &p, true);
        assert!((cut.widths.v.exp() - 16.).abs() < E);
    }
    #[test]
    fn folded_integer_terminal() {
        let g = Order::new(&[4]);
        let mut p = frame(17., 8., 8., 31., false);
        assert!(clean(&g, &p, 1));
        p[0][1] = p[0][0] + P(0., -1.);
        assert!(!clean(&g, &p, 1));
    }

    #[test]
    fn reverse_is_the_same_thickness() {
        let g = Order::new(&[4]);
        let p = frame(17., 8., 8., 31., false);
        let q = frame(17., 8., 8., 31., true);
        let a = survey(&g, &p, false).widths;
        let b = survey(&g, &q, false).widths;
        assert!((a.v - b.v).abs() < 1e-7 && (a.h - b.h).abs() < 1e-7);
    }

    #[test]
    fn counters() {
        let g = Order::new(&[4, 4]);
        let mut p = frame(16., 24., 90., 64., false);
        p.extend(frame(24., 28., 74., 56., true));
        assert!(clean(&g, &p, 1));
        let initial = body(&g, &p).unwrap();
        assert!((initial.area - (90. * 64. - 74. * 56.)).abs() < E);
        let t = Body {
            area: initial.area * 1.1,
            center: P(62., 60.),
            spread: initial.spread * 0.85,
            tilt: 0.12,
        };
        let (next, a) = place(&g, p.clone(), t).unwrap();
        let b = body(&g, &next).unwrap();
        assert!((b.tilt - t.tilt).abs() < E && (b.area - a.area).abs() < E);
        assert!((b.center - t.center).length() < E && (b.spread - t.spread).length() < E);
        assert!((initial.darkness() - b.darkness()).abs() < E);
        let after = polish(&g, &p, t, 0.46, 1, 4, 5).unwrap();
        assert!(after.safe && after.props.area > b.area);
        assert!((after.props.area / t.area - 1.).abs() < 0.02);
    }
    #[test]
    fn bad() {
        assert!(calculate(&[], 4, 2, 1, 5).is_none());
        assert!(calculate(&[1.; 32], 2500, 1, 5, 0).is_none());
        let mut p = frame(50., 5., 42., 94., false);
        p.extend(frame(30., 0., 75., 12., false));
        assert!(!clean(&Order::new(&[4, 4]), &p, 2));
        let mut p = frame(50., 5., 42., 94., false);
        p.extend(frame(20., 10., 15., 32., true));
        assert!(!clean(&Order::new(&[4, 4]), &p, 1));
    }
}
