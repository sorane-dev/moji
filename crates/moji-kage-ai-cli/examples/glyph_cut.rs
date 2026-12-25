//! Infer cuts and stroke counts for decomposing glyph images before retrieval.
//! Inference has no access to a KAGE program, a character code, or a component.
use burn::{
    nn::{
        LayerNorm, LayerNormConfig, Linear, LinearConfig, PaddingConfig2d,
        conv::{Conv2d, Conv2dConfig},
    },
    optim::{AdamWConfig, GradientsParams},
    prelude::*,
    tensor::activation::{gelu, log_softmax},
};
use clap::Parser;
use moji_kage_ai::neural::{
    dataset::shuffle_deterministic, load_module_bpk, resolve_burn_device, save_module_bpk,
};
use serde_json::json;
use std::{
    fs,
    io::{BufWriter, Write},
    path::PathBuf,
    time::Instant,
};

const SIDE: usize = 64;
const AREA: usize = SIDE * SIDE;
const CELLS: usize = SIDE * 2;
const OUTPUTS: usize = 2 + 27;
const ROWS: usize = 16;
#[derive(Parser)]
struct Options {
    #[arg(long)]
    input: PathBuf,
    #[arg(long)]
    out: PathBuf,
    #[arg(long)]
    initial: Option<PathBuf>,
    #[arg(long)]
    labels: Option<PathBuf>,
    #[arg(long, default_value = "wgpu")]
    device: String,
    #[arg(long, default_value_t = 256)]
    batch: usize,
    #[arg(long, default_value_t = 131072)]
    samples: usize,
    #[arg(long, default_value_t = 32)]
    epochs: usize,
    #[arg(long, default_value_t = 0.0011)]
    lr: f64,
    #[arg(long, default_value_t = 411839)]
    seed: u64,
}

