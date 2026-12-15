//! Forward pass of tip_net. A shelf holds the *user's* demonstrations,
//! encoded once per choice of hand. There is no character identifier.
use std::{cell::RefCell, collections::BTreeMap};
include!("linear.rs");
const K: usize = 40;
const N: usize = 160;
const R: usize = 16 + K;
const ATT: usize = 136; // output padded by four zero channels for SIMD
const IN: usize = 16 + 448 + K;

#[derive(Default)]
struct Shelf {
    codes: Vec<f32>,
    master: Vec<f32>,
}

fn append_rows(m: usize, columns: &[&[f32]]) -> Vec<f32> {
    let mut dst = Vec::with_capacity(columns.iter().map(|x| x.len()).sum());
    for i in 0..m {
        for a in columns {
            let n = a.len() / m;
            assert_eq!(n * m, a.len());
            dst.extend_from_slice(&a[i * n..(i + 1) * n]);
        }
    }
    dst
}
impl Net {
    fn norm(&self, key: &str, x: &[f32]) -> Vec<f32> {
        let w = &self.vecs[&format!("{key}.weight")];
        let b = &self.vecs[&format!("{key}.bias")];
        let width = w.len();
        assert!(width > 0 && x.len() % width == 0 && b.len() == width);
        let mut dst = vec![0.; x.len()];
        for (a, y) in x.chunks_exact(width).zip(dst.chunks_exact_mut(width)) {
            layer_norm(a, y);
            for i in 0..width {
                y[i] = y[i] * w[i] + b[i]
            }
        }
        dst
    }
    fn pair(&self, key: &str, x: &[f32], offset: usize) -> Vec<f32> {
        let v = act(self.linear(&format!("{key}.{offset}"), x));
        self.linear(&format!("{key}.{}", offset + 2), &v)
    }
    fn blocks(&self, key: &str, x: &mut [f32]) {
        self.layers(key, x, 3);
    }
    fn layers(&self, key: &str, x: &mut [f32], count: usize) {
        for j in 0..count {
            let k = format!("{key}.{j}.f");
            let delta = self.pair(&k, &self.norm(&format!("{k}.0"), x), 1);
            sum(x, &delta);
        }
    }
    fn evaluate(&self, s: &Shelf, x: &[f32]) -> (Vec<f32>, Vec<f32>) {
        let m = x.len() / IN;
        let mut q = Vec::with_capacity(m * 16);
        let mut im = Vec::with_capacity(m * 448);
        for obs in x.chunks_exact(IN) {
            q.extend_from_slice(&obs[..16]);
            im.extend_from_slice(&obs[16..464]);
        }
        let mut h = self.pair("form", &q, 0);
        sum(&mut h, &self.pair("photo", &im, 0));
        let search = self.pair("query", &h, 0);
        let k = s.codes.len() / ATT;
        assert!(k > 0);
        let mut mean = [0.; 64];
        for c in s.codes.chunks_exact(ATT) {
            sum(&mut mean, &c[64..128])
        }
        for v in &mut mean {
            *v /= k as f32
        }
        let mut refs = vec![0.; m * (128 + 2 * K)];
        let mut skip = vec![0.; m * K];
        let mut logit = vec![0.; k];
        for i in 0..m {
            let y = &mut refs[i * (128 + 2 * K)..(i + 1) * (128 + 2 * K)];
            y[64..128].copy_from_slice(&mean);
            let kind = (0..4).find(|j| q[i * 16 + *j] > 0.5).unwrap();
            let known = s.master.chunks_exact(R).any(|r| r[kind] > 0.5);
            for head in 0..4 {
                let u = 64 * i + 16 * head;
                for (j, c) in s.codes.chunks_exact(ATT).enumerate() {
                    let hit = s.master[j * R + kind];
                    let val = (0..16)
                        .map(|b| c[16 * head + b] * search[u + b])
                        .sum::<f32>();
                    logit[j] = if known && head == 0 && hit < 0.5 {
                        -1e4
                    } else {
                        val * 0.25 + c[128 + head] + 1.75 * hit
                    };
                }
                let high = logit.iter().copied().fold(f32::NEG_INFINITY, f32::max);
                for z in &mut logit {
                    *z = (*z - high).exp()
                }
                let den = logit.iter().sum::<f32>();
                for (j, c) in s.codes.chunks_exact(ATT).enumerate() {
                    let weight = logit[j] / den;
                    for b in 0..16 {
                        y[head * 16 + b] += weight * c[64 + head * 16 + b]
                    }
                    if head < 2 {
                        for b in 0..K {
                            y[128 + head * K + b] += weight * s.master[j * R + 16 + b]
                        }
                    }
                }
            }
            skip[i * K..(i + 1) * K].copy_from_slice(&y[128..128 + K]);
        }
        let delta = self.pair("paint", &append_rows(m, &[&h, &refs]), 0);
        sum(&mut h, &delta);
        self.blocks("layers", &mut h);
        let hidden = self.norm("layers.3", &h);
        let mut center = self.pair("pred", &hidden, 0);
        sum(&mut center, &skip);
        (hidden, center)
    }
    fn field(&self, h: &[f32], v: &[f32], t: f32) -> Vec<f32> {
        let mut clock = [0.; 9];
        for (i, freq) in [1., 2., 4., 8.].into_iter().enumerate() {
            let (s, c) = (t * std::f32::consts::PI * freq).sin_cos();
            clock[i] = c;
            clock[i + 4] = s;
        }
        clock[8] = t;
        let m = h.len() / N;
        let mut z = self.linear("start", &append_rows(m, &[h, v, &clock.repeat(m)]));
        self.blocks("fields", &mut z);
        self.linear("end.1", &self.norm("end.0", &z))
    }
    fn draw(&self, s: &Shelf, x: &[f32], steps: usize) -> Vec<f32> {
        let (h, mut center) = self.evaluate(s, x);
        if steps > 0 {
            let mut v: Vec<f32> = x
                .chunks_exact(IN)
                .flat_map(|q| &q[464..])
                .map(|f| f * 0.45)
                .collect();
            let dt = 1. / steps as f32;
            for j in 0..steps {
                let a = self.field(&h, &v, j as f32 * dt);
                let mid: Vec<_> = v.iter().zip(&a).map(|(x, y)| x + 0.5 * dt * y).collect();
                let b = self.field(&h, &mid, (j as f32 + 0.5) * dt);
                for (x, y) in v.iter_mut().zip(b) {
                    *x += dt * y
                }
            }
            sum(&mut center, &v);
        }
        center
    }
}

