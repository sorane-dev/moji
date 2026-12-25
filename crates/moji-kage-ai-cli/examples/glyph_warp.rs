//! Predict smooth KAGE contour motion and local expansion from one image.
//! The paired Noto drawing is available for making training labels only.
//! Each 4 by 4 block predicts a forward displacement and a width change.
//! Sampling and the final outline checks are independent of this program.
use burn::{
    nn::{
        PaddingConfig2d,
        conv::{Conv2d, Conv2dConfig},
    },
    optim::{AdamWConfig, GradientsParams},
    prelude::*,
    tensor::activation::gelu,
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

const SIDE: usize = 128;
const AREA: usize = SIDE * SIDE;
const GRID: usize = SIDE / 4;
const CELL: usize = GRID * GRID;
const LABEL: usize = 4 * CELL;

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
    #[arg(long, default_value_t = 64)]
    batch: usize,
    #[arg(long, default_value_t = 12288)]
    samples: usize,
    #[arg(long, default_value_t = 14)]
    epochs: usize,
    #[arg(long, default_value_t = 0.001)]
    lr: f64,
    #[arg(long, default_value_t = 420966)]
    seed: u64,
}

#[derive(Module, Debug)]
struct Flow {
    high: Conv2d,
    low: Conv2d,
    bottom: Conv2d,
    fine: Conv2d,
    encode: Conv2d,
    decode: Conv2d,
    merge: Conv2d,
    out: Conv2d,
}

fn conv(input: usize, out: usize, stride: usize, kernel: usize, d: &Device) -> Conv2d {
    Conv2dConfig::new([input, out], [kernel; 2])
        .with_stride([stride; 2])
        .with_padding(PaddingConfig2d::Same)
        .init(d)
}

fn up(t: Tensor<4>) -> Tensor<4> {
    let [b, c, h, w] = t.dims();
    t.reshape([b, c / 4, 2, 2, h, w])
        .permute([0, 1, 4, 2, 5, 3])
        .reshape([b, c / 4, 2 * h, 2 * w])
}

impl Flow {
    fn new(d: &Device) -> Self {
        Self {
            high: conv(18, 32, 1, 3, d),
            low: conv(32, 48, 2, 3, d),
            bottom: conv(48, 80, 2, 3, d),
            fine: conv(80, 80, 1, 3, d),
            encode: conv(80, 48 * 4, 1, 1, d),
            decode: conv(48, 32 * 4, 1, 3, d),
            merge: conv(32, 32, 1, 3, d),
            out: conv(32, 3, 1, 3, d),
        }
    }
    fn forward(&self, x: Tensor<4>) -> Tensor<4> {
        let h = gelu(self.high.forward(x));
        let m = gelu(self.low.forward(h.clone()));
        let l = gelu(self.bottom.forward(m.clone()));
        let l = gelu(self.fine.forward(l.clone())) + l;
        let m = m + up(self.encode.forward(l));
        let h = h + up(self.decode.forward(m));
        self.out.forward(gelu(self.merge.forward(h)))
    }
}

/// Interleave subpixels as channels and append relative x,y coordinates.
/// Retain local stroke position even though the output lattice is coarse.
fn inputs(data: &[u8], ids: &[usize], d: &Device) -> Tensor<4> {
    let tiles = data.as_chunks::<AREA>().0;
    let mut values = vec![0.; ids.len() * 18 * CELL];
    for (&id, block) in ids
        .iter()
        .zip(values.as_chunks_mut::<{ 18 * CELL }>().0.iter_mut())
    {
        for (i, &v) in tiles[id].iter().enumerate() {
            let (x, y) = (i % SIDE, i / SIDE);
            let k = (y % 4) * 4 + x % 4;
            let j = (y / 4) * GRID + x / 4;
            block[k * CELL + j] = v as f32 / 255.;
            if k == 0 {
                block[16 * CELL + j] = (x as f32 + 2.) * (2. / SIDE as f32) - 1.;
                block[17 * CELL + j] = (y as f32 + 2.) * (2. / SIDE as f32) - 1.;
            }
        }
    }
    Tensor::<1>::from_floats(values.as_slice(), d).reshape([ids.len(), 18, GRID, GRID])
}

