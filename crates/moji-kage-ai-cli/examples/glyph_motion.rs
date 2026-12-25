//! Learn displacements of corresponding points across real type masters.
//! Inference receives three pages of local coverage and tangent descriptors.
//! A separate validity mask skips changed contour structures during training.
use burn::{
    nn::{
        Linear, LinearConfig,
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

const IMAGE: usize = 3 * 16 * 16;
const GUIDE: usize = 16;
const AREA: usize = IMAGE + GUIDE;
const OUT: usize = 6;
const SCALE: [f32; OUT] = [8., 8., 11., 11., 32., 32.];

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
    #[arg(long, default_value_t = 1536)]
    batch: usize,
    #[arg(long, default_value_t = 524288)]
    samples: usize,
    #[arg(long, default_value_t = 24)]
    epochs: usize,
    #[arg(long, default_value_t = 0.001)]
    lr: f64,
    #[arg(long, default_value_t = 420966)]
    seed: u64,
    #[arg(long)]
    spatial: bool,
}

/// Use local and wide visual context while retaining the dense image skip.
#[derive(Module, Debug)]
struct Spatial {
    first: Conv2d,
    second: Conv2d,
    third: Conv2d,
    project: Linear,
}
impl Spatial {
    fn new(d: &Device) -> Self {
        let layer = |a, b| Conv2dConfig::new([a, b], [3, 3]).init(d);
        Self {
            first: layer(12, 48),
            second: layer(48, 64),
            third: layer(64, 96),
            project: LinearConfig::new(4 * (96 + 64 + 48), 384).init(d),
        }
    }
    fn forward(&self, input: Tensor<2>) -> Tensor<2> {
        let n = input.dims()[0];
        let pixels = input
            .reshape([n, 3, 8, 2, 8, 2])
            .permute([0, 1, 3, 5, 2, 4])
            .reshape([n, 12, 8, 8]);
        let fine = gelu(self.first.forward(pixels));
        let mid = gelu(self.second.forward(fine.clone()));
        let wide = gelu(self.third.forward(mid.clone()));
        let maps = Tensor::cat(
            vec![
                fine.slice([0..n, 0..48, 2..4, 2..4]),
                mid.slice([0..n, 0..64, 1..3, 1..3]),
                wide,
            ],
            1,
        );
        self.project.forward(maps.reshape([n, 4 * (96 + 64 + 48)]))
    }
}

#[derive(Module, Debug)]
struct Flow {
    spatial: Option<Spatial>,
    image: Linear,
    local: Linear,
    mix: Linear,
    reduce: Linear,
    output: Linear,
}
impl Flow {
    fn new(d: &Device, spatial: bool) -> Self {
        let linear = |a, b| LinearConfig::new(a, b).init(d);
        Self {
            spatial: spatial.then(|| Spatial::new(d)),
            image: linear(IMAGE, 384),
            local: linear(GUIDE, 64),
            mix: linear(448, 256),
            reduce: linear(256 + 64, 160),
            output: linear(160, OUT),
        }
    }
    fn forward(&self, x: Tensor<2>) -> Tensor<2> {
        let n = x.dims()[0];
        let guide = gelu(self.local.forward(x.clone().slice([0..n, IMAGE..AREA])));
        let patch = x.slice([0..n, 0..IMAGE]);
        let dense = self.image.forward(patch.clone());
        let image = gelu(match &self.spatial {
            Some(layer) => dense + layer.forward(patch),
            None => dense,
        });
        let hidden = gelu(self.mix.forward(Tensor::cat(vec![guide.clone(), image], 1)));
        let z = gelu(self.reduce.forward(Tensor::cat(vec![guide, hidden], 1)));
        self.output.forward(z)
    }
}

fn inputs(data: &[u8], ids: &[usize], d: &Device) -> Tensor<2> {
    let matrix = data.as_chunks::<AREA>().0;
    let mut features = Vec::with_capacity(ids.len() * AREA);
    for &i in ids {
        features.extend(matrix[i].iter().map(|&v| v as f32 * (1. / 127.5) - 1.));
    }
    Tensor::<1>::from_floats(features.as_slice(), d).reshape([ids.len(), AREA])
}

fn validate(data: &[u8], n: usize) -> bool {
    data.len() == OUT * n
        && data.as_chunks::<OUT>().0.iter().all(|r| {
            r.iter().any(|&v| v != 0)
                && r.as_chunks::<2>()
                    .0
                    .iter()
                    .all(|&[u, v]| (u == 0) == (v == 0))
        })
}

fn targets(data: &[u8], ids: &[usize], d: &Device) -> Tensor<2> {
    let matrix = data.as_chunks::<OUT>().0;
    let mut labels = Vec::with_capacity(ids.len() * 2 * OUT);
    for &i in ids {
        let r = matrix[i];
        for (x, k) in r.iter().zip(SCALE) {
            labels.push(if *x == 0 { 0. } else { (*x as f32 - 128.) / k });
        }
        for (j, v) in r.into_iter().enumerate() {
            labels.push(if v == 0 {
                0.
            } else if j >= 4 {
                2.
            } else {
                1.
            });
        }
    }
    Tensor::<1>::from_floats(labels.as_slice(), d).reshape([ids.len(), 2 * OUT])
}

fn loss(z: Tensor<2>, y: Tensor<2>) -> Tensor<1> {
    let n = z.dims()[0];
    let expected = y.clone().slice([0..n, 0..OUT]);
    let weights = y.slice([0..n, OUT..2 * OUT]);
    let delta = z - expected;
    let smooth = (delta.clone() * delta + 0.04).sqrt() - 0.2;
    (smooth * weights).mean()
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
    let mut model = Flow::new(&d, o.spatial);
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
        let record = json!({"seed":o.seed,"spatial":o.spatial,"initial":o.initial,"epoch":epoch,"device":o.device,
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
    fn pair_mask_never_drops_one_axis() {
        assert!(validate(&[0, 0, 111, 130, 0, 0], 1));
        assert!(!validate(&[0, 125, 0, 0, 0, 0], 1));
        assert!(!validate(&[0; 6], 1));
    }
    #[test]
    fn displacement_order_and_missing_controls() {
        let d = Device::flex();
        let y = targets(&[120, 136, 0, 0, 160, 160], &[0], &d);
        let x = Tensor::<1>::from_floats([-1., 1., 50., -18., 1., 1.], &d).reshape([1, OUT]);
        assert!(loss(x, y).into_scalar::<f32>().abs() < 1e-6);
    }
    #[test]
    fn tile_order_in_a_batch() {
        let d = Device::flex();
        let mut data = vec![0u8; AREA * 2];
        data[AREA..].fill(255);
        let x = inputs(&data, &[1, 0], &d)
            .into_data()
            .try_to_vec::<f32>()
            .unwrap();
        assert!((x[0] - 1.).abs() < 1e-5);
        assert_eq!(x[AREA], -1.);
    }
}
