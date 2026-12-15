//! Analytic single-ink rasterization and its adjoint for closed cubics.
//!
//! Units are px in a 128-unit em. Grid intersections divide a curve into
//! single-pixel arcs. Integrate both x dy and each Bernstein coefficient
//! times the outward normal line element. Three-point Gauss quadrature
//! suffices for both degree-five polynomials. No polygon flattening here.
//! The area integral counts winding multiplicity. Inputs must be simple
//! contours with disjoint interiors and negative exterior winding (y down).

const N: usize = 128;
pub const PIXELS: usize = N * N;
pub const D: usize = 26;
pub type Feature = [f64; D];

#[derive(Clone, Copy, Default)]
struct Axis {
    start: f64,
    a: f64,
    b: f64,
    c: f64,
}
impl Axis {
    fn new(x: f64, y: f64, z: f64, w: f64) -> Self {
        Self {
            start: x,
            a: 3. * (y - x),
            b: 3. * (x + z - 2. * y),
            c: w - x + 3. * (y - z),
        }
    }
    fn v(self, t: f64) -> f64 {
        self.start + t * (self.a + t * (self.b + t * self.c))
    }
    fn dv(self, t: f64) -> f64 {
        self.a + t * (2. * self.b + 3. * self.c * t)
    }
    fn aligned(self) -> bool {
        self.a.abs() + self.b.abs() + self.c.abs() < 1e-12
            && (self.start.round() - self.start).abs() < 1e-11
    }

    fn crossings(self, list: &mut Vec<f64>) {
        // Invert only monotone intervals. This also covers stationary
        // tangencies and nearly straight or degree-elevated segments.
        let a = 3. * self.c;
        let b = 2. * self.b;
        let c = self.a;
        let mut limits = [0., 1., 1., 1.];
        let keep = |v: f64| if v > 0. && v < 1. { v } else { 1. };
        if a.abs() < 1e-12 {
            if b.abs() > 1e-12 {
                limits[1] = keep(-c / b);
            }
        } else {
            let disc = b * b - 4. * a * c;
            if disc >= 0. {
                let q = -0.5 * (b + disc.sqrt().copysign(b));
                let r = keep(q / a);
                let s = keep(c / q);
                limits[1] = r.min(s);
                limits[2] = r.max(s);
            }
        }
        for pair in limits.windows(2) {
            let (first, last) = (pair[0], pair[1]);
            if last - first < 1e-14 {
                continue;
            }
            list.push(first);
            let (x, y) = (self.v(first), self.v(last));
            let left = x.min(y);
            let right = x.max(y);
            let low = left.ceil().max(0.) as i32;
            let high = right.floor().min(N as f64) as i32;
            for k in low..=high {
                let edge = k as f64;
                if edge - left <= 1e-12 || right - edge <= 1e-12 {
                    continue;
                }
                let (mut lo, mut hi) = (first, last);
                for _ in 0..45 {
                    let mid = 0.5 * (lo + hi);
                    if (self.v(mid) < edge) == (y > x) {
                        lo = mid;
                    } else {
                        hi = mid;
                    }
                }
                list.push(0.5 * (lo + hi));
            }
        }
    }
}

#[derive(Clone, Copy, Default)]
struct Boundary {
    pixel: usize,
    segment: usize,
    force: [f64; 8],
}

pub struct Film {
    pub alpha: Vec<f64>,
    arcs: Vec<Boundary>,
}

#[derive(Clone)]
pub struct Loops {
    pub next: Vec<usize>,
    pub prev: Vec<usize>,
    pub lengths: Vec<usize>,
}
impl Loops {
    pub fn new(s: &[f64]) -> Option<Self> {
        if !(1..=128).contains(&s.len())
            || s.iter()
                .any(|v| !v.is_finite() || v.fract() != 0. || !(1.0..=2048.).contains(v))
        {
            return None;
        }
        let lengths: Vec<_> = s.iter().map(|&k| k as usize).collect();
        let n: usize = lengths.iter().sum();
        if n > 2048 {
            return None;
        }
        let mut next = Vec::with_capacity(n);
        let mut prev = Vec::with_capacity(n);
        for &k in &lengths {
            let i = next.len();
            next.extend((0..k).map(|j| i + (j + 1) % k));
            prev.extend((0..k).map(|j| i + (j + k - 1) % k));
        }
        Some(Self {
            next,
            prev,
            lengths,
        })
    }
}

