//! Local contour prediction. The emitted object is a set of Bézier
//! segments in the stroke frame, never a raster or a KAGE parameter.
use super::cut::Cut;
use kurbo::{BezPath, Point, Vec2};
use serde::Deserialize;

/// Context and a matched ablation that retains the weight-dependent
/// median geometry but uses no neighbourhood features.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Mode {
    Context,
    Fixed,
}

#[derive(Deserialize)]
struct Layer {
    weight: Vec<Vec<f32>>,
    bias: Vec<f32>,
}

#[derive(Deserialize)]
struct Head {
    knots: usize,
    runs: [bool; 2],
    offset: Vec<f32>,
    scale: Vec<f32>,
    center: Vec<f32>,
    std: Vec<f32>,
    lo: Vec<f32>,
    hi: Vec<f32>,
    fixed: [Vec<f32>; 3],
    layers: [Layer; 3],
}

#[derive(Deserialize)]
pub struct Pen {
    version: u32,
    style: String,
    heads: [Head; 5],
    #[serde(skip)]
    lift: Option<super::release::Release>,
}

fn valid(v: &[f32], n: usize) -> bool {
    v.len() == n && v.iter().all(|a| a.is_finite() && a.abs() < 1e7)
}

impl Head {
    fn valid(&self) -> bool {
        if !(2..=4).contains(&self.knots) {
            return false;
        }
        let length = 18 * (self.knots + 1);
        let sizes = [53, 64, 48, length];
        valid(&self.offset, sizes[0])
            && valid(&self.scale, sizes[0])
            && self.scale.iter().all(|v| *v > 0.)
            && [&self.center, &self.std, &self.lo, &self.hi]
                .into_iter()
                .chain(self.fixed.iter())
                .all(|row| valid(row, length))
            && self.lo.iter().zip(&self.hi).all(|(a, b)| a <= b)
            && self.std.iter().all(|v| *v > 0.)
            && self.layers.iter().enumerate().all(|(i, l)| {
                valid(&l.bias, sizes[i + 1])
                    && l.weight.len() == sizes[i + 1]
                    && l.weight.iter().all(|r| valid(r, sizes[i]))
            })
    }
    fn eval(&self, feat: &[f32], mode: Mode) -> Option<Vec<f32>> {
        if !valid(feat, 53) || ![-1., 0., 1.].contains(&feat[0]) {
            return None;
        }
        if mode == Mode::Fixed {
            return Some(self.fixed[(feat[0] + 1.) as usize].clone());
        }
        let mut a: Vec<f32> = feat
            .iter()
            .enumerate()
            .map(|(i, &v)| ((v - self.offset[i]) / self.scale[i]).clamp(-4., 4.))
            .collect();
        for (i, m) in self.layers.iter().enumerate() {
            a = m
                .weight
                .iter()
                .zip(&m.bias)
                .map(|(row, &b)| {
                    let t = b + row.iter().zip(&a).map(|(w, x)| w * x).sum::<f32>();
                    if i == 2 { t } else { t / (1. + (-t).exp()) }
                })
                .collect();
        }
        for (i, t) in a.iter_mut().enumerate() {
            *t = (self.center[i] + self.std[i] * *t).clamp(self.lo[i], self.hi[i]);
        }
        valid(&a, self.center.len()).then_some(a)
    }
}

