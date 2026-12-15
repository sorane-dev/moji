//! Convert one predicted open arc to an editable sequence of lines and cubics.
//! No stroke or style codes in this module. The changes of tangent come
//! from the learned decoder. Refit smooth spans at the two fixed contacts.
use std::ops::{Add, Mul, Sub};
#[derive(Debug, Clone, Copy, Default)]
struct P(f64, f64);
impl Add for P {
    type Output = P;
    fn add(self, q: P) -> P {
        P(self.0 + q.0, self.1 + q.1)
    }
}
impl Sub for P {
    type Output = P;
    fn sub(self, q: P) -> P {
        P(self.0 - q.0, self.1 - q.1)
    }
}
impl Mul<f64> for P {
    type Output = P;
    fn mul(self, k: f64) -> P {
        P(self.0 * k, self.1 * k)
    }
}
impl P {
    fn read(a: &[f32]) -> P {
        P(a[0] as f64, a[1] as f64)
    }
    fn dot(self, q: P) -> f64 {
        self.0 * q.0 + self.1 * q.1
    }
    fn cross(self, q: P) -> f64 {
        self.0 * q.1 - self.1 * q.0
    }
    fn len(self) -> f64 {
        self.dot(self).sqrt()
    }
    fn unit(self) -> P {
        self * (1. / self.len().max(1e-8))
    }
    fn push(self, out: &mut Vec<f32>) {
        out.extend([self.0 as f32, self.1 as f32]);
    }
}

#[derive(Clone, Copy)]
struct Knot {
    at: f64,
    p: P,
    enter: P,
    exit: P,
    certainty: f64,
}

#[derive(Clone, Copy)]
struct Segment {
    a: P,
    b: P,
    c: P,
    d: P,
    line: bool,
}
impl Segment {
    fn eval(&self, t: f64) -> P {
        let s = 1. - t;
        self.a * (s * s * s)
            + self.b * (3. * s * s * t)
            + self.c * (3. * t * t * s)
            + self.d * (t * t * t)
    }
    fn velocity(&self, t: f64) -> P {
        let s = 1. - t;
        ((self.b - self.a) * (s * s)
            + (self.c - self.b) * (2. * s * t)
            + (self.d - self.c) * (t * t))
            * 3.
    }
    fn line(a: P, d: P) -> Self {
        Self {
            a,
            b: a + (d - a) * (1. / 3.),
            c: d + (a - d) * (1. / 3.),
            d,
            line: true,
        }
    }
}

fn solve(points: &[P], time: &[f64], start: P, end: P) -> Segment {
    let a = points[0];
    let d = points[points.len() - 1];
    let length = (a - d).len().max(0.01);
    let mut xx = 0.;
    let mut yy = 0.;
    let mut xy = 0.;
    let mut xw = 0.;
    let mut yw = 0.;
    for (&z, &t) in points.iter().zip(time) {
        let s = 1. - t;
        let b = start * (3. * s * s * t);
        let c = end * (-3. * s * t * t);
        let r = z - a * (s * s * (1. + 2. * t)) - d * (t * t * (3. - 2. * t));
        xx += b.dot(b);
        yy += c.dot(c);
        xy += b.dot(c);
        xw += r.dot(b);
        yw += r.dot(c);
    }
    // Weak shrinkage toward equal handles on nearly straight stems.
    let prior = 0.006 * points.len() as f64;
    xx += prior;
    yy += prior;
    xw += prior * length / 3.;
    yw += prior * length / 3.;
    let det = (xx * yy - xy * xy).max(1e-14);
    let h1 = ((xw * yy - yw * xy) / det).clamp(0.08 * length, 0.88 * length);
    let h2 = ((yw * xx - xw * xy) / det).clamp(0.08 * length, 0.88 * length);
    Segment {
        a,
        b: a + start * h1,
        c: d - end * h2,
        d,
        line: false,
    }
}

