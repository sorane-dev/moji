//! Endpoint likelihood from a full-em image strip and the opposite endpoint.
//!
//! A row has the reference and a rendered stroke-free context. Queries have
//! four fields: strip index, axis, reversal, known opposite endpoint in KAGE
//! units. Hold back the unknown endpoint, terminal styles and glyph identity.
//! Predict both directions with one orientation-normalized convolutional head.
use burn::{
    nn::{
        PaddingConfig2d,
        conv::{Conv2d, Conv2dConfig},
    },
    optim::{AdamWConfig, GradientsParams},
    prelude::*,
    tensor::activation::{gelu, log_sigmoid, log_softmax},
};
use clap::{Parser, ValueEnum};
use moji_kage_ai::neural::{
    dataset::shuffle_deterministic, load_module_bpk, resolve_burn_device, save_module_bpk,
};
use serde_json::json;
use std::{fs, path::PathBuf, time::Instant};

const LENGTH: usize = 256;
const WIDTH: usize = 32;
const RECORD: usize = LENGTH * WIDTH * 2;
const GROUP: usize = 4;
const COUNT: usize = LENGTH / GROUP;
const PLANES: usize = 72;
const EM: f32 = 200.;
const SCALE: f32 = LENGTH as f32 / EM;

#[derive(Clone, Copy, Debug, ValueEnum, PartialEq, Eq)]
enum View {
    Paired,
    Guide,
    Context,
}

#[derive(Parser)]
struct Options {
    #[arg(long)]
    input: PathBuf,
    #[arg(long)]
    queries: PathBuf,
    /// One unknown endpoint per query, only during training.
    #[arg(long, conflicts_with = "initial")]
    labels: Option<PathBuf>,
    #[arg(long, required_unless_present = "labels")]
    initial: Option<PathBuf>,
    #[arg(long)]
    out: PathBuf,
    #[arg(long,value_enum,default_value_t=View::Paired)]
    view: View,
    #[arg(long, default_value = "wgpu")]
    device: String,
    #[arg(long, default_value_t = 224)]
    batch: usize,
    #[arg(long, default_value_t = 12)]
    epochs: usize,
    #[arg(long, default_value_t = 0.0012)]
    lr: f64,
    #[arg(long, default_value_t = 826043)]
    seed: u64,
}

#[derive(Debug, Clone, Copy)]
struct Query {
    strip: usize,
    vertical: bool,
    reverse: bool,
    anchor: f32,
}

fn read_queries(raw: &str, n: usize) -> Result<Vec<Query>, String> {
    let mut queries = vec![];
    for line in raw.lines() {
        let data: Vec<_> = line.split_whitespace().collect();
        let [id, axis, direction, at] = data.as_slice() else {
            return Err("expected four fields".into());
        };
        let strip = id.parse::<usize>().map_err(|_| "invalid strip")?;
        let mut anchor = at.parse::<f32>().map_err(|_| "invalid opposite endpoint")?;
        if strip >= n
            || !matches!(*axis, "0" | "1")
            || !matches!(*direction, "0" | "1")
            || !(0.0..=EM).contains(&anchor)
        {
            return Err("invalid endpoint query".into());
        }
        let reverse = *direction == "1";
        if reverse {
            anchor = EM - anchor;
        }
        queries.push(Query {
            strip,
            vertical: *axis == "1",
            reverse,
            anchor: anchor * SCALE,
        });
    }
    if queries.is_empty() {
        return Err("empty query list".into());
    }
    Ok(queries)
}

fn read_labels(queries: &[Query], raw: &str) -> Result<Vec<f32>, String> {
    if raw.lines().count() != queries.len() {
        return Err("different query and endpoint counts".into());
    }
    let mut values = Vec::with_capacity(queries.len());
    for (line, q) in raw.lines().zip(queries) {
        let v = line.trim().parse::<f32>().map_err(|_| "invalid endpoint")?;
        let point = if q.reverse { EM - v } else { v } * SCALE;
        if !(0.0..=EM).contains(&v) || point <= q.anchor {
            return Err("invalid stroke length".into());
        }
        values.push(point);
    }
    Ok(values)
}