impl Pen {
    pub fn parse(data: &[u8]) -> Result<Self, String> {
        let pen: Self = serde_json::from_slice(data).map_err(|e| e.to_string())?;
        if pen.version != 3
            || !matches!(pen.style.as_str(), "book" | "wide")
            || !pen.heads.iter().all(Head::valid)
        {
            return Err("invalid terminal head".into());
        }
        Ok(pen)
    }
    /// Try the learned two-sided lift in the Book pen only. The reference
    /// rendering, the fixed control and all other stroke roles are unchanged.
    pub fn with_release(mut self, raw: &[u8]) -> Result<Self, String> {
        if self.style() != "book" {
            return Err("release requires Book".to_string());
        }
        self.lift = Some(super::release::Release::read(raw)?);
        Ok(self)
    }
    pub fn style(&self) -> &str {
        &self.style
    }
    fn select(&self, k: usize, x: &[f32]) -> Option<&Head> {
        if k >= 4 || x.len() != 53 {
            return None;
        }
        self.heads
            .get(if k == 3 && x[5].abs().max(x[6].abs()) > 0.035 {
                4
            } else {
                k
            })
    }
    pub fn predict(&self, k: usize, feat: &[f32], mode: Mode) -> Option<Vec<f32>> {
        self.select(k, feat)?.eval(feat, mode)
    }
    pub fn path(&self, cut: &Cut, feat: &[f32], mode: Mode) -> Option<BezPath> {
        self.bounded(cut, feat, mode, 1.)
    }
    pub(super) fn bounded(
        &self,
        cut: &Cut,
        feat: &[f32],
        mode: Mode,
        room: f64,
    ) -> Option<BezPath> {
        if cut.kind == 1
            && mode == Mode::Context
            && let Some(model) = &self.lift
        {
            return model.render(cut, feat);
        }
        let h = self.select(cut.kind, feat)?;
        let raw = h.eval(feat, mode)?;
        let n = h.knots;
        let (start, end) = cut.points();
        let mut seam = [start, end];
        let dir = cut.dir;
        let slope = dir.map(|v| v.y / v.x);
        let mean = (slope[0] + slope[1]) * 0.5;
        let mut out = BezPath::new();
        out.move_to(start);
        for j in 0..2 {
            if h.runs[j] {
                let d = cut.depth - raw[2 * n + j] as f64;
                if d <= 2. || d >= cut.depth {
                    return None;
                }
                seam[j] += dir[j] * (d / dir[j].x);
            }
        }
        if h.runs[0] {
            out.line_to(seam[0])
        }
        let mut knots = vec![seam[0]];
        for (j, q) in raw[..2 * n].as_chunks::<2>().0.iter().enumerate() {
            // If the full extension fails a collision check, an alternative
            // may shorten the shoulder of the serif or the reach of the hook.
            let horizontal = if cut.kind == 0 && j + 2 >= n {
                room
            } else {
                1.
            };
            let x = cut.depth + horizontal * q[0] as f64;
            if x <= 3. || x > cut.depth + 2. {
                return None;
            }
            let mut y = q[1] as f64 + mean * x;
            if cut.kind == 1 {
                y = (if j == 0 { feat[8] as f64 } else { knots[j].y }) + q[1] as f64;
            }
            // A ruled edge must meet its old continuation exactly even
            // if the desired pen width differs from that of this stroke.
            if cut.kind == 0 {
                if j == 0 && !h.runs[0] {
                    y = start.y + slope[0] * x
                }
                if j + 1 == n && !h.runs[1] {
                    y = end.y + slope[1] * x
                }
            }
            if cut.kind == 0 && j + 2 == n {
                let edge = end.y + slope[1] * x;
                y = edge + (y - edge) * room;
            }
            if cut.kind == 3 {
                let edge = start.y + mean * x;
                y = edge + (y - edge) * room;
            }
            knots.push(Point::new(x, y));
        }
        knots.push(seam[1]);
        for (j, row) in raw[2 * n + 2..].as_chunks::<16>().0.iter().enumerate() {
            append(
                &mut out,
                knots[j],
                knots[j + 1],
                row,
                (j == 0).then_some(dir[0]),
                (j == n).then_some(-dir[1]),
            )?;
        }
        if h.runs[1] {
            out.line_to(end)
        }
        out.is_finite().then_some(out)
    }
}

