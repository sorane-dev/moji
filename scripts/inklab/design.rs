//! Cross-family editing on arbitrary closed cubic outlines. Rasterisation is
//! used only to observe nearby ink. The client edits the original points.
//! This module builds both for WebAssembly SIMD and native regression tests.
use std::{
    cell::RefCell,
    collections::BTreeMap,
    ops::{Add, Mul, Sub},
};
include!("linear.rs");

const DIM: usize = 51;
const VIEW: usize = 94;
const W: usize = 128;
const K: usize = 30;
const RATE: f64 = 0.128;

#[derive(Clone, Copy, Default, Debug)]
struct Pt(f32, f32);
impl Add for Pt {
    type Output = Self;
    fn add(self, b: Self) -> Self {
        Self(self.0 + b.0, self.1 + b.1)
    }
}
impl Sub for Pt {
    type Output = Self;
    fn sub(self, b: Self) -> Self {
        Self(self.0 - b.0, self.1 - b.1)
    }
}
impl Mul<f32> for Pt {
    type Output = Self;
    fn mul(self, b: f32) -> Self {
        Self(self.0 * b, self.1 * b)
    }
}
impl Pt {
    fn dot(self, b: Pt) -> f32 {
        self.0 * b.0 + self.1 * b.1
    }
    fn size(self) -> f32 {
        self.dot(self).sqrt()
    }
    fn unit(self, eps: f32) -> Self {
        self * self.size().max(eps).recip()
    }
    fn turn(self) -> Self {
        Self(self.1, -self.0)
    }
    fn pair(self) -> [f32; 2] {
        [self.0, self.1]
    }
    fn min(self, b: Pt) -> Self {
        Self(self.0.min(b.0), self.1.min(b.1))
    }
    fn max(self, b: Pt) -> Self {
        Self(self.0.max(b.0), self.1.max(b.1))
    }
}

fn box_of(row: &[Pt]) -> (Pt, Pt) {
    let mut lo = row[0];
    let mut hi = row[0];
    for &p in row {
        lo = lo.min(p);
        hi = hi.max(p)
    }
    ((lo + hi) * 0.5, hi - lo)
}

struct Segment([Pt; 4]);
impl Segment {
    fn at(&self, t: f32) -> (Pt, Pt) {
        let [a, b, c, d] = self.0;
        let u = 1. - t;
        let px = a * (u * u * u) + b * (3. * t * u * u) + c * (3. * t * t * u) + d * (t * t * t);
        let dx = a * (-3. * u * u)
            + b * (3. * (u * u - 2. * t * u))
            + c * (3. * (2. * t * u - t * t))
            + d * (3. * t * t);
        (px, dx)
    }
    fn area(&self) -> f64 {
        let mut value = 0.;
        for (u, w) in [(0.1127016654, 5.), (0.5, 8.), (0.8872983346, 5.)] {
            let (p, d) = self.at(u);
            value += w * f64::from(p.dot(d.turn()));
        }
        value / 36.
    }
}
fn logical(x: bool) -> f32 {
    u8::from(x) as f32
}