fn encode(tile: &[u8], q: Query, view: View, x: &mut [f32]) {
    // Average transverse neighbourhoods but keep every longitudinal phase.
    for channel in 0..2 {
        if (channel == 0 && view == View::Context) || (channel == 1 && view == View::Guide) {
            continue;
        }
        for band in 0..WIDTH / 4 {
            let src = &tile[(channel * WIDTH + 4 * band) * LENGTH..];
            let start = (channel * (WIDTH / 4) + band) * LENGTH;
            for t in 0..LENGTH {
                let j = if q.reverse { LENGTH - 1 - t } else { t };
                let value = u16::from(src[j])
                    + u16::from(src[j + LENGTH])
                    + u16::from(src[j + 2 * LENGTH])
                    + u16::from(src[j + 3 * LENGTH]);
                x[start + (t % GROUP) * COUNT + t / GROUP] = value as f32 / (4. * 255.);
            }
        }
    }
    for j in 0..COUNT {
        let delta = (j as f32 + 0.5) * GROUP as f32 - q.anchor;
        let info = [
            if q.vertical { 1. } else { -1. },
            if q.reverse { 1. } else { -1. },
            delta / LENGTH as f32,
            (delta / 24.).clamp(-1., 1.),
            (delta / 5.).clamp(-1., 1.),
            (1. - delta.abs() / 8.).max(0.),
            (1. - delta.abs() / 32.).max(0.),
            1.,
        ];
        for (k, v) in info.into_iter().enumerate() {
            x[(64 + k) * COUNT + j] = v;
        }
    }
}

fn input(data: &[u8], queries: &[Query], idx: &[usize], view: View, device: &Device) -> Tensor<4> {
    let mut buffer = vec![0.; idx.len() * PLANES * COUNT];
    for (&i, chunk) in idx
        .iter()
        .zip(buffer.as_chunks_mut::<{ PLANES * COUNT }>().0.iter_mut())
    {
        let q = queries[i];
        encode(
            &data[q.strip * RECORD..(q.strip + 1) * RECORD],
            q,
            view,
            chunk,
        );
    }
    Tensor::<1>::from_floats(buffer.as_slice(), device).reshape([idx.len(), PLANES, 1, COUNT])
}

fn truth(start: f32, end: f32, heat: &mut [f32], signed: &mut [f32]) {
    let mut mass = 0.;
    for j in 0..LENGTH {
        let u = j as f32 + 0.5;
        let w = (-0.5 * ((u - end) / 1.35).powi(2)).exp();
        heat[j] = w;
        mass += w;
        signed[j] = if u >= start && u < end { 1. } else { -1. };
    }
    for x in heat {
        *x /= mass;
    }
}

#[derive(Module, Debug)]
struct Reader {
    embed: Conv2d,
    context: Vec<Conv2d>,
    head: Conv2d,
}

impl Reader {
    fn new(device: &Device) -> Self {
        let conv = |a, b, width| {
            Conv2dConfig::new([a, b], [1, width])
                .with_padding(PaddingConfig2d::Same)
                .init(device)
        };
        Self {
            embed: conv(PLANES, 48, 3),
            context: [5, 7, 7, 5, 3]
                .into_iter()
                .map(|w| conv(48, 48, w))
                .collect(),
            head: conv(48, 2 * GROUP, 1),
        }
    }
    fn forward(&self, input: Tensor<4>) -> (Tensor<2>, Tensor<2>) {
        let n = input.dims()[0];
        let mut x = gelu(self.embed.forward(input));
        for layer in &self.context {
            x = x.clone() * 0.8 + gelu(layer.forward(x));
        }
        let y = self
            .head
            .forward(x)
            .reshape([n, 2, GROUP, COUNT])
            .permute([0, 1, 3, 2])
            .reshape([n, 2, LENGTH]);
        (
            y.clone()
                .slice([0..n, 0..1, 0..LENGTH])
                .reshape([n, LENGTH]),
            y.slice([0..n, 1..2, 0..LENGTH]).reshape([n, LENGTH]),
        )
    }
}