#[derive(Module, Debug)]
struct Separator {
    small: Conv2d,
    local: Conv2d,
    broad: Conv2d,
    across: Conv2d,
    combine: Linear,
    norm: LayerNorm,
    output: Linear,
}
impl Separator {
    fn new(d: &Device) -> Self {
        let stage = |i, o| {
            Conv2dConfig::new([i, o], [3, 3])
                .with_stride([1, 2])
                .with_padding(PaddingConfig2d::Explicit(1, 1, 1, 1))
                .init(d)
        };
        Self {
            small: stage(16, 48),
            local: stage(48, 64),
            broad: stage(64, 96),
            across: stage(96, 128),
            combine: LinearConfig::new(48 + 64 + 96 + 128, 256).init(d),
            norm: LayerNormConfig::new(256).init(d),
            output: LinearConfig::new(256, 4 * 2 * OUTPUTS).init(d),
        }
    }
    fn forward(&self, x: Tensor<4>) -> Tensor<2> {
        let n = x.dims()[0];
        let a = gelu(self.small.forward(x));
        let b = gelu(self.local.forward(a.clone()));
        let c = gelu(self.broad.forward(b.clone()));
        let d = gelu(self.across.forward(c.clone()));
        let values = Tensor::cat(vec![a.mean_dim(3), b.mean_dim(3), c.mean_dim(3), d], 1)
            .swap_dims(1, 2)
            .reshape([n * ROWS, 48 + 64 + 96 + 128]);
        let mix = gelu(self.norm.forward(self.combine.forward(values)));
        self.output.forward(mix).reshape([n * CELLS, OUTPUTS])
    }
}
fn inputs(bytes: &[u8], ids: &[usize], d: &Device) -> Tensor<4> {
    let mut values = Vec::with_capacity(AREA * ids.len());
    for &i in ids {
        values.extend(
            bytes[i * AREA..(i + 1) * AREA]
                .iter()
                .map(|&v| v as f32 / 127.5 - 1.0),
        );
    }
    Tensor::<1>::from_floats(values.as_slice(), d)
        .reshape([ids.len(), ROWS, 4, ROWS, 4])
        .permute([0, 2, 4, 1, 3])
        .reshape([ids.len(), 16, ROWS, ROWS])
}
fn validate(labels: &[u8], n: usize) -> bool {
    labels.len() == n * CELLS && labels.iter().all(|&v| v == 0 || (2..=28).contains(&v))
}
fn targets(labels: &[u8], ids: &[usize], d: &Device) -> Tensor<2> {
    let mut values = vec![0.; ids.len() * CELLS * OUTPUTS];
    for (j, &i) in ids.iter().enumerate() {
        for (k, &v) in labels[i * CELLS..(i + 1) * CELLS].iter().enumerate() {
            let p = (j * CELLS + k) * OUTPUTS;
            if v == 0 {
                values[p] = 1.;
            } else {
                values[p + 1] = 12.;
                values[p + v as usize] = 4.;
            }
        }
    }
    Tensor::<1>::from_floats(values.as_slice(), d).reshape([ids.len() * CELLS, OUTPUTS])
}
fn loss(logits: Tensor<2>, truth: Tensor<2>) -> Tensor<1> {
    let n = logits.dims()[0];
    let binary = log_softmax(logits.clone().slice([0..n, 0..2]), 1);
    let counts = log_softmax(logits.slice([0..n, 2..OUTPUTS]), 1);
    (Tensor::cat(vec![binary, counts], 1) * truth)
        .sum_dim(1)
        .mean()
        .neg()
}
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let o = Options::parse();
    if !matches!(o.device.as_str(), "wgpu" | "flex")
        || o.batch == 0
        || o.epochs == 0
        || o.samples == 0
        || !(0. < o.lr && o.lr <= 0.04)
    {
        return Err("invalid run options".into());
    }
    let d = resolve_burn_device(&o.device);
    if o.device == "wgpu" && d == Device::flex() {
        return Err("wgpu unavailable".into());
    }
    d.seed(o.seed);
    let d = if o.labels.is_some() { d.autodiff() } else { d };
    let bytes = fs::read(&o.input)?;
    if bytes.is_empty() || !bytes.len().is_multiple_of(AREA) {
        return Err("invalid input tiles".into());
    }
    let n = bytes.len() / AREA;
    let mut order: Vec<_> = (0..n).collect();
    let mut model = Separator::new(&d);
    if let Some(initial) = &o.initial {
        load_module_bpk(&mut model, initial)?;
    }
    let Some(source) = &o.labels else {
        if o.initial.is_none() {
            return Err("expected a trained model".into());
        }
        let mut out = BufWriter::new(fs::File::create_new(o.out)?);
        for ids in order.chunks(o.batch) {
            let scores = model
                .forward(inputs(&bytes, ids, &d))
                .into_data()
                .try_to_vec::<f32>()?;
            for score in scores {
                if !score.is_finite() {
                    return Err("nonfinite prediction".into());
                }
                out.write_all(&score.to_le_bytes())?;
            }
        }
        out.flush()?;
        return Ok(());
    };
    let answers = fs::read(source)?;
    if !validate(&answers, n) {
        return Err("bad label layout".into());
    }
    fs::create_dir_all(&o.out)?;
    if o.out.join("training.json").exists() {
        return Err("existing run".into());
    }
    let mut opt = AdamWConfig::new().with_weight_decay(0.0005).init();
    let mut history = Vec::new();
    let count = o.samples.min(n);
    for epoch in 1..=o.epochs {
        let start = Instant::now();
        shuffle_deterministic(&mut order, o.seed + epoch as u64);
        let lr = o.lr
            * (0.54 + 0.46 * (std::f64::consts::PI * (epoch - 1) as f64 / o.epochs as f64).cos());
        let mut total = 0.;
        for ids in order[..count].chunks(o.batch) {
            let logits = model.forward(inputs(&bytes, ids, &d));
            let value = loss(logits, targets(&answers, ids, &d));
            let scalar = value.clone().into_scalar::<f32>();
            if !scalar.is_finite() {
                return Err("nonfinite training loss".into());
            }
            total += scalar as f64 * ids.len() as f64;
            let gradients = GradientsParams::from_grads(value.backward(), &model);
            model = opt.step(lr, model, gradients);
        }
        let pending = o.out.join("pending.bpk");
        save_module_bpk(&model.valid(), &pending)?;
        fs::rename(pending, o.out.join(format!("epoch-{epoch:03}.bpk")))?;
        let record = json!({"seed":o.seed,"initial":o.initial,"epoch":epoch,"device":o.device,"images":o.input,"labels":o.labels,
            "lr":lr,"batch":o.batch,"population":n,"samples":count,
            "seconds":start.elapsed().as_secs_f64(),"loss":total/count as f64});
        println!("{record}");
        history.push(record);
        let tmp = o.out.join("training.tmp");
        fs::write(&tmp, serde_json::to_vec_pretty(&history)?)?;
        fs::rename(tmp, o.out.join("training.json"))?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn only_positive_locations_teach_the_count() {
        let d = Device::flex();
        let mut labels = vec![0u8; CELLS];
        labels[0] = 2;
        labels[1] = 28;
        assert!(validate(&labels, 1));
        let y = targets(&labels, &[0], &d);
        let l: f32 = loss(Tensor::zeros([CELLS, OUTPUTS], &d), y).into_scalar();
        let expected = ((CELLS + 22) as f32 * 2f32.ln() + 8. * 27f32.ln()) / CELLS as f32;
        assert!((l - expected).abs() < 1e-5);
        labels[2] = 1;
        assert!(!validate(&labels, 1));
        assert!(!validate(&labels[1..], 1));
    }
    #[test]
    fn all_four_subrows_are_preserved() {
        let d = Device::flex();
        let a = inputs(&[0; AREA * 2], &[1, 0], &d);
        assert_eq!(a.dims(), [2, 16, 16, 16]);
        assert_eq!(Separator::new(&d).forward(a).dims(), [2 * CELLS, OUTPUTS]);
    }
}
