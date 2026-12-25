//! Coverage features, paired-label training and inference for a 512 px source.
use super::Reader;
use burn::{
    optim::{AdamWConfig, GradientsParams},
    prelude::*,
    tensor::activation::log_sigmoid,
};
use clap::Parser;
use moji_kage_ai::neural::{
    dataset::shuffle_deterministic, load_module_bpk, resolve_burn_device, save_module_bpk,
};
use serde_json::json;
use std::{fs, path::PathBuf, time::Instant};

const SIDE: f32 = 512.;
pub(super) const FEATURES: usize = 192;

#[derive(Parser)]
struct Options {
    #[arg(long)]
    input: PathBuf,
    #[arg(long)]
    queries: PathBuf,
    #[arg(long)]
    labels: Option<PathBuf>,
    #[arg(long, conflicts_with_all=["initial","labels"])]
    fragments: bool,
    #[arg(long, required_unless_present_any = ["labels","fragments"])]
    initial: Option<PathBuf>,
    #[arg(long)]
    out: PathBuf,
    #[arg(long)]
    size: usize,
    #[arg(long, default_value = "wgpu")]
    device: String,
    #[arg(long, default_value_t = 768)]
    batch: usize,
    #[arg(long, default_value_t = 16)]
    epochs: usize,
    #[arg(long, default_value_t = 0.0015)]
    lr: f64,
    #[arg(long, default_value_t = 733763)]
    seed: u64,
    /// Select a new random subset every epoch to bound training time.
    #[arg(long, requires = "labels")]
    epoch_sites: Option<usize>,
}

#[derive(Clone, Copy, Debug)]
struct Site {
    row: f32,
    col: f32,
    base: f32,
}
fn sites(raw: &[u8], s: usize) -> Result<Vec<Site>, String> {
    // The two unused index fields are for evaluating scores by glyph/shift.
    if !matches!(s, 24 | 48) || raw.is_empty() || !raw.len().is_multiple_of(20) {
        return Err("invalid scale or site table".into());
    }
    let f = |v: &[u8]| f32::from_le_bytes(v.try_into().unwrap());
    let mut out = Vec::with_capacity(raw.len() / 20);
    for data in raw.as_chunks::<20>().0 {
        let row = f(&data[0..4]);
        let col = f(&data[4..8]);
        let area = f(&data[8..12]);
        if [row, col]
            .iter()
            .any(|&v| !(0.0..s as f32).contains(&v) || v.fract() != 0.)
            || !(0.0..=256.0).contains(&area)
        {
            return Err("query outside raster".into());
        }
        out.push(Site {
            row,
            col,
            base: area - 128.,
        });
    }
    Ok(out)
}

#[derive(Clone, Copy)]
struct Coord {
    origin: f32,
    offset: f32,
    overlap: f32,
}
impl Coord {
    fn new(i: f32, step: i32, span: f32) -> Self {
        let origin = ((i + 0.5) * span).round() + step as f32;
        let offset = origin - i * span;
        let overlap = (offset + 1.).clamp(0., span) - offset.clamp(0., span);
        Self {
            origin,
            offset,
            overlap,
        }
    }
}