struct Glyph {
    x: Vec<Pt>,
    on: Vec<bool>,
    end: Vec<usize>,
    links: Vec<[usize; 4]>,
    start: Vec<usize>,
    sign: f32,
}
impl Glyph {
    fn new(src: &[f32]) -> Option<Self> {
        let n = src.len() / 3;
        if n == 0 || n > 4096 || src.len() != 3 * n {
            return None;
        }
        let mut x = Vec::with_capacity(n);
        let mut on = vec![false; n];
        let mut end = Vec::new();
        let mut links = vec![[0; 4]; n];
        let mut start = vec![0; n];
        let mut first = 0;
        for (i, row) in src.chunks_exact(3).enumerate() {
            if !row
                .iter()
                .all(|&q| q.is_finite() && q.trunc() == q && q.abs() <= 4096.)
                || !(0. ..=3.).contains(&row[2])
            {
                return None;
            }
            x.push(Pt(
                (row[0] as f64 * RATE) as f32,
                (row[1] as f64 * RATE) as f32,
            ));
            let flags = row[2] as u8;
            on[i] = flags & 1 == 1;
            if flags & 2 > 0 {
                if !on[first] {
                    return None;
                }
                let mut previous = first;
                for j in first..=i {
                    if on[j] {
                        previous = j
                    }
                    start[j] = previous;
                    links[j][0] = if j == first { i } else { j - 1 };
                    links[j][1] = if j == i { first } else { j + 1 };
                }
                end.push(i + 1);
                first = i + 1;
            }
        }
        if first != n {
            return None;
        }
        for j in 0..n {
            let a = start[j];
            let r = links[a][1];
            let b = if on[r] {
                r
            } else {
                let mid = links[r][1];
                let last = links[mid][1];
                if on[mid] || !on[last] || j - a > 2 {
                    return None;
                }
                last
            };
            links[j][2] = start[links[a][0]];
            links[j][3] = b;
        }
        let mut g = Self {
            x,
            on,
            end,
            links,
            start,
            sign: 1.,
        };
        let area: f64 = (0..n)
            .filter(|&i| g.on[i])
            .map(|i| g.segment(i).area())
            .sum();
        if area.abs() < 1.0e-3 {
            return None;
        }
        g.sign = area.signum() as f32;
        Some(g)
    }
    fn segment(&self, i: usize) -> Segment {
        let a = self.start[i];
        let b = self.links[i][3];
        let v = self.x[a];
        let w = self.x[b];
        let right = self.links[a][1];
        if self.on[right] {
            let t = (w - v) * (1. / 3.);
            Segment([v, v + t, w - t, w])
        } else {
            Segment([v, self.x[right], self.x[self.links[b][0]], w])
        }
    }

    fn miter(&self, i: usize) -> [Pt; 4] {
        let x = &self.x;
        let [l, r, _, _] = self.links[i];
        let mut u = (x[i] - x[l]).unit(0.005).turn() * self.sign;
        let mut v = (x[r] - x[i]).unit(0.005).turn() * self.sign;
        if u.dot(u) < 0.3 {
            u = v
        }
        if v.dot(v) < 0.3 {
            v = u
        }
        let a = (u + v) * 0.5;
        let b = (u - v) * 0.5;
        let n = a * a.dot(a).max(0.24).recip();
        let alt = b * b.dot(b).max(0.02).recip();
        let wh = n * ((u.0 * u.0 + v.0 * v.0) * 0.5) + alt * ((u.0 * u.0 - v.0 * v.0) * 0.5);
        [wh, n - wh, u, v]
    }

