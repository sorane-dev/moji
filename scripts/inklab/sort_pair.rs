//! Portable vector composition. This model consumes two programs of CFF
//! contours and returns one displacement per existing point.
use std::{cell::RefCell, collections::BTreeMap};
mod rays;
use rays::Pt;

include!("linear.rs");

const OBS: usize = 34;
const HEADS: usize = 4;

struct Graph {
    local: Vec<[usize; 4]>,
    features: Vec<f32>,
    bias: Vec<f32>,
    view: Vec<f32>,
}

fn direction(a: Pt, b: Pt) -> [f32; 6] {
    let v = b - a;
    let d = (v.x * v.x + v.y * v.y).sqrt();
    [
        v.x / d.max(0.025),
        v.y / d.max(0.025),
        d.ln_1p() / 2. - 1.,
        u8::from(d < 1.) as f32,
        u8::from(v.x == 0.) as f32,
        u8::from(v.y == 0.) as f32,
    ]
}

impl Graph {
    fn new(x: &[Pt], flags: &[u8], split: usize, count: [f32; 2], turn: bool, style: bool) -> Self {
        let n = x.len();
        assert!(n <= 1024 && n > 0 && split > 0 && split < n);
        let mut view = vec![0.; n * rays::FEATURES];
        assert!(rays::measure(x, flags, split, &mut view));
        for v in &mut view {
            *v = (*v * 255.).round_ties_even() * (1. / 255.) - 0.25
        }
        let mut features = vec![0.; n * OBS];
        let mut local = vec![[0; 4]; n];
        let mut left = vec![0; n];
        let mut right = vec![0; n];
        let mut start = vec![0; n];
        let mut curve = vec![0; n];
        let mut begin = 0;
        for i in 0..n {
            if flags[i] & 2 == 0 {
                continue;
            }
            let mut current = begin;
            for j in begin..=i {
                left[j] = if j == begin { i } else { j - 1 };
                right[j] = if j == i { begin } else { j + 1 };
                if flags[j] & 1 != 0 {
                    current = j
                }
                start[j] = current;
                curve[j] = begin;
            }
            begin = i + 1;
        }
        let bit = |z: bool| if z { 1. } else { -1. };
        let anchor = |j: usize| (flags[j] & 1) as f32;
        for (side, (first, last)) in [(0, split), (split, n)].into_iter().enumerate() {
            let mut low = x[first];
            let mut high = low;
            for q in &x[first..last] {
                low.x = low.x.min(q.x);
                low.y = low.y.min(q.y);
                high.x = high.x.max(q.x);
                high.y = high.y.max(q.y);
            }
            let span = high - low;
            let middle = (high + low) * 0.5;
            for i in first..last {
                let v = x[i];
                let a = start[i];
                let line = anchor(right[a]) > 0.;
                let b = if line {
                    right[a]
                } else {
                    right[right[right[a]]]
                };
                let r = direction(x[a], x[b]);
                let z = &mut features[OBS * i..OBS * (i + 1)];
                local[i] = [left[i], right[i], start[left[a]], b];
                z[..22].copy_from_slice(&[
                    v.x / 64. - 1.,
                    v.y / 64. - 1.,
                    (v.x - middle.x) / span.x.max(3.) * 2.,
                    (v.y - middle.y) / span.y.max(3.) * 2.,
                    span.x / 64. - 1.,
                    span.y / 64. - 1.,
                    count[side].ln_1p() * 0.32 - 1.,
                    count[1 - side].ln_1p() * 0.32 - 1.,
                    bit(side == 1),
                    bit(turn),
                    bit(style),
                    bit(count[side] > 1.),
                    anchor(i),
                    u8::from(line) as f32,
                    (i - a) as f32,
                    r[0],
                    r[1],
                    r[2],
                    anchor(left[i]),
                    anchor(right[i]),
                    r[4],
                    r[5],
                ]);
                z[22..28].copy_from_slice(&direction(v, x[left[i]]));
                z[28..34].copy_from_slice(&direction(v, x[right[i]]));
            }
        }
        let mut bias = vec![0.; n * n * HEADS];
        for i in 0..n {
            for j in 0..n {
                let a = (x[i].x - x[j].x).abs();
                let b = (x[i].y - x[j].y).abs();
                let d = a + b;
                let inner = u8::from((i < split) == (j < split)) as f32;
                let same = u8::from(curve[i] == curve[j]) as f32;
                let at = i * n + j;
                bias[at] = 1.2 * same - d / 10.;
                bias[n * n + at] = 0.7 * inner - a.min(b) / 2.7 - d / 39.;
                bias[2 * n * n + at] = -1.42 * inner - d / 16.;
                bias[3 * n * n + at] = 0.36 * inner - d / 97.;
            }
        }
        Self {
            local,
            features,
            bias,
            view,
        }
    }
}