fn fit(pts: &[P], start: P, end: P, tol: f64, level: usize, out: &mut Vec<Segment>) {
    let n = pts.len() - 1;
    let mut t = vec![0.; n + 1];
    for i in 1..=n {
        t[i] = t[i - 1] + (pts[i] - pts[i - 1]).len();
    }
    let h = t[n].max(1e-9);
    for x in &mut t {
        *x /= h
    }
    let mut c = solve(pts, &t, start, end);
    // Project interior observations onto the cubic before re-estimating
    // handle lengths. Ordering is preserved even on a 180-degree return.
    for _ in 0..3 {
        for j in 1..n {
            let r = c.eval(t[j]) - pts[j];
            let v = c.velocity(t[j]);
            let dt = r.dot(v) / v.dot(v).max(0.001);
            t[j] = (t[j] - dt).clamp((t[j - 1] + t[j]) * 0.5, (t[j] + t[j + 1]) * 0.5);
        }
        c = solve(pts, &t, start, end);
    }
    if n >= 5 && level < 5 {
        let mut worst = 0.;
        let mut which = 1;
        for i in 1..n {
            let d = (pts[i] - c.eval(t[i])).len();
            if d > worst {
                which = i;
                worst = d;
            }
        }
        if worst > tol {
            let j = which.clamp(2, n - 2);
            let u = (pts[j + 1] - pts[j - 1]).unit();
            // Share a tangent through any split introduced by the fitter.
            fit(&pts[..=j], start, u, tol, level + 1, out);
            fit(&pts[j..], u, end, tol, level + 1, out);
            return;
        }
    }
    out.push(c)
}

fn logistic(x: f32) -> f64 {
    1. / (1. + (-x as f64).exp())
}

fn contour(x: &[P], r: &[f32], f: &[f32], step: f64, threshold: f64) -> (Vec<Segment>, Vec<Knot>) {
    let at = |i: usize| &r[i * 16..i * 16 + 16];
    let mut pts = Vec::new();
    // The decoder predicts a small local correction plus independently
    // located, sub-sample corners. Do not move either contact.
    for i in 0..97 {
        let q = P::read(&at(i)[9..]);
        let delta = q * (step * 1.0f64.min(1.4 / q.len().max(1e-6)));
        pts.push(if i == 0 || i == 96 {
            x[i]
        } else {
            x[i] + delta
        });
    }
    let a = P::read(&f[4..]).unit();
    let b = P::read(&f[6..]).unit() * (-1.);
    let mut joints = vec![
        Knot {
            at: 0.,
            p: x[0],
            enter: a,
            exit: a,
            certainty: 1.,
        },
        Knot {
            at: 96.,
            p: x[96],
            enter: b,
            exit: b,
            certainty: 1.,
        },
    ];
    let mut peaks = Vec::new();
    for i in 1..96 {
        let h = at(i);
        let certainty = logistic(h[0]);
        if certainty < threshold || h[0] < at(i - 1)[0] || h[0] <= at(i + 1)[0] {
            continue;
        }
        let t = i as f64 + (h[1] as f64).clamp(-1.3, 1.3);
        if !(0.8..95.2).contains(&t) {
            continue;
        }
        let left = P::read(&h[4..]).unit();
        let right = P::read(&h[6..]).unit();
        if left.dot(right) > 0.95 || left.len() < 0.9 || right.len() < 0.9 {
            continue;
        }
        let raw = x[i] + P::read(&h[2..]) * step;
        if (raw - x[i]).len() > 3.8 * step {
            continue;
        }
        peaks.push(Knot {
            at: t,
            p: raw,
            enter: left,
            exit: right,
            certainty,
        });
    }
    peaks.sort_by(|p, q| q.certainty.total_cmp(&p.certainty));
    for j in peaks {
        if joints
            .iter()
            .all(|k| (j.at - k.at).abs() > 1.75 && (j.p - k.p).len() > 1.5)
        {
            joints.push(j);
        }
    }
    joints.sort_by(|p, q| p.at.total_cmp(&q.at));
    let mut straight = vec![false; joints.len() - 1];
    for j in 0..straight.len() {
        let l = joints[j];
        let u = joints[j + 1];
        let axis = (u.p - l.p).unit();
        let len = (u.p - l.p).len();
        let mut prob = 0.;
        let mut weight = 0.;
        let mut dev = 0.;
        for i in 0..96 {
            let t = i as f64 + 0.5;
            if t > l.at && t < u.at {
                prob += logistic(at(i)[8]);
                dev += axis.cross((pts[i] + pts[i + 1]) * 0.5 - l.p).abs();
                weight += 1.;
            }
        }
        // A line continuing a shoulder must have the exact same tangent.
        if weight >= 2.
            && prob > 0.76 * weight
            && dev < 2.5 * weight
            && axis.dot(l.exit) > 0.94
            && axis.dot(u.enter) > 0.94
        {
            if j == 0 {
                let off = a.cross(u.p - l.p);
                if off.abs() > 3.2 || len < 5. {
                    continue;
                }
                joints[j + 1].p = l.p + a * (u.p - l.p).dot(a);
            } else if j + 1 == straight.len() {
                if b.cross(l.p - u.p).abs() > 3.2 || len < 5. {
                    continue;
                }
                joints[j].p = u.p + b * (l.p - u.p).dot(b);
            }
            straight[j] = true;
        }
    }
    let mut segments = Vec::new();
    for (j, pair) in joints.windows(2).enumerate() {
        let (left, right) = (pair[0], pair[1]);
        if straight[j] {
            segments.push(Segment::line(left.p, right.p));
            continue;
        }
        let mut span = vec![left.p];
        for i in 1..96 {
            if i as f64 > left.at + 0.85 && (i as f64) < right.at - 0.85 {
                // Average away sub-sample ripple, but never across a corner.
                let q = if i as f64 > left.at + 1.25 && (i as f64) < right.at - 1.25 {
                    (pts[i - 1] + pts[i] * 4. + pts[i + 1]) * (1. / 6.)
                } else {
                    pts[i]
                };
                if (q - left.p).len() > 0.65 * step && (q - right.p).len() > 0.65 * step {
                    span.push(q)
                }
            }
        }
        span.push(right.p);
        fit(&span, left.exit, right.enter, 1.45, 0, &mut segments);
    }
    (segments, joints)
}