    // Integrate each line against one-pixel horizontal bands. A line
    // contributes full signed area to the left of its minimum x and
    // partial area over the x interval it crosses. A prefix array makes
    // the cost proportional to perimeter. Clamp the signed sum only at
    // the end (the FreeType style of non-zero coverage at junctions).
    fn ink(&self) -> Vec<f32> {
        let mut result = vec![0f64; W * W];
        let mut delta = vec![0f64; W * W];
        let quant = |p: Pt| {
            Pt(
                (p.0 * 64.).round_ties_even() / 64.,
                (p.1 * 64.).round_ties_even() / 64.,
            )
        };
        let mut add = |a: Pt, b: Pt| {
            if a.1 == b.1 {
                return;
            }
            let (top, bottom, w) = if a.1 < b.1 { (a, b, 1.) } else { (b, a, -1.) };
            let (px, py) = (top.0 as f64, top.1 as f64);
            let bot = bottom.1 as f64;
            let slope = (bottom.0 as f64 - px) / (bot - py);
            for y in py.floor() as usize..(bot.ceil() as usize).min(W) {
                let row = y * W;
                let t = py.max(y as f64);
                let u = bot.min((y + 1) as f64);
                let p = px + slope * (t - py);
                let r = px + slope * (u - py);
                let x = p.min(r);
                let z = p.max(r);
                let h = (u - t) * w;
                let k = (x.floor() as usize).min(W);
                if k > 0 {
                    delta[row] += h;
                    if k < W {
                        delta[row + k] -= h
                    }
                }
                for j in k..(z.ceil() as usize).min(W) {
                    let lo = j as f64;
                    let a = x.max(lo);
                    let b = z.min(lo + 1.);
                    let fraction = if z - x < 1.0e-10 {
                        (x - lo).clamp(0., 1.)
                    } else {
                        ((b - a) * (0.5 * (a + b) - lo) + (z - b)) / (z - x)
                    };
                    result[row + j] += h * fraction;
                }
            }
        };
        for i in 0..self.x.len() {
            if !self.on[i] {
                continue;
            }
            let right = self.links[i][1];
            let mut last = quant(self.x[i]);
            if self.on[right] {
                add(last, quant(self.x[right]))
            } else {
                let arc = Segment(self.segment(i).0.map(quant));
                let [a, b, c, d] = arc.0;
                let flat = (a + c - b * 2.).size().max((b + d - c * 2.).size());
                let count = (flat * 12.).sqrt().ceil().clamp(3., 54.) as usize;
                for s in 1..=count {
                    let p = arc.at(s as f32 / count as f32).0;
                    add(last, p);
                    last = p;
                }
            }
        }
        for start in (0..result.len()).step_by(W) {
            let mut acc = 0.;
            for i in start..start + W {
                acc += delta[i];
                result[i] += acc;
            }
        }
        result
            .iter()
            .map(|v| (v.abs() * 256.).floor().min(255.) as f32)
            .collect()
    }
}

// Training caches the static local geometry at half precision. Round ties
// to even for the small, finite values used by the model.
fn half(t: f32) -> f32 {
    let v = t.abs();
    if v < 2.0f32.powi(-14) {
        return (t * 16_777_216.).round_ties_even() / 16_777_216.;
    }
    let bits = t.to_bits();
    f32::from_bits((bits + 0xfff + ((bits >> 13) & 1)) & !0x1fff)
}

fn sample(im: &[f32], site: Pt) -> f32 {
    // Subpixel bilinear interpolation with a zero outside the body.
    let [a, b] = (site - Pt(0.5, 0.5)).pair();
    let x = a.floor() as i32;
    let y = b.floor() as i32;
    let pixel = |x: i32, y: i32| {
        if x < 0 || y < 0 || x >= 128 || y >= 128 {
            0.
        } else {
            im[(y * 128 + x) as usize]
        }
    };
    let r = a - x as f32;
    let s = b - y as f32;
    let row = |y: i32| pixel(x, y) * (1. - r) + pixel(x + 1, y) * r;
    (row(y) * (1. - s) + row(y + 1) * s).round_ties_even() / 127.5 - 1.
}