impl Net {
    fn normalize(&self, key: &str, x: &[f32]) -> Vec<f32> {
        let a = &self.vecs[&format!("{key}.weight")];
        let b = &self.vecs[&format!("{key}.bias")];
        let mut out = vec![0.; x.len()];
        for (row, dst) in x.chunks_exact(a.len()).zip(out.chunks_exact_mut(a.len())) {
            layer_norm(row, dst);
            for j in 0..a.len() {
                dst[j] = dst[j] * a[j] + b[j]
            }
        }
        out
    }
    fn mlp(&self, key: &str, at: usize, x: &[f32]) -> Vec<f32> {
        self.linear(
            &format!("{key}.{}", at + 2),
            &act(self.linear(&format!("{key}.{at}"), x)),
        )
    }
    fn movement(&self, g: &Graph, layers: usize) -> Vec<f32> {
        let mut x = self.mlp("geometry", 0, &g.features);
        sum(&mut x, &self.mlp("stem", 0, &g.view));
        let n = g.local.len();
        let d = x.len() / n;
        let h = d / HEADS;
        for block in 0..layers {
            let name = format!("connect.{block}");
            let y = self.normalize(&format!("{name}.start"), &x);
            let q = self.linear(&format!("{name}.qkv"), &y);
            let narrow = self.linear(&format!("{name}.inward"), &y);
            let mut z = vec![0.; n * d * 2];
            let mut scores = vec![0.; n];
            let scale = 2. / (d as f32).sqrt();
            for i in 0..n {
                let out = &mut z[2 * i * d..2 * (i + 1) * d];
                for head in 0..HEADS {
                    let begin = head * h;
                    let src = &q[3 * d * i + begin..3 * d * i + begin + h];
                    let mut mx = f32::NEG_INFINITY;
                    for j in 0..n {
                        let k = (3 * j + 1) * d + begin;
                        let mut s = 0.;
                        for l in 0..h {
                            s += src[l] * q[k + l]
                        }
                        scores[j] = s * scale + g.bias[(head * n + i) * n + j];
                        mx = mx.max(scores[j]);
                    }
                    let mut total = 0.;
                    for u in &mut scores {
                        *u = (*u - mx).exp();
                        total += *u
                    }
                    for j in 0..n {
                        let value = scores[j] / total;
                        let at = (3 * j + 2) * d + begin;
                        for l in 0..h {
                            out[d + begin + l] += value * q[at + l]
                        }
                    }
                    let near = g.local[i][head] * h;
                    out[begin..begin + h].copy_from_slice(&narrow[near..near + h]);
                }
            }
            sum(&mut x, &self.linear(&format!("{name}.combine.0"), &z));
            let y = self.normalize(&format!("{name}.fuse.0"), &x);
            sum(&mut x, &self.mlp(&format!("{name}.fuse"), 1, &y));
        }
        let out = self.mlp("head", 1, &self.normalize("head.0", &x));
        // The 4 output channels are padded to the SIMD panel width.
        let mut delta = Vec::with_capacity(n * 4);
        for p in out.chunks_exact(8) {
            delta.extend([
                4. * p[0],
                4. * p[1],
                p[2].clamp(-1.85, 2.55),
                p[3].clamp(-1.85, 2.55),
            ])
        }
        delta
    }
}

#[derive(Default)]
struct Pen {
    net: Net,
    exchange: Vec<f32>,
}
thread_local! { static PEN:RefCell<Pen>=RefCell::new(Pen::default()); }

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
        let key = p.exchange[..prefix]
            .iter()
            .map(|&x| x as u8 as char)
            .collect::<String>();
        let data = &p.exchange[prefix..];
        if rows != 0 {
            p.net.mats.insert(key, Weight::new(rows, cols, data));
        } else {
            p.net.vecs.insert(key, data.to_vec());
        }
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn infer(
    n: usize,
    split: usize,
    left: usize,
    right: usize,
    vertical: usize,
    serif: usize,
    depth: usize,
    check: usize,
) -> *const f32 {
    PEN.with_borrow_mut(|p| {
        assert!(n <= 1024 && p.exchange.len() == 3 * n);
        let mut x = Vec::with_capacity(n);
        let mut flags = Vec::with_capacity(n);
        for v in p.exchange.chunks_exact(3) {
            x.push(Pt { x: v[0], y: v[1] });
            flags.push(v[2] as u8)
        }
        let g = Graph::new(
            &x,
            &flags,
            split,
            [left as f32, right as f32],
            vertical > 0,
            serif > 0,
        );
        p.exchange = match check {
            1 => g.features,
            2 => g.view,
            3 => g.bias,
            _ => p.net.movement(&g, depth),
        };
        p.exchange.as_ptr()
    })
}
