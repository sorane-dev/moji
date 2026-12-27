//! Conditional diffusion of the difference between a Gothic prediction and its teacher.
//! The direct control has identical capacity and sees exactly the same source and guide.
use burn::{
    nn::{
        PaddingConfig2d,
        conv::{Conv2d, Conv2dConfig},
    },
    optim::{AdamWConfig, GradientsParams},
    prelude::*,
    tensor::Distribution,
    tensor::activation::{gelu, sigmoid},
};
use clap::{Parser, ValueEnum};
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
const PIXELS: usize = EM * EM;
// The residual is mostly zero away from the stroke boundaries.
const STD: f32 = 0.40;
const LEVELS: usize = 8;

#[derive(Clone, Copy, Debug, ValueEnum, PartialEq, Eq)]
enum Method {
    Diffusion,
    Direct,
}

#[derive(Parser)]
struct Args {
    /// Source Mincho mask (one byte per pixel, 256px em).
    #[arg(long)]
    input: PathBuf,
    /// Prediction of the frozen single-pass model on the same inputs.
    #[arg(long)]
    guide: PathBuf,
    /// Omit for sampling. Never consulted during inference.
    #[arg(long)]
    target: Option<PathBuf>,
    #[arg(long)]
    initial: Option<PathBuf>,
    #[arg(long)]
    out: PathBuf,
    #[arg(long, value_enum, default_value = "diffusion")]
    method: Method,
    #[arg(long, default_value = "wgpu")]
    device: String,
    #[arg(long, default_value_t = 16)]
    batch: usize,
    #[arg(long, default_value_t = 8)]
    epochs: usize,
    #[arg(long, default_value_t = 0.001)]
    lr: f64,
    #[arg(long, default_value_t = 133)]
    seed: u64,
    #[arg(long)]
    wide: bool,
    /// Number of DDIM evaluations. Must divide the eight training levels.
    #[arg(long, conflicts_with = "target")]
    steps: Option<usize>,
    /// Interpolate between a zero initial residual and a Gaussian sample.
    #[arg(long, conflicts_with = "target")]
    temperature: Option<f32>,
    /// Fine-tune a denoiser through the full sampling path ending at the teacher loss.
    #[arg(long, requires_all = ["target", "initial"])]
    trajectory: Option<usize>,
    /// Scale of the initial Gaussian during path fine-tuning. Zero is deterministic.
    #[arg(long, requires = "trajectory")]
    train_temperature: Option<f32>,
}