struct Observed {
    geo: Vec<f32>,
    view: Vec<f32>,
    global: Vec<[Pt; 6]>,
}
fn direction(v: Pt) -> [f32; 6] {
    let d = v.size();
    let f = v.unit(0.025);
    [
        f.0,
        f.1,
        d.ln_1p() * 0.5 - 1.,
        logical(d < 1.),
        logical(v.0 == 0.),
        logical(v.1 == 0.),
    ]
}
impl Glyph {
    fn features(&self, im: &[f32]) -> Observed {
        const PATCH: [f32; 7] = [-10., -5., -2., 0., 2., 5., 10.];
        const OFF: [f32; 15] = [
            -24., -16., -10., -6., -4., -2., -1., 0., 1., 2., 4., 6., 10., 16., 24.,
        ];
        let x = &self.x;
        let n = x.len();
        let (mid, span) = box_of(x);
        let span = span.max(Pt(4., 4.));
        let density = (im.iter().sum::<f32>() / (80. * (W * W) as f32)).min(1.);
        let count = ((n as f32).ln_1p() / 5. - 1.).min(1.);
        let mut out = Observed {
            geo: Vec::with_capacity(n * DIM),
            view: Vec::with_capacity(n * VIEW),
            global: Vec::with_capacity(n),
        };
        let mut first = 0;
        for &end in &self.end {
            let (center, size) = box_of(&x[first..end]);
            let size = size.max(Pt(1., 1.));
            for i in first..end {
                let p = x[i];
                let [l, r, _, b] = self.links[i];
                let a = self.start[i];
                let [wh, hv, u, v] = self.miter(i);
                let vec = direction(x[b] - x[a]);
                let z = &mut out.geo;
                z.extend([
                    logical(self.on[i]),
                    logical(self.on[self.links[a][1]]),
                    (i - a) as f32,
                    vec[0],
                    vec[1],
                    vec[2],
                    logical(self.on[l]),
                    logical(self.on[r]),
                    vec[4],
                    vec[5],
                ]);
                z.extend(direction(x[l] - p));
                z.extend(direction(x[r] - p));
                let t = p * (1. / 64.) - Pt(1., 1.);
                z.extend([
                    t.0,
                    t.1,
                    2. * (p.0 - mid.0) / span.0,
                    2. * (p.1 - mid.1) / span.1,
                    span.0 / 64. - 1.,
                    span.1 / 64. - 1.,
                    2. * (p.0 - center.0) / size.0,
                    2. * (p.1 - center.1) / size.1,
                    size.0.ln_1p() * 0.5 - 1.4,
                    size.1.ln_1p() * 0.5 - 1.4,
                    u.0,
                    u.1,
                    v.0,
                    v.1,
                    u.dot(v),
                    u.dot(v.turn()),
                ]);
                for dy in PATCH {
                    for dx in PATCH {
                        out.view.push(sample(im, p + Pt(dx, dy)))
                    }
                }
                let s = self.segment(i);
                for t in [0.13, 0.5, 0.87] {
                    let (q, d) = s.at(t);
                    let tangent = d.unit(0.005);
                    z.extend(tangent.pair());
                    let normal = tangent.turn() * self.sign;
                    for h in OFF {
                        out.view.push(sample(im, q + normal * h))
                    }
                }
                z.extend([self.sign, density, wh.0, wh.1, hv.0, hv.1, count]);
                out.global.push([
                    wh * 1.45,
                    hv * 1.45,
                    Pt(1.2, 0.),
                    Pt(0., 1.2),
                    Pt(2.3 * t.0, 0.),
                    Pt(0., 2.3 * t.1),
                ]);
            }
            first = end;
        }
        out.geo.iter_mut().for_each(|x| *x = half(*x));
        out
    }
}

impl Net {
    fn normalize(&self, key: &str, x: &[f32]) -> Vec<f32> {
        let a = &self.vecs[&format!("{key}.weight")];
        let b = &self.vecs[&format!("{key}.bias")];
        let mut out = vec![0.; x.len()];
        for (j, row) in x.chunks_exact(a.len()).enumerate() {
            let dst = &mut out[j * a.len()..(j + 1) * a.len()];
            layer_norm(row, dst);
            for k in 0..a.len() {
                dst[k] = dst[k] * a[k] + b[k];
            }
        }
        out
    }
    fn actions(&self, g: &Glyph, obs: &Observed) -> Vec<f32> {
        let n = g.x.len();
        let mut h = self.linear("shape", &obs.geo);
        let detail = self.linear("paper.2", &act(self.linear("paper.0", &obs.view)));
        sum(&mut h, &detail);
        let d = h.len() / n;
        let mut z = Vec::new();
        for l in 0..3 {
            let key = format!("blocks.{l}");
            let a = self.normalize(&format!("{key}.norm"), &h);
            let b = self.linear(&format!("{key}.out"), &a);
            let w = b.len() / n;
            z.clear();
            let mut mean = vec![0.; d];
            for i in 0..n {
                let row = &a[i * d..(i + 1) * d];
                sum(&mut mean, row);
                z.extend_from_slice(row);
                for j in g.links[i] {
                    z.extend_from_slice(&b[j * w..(j + 1) * w])
                }
            }
            mean.iter_mut().for_each(|v| *v /= n as f32);
            let global = self.linear(&format!("{key}.global_proj"), &mean);
            let mut combined = self.linear(&format!("{key}.inp"), &z);
            for row in combined.chunks_exact_mut(d) {
                sum(row, &global)
            }
            sum(
                &mut h,
                &self.linear(&format!("{key}.mix.1"), &act(combined)),
            );
        }
        let r = self.linear("changes.1", &self.normalize("changes.0", &h));
        let mut out = Vec::with_capacity(2 * K * n);
        let scale = 1.1 / 24f32.sqrt();
        for i in 0..n {
            for j in 0..2 {
                for t in obs.global[i] {
                    out.push(t.pair()[j])
                }
                for k in 0..24 {
                    out.push(r[48 * i + 2 * k + j].tanh() * scale)
                }
            }
        }
        out
    }
}

