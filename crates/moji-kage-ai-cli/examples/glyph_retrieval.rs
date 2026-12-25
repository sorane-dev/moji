//! Match source images to groups of rendered KAGE strokes, using the same
//! encoder for both. Training sees paired MJ views only.
use burn::{
    nn::{LayerNorm, LayerNormConfig, Linear, LinearConfig},
    optim::{AdamWConfig, GradientsParams},
    prelude::*,
    tensor::activation::gelu,
};
use clap::Parser;
use moji_kage_ai::neural::{
    GlyphEncoderNet, dataset::shuffle_deterministic, encoder::l2_normalize, load_module_bpk,
    nt_xent_loss, resolve_burn_device, save_module_bpk,
};
use serde_json::json;
use std::{
    fs,
    io::{BufWriter, Write},
    path::PathBuf,
    time::Instant,
};
const H: usize = 16;
const W: usize = 24;
const AREA: usize = H * W;
#[derive(Parser)]
struct Options {
    #[arg(long)]
    input: PathBuf,
    /// Use the repository's convolutional glyph encoder.
    #[arg(long)]
    conv: bool,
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
    #[arg(long, default_value_t = 0.0009)]
    lr: f64,
    #[arg(long, default_value_t = 940133)]
    seed: u64,
}

#[derive(Module, Debug)]
struct Dense {
    a: Linear,
    b: Linear,
    c: Linear,
    out: Linear,
    norm: LayerNorm,
    second: LayerNorm,
    final_norm: LayerNorm,
}

impl Dense {
    fn new(d: &Device) -> Self {
        Self {
            a: LinearConfig::new(AREA, 768).init(d),
            b: LinearConfig::new(768, 768).init(d),
            c: LinearConfig::new(768, 512).init(d),
            out: LinearConfig::new(512, 128).init(d),
            norm: LayerNormConfig::new(768).init(d),
            second: LayerNormConfig::new(768).init(d),
            final_norm: LayerNormConfig::new(512).init(d),
        }
    }
    fn forward(&self, x: Tensor<2>) -> Tensor<2> {
        let a = gelu(self.norm.forward(self.a.forward(x)));
        let b = a.clone() + gelu(self.second.forward(self.b.forward(a)));
        let c = gelu(self.final_norm.forward(self.c.forward(b)));
        l2_normalize(self.out.forward(c))
    }
}

#[derive(Module, Debug)]
struct PairModel {
    native: Option<GlyphEncoderNet>,
    dense: Option<Dense>,
}

impl PairModel {
    fn new(d: &Device, conv: bool) -> Self {
        Self {
            native: conv.then(|| GlyphEncoderNet::new(d)),
            dense: (!conv).then(|| Dense::new(d)),
        }
    }
    fn forward(&self, x: Tensor<2>) -> Tensor<2> {
        if let Some(model) = &self.dense {
            return model.forward(x - 0.25);
        }
        let n = x.dims()[0];
        let line = x.reshape([n, 1, H, W]);
        let ink = line.clone() * line.clone();
        let edge = line.clone().sqrt();
        let padded = line.clone().pad((0, 1, 0, 1), 0.);
        let dx = padded.clone().slice([0..n, 0..1, 0..H, 1..W + 1]) - line.clone();
        let dy = padded.slice([0..n, 0..1, 1..H + 1, 0..W]) - line.clone();
        self.native
            .as_ref()
            .expect("missing encoder")
            .forward(Tensor::cat(vec![line, ink, edge, dx, dy], 1))
    }
}

fn inputs(raw: &[u8], ids: &[usize], d: &Device) -> Tensor<2> {
    let mut data = Vec::with_capacity(ids.len() * AREA);
    for &id in ids {
        data.extend(
            raw[id * AREA..(id + 1) * AREA]
                .iter()
                .map(|&v| v as f32 / 255.),
        );
    }
    Tensor::<1>::from_floats(data.as_slice(), d).reshape([ids.len(), AREA])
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
    let mut model = PairModel::new(&d, o.conv);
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
    if answers.len() != bytes.len() || o.batch < 2 {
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
            if ids.len() < 2 {
                continue;
            }
            let a = model.forward(inputs(&bytes, ids, &d));
            let b = model.forward(inputs(&answers, ids, &d));
            let value = nt_xent_loss(a, b, 0.055);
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
        let record = json!({"conv":o.conv,"seed":o.seed,"initial":o.initial,"epoch":epoch,"device":o.device,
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
    fn identifiers_and_classes_are_not_model_inputs() {
        let d = Device::flex();
        let data: Vec<_> = (0..3 * AREA).map(|j| (j % 229) as u8).collect();
        for conv in [true, false] {
            let z = PairModel::new(&d, conv).forward(inputs(&data, &[2, 0, 2], &d));
            assert_eq!(z.dims(), [3, 128]);
            let values = z.into_data().try_to_vec::<f32>().unwrap();
            assert!(values.iter().all(|x| x.is_finite()));
            assert_eq!(&values[..128], &values[256..]);
        }
    }
}
