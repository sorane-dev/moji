//! Shared 48×48 paired-patch network and checkpoint runner.
//! Input channels 3 and 7 are the reference at two sampling scales.
use burn::{
    nn::{
        Dropout, DropoutConfig, Linear, LinearConfig, PaddingConfig2d,
        conv::{Conv2d, Conv2dConfig},
    },
    optim::{AdamWConfig, GradientsParams},
    prelude::*,
    tensor::activation::gelu,
};
use clap::{Parser, ValueEnum};
use moji_kage_ai::neural::{
    dataset::shuffle_deterministic, load_module_bpk, resolve_burn_device, save_module_bpk,
};
use serde_json::json;
use std::{fs, path::PathBuf, time::Instant};

const SIDE: usize = 48;
const AREA: usize = SIDE * SIDE;
const CHANNELS: usize = 8;
const RECORD: usize = AREA * CHANNELS;

#[derive(ValueEnum, Clone, Copy, Debug, PartialEq, Eq)]
enum View {
    Guide,
    Context,
    Paired,
}

#[derive(Parser)]
struct Options {
    #[arg(long)]
    input: PathBuf,
    /// Indexed records with task-specific targets. Required only for training.
    #[arg(long)]
    labels: Option<PathBuf>,
    #[arg(long)]
    initial: Option<PathBuf>,
    #[arg(long)]
    out: PathBuf,
    #[arg(long,value_enum,default_value_t=View::Paired)]
    view: View,
    #[arg(long, default_value = "wgpu")]
    device: String,
    #[arg(long, default_value_t = 128)]
    batch: usize,
    #[arg(long, default_value_t = 13)]
    epochs: usize,
    #[arg(long, default_value_t = 0.0014)]
    lr: f64,
    #[arg(long, default_value_t = 538113)]
    seed: u64,
}

#[derive(Module, Debug)]
struct Choice {
    entry: Conv2d,
    down: Conv2d,
    local: Conv2d,
    global: Conv2d,
    reduce: Conv2d,
    hidden: Linear,
    dropout: Dropout,
    output: Linear,
}
impl Choice {
    fn new(device: &Device, outputs: usize) -> Self {
        let conv = |a, b, stride, k| {
            Conv2dConfig::new([a, b], [k, k])
                .with_stride([stride; 2])
                .with_padding(PaddingConfig2d::Same)
                .init(device)
        };
        Self {
            entry: conv(4 * CHANNELS, 32, 1, 3),
            down: conv(32, 48, 2, 3),
            local: conv(48, 48, 1, 3),
            global: conv(48, 64, 2, 3),
            reduce: conv(64, 16, 1, 1),
            hidden: LinearConfig::new(16 * 6 * 6, 64).init(device),
            dropout: DropoutConfig::new(0.12).init(),
            output: LinearConfig::new(64, outputs).init(device),
        }
    }
    fn forward(&self, input: Tensor<4>) -> Tensor<2> {
        let count = input.dims()[0];
        // Preserve subpixel phase before the first spatial convolution.
        let packed = input
            .reshape([count, CHANNELS, 24, 2, 24, 2])
            .permute([0, 1, 3, 5, 2, 4])
            .reshape([count, CHANNELS * 4, 24, 24]);
        let x = gelu(self.entry.forward(packed));
        let x = gelu(self.down.forward(x));
        let x = gelu(self.local.forward(x.clone()) + x);
        let x = gelu(self.global.forward(x));
        let x = gelu(self.reduce.forward(x)).reshape([count, 16 * 6 * 6]);
        let x = gelu(self.hidden.forward(x));
        self.output.forward(self.dropout.forward(x))
    }
}

fn inputs(data: &[u8], ids: &[usize], view: View, device: &Device) -> Tensor<4> {
    let mut buffer = Vec::with_capacity(ids.len() * RECORD);
    for &id in ids {
        let tile = &data[id * RECORD..(id + 1) * RECORD];
        for (j, a) in tile.as_chunks::<AREA>().0.iter().enumerate() {
            let reference = j % 4 == 3;
            if (reference && view == View::Context) || (!reference && view == View::Guide) {
                buffer.resize(buffer.len() + AREA, 0f32);
            } else {
                buffer.extend(a.iter().map(|&x| x as f32 / 255.));
            }
        }
    }
    Tensor::<1>::from_floats(buffer.as_slice(), device).reshape([ids.len(), CHANNELS, SIDE, SIDE])
}