fn labels(raw: &[u8]) -> Result<Vec<f32>, &'static str> {
    let (floats, remainder) = raw.as_chunks::<4>();
    if !remainder.is_empty() || floats.is_empty() || !floats.len().is_multiple_of(LABEL) {
        return Err("truncated field data");
    }
    let decoded: Vec<_> = floats.iter().copied().map(f32::from_le_bytes).collect();
    for tile in decoded.as_chunks::<LABEL>().0 {
        if tile[..3 * CELL]
            .iter()
            .any(|v| !v.is_finite() || v.abs() > 6.001)
            || tile[3 * CELL..].iter().any(|v| !(0.0..=1.0).contains(v))
        {
            return Err("invalid displacement or confidence");
        }
    }
    Ok(decoded)
}

fn targets(data: &[f32], ids: &[usize], d: &Device) -> Tensor<4> {
    let labels = data.as_chunks::<LABEL>().0;
    let mut batch = Vec::with_capacity(ids.len() * LABEL);
    for &i in ids {
        batch.extend_from_slice(&labels[i]);
    }
    Tensor::<1>::from_floats(batch.as_slice(), d).reshape([ids.len(), 4, GRID, GRID])
}

fn loss(pred: Tensor<4>, y: Tensor<4>) -> Tensor<1> {
    let [b, c, h, w] = pred.dims();
    let target = y.clone().slice([0..b, 0..c, 0..h, 0..w]);
    let weights = y.slice([0..b, c..c + 1, 0..h, 0..w]);
    let d = pred.clone() - target;
    let robust = ((d.clone() * d + 0.16).sqrt() - 0.4) * weights;
    let dx = pred.clone().slice([0..b, 0..c, 0..h, 1..w])
        - pred.clone().slice([0..b, 0..c, 0..h, 0..w - 1]);
    let dy =
        pred.clone().slice([0..b, 0..c, 1..h, 0..w]) - pred.slice([0..b, 0..c, 0..h - 1, 0..w]);
    robust.mean() + (dx.powf_scalar(2.).mean() + dy.powf_scalar(2.).mean()) * 0.012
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
    let mut model = Flow::new(&d);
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
    let answers = labels(&fs::read(source)?)?;
    if answers.len() != n * LABEL {
        return Err("bad label layout".into());
    }
    fs::create_dir_all(&o.out)?;
    if o.out.join("training.json").exists() || o.out.join("epoch-001.bpk").exists() {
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
        let record = json!({"seed":o.seed,"grid":GRID,"input":o.input,"labels":source,"initial":o.initial,"epoch":epoch,"device":o.device,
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
    fn checks_headerless_float_layout() {
        let mut raw = vec![0; LABEL * 4];
        assert_eq!(labels(&raw).unwrap().len(), LABEL);
        assert!(labels(&raw[1..]).is_err());
        raw[..4].copy_from_slice(&f32::NAN.to_le_bytes());
        assert!(labels(&raw).is_err());
        raw[..4].fill(0);
        raw[3 * CELL * 4..3 * CELL * 4 + 4].copy_from_slice(&1.01_f32.to_le_bytes());
        assert!(labels(&raw).is_err());
    }
    #[test]
    fn respects_pixel_phase_and_batch_order() {
        let d = Device::flex();
        let mut raw = vec![0; 2 * AREA];
        raw[AREA + 5 * SIDE + 6] = 255;
        let x = inputs(&raw, &[1, 0], &d);
        let values = x.clone().into_data().try_to_vec::<f32>().unwrap();
        assert_eq!(values[6 * CELL + GRID + 1], 1.);
        assert_eq!(values[18 * CELL + 6 * CELL + GRID + 1], 0.);
        let f = Flow::new(&d);
        assert_eq!(f.forward(x).dims(), [2, 3, GRID, GRID]);
    }
    #[test]
    fn no_penalty_for_exact_constant_field() {
        let d = Device::flex();
        let x = Tensor::<4>::ones([1, 3, GRID, GRID], &d);
        let y = Tensor::<4>::ones([1, 4, GRID, GRID], &d);
        assert!(loss(x, y).into_scalar::<f32>().abs() < 1e-6);
    }
}
