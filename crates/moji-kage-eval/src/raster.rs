use std::fs::{self, File};
use std::io::BufWriter;
use std::path::Path;

use kurbo::BezPath;

use crate::EvalError;

/// Rasterize a KAGE-space `[0, 200]` `BezPath` into a `size x size` grayscale alpha buffer (`0..=255`).
pub fn rasterize_kage_path(path: &BezPath, size: u32) -> Vec<u8> {
    moji_kage_engine::raster::rasterize_path_u8(path, size)
}

pub fn encode_png_rgba(width: u32, height: u32, rgba: &[u8]) -> Result<Vec<u8>, EvalError> {
    let mut out = Vec::new();
    {
        let mut encoder = png::Encoder::new(&mut out, width, height);
        encoder.set_color(png::ColorType::Rgba);
        encoder.set_depth(png::BitDepth::Eight);
        let mut writer = encoder
            .write_header()
            .map_err(|e| EvalError::Png(e.to_string()))?;
        writer
            .write_image_data(rgba)
            .map_err(|e| EvalError::Png(e.to_string()))?;
    }
    Ok(out)
}

pub fn write_png_rgba(path: &Path, width: u32, height: u32, rgba: &[u8]) -> Result<(), EvalError> {
    let file = File::create(path)?;
    let w = BufWriter::new(file);
    let mut encoder = png::Encoder::new(w, width, height);
    encoder.set_color(png::ColorType::Rgba);
    encoder.set_depth(png::BitDepth::Eight);
    let mut writer = encoder
        .write_header()
        .map_err(|e| EvalError::Png(e.to_string()))?;
    writer
        .write_image_data(rgba)
        .map_err(|e| EvalError::Png(e.to_string()))?;
    Ok(())
}

/// Encode a grayscale luminance buffer (`0 = black, 255 = white`, `width * height` bytes)
/// into a 4-bit (16-level) grayscale PNG.
pub fn encode_png_gray4(width: u32, height: u32, gray: &[u8]) -> Result<Vec<u8>, EvalError> {
    let w = width as usize;
    let h = height as usize;
    let expected = w
        .checked_mul(h)
        .ok_or_else(|| EvalError::Png("image dimensions overflow".to_string()))?;
    if gray.len() != expected {
        return Err(EvalError::Png(format!(
            "expected {expected} grayscale bytes for {width}x{height}, got {}",
            gray.len()
        )));
    }

    let row_bytes = w.div_ceil(2);
    let mut packed = vec![0u8; row_bytes * h];
    for y in 0..h {
        let src_row = &gray[y * w..(y + 1) * w];
        let dst_row = &mut packed[y * row_bytes..(y + 1) * row_bytes];
        for x in 0..w {
            let q = ((u16::from(src_row[x]) * 15 + 127) / 255) as u8;
            if x.is_multiple_of(2) {
                dst_row[x / 2] = q << 4;
            } else {
                dst_row[x / 2] |= q & 0x0F;
            }
        }
    }

    let mut out = Vec::new();
    {
        let mut encoder = png::Encoder::new(&mut out, width, height);
        encoder.set_color(png::ColorType::Grayscale);
        encoder.set_depth(png::BitDepth::Four);
        encoder.set_compression(png::Compression::Fast);
        let mut writer = encoder
            .write_header()
            .map_err(|e| EvalError::Png(e.to_string()))?;
        writer
            .write_image_data(&packed)
            .map_err(|e| EvalError::Png(e.to_string()))?;
    }
    Ok(out)
}

/// Encode a grayscale luminance buffer (`0 = black, 255 = white`, `width * height` bytes)
/// into a 4-bit grayscale PNG file on disk.
pub fn write_png_gray4(path: &Path, width: u32, height: u32, gray: &[u8]) -> Result<(), EvalError> {
    let bytes = encode_png_gray4(width, height, gray)?;
    fs::write(path, bytes)?;
    Ok(())
}

/// Convert a grayscale ink mask (`0 = white bg, 255 = black ink`) to opaque RGBA.
pub fn grayscale_ink_to_rgba(mask: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(mask.len() * 4);
    for &v in mask {
        let g = 255 - v;
        out.extend_from_slice(&[g, g, g, 255]);
    }
    out
}

