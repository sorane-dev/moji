//! Small U-Net for paired style transfer. Input/output are batches of square grayscale masks.
//! Keep the test set away from the optimizer. Selection uses the separate OTF evaluator.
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
use std::{
    fs,
    io::{Read, Seek, SeekFrom},
    path::PathBuf,
    time::Instant,
};

#[path = "glyph_transfer/detail.rs"]
mod detail;

trait Predictor: Module {
    fn forward(&self, input: Tensor<4>) -> Tensor<4>;
}

fn unpack<const FACTOR: usize>(x: Tensor<4>) -> Tensor<4> {
    let [b, c, h, w] = x.dims();
    let channels = c / (FACTOR * FACTOR);
    x.reshape([b, channels, FACTOR, FACTOR, h, w])
        .permute([0, 1, 4, 2, 5, 3])
        .reshape([b, channels, h * FACTOR, w * FACTOR])
}

#[derive(Parser)]
struct Args {
    #[arg(long)]
    input: PathBuf,
    /// Omit for inference.
    #[arg(long)]
    target: Option<PathBuf>,
    #[arg(long)]
    initial: Option<PathBuf>,
    #[arg(long)]
    out: PathBuf,
    #[arg(long, default_value = "wgpu")]
    device: String,
    #[arg(long, default_value_t = 64)]
    batch: usize,
    #[arg(long, default_value_t = 6)]
    epochs: usize,
    #[arg(long, default_value_t = 0.002)]
    lr: f64,
    #[arg(long, default_value_t = 133)]
    seed: u64,
    #[arg(long)]
    limit: Option<usize>,
    /// Use an independent block of the training pool after fitting a coarse predictor.
    #[arg(long, default_value_t = 0)]
    offset: usize,
    /// Extra supervision on faint strokes and boundaries using coverage error.
    #[arg(long, default_value_t = 0.0)]
    coverage: f32,
    /// Use the half-resolution residual U-Net.
    #[arg(long)]
    detail: bool,
    /// Higher channel count at each scale. Requires checkpoints with matching widths.
    #[arg(long, requires = "detail")]
    wide: bool,
    /// Preserve the full 256px field of view by packing 4x4 subpixels.
    #[arg(long, requires = "detail")]
    quad: bool,
    #[arg(long, default_value_t = 128)]
    size: usize,
    /// Sample deterministic square crops during training.
    #[arg(long, requires = "target")]
    crop: Option<usize>,
    /// Rotate through the four corners and one random crop every five epochs.
    #[arg(long, requires = "crop")]
    balanced: bool,
    /// Matching second image, such as a reference font for residual correction.
    #[arg(long, requires = "detail")]
    guide: Option<PathBuf>,
    /// Map of additional per-pixel loss weights, one byte per pixel.
    #[arg(long, requires = "target")]
    emphasis: Option<PathBuf>,
    #[arg(long, requires = "emphasis", default_value_t = 3.0)]
    boost: f32,
    /// L1 error of the horizontal and vertical coverage differences.
    #[arg(long, requires = "target", default_value_t = 0.0)]
    edge: f32,
    /// Penalize lost dark and light extrema within each 4x4 tile.
    #[arg(long, requires = "target", default_value_t = 0.0)]
    extrema: f32,
    /// Penalize imbalanced ink coverage at two smaller pixel sizes.
    #[arg(long, requires = "target", default_value_t = 0.0)]
    reduction: f32,
}

#[derive(Module, Debug)]
struct Transfer {
    entry: Conv2d,
    down: Conv2d,
    hidden: Conv2d,
    up: Conv2d,
    merge: Conv2d,
    exit: Conv2d,
}

impl Transfer {
    fn new(device: &Device) -> Self {
        let conv = |a, b, stride, k| {
            Conv2dConfig::new([a, b], [k, k])
                .with_stride([stride; 2])
                .with_padding(PaddingConfig2d::Same)
                .init(device)
        };
        Self {
            entry: conv(16, 32, 1, 3),
            down: conv(32, 64, 2, 3),
            hidden: conv(64, 64, 1, 3),
            up: conv(64, 128, 1, 1),
            merge: conv(64, 48, 1, 3),
            exit: conv(48, 16, 1, 3),
        }
    }
}

impl Predictor for Transfer {
    fn forward(&self, input: Tensor<4>) -> Tensor<4> {
        let skip = gelu(self.entry.forward(input.clone()));
        let low = gelu(self.down.forward(skip.clone()));
        let low = gelu(self.hidden.forward(low.clone()) + low);
        let high = unpack::<2>(self.up.forward(low));
        let merged = gelu(self.merge.forward(Tensor::cat(vec![skip, high], 1)));
        sigmoid(self.exit.forward(merged) + (input - 0.5) * 6.0)
    }
}

