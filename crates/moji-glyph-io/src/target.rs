use base64::{Engine as _, engine::general_purpose::STANDARD as BASE64};
use image::{ColorType, ImageEncoder};
use moji_kage_format::doc::Point;
use serde::{Deserialize, Serialize};
use std::collections::VecDeque;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize, Default)]
pub enum ScriptHint {
    Kanji,
    Kana,
    Kuzushiji,
    #[default]
    Unknown,
}

impl ScriptHint {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Kanji => "kanji",
            Self::Kana => "kana",
            Self::Kuzushiji => "kuzushiji",
            Self::Unknown => "unknown",
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct GlyphFeatures {
    pub size: u32,
    /// Foreground ink intensity in [0.0, 1.0].
    pub ink: Vec<f32>,
    /// Signed distance field normalized by (size / 4.0), clamped to [-1.0, 1.0].
    /// Negative inside ink, positive outside ink.
    pub sdf: Vec<f32>,
    /// Zhang-Suen thinned topological skeleton in {0.0, 1.0}.
    pub skeleton: Vec<f32>,
    /// Double-angle local orientation cos(2*theta) weighted by edge strength.
    pub orient_x: Vec<f32>,
    /// Double-angle local orientation sin(2*theta) weighted by edge strength.
    pub orient_y: Vec<f32>,
    /// 8-connected component labels (0 = background).
    pub cc_labels: Vec<u32>,
    pub cc_count: usize,
    /// Ink bounding box in [0, 200] KAGE coordinates: [min_x, min_y, max_x, max_y].
    pub ink_bbox: [f32; 4],
    pub ink_ratio: f32,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TargetGlyph {
    pub id: String,
    pub script_hint: ScriptHint,
    pub features_64: GlyphFeatures,
    pub features_128: GlyphFeatures,
    pub curve_ratio: f32,
    pub contour_count: usize,
    pub preview_png_data_url: Option<String>,
}

pub fn extract_features_from_ink(ink: &[f32], size: u32) -> GlyphFeatures {
    let w = size as usize;
    let h = size as usize;
    assert_eq!(ink.len(), w * h);

    let bin: Vec<bool> = ink.iter().map(|&v| v >= 0.45).collect();
    let sdf = compute_signed_distance(&bin, w, h);
    let skeleton = zhang_suen_thinning(&bin, w, h);
    let (orient_x, orient_y) = compute_orientation_field(ink, w, h);
    let (cc_labels, cc_count) = connected_components(&bin, w, h);

    let mut min_x = w;
    let mut min_y = h;
    let mut max_x = 0usize;
    let mut max_y = 0usize;
    let mut ink_pixels = 0usize;
    for y in 0..h {
        for x in 0..w {
            if bin[y * w + x] {
                ink_pixels += 1;
                min_x = min_x.min(x);
                min_y = min_y.min(y);
                max_x = max_x.max(x);
                max_y = max_y.max(y);
            }
        }
    }
    let scale = 200.0 / size as f32;
    let ink_bbox = if ink_pixels == 0 {
        [0.0, 0.0, 200.0, 200.0]
    } else {
        [
            min_x as f32 * scale,
            min_y as f32 * scale,
            (max_x + 1) as f32 * scale,
            (max_y + 1) as f32 * scale,
        ]
    };
    let ink_ratio = ink_pixels as f32 / (w * h) as f32;

    GlyphFeatures {
        size,
        ink: ink.to_vec(),
        sdf,
        skeleton,
        orient_x,
        orient_y,
        cc_labels,
        cc_count,
        ink_bbox,
        ink_ratio,
    }
}

pub fn downsample_ink_half(ink: &[f32], size: u32) -> Vec<f32> {
    let s = size as usize;
    let hs = s / 2;
    let mut out = vec![0.0f32; hs * hs];
    for y in 0..hs {
        for x in 0..hs {
            let v = 0.25
                * (ink[(2 * y) * s + (2 * x)]
                    + ink[(2 * y) * s + (2 * x + 1)]
                    + ink[(2 * y + 1) * s + (2 * x)]
                    + ink[(2 * y + 1) * s + (2 * x + 1)]);
            out[y * hs + x] = v;
        }
    }
    out
}

pub fn build_target_glyph(
    id: impl Into<String>,
    ink_128: Vec<f32>,
    script_hint: ScriptHint,
    curve_ratio: f32,
    contour_count: usize,
    with_preview_png: bool,
) -> TargetGlyph {
    let ink_64 = downsample_ink_half(&ink_128, 128);
    let features_128 = extract_features_from_ink(&ink_128, 128);
    let features_64 = extract_features_from_ink(&ink_64, 64);
    let preview_png_data_url = if with_preview_png {
        Some(encode_ink_to_png_data_url(&ink_128, 128, [34, 211, 238]))
    } else {
        None
    };
    TargetGlyph {
        id: id.into(),
        script_hint,
        features_64,
        features_128,
        curve_ratio,
        contour_count,
        preview_png_data_url,
    }
}

pub fn encode_ink_to_png_data_url(ink: &[f32], size: u32, rgb: [u8; 3]) -> String {
    let mut rgba = Vec::with_capacity(ink.len() * 4);
    for &v in ink {
        let a = (v.clamp(0.0, 1.0) * 255.0).round() as u8;
        rgba.push(rgb[0]);
        rgba.push(rgb[1]);
        rgba.push(rgb[2]);
        rgba.push(a);
    }
    let mut png_bytes = Vec::new();
    let encoder = image::codecs::png::PngEncoder::new(&mut png_bytes);
    let _ = encoder.write_image(&rgba, size, size, ColorType::Rgba8.into());
    format!("data:image/png;base64,{}", BASE64.encode(png_bytes))
}

/// Exact 2D Euclidean distance transform via Felzenszwalb-Huttenlocher 1D parabola lower envelope.
pub fn edt_2d(mask: &[bool], w: usize, h: usize, foreground_is_zero: bool) -> Vec<f32> {
    const INF: f32 = 1e12;
    let n = w.max(h);
    let mut f = vec![0.0f32; n];
    let mut d = vec![0.0f32; n];
    let mut v = vec![0usize; n];
    let mut z = vec![0.0f32; n + 1];

    let mut grid = vec![0.0f32; w * h];
    for i in 0..(w * h) {
        let is_zero = if foreground_is_zero {
            mask[i]
        } else {
            !mask[i]
        };
        grid[i] = if is_zero { 0.0 } else { INF };
    }

    // Transform rows
    for y in 0..h {
        let row = &mut grid[y * w..(y + 1) * w];
        f[..w].copy_from_slice(row);
        edt_1d(&f[..w], &mut d[..w], &mut v, &mut z);
        row.copy_from_slice(&d[..w]);
    }

    // Transform columns
    for x in 0..w {
        for y in 0..h {
            f[y] = grid[y * w + x];
        }
        edt_1d(&f[..h], &mut d[..h], &mut v, &mut z);
        for y in 0..h {
            grid[y * w + x] = d[y].sqrt();
        }
    }
    grid
}

fn edt_1d(f: &[f32], d: &mut [f32], v: &mut [usize], z: &mut [f32]) {
    let n = f.len();
    if n == 0 {
        return;
    }
    let mut k = 0usize;
    v[0] = 0;
    z[0] = f32::NEG_INFINITY;
    z[1] = f32::INFINITY;

    for q in 1..n {
        let mut s;
        loop {
            let vk = v[k];
            let qf = q as f32;
            let vkf = vk as f32;
            s = ((f[q] + qf * qf) - (f[vk] + vkf * vkf)) / (2.0 * (qf - vkf));
            if s > z[k] || k == 0 {
                if s <= z[k] && k == 0 {
                    // Replace root parabola
                    break;
                }
                break;
            }
            k -= 1;
        }
        if k == 0 {
            let vk = v[0];
            let qf = q as f32;
            let vkf = vk as f32;
            let s0 = ((f[q] + qf * qf) - (f[vk] + vkf * vkf)) / (2.0 * (qf - vkf));
            if s0 <= z[0] {
                v[0] = q;
                z[0] = f32::NEG_INFINITY;
                z[1] = f32::INFINITY;
                continue;
            }
            s = s0;
        }
        k += 1;
        v[k] = q;
        z[k] = s;
        z[k + 1] = f32::INFINITY;
    }

    let mut k = 0usize;
    for (q, dst) in d.iter_mut().enumerate().take(n) {
        let qf = q as f32;
        while z[k + 1] < qf {
            k += 1;
        }
        let dx = qf - v[k] as f32;
        *dst = dx * dx + f[v[k]];
    }
}

pub fn compute_signed_distance(bin: &[bool], w: usize, h: usize) -> Vec<f32> {
    let has_fg = bin.iter().any(|&b| b);
    let has_bg = bin.iter().any(|&b| !b);
    if !has_fg {
        return vec![1.0; w * h];
    }
    if !has_bg {
        return vec![-1.0; w * h];
    }
    let dist_out = edt_2d(bin, w, h, true);
    let dist_in = edt_2d(bin, w, h, false);
    let norm = (w.max(h) as f32 / 4.0).max(1.0);
    dist_out
        .into_iter()
        .zip(dist_in)
        .zip(bin.iter())
        .map(|((dout, din), &fg)| {
            let signed = if fg { -din } else { dout };
            (signed / norm).clamp(-1.0, 1.0)
        })
        .collect()
}

pub fn zhang_suen_thinning(bin: &[bool], w: usize, h: usize) -> Vec<f32> {
    let mut img: Vec<u8> = bin.iter().map(|&b| u8::from(b)).collect();
    if w < 3 || h < 3 {
        return img.into_iter().map(|v| v as f32).collect();
    }
    let mut to_clear = Vec::new();
    for _iter in 0..64 {
        let mut changed = false;
        for step in 0..2 {
            to_clear.clear();
            for y in 1..(h - 1) {
                for x in 1..(w - 1) {
                    let idx = y * w + x;
                    if img[idx] == 0 {
                        continue;
                    }
                    let p2 = img[(y - 1) * w + x];
                    let p3 = img[(y - 1) * w + (x + 1)];
                    let p4 = img[y * w + (x + 1)];
                    let p5 = img[(y + 1) * w + (x + 1)];
                    let p6 = img[(y + 1) * w + x];
                    let p7 = img[(y + 1) * w + (x - 1)];
                    let p8 = img[y * w + (x - 1)];
                    let p9 = img[(y - 1) * w + (x - 1)];

                    let neighbors = p2 + p3 + p4 + p5 + p6 + p7 + p8 + p9;
                    if !(2..=6).contains(&neighbors) {
                        continue;
                    }
                    let seq = [p2, p3, p4, p5, p6, p7, p8, p9, p2];
                    let transitions = seq.windows(2).filter(|w| w[0] == 0 && w[1] == 1).count();
                    if transitions != 1 {
                        continue;
                    }
                    let cond = if step == 0 {
                        (p2 * p4 * p6 == 0) && (p4 * p6 * p8 == 0)
                    } else {
                        (p2 * p4 * p8 == 0) && (p2 * p6 * p8 == 0)
                    };
                    if cond {
                        to_clear.push(idx);
                    }
                }
            }
            if !to_clear.is_empty() {
                changed = true;
                for &idx in &to_clear {
                    img[idx] = 0;
                }
            }
        }
        if !changed {
            break;
        }
    }
    img.into_iter().map(|v| v as f32).collect()
}

pub fn compute_orientation_field(ink: &[f32], w: usize, h: usize) -> (Vec<f32>, Vec<f32>) {
    let mut ox = vec![0.0f32; w * h];
    let mut oy = vec![0.0f32; w * h];
    if w < 3 || h < 3 {
        return (ox, oy);
    }
    for y in 1..(h - 1) {
        for x in 1..(w - 1) {
            let at = |xx: usize, yy: usize| ink[yy * w + xx];
            let gx = -at(x - 1, y - 1) - 2.0 * at(x - 1, y) - at(x - 1, y + 1)
                + at(x + 1, y - 1)
                + 2.0 * at(x + 1, y)
                + at(x + 1, y + 1);
            let gy = -at(x - 1, y - 1) - 2.0 * at(x, y - 1) - at(x + 1, y - 1)
                + at(x - 1, y + 1)
                + 2.0 * at(x, y + 1)
                + at(x + 1, y + 1);
            let g2 = gx * gx + gy * gy;
            if g2 > 1e-4 {
                // Tangent angle is perpendicular to gradient: (-gy, gx)
                let tx = -gy;
                let ty = gx;
                let cos2 = (tx * tx - ty * ty) / g2;
                let sin2 = (2.0 * tx * ty) / g2;
                let mag = (g2.sqrt() * 0.35).min(1.0);
                ox[y * w + x] = cos2 * mag;
                oy[y * w + x] = sin2 * mag;
            }
        }
    }
    (ox, oy)
}

pub fn connected_components(bin: &[bool], w: usize, h: usize) -> (Vec<u32>, usize) {
    let mut labels = vec![0u32; w * h];
    let mut count = 0u32;
    let mut queue = VecDeque::new();
    for y in 0..h {
        for x in 0..w {
            let start = y * w + x;
            if !bin[start] || labels[start] != 0 {
                continue;
            }
            count += 1;
            labels[start] = count;
            queue.push_back((x, y));
            while let Some((cx, cy)) = queue.pop_front() {
                for dy in -1isize..=1 {
                    for dx in -1isize..=1 {
                        if dx == 0 && dy == 0 {
                            continue;
                        }
                        let nx = cx as isize + dx;
                        let ny = cy as isize + dy;
                        if nx >= 0 && ny >= 0 && (nx as usize) < w && (ny as usize) < h {
                            let nidx = ny as usize * w + nx as usize;
                            if bin[nidx] && labels[nidx] == 0 {
                                labels[nidx] = count;
                                queue.push_back((nx as usize, ny as usize));
                            }
                        }
                    }
                }
            }
        }
    }
    (labels, count as usize)
}

pub fn largest_blob_area(mask: &[bool], w: usize, h: usize) -> usize {
    let (labels, count) = connected_components(mask, w, h);
    if count == 0 {
        return 0;
    }
    let mut areas = vec![0usize; count + 1];
    for &lbl in &labels {
        if lbl > 0 {
            areas[lbl as usize] += 1;
        }
    }
    areas.into_iter().max().unwrap_or(0)
}

pub fn normalize_points_to_kage(pts: &[Point], bbox: [f32; 4], pad: f32) -> Vec<Point> {
    let bw = (bbox[2] - bbox[0]).max(1e-3);
    let bh = (bbox[3] - bbox[1]).max(1e-3);
    let target_span = 200.0 - 2.0 * pad;
    let scale = (target_span / bw).min(target_span / bh);
    let ox = pad + (target_span - bw * scale) * 0.5;
    let oy = pad + (target_span - bh * scale) * 0.5;
    pts.iter()
        .map(|p| Point::new(ox + (p.x - bbox[0]) * scale, oy + (p.y - bbox[1]) * scale))
        .collect()
}