/// Render a `side x side` opaque RGB diff RGBA buffer (green=match, red=GEN only, blue=REF only)
/// with a subtle 1px border.
pub fn render_diff_rgba(gen_m: &[u8], ref_m: &[u8], side: u32) -> Vec<u8> {
    let mut rgba = vec![255u8; (side as usize) * (side as usize) * 4];
    if side == 0 {
        return rgba;
    }
    blit_diff(&mut rgba, side, side, 0, 0, side, gen_m, ref_m);
    if side > 1 {
        let border = [220, 216, 208];
        fill_rect(&mut rgba, side, side, 0, 0, side, 1, border);
        fill_rect(&mut rgba, side, side, 0, side - 1, side, 1, border);
        fill_rect(&mut rgba, side, side, 0, 0, 1, side, border);
        fill_rect(&mut rgba, side, side, side - 1, 0, 1, side, border);
    }
    rgba
}

/// Render a horizontal 3-panel strip `[GEN | REF | DIFF]` of size `(side * 3 + 4) x side`.
pub fn render_trio_rgba(gen_m: &[u8], ref_m: &[u8], side: u32) -> (u32, u32, Vec<u8>) {
    if side == 0 {
        return (0, 0, Vec::new());
    }
    let w = side * 3 + 4;
    let h = side;
    let mut rgba = vec![255u8; (w as usize) * (h as usize) * 4];
    blit_ink(&mut rgba, w, h, 0, 0, side, gen_m);
    blit_ink(&mut rgba, w, h, side + 2, 0, side, ref_m);
    blit_diff(&mut rgba, w, h, side * 2 + 4, 0, side, gen_m, ref_m);
    let divider = [230, 226, 218];
    fill_rect(&mut rgba, w, h, side, 0, 2, h, divider);
    fill_rect(&mut rgba, w, h, side * 2 + 2, 0, 2, h, divider);
    (w, h, rgba)
}

/// Row entry for contact sheet rendering.
pub struct ContactSheetRow<'a> {
    pub label: &'a str,
    pub gen_128: &'a [u8],
    pub ref_128: &'a [u8],
    pub gen_24: &'a [u8],
    pub ref_24: &'a [u8],
}

