use crate::error::GlyphIoError;
use crate::target::{build_target_glyph, ScriptHint, TargetGlyph};

pub fn load_image_bytes(
    id: &str,
    bytes: &[u8],
    script_hint: ScriptHint,
) -> Result<TargetGlyph, GlyphIoError> {
    let img = image::load_from_memory(bytes)?.to_rgba8();
    let w = img.width() as usize;
    let h = img.height() as usize;
    if w == 0 || h == 0 {
        return Err(GlyphIoError::Format("empty image".into()));
    }

    // Check if alpha channel encodes the glyph silhouette over transparent bg.
    let mut min_a = 255u8;
    let mut max_a = 0u8;
    for p in img.pixels() {
        min_a = min_a.min(p[3]);
        max_a = max_a.max(p[3]);
    }
    let use_alpha = max_a > 200 && min_a < 40;

    let mut raw = vec![0.0f32; w * h];
    if use_alpha {
        for (i, p) in img.pixels().enumerate() {
            raw[i] = p[3] as f32 / 255.0;
        }
    } else {
        let mut lum = vec![0.0f32; w * h];
        let mut border_sum = 0.0f32;
        let mut border_cnt = 0usize;
        for y in 0..h {
            for x in 0..w {
                let p = img.get_pixel(x as u32, y as u32);
                let l = (0.299 * p[0] as f32 + 0.587 * p[1] as f32 + 0.114 * p[2] as f32) / 255.0;
                lum[y * w + x] = l;
                if x == 0 || y == 0 || x + 1 == w || y + 1 == h {
                    border_sum += l;
                    border_cnt += 1;
                }
            }
        }
        let border_mean = border_sum / border_cnt.max(1) as f32;
        let dark_on_light = border_mean >= 0.5;
        for (dst, &l) in raw.iter_mut().zip(lum.iter()) {
            *dst = if dark_on_light { 1.0 - l } else { l };
        }
    }

    // Otsu threshold to suppress scan paper grain while preserving anti-aliased strokes.
    let thr = otsu_threshold(&raw);
    let mut clean = vec![0.0f32; w * h];
    let mut min_x = w;
    let mut min_y = h;
    let mut max_x = 0usize;
    let mut max_y = 0usize;
    let mut fg_count = 0usize;
    for y in 0..h {
        for x in 0..w {
            let v = raw[y * w + x];
            let norm = ((v - (thr - 0.15)) / 0.30).clamp(0.0, 1.0);
            clean[y * w + x] = norm;
            if v >= thr {
                fg_count += 1;
                min_x = min_x.min(x);
                min_y = min_y.min(y);
                max_x = max_x.max(x);
                max_y = max_y.max(y);
            }
        }
    }

    let size = 128usize;
    let mut ink_128 = vec![0.0f32; size * size];
    if fg_count > 0 {
        let bw = (max_x - min_x + 1) as f32;
        let bh = (max_y - min_y + 1) as f32;
        let pad = (16.0 / 200.0) * size as f32;
        let span = size as f32 - 2.0 * pad;
        let scale = (span / bw).min(span / bh);
        let ox = pad + (span - bw * scale) * 0.5;
        let oy = pad + (span - bh * scale) * 0.5;

        for y in 0..size {
            for x in 0..size {
                let sx = min_x as f32 + (x as f32 + 0.5 - ox) / scale - 0.5;
                let sy = min_y as f32 + (y as f32 + 0.5 - oy) / scale - 0.5;
                if sx >= 0.0 && sy >= 0.0 && sx < (w as f32 - 1.0) && sy < (h as f32 - 1.0) {
                    ink_128[y * size + x] = bilinear(&clean, w, h, sx, sy);
                }
            }
        }
    }

    let resolved_hint = if script_hint == ScriptHint::Unknown {
        ScriptHint::Kuzushiji
    } else {
        script_hint
    };

    Ok(build_target_glyph(
        id,
        ink_128,
        resolved_hint,
        0.5,
        1,
        true,
    ))
}

fn otsu_threshold(values: &[f32]) -> f32 {
    let mut hist = [0u32; 256];
    for &v in values {
        let bin = (v.clamp(0.0, 1.0) * 255.0).round() as usize;
        hist[bin] += 1;
    }
    let total = values.len() as f64;
    let sum_all: f64 = hist
        .iter()
        .enumerate()
        .map(|(i, &c)| i as f64 * c as f64)
        .sum();
    let mut sum_bg = 0.0f64;
    let mut w_bg = 0.0f64;
    let mut best_var = -1.0f64;
    let mut best_t = 128usize;

    for (t, &c) in hist.iter().enumerate() {
        w_bg += c as f64;
        if w_bg == 0.0 {
            continue;
        }
        let w_fg = total - w_bg;
        if w_fg == 0.0 {
            break;
        }
        sum_bg += t as f64 * c as f64;
        let m_bg = sum_bg / w_bg;
        let m_fg = (sum_all - sum_bg) / w_fg;
        let var = w_bg * w_fg * (m_bg - m_fg) * (m_bg - m_fg);
        if var > best_var {
            best_var = var;
            best_t = t;
        }
    }
    (best_t as f32 / 255.0).clamp(0.2, 0.8)
}

fn bilinear(buf: &[f32], w: usize, h: usize, x: f32, y: f32) -> f32 {
    let x0 = (x.floor() as usize).min(w - 1);
    let y0 = (y.floor() as usize).min(h - 1);
    let x1 = (x0 + 1).min(w - 1);
    let y1 = (y0 + 1).min(h - 1);
    let fx = x - x0 as f32;
    let fy = y - y0 as f32;
    let v00 = buf[y0 * w + x0];
    let v10 = buf[y0 * w + x1];
    let v01 = buf[y1 * w + x0];
    let v11 = buf[y1 * w + x1];
    (v00 * (1.0 - fx) + v10 * fx) * (1.0 - fy) + (v01 * (1.0 - fx) + v11 * fx) * fy
}