fn mix(mut n: u64) -> u64 {
    n = (n ^ (n >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
    n = (n ^ (n >> 27)).wrapping_mul(0x94d049bb133111eb);
    n ^ (n >> 31)
}

fn level(t: usize) -> (f32, f32) {
    if t == LEVELS {
        return (0., STD);
    }
    let (sin, cos) = (std::f32::consts::FRAC_PI_2 * t as f32 / LEVELS as f32).sin_cos();
    (cos, sin * STD)
}

fn levels(ids: &[usize], seed: u64) -> Vec<usize> {
    // Oversample the hardest step where the network has no information from the target.
    ids.iter()
        .map(|&i| {
            let k = mix((i as u64).wrapping_add(seed.wrapping_mul(0x9e3779b97f4a7c15)));
            (1 + k as usize % (LEVELS + 2)).min(LEVELS)
        })
        .collect()
}

fn plane(values: &[usize], f: impl Fn(usize) -> f32, dev: &Device) -> Tensor<4> {
    let v: Vec<_> = values.iter().copied().map(f).collect();
    Tensor::<1>::from_floats(v.as_slice(), dev).reshape([v.len(), 1, 1, 1])
}

fn corrupt(residual: Tensor<4>, noise: Tensor<4>, t: &[usize]) -> Tensor<4> {
    let d = residual.device();
    residual * plane(t, |k| level(k).0, &d) + noise * plane(t, |k| level(k).1, &d)
}

// For x0 prediction, DDIM transports the same inferred noise to a less noisy level.
fn previous(z: Tensor<4>, estimate: Tensor<4>, t: usize, next: usize) -> Tensor<4> {
    let (a, b) = level(t);
    let (c, d) = level(next);
    z * (d / b) + estimate * (c - a * d / b)
}

fn denoise(
    model: &Detail,
    guide: &Tensor<4>,
    source: &Tensor<4>,
    state: Tensor<4>,
    t: &[usize],
) -> Tensor<4> {
    let time = Tensor::<4>::ones(state.dims(), &state.device())
        * plane(t, |k| k as f32 / LEVELS as f32, &state.device());
    // Detail's logit skip is always the frozen Gothic guide, never the noisy target.
    let stack = Tensor::cat(vec![guide.clone(), source.clone(), state, time], 1);
    unpack::<4>(model.forward(pack(stack, 4)))
}

fn sample(
    model: &Detail,
    guide: Tensor<4>,
    source: Tensor<4>,
    mut state: Tensor<4>,
    steps: usize,
) -> Tensor<4> {
    let n = source.dims()[0];
    for j in (1..=steps).rev() {
        let t = LEVELS * j / steps;
        let clean = denoise(model, &guide, &source, state.clone(), &vec![t; n]);
        if j == 1 {
            return clean;
        }
        state = previous(state, clean - guide.clone(), t, LEVELS * (j - 1) / steps);
    }
    unreachable!()
}

// Sample by glyph content, not batch position. This makes cached subset and full
// inference use the same initial noise even when the batch boundaries change.
fn initial_state(input: &[u8], ids: &[usize], seed: u64, temp: f32, device: &Device) -> Tensor<4> {
    let shape = [ids.len(), 1, EM, EM];
    if temp == 0. {
        return Tensor::zeros(shape, device);
    }
    let mut buf = Vec::with_capacity(ids.len() * PIXELS);
    for &i in ids {
        let glyph = &input[i * PIXELS..(i + 1) * PIXELS];
        let mut key = glyph
            .iter()
            .fold(seed, |s, x| (s ^ u64::from(*x)).wrapping_mul(1099511628211));
        for _ in 0..PIXELS / 2 {
            key = key.wrapping_add(0x9e3779b97f4a7c15);
            let xy = mix(key);
            let x = ((xy >> 40) as f32 + 0.5) / 16777216.;
            let y = ((xy & 0xffffff) as f32 + 0.5) / 16777216.;
            let (s, c) = (y * std::f32::consts::TAU).sin_cos();
            let r = (-2. * x.ln()).sqrt() * STD * temp;
            buf.extend([r * c, r * s]);
        }
    }
    Tensor::<1>::from_floats(buf.as_slice(), device).reshape(shape)
}

fn valid_path(direct: bool, steps: Option<usize>, temperature: Option<f32>) -> bool {
    match steps {
        None => temperature.is_none(),
        Some(n) => {
            !direct
                && n != 0
                && LEVELS.is_multiple_of(n)
                && (0.0..=1.).contains(&temperature.unwrap_or(1.))
        }
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let a = Args::parse();
    let direct = a.method == Method::Direct;
    let steps = a.steps.unwrap_or(if direct { 1 } else { 4 });
    let temp = a.temperature.unwrap_or(if direct { 0. } else { 1. });
    if a.batch == 0
        || a.epochs == 0
        || a.epochs > 999
        || !(a.lr > 0. && a.lr <= 1.)
        || steps == 0
        || !LEVELS.is_multiple_of(steps)
        || !(0.0..=1.).contains(&temp)
        || (direct && (steps != 1 || temp != 0.))
        || !valid_path(direct, a.trajectory, a.train_temperature)
        || !matches!(a.device.as_str(), "wgpu" | "flex")
    {
        return Err("invalid method, sampling, device or training parameters".into());
    }
    let d = resolve_burn_device(&a.device);
    if a.device == "wgpu" && d == Device::flex() {
        return Err("build with moji-kage-ai/wgpu".into());
    }
    d.seed(a.seed);
    let device = if a.target.is_some() { d.autodiff() } else { d };
    let source = fs::read(&a.input)?;
    let coarse = fs::read(&a.guide)?;
    if source.is_empty() || !source.len().is_multiple_of(PIXELS) || source.len() != coarse.len() {
        return Err("empty, unpaired or incomplete guide".into());
    }
    let n = source.len() / PIXELS;
    let mut model = Detail::new(4, a.wide, true, &device);
    if let Some(path) = &a.initial {
        load_module_bpk(&mut model, path)?;
    }
    let mut ids: Vec<_> = (0..n).collect();
    let raster = |chunk: &[usize], bytes: &[u8]| {
        Batch {
            ids: chunk,
            size: EM,
            crop: EM,
            seed: 0,
            balanced: false,
        }
        .tensor(&[bytes], &device)
    };
    let Some(path) = &a.target else {
        if a.initial.is_none() {
            return Err("missing checkpoint".into());
        }
        let mut result = Vec::with_capacity(source.len());
        for chunk in ids.chunks(a.batch) {
            let z = initial_state(&source, chunk, a.seed, temp, &device);
            let y = sample(
                &model,
                raster(chunk, &coarse),
                raster(chunk, &source),
                z,
                steps,
            );
            let values = y.into_data().try_to_vec::<f32>()?;
            if values.iter().any(|x| !x.is_finite()) {
                return Err("nonfinite output".into());
            }
            result.extend(values.iter().map(|v| (v * 255.).round() as u8));
        }
        fs::write(&a.out, result)?;
        return Ok(());
    };
    let labels = fs::read(path)?;
    if labels.len() != source.len() {
        return Err("unpaired teacher".into());
    }
    fs::create_dir_all(&a.out)?;
    if a.out.join("training.json").exists() || a.out.join("epoch-001.bpk").exists() {
        return Err("use a new training directory".into());
    }
    let mut optimizer = AdamWConfig::new().with_weight_decay(1e-4).init();
    let mut log = Vec::new();
    for epoch in 1..=a.epochs {
        let start = Instant::now();
        let seed = a.seed.wrapping_add(epoch as u64);
        shuffle_deterministic(&mut ids, seed);
        let lr = a.lr
            * (0.55 + 0.45 * (std::f64::consts::PI * (epoch - 1) as f64 / a.epochs as f64).cos());
        let mut sum = 0.;
        for chunk in ids.chunks(a.batch) {
            let guide = raster(chunk, &coarse);
            let input = raster(chunk, &source);
            let truth = raster(chunk, &labels);
            let y = if let Some(count) = a.trajectory {
                // No teacher pixels enter the chain, even at intermediate levels.
                // Leave all DDIM steps on the tape and train the deployed output.
                let z = initial_state(
                    &source,
                    chunk,
                    seed,
                    a.train_temperature.unwrap_or(1.),
                    &device,
                );
                sample(&model, guide, input, z, count)
            } else if direct {
                let state = Tensor::<4>::zeros(guide.dims(), &device);
                denoise(&model, &guide, &input, state, &vec![LEVELS; chunk.len()])
            } else {
                let t = levels(chunk, seed);
                let noise =
                    Tensor::<4>::random(guide.dims(), Distribution::Normal(0., 1.), &device);
                let z = corrupt(truth.clone() - guide.clone(), noise, &t);
                denoise(&model, &guide, &input, z, &t)
            };
            let error = y.clone() - truth.clone();
            let loss = (error.clone().powf_scalar(2.) + error.clone().abs() * 0.02).mean()
                + reduction_loss(error.clone()) * 0.30
                + gradient_loss(error) * 0.04
                + extrema_loss(y, truth) * 0.04;
            let value = loss.clone().into_scalar::<f32>();
            if !value.is_finite() {
                return Err("nonfinite loss".into());
            }
            let grads = GradientsParams::from_grads(loss.backward(), &model);
            model = optimizer.step(lr, model, grads);
            sum += value * chunk.len() as f32;
        }
        let tmp = a.out.join("pending.bpk");
        save_module_bpk(&model.valid(), &tmp)?;
        fs::rename(tmp, a.out.join(format!("epoch-{epoch:03}.bpk")))?;
        let method = if direct { "direct" } else { "diffusion" };
        let mut info = json!({"method":method,"epoch":epoch,"pairs":n,"lr":lr,"loss":sum/n as f32,"seed":a.seed,"seconds":start.elapsed().as_secs_f64(),"batch":a.batch,"wide":a.wide,"levels":LEVELS,"std":STD,"device":a.device,"input":a.input,"guide":a.guide,"target":path,"initial":a.initial});
        if let Some(count) = a.trajectory {
            info["trajectory"] = json!(count);
            info["train_temperature"] = json!(a.train_temperature.unwrap_or(1.));
        }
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
    fn final_noise_has_no_target_and_reverse_preserves_clean_residual() {
        let device = Device::flex();
        let x = Tensor::<4>::ones([2, 1, 8, 8], &device) * 0.35;
        let noise = Tensor::<4>::ones([2, 1, 8, 8], &device) * -0.72;
        let z = corrupt(x.clone(), noise.clone(), &[LEVELS, LEVELS]);
        let other = corrupt(-x.clone(), noise, &[LEVELS, LEVELS]);
        assert_eq!(z.clone().into_data(), other.into_data());
        let mut state = z;
        for t in (1..=LEVELS).rev() {
            state = previous(state, x.clone(), t, t - 1);
            let (a, b) = level(t - 1);
            let error = (state.clone() - (x.clone() * a - 0.72 * b))
                .abs()
                .max()
                .into_scalar::<f32>();
            assert!(error < 1e-5);
        }
    }

    #[test]
    fn denoising_levels_are_bounded_and_use_different_times_in_one_batch() {
        let ids: Vec<_> = (0..1024).collect();
        let steps = levels(&ids, 133);
        assert!(steps.iter().all(|&n| (1..=LEVELS).contains(&n)));
        assert!((1..=LEVELS).all(|n| steps.contains(&n)));
        assert_ne!(steps, levels(&ids, 134));
        assert_eq!(steps, levels(&ids, 133));
    }

    #[test]
    fn sampling_field_is_independent_of_batch_order() {
        let device = Device::flex();
        let mut input = vec![0; 2 * PIXELS];
        input[4] = 255;
        let field = |ids: &[usize], seed| {
            initial_state(&input, ids, seed, 1., &device)
                .into_data()
                .try_to_vec::<f32>()
                .unwrap()
        };
        let both = field(&[0, 1], 133);
        let single = field(&[1], 133);
        assert_eq!(&both[PIXELS..], &single);
        assert_ne!(&both[..PIXELS], &single);
        assert_ne!(single, field(&[1], 134));
        let var = single.iter().map(|x| x * x).sum::<f32>() / PIXELS as f32;
        assert!((var - STD * STD).abs() < 0.01);
    }

    #[test]
    fn path_requires_a_checkpoint_and_target_and_a_valid_diffusion_schedule() {
        let cmd = [
            "glyph_diffusion",
            "--input",
            "x",
            "--guide",
            "y",
            "--out",
            "z",
            "--trajectory",
            "4",
        ];
        assert!(Args::try_parse_from(cmd).is_err());
        assert!(Args::try_parse_from(cmd.into_iter().chain(["--target", "label"])).is_err());
        assert!(Args::try_parse_from(cmd.into_iter().chain(["--initial", "net"])).is_err());
        assert!(
            Args::try_parse_from(
                cmd.into_iter()
                    .chain(["--initial", "net", "--target", "label"])
            )
            .is_ok()
        );
        for n in [0, 3, 9] {
            assert!(!valid_path(false, Some(n), None));
        }
        assert!(!valid_path(true, Some(1), Some(0.)));
        assert!(!valid_path(false, None, Some(1.)));
        assert!(!valid_path(false, Some(2), Some(f32::NAN)));
        assert!(valid_path(false, Some(4), Some(0.)));
    }

    #[test]
    fn path_loss_reaches_the_input_through_all_four_evaluations() {
        let dev = Device::flex().autodiff();
        dev.seed(84);
        let model = Detail::new(4, false, true, &dev);
        let guide = Tensor::<4>::zeros([1, 1, 32, 32], &dev);
        let state = guide.clone().require_grad();
        let y = sample(&model, guide.clone(), guide, state.clone(), 4);
        let grads = y.mean().backward();
        let gradient = state
            .grad(&grads)
            .unwrap()
            .into_data()
            .try_to_vec::<f32>()
            .unwrap();
        assert!(gradient.iter().all(|v| v.is_finite()));
        assert!(gradient.iter().any(|v| v.abs() > 1e-12));
    }

    #[test]
    fn two_steps_reconstruct_an_em_with_one_mask_per_input() {
        let dev = Device::flex();
        let guide = Tensor::<4>::zeros([2, 1, 32, 32], &dev);
        let model = Detail::new(4, false, true, &dev);
        let y = sample(&model, guide.clone(), guide.clone(), guide, 2);
        assert_eq!(y.dims(), [2, 1, 32, 32]);
        assert!(
            y.into_data()
                .try_to_vec::<f32>()
                .unwrap()
                .iter()
                .all(|v| (0.0..=1.).contains(v))
        );
    }
}
