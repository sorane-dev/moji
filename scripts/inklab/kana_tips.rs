//! Subpixel samples of short end strokes. Reference inputs are 128×128
//! opacity masks. A proposed glyph is evaluated directly on its cubics.
//! All positions and the two splice parameters accompany the descriptor.

use std::ops::{Add, Mul, Sub};

#[derive(Clone, Copy, Default)]
struct P(f64, f64);
impl Add for P {
    type Output = Self;
    fn add(self, t: Self) -> Self {
        Self(self.0 + t.0, self.1 + t.1)
    }
}
impl Sub for P {
    type Output = Self;
    fn sub(self, t: Self) -> Self {
        Self(self.0 - t.0, self.1 - t.1)
    }
}
impl Mul<f64> for P {
    type Output = Self;
    fn mul(self, s: f64) -> Self {
        Self(self.0 * s, self.1 * s)
    }
}
impl P {
    fn dot(self, t: Self) -> f64 {
        self.0 * t.0 + self.1 * t.1
    }
    fn length(self) -> f64 {
        self.dot(self).sqrt()
    }
    fn unit(self) -> Self {
        self * (1. / self.length().max(1e-9))
    }
    fn turn(self) -> Self {
        Self(-self.1, self.0)
    }
    fn mark(self, out: &mut Vec<f64>) {
        out.extend([self.0, self.1]);
    }
}

fn area(c: &[P]) -> f64 {
    0.5 * c
        .iter()
        .zip(c.iter().cycle().skip(1))
        .map(|(&p, &q)| p.turn().dot(q))
        .sum::<f64>()
}

fn loops(alpha: &[f64]) -> Option<Vec<Vec<P>>> {
    const N: usize = 130;
    if alpha.len() != 128 * 128 || alpha.iter().any(|x| !(0.0..=255.).contains(x)) {
        return None;
    }
    let mut a = vec![0.; N * N];
    for (i, row) in alpha.chunks_exact(128).enumerate() {
        let j = (1 + i) * N + 1;
        a[j..j + 128].copy_from_slice(row);
    }
    let mut graph = vec![None; N * N * 2];
    let mut start = Vec::new();
    for i in 0..N - 1 {
        for j in 0..N - 1 {
            let k = i * N + j;
            let black = [k, k + 1, k + N + 1, k + N].map(|u| a[u] >= 127.5);
            if black[0] == black[1] && black[1] == black[2] && black[2] == black[3] {
                continue;
            }
            let e = [k * 2, k * 2 + 3, k * 2 + N * 2, k * 2 + 1];
            for b in 0..4 {
                if black[b] || !black[(b + 1) % 4] {
                    continue;
                }
                let dst = (1..4)
                    .rev()
                    .map(|d| (b + d) % 4)
                    .find(|&q| black[q] && !black[(q + 1) % 4])?;
                graph[e[b]] = Some(e[dst]);
                start.push(e[b]);
            }
        }
    }
    let mut result = Vec::new();
    for s in start {
        if graph[s].is_none() {
            continue;
        }
        let mut c = Vec::new();
        let mut key = s;
        loop {
            let k = key / 2;
            let axis = key % 2;
            let j = k + if axis == 0 { 1 } else { N };
            let p = P((k % N) as f64 - 0.5, (k / N) as f64 - 0.5);
            let f = (127.5 - a[k]) / (a[j] - a[k]);
            c.push(p + if axis == 0 { P(f, 0.) } else { P(0., f) });
            key = graph[key].take()?;
            if key == s {
                break;
            }
        }
        if c.len() > 3 && area(&c).abs() > 0.7 {
            result.push(c)
        }
    }
    result.sort_by(|a, b| {
        let (x, y) = (area(a), area(b));
        (x > 0.).cmp(&(y > 0.)).then(y.abs().total_cmp(&x.abs()))
    });
    Some(result)
}

fn sample_curve(knots: &[f64]) -> Vec<P> {
    let n = knots.len() / 6;
    let mut out = Vec::with_capacity(n * 22);
    for i in 0..n {
        let at = |j: usize| {
            P(
                knots[(6 * i + j) % knots.len()],
                knots[(6 * i + j + 1) % knots.len()],
            )
        };
        let (a, b, c, d) = (at(0), at(2), at(4), at(6));
        for k in 0..22 {
            let t = k as f64 / 22.;
            let s = 1. - t;
            out.push(
                a * (s * s * s) + b * (3. * s * s * t) + c * (3. * s * t * t) + d * (t * t * t),
            );
        }
    }
    out
}