fn simple(curves: &[Segment]) -> bool {
    let mut pts = vec![curves[0].a];
    for c in curves {
        let steps = if c.line { 1 } else { 12 };
        for i in 1..=steps {
            pts.push(c.eval(i as f64 / steps as f64))
        }
    }
    if pts
        .iter()
        .any(|p| p.0 < -0.1 || p.0 > 330. || p.1.abs() > 400. || !(p.0 + p.1).is_finite())
    {
        return false;
    }
    pts.push(pts[0]);
    for (i, p) in pts.windows(2).enumerate() {
        let d = p[1] - p[0];
        for q in pts.windows(2).skip(i + 2) {
            let e = q[1] - q[0];
            if d.cross(q[0] - p[0]) * d.cross(q[1] - p[0]) < -1e-8
                && e.cross(p[0] - q[0]) * e.cross(p[1] - q[0]) < -1e-8
            {
                return false;
            }
        }
    }
    true
}

pub fn program(points: &[f32], neural: &[f32], f: &[f32], threshold: f64) -> Vec<f32> {
    let x: Vec<P> = points.chunks_exact(2).map(P::read).collect();
    let step = x.windows(2).map(|a| (a[1] - a[0]).len()).sum::<f64>() / 96.;
    let (arcs, knots) = contour(&x, neural, f, step, threshold);
    let mut out = vec![
        if simple(&arcs) { 1. } else { 0. },
        (knots.len() - 2) as f32,
        arcs.len() as f32,
    ];
    for k in &knots[1..knots.len() - 1] {
        out.push(k.at as f32);
        k.p.push(&mut out)
    }
    x[0].push(&mut out);
    for c in arcs {
        if c.line {
            out.push(1.);
        } else {
            out.push(3.);
            c.b.push(&mut out);
            c.c.push(&mut out)
        }
        c.d.push(&mut out);
    }
    out
}
