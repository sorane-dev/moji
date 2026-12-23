//! Subpixel on-curve points and the adjacent Bézier handles from a 512px mask.
//! Targets are only read in training mode. Each input is a 20px square with
//! predictions for the central 4×4 pixels, on a quarter-pixel lattice.
use burn::{
    nn::{
        Linear, LinearConfig,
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

const SIDE: usize = 20;
const AREA: usize = SIDE * SIDE;
const CELLS: usize = 16;
const LABEL: usize = 8;
// Presence, 4×4 subpixel location, incident line/curve class,
// two directions and two lengths.
const OUTPUTS: usize = 2 + 16 + 4 + 6;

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
    #[arg(long, default_value_t = 384)]
    batch: usize,
    #[arg(long, default_value_t = 131072)]
    samples: usize,
    #[arg(long, default_value_t = 32)]
    epochs: usize,
    #[arg(long, default_value_t = 0.0014)]
    lr: f64,
    #[arg(long, default_value_t = 620875)]
    seed: u64,
}

#[derive(Module, Debug)]
struct Locator {
    fine: Conv2d,
    nearby: Conv2d,
    middle: Conv2d,
    context: Conv2d,
    combine: Linear,
    output: Linear,
}

impl Locator {
    fn new(d: &Device) -> Self {
        let conv = |i, o| Conv2dConfig::new([i, o], [3, 3]).init(d);
        Self {
            fine: conv(12, 48),
            nearby: conv(48, 48),
            middle: conv(48, 64),
            context: conv(64, 96),
            combine: LinearConfig::new(48 + 48 + 64 + 96, 192).init(d),
            output: LinearConfig::new(192, 4 * OUTPUTS).init(d),
        }
    }
    fn forward(&self, x: Tensor<4>) -> Tensor<2> {
        let n = x.dims()[0];
        let fine = gelu(self.fine.forward(x));
        let local = gelu(self.nearby.forward(fine.clone()));
        let mid = gelu(self.middle.forward(local.clone()));
        let wide = gelu(self.context.forward(mid.clone()));
        let samples = Tensor::cat(
            vec![
                fine.slice([0..n, 0..48, 3..5, 3..5]),
                local.slice([0..n, 0..48, 2..4, 2..4]),
                mid.slice([0..n, 0..64, 1..3, 1..3]),
                wide,
            ],
            1,
        );
        let points = samples.permute([0, 2, 3, 1]).reshape([n * 4, 256]);
        let logits = self.output.forward(gelu(self.combine.forward(points)));
        arrange(logits, n)
    }
}

fn arrange(logits: Tensor<2>, n: usize) -> Tensor<2> {
    logits
        .reshape([n, 2, 2, 2, 2, OUTPUTS])
        .permute([0, 1, 3, 2, 4, 5])
        .reshape([n * CELLS, OUTPUTS])
}

fn inputs(data: &[u8], indices: &[usize], device: &Device) -> Tensor<4> {
    let mut channels = Vec::with_capacity(indices.len() * AREA * 3);
    for &i in indices {
        let tile = &data[i * AREA..(i + 1) * AREA];
        for feature in 0..3 {
            for dy in 0..2 {
                for dx in 0..2 {
                    for y in (dy..SIDE).step_by(2) {
                        for x in (dx..SIDE).step_by(2) {
                            let k = tile[y * SIDE + x];
                            let alpha = k as f32 / 255.;
                            channels.push(match feature {
                                0 => alpha * 2. - 1.,
                                1 => 4. * alpha * (1. - alpha),
                                _ => {
                                    if k == 0 || k == 255 {
                                        0.
                                    } else {
                                        1.
                                    }
                                }
                            });
                        }
                    }
                }
            }
        }
    }
    Tensor::<1>::from_floats(channels.as_slice(), device).reshape([
        indices.len(),
        12,
        SIDE / 2,
        SIDE / 2,
    ])
}

fn validate(data: &[u8], n: usize) -> bool {
    data.len() == n * CELLS * LABEL
        && data
            .as_chunks::<LABEL>()
            .0
            .iter()
            .all(|v| v[0] <= 16 && v[1] <= 3)
}

fn targets(bytes: &[u8], ids: &[usize], device: &Device) -> Tensor<2> {
    let mut fields = vec![0f32; ids.len() * CELLS * OUTPUTS];
    for (j, &i) in ids.iter().enumerate() {
        let input = &bytes[i * CELLS * LABEL..(i + 1) * CELLS * LABEL];
        for (k, v) in input.as_chunks::<LABEL>().0.iter().enumerate() {
            let start = (j * CELLS + k) * OUTPUTS;
            let out = &mut fields[start..start + OUTPUTS];
            let pos = v[0] as usize;
            if pos == 0 {
                out[0] = 1.;
                continue;
            }
            out[1] = 1.;
            out[1 + pos] = 1.;
            out[18 + v[1] as usize] = 1.;
            for l in 0..4 {
                out[22 + l] = (v[2 + l] as f32 - 128.) / 127.;
            }
            for l in 0..2 {
                out[26 + l] = (v[6 + l] as f32 - 128.) / 112.;
            }
        }
    }
    Tensor::<1>::from_floats(fields.as_slice(), device).reshape([ids.len() * CELLS, OUTPUTS])
}

fn loss(z: Tensor<2>, y: Tensor<2>) -> Tensor<1> {
    let n = y.dims()[0];
    let section = |t: Tensor<2>, a: usize, b: usize| t.slice([0..n, a..b]);
    let positive = section(y.clone(), 1, 2);
    let ce = |a: usize, b: usize| {
        let logits = section(z.clone(), a, b);
        let truth = section(y.clone(), a, b);
        (log_softmax(logits, 1) * truth).sum_dim(1).neg()
    };
    let detect = ce(0, 2);
    let locate = ce(2, 18);
    let kind = ce(18, 22);
    let delta = section(z.clone(), 22, 28) - section(y.clone(), 22, 28);
    let handle = (delta.clone() * delta).sum_dim(1);
    // Detection sees every cell. All other targets exist only at vertices.
    ((detect * (positive.clone() * 0.8 + 0.2) * 1.3
        + locate
        + kind * 0.45
        + handle * positive * 0.5)
        * CELLS as f32)
        .mean()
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
    let mut model = Locator::new(&d);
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
        let record = json!({"seed":o.seed,"initial":o.initial,"epoch":epoch,"device":o.device,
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
    fn target_mask_and_phase() {
        let d = Device::flex();
        let mut labels = vec![0u8; CELLS * LABEL];
        labels[0] = 16;
        labels[1] = 3;
        assert!(validate(&labels, 1));
        let data = targets(&labels, &[0], &d)
            .into_data()
            .try_to_vec::<f32>()
            .unwrap();
        assert_eq!(data[1], 1.);
        assert_eq!(data[17], 1.);
        assert_eq!(data[21], 1.);
        assert_eq!(data[OUTPUTS], 1.);
        labels[0] = 17;
        assert!(!validate(&labels, 1));
        assert!(!validate(&[], 1));
    }
    #[test]
    fn heads_map_back_to_spatial_positions() {
        let d = Device::flex();
        let mut v = vec![0f32; CELLS * OUTPUTS];
        for k in 0..CELLS {
            v[k * OUTPUTS] = k as f32;
        }
        let y = arrange(
            Tensor::<1>::from_floats(v.as_slice(), &d).reshape([4, 4 * OUTPUTS]),
            1,
        );
        let values = y.into_data().try_to_vec::<f32>().unwrap();
        assert_eq!(
            values
                .chunks_exact(OUTPUTS)
                .map(|t| t[0] as usize)
                .collect::<Vec<_>>(),
            vec![0, 1, 4, 5, 2, 3, 6, 7, 8, 9, 12, 13, 10, 11, 14, 15]
        );
    }
    #[test]
    fn empty_tiles_only_train_detection() {
        let d = Device::flex();
        let y = targets(&[0; CELLS * LABEL], &[0], &d);
        let z = Tensor::<2>::zeros([CELLS, OUTPUTS], &d);
        let a = loss(z, y).into_scalar::<f32>();
        assert!((a - 16. * 1.3 * 0.2 * 2f32.ln()).abs() < 1e-4);
        let model = Locator::new(&d);
        assert_eq!(
            model.forward(inputs(&[0; AREA], &[0], &d)).dims(),
            [16, OUTPUTS]
        );
    }
}
