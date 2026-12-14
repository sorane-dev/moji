//! Width variation along dots and sweeps. The three stations follow the
//! Bézier parameter used by the pen, independent of the glyph's orientation.
use crate::{
    measure::{Metrics, quantile},
    profile::Profile,
};
use kurbo::{Affine, ParamCurve, PathSeg, Point, Vec2};
use moji_kage_engine::{rasterize_path_u8, render_styled_strokes, stroke_centerline};
use moji_kage_format::{ExpandResult, ExpandedStroke};

pub const STATIONS: [f64; 3] = [0.23, 0.5, 0.77];

/// Dot, left sweep, right sweep. Exclude multi-segment strokes and hooks.
pub fn role(s: &ExpandedStroke) -> Option<usize> {
    if !matches!(
        s,
        ExpandedStroke::QuadCurve { .. } | ExpandedStroke::CubicCurve { .. }
    ) {
        return None;
    }
    let (a, b) = (s.start_point(), s.end_point());
    if (a.x - b.x).hypot(a.y - b.y) < 12. {
        return None;
    }
    match (s.head().base, s.tail().base) {
        (7, 8) if b.y > a.y => Some(0),
        (_, 7) if b.y > a.y + 7. => Some(1),
        (7, 0) if b.x > a.x + 15. && b.y >= a.y - 5. => Some(2),
        _ => None,
    }
}

fn tangent(path: &PathSeg, t: f64) -> Vec2 {
    let d = path.eval(t + 0.015) - path.eval(t - 0.015);
    d / d.hypot().max(0.0001)
}

pub fn descriptors(s: &ExpandedStroke) -> [f32; 8] {
    let mut out = [0.; 8];
    if let Some(role) = role(s) {
        let path = stroke_centerline(s).segments().next().unwrap();
        for (k, t) in STATIONS.iter().enumerate() {
            let v = tangent(&path, *t);
            out[k * 2] = v.x as f32;
            out[k * 2 + 1] = v.y as f32;
        }
        out[6] = (role == 0) as u8 as f32;
        out[7] = (role == 2) as u8 as f32;
    }
    out
}

/// Align only the common em and the two low-order moments for weak labels.
/// The inference path never has access to a target font or target pixels.
pub fn frame(p: Profile, base: Metrics, target: Metrics) -> Affine {
    let style = p.params();
    let (m, g) = (style.mincho, style.gothic);
    let (sx, sy, ox, oy) = if p.mincho {
        (m.scale_x, m.scale_y, m.offset_x, m.offset_y)
    } else {
        (g.scale_x, g.scale_y, g.offset_x, g.offset_y)
    };
    let factor = |k: usize| (target.spread[k] / base.spread[k].max(10.)).clamp(0.88, 1.14) as f64;
    let (x, y) = (factor(0), factor(1));
    Affine::new([
        sx * x,
        0.,
        0.,
        sy * y,
        (100. * (1. - sx) + ox - base.center[0] as f64) * x + target.center[0] as f64,
        (100. * (1. - sy) + oy - base.center[1] as f64) * y + target.center[1] as f64,
    ])
}

fn alpha(img: &[u8], p: Point) -> f32 {
    let x = p.x - 0.5;
    let y = p.y - 0.5;
    if !(0.0..199.0).contains(&x) || !(0.0..199.0).contains(&y) {
        return 0.;
    }
    let i = y as usize * 200 + x as usize;
    let (u, v) = (x.fract() as f32, y.fract() as f32);
    let lerp = |j: usize| img[j] as f32 * (1. - u) + img[j + 1] as f32 * u;
    (1. - v) * lerp(i) + v * lerp(i + 200)
}

/// Subpixel black run through the nearest sufficiently dark segment.
fn width(img: &[u8], q: Point, normal: Vec2) -> Option<f32> {
    let value = |d: i32| alpha(img, q + normal * d as f64);
    let at = (0..=10).flat_map(|d| [d, -d]).find(|&d| value(d) >= 128.)?;
    let mut lo = at;
    let mut hi = at;
    while lo >= -25 && value(lo - 1) >= 128. {
        lo -= 1;
    }
    while hi <= 25 && value(hi + 1) >= 128. {
        hi += 1;
    }
    if (hi + lo).abs() > 23 || hi - lo > 36 || hi == lo {
        return None;
    }
    Some((hi - lo - 1) as f32 + (value(lo - 1) + value(lo) + value(hi) + value(hi + 1)) / 255.)
}

pub fn widths(img: &[u8], s: &ExpandedStroke, transform: Affine) -> [f32; 3] {
    if role(s).is_none() {
        return [0.; 3];
    }
    let path = (transform * stroke_centerline(s))
        .segments()
        .next()
        .unwrap();
    STATIONS.map(|station| {
        let mut w = vec![];
        for d in -2..=2 {
            let t = station + 0.04 * d as f64;
            let tan = tangent(&path, t);
            let n = Vec2::new(-tan.y, tan.x);
            if let Some(value) = width(img, path.eval(t), n) {
                w.push(value);
            }
        }
        if w.len() < 3 {
            0.
        } else {
            quantile(&mut w, 0.35).unwrap()
        }
    })
}

/// Observe ratios to the isolated pen width. Mask regions obscured by another
/// stroke, unreliable intervals, and unusually wide merged cross-sections.
pub fn observations(
    g: &ExpandResult,
    p: Profile,
    base: Metrics,
    target: Metrics,
    prior: &[u8],
    img: &[u8],
) -> Vec<[f32; 3]> {
    let generated = render_styled_strokes(&g.strokes, &g.source_entry_indices, p.params());
    let guide = frame(p, base, base);
    let real = frame(p, base, target);
    g.strokes
        .iter()
        .zip(generated.strokes)
        .map(|(s, stroke)| {
            if role(s).is_none() {
                return [0.; 3];
            }
            let isolated = widths(&rasterize_path_u8(&stroke.outline, 200), s, guide);
            let calib = widths(prior, s, guide);
            let actual = widths(img, s, real);
            std::array::from_fn(|k| {
                let w = actual[k];
                let b = isolated[k];
                if b < 1.5
                    || (calib[k] - b).abs() > 0.25 * b + 0.4
                    || w < 1.5
                    || w > 1.58 * p.vertical + 0.8
                    || !(0.43..2.15).contains(&(w / b))
                {
                    0.
                } else {
                    w / b
                }
            })
        })
        .collect()
}