impl Film {
    pub fn paint(g: &Loops, p: &[f64], gradient: bool) -> Self {
        let mut alpha = vec![0.; PIXELS];
        let mut tail = vec![0.; PIXELS];
        let mut arcs = Vec::with_capacity(if gradient { 16 * g.next.len() } else { 0 });
        let mut events = Vec::with_capacity(72);
        let weighted = [
            (0.11270166537925831, 5. / 18.),
            (0.5, 8. / 18.),
            (0.8872983346207417, 5. / 18.),
        ];
        for (id, &next) in g.next.iter().enumerate() {
            let poly = |l: usize| {
                let k = id * 6 + l;
                Axis::new(p[k], p[k + 2], p[k + 4], p[next * 6 + l])
            };
            let x = poly(0);
            let y = poly(1);
            events.clear();
            events.push(1.);
            x.crossings(&mut events);
            y.crossings(&mut events);
            events.sort_unstable_by(f64::total_cmp);
            let xs = x.aligned();
            let ys = y.aligned();
            for interval in events.windows(2) {
                let (a, b) = (interval[0], interval[1]);
                if b - a < 1e-13 {
                    continue;
                }
                let mid = 0.5 * (a + b);
                let ix = (if xs {
                    x.start.round()
                } else {
                    x.v(mid).floor()
                }) as i32;
                let iy = (if ys {
                    y.start.round()
                } else {
                    y.v(mid).floor()
                }) as i32;
                if ix > N as i32 || iy < 0 || iy > N as i32 {
                    continue;
                }
                if iy < N as i32 {
                    let iy = iy as usize;
                    // All cells strictly to the right receive integral dy.
                    if ix < N as i32 - 1 {
                        tail[iy * N + (ix + 1).max(0) as usize] += y.v(b) - y.v(a);
                    }
                }
                if ix < 0 {
                    continue;
                }
                let mut force = [0.; 8];
                let mut fill = 0.;
                for (u, w) in weighted {
                    let t = a + (b - a) * u;
                    let dy = y.dv(t) * w * (b - a);
                    fill += (1. + ix as f64 - x.v(t)) * dy;
                    if gradient {
                        let dx = x.dv(t) * w * (b - a);
                        let h = 1. - t;
                        for (v, m) in [h * h * h, 3. * h * h * t, 3. * t * t * h, t * t * t]
                            .iter()
                            .enumerate()
                        {
                            force[2 * v] -= m * dy;
                            force[2 * v + 1] += m * dx;
                        }
                    }
                }
                if ix < N as i32 && iy < N as i32 {
                    alpha[iy as usize * N + ix as usize] += fill;
                }
                if gradient {
                    // At an edge running exactly along a pixel boundary,
                    // take the symmetric derivative of the two one-sided limits.
                    if xs || ys {
                        for d in &mut force {
                            *d *= if xs && ys { 0.25 } else { 0.5 };
                        }
                    }
                    for j in (iy - i32::from(ys))..=iy {
                        for i in (ix - i32::from(xs))..=ix {
                            if (0..N as i32).contains(&i) && (0..N as i32).contains(&j) {
                                arcs.push(Boundary {
                                    pixel: j as usize * N + i as usize,
                                    segment: id,
                                    force,
                                });
                            }
                        }
                    }
                }
            }
        }
        for j in 0..N {
            let mut sum = 0.;
            for i in j * N..(j + 1) * N {
                sum += tail[i];
                alpha[i] = (alpha[i] + sum).clamp(0., 1.);
            }
        }
        Self { alpha, arcs }
    }
}

fn filter<T: Copy + Default, const C: usize>(a: &[[T; C]]) -> Vec<[T; C]>
where
    T: std::ops::AddAssign + std::ops::Mul<f64, Output = T>,
    [T; C]: Default,
{
    let mut kernel = [1.; 7];
    for (j, v) in kernel.iter_mut().enumerate() {
        *v = (-0.5 * ((j as f64 - 3.) / 1.1).powi(2)).exp();
    }
    let s: f64 = kernel.iter().sum();
    for v in &mut kernel {
        *v /= s;
    }
    let mut out = vec![[T::default(); C]; PIXELS];
    let mut scratch = vec![[T::default(); C]; PIXELS];
    for i in 0..PIXELS {
        let x = i % N;
        let mut tmp = [T::default(); C];
        for k in 3usize.saturating_sub(x)..(N + 3 - x).min(7) {
            for (d, &v) in tmp.iter_mut().zip(&a[i + k - 3]) {
                *d += v * kernel[k];
            }
        }
        scratch[i] = tmp;
    }
    for i in 0..PIXELS {
        let y = i / N;
        let mut tmp = [T::default(); C];
        for k in 3usize.saturating_sub(y)..(N + 3 - y).min(7) {
            for (d, &v) in tmp.iter_mut().zip(&scratch[i + k * N - 3 * N]) {
                *d += v * kernel[k];
            }
        }
        out[i] = tmp;
    }
    out
}

fn derivative(i: usize, step: usize) -> (usize, usize, f64) {
    let axis = (i / step) % N;
    if axis == 0 {
        (i, i + step, 1.)
    } else if axis == N - 1 {
        (i - step, i, 1.)
    } else {
        (i - step, i + step, 0.5)
    }
}

