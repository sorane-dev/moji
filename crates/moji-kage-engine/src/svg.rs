use std::fmt::Write;

use kurbo::{BezPath, PathEl};

const MAX_ABS_SCALED: f64 = (i64::MAX / 2) as f64;

#[inline]
fn push_coord_2dp(out: &mut String, v: f64) {
    if !v.is_finite() {
        out.push('0');
        return;
    }
    let scaled = (v * 100.0).round();
    if !scaled.is_finite() || scaled.abs() >= MAX_ABS_SCALED {
        let _ = write!(out, "{v:.2}");
        return;
    }
    let q = scaled as i64;
    if q == 0 {
        out.push('0');
        return;
    }
    if q < 0 {
        out.push('-');
    }
    let abs_q = q.unsigned_abs();
    let int_part = abs_q / 100;
    let frac = (abs_q % 100) as u8;

    if int_part == 0 {
        out.push('0');
    } else {
        let mut buf = [0u8; 20];
        let mut pos = buf.len();
        let mut n = int_part;
        while n > 0 {
            pos -= 1;
            buf[pos] = b'0' + (n % 10) as u8;
            n /= 10;
        }
        // SAFETY: `buf[pos..]` only contains ASCII digits `b'0'..=b'9'`.
        let s = unsafe { std::str::from_utf8_unchecked(&buf[pos..]) };
        out.push_str(s);
    }

    if frac != 0 {
        out.push('.');
        let d1 = frac / 10;
        let d2 = frac % 10;
        out.push((b'0' + d1) as char);
        if d2 != 0 {
            out.push((b'0' + d2) as char);
        }
    }
}

/// Append a `kurbo::BezPath` as an SVG `d` attribute string into `out`.
pub fn write_svg_path(path: &BezPath, out: &mut String) {
    for el in path.elements() {
        match *el {
            PathEl::MoveTo(p) => {
                out.push('M');
                push_coord_2dp(out, p.x);
                out.push(',');
                push_coord_2dp(out, p.y);
            }
            PathEl::LineTo(p) => {
                out.push('L');
                push_coord_2dp(out, p.x);
                out.push(',');
                push_coord_2dp(out, p.y);
            }
            PathEl::QuadTo(p1, p2) => {
                out.push('Q');
                push_coord_2dp(out, p1.x);
                out.push(',');
                push_coord_2dp(out, p1.y);
                out.push(' ');
                push_coord_2dp(out, p2.x);
                out.push(',');
                push_coord_2dp(out, p2.y);
            }
            PathEl::CurveTo(p1, p2, p3) => {
                out.push('C');
                push_coord_2dp(out, p1.x);
                out.push(',');
                push_coord_2dp(out, p1.y);
                out.push(' ');
                push_coord_2dp(out, p2.x);
                out.push(',');
                push_coord_2dp(out, p2.y);
                out.push(' ');
                push_coord_2dp(out, p3.x);
                out.push(',');
                push_coord_2dp(out, p3.y);
            }
            PathEl::ClosePath => {
                out.push('Z');
            }
        }
    }
}

/// Convert a `kurbo::BezPath` into a compact SVG `d` attribute string.
pub fn to_svg_path(path: &BezPath) -> String {
    let mut out = String::with_capacity(path.elements().len() * 16);
    write_svg_path(path, &mut out);
    out
}

/// Wrap a `kurbo::BezPath` (in 200x200 KAGE space) into a standalone SVG document.
pub fn to_svg_document(path: &BezPath, pixel_size: f64) -> String {
    let mut out = String::with_capacity(140 + path.elements().len() * 16);
    let _ = write!(
        out,
        "<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 200 200\" width=\"{pixel_size}\" height=\"{pixel_size}\">\n  <path d=\""
    );
    write_svg_path(path, &mut out);
    out.push_str("\" fill=\"black\" fill-rule=\"nonzero\"/>\n</svg>\n");
    out
}