fn pack(raw: Tensor<4>, factor: usize) -> Tensor<4> {
    let [b, c, h, w] = raw.dims();
    raw.reshape([b, c, h / factor, factor, w / factor, factor])
        .permute([0, 1, 3, 5, 2, 4])
        .reshape([b, c * factor * factor, h / factor, w / factor])
}

struct Batch<'a> {
    ids: &'a [usize],
    size: usize,
    crop: usize,
    seed: u64,
    balanced: bool,
}

fn crop_position(id: usize, seed: u64, travel: usize, balanced: bool) -> (usize, usize) {
    if balanced {
        // Uniform random origins almost never show the corners of the em.
        let position = (seed % 5 + (id % 5) as u64) % 5;
        if position < 4 {
            return (
                (position as usize & 1) * travel,
                (position as usize >> 1) * travel,
            );
        }
    }
    let mut state = (id as u64).wrapping_add(seed.wrapping_mul(0x9e3779b97f4a7c15));
    state = (state ^ (state >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
    state = (state ^ (state >> 27)).wrapping_mul(0x94d049bb133111eb);
    let range = travel + 1;
    (state as usize % range, (state >> 32) as usize % range)
}

impl Batch<'_> {
    fn tensor(&self, images: &[&[u8]], device: &Device) -> Tensor<4> {
        let Self {
            size: s, crop: c, ..
        } = *self;
        let mut buf = Vec::with_capacity(self.ids.len() * images.len() * c * c);
        for &id in self.ids {
            let (dx, dy) = crop_position(id, self.seed, s - c, self.balanced);
            for image in images {
                for y in dy..dy + c {
                    let start = (id * s + y) * s + dx;
                    buf.extend(image[start..start + c].iter().map(|&v| f32::from(v) / 255.));
                }
            }
        }
        Tensor::<1>::from_floats(buf.as_slice(), device).reshape([
            self.ids.len(),
            images.len(),
            c,
            c,
        ])
    }
}

fn gradient_loss(error: Tensor<4>) -> Tensor<1> {
    let [b, c, h, w] = error.dims();
    let mut dx = error.clone().slice([0..b, 0..c, 0..h, 1..w]);
    dx = dx - error.clone().slice([0..b, 0..c, 0..h, 0..w - 1]);
    let dy =
        error.clone().slice([0..b, 0..c, 1..h, 0..w]) - error.slice([0..b, 0..c, 0..h - 1, 0..w]);
    (dx.abs().mean() + dy.abs().mean()) * 0.5
}

fn extrema_loss(pred: Tensor<4>, truth: Tensor<4>) -> Tensor<1> {
    let p = pack(pred, 4);
    let t = pack(truth, 4);
    let bright = p.clone().max_dim(1) - t.clone().max_dim(1);
    let dark = p.min_dim(1) - t.min_dim(1);
    (bright.powf_scalar(2.) + dark.powf_scalar(2.)).mean() * 0.5
}

fn reduction_loss(error: Tensor<4>) -> Tensor<1> {
    let local = pack(error.clone(), 2).mean_dim(1);
    let small = pack(error, 4).mean_dim(1);
    local.powf_scalar(2.).mean() + small.powf_scalar(2.).mean()
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let a = Args::parse();
    if !(8..=1024).contains(&a.size)
        || !a.size.is_multiple_of(8)
        || (a.quad && !a.crop.unwrap_or(a.size).is_multiple_of(16))
        || a.crop
            .is_some_and(|c| c < 8 || c > a.size || !c.is_multiple_of(8))
        || a.batch == 0
        || a.epochs == 0
        || !a.lr.is_finite()
        || a.lr <= 0.
        || [a.edge, a.boost, a.coverage, a.extrema, a.reduction]
            .iter()
            .any(|x| !x.is_finite() || *x < 0.)
    {
        return Err("invalid raster size, crop or training parameters".into());
    }
    if !matches!(a.device.as_str(), "wgpu" | "flex") {
        return Err("expected wgpu or flex".into());
    }
    let device = resolve_burn_device(&a.device);
    if a.device == "wgpu" && device == Device::flex() {
        return Err("build with moji-kage-ai/wgpu".into());
    }
    device.seed(a.seed);
    let device = if a.target.is_some() {
        device.autodiff()
    } else {
        device
    };
    if a.detail {
        let model =
            detail::Detail::new(1 + usize::from(a.guide.is_some()), a.wide, a.quad, &device);
        run(a, device, model)
    } else {
        let model = Transfer::new(&device);
        run(a, device, model)
    }
}

fn run<M: Predictor>(
    a: Args,
    device: Device,
    mut model: M,
) -> Result<(), Box<dyn std::error::Error>> {
    let pixels = a.size * a.size;
    let packing = if a.detail && !a.quad { 2 } else { 4 };
    let bytes = usize::try_from(fs::metadata(&a.input)?.len())?;
    let available = (bytes / pixels).saturating_sub(a.offset);
    let n = a.limit.unwrap_or(available);
    if n == 0 || n > available || !bytes.is_multiple_of(pixels) {
        return Err("empty or incomplete image batch".into());
    }
    let read = |path: &PathBuf| -> std::io::Result<Vec<u8>> {
        let mut file = fs::File::open(path)?;
        if file.metadata()?.len() != bytes as u64 {
            return Err(std::io::Error::other("unpaired raster file"));
        }
        file.seek(SeekFrom::Start((a.offset * pixels) as u64))?;
        let mut v = vec![0; n * pixels];
        file.read_exact(&mut v)?;
        Ok(v)
    };
    let raw = read(&a.input)?;
    let guide = a.guide.as_ref().map(read).transpose()?;
    let mut inputs = vec![raw.as_slice()];
    if let Some(g) = &guide {
        inputs.push(g.as_slice());
    }
    if let Some(path) = &a.initial {
        load_module_bpk(&mut model, path)?;
    }
    let mut ids: Vec<_> = (0..n).collect();
    let Some(target) = &a.target else {
        if a.initial.is_none() {
            return Err("inference needs --initial".into());
        }
        let mut result = Vec::with_capacity(n * pixels);
        for chunk in ids.chunks(a.batch) {
            let batch = Batch {
                ids: chunk,
                size: a.size,
                crop: a.size,
                seed: 0,
                balanced: false,
            };
            let y = model.forward(pack(batch.tensor(&inputs, &device), packing));
            let y = if packing == 2 {
                unpack::<2>(y)
            } else {
                unpack::<4>(y)
            };
            let data = y.into_data().try_to_vec::<f32>()?;
            if data.iter().any(|v| !v.is_finite()) {
                return Err("nonfinite inference".into());
            }
            result.extend(data.iter().map(|v| (v * 255.).round() as u8));
        }
        fs::write(&a.out, result)?;
        return Ok(());
    };
    let labels = read(target)?;
    let weights = a.emphasis.as_ref().map(read).transpose()?;
    fs::create_dir_all(&a.out)?;
    let mut optimizer = AdamWConfig::new().with_weight_decay(1e-4).init();
    let mut log = Vec::new();
    for epoch in 1..=a.epochs {
        let start = Instant::now();
        shuffle_deterministic(&mut ids, a.seed + epoch as u64);
        let lr = a.lr
            * (0.55 + 0.45 * (std::f64::consts::PI * (epoch - 1) as f64 / a.epochs as f64).cos());
        let mut sum = 0.;
        for chunk in ids.chunks(a.batch) {
            let batch = Batch {
                ids: chunk,
                size: a.size,
                crop: a.crop.unwrap_or(a.size),
                seed: a.seed + epoch as u64,
                balanced: a.balanced,
            };
            let input = pack(batch.tensor(&inputs, &device), packing);
            let y = model.forward(input);
            let y = if packing == 2 {
                unpack::<2>(y)
            } else {
                unpack::<4>(y)
            };
            let truth = batch.tensor(&[&labels], &device);
            let error = y.clone() - truth.clone();
            let mut pixel = error.clone().powf_scalar(2.);
            if a.coverage > 0. {
                pixel = pixel + error.clone().abs() * a.coverage;
            }
            if let Some(mask) = &weights {
                pixel = pixel * (batch.tensor(&[mask], &device) * a.boost + 1.);
            }
            let mut loss = pixel.mean();
            if a.reduction > 0. {
                loss = loss + reduction_loss(error.clone()) * a.reduction;
            }
            if a.edge > 0. {
                loss = loss + gradient_loss(error) * a.edge;
            }
            if a.extrema > 0. {
                loss = loss + extrema_loss(y, truth) * a.extrema;
            }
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
        let elapsed = start.elapsed().as_secs_f64();
        let entry = json!({"epoch":epoch,"loss":sum/n as f32,"lr":lr,"seconds":elapsed,"pairs_per_sec":n as f64/elapsed,
            "batch":a.batch,"device":a.device,"pairs":n,"seed":a.seed,"coverage":a.coverage,
            "size":a.size, "crop":a.crop,"detail":a.detail,"boost":a.boost,"edge":a.edge,
            "wide":a.wide,"extrema":a.extrema,"offset":a.offset,
            "quad":a.quad,"reduction":a.reduction,
            "balanced":a.balanced,
            "initial":a.initial,"input":a.input,"target":a.target,"emphasis":a.emphasis,"guide":a.guide});
        println!("{entry}");
        log.push(entry);
        let tmp = a.out.join("training.json.tmp");
        fs::write(&tmp, serde_json::to_vec_pretty(&log)?)?;
        fs::rename(tmp, a.out.join("training.json"))?;
    }
    Ok(())
}

#[test]
fn multiscale_coverage_penalizes_lost_ink() {
    let device = Device::flex();
    let even = Tensor::<4>::ones([1, 1, 8, 8], &device);
    assert_eq!(reduction_loss(even).into_scalar::<f32>(), 2.);
    let balanced =
        Tensor::<1>::from_floats([1., -1.].repeat(32).as_slice(), &device).reshape([1, 1, 8, 8]);
    assert_eq!(reduction_loss(balanced).into_scalar::<f32>(), 0.);
}

#[test]
fn full_field_has_a_single_output_with_guide() {
    let device = Device::flex();
    let net = detail::Detail::new(2, false, true, &device);
    let input = Tensor::<4>::zeros([1, 2, 32, 32], &device);
    assert_eq!(
        unpack::<4>(net.forward(pack(input, 4))).dims(),
        [1, 1, 32, 32]
    );
}

#[test]
fn pack_is_bijective() {
    let device = Device::flex();
    let x = Tensor::<1>::from_floats(
        (0..128).map(|i| i as f32).collect::<Vec<_>>().as_slice(),
        &device,
    )
    .reshape([1, 2, 8, 8]);
    for result in [
        unpack::<2>(pack(x.clone(), 2)),
        unpack::<4>(pack(x.clone(), 4)),
    ] {
        assert_eq!(result.into_data(), x.clone().into_data());
    }
}

#[test]
fn crops_keep_input_and_teacher_in_register() {
    let device = Device::flex();
    let a: Vec<_> = (0..=255u8).collect();
    let b: Vec<_> = a.iter().map(|v| 255 - v).collect();
    let batch = Batch {
        ids: &[0],
        size: 16,
        crop: 8,
        seed: 133,
        balanced: false,
    };
    let paired = batch.tensor(&[&a, &b], &device);
    let data = paired.into_data().try_to_vec::<f32>().unwrap();
    assert_eq!(data.len(), 128);
    assert!(
        data[..64]
            .iter()
            .zip(&data[64..])
            .all(|(x, y)| (x + y - 1.).abs() < 1e-6)
    );
    assert_eq!(
        &data[64..],
        batch
            .tensor(&[&b], &device)
            .into_data()
            .try_to_vec::<f32>()
            .unwrap()
    );
}

#[test]
fn structure_losses_respond_to_holes_and_thin_strokes() {
    let device = Device::flex();
    let mut ink = [1f32; 64];
    ink[1] = 0.;
    let solid = Tensor::<4>::ones([1, 1, 8, 8], &device);
    let hole = Tensor::<1>::from_floats(ink.as_slice(), &device).reshape([1, 1, 8, 8]);
    assert_eq!(gradient_loss(solid.clone()).into_scalar::<f32>(), 0.);
    assert!(gradient_loss(hole.clone()).into_scalar::<f32>() > 0.);
    assert_eq!(
        extrema_loss(hole.clone(), hole.clone()).into_scalar::<f32>(),
        0.
    );
    let missed_hole = extrema_loss(solid.clone(), hole.clone()).into_scalar::<f32>();
    let missed_dot = extrema_loss(solid.clone() * 0., solid - hole).into_scalar::<f32>();
    assert!(missed_hole > 0.);
    assert_eq!(missed_hole, missed_dot);
}

#[test]
fn balanced_patches_include_every_em_corner() {
    for id in 0..15 {
        let positions: Vec<_> = (134..139)
            .map(|seed| crop_position(id, seed, 128, true))
            .collect();
        for p in [(0, 0), (0, 128), (128, 0), (128, 128)] {
            assert!(positions.contains(&p));
        }
        assert!(positions.iter().all(|&(x, y)| x <= 128 && y <= 128));
        assert_eq!(crop_position(id, 134, 0, true), (0, 0));
    }
}