fn angular(a: &[f64], v: &mut Feature, gradient: bool) -> Option<Vec<[f64; 4]>> {
    let kernel: Vec<_> = a.iter().map(|&x| [x]).collect();
    let blurred = filter(&kernel);
    let mut edge = vec![[0.; 4]; PIXELS];
    let mut sums = [0.; 4];
    for (j, d) in edge.iter_mut().enumerate() {
        let diff = |s| {
            let (l, r, k) = derivative(j, s);
            k * (blurred[r][0] - blurred[l][0])
        };
        let dx = diff(1);
        let dy = diff(N);
        let q = dx * dx + dy * dy;
        if q < 1e-23 {
            continue;
        }
        let r = q.sqrt();
        let k = 1. / (q + 1e-8);
        let c = (dx * dx - dy * dy) * k;
        let s = 2. * dx * dy * k;
        sums[0] += r;
        sums[1] += r * c;
        sums[2] += r * s;
        sums[3] += r * (2. * c * c - 1.);
        *d = [dx, dy, c, s];
    }
    let n = sums[0];
    if n < 0.1 {
        return None;
    }
    v[6] = (n / N as f64).ln();
    v[7] = sums[1] / n;
    v[8] = sums[2] / n;
    v[9] = sums[3] / n;
    if !gradient {
        return Some(vec![]);
    }
    let mut adj = vec![[0.; 4]; PIXELS];
    for (j, [dx, dy, c, s]) in edge.into_iter().enumerate() {
        let q = dx * dx + dy * dy;
        if q < 1e-23 {
            continue;
        }
        let mass = q.sqrt();
        let k = 2. * mass / (q + 1e-8);
        for (step, u, b, z) in [(1, dx, dx, dy), (N, dy, -dy, dx)] {
            let dc = k * (b - c * u);
            let ds = k * (z - s * u);
            let unit = u / mass;
            let f = [
                unit,
                unit * (c - v[7]) + dc,
                unit * (s - v[8]) + ds,
                unit * (2. * c * c - 1. - v[9]) + 4. * c * dc,
            ];
            let (l, r, div) = derivative(j, step);
            for (m, t) in f.iter().enumerate() {
                let g = t * div / n;
                adj[l][m] -= g;
                adj[r][m] += g;
            }
        }
    }
    Some(filter(&adj))
}

fn lag(k: usize) -> (i32, i32) {
    let w = [2, 5, 10, 20][k / 4];
    [(w, 0), (0, w), (w, w), (-w, w)][k % 4]
}

fn neighbor(a: &[f64], i: usize, x: i32, y: i32) -> f64 {
    let u = (i % N) as i32 + x;
    let v = (i / N) as i32 + y;
    if (0..N as i32).contains(&u) && (0..N as i32).contains(&v) {
        a[v as usize * N + u as usize]
    } else {
        0.
    }
}

fn stats(a: &[f64]) -> Option<Feature> {
    let mut v = [0.; D];
    let mut total = 0.;
    let (mut x, mut y, mut u, mut w, mut z) = (0., 0., 0., 0., 0.);
    for (j, &mass) in a.iter().enumerate() {
        if mass == 0. {
            continue;
        }
        let px = ((j % N) as f64 + 0.5) / N as f64;
        let py = ((j / N) as f64 + 0.5) / N as f64;
        total += mass;
        x += mass * px;
        y += mass * py;
        u += mass * px * px;
        w += mass * py * py;
        z += mass * px * py;
    }
    if total < 0.1 {
        return None;
    }
    x /= total;
    y /= total;
    let sx = (u / total - x * x).sqrt();
    let sy = (w / total - y * y).sqrt();
    if !(sx > 1e-9 && sy > 1e-9) {
        return None;
    }
    v[..6].copy_from_slice(&[
        (total / PIXELS as f64).ln(),
        x,
        y,
        sx.ln(),
        sy.ln(),
        (z / total - x * y) / (sx * sy),
    ]);
    for (k, d) in v[10..].iter_mut().enumerate() {
        let (dx, dy) = lag(k);
        let start = (-dx).max(0) as usize;
        let end = N - dx.max(0) as usize;
        let delta = dy * N as i32 + dx;
        let mut q = 0.;
        for row in 0..N - dy as usize {
            let l = row * N + start;
            let r = (l as i32 + delta) as usize;
            for (&b, &c) in a[l..l + end - start].iter().zip(&a[r..r + end - start]) {
                q += b * c;
            }
        }
        *d = q / total;
    }
    Some(v)
}