struct Track {
    p: Vec<P>,
    arc: Vec<f64>,
    frame: Vec<P>,
    params: Vec<f64>,
    pitch: f64,
    span: f64,
    segments: usize,
}

impl Track {
    fn make(p: Vec<P>, stride: usize) -> Option<Self> {
        let segments = p.len() / stride;
        if segments < 1 {
            return None;
        }
        let mut arc = vec![0.];
        for (&a, &b) in p.iter().zip(p.iter().cycle().skip(1)) {
            arc.push(*arc.last()? + (a - b).length());
        }
        let span = *arc.last()?;
        if !(1e-5..65536.).contains(&span) {
            return None;
        }
        let n = (span / 0.78).round_ties_even().max(12.) as usize;
        let pitch = span / n as f64;
        let mut me = Self {
            p,
            arc,
            frame: Vec::with_capacity(n),
            params: Vec::with_capacity(n),
            pitch,
            span,
            segments,
        };
        for i in 0..n {
            let (x, u) = me.at(i as f64 / n as f64 * span);
            me.frame.push(x);
            me.params.push(u / stride as f64);
        }
        Some(me)
    }
    fn at(&self, s: f64) -> (P, f64) {
        let d = s % self.span;
        let j = self
            .arc
            .partition_point(|x| *x <= d)
            .saturating_sub(1)
            .min(self.p.len() - 1);
        let a = self.p[j];
        let b = self.p[(j + 1) % self.p.len()];
        let t = (d - self.arc[j]) / (self.arc[j + 1] - self.arc[j]).max(1e-12);
        (a + (b - a) * t, j as f64 + t)
    }
}

#[derive(Clone, Copy)]
struct Cap {
    i: usize,
    gap: usize,
    size: f64,
    axis: P,
    quality: f64,
}

impl Cap {
    fn write(self, t: &Track, ring: usize, hira: f64, out: &mut Vec<f64>) {
        let n = t.frame.len();
        let Self {
            i,
            gap,
            size,
            axis,
            quality,
        } = self;
        let side = P(axis.1, -axis.0);
        let local: [P; 41] =
            std::array::from_fn(|j| t.at((i as f64 + (gap as f64 / 40.) * j as f64) * t.pitch).0);
        let base = (local[0] + local[40]) * 0.5;
        let mut high = f64::NEG_INFINITY;
        let mut tip = base;
        for &p in &local {
            let depth = (p - base).dot(axis);
            if depth > high {
                tip = p;
                high = depth;
            }
        }
        let end = i + gap;
        out.extend([
            ring as f64,
            i as f64,
            gap as f64,
            t.params[i],
            t.params[end % n] + (end / n * t.segments) as f64,
        ]);
        ((base - P(64., 64.)) * (1. / 64.)).mark(out);
        axis.mark(out);
        out.extend([(size / 8.).ln(), high / size - 1., quality - 1., hira]);
        ((tip - P(64., 64.)) * (1. / 64.)).mark(out);
        for left in [true, false] {
            for q in [0.43, 0.86, 1.41] {
                let step = (size / t.pitch * q).round_ties_even().max(1.) as usize;
                let u = if left {
                    t.frame[(n + i - step % n) % n] - local[0]
                } else {
                    t.frame[(end + step) % n] - local[40]
                };
                let v = u.unit();
                out.extend([v.dot(side), v.dot(axis)]);
            }
        }
        for p in local {
            let v = p - base;
            out.extend([v.dot(side) / size, v.dot(axis) / high]);
        }
    }
}

