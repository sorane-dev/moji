//! Forward pass of scripts/type_lab/train.py, shared by native and wasm32.
//! All weights are checked on loading. No Python, device runtime or network
//! is required to run the designer.
use crate::features::{GLOBAL, Structure, TOKEN};
use safetensors::{Dtype, SafeTensors};

fn tensor(file: &SafeTensors<'_>, name: &str, shape: &[usize]) -> Result<Vec<f32>, String> {
    let t = file.tensor(name).map_err(|e| e.to_string())?;
    if t.dtype() != Dtype::F32 || t.shape() != shape {
        return Err(format!("invalid tensor {name}, expected F32{shape:?}"));
    }
    let data: Vec<_> = t
        .data()
        .as_chunks::<4>()
        .0
        .iter()
        .map(|b| f32::from_le_bytes(*b))
        .collect();
    if data.iter().any(|v| !v.is_finite()) {
        return Err(format!("non-finite tensor {name}"));
    }
    Ok(data)
}

fn dot(a: &[f32], b: &[f32]) -> f32 {
    debug_assert_eq!(a.len(), b.len());
    // Independent sums expose SIMD in both native and wasm builds.
    let mut sums = [0.; 4];
    for (x, y) in a.as_chunks::<4>().0.iter().zip(b.as_chunks::<4>().0) {
        for k in 0..4 {
            sums[k] += x[k] * y[k];
        }
    }
    let tail = a.len() / 4 * 4;
    sums.iter().sum::<f32>()
        + a[tail..]
            .iter()
            .zip(&b[tail..])
            .map(|(x, y)| x * y)
            .sum::<f32>()
}

pub(crate) fn silu(x: f32) -> f32 {
    x / (1. + (-x).exp())
}

pub(crate) struct Linear<const I: usize, const O: usize> {
    weight: Vec<f32>,
    bias: Vec<f32>,
}

impl<const I: usize, const O: usize> Linear<I, O> {
    pub(crate) fn load(f: &SafeTensors<'_>, name: &str) -> Result<Self, String> {
        Ok(Self {
            weight: tensor(f, &format!("{name}.weight"), &[O, I])?,
            bias: tensor(f, &format!("{name}.bias"), &[O])?,
        })
    }
    pub(crate) fn apply(&self, x: &[f32]) -> [f32; O] {
        debug_assert_eq!(x.len(), I);
        std::array::from_fn(|i| self.bias[i] + dot(&self.weight[i * I..(i + 1) * I], x))
    }
}

type Hidden = [f32; 64];

struct Norm {
    weight: Vec<f32>,
    bias: Vec<f32>,
}

impl Norm {
    fn load(f: &SafeTensors<'_>, name: &str) -> Result<Self, String> {
        Ok(Self {
            weight: tensor(f, &format!("{name}.weight"), &[64])?,
            bias: tensor(f, &format!("{name}.bias"), &[64])?,
        })
    }

    fn apply(&self, x: &Hidden) -> Hidden {
        let mean = x.iter().sum::<f32>() / 64.;
        let var = x.iter().map(|v| (v - mean).powi(2)).sum::<f32>() / 64.;
        let inv = (var + 1e-5).sqrt().recip();
        std::array::from_fn(|k| self.bias[k] + (x[k] - mean) * inv * self.weight[k])
    }
}

struct Block {
    norm: Norm,
    qkv: Linear<64, 192>,
    relation: Vec<f32>,
    project: Linear<64, 64>,
    post: Norm,
    expand: Linear<64, 128>,
    contract: Linear<128, 64>,
}

impl Block {
    fn load(f: &SafeTensors<'_>, idx: usize) -> Result<Self, String> {
        let name = |key: &str| format!("blocks.{idx}.{key}");
        Ok(Self {
            norm: Norm::load(f, &name("norm"))?,
            qkv: Linear::load(f, &name("qkv"))?,
            relation: tensor(f, &name("relation.weight"), &[16, 4])?,
            project: Linear::load(f, &name("project"))?,
            post: Norm::load(f, &name("post"))?,
            expand: Linear::load(f, &name("ff.0"))?,
            contract: Linear::load(f, &name("ff.2"))?,
        })
    }

    fn apply(&self, x: &mut [Hidden], rel: &[u8]) {
        let n = x.len();
        let qkv: Vec<_> = x
            .iter()
            .map(|h| self.qkv.apply(&self.norm.apply(h)))
            .collect();
        let mut weights = vec![0.; n];
        for (i, h) in x.iter_mut().enumerate() {
            let mut attended = [0.; 64];
            for head in 0..4 {
                let a = head * 16;
                let q = &qkv[i][a..a + 16];
                let mut max = f32::NEG_INFINITY;
                for (j, w) in weights.iter_mut().enumerate() {
                    let bias = self.relation[rel[i * n + j] as usize * 4 + head];
                    *w = 0.25 * dot(q, &qkv[j][64 + a..80 + a]) + bias;
                    max = max.max(*w);
                }
                let mut sum = 0.;
                for w in &mut weights {
                    *w = (*w - max).exp();
                    sum += *w;
                }
                for (row, &w) in qkv.iter().zip(&weights) {
                    let alpha = w / sum;
                    for k in a..a + 16 {
                        attended[k] += alpha * row[128 + k];
                    }
                }
            }
            for (v, delta) in h.iter_mut().zip(self.project.apply(&attended)) {
                *v += delta;
            }
            let wide = self.expand.apply(&self.post.apply(h)).map(silu);
            for (v, delta) in h.iter_mut().zip(self.contract.apply(&wide)) {
                *v += delta;
            }
        }
    }
}

