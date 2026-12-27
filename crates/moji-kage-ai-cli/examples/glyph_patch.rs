//! Fine-tune a Gothic generator with a local discriminator. Only the generator
//! is needed for inference, using the existing glyph_transfer --detail --quad.
use burn::{
    nn::{
        PaddingConfig2d,
        conv::{Conv2d, Conv2dConfig},
    },
    optim::{AdamWConfig, GradientsParams},
    prelude::*,
    tensor::activation::{gelu, sigmoid},
};
use clap::Parser;
use moji_kage_ai::neural::{
    dataset::shuffle_deterministic, load_module_bpk, resolve_burn_device, save_module_bpk,
};
use serde_json::json;
use std::{fs, path::PathBuf, time::Instant};

#[path = "glyph_transfer/paired.rs"]
mod paired;
use paired::*;
#[path = "glyph_transfer/detail.rs"]
mod detail;
use detail::Detail;

const EM: usize = 256;

#[derive(Parser)]
struct Args {
    #[arg(long)]
    input: PathBuf,
    #[arg(long)]
    target: PathBuf,
    #[arg(long)]
    initial: PathBuf,
    #[arg(long)]
    out: PathBuf,
    #[arg(long, default_value = "flex")]
    device: String,
    #[arg(long)]
    wide: bool,
    #[arg(long, default_value_t = 16)]
    batch: usize,
    #[arg(long, default_value_t = 5)]
    epochs: usize,
    #[arg(long, default_value_t = 0.00015)]
    lr: f64,
    #[arg(long, default_value_t = 0.0004)]
    judge_lr: f64,
    /// Set to zero for the matched non-adversarial control.
    #[arg(long, default_value_t = 0.025)]
    weight: f32,
    #[arg(long, default_value_t = 133)]
    seed: u64,
}

/// Render both styles at a lower resolution so that the critic sees the shape
/// of a terminal or a joint, with less evidence from single-pixel antialiasing.
fn view(source: Tensor<4>, image: Tensor<4>, factor: usize) -> Tensor<4> {
    let pool = |x: Tensor<4>| pack(sigmoid((x - 0.5) * 8.), factor).mean_dim(1) * 2. - 1.;
    Tensor::cat(vec![pool(source), pool(image)], 1)
}

#[derive(Module, Debug)]
struct Judge {
    entry: Conv2d,
    context: Conv2d,
    shape: Conv2d,
    summary: Conv2d,
    score: Conv2d,
}

impl Judge {
    fn new(device: &Device) -> Self {
        let conv = |input, output, stride| {
            Conv2dConfig::new([input, output], [3, 3])
                .with_stride([stride; 2])
                .with_padding(PaddingConfig2d::Same)
                .init(device)
        };
        Self {
            entry: conv(2, 16, 2),
            context: conv(16, 32, 2),
            shape: conv(32, 32, 1),
            summary: conv(32, 32, 1),
            score: conv(32, 1, 1),
        }
    }

    fn forward(&self, x: Tensor<4>) -> Tensor<4> {
        let x = gelu(self.entry.forward(x));
        let x = gelu(self.context.forward(x));
        let x = gelu(self.shape.forward(x));
        self.score.forward(gelu(self.summary.forward(x)))
    }

    fn train_loss(&self, real: Tensor<4>, generated: Tensor<4>) -> Tensor<1> {
        let left = self.forward(real).sub_scalar(1.).powf_scalar(2.);
        let right = self.forward(generated.detach()).powf_scalar(2.);
        (left + right).mean() * 0.5
    }

    fn generator_loss(&self, generated: Tensor<4>) -> Tensor<1> {
        // Keep derivatives through the critic to the pixels, but never train its
        // parameters to call a synthetic patch real.
        (self.clone().no_grad().forward(generated) - 1.)
            .powf_scalar(2.)
            .mean()
    }
}