fn append(
    out: &mut BezPath,
    p: Point,
    q: Point,
    row: &[f32],
    first: Option<Vec2>,
    last: Option<Vec2>,
) -> Option<()> {
    let axis = q - p;
    let length = axis.hypot();
    if length < 1.0 {
        return None;
    }
    let side = Vec2::new(-axis.y, axis.x);
    let delta = |i: usize| axis * (row[i] as f64) + side * (row[i + 1] as f64);
    let ps = [p, p + delta(0), p + delta(2), p + delta(4), q];
    let mut ts = [6, 8, 10, 12, 14].map(|i| delta(i).normalize());
    if let Some(v) = first {
        ts[0] = v
    }
    if let Some(v) = last {
        ts[4] = v
    }
    if !ts.iter().all(|v| v.is_finite()) {
        return None;
    }
    // Never round a true junction. Collinear stations admit an exact
    // line and do not incur the quadratic conversion cost of four cubics.
    if ts
        .iter()
        .all(|v| v.dot(axis) > 0. && v.dot(side).abs() < 0.0001 * length)
        && [1, 3, 5].iter().all(|&j| row[j].abs() < 1e-5)
    {
        out.line_to(q);
        return Some(());
    }
    span(out, &ps, &ts)
}

// Estimate only the handle lengths. Endpoints, all genuine interruptions
// of tangent and the tangents at the seam stay fixed. A short approximation
// is allowed only if it also respects the learned interior stations.
fn span(out: &mut BezPath, ps: &[Point], ts: &[Vec2]) -> Option<()> {
    if ps.len() > 2 {
        if let Some((a, b)) = handles(ps, ts) {
            out.curve_to(a, b, *ps.last()?);
            return Some(());
        }
        let k = ps.len() / 2;
        span(out, &ps[..=k], &ts[..=k])?;
        return span(out, &ps[k..], &ts[k..]);
    }
    {
        let i = 0;
        let chord = ps[i + 1] - ps[i];
        let len = chord.hypot();
        if len < 0.08 || ts[i].dot(chord) < -0.1 * len || ts[i + 1].dot(chord) < -0.1 * len {
            return None;
        }
        let h = len * (1. / 3. + (1. - ts[i].dot(ts[i + 1])) * 0.05);
        out.curve_to(ps[i] + ts[i] * h, ps[i + 1] - ts[i + 1] * h, ps[i + 1]);
    }
    Some(())
}

fn handles(ps: &[Point], ts: &[Vec2]) -> Option<(Point, Point)> {
    let n = ps.len() - 1;
    let (p, q, f, g) = (ps[0], ps[n], ts[0], ts[n]);
    let v = q - p;
    let length = v.hypot();
    if f.dot(v) < 0.12 * length || g.dot(v) < 0.12 * length {
        return None;
    }
    let mut distance = [0.; 5];
    for i in 1..=n {
        distance[i] = distance[i - 1] + ps[i].distance(ps[i - 1])
    }
    if distance[n] > 1.16 * length || length < 1e-3 {
        return None;
    }
    let ridge = 0.012;
    let mut a = ridge;
    let mut b = 0.;
    let mut c = ridge;
    let mut u = ridge * distance[n] / 3.;
    let mut w = u;
    for i in 1..n {
        let t = distance[i] / distance[n];
        let s = 1. - t;
        let x = f * (3. * t * s * s);
        let y = g * (-3. * t * t * s);
        let r = ps[i] - p.lerp(q, t * t * (3. - 2. * t));
        a += x.hypot2();
        b += x.dot(y);
        c += y.hypot2();
        u += x.dot(r);
        w += y.dot(r);
    }
    let den = a * c - b * b;
    let h = (u * c - w * b) / den;
    let k = (w * a - u * b) / den;
    if h.min(k) < 0.14 * length || h.max(k) > 0.54 * length {
        return None;
    }
    let r = p + f * h;
    let z = q - g * k;
    for i in 1..n {
        let t = distance[i] / distance[n];
        let a = p.lerp(r, t).lerp(r.lerp(z, t), t);
        let b = r.lerp(z, t).lerp(z.lerp(q, t), t);
        let norm = (b - a).normalize();
        let delta = a.lerp(b, t) - ps[i];
        if !norm.is_finite()
            || norm.dot(ts[i]) < 0.989
            || delta.cross(norm).abs() > 0.28 + 0.013 * length
            || delta.hypot() > 0.5 + 0.06 * length
        {
            return None;
        }
    }
    Some((r, z))
}
