use std::collections::BTreeMap;

use moji_kage_engine::{MinchoParams, RenderOptions, render_strokes};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};

use crate::corpus::{Corpus, CorpusEntry, IvsPair, SourceSet};
use crate::raster::rasterize_kage_path;

/// Attribution category explaining the dominant source of fit gap on a glyph.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
pub enum GapCause {
    GoodFit,
    FrameOrPlacement,
    StyleParameter,
    StrokeRendering,
    KageStructure,
}

impl GapCause {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::GoodFit => "good_fit",
            Self::FrameOrPlacement => "frame_or_placement",
            Self::StyleParameter => "style_parameter",
            Self::StrokeRendering => "stroke_rendering",
            Self::KageStructure => "kage_structure",
        }
    }
}

/// Per-glyph quantitative fit/gap metrics.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GlyphEval {
    pub id: String,
    pub ref_name: String,
    pub source: SourceSet,
    pub split: String,
    pub label: String,
    pub stroke_count: usize,
    pub has_quad: bool,
    pub has_bend_otsu: bool,
    pub has_cubic: bool,
    pub has_vert_sweep: bool,
    pub iou: f64,
    pub soft_iou: f64,
    pub aligned_iou: f64,
    pub chamfer_px: f64,
    pub hausdorff95_px: f64,
    pub ssim: f64,
    pub ink_gen: f64,
    pub ink_ref: f64,
    pub ink_diff: f64,
    pub centroid_dx: f64,
    pub centroid_dy: f64,
    pub bbox_dw: f64,
    pub bbox_dh: f64,
    pub counters_gen_128: usize,
    pub counters_ref_128: usize,
    pub counters_gen_24: usize,
    pub counters_ref_24: usize,
    pub counter_preservation: f64,
    pub gap_cause: GapCause,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AggregateSummary {
    pub count: usize,
    pub mean_iou: f64,
    pub median_iou: f64,
    pub p10_iou: f64,
    pub mean_soft_iou: f64,
    pub mean_aligned_iou: f64,
    pub mean_chamfer_px: f64,
    pub mean_hausdorff95_px: f64,
    pub mean_ssim: f64,
    pub mean_abs_ink_diff: f64,
    pub mean_ink_diff: f64,
    pub mean_counter_preservation: f64,
    pub cause_counts: BTreeMap<String, usize>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct IvsPairResult {
    pub base_char: String,
    pub glyph_a: String,
    pub glyph_b: String,
    pub ref_diff: f64,
    pub gen_diff: f64,
    pub preserved: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct EvalReport {
    pub overall: AggregateSummary,
    pub tuning: AggregateSummary,
    pub holdout: AggregateSummary,
    pub ipamj_tuning: AggregateSummary,
    pub ipamj_holdout: AggregateSummary,
    pub acgjm_tuning: AggregateSummary,
    pub acgjm_holdout: AggregateSummary,
    pub specimens: AggregateSummary,
    pub by_bucket: BTreeMap<String, AggregateSummary>,
    pub ivs_pairs: Vec<IvsPairResult>,
    pub ivs_preservation_rate: f64,
    pub items: Vec<GlyphEval>,
}

/// Felzenszwalb-Huttenlocher 1D squared Euclidean distance transform in-place.
fn edt_1d(f: &[f64], v: &mut [usize], z: &mut [f64], d: &mut [f64]) {
    let n = f.len();
    let mut k = 0usize;
    v[0] = 0;
    z[0] = f64::NEG_INFINITY;
    z[1] = f64::INFINITY;

    for q in 1..n {
        let fq = f[q];
        loop {
            let vk = v[k];
            let s = ((fq + (q * q) as f64) - (f[vk] + (vk * vk) as f64))
                / (2.0 * (q as f64 - vk as f64));
            if s <= z[k] {
                if k == 0 {
                    break;
                }
                k -= 1;
            } else {
                k += 1;
                v[k] = q;
                z[k] = s;
                z[k + 1] = f64::INFINITY;
                break;
            }
        }
    }

    let mut k = 0usize;
    for (q, dst) in d.iter_mut().enumerate().take(n) {
        let qf = q as f64;
        while z[k + 1] < qf {
            k += 1;
        }
        let vk = v[k];
        let diff = qf - vk as f64;
        *dst = diff * diff + f[vk];
    }
}

/// Exact 2D Euclidean distance transform from binary feature mask (`true` = distance 0).
pub fn distance_transform_2d(features: &[bool], side: usize) -> Vec<f64> {
    let big = 1e12_f64;
    let mut grid = vec![big; side * side];
    for (i, &is_feat) in features.iter().enumerate() {
        if is_feat {
            grid[i] = 0.0;
        }
    }

    let mut v = vec![0usize; side];
    let mut z = vec![0.0_f64; side + 1];
    let mut d = vec![0.0_f64; side];
    let mut col = vec![0.0_f64; side];

    // Column pass
    for x in 0..side {
        for y in 0..side {
            col[y] = grid[y * side + x];
        }
        edt_1d(&col, &mut v, &mut z, &mut d);
        for y in 0..side {
            grid[y * side + x] = d[y];
        }
    }

    // Row pass
    for y in 0..side {
        let row = &grid[y * side..(y + 1) * side];
        edt_1d(row, &mut v, &mut z, &mut d);
        for x in 0..side {
            grid[y * side + x] = d[x].sqrt();
        }
    }

    grid
}

fn boundary_pixels(mask: &[u8], side: usize) -> Vec<bool> {
    let mut out = vec![false; side * side];
    for y in 0..side {
        for x in 0..side {
            let i = y * side + x;
            if mask[i] < 128 {
                continue;
            }
            let is_edge = x == 0
                || y == 0
                || x + 1 == side
                || y + 1 == side
                || mask[i - 1] < 128
                || mask[i + 1] < 128
                || mask[i - side] < 128
                || mask[i + side] < 128;
            if is_edge {
                out[i] = true;
            }
        }
    }
    out
}

/// Precomputed boundary indices and 2D Euclidean distance field for a reference mask.
#[derive(Debug, Clone)]
pub struct RefDistanceField {
    pub side: usize,
    pub boundary_indices: Vec<usize>,
    pub dt: Vec<f64>,
}

impl RefDistanceField {
    pub fn from_mask(ref_m: &[u8], side: usize) -> Self {
        let b_ref = boundary_pixels(ref_m, side);
        let boundary_indices: Vec<usize> = b_ref
            .iter()
            .enumerate()
            .filter_map(|(i, &is_edge)| if is_edge { Some(i) } else { None })
            .collect();
        let dt = if boundary_indices.is_empty() {
            Vec::new()
        } else {
            distance_transform_2d(&b_ref, side)
        };
        Self {
            side,
            boundary_indices,
            dt,
        }
    }
}

struct EdtScratch {
    grid: Vec<f64>,
    v: Vec<usize>,
    z: Vec<f64>,
    d: Vec<f64>,
    col: Vec<f64>,
}

impl EdtScratch {
    fn new() -> Self {
        Self {
            grid: Vec::new(),
            v: Vec::new(),
            z: Vec::new(),
            d: Vec::new(),
            col: Vec::new(),
        }
    }

    fn ensure_side(&mut self, side: usize) {
        let pixels = side * side;
        if self.grid.len() < pixels {
            self.grid.resize(pixels, 0.0);
        }
        if self.v.len() < side {
            self.v.resize(side, 0);
        }
        if self.z.len() < side + 1 {
            self.z.resize(side + 1, 0.0);
        }
        if self.d.len() < side {
            self.d.resize(side, 0.0);
        }
        if self.col.len() < side {
            self.col.resize(side, 0.0);
        }
    }
}

thread_local! {
    static EDT_SCRATCH: std::cell::RefCell<EdtScratch> =
        std::cell::RefCell::new(EdtScratch::new());
}

/// Fast symmetric Chamfer distance using a precomputed [`RefDistanceField`] (single runtime EDT).
pub fn chamfer_with_ref_dt(gen_m: &[u8], ref_field: &RefDistanceField) -> f64 {
    let side = ref_field.side;
    if ref_field.boundary_indices.is_empty() {
        return side as f64;
    }
    EDT_SCRATCH.with(|cell| {
        let mut s = cell.borrow_mut();
        s.ensure_side(side);
        let EdtScratch { grid, v, z, d, col } = &mut *s;
        let big = 1e12_f64;
        let mut gen_count = 0usize;
        let mut sum_g2r = 0.0_f64;
        for y in 0..side {
            let row_off = y * side;
            for x in 0..side {
                let i = row_off + x;
                let is_edge = gen_m[i] >= 128
                    && (x == 0
                        || y == 0
                        || x + 1 == side
                        || y + 1 == side
                        || gen_m[i - 1] < 128
                        || gen_m[i + 1] < 128
                        || gen_m[i - side] < 128
                        || gen_m[i + side] < 128);
                if is_edge {
                    grid[i] = 0.0;
                    gen_count += 1;
                    sum_g2r += ref_field.dt[i];
                } else {
                    grid[i] = big;
                }
            }
        }
        if gen_count == 0 {
            return side as f64;
        }

        // Column pass
        for x in 0..side {
            for y in 0..side {
                col[y] = grid[y * side + x];
            }
            edt_1d(
                &col[..side],
                &mut v[..side],
                &mut z[..=side],
                &mut d[..side],
            );
            for y in 0..side {
                grid[y * side + x] = d[y];
            }
        }

        // Row pass (leave squared distances in grid, take sqrt only at ref_field.boundary_indices)
        for y in 0..side {
            let row = &grid[y * side..(y + 1) * side];
            edt_1d(row, &mut v[..side], &mut z[..=side], &mut d[..side]);
            grid[y * side..(y + 1) * side].copy_from_slice(&d[..side]);
        }

        let sum_r2g: f64 = ref_field
            .boundary_indices
            .iter()
            .map(|&i| grid[i].sqrt())
            .sum();
        let mean_g2r = sum_g2r / gen_count as f64;
        let mean_r2g = sum_r2g / ref_field.boundary_indices.len() as f64;
        0.5 * (mean_g2r + mean_r2g)
    })
}

/// Compute symmetric Chamfer distance and 95th-percentile Hausdorff distance using a cached [`RefDistanceField`].
pub fn chamfer_and_hausdorff95_with_ref_dt(
    gen_m: &[u8],
    ref_field: &RefDistanceField,
) -> (f64, f64) {
    let side = ref_field.side;
    if ref_field.boundary_indices.is_empty() {
        return (side as f64, side as f64);
    }
    let b_gen = boundary_pixels(gen_m, side);
    if !b_gen.iter().any(|&v| v) {
        return (side as f64, side as f64);
    }

    let dt_gen = distance_transform_2d(&b_gen, side);

    let mut d_g2r = Vec::new();
    for (i, &is_edge) in b_gen.iter().enumerate() {
        if is_edge {
            d_g2r.push(ref_field.dt[i]);
        }
    }
    let mut d_r2g: Vec<f64> = ref_field
        .boundary_indices
        .iter()
        .map(|&i| dt_gen[i])
        .collect();

    let mean_g2r = d_g2r.iter().sum::<f64>() / d_g2r.len() as f64;
    let mean_r2g = d_r2g.iter().sum::<f64>() / d_r2g.len() as f64;
    let chamfer = 0.5 * (mean_g2r + mean_r2g);

    d_g2r.sort_by(f64::total_cmp);
    d_r2g.sort_by(f64::total_cmp);
    let p95_g2r = d_g2r[((d_g2r.len() - 1) * 95) / 100];
    let p95_r2g = d_r2g[((d_r2g.len() - 1) * 95) / 100];
    (chamfer, p95_g2r.max(p95_r2g))
}

/// Compute symmetric Chamfer distance and 95th-percentile Hausdorff distance in pixels.
pub fn chamfer_and_hausdorff95(gen_m: &[u8], ref_m: &[u8], side: usize) -> (f64, f64) {
    let ref_field = RefDistanceField::from_mask(ref_m, side);
    chamfer_and_hausdorff95_with_ref_dt(gen_m, &ref_field)
}

/// Fast binary IoU and continuous soft IoU on `0..=255` alpha masks.
pub fn compute_ious(gen_m: &[u8], ref_m: &[u8]) -> (f64, f64) {
    let mut bin_inter = 0u64;
    let mut bin_union = 0u64;
    let mut soft_inter = 0u64;
    let mut soft_union = 0u64;

    for (&g, &r) in gen_m.iter().zip(ref_m.iter()) {
        if g >= 128 && r >= 128 {
            bin_inter += 1;
        }
        if g >= 128 || r >= 128 {
            bin_union += 1;
        }
        soft_inter += u64::from(g.min(r));
        soft_union += u64::from(g.max(r));
    }

    let iou = if bin_union > 0 {
        bin_inter as f64 / bin_union as f64
    } else {
        1.0
    };
    let soft_iou = if soft_union > 0 {
        soft_inter as f64 / soft_union as f64
    } else {
        1.0
    };
    (iou, soft_iou)
}

/// 8x8 block SSIM over `[0, 1]` grayscale ink images.
pub fn compute_ssim(gen_m: &[u8], ref_m: &[u8], side: usize) -> f64 {
    let block = 8usize;
    let c1 = 0.01_f64 * 0.01_f64;
    let c2 = 0.03_f64 * 0.03_f64;
    let mut sum_ssim = 0.0;
    let mut count = 0usize;

    for by in (0..side).step_by(block) {
        for bx in (0..side).step_by(block) {
            let h = (side - by).min(block);
            let w = (side - bx).min(block);
            let n = (w * h) as f64;
            let mut mx = 0.0;
            let mut my = 0.0;
            for dy in 0..h {
                for dx in 0..w {
                    let i = (by + dy) * side + (bx + dx);
                    mx += f64::from(gen_m[i]) / 255.0;
                    my += f64::from(ref_m[i]) / 255.0;
                }
            }
            mx /= n;
            my /= n;

            let mut vx = 0.0;
            let mut vy = 0.0;
            let mut cov = 0.0;
            for dy in 0..h {
                for dx in 0..w {
                    let i = (by + dy) * side + (bx + dx);
                    let gx = f64::from(gen_m[i]) / 255.0 - mx;
                    let ry = f64::from(ref_m[i]) / 255.0 - my;
                    vx += gx * gx;
                    vy += ry * ry;
                    cov += gx * ry;
                }
            }
            vx /= n;
            vy /= n;
            cov /= n;

            let num = (2.0 * mx * my + c1) * (2.0 * cov + c2);
            let den = (mx * mx + my * my + c1) * (vx + vy + c2);
            sum_ssim += num / den;
            count += 1;
        }
    }

    if count > 0 {
        sum_ssim / count as f64
    } else {
        1.0
    }
}

pub(crate) fn mask_geometry(mask: &[u8], side: usize) -> (f64, f64, f64, f64, f64) {
    let mut mass = 0.0;
    let mut sx = 0.0;
    let mut sy = 0.0;
    let mut x0 = side;
    let mut y0 = side;
    let mut x1 = 0usize;
    let mut y1 = 0usize;

    for y in 0..side {
        for x in 0..side {
            let v = f64::from(mask[y * side + x]) / 255.0;
            mass += v;
            sx += v * x as f64;
            sy += v * y as f64;
            if mask[y * side + x] >= 128 {
                x0 = x0.min(x);
                y0 = y0.min(y);
                x1 = x1.max(x);
                y1 = y1.max(y);
            }
        }
    }
    let ink = mass / (side * side) as f64;
    let scale = 200.0 / side as f64;
    let (cx, cy) = if mass > 1e-6 {
        ((sx / mass) * scale, (sy / mass) * scale)
    } else {
        (100.0, 100.0)
    };
    let bw = if x1 >= x0 {
        (x1 - x0 + 1) as f64 / side as f64
    } else {
        0.0
    };
    let bh = if y1 >= y0 {
        (y1 - y0 + 1) as f64 / side as f64
    } else {
        0.0
    };
    (ink, cx, cy, bw, bh)
}

struct CounterScratch {
    visited: Vec<u32>,
    epoch: u32,
    queue: Vec<usize>,
}

impl CounterScratch {
    fn new() -> Self {
        Self {
            visited: Vec::new(),
            epoch: 0,
            queue: Vec::with_capacity(1024),
        }
    }

    fn begin(&mut self, total: usize) -> u32 {
        if self.visited.len() < total {
            self.visited.resize(total, 0);
        }
        self.epoch = self.epoch.wrapping_add(1);
        if self.epoch == 0 {
            self.visited.fill(0);
            self.epoch = 1;
        }
        self.queue.clear();
        self.epoch
    }
}

thread_local! {
    static COUNTER_SCRATCH: std::cell::RefCell<CounterScratch> =
        std::cell::RefCell::new(CounterScratch::new());
}

/// Detect enclosed interior white counter spaces (`内白`) via border flood-fill.
pub fn count_enclosed_counters(mask: &[u8], side: usize) -> (usize, f64) {
    visit_enclosed_counters(mask, side, |_| {})
}

/// Half-open [left,top,right,bottom,area] in the same ink grid and order
/// as count_enclosed_counters. For comparing local warning sites, including
/// holes on one side of a glyph that replace a different hole on the other.
pub fn enclosed_counter_boxes(mask: &[u8], side: usize) -> Vec<[usize; 5]> {
    let mut list = vec![];
    visit_enclosed_counters(mask, side, |indices| {
        let (mut left, mut top, mut right, mut bottom) = (side, side, 0, 0);
        for &i in indices {
            let (x, y) = (i % side, i / side);
            left = left.min(x);
            top = top.min(y);
            right = right.max(x + 1);
            bottom = bottom.max(y + 1);
        }
        list.push([left, top, right, bottom, indices.len()]);
    });
    list
}

fn visit_enclosed_counters(
    mask: &[u8],
    side: usize,
    mut on_region: impl FnMut(&[usize]),
) -> (usize, f64) {
    let total = side * side;
    if total == 0 {
        return (0, 0.0);
    }
    COUNTER_SCRATCH.with(|cell| {
        let mut s = cell.borrow_mut();
        let epoch = s.begin(total);
        let CounterScratch { visited, queue, .. } = &mut *s;

        for x in 0..side {
            for y in [0, side - 1] {
                let i = y * side + x;
                if mask[i] < 128 && visited[i] != epoch {
                    visited[i] = epoch;
                    queue.push(i);
                }
            }
        }
        for y in 0..side {
            for x in [0, side - 1] {
                let i = y * side + x;
                if mask[i] < 128 && visited[i] != epoch {
                    visited[i] = epoch;
                    queue.push(i);
                }
            }
        }

        let mut cursor = 0usize;
        while cursor < queue.len() {
            let idx = queue[cursor];
            cursor += 1;
            let x = idx % side;
            let y = idx / side;
            if x > 0 {
                let n = idx - 1;
                if mask[n] < 128 && visited[n] != epoch {
                    visited[n] = epoch;
                    queue.push(n);
                }
            }
            if x + 1 < side {
                let n = idx + 1;
                if mask[n] < 128 && visited[n] != epoch {
                    visited[n] = epoch;
                    queue.push(n);
                }
            }
            if y > 0 {
                let n = idx - side;
                if mask[n] < 128 && visited[n] != epoch {
                    visited[n] = epoch;
                    queue.push(n);
                }
            }
            if y + 1 < side {
                let n = idx + side;
                if mask[n] < 128 && visited[n] != epoch {
                    visited[n] = epoch;
                    queue.push(n);
                }
            }
        }

        let min_area = (total / 2500).max(2);
        let mut count = 0usize;
        let mut area = 0usize;

        for start in 0..total {
            if mask[start] < 128 && visited[start] != epoch {
                visited[start] = epoch;
                queue.clear();
                queue.push(start);
                let mut cursor = 0usize;
                while cursor < queue.len() {
                    let idx = queue[cursor];
                    cursor += 1;
                    let x = idx % side;
                    let y = idx / side;
                    if x > 0 {
                        let n = idx - 1;
                        if mask[n] < 128 && visited[n] != epoch {
                            visited[n] = epoch;
                            queue.push(n);
                        }
                    }
                    if x + 1 < side {
                        let n = idx + 1;
                        if mask[n] < 128 && visited[n] != epoch {
                            visited[n] = epoch;
                            queue.push(n);
                        }
                    }
                    if y > 0 {
                        let n = idx - side;
                        if mask[n] < 128 && visited[n] != epoch {
                            visited[n] = epoch;
                            queue.push(n);
                        }
                    }
                    if y + 1 < side {
                        let n = idx + side;
                        if mask[n] < 128 && visited[n] != epoch {
                            visited[n] = epoch;
                            queue.push(n);
                        }
                    }
                }
                let comp_area = queue.len();
                if comp_area >= min_area {
                    on_region(queue);
                    count += 1;
                    area += comp_area;
                }
            }
        }

        (count, area as f64 / total as f64)
    })
}

pub(crate) fn coarse_aligned_iou(gen_m: &[u8], ref_m: &[u8], side: usize) -> f64 {
    let mut best = 0.0_f64;
    let half = side as f64 * 0.5;
    for &scale in &[0.96_f64, 1.0, 1.04] {
        for &dy in &[-5_i32, -2, 0, 2, 5] {
            for &dx in &[-5_i32, -2, 0, 2, 5] {
                let mut inter = 0u64;
                let mut union = 0u64;
                for y in 0..side {
                    let sy = ((y as f64 - dy as f64 - half) / scale + half).round() as i32;
                    for x in 0..side {
                        let sx = ((x as f64 - dx as f64 - half) / scale + half).round() as i32;
                        let gb = if sx >= 0 && sx < side as i32 && sy >= 0 && sy < side as i32 {
                            gen_m[sy as usize * side + sx as usize] >= 128
                        } else {
                            false
                        };
                        let rb = ref_m[y * side + x] >= 128;
                        if gb && rb {
                            inter += 1;
                        }
                        if gb || rb {
                            union += 1;
                        }
                    }
                }
                if union > 0 {
                    best = best.max(inter as f64 / union as f64);
                }
            }
        }
    }
    best
}

pub(crate) fn classify_gap_cause(
    iou: f64,
    aligned_iou: f64,
    chamfer_px: f64,
    ink_diff: f64,
) -> GapCause {
    if iou >= 0.76 && chamfer_px <= 2.2 {
        GapCause::GoodFit
    } else if aligned_iou - iou >= 0.08 {
        GapCause::FrameOrPlacement
    } else if aligned_iou >= 0.68 && (ink_diff.abs() >= 0.035 || chamfer_px <= 3.0) {
        GapCause::StyleParameter
    } else if aligned_iou < 0.56 && chamfer_px > 4.2 {
        GapCause::KageStructure
    } else {
        GapCause::StrokeRendering
    }
}

/// Evaluate a single `(gen_128, ref_128, gen_24, ref_24)` glyph pair.
pub fn evaluate_entry_rasters(
    entry: &CorpusEntry,
    gen_128: &[u8],
    ref_128: &[u8],
    gen_24: &[u8],
    ref_24: &[u8],
) -> GlyphEval {
    let (iou, soft_iou) = compute_ious(gen_128, ref_128);
    let (chamfer_px, hausdorff95_px) = chamfer_and_hausdorff95(gen_128, ref_128, 128);
    let ssim = compute_ssim(gen_128, ref_128, 128);
    let (ink_gen, cx_g, cy_g, bw_g, bh_g) = mask_geometry(gen_128, 128);
    let (ink_ref, cx_r, cy_r, bw_r, bh_r) = mask_geometry(ref_128, 128);
    let ink_diff = ink_gen - ink_ref;

    let (cg_128, _) = count_enclosed_counters(gen_128, 128);
    let (cr_128, _) = count_enclosed_counters(ref_128, 128);
    let (cg_24, _) = count_enclosed_counters(gen_24, 24);
    let (cr_24, _) = count_enclosed_counters(ref_24, 24);

    let pres_128 = if cr_128 > 0 {
        (cg_128.min(cr_128) as f64) / (cr_128 as f64)
    } else {
        1.0
    };
    let pres_24 = if cr_24 > 0 {
        (cg_24.min(cr_24) as f64) / (cr_24 as f64)
    } else {
        1.0
    };
    let counter_preservation = 0.6 * pres_128 + 0.4 * pres_24;

    let aligned_iou = coarse_aligned_iou(gen_128, ref_128, 128);

    let gap_cause = classify_gap_cause(iou, aligned_iou, chamfer_px, ink_diff);

    GlyphEval {
        id: entry.id.clone(),
        ref_name: entry.ref_name.clone(),
        source: entry.source,
        split: entry.split.clone(),
        label: entry.label.clone(),
        stroke_count: entry.stroke_count,
        has_quad: entry.has_quad,
        has_bend_otsu: entry.has_bend_otsu,
        has_cubic: entry.has_cubic,
        has_vert_sweep: entry.has_vert_sweep,
        iou,
        soft_iou,
        aligned_iou,
        chamfer_px,
        hausdorff95_px,
        ssim,
        ink_gen,
        ink_ref,
        ink_diff,
        centroid_dx: cx_g - cx_r,
        centroid_dy: cy_g - cy_r,
        bbox_dw: bw_g - bw_r,
        bbox_dh: bh_g - bh_r,
        counters_gen_128: cg_128,
        counters_ref_128: cr_128,
        counters_gen_24: cg_24,
        counters_ref_24: cr_24,
        counter_preservation,
        gap_cause,
    }
}

pub fn summarize<'a>(items: impl Iterator<Item = &'a GlyphEval>) -> AggregateSummary {
    let vec: Vec<&GlyphEval> = items.collect();
    let n = vec.len();
    if n == 0 {
        return AggregateSummary {
            count: 0,
            mean_iou: 0.0,
            median_iou: 0.0,
            p10_iou: 0.0,
            mean_soft_iou: 0.0,
            mean_aligned_iou: 0.0,
            mean_chamfer_px: 0.0,
            mean_hausdorff95_px: 0.0,
            mean_ssim: 0.0,
            mean_abs_ink_diff: 0.0,
            mean_ink_diff: 0.0,
            mean_counter_preservation: 0.0,
            cause_counts: BTreeMap::new(),
        };
    }

    let mut ious: Vec<f64> = vec.iter().map(|g| g.iou).collect();
    ious.sort_by(f64::total_cmp);
    let median_iou = ious[n / 2];
    let p10_iou = ious[n / 10];

    let mut cause_counts = BTreeMap::new();
    for g in &vec {
        *cause_counts
            .entry(g.gap_cause.as_str().to_string())
            .or_insert(0) += 1;
    }

    let nf = n as f64;
    AggregateSummary {
        count: n,
        mean_iou: vec.iter().map(|g| g.iou).sum::<f64>() / nf,
        median_iou,
        p10_iou,
        mean_soft_iou: vec.iter().map(|g| g.soft_iou).sum::<f64>() / nf,
        mean_aligned_iou: vec.iter().map(|g| g.aligned_iou).sum::<f64>() / nf,
        mean_chamfer_px: vec.iter().map(|g| g.chamfer_px).sum::<f64>() / nf,
        mean_hausdorff95_px: vec.iter().map(|g| g.hausdorff95_px).sum::<f64>() / nf,
        mean_ssim: vec.iter().map(|g| g.ssim).sum::<f64>() / nf,
        mean_abs_ink_diff: vec.iter().map(|g| g.ink_diff.abs()).sum::<f64>() / nf,
        mean_ink_diff: vec.iter().map(|g| g.ink_diff).sum::<f64>() / nf,
        mean_counter_preservation: vec.iter().map(|g| g.counter_preservation).sum::<f64>() / nf,
        cause_counts,
    }
}

/// Evaluate all entries and IVS pairs in `corpus` using `params`.
pub fn evaluate_corpus(
    corpus: &Corpus,
    params: &MinchoParams,
    remove_overlaps: bool,
) -> EvalReport {
    let opts = RenderOptions {
        params: *params,
        max_depth: 12,
        remove_overlaps,
    };

    let items: Vec<GlyphEval> = corpus
        .entries
        .par_iter()
        .map(|entry| {
            let gen_path = render_strokes(&entry.strokes, &opts).unwrap_or_default();
            let gen_128 = rasterize_kage_path(&gen_path, 128);
            let gen_24 = rasterize_kage_path(&gen_path, 24);
            evaluate_entry_rasters(entry, &gen_128, &entry.ref_128, &gen_24, &entry.ref_24)
        })
        .collect();

    let ivs_pairs: Vec<IvsPairResult> = corpus
        .ivs_pairs
        .par_iter()
        .map(|pair: &IvsPair| {
            let pa = render_strokes(&pair.strokes_a, &opts).unwrap_or_default();
            let pb = render_strokes(&pair.strokes_b, &opts).unwrap_or_default();
            let ga = rasterize_kage_path(&pa, 128);
            let gb = rasterize_kage_path(&pb, 128);
            let (gen_iou, _) = compute_ious(&ga, &gb);
            let (ref_iou, _) = compute_ious(&pair.ref_a_128, &pair.ref_b_128);
            let gen_diff = 1.0 - gen_iou;
            let ref_diff = 1.0 - ref_iou;
            let preserved = gen_diff > 0.01 && (ref_diff < 0.02 || gen_diff >= ref_diff * 0.35);
            IvsPairResult {
                base_char: pair.base_char.clone(),
                glyph_a: pair.glyph_a.clone(),
                glyph_b: pair.glyph_b.clone(),
                ref_diff,
                gen_diff,
                preserved,
            }
        })
        .collect();

    let ivs_preservation_rate = if ivs_pairs.is_empty() {
        1.0
    } else {
        ivs_pairs.iter().filter(|p| p.preserved).count() as f64 / ivs_pairs.len() as f64
    };

    let mut by_bucket = BTreeMap::new();
    by_bucket.insert(
        "straight_only".into(),
        summarize(
            items
                .iter()
                .filter(|g| !g.has_quad && !g.has_bend_otsu && !g.has_cubic && !g.has_vert_sweep),
        ),
    );
    by_bucket.insert(
        "has_quad".into(),
        summarize(items.iter().filter(|g| g.has_quad)),
    );
    by_bucket.insert(
        "has_bend_otsu".into(),
        summarize(items.iter().filter(|g| g.has_bend_otsu)),
    );
    by_bucket.insert(
        "has_cubic".into(),
        summarize(items.iter().filter(|g| g.has_cubic)),
    );
    by_bucket.insert(
        "has_vert_sweep".into(),
        summarize(items.iter().filter(|g| g.has_vert_sweep)),
    );
    by_bucket.insert(
        "low_density".into(),
        summarize(items.iter().filter(|g| g.stroke_count <= 5)),
    );
    by_bucket.insert(
        "mid_density".into(),
        summarize(items.iter().filter(|g| (6..=12).contains(&g.stroke_count))),
    );
    by_bucket.insert(
        "high_density".into(),
        summarize(items.iter().filter(|g| g.stroke_count >= 13)),
    );

    EvalReport {
        overall: summarize(items.iter()),
        tuning: summarize(items.iter().filter(|g| g.split == "tuning")),
        holdout: summarize(items.iter().filter(|g| g.split == "holdout")),
        ipamj_tuning: summarize(
            items
                .iter()
                .filter(|g| g.source == SourceSet::Ipamj && g.split == "tuning"),
        ),
        ipamj_holdout: summarize(
            items
                .iter()
                .filter(|g| g.source == SourceSet::Ipamj && g.split == "holdout"),
        ),
        acgjm_tuning: summarize(
            items
                .iter()
                .filter(|g| g.source == SourceSet::Acgjm && g.split == "tuning"),
        ),
        acgjm_holdout: summarize(
            items
                .iter()
                .filter(|g| g.source == SourceSet::Acgjm && g.split == "holdout"),
        ),
        specimens: summarize(items.iter().filter(|g| g.split == "specimen")),
        by_bucket,
        ivs_pairs,
        ivs_preservation_rate,
        items,
    }
}