// The cyclic second-difference matrix has bandwidth two, except at the
// seam. Keep its last two columns dense and eliminate the rest in order.
struct System {
    n: usize,
    a: Vec<[f64; 5]>,
    rhs: Vec<[f64; K]>,
}
impl System {
    fn entry(&mut self, i: usize, j: usize) -> &mut f64 {
        assert!(i <= j);
        let at = if j <= i + 2 {
            j - i
        } else {
            assert!(j + 2 >= self.n);
            5 + j - self.n
        };
        &mut self.a[i][at]
    }
    fn add(&mut self, terms: &[(usize, f64)], strength: f64) {
        for &(i, u) in terms {
            for &(j, v) in terms {
                if i <= j {
                    *self.entry(i, j) += strength * u * v;
                }
            }
        }
    }
    fn next(&self, i: usize) -> impl Iterator<Item = usize> + use<> {
        (i + 1..(i + 3).min(self.n)).chain((i + 3).max(self.n.saturating_sub(2))..self.n)
    }
    fn solve(&mut self) {
        for i in 0..self.n {
            let a = self.a[i][0];
            for j in self.next(i) {
                let t = *self.entry(i, j) / a;
                if t == 0. {
                    continue;
                }
                for k in self.next(i) {
                    if k >= j {
                        let val = t * *self.entry(i, k);
                        *self.entry(j, k) -= val;
                    }
                }
                for k in 0..K {
                    self.rhs[j][k] -= t * self.rhs[i][k]
                }
            }
        }
        for i in (0..self.n).rev() {
            for j in self.next(i) {
                let t = *self.entry(i, j);
                for k in 0..K {
                    self.rhs[i][k] -= t * self.rhs[j][k]
                }
            }
            for k in 0..K {
                self.rhs[i][k] /= self.a[i][0]
            }
        }
    }
}
fn smooth(g: &Glyph, motion: &[f32]) -> Vec<f32> {
    let mut result = vec![0.; motion.len()];
    let mut first = 0;
    for &end in &g.end {
        let n = end - first;
        let xy = &g.x[first..end];
        for axis in 0..2 {
            let mut sys = System {
                n,
                a: vec![[0.; 5]; n],
                rhs: vec![[0.; K]; n],
            };
            let slot = |i: usize| (2 * (i + first) + axis) * K;
            for i in 0..n {
                sys.a[i][0] += 1.;
                for k in 0..K {
                    sys.rhs[i][k] = motion[slot(i) + k] as f64;
                }
                let l = (i + n - 1) % n;
                let r = (i + 1) % n;
                let diff = |i: usize, j: usize| {
                    let dx = xy[i].0 as f64 - xy[j].0 as f64;
                    let dy = xy[i].1 as f64 - xy[j].1 as f64;
                    (dx, dy, (dx * dx + dy * dy).sqrt())
                };
                let (a, b, d) = diff(i, l);
                let (u, v, e) = diff(r, i);
                let cosine = (a * u + b * v) / (d.max(0.005) * e.max(0.005));
                let w = if g.on[i + first] && cosine > 0.998 && d > 0.2 && e > 0.2 {
                    28.
                } else if cosine > 0.82 {
                    0.42
                } else {
                    0.
                };
                let inv = 1. / (d + e).max(0.01);
                sys.add(&[(i, (d + e) * inv), (l, -e * inv), (r, -d * inv)], w);
                let tie = if xy[i].pair()[axis] == xy[r].pair()[axis] {
                    1.0e5
                } else {
                    0.
                };
                sys.add(&[(i, -1.), (r, 1.)], 0.09 / (1. + e * e / 25.) + tie);
            }
            sys.solve();
            for i in 0..n {
                for k in 0..K {
                    result[slot(i) + k] = (sys.rhs[i][k] * 4096.).round_ties_even() as f32;
                }
            }
        }
        first = end;
    }
    result
}