pub fn properties(a: &[f64]) -> Option<Feature> {
    if a.len() != PIXELS || a.iter().any(|v| !v.is_finite() || *v < 0. || *v > 1.) {
        return None;
    }
    let mut v = stats(a)?;
    angular(a, &mut v, false)?;
    Some(v)
}

impl Film {
    // Layout of the Jacobian is parameter-major so that a gradient for
    // all observables can be accumulated in one pass over boundary arcs.
    pub fn linearize(&self, order: &Loops) -> Option<(Feature, Vec<Feature>)> {
        let a = &self.alpha;
        let mut v = stats(a)?;
        let edge = angular(a, &mut v, true)?;
        let n = (v[0].exp() * PIXELS as f64).recip();
        let sx = v[3].exp().recip();
        let sy = v[4].exp().recip();
        let mut j = vec![[0.; D]; order.next.len() * 6];
        for arc in &self.arcs {
            let k = arc.pixel;
            let x = ((k % N) as f64 + 0.5) / N as f64 - v[1];
            let y = ((k / N) as f64 + 0.5) / N as f64 - v[2];
            let u = x * sx;
            let w = y * sy;
            let mut g = [0.; D];
            g[..6].copy_from_slice(&[
                n,
                x * n,
                y * n,
                0.5 * (u * u - 1.) * n,
                0.5 * (w * w - 1.) * n,
                (u * w - 0.5 * v[5] * (u * u + w * w)) * n,
            ]);
            g[6..10].copy_from_slice(&edge[k]);
            for (z, d) in g[10..].iter_mut().enumerate() {
                let (dx, dy) = lag(z);
                *d = (neighbor(a, k, dx, dy) + neighbor(a, k, -dx, -dy) - v[z + 10]) * n;
            }
            for (l, &c) in arc.force.iter().enumerate() {
                let id = if l < 6 {
                    arc.segment * 6 + l
                } else {
                    order.next[arc.segment] * 6 + l - 6
                };
                for (out, &v) in j[id].iter_mut().zip(&g) {
                    *out += v * c;
                }
            }
        }
        Some((v, j))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn oval() -> (Loops, Vec<f64>) {
        let g = Loops::new(&[4.]).unwrap();
        let x = vec![
            13.13, 62.97, 15.42, 89.12, 44.2, 111.13, 64.81, 110.7, 108.2, 105.29, 116.13, 92.72,
            114.97, 61.15, 115.16, 32.5, 88.14, 26.7, 61.7, 20.91, 38.7, 14.3, 10.83, 38.5,
        ];
        (g, x)
    }

    #[test]
    fn compare_integrals() {
        let (g, x) = oval();
        let raw = Film::paint(&g, &x, false);
        let mut area = 0.;
        for i in 0usize..4 {
            let h = |t: usize| {
                Axis::new(
                    x[i * 6 + t],
                    x[i * 6 + t + 2],
                    x[i * 6 + t + 4],
                    x[(i + 1) % 4 * 6 + t],
                )
            };
            for (u, w) in [
                (0.11270166537925831, 5. / 18.),
                (0.5, 8. / 18.),
                (0.8872983346207417, 5. / 18.),
            ] {
                area -= h(0).v(u) * h(1).dv(u) * w;
            }
        }
        assert!((area - raw.alpha.iter().sum::<f64>()).abs() < 1e-8);
    }

    #[test]
    fn compare_derivative() {
        let (g, mut x) = oval();
        let raw = Film::paint(&g, &x, true);
        let (v, j) = raw.linearize(&g).unwrap();
        assert_eq!(v, properties(&raw.alpha).unwrap());
        let eps = 1e-5;
        for i in 0..x.len() {
            let mut endpoint = |d| {
                let keep = x[i];
                x[i] += d;
                let y = properties(&Film::paint(&g, &x, false).alpha).unwrap();
                x[i] = keep;
                y
            };
            let a = endpoint(-eps);
            let b = endpoint(eps);
            for k in 0..D {
                let numeric = (b[k] - a[k]) / (2. * eps);
                let diff = (numeric - j[i][k]).abs();
                assert!(
                    diff < 3e-7,
                    "parameter {i}, attribute {k}, {numeric} vs {}",
                    j[i][k]
                );
            }
        }
    }

    #[test]
    fn clipped_body() {
        let g = Loops::new(&[4.]).unwrap();
        let x = [
            -1., -1., -1., 1., -1., 4., -1., 7., 2., 7., 6., 7., 9., 7., 9., 4., 9., 1., 9., -1.,
            6., -1., 2., -1.,
        ];
        let y = Film::paint(&g, &x, true);
        assert!((y.alpha.iter().sum::<f64>() - 63.).abs() < 1e-9);
        for (i, m) in y.alpha.into_iter().enumerate() {
            let target = if i / N < 7 && i % N < 9 { 1. } else { 0. };
            assert!((target - m).abs() < 1e-9);
        }
    }
}