fn find(t: &Track, ring: usize, hira: f64, out: &mut Vec<f64>) {
    let p = &t.frame;
    let n = p.len();
    if n < 16 || area(p) >= 0. {
        return;
    }
    let step = t.pitch;
    let by = |s: f64| (s / step).round_ties_even() as usize;
    let r = by(2.35).max(1) % n;
    let mut stable = Vec::with_capacity(n);
    let mut vel = Vec::with_capacity(n);
    for i in 0..n {
        let a = (p[i] - p[(i + n - r) % n]).unit();
        let b = (p[(i + r) % n] - p[i]).unit();
        vel.push((a + b).unit());
        stable.push(a.dot(b));
    }
    let first = by(5.2).max(5);
    let last = (n / 2 + 1).min(by(59.));
    let mut valid = Vec::new();
    for i in 0..n {
        if stable[i] <= 0.65 {
            continue;
        }
        for gap in first..last {
            let j = (i + gap) % n;
            if stable[j] <= 0.65 {
                continue;
            }
            let vec = p[j] - p[i];
            let w = vec.length();
            let arc = gap as f64 * step;
            if w <= 1.85 || w >= 24. || arc <= w * 1.86 || arc >= w * 5.1 {
                continue;
            }
            let axis = vec.turn() * (1. / w);
            if axis.dot(vel[i]) <= 0.65 || axis.dot(vel[j]) >= -0.65 {
                continue;
            }
            let base = (p[i] + p[j]) * 0.5;
            let mut height = 0f64;
            let mut low = 1f64;
            let mut wide = 0f64;
            let mut total = 0.;
            for k in 1..16 {
                let m = ((gap * k) as f64 / 16.).round_ties_even() as usize;
                let v = (p[(i + m) % n] - base) * (1. / w);
                let h = axis.dot(v);
                let lateral = axis.turn().dot(v);
                height = height.max(h);
                low = low.min(h);
                wide = wide.max(lateral.abs());
                total += lateral;
            }
            if height <= 0.38 || height >= 1.95 || low <= -0.05 || wide >= 1.22 {
                continue;
            }
            let reach = by((w * 0.72).clamp(2.4, 7.)) % n;
            let a = p[i] - p[(n + i - reach) % n];
            let b = p[j] - p[(j + reach) % n];
            let travel = (a + b).unit().dot(axis);
            let normal = (vel[i] - vel[j]).dot(axis) * 0.5;
            let mut quality = 1. - 1.9 * (1. - normal) - 0.46 * (2. - stable[i] - stable[j]);
            quality -= 0.52 * (height - 1.04).powi(2) + 0.19 * (total * 2. / 15.).powi(2);
            quality -= 0.52 * (1. - travel) + 0.24 * (2. - a.unit().dot(axis) - b.unit().dot(axis));
            quality -= 0.14 * (wide - 0.63).max(0.);
            if quality > 0.49 {
                valid.push(Cap {
                    i,
                    gap,
                    size: w,
                    axis,
                    quality,
                })
            }
        }
    }
    valid.sort_by(|a, b| b.quality.total_cmp(&a.quality));
    let mut blocked = vec![false; n];
    for cap in valid {
        let extent = cap.i..=cap.i + cap.gap;
        if extent.clone().any(|i| blocked[i % n]) {
            continue;
        }
        for i in extent {
            blocked[i % n] = true;
        }
        cap.write(t, ring, hira, out);
    }
}

pub fn read(source: &[f64], is_curve: bool) -> Option<Vec<f64>> {
    let (&hira, data) = source.split_first()?;
    if hira != 0. && hira != 1. {
        return None;
    }
    let mut out = Vec::new();
    if is_curve {
        let (&n, row) = data.split_first()?;
        if !(1.0..=64.).contains(&n) || n.fract() != 0. || row.len() < n as usize {
            return None;
        }
        let (lengths, mut drawing) = row.split_at(n as usize);
        if drawing.iter().any(|x| !x.is_finite() || x.abs() > 512.) {
            return None;
        }
        for (i, &count) in lengths.iter().enumerate() {
            if !(1.0..=2048.).contains(&count) || count.fract() != 0. {
                return None;
            }
            let (x, left) = drawing.split_at_checked(count as usize * 6)?;
            drawing = left;
            find(&Track::make(sample_curve(x), 22)?, i, hira, &mut out);
        }
        if !drawing.is_empty() {
            return None;
        }
    } else {
        for (i, p) in loops(data)?.into_iter().enumerate() {
            find(&Track::make(p, 1)?, i, hira, &mut out);
        }
    }
    Some(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn directions() {
        let mut a = vec![0.; 128 * 128];
        for y in 18..90 {
            a[128 * y + 40..128 * y + 51].fill(255.);
        }
        let mut b = vec![0.];
        b.extend(&a);
        let g = loops(&a).unwrap();
        assert_eq!(g.len(), 1);
        assert!(area(&g[0]) < 0.);
        let points = read(&b, false).unwrap();
        assert_eq!(points.len(), 109 * 2);
        assert!(points[8] * points[109 + 8] < -0.99);
        b.truncate(7);
        assert!(read(&b, false).is_none());
        assert!(read(&[0., 2., 12., 15.], true).is_none());
        assert!(read(&[1., 1., 1., 0., 0., 0., 0., 0., 0.], true).is_none());
    }
}