#[derive(Default)]
struct Pen {
    net: Net,
    exchange: Vec<f32>,
}
thread_local! {static PEN:RefCell<Pen>=RefCell::new(Pen::default());}
#[unsafe(no_mangle)]
pub extern "C" fn buffer(n: usize) -> *mut f32 {
    PEN.with_borrow_mut(|p| {
        assert!(n <= 1_048_576);
        p.exchange.resize(n, 0.);
        p.exchange.as_mut_ptr()
    })
}
#[unsafe(no_mangle)]
pub extern "C" fn learn(prefix: usize, rows: usize, cols: usize) {
    PEN.with_borrow_mut(|p| {
        assert!(prefix > 0 && prefix <= 96 && prefix < p.exchange.len());
        let name = p.exchange[..prefix]
            .iter()
            .map(|v| *v as u8 as char)
            .collect::<String>();
        let data = &p.exchange[prefix..];
        if rows > 0 {
            p.net.mats.insert(name, Weight::new(rows, cols, data));
        } else {
            p.net.vecs.insert(name, data.to_vec());
        }
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn infer(n: usize, stage: usize) -> *const f32 {
    PEN.with_borrow_mut(|p| {
        if !(1..=4096).contains(&n) || ![3 * n, 3 * n + W * W].contains(&p.exchange.len()) {
            return std::ptr::null();
        }
        let Some(g) = Glyph::new(&p.exchange[..3 * n]) else {
            return std::ptr::null();
        };
        let ink = if p.exchange.len() > 3 * n {
            p.exchange[3 * n..].to_vec()
        } else {
            g.ink()
        };
        let observed = g.features(&ink);
        p.exchange = match stage {
            1 => ink,
            2 => observed.geo,
            3 => observed.view,
            4 => p.net.actions(&g, &observed),
            _ => smooth(&g, &p.net.actions(&g, &observed)),
        };
        p.exchange.as_ptr()
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn shape() {
        let row = [
            100., 100., 1., 900., 100., 1., 900., 900., 1., 100., 900., 3.,
        ];
        let g = Glyph::new(&row).unwrap();
        assert_eq!(g.sign, 1.);
        let ink = g.ink();
        let m: f32 = ink.iter().sum::<f32>() / 255.;
        assert!((m - 102.4 * 102.4).abs() < 6.);
        let f = g.features(&ink);
        assert_eq!(f.geo.len(), 4 * DIM);
        assert_eq!(f.view.len(), 4 * VIEW);
        let t = smooth(&g, &[1.; 4 * K * 2]);
        assert!(t.iter().all(|&x| x == 4096.));
    }
    #[test]
    fn invalid() {
        assert!(Glyph::new(&[]).is_none());
        assert!(Glyph::new(&[1., 0., 0., 0., 0., 3.]).is_none());
        assert!(Glyph::new(&[0., 0., 1., 20., 5., 2.]).is_none());
        assert!(Glyph::new(&[0., 0., 1., 20., 5., 1.]).is_none());
    }
}