#[derive(Clone, Copy)]
struct Grid {
    s: f32,
    span: f32,
    w: usize,
    n: usize,
}
impl Grid {
    fn new(s: usize) -> Self {
        let w = if s == 24 { 32 } else { 20 };
        Self {
            s: s as f32,
            span: SIDE / s as f32,
            w,
            n: (w - 8) / 4,
        }
    }
    fn positions(self, v: f32) -> [Coord; 24] {
        std::array::from_fn(|j| Coord::new(v, j as i32 - 2 * self.n as i32, self.span))
    }
    fn edge(self, c: Coord, frac: f32, positive: bool, vertical: bool) -> [f32; 3] {
        // A long axial edge often identifies the exact master design unit.
        // Pass both hypotheses to the network, including how well it fits.
        let u = if positive { frac } else { 1. - frac };
        let p = c.origin + u;
        let y = |size: f32| (size * 0.88 * 64.).round() / 64.;
        let ticks = if vertical { y(SIDE) - p } else { p } * 4.;
        let projected = (ticks.round() * self.s / 32.).round() / 64.;
        let pos = if vertical {
            y(self.s) - projected
        } else {
            projected
        } * self.span;
        let at = (c.offset + u).clamp(0., self.span);
        let snapped = (c.offset + pos - c.origin).clamp(0., self.span);
        let ink = if positive {
            at - c.offset.clamp(0., self.span)
        } else {
            (c.offset + 1.).clamp(0., self.span) - at
        };
        let delta = if positive { snapped - at } else { at - snapped };
        [
            8. * (ink - c.overlap * frac),
            12. * delta,
            2. * (ticks - ticks.round()).abs(),
        ]
    }
}
fn encode(grid: Grid, tile: &[u8], q: Site, x: &mut [f32], active: &mut [f32]) {
    let rows = grid.positions(q.row);
    let cols = grid.positions(q.col);
    let w = grid.w;
    for (b, chunk) in x.as_chunks_mut::<FEATURES>().0.iter_mut().enumerate() {
        let a = b / grid.n * 4;
        let c = b % grid.n * 4;
        let start = (a + 2) * w + c + 2;
        let slice = &tile[start..];
        let constant = (0..8).all(|k| slice[k * w..k * w + 8].iter().all(|v| *v == slice[0]));
        if constant && matches!(slice[0], 0 | 255) {
            continue;
        }
        active[b] = 1.;
        for k in 0..8 {
            for j in 0..8 {
                chunk[k * 8 + j] = slice[k * w + j] as f32 / 127.5 - 1.;
            }
        }
        for k in 0..4 {
            let y = rows[a + k];
            for j in 0..4 {
                let z = cols[c + j];
                let t = (k + 2) * w + 2 + j;
                let u = slice[t];
                let m = 64 + (k * 4 + j) * 8;
                let v = u as f32 / 256.;
                chunk[m] = y.overlap * z.overlap;
                if u == 0
                    || (u == 255
                        && ![slice[t - w], slice[t + w], slice[t - 1], slice[t + 1]].contains(&0))
                {
                    continue;
                }
                let v = if u == 255 { 1. } else { v };
                chunk[m + 1] = 1.;
                let r = grid.edge(y, v, slice[t - w] > slice[t + w], true);
                let p = grid.edge(z, v, slice[t - 1] > slice[t + 1], false);
                for l in 0..3 {
                    chunk[m + 2 + l] = r[l] * z.overlap;
                    chunk[m + 5 + l] = p[l] * y.overlap;
                }
            }
        }
    }
}

struct Data {
    grid: Grid,
    patches: Vec<u8>,
    queries: Vec<Site>,
}
impl Data {
    fn forward(&self, m: &Reader, ids: &[usize], device: &Device) -> Tensor<2> {
        let area = self.grid.w.pow(2);
        let n = ids.len();
        let count = self.grid.n.pow(2);
        let mut feature = vec![0.; n * count * FEATURES];
        let mut active = vec![0.; n * count];
        let mut base = Vec::with_capacity(n);
        for (k, &i) in ids.iter().enumerate() {
            let q = self.queries[i];
            encode(
                self.grid,
                &self.patches[area * i..area * (i + 1)],
                q,
                &mut feature[k * count * FEATURES..(k + 1) * count * FEATURES],
                &mut active[k * count..(k + 1) * count],
            );
            base.push(q.base);
        }
        let tensor = |v: Vec<f32>| {
            let l = v.len();
            Tensor::<1>::from_data(TensorData::new(v, [l]), device)
        };
        m.forward(
            tensor(feature).reshape([n * count, FEATURES]),
            tensor(active).reshape([n, count, 1]),
            tensor(base).reshape([n, 1]),
        )
    }
}

/// Cache only nonconstant fragments. Prefix sums of the one-byte counts
/// retain the correspondence to sites even when a group has no fragments.
fn export(data: &Data, out: &std::path::Path) -> std::io::Result<()> {
    use burn::tensor::f16;
    use std::io::{BufWriter, Write};
    fs::create_dir_all(out)?;
    let mut writer = BufWriter::with_capacity(
        4 * 1024 * 1024,
        fs::File::create_new(out.join("fragments"))?,
    );
    let area = data.grid.w.pow(2);
    let count = data.grid.n.pow(2);
    let mut values = vec![0.; count * FEATURES];
    let mut active = vec![0.; count];
    let mut counts = Vec::with_capacity(data.queries.len());
    let mut pack = Vec::with_capacity(count * FEATURES * 2);
    for (q, tile) in data.queries.iter().zip(data.patches.chunks_exact(area)) {
        values.fill(0.);
        active.fill(0.);
        encode(data.grid, tile, *q, &mut values, &mut active);
        pack.clear();
        for (&flag, x) in active.iter().zip(values.as_chunks::<FEATURES>().0) {
            if flag == 0. {
                continue;
            }
            for &v in x {
                pack.extend(f16::from_f32(v).to_le_bytes());
            }
        }
        writer.write_all(&pack)?;
        counts.push((pack.len() / (FEATURES * 2)) as u8);
    }
    writer.flush()?;
    fs::write(out.join("counts"), counts)
}