/// Render a multi-row diagnostic PNG (`Label | Gen 128 | Ref 128 | RGB Diff | 24px Gen | 24px Ref`).
pub fn render_contact_sheet(rows: &[ContactSheetRow<'_>], title: &str) -> (u32, u32, Vec<u8>) {
    let cell = 128u32;
    let label_w = 240u32;
    let pad = 8u32;
    let small_cell = 64u32; // contains centered 24x24 (scaled 2x to 48px) and raw 24px
    let header_h = 48u32;
    let row_h = cell + pad;
    let width = pad + label_w + pad + cell * 3 + pad * 3 + small_cell * 2 + pad * 2;
    let height = header_h + (rows.len() as u32).max(1) * row_h + pad;

    let mut rgba = vec![248u8; (width * height * 4) as usize];
    // Header text
    draw_text(&mut rgba, width, height, pad, 6, title, 2, [30, 30, 30]);
    draw_text(
        &mut rgba,
        width,
        height,
        pad + label_w + pad + 32,
        26,
        "GEN",
        2,
        [40, 40, 40],
    );
    draw_text(
        &mut rgba,
        width,
        height,
        pad + label_w + pad * 2 + cell + 32,
        26,
        "REF",
        2,
        [40, 40, 40],
    );
    draw_text(
        &mut rgba,
        width,
        height,
        pad + label_w + pad * 3 + cell * 2 + 24,
        26,
        "DIFF",
        2,
        [40, 40, 40],
    );
    draw_text(
        &mut rgba,
        width,
        height,
        pad + label_w + pad * 4 + cell * 3 + 4,
        26,
        "24G",
        2,
        [40, 40, 40],
    );
    draw_text(
        &mut rgba,
        width,
        height,
        pad + label_w + pad * 5 + cell * 3 + small_cell + 4,
        26,
        "24R",
        2,
        [40, 40, 40],
    );

    for (idx, row) in rows.iter().enumerate() {
        let y0 = header_h + idx as u32 * row_h;
        let x_label = pad;
        let x_gen = pad + label_w + pad;
        let x_ref = x_gen + cell + pad;
        let x_diff = x_ref + cell + pad;
        let x_24g = x_diff + cell + pad;
        let x_24r = x_24g + small_cell + pad;

        // Subtle separator line
        fill_rect(
            &mut rgba,
            width,
            height,
            0,
            y0 - 2,
            width,
            1,
            [220, 220, 220],
        );

        // Label (up to 2 lines if contains '\n')
        for (li, line) in row.label.lines().take(3).enumerate() {
            draw_text(
                &mut rgba,
                width,
                height,
                x_label,
                y0 + 14 + li as u32 * 22,
                line,
                2,
                [25, 25, 25],
            );
        }

        // White canvas boxes with 1px frame
        draw_box(
            &mut rgba,
            width,
            height,
            x_gen,
            y0,
            cell,
            cell,
            [255, 255, 255],
            [200, 200, 200],
        );
        draw_box(
            &mut rgba,
            width,
            height,
            x_ref,
            y0,
            cell,
            cell,
            [255, 255, 255],
            [200, 200, 200],
        );
        draw_box(
            &mut rgba,
            width,
            height,
            x_diff,
            y0,
            cell,
            cell,
            [255, 255, 255],
            [200, 200, 200],
        );
        draw_box(
            &mut rgba,
            width,
            height,
            x_24g,
            y0 + 32,
            small_cell,
            small_cell,
            [255, 255, 255],
            [200, 200, 200],
        );
        draw_box(
            &mut rgba,
            width,
            height,
            x_24r,
            y0 + 32,
            small_cell,
            small_cell,
            [255, 255, 255],
            [200, 200, 200],
        );

        blit_ink(&mut rgba, width, height, x_gen, y0, cell, row.gen_128);
        blit_ink(&mut rgba, width, height, x_ref, y0, cell, row.ref_128);
        blit_diff(
            &mut rgba,
            width,
            height,
            x_diff,
            y0,
            cell,
            row.gen_128,
            row.ref_128,
        );

        // 24px crisp glyph + 2x preview inside the 64x64 small cell
        blit_ink(
            &mut rgba,
            width,
            height,
            x_24g + 20,
            y0 + 36,
            24,
            row.gen_24,
        );
        blit_ink(
            &mut rgba,
            width,
            height,
            x_24r + 20,
            y0 + 36,
            24,
            row.ref_24,
        );
    }

    (width, height, rgba)
}

/// Row entry for 3-column cross-style contact sheets (e.g. `REF | Mincho | Gothic | 24M | 24G`).
pub struct TriStyleContactRow<'a> {
    pub label: &'a str,
    pub col1_128: &'a [u8],
    pub col2_128: &'a [u8],
    pub col3_128: &'a [u8],
    pub col2_24: &'a [u8],
    pub col3_24: &'a [u8],
}