fn objective(
    y: (Tensor<2>, Tensor<2>),
    q: &[Query],
    labels: &[f32],
    idx: &[usize],
    device: &Device,
) -> Tensor<1> {
    let mut heat = vec![0.; idx.len() * LENGTH];
    let mut signed = heat.clone();
    for ((a, b), &i) in heat
        .as_chunks_mut::<LENGTH>()
        .0
        .iter_mut()
        .zip(signed.as_chunks_mut::<LENGTH>().0.iter_mut())
        .zip(idx)
    {
        truth(q[i].anchor, labels[i], a, b);
    }
    let matrix = |flat: &[f32]| Tensor::<1>::from_floats(flat, device).reshape([idx.len(), LENGTH]);
    let endpoint = (log_softmax(y.0, 1) * matrix(&heat))
        .sum_dim(1)
        .neg()
        .mean();
    let mask = log_sigmoid(y.1 * matrix(&signed)).neg().mean();
    endpoint + mask * 1.8
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let o = Options::parse();
    if o.batch == 0
        || o.epochs == 0
        || !(0.0..=0.05).contains(&o.lr)
        || o.lr == 0.
        || !matches!(o.device.as_str(), "flex" | "wgpu")
    {
        return Err("invalid training options".into());
    }
    let device = resolve_burn_device(&o.device);
    if o.device == "wgpu" && device == Device::flex() {
        return Err("GPU is unavailable".into());
    }
    let device = if o.labels.is_some() {
        device.autodiff()
    } else {
        device
    };
    device.seed(o.seed);
    let data = fs::read(&o.input)?;
    if data.is_empty() || !data.len().is_multiple_of(RECORD) {
        return Err("incomplete image plane".into());
    }
    let queries = read_queries(&fs::read_to_string(&o.queries)?, data.len() / RECORD)?;
    let mut order: Vec<_> = (0..queries.len()).collect();
    let mut model = Reader::new(&device);
    let Some(path) = &o.labels else {
        let file = o.initial.as_ref().ok_or("missing reader")?;
        load_module_bpk(&mut model, file)?;
        let mut output = Vec::with_capacity(order.len() * 4 * LENGTH);
        for ids in order.chunks(o.batch) {
            let (y, _) = model.forward(input(&data, &queries, ids, o.view, &device));
            let mut scores = y.into_data().try_to_vec::<f32>()?;
            for (v, &i) in scores.as_chunks_mut::<LENGTH>().0.iter_mut().zip(ids) {
                if queries[i].reverse {
                    v.reverse();
                }
                for z in v {
                    if !z.is_finite() {
                        return Err("nonfinite prediction".into());
                    }
                    output.extend(z.to_le_bytes());
                }
            }
        }
        fs::write(&o.out, output)?;
        return Ok(());
    };
    let labels = read_labels(&queries, &fs::read_to_string(path)?)?;
    fs::create_dir_all(&o.out)?;
    if o.out.join("training.json").exists() {
        return Err("training folder in use".into());
    }
    let mut opt = AdamWConfig::new().with_weight_decay(0.0003).init();
    let mut history = vec![];
    for epoch in 1..=o.epochs {
        let start = Instant::now();
        shuffle_deterministic(&mut order, o.seed + epoch as u64);
        let lr = o.lr
            * (0.56 + 0.44 * (std::f64::consts::PI * (epoch - 1) as f64 / o.epochs as f64).cos());
        let mut total = 0.;
        for ids in order.chunks(o.batch) {
            let y = model.forward(input(&data, &queries, ids, o.view, &device));
            let loss = objective(y, &queries, &labels, ids, &device);
            let v = loss.clone().into_scalar::<f32>();
            if !v.is_finite() {
                return Err("nonfinite endpoint loss".into());
            }
            total += f64::from(v) * ids.len() as f64;
            let grads = GradientsParams::from_grads(loss.backward(), &model);
            model = opt.step(lr, model, grads);
        }
        let tmp = o.out.join("pending.bpk");
        save_module_bpk(&model.valid(), &tmp)?;
        fs::rename(tmp, o.out.join(format!("epoch-{epoch:03}.bpk")))?;
        let entry = json!({"input":o.input,"queries":o.queries,"labels":path,"n":order.len(),
            "view":format!("{:?}",o.view).to_lowercase(),"seed":o.seed,"epoch":epoch,"batch":o.batch,
            "device":o.device,"lr":lr,"seconds":start.elapsed().as_secs_f64(),"loss":total/order.len() as f64});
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
    fn labels_are_oriented_and_never_supplied_in_queries() {
        let q = read_queries("0 0 1 150\n0 0 0 50", 1).unwrap();
        assert_eq!(q[0].anchor, q[1].anchor);
        assert_eq!(read_labels(&q, "50\n150").unwrap(), vec![192., 192.]);
        assert!(read_labels(&q, "160\n100").is_err());
        assert!(read_queries("1 2 0 10", 1).is_err());
        assert!(read_queries("0 0 0 nan", 1).is_err());
        assert!(read_queries("0 0 0 10 20", 1).is_err());
    }
    #[test]
    fn soft_targets_sum_to_one() {
        for end in [10., 120., 256.] {
            let mut h = vec![0.; LENGTH];
            let mut s = h.clone();
            truth(2., end, &mut h, &mut s);
            assert!((h.iter().sum::<f32>() - 1.).abs() < 1e-5);
            assert_eq!(s.iter().filter(|&&v| v > 0.).count(), end as usize - 2);
        }
    }
    #[test]
    fn both_pixels_and_query_are_mirrored() {
        let q = read_queries("0 1 1 150", 1).unwrap()[0];
        let mut data = vec![0u8; RECORD];
        data[0] = 255;
        let mut x = vec![0.; PLANES * COUNT];
        encode(&data, q, View::Guide, &mut x);
        assert_eq!(x[LENGTH - 1], 0.25);
        assert_eq!(x[64 * COUNT], 1.);
        assert_eq!(x[65 * COUNT], 1.);
        assert_eq!(x[..64 * COUNT].iter().sum::<f32>(), 0.25);
    }
}