fn objective(value: Tensor<2>, labels: &[u8], ids: &[usize], device: &Device) -> Tensor<1> {
    let n = ids.len();
    let mut targets = Vec::with_capacity(n);
    let mut signs = Vec::with_capacity(n);
    let mut weights = Vec::with_capacity(n);
    for &i in ids {
        let t = labels[3 * i] as f32 - 127.5;
        targets.push(t);
        signs.push(t.signum());
        weights.push(1. + labels[3 * i + 1] as f32 + 2. * labels[3 * i + 2] as f32);
    }
    let tensor = |v: &[f32]| Tensor::<1>::from_floats(v, device);
    let col = |i: usize| value.clone().slice([0..n, i..i + 1]).reshape([n]);
    let e = col(0) - tensor(&targets);
    let d = (e.clone() * e + 0.16).sqrt();
    let a = log_sigmoid(col(1) * tensor(&signs));
    let b = log_sigmoid(col(2) * tensor(&signs));
    ((d * 0.3 - a - b * 0.45) * tensor(&weights)).mean()
}

pub(super) fn run() -> Result<(), Box<dyn std::error::Error>> {
    let o = Options::parse();
    if o.batch == 0
        || o.epochs == 0
        || !(0.0..=0.05).contains(&o.lr)
        || o.lr == 0.0
        || !matches!(o.device.as_str(), "wgpu" | "flex")
    {
        return Err("invalid settings".into());
    }
    let data = Data {
        queries: sites(&fs::read(&o.queries)?, o.size)?,
        grid: Grid::new(o.size),
        patches: fs::read(&o.input)?,
    };
    let n = data.queries.len();
    if data.patches.len() != n * data.grid.w.pow(2) {
        return Err("wrong image size".into());
    }
    if o.fragments {
        export(&data, &o.out)?;
        return Ok(());
    }
    let device = resolve_burn_device(&o.device);
    if o.device == "wgpu" && device == Device::flex() {
        return Err("GPU unavailable".into());
    }
    let device = if o.labels.is_some() {
        device.autodiff()
    } else {
        device
    };
    device.seed(o.seed);
    let mut order = (0..n).collect::<Vec<_>>();
    let mut model = Reader::new(&device);
    if let Some(initial) = &o.initial {
        load_module_bpk(&mut model, initial)?;
    }
    let Some(path) = &o.labels else {
        if o.initial.is_none() {
            return Err("missing checkpoint".into());
        }
        let mut output = Vec::with_capacity(n * 12);
        for idx in order.chunks(o.batch) {
            let values = data
                .forward(&model, idx, &device)
                .into_data()
                .try_to_vec::<f32>()?;
            for value in values {
                if !value.is_finite() {
                    return Err("invalid prediction".into());
                }
                output.extend(value.to_le_bytes());
            }
        }
        fs::write(o.out, output)?;
        return Ok(());
    };
    let labels = fs::read(path)?;
    if labels.len() != 3 * n
        || labels
            .as_chunks::<3>()
            .0
            .iter()
            .any(|v| v[1] > 1 || v[2] > v[1])
    {
        return Err("bad raster labels".into());
    }
    fs::create_dir_all(&o.out)?;
    if o.out.join("training.json").exists() {
        return Err("output already in use".into());
    }
    let selected = o.epoch_sites.unwrap_or(n);
    if selected == 0 || selected > n {
        return Err("bad epoch subset".into());
    }
    let mut history = vec![];
    let mut optimizer = AdamWConfig::new().with_weight_decay(0.002).init();
    for epoch in 1..=o.epochs {
        let start = Instant::now();
        shuffle_deterministic(&mut order, o.seed + epoch as u64);
        let lr = o.lr
            * (0.54 + 0.46 * (std::f64::consts::PI * (epoch - 1) as f64 / o.epochs as f64).cos());
        let mut total = 0.;
        for idx in order[..selected].chunks(o.batch) {
            let prediction = data.forward(&model, idx, &device);
            let loss = objective(prediction, &labels, idx, &device);
            let v = loss.clone().into_scalar::<f32>();
            if !v.is_finite() {
                return Err("non-finite loss".into());
            }
            total += v as f64 * idx.len() as f64;
            let grads = GradientsParams::from_grads(loss.backward(), &model);
            model = optimizer.step(lr, model, grads);
        }
        let tmp = o.out.join("latest.bpk");
        save_module_bpk(&model.valid(), &tmp)?;
        fs::rename(tmp, o.out.join(format!("epoch-{epoch:03}.bpk")))?;
        let record = json!({"epoch":epoch,"grid":o.size,"device":o.device,"seed":o.seed,
            "batch":o.batch,"sites":selected,"population":n,"initial":o.initial,"loss":total/selected as f64,"lr":lr,"seconds":start.elapsed().as_secs_f64()});
        println!("{record}");
        history.push(record);
        fs::write(
            o.out.join("training.tmp"),
            serde_json::to_vec_pretty(&history)?,
        )?;
        fs::rename(o.out.join("training.tmp"), o.out.join("training.json"))?;
    }
    Ok(())
}