type LabelReader<T> = fn(&str, usize) -> Result<Vec<(usize, T)>, String>;

pub fn run<T: Copy>(
    outputs: usize,
    labels: LabelReader<T>,
    objective: fn(Tensor<2>, &[T], &Device) -> Tensor<1>,
) -> Result<(), Box<dyn std::error::Error>> {
    let o = Options::parse();
    if !matches!(o.device.as_str(), "flex" | "wgpu")
        || o.epochs == 0
        || o.batch == 0
        || !(0.0..=0.1).contains(&o.lr)
        || o.lr == 0.
    {
        return Err("invalid training configuration".into());
    }
    let device = resolve_burn_device(&o.device);
    if o.device == "wgpu" && device == Device::flex() {
        return Err("expected a GPU build".into());
    }
    device.seed(o.seed);
    let device = if o.labels.is_some() {
        device.autodiff()
    } else {
        device
    };
    let bytes = fs::read(&o.input)?;
    if bytes.is_empty() || !bytes.len().is_multiple_of(RECORD) {
        return Err("invalid patch archive".into());
    }
    let n = bytes.len() / RECORD;
    let mut model = Choice::new(&device, outputs);
    if let Some(path) = &o.initial {
        load_module_bpk(&mut model, path)?;
    }
    let Some(path) = &o.labels else {
        if o.initial.is_none() {
            return Err("inference requires --initial".into());
        }
        let mut output = Vec::with_capacity(n * outputs * 4);
        let ids: Vec<_> = (0..n).collect();
        for chunk in ids.chunks(o.batch) {
            let y = model.forward(inputs(&bytes, chunk, o.view, &device));
            for v in y.into_data().try_to_vec::<f32>()? {
                if !v.is_finite() {
                    return Err("nonfinite logits".into());
                }
                output.extend(v.to_le_bytes());
            }
        }
        fs::write(o.out, output)?;
        return Ok(());
    };
    let data = labels(&fs::read_to_string(path)?, n)?;
    let mut order: Vec<_> = (0..data.len()).collect();
    fs::create_dir_all(&o.out)?;
    if o.out.join("training.json").exists() {
        return Err("output in use".into());
    }
    let mut opt = AdamWConfig::new().with_weight_decay(0.0002).init();
    let mut history = Vec::new();
    for epoch in 1..=o.epochs {
        let start = Instant::now();
        shuffle_deterministic(&mut order, o.seed + epoch as u64);
        let lr = o.lr
            * (0.55 + 0.45 * (std::f64::consts::PI * (epoch - 1) as f64 / o.epochs as f64).cos());
        let mut total = 0.;
        for chunk in order.chunks(o.batch) {
            let (selection, targets): (Vec<_>, Vec<_>) = chunk.iter().map(|&row| data[row]).unzip();
            let y = model.forward(inputs(&bytes, &selection, o.view, &device));
            let loss = objective(y, &targets, &device);
            let scalar = loss.clone().into_scalar::<f32>();
            if !scalar.is_finite() {
                return Err("nonfinite loss".into());
            }
            total += scalar as f64 * chunk.len() as f64;
            let grads = GradientsParams::from_grads(loss.backward(), &model);
            model = opt.step(lr, model, grads);
        }
        let tmp = o.out.join("pending.bpk");
        save_module_bpk(&model.valid(), &tmp)?;
        fs::rename(tmp, o.out.join(format!("epoch-{epoch:03}.bpk")))?;
        let seconds = start.elapsed().as_secs_f64();
        let entry = json!({"input":o.input,"labels":o.labels,"n":order.len(),"seed":o.seed,
            "view":format!("{:?}",o.view).to_lowercase(),"initial":o.initial,"epoch":epoch,
            "batch":o.batch,"device":o.device,"lr":lr,"seconds":seconds,"loss":total/order.len() as f64});
        println!("{entry}");
        history.push(entry);
        let temp = o.out.join("training.tmp");
        fs::write(&temp, serde_json::to_vec_pretty(&history)?)?;
        fs::rename(temp, o.out.join("training.json"))?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn independent_control_views() {
        let device = Device::flex();
        let data = vec![255u8; RECORD * 2];
        for (mode, total) in [(View::Guide, 2), (View::Paired, 8), (View::Context, 6)] {
            let x = inputs(&data, &[1], mode, &device);
            assert_eq!(x.sum().into_scalar::<f32>(), (AREA * total) as f32);
        }
    }
}