fn content_loss(generated: Tensor<4>, truth: Tensor<4>) -> Tensor<1> {
    let error = generated.clone() - truth.clone();
    (error.clone().powf_scalar(2.) + error.clone().abs() * 0.02).mean()
        + reduction_loss(error.clone()) * 0.30
        + gradient_loss(error) * 0.04
        + extrema_loss(generated, truth) * 0.04
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let a = Args::parse();
    if a.batch == 0
        || !(1..=999).contains(&a.epochs)
        || !(a.lr > 0. && a.lr <= 1. && a.judge_lr > 0. && a.judge_lr <= 1.)
        || !(0.0..=1.0).contains(&a.weight)
        || !matches!(a.device.as_str(), "wgpu" | "flex")
    {
        return Err("invalid device or hyperparameters".into());
    }
    let d = resolve_burn_device(&a.device);
    if a.device == "wgpu" && d == Device::flex() {
        return Err("build with moji-kage-ai/wgpu".into());
    }
    d.seed(a.seed);
    let device = d.autodiff();
    let source = fs::read(&a.input)?;
    let labels = fs::read(&a.target)?;
    if source.is_empty() || !source.len().is_multiple_of(EM * EM) || source.len() != labels.len() {
        return Err("empty, unpaired or incomplete glyphs".into());
    }
    let n = source.len() / (EM * EM);
    let mut model = Detail::new(1, a.wide, true, &device);
    load_module_bpk(&mut model, &a.initial)?;
    let mut judge = Judge::new(&device);
    fs::create_dir_all(&a.out)?;
    if a.out.join("training.json").exists() || a.out.join("epoch-001.bpk").exists() {
        return Err("use a new training directory".into());
    }
    let mut optimizer = AdamWConfig::new().with_weight_decay(1e-4).init();
    let mut judge_optimizer = AdamWConfig::new()
        .with_beta_1(0.5)
        .with_weight_decay(1e-4)
        .init();
    let mut ids: Vec<_> = (0..n).collect();
    let mut log = Vec::new();
    for epoch in 1..=a.epochs {
        let start = Instant::now();
        let seed = a.seed.wrapping_add(epoch as u64);
        shuffle_deterministic(&mut ids, seed);
        let scale =
            0.55 + 0.45 * (std::f64::consts::PI * (epoch - 1) as f64 / a.epochs as f64).cos();
        let mut sums = [0f32; 3];
        for (j, chunk) in ids.chunks(a.batch).enumerate() {
            let raster = Batch {
                ids: chunk,
                size: EM,
                crop: EM,
                seed,
                balanced: false,
            };
            let input = raster.tensor(&[&source], &device);
            let truth = raster.tensor(&[&labels], &device);
            let y = unpack::<4>(model.forward(pack(input.clone(), 4)));
            let mut loss = content_loss(y.clone(), truth.clone());
            let mut values = [loss.clone().into_scalar::<f32>(), 0., 0.];
            if a.weight > 0. {
                let factor = if (j + epoch).is_multiple_of(2) { 2 } else { 4 };
                let fake = view(input.clone(), y, factor);
                let real = view(input, truth, factor);
                let judge_loss = judge.train_loss(real, fake.clone());
                values[1] = judge_loss.clone().into_scalar::<f32>();
                let grads = GradientsParams::from_grads(judge_loss.backward(), &judge);
                judge = judge_optimizer.step(a.judge_lr * scale.sqrt(), judge, grads);
                let style = judge.generator_loss(fake);
                values[2] = style.clone().into_scalar::<f32>();
                loss = loss + style * a.weight;
            }
            for (value, sum) in values.into_iter().zip(&mut sums) {
                if !value.is_finite() {
                    return Err("nonfinite training loss".into());
                }
                *sum += value * chunk.len() as f32;
            }
            let grads = GradientsParams::from_grads(loss.backward(), &model);
            model = optimizer.step(a.lr * scale, model, grads);
        }
        let tmp = a.out.join("pending.bpk");
        save_module_bpk(&model.valid(), &tmp)?;
        fs::rename(&tmp, a.out.join(format!("epoch-{epoch:03}.bpk")))?;
        if a.weight > 0. {
            save_module_bpk(&judge.valid(), &tmp)?;
            fs::rename(&tmp, a.out.join(format!("judge-{epoch:03}.bpk")))?;
        }
        let [content, critic, style] = sums.map(|v| v / n as f32);
        let info = json!({"epoch":epoch, "pairs":n, "batch":a.batch, "lr":a.lr*scale, "judge_lr":a.judge_lr*scale.sqrt(), "weight":a.weight, "content":content, "critic":critic, "style":style,"seconds":start.elapsed().as_secs_f64(), "wide":a.wide,"seed":a.seed,"device":a.device,"initial":a.initial,"input":a.input,"target":a.target});
        println!("{info}");
        log.push(info);
        let tmp = a.out.join("training.json.tmp");
        fs::write(&tmp, serde_json::to_vec_pretty(&log)?)?;
        fs::rename(tmp, a.out.join("training.json"))?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn critic_sees_two_aligned_planes_at_both_scales() {
        let d = Device::flex();
        let model = Judge::new(&d);
        let x = Tensor::ones([2, 1, 64, 64], &d);
        for factor in [2, 4] {
            let sample = view(x.clone(), x.clone() * 0., factor);
            let n = 64 / factor;
            assert_eq!(sample.dims(), [2, 2, n, n]);
            let data = sample.clone().into_data().try_to_vec::<f32>().unwrap();
            assert!(data[0] > 0.95 && data[n * n] < -0.95);
            assert_eq!(model.forward(sample).dims(), [2, 1, n / 4, n / 4]);
        }
    }

    #[test]
    fn critic_and_generator_have_separate_gradients() {
        let d = Device::flex().autodiff();
        d.seed(133);
        let model = Judge::new(&d);
        let x = Tensor::ones([1, 1, 32, 32], &d);
        let y = (x.clone() * 0.25).require_grad();
        let fake = view(x.clone(), y.clone(), 2);
        let real = view(x.clone(), x.clone(), 2);
        let judge_grads = model.train_loss(real, fake.clone()).backward();
        assert!(y.grad(&judge_grads).is_none());
        assert!(model.score.weight.val().grad(&judge_grads).is_some());
        let grads = model.generator_loss(fake).backward();
        assert!(model.score.weight.val().grad(&grads).is_none());
        assert!(y.grad(&grads).unwrap().abs().sum().into_scalar::<f32>() > 0.);
        assert_eq!(content_loss(x.clone(), x).into_scalar::<f32>(), 0.);
    }
}