pub struct Designer {
    link1: Linear<96, 96>,
    link2: Linear<96, 64>,
    link3: Linear<64, 1>,
    stroke: Linear<TOKEN, 64>,
    style: Linear<GLOBAL, 64>,
    blocks: [Block; 2],
    local1: Linear<64, 64>,
    local2: Linear<64, 5>,
    pool1: Linear<105, 96>,
    pool2: Linear<96, 64>,
    mean: Linear<64, 9>,
    field1: Linear<74, 128>,
    field2: Linear<128, 128>,
    field3: Linear<128, 9>,
}

pub struct Prediction {
    pub(crate) embeddings: Vec<Hidden>,
    pub mean: [f32; 9],
    pub flow: [f32; 9],
    pub local: Vec<[f32; 5]>,
}

impl Designer {
    pub fn load(bytes: &[u8]) -> Result<Self, String> {
        let f = SafeTensors::deserialize(bytes).map_err(|e| e.to_string())?;
        Ok(Self {
            link1: Linear::load(&f, "link.0")?,
            link2: Linear::load(&f, "link.2")?,
            link3: Linear::load(&f, "link.4")?,
            stroke: Linear::load(&f, "stroke")?,
            style: Linear::load(&f, "style")?,
            blocks: [Block::load(&f, 0)?, Block::load(&f, 1)?],
            local1: Linear::load(&f, "local.0")?,
            local2: Linear::load(&f, "local.2")?,
            pool1: Linear::load(&f, "pool.0")?,
            pool2: Linear::load(&f, "pool.2")?,
            mean: Linear::load(&f, "mean")?,
            field1: Linear::load(&f, "field.0")?,
            field2: Linear::load(&f, "field.2")?,
            field3: Linear::load(&f, "field.4")?,
        })
    }

    pub fn connected(
        &self,
        g: &moji_kage_format::ExpandResult,
        structure: &Structure,
        profile: crate::profile::Profile,
    ) -> Vec<f32> {
        let n = g.strokes.len();
        let mut probs = vec![0.5; n * n];
        let style = crate::contact::style(profile);
        for mut pair in crate::contact::links(g, structure).1 {
            pair.features.extend(style);
            let h = self.link1.apply(&pair.features).map(silu);
            let z = self.link3.apply(&self.link2.apply(&h).map(silu))[0];
            let p = (1. + (-z).exp()).recip();
            probs[pair.i * n + pair.j] = p;
            probs[pair.j * n + pair.i] = p;
        }
        probs
    }

    pub fn predict(&self, g: &Structure, cond: &[f32; GLOBAL], seed: u32) -> Prediction {
        let style = self.style.apply(cond);
        let mut x: Vec<Hidden> = g
            .tokens
            .iter()
            .map(|t| {
                let mut h = self.stroke.apply(t);
                for k in 0..64 {
                    h[k] += style[k];
                }
                h
            })
            .collect();
        for block in &self.blocks {
            block.apply(&mut x, &g.relations);
        }
        let local = x
            .iter()
            .map(|h| self.local2.apply(&self.local1.apply(h).map(silu)))
            .collect();
        let mut pool = [0.; 105];
        for h in &x {
            for k in 0..64 {
                pool[k] += h[k];
            }
        }
        for v in &mut pool[..64] {
            *v /= x.len() as f32;
        }
        pool[64..].copy_from_slice(cond);
        let c = self
            .pool2
            .apply(&self.pool1.apply(&pool).map(silu))
            .map(silu);
        let mean = self.mean.apply(&c);
        let velocity = |z: &[f32; 9], time: f32| {
            let mut inputs = [0.; 74];
            inputs[..64].copy_from_slice(&c);
            for k in 0..9 {
                inputs[k + 64] = z[k] - time * mean[k];
            }
            inputs[73] = time;
            let h = self.field1.apply(&inputs).map(silu);
            let v = self.field3.apply(&self.field2.apply(&h).map(silu));
            std::array::from_fn::<_, 9, _>(|k| v[k] + mean[k])
        };
        let mut z = initial_noise(seed);
        for step in 0..8 {
            let t = step as f32 * 0.125;
            let v = velocity(&z, t);
            let mid = std::array::from_fn(|k| z[k] + 0.0625 * v[k]);
            let v = velocity(&mid, t + 0.0625);
            for k in 0..9 {
                z[k] += 0.125 * v[k];
            }
        }
        Prediction {
            embeddings: x,
            mean,
            flow: z,
            local,
        }
    }
}

/// Hold the starting draw fixed across the whole proof for coherent alternatives.
fn initial_noise(seed: u32) -> [f32; 9] {
    if seed == 0 {
        return [0.; 9];
    }
    let mut state = u64::from(seed);
    let mut uniform = || {
        state = state.wrapping_add(0x9e3779b97f4a7c15);
        let mut n = state;
        n = (n ^ (n >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
        n = (n ^ (n >> 27)).wrapping_mul(0x94d049bb133111eb);
        (((n ^ (n >> 31)) >> 40) as f32 + 0.5) / 16777216.
    };
    std::array::from_fn(|_| {
        let r = (-2. * uniform().ln()).sqrt();
        0.55 * r * (std::f32::consts::TAU * uniform()).cos()
    })
}