/// Render a multi-row diagnostic PNG (`Label | Col1 128 | Col2 128 | Col3 128 | 24px Col2 | 24px Col3`).
pub fn render_tri_style_contact_sheet(
    rows: &[TriStyleContactRow<'_>],
    title: &str,
    col_headers: [&str; 3],
) -> (u32, u32, Vec<u8>) {
    let cell = 128u32;
    let label_w = 240u32;
    let pad = 8u32;
    let small_cell = 64u32;
    let header_h = 48u32;
    let row_h = cell + pad;
    let width = pad + label_w + pad + cell * 3 + pad * 3 + small_cell * 2 + pad * 2;
    let height = header_h + (rows.len() as u32).max(1) * row_h + pad;

    let mut rgba = vec![248u8; (width * height * 4) as usize];
    draw_text(&mut rgba, width, height, pad, 6, title, 2, [30, 30, 30]);
    let x_c1 = pad + label_w + pad;
    let x_c2 = x_c1 + cell + pad;
    let x_c3 = x_c2 + cell + pad;
    let x_24_2 = x_c3 + cell + pad;
    let x_24_3 = x_24_2 + small_cell + pad;
    draw_text(
        &mut rgba,
        width,
        height,
        x_c1 + 24,
        26,
        col_headers[0],
        2,
        [40, 40, 40],
    );
    draw_text(
        &mut rgba,
        width,
        height,
        x_c2 + 18,
        26,
        col_headers[1],
        2,
        [40, 40, 40],
    );
    draw_text(
        &mut rgba,
        width,
        height,
        x_c3 + 18,
        26,
        col_headers[2],
        2,
        [40, 40, 40],
    );
    draw_text(
        &mut rgba,
        width,
        height,
        x_24_2 + 4,
        26,
        "24M",
        2,
        [40, 40, 40],
    );
    draw_text(
        &mut rgba,
        width,
        height,
        x_24_3 + 4,
        26,
        "24G",
        2,
        [40, 40, 40],
    );

    for (idx, row) in rows.iter().enumerate() {
        let y0 = header_h + idx as u32 * row_h;
        fill_rect(
            &mut rgba,
            width,
            height,
            0,
            y0 - 2,
            width,
            1,
            [220, 220, 220],
        );
        for (li, line) in row.label.lines().take(3).enumerate() {
            draw_text(
                &mut rgba,
                width,
                height,
                pad,
                y0 + 14 + li as u32 * 22,
                line,
                2,
                [25, 25, 25],
            );
        }
        draw_box(
            &mut rgba,
            width,
            height,
            x_c1,
            y0,
            cell,
            cell,
            [255, 255, 255],
            [200, 200, 200],
        );
        draw_box(
            &mut rgba,
            width,
            height,
            x_c2,
            y0,
            cell,
            cell,
            [255, 255, 255],
            [200, 200, 200],
        );
        draw_box(
            &mut rgba,
            width,
            height,
            x_c3,
            y0,
            cell,
            cell,
            [255, 255, 255],
            [200, 200, 200],
        );
        draw_box(
            &mut rgba,
            width,
            height,
            x_24_2,
            y0 + 32,
            small_cell,
            small_cell,
            [255, 255, 255],
            [200, 200, 200],
        );
        draw_box(
            &mut rgba,
            width,
            height,
            x_24_3,
            y0 + 32,
            small_cell,
            small_cell,
            [255, 255, 255],
            [200, 200, 200],
        );
        blit_ink(&mut rgba, width, height, x_c1, y0, cell, row.col1_128);
        blit_ink(&mut rgba, width, height, x_c2, y0, cell, row.col2_128);
        blit_ink(&mut rgba, width, height, x_c3, y0, cell, row.col3_128);
        blit_ink(
            &mut rgba,
            width,
            height,
            x_24_2 + 20,
            y0 + 36,
            24,
            row.col2_24,
        );
        blit_ink(
            &mut rgba,
            width,
            height,
            x_24_3 + 20,
            y0 + 36,
            24,
            row.col3_24,
        );
    }

    (width, height, rgba)
}

fn set_px(rgba: &mut [u8], w: u32, h: u32, x: u32, y: u32, rgb: [u8; 3]) {
    if x < w && y < h {
        let idx = ((y * w + x) * 4) as usize;
        rgba[idx] = rgb[0];
        rgba[idx + 1] = rgb[1];
        rgba[idx + 2] = rgb[2];
        rgba[idx + 3] = 255;
    }
}

#[allow(clippy::too_many_arguments)]
fn fill_rect(rgba: &mut [u8], w: u32, h: u32, x0: u32, y0: u32, rw: u32, rh: u32, rgb: [u8; 3]) {
    for y in y0..y0.saturating_add(rh).min(h) {
        for x in x0..x0.saturating_add(rw).min(w) {
            set_px(rgba, w, h, x, y, rgb);
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn draw_box(
    rgba: &mut [u8],
    w: u32,
    h: u32,
    x0: u32,
    y0: u32,
    bw: u32,
    bh: u32,
    bg: [u8; 3],
    border: [u8; 3],
) {
    fill_rect(rgba, w, h, x0, y0, bw, bh, bg);
    fill_rect(rgba, w, h, x0, y0, bw, 1, border);
    fill_rect(rgba, w, h, x0, y0 + bh - 1, bw, 1, border);
    fill_rect(rgba, w, h, x0, y0, 1, bh, border);
    fill_rect(rgba, w, h, x0 + bw - 1, y0, 1, bh, border);
}

fn blit_ink(rgba: &mut [u8], w: u32, h: u32, x0: u32, y0: u32, side: u32, mask: &[u8]) {
    if mask.len() != (side * side) as usize {
        return;
    }
    for py in 0..side {
        for px in 0..side {
            let a = mask[(py * side + px) as usize];
            if a > 0 {
                let g = 255 - a;
                set_px(rgba, w, h, x0 + px, y0 + py, [g, g, g]);
            }
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn blit_diff(
    rgba: &mut [u8],
    w: u32,
    h: u32,
    x0: u32,
    y0: u32,
    side: u32,
    gen_m: &[u8],
    ref_m: &[u8],
) {
    if gen_m.len() != (side * side) as usize || ref_m.len() != (side * side) as usize {
        return;
    }
    for py in 0..side {
        for px in 0..side {
            let i = (py * side + px) as usize;
            let g = gen_m[i] as f32 / 255.0;
            let r = ref_m[i] as f32 / 255.0;
            if g < 0.02 && r < 0.02 {
                continue;
            }
            let both = g.min(r);
            let gen_only = (g - r).max(0.0);
            let ref_only = (r - g).max(0.0);
            // White background blended with: green (match), red (gen extra), blue (ref missing)
            let cr = 255.0 - both * 210.0 - ref_only * 215.0;
            let cg = 255.0 - both * 85.0 - gen_only * 215.0 - ref_only * 180.0;
            let cb = 255.0 - both * 210.0 - gen_only * 215.0;
            set_px(
                rgba,
                w,
                h,
                x0 + px,
                y0 + py,
                [
                    cr.clamp(0.0, 255.0) as u8,
                    cg.clamp(0.0, 255.0) as u8,
                    cb.clamp(0.0, 255.0) as u8,
                ],
            );
        }
    }
}

fn glyph_5x7(ch: char) -> [u8; 7] {
    match ch {
        '0' => [
            0b01110, 0b10001, 0b10011, 0b10101, 0b11001, 0b10001, 0b01110,
        ],
        '1' => [
            0b00100, 0b01100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110,
        ],
        '2' => [
            0b01110, 0b10001, 0b00001, 0b00110, 0b01000, 0b10000, 0b11111,
        ],
        '3' => [
            0b11110, 0b00001, 0b00001, 0b01110, 0b00001, 0b00001, 0b11110,
        ],
        '4' => [
            0b00010, 0b00110, 0b01010, 0b10010, 0b11111, 0b00010, 0b00010,
        ],
        '5' => [
            0b11111, 0b10000, 0b11110, 0b00001, 0b00001, 0b10001, 0b01110,
        ],
        '6' => [
            0b00110, 0b01000, 0b10000, 0b11110, 0b10001, 0b10001, 0b01110,
        ],
        '7' => [
            0b11111, 0b00001, 0b00010, 0b00100, 0b01000, 0b01000, 0b01000,
        ],
        '8' => [
            0b01110, 0b10001, 0b10001, 0b01110, 0b10001, 0b10001, 0b01110,
        ],
        '9' => [
            0b01110, 0b10001, 0b10001, 0b01111, 0b00001, 0b00010, 0b01100,
        ],
        'A' | 'a' => [
            0b01110, 0b10001, 0b10001, 0b11111, 0b10001, 0b10001, 0b10001,
        ],
        'B' | 'b' => [
            0b11110, 0b10001, 0b10001, 0b11110, 0b10001, 0b10001, 0b11110,
        ],
        'C' | 'c' => [
            0b01110, 0b10001, 0b10000, 0b10000, 0b10000, 0b10001, 0b01110,
        ],
        'D' | 'd' => [
            0b11100, 0b10010, 0b10001, 0b10001, 0b10001, 0b10010, 0b11100,
        ],
        'E' | 'e' => [
            0b11111, 0b10000, 0b10000, 0b11110, 0b10000, 0b10000, 0b11111,
        ],
        'F' | 'f' => [
            0b11111, 0b10000, 0b10000, 0b11110, 0b10000, 0b10000, 0b10000,
        ],
        'G' | 'g' => [
            0b01110, 0b10001, 0b10000, 0b10111, 0b10001, 0b10001, 0b01110,
        ],
        'H' | 'h' => [
            0b10001, 0b10001, 0b10001, 0b11111, 0b10001, 0b10001, 0b10001,
        ],
        'I' | 'i' => [
            0b01110, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110,
        ],
        'J' | 'j' => [
            0b00111, 0b00010, 0b00010, 0b00010, 0b10010, 0b10010, 0b01100,
        ],
        'K' | 'k' => [
            0b10001, 0b10010, 0b10100, 0b11000, 0b10100, 0b10010, 0b10001,
        ],
        'L' | 'l' => [
            0b10000, 0b10000, 0b10000, 0b10000, 0b10000, 0b10000, 0b11111,
        ],
        'M' | 'm' => [
            0b10001, 0b11011, 0b10101, 0b10101, 0b10001, 0b10001, 0b10001,
        ],
        'N' | 'n' => [
            0b10001, 0b11001, 0b10101, 0b10011, 0b10001, 0b10001, 0b10001,
        ],
        'O' | 'o' => [
            0b01110, 0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01110,
        ],
        'P' | 'p' => [
            0b11110, 0b10001, 0b10001, 0b11110, 0b10000, 0b10000, 0b10000,
        ],
        'Q' | 'q' => [
            0b01110, 0b10001, 0b10001, 0b10001, 0b10101, 0b10010, 0b01101,
        ],
        'R' | 'r' => [
            0b11110, 0b10001, 0b10001, 0b11110, 0b10100, 0b10010, 0b10001,
        ],
        'S' | 's' => [
            0b01111, 0b10000, 0b10000, 0b01110, 0b00001, 0b00001, 0b11110,
        ],
        'T' | 't' => [
            0b11111, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100,
        ],
        'U' | 'u' => [
            0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01110,
        ],
        'V' | 'v' => [
            0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01010, 0b00100,
        ],
        'W' | 'w' => [
            0b10001, 0b10001, 0b10001, 0b10101, 0b10101, 0b11011, 0b10001,
        ],
        'X' | 'x' => [
            0b10001, 0b10001, 0b01010, 0b00100, 0b01010, 0b10001, 0b10001,
        ],
        'Y' | 'y' => [
            0b10001, 0b10001, 0b01010, 0b00100, 0b00100, 0b00100, 0b00100,
        ],
        'Z' | 'z' => [
            0b11111, 0b00001, 0b00010, 0b00100, 0b01000, 0b10000, 0b11111,
        ],
        '-' => [
            0b00000, 0b00000, 0b00000, 0b11111, 0b00000, 0b00000, 0b00000,
        ],
        '+' => [
            0b00000, 0b00100, 0b00100, 0b11111, 0b00100, 0b00100, 0b00000,
        ],
        '=' => [
            0b00000, 0b00000, 0b11111, 0b00000, 0b11111, 0b00000, 0b00000,
        ],
        '.' => [
            0b00000, 0b00000, 0b00000, 0b00000, 0b00000, 0b01100, 0b01100,
        ],
        ',' => [
            0b00000, 0b00000, 0b00000, 0b00000, 0b00100, 0b00100, 0b01000,
        ],
        ':' => [
            0b00000, 0b01100, 0b01100, 0b00000, 0b01100, 0b01100, 0b00000,
        ],
        '/' => [
            0b00001, 0b00010, 0b00010, 0b00100, 0b01000, 0b01000, 0b10000,
        ],
        '_' => [
            0b00000, 0b00000, 0b00000, 0b00000, 0b00000, 0b00000, 0b11111,
        ],
        '(' => [
            0b00010, 0b00100, 0b01000, 0b01000, 0b01000, 0b00100, 0b00010,
        ],
        ')' => [
            0b01000, 0b00100, 0b00010, 0b00010, 0b00010, 0b00100, 0b01000,
        ],
        _ => [0b00000; 7],
    }
}

#[allow(clippy::too_many_arguments)]
fn draw_text(
    rgba: &mut [u8],
    w: u32,
    h: u32,
    x0: u32,
    y0: u32,
    text: &str,
    scale: u32,
    rgb: [u8; 3],
) {
    let mut cx = x0;
    for ch in text.chars() {
        if cx + 6 * scale >= w {
            break;
        }
        let rows = glyph_5x7(ch);
        for (ry, bits) in rows.iter().enumerate() {
            for rx in 0..5 {
                if (bits >> (4 - rx)) & 1 == 1 {
                    fill_rect(
                        rgba,
                        w,
                        h,
                        cx + rx * scale,
                        y0 + ry as u32 * scale,
                        scale,
                        scale,
                        rgb,
                    );
                }
            }
        }
        cx += 6 * scale;
    }
}