#[derive(Default)]
struct Pen {
    net: Net,
    exchange: Vec<f32>,
    shelf: Shelf,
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
pub extern "C" fn register(prefix: usize, rows: usize, cols: usize) {
    PEN.with_borrow_mut(|p| {
        assert!(prefix > 0 && prefix <= 96 && prefix < p.exchange.len());
        let key = p.exchange[..prefix]
            .iter()
            .map(|&x| x as u8 as char)
            .collect::<String>();
        let data = &p.exchange[prefix..];
        if rows > 0 {
            p.net.mats.insert(key, Weight::new(rows, cols, data));
        } else {
            p.net.vecs.insert(key, data.to_vec());
        }
    });
}
#[unsafe(no_mangle)]
pub extern "C" fn supply() {
    PEN.with_borrow_mut(|p| {
        assert!(p.exchange.len() % R == 0 && p.exchange.len() <= R * 128 && !p.exchange.is_empty());
        p.shelf.codes = p.net.pair("hints", &p.exchange, 0);
        p.shelf.master.clone_from(&p.exchange);
    })
}
#[unsafe(no_mangle)]
pub extern "C" fn draw(steps: usize) -> *const f32 {
    PEN.with_borrow_mut(|p| {
        let n = p.exchange.len();
        assert!(n % IN == 0 && n > 0 && steps <= 16 && n <= IN * 256);
        p.exchange = p.net.draw(&p.shelf, &p.exchange, steps);
        p.exchange.as_ptr()
    })
}

/// A horizontal query uses the unmodified surrounding ink, the transfer
/// pen's code, current rise and a 24-value summary of the demonstration.
/// See tip_serif.Rise(group=False) and tip_serif_path.Shape(opening=True).
#[unsafe(no_mangle)]
pub extern "C" fn turn() -> *const f32 {
    const PEAK: usize = 464 + K;
    const STRIDE: usize = PEAK + 1 + 24;
    PEN.with_borrow_mut(|p| {
        let n = p.exchange.len() / STRIDE;
        assert!(n > 0 && n <= 256 && p.exchange.len() == n * STRIDE);
        let mut shape = Vec::with_capacity(n * 58);
        let mut photo = Vec::with_capacity(n * 448);
        for q in p.exchange.chunks_exact(STRIDE) {
            shape.extend_from_slice(&q[..16]);
            shape.extend_from_slice(&q[PEAK + 3..]);
            shape.extend_from_slice(&[0.; 20]);
            photo.extend_from_slice(&q[16..464]);
        }
        let net = &p.net;
        let mut v = net.pair("rise.shape", &shape, 0);
        sum(&mut v, &net.pair("rise.view", &photo, 0));
        net.layers("rise.mix", &mut v, 2);
        let rel = net.linear("rise.mix.3", &net.norm("rise.mix.2", &v));
        let mut query = Vec::with_capacity(n * 82);
        for (q, r) in p.exchange.chunks_exact(STRIDE).zip(rel.chunks_exact(8)) {
            let h = &q[PEAK + 1..];
            let peak = q[PEAK];
            let want = (h[0] + h[1] * r[0]).clamp(0., 150.);
            let drive = (want - peak).clamp(-40., 40.) / 30.;
            query.extend_from_slice(&q[..16]);
            query.extend_from_slice(&q[464..PEAK]);
            query.extend_from_slice(&[drive, peak / 40. - 1., want / 40. - 1., h[11] - q[7]]);
            query.extend_from_slice(&h[2..]);
        }
        let mut z = net.pair("shape.map", &query, 0);
        net.layers("shape.join", &mut z, 2);
        let shift = net.linear("shape.shift", &net.norm("shape.join.2", &z));
        let mut out = Vec::with_capacity(n * K);
        for (q, w) in query.chunks_exact(82).zip(shift.chunks_exact(2 * K)) {
            for i in 0..K {
                out.push(q[16 + i] + w[i] * q[56] + w[K + i] * q[59].clamp(-2., 2.));
            }
        }
        p.exchange = out;
        p.exchange.as_ptr()
    })
}

/// Input is a description of the cut, current code, current landmark and
/// desired displacement. Output is the new code, still in the shared basis.
#[unsafe(no_mangle)]
pub extern "C" fn redirect() -> *const f32 {
    const STRIDE: usize = 16 + K + 4;
    PEN.with_borrow_mut(|p| {
        let n = p.exchange.len();
        assert!(n > 0 && n % STRIDE == 0 && n <= STRIDE * 256);
        let mut y = p.net.linear("aim.entry", &p.exchange);
        p.net.blocks("aim.body", &mut y);
        let w = p.net.linear("aim.exit", &p.net.norm("aim.body.3", &y));
        let mut values = Vec::with_capacity(n / STRIDE * K);
        for (entry, weights) in p.exchange.chunks_exact(STRIDE).zip(w.chunks_exact(K * 2)) {
            for j in 0..K {
                values.push(
                    entry[16 + j]
                        + entry[STRIDE - 2] * weights[j]
                        + entry[STRIDE - 1] * weights[j + K],
                );
            }
        }
        p.exchange = values;
        p.exchange.as_ptr()
    })
}
mod tip_curves;
const OBS: usize = 1 + 8 + 194 + 97 * 4;
const EDGES: usize = 46;
fn traits(v: &[f32], out: &mut Vec<f32>) {
    let k = v[0] as usize;
    let f = &v[1..9];
    let pos = |i: usize| [v[9 + i * 2], v[10 + i * 2]];
    let len = |i: usize| {
        let a = pos(i);
        let b = pos(i + 1);
        (a[0] - b[0]).hypot(a[1] - b[1])
    };
    let step = ((0..96).map(len).sum::<f32>() / 96.).max(0.1);
    for j in 0_usize..97 {
        let a = pos(j);
        out.extend([a[0] / 150., a[1] / 150., j as f32 / 48. - 1.]);
        for h in 0..4 {
            out.push(if h == k { 1. } else { 0. })
        }
        out.extend([f[2] / 180., f[3] / 60., f[5], f[7], step / 5.]);
        out.extend_from_slice(&v[203 + j * 4..207 + j * 4]);
        for w in [1, 2, 4, 7, 12] {
            let lo = j.saturating_sub(w);
            let hi = (j + w).min(96);
            let b = pos(lo);
            let c = pos(hi);
            let l = step * (j - lo).max(1) as f32;
            let r = step * (hi - j).max(1) as f32;
            let u = [(a[0] - b[0]) / l, (a[1] - b[1]) / l];
            let t = [(c[0] - a[0]) / r, (c[1] - a[1]) / r];
            out.extend([
                u[0],
                u[1],
                t[0],
                t[1],
                u[0] * t[1] - u[1] * t[0],
                u[0] * t[0] + u[1] * t[1],
            ]);
        }
    }
}
#[unsafe(no_mangle)]
pub extern "C" fn polish(limit: f32, raw: usize) -> *const f32 {
    PEN.with_borrow_mut(|p| {
        let n = p.exchange.len() / OBS;
        assert!(n >= 1 && n <= 256 && n * OBS == p.exchange.len());
        let mut keys = Vec::with_capacity(EDGES * 97 * n);
        for v in p.exchange.chunks_exact(OBS) {
            traits(v, &mut keys)
        }
        assert_eq!(keys.len(), 97 * EDGES * n);
        let hidden = act(p.net.pair("finish.layers", &keys, 0));
        let pred = p.net.pair("finish.layers", &hidden, 4);
        if raw > 0 {
            p.exchange = pred;
        } else {
            let mut stream = Vec::new();
            for (v, head) in p.exchange.chunks_exact(OBS).zip(pred.chunks_exact(16 * 97)) {
                let path = tip_curves::program(&v[9..203], head, &v[1..9], limit as f64);
                stream.push(path.len() as f32);
                stream.extend_from_slice(&path);
            }
            p.exchange = stream;
        }
        p.exchange.as_ptr()
    })
}
#[unsafe(no_mangle)]
pub extern "C" fn count() -> usize {
    PEN.with_borrow(|p| p.exchange.len())
}
