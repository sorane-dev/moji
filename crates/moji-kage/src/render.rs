use kurbo::{CubicBez, ParamCurve, ParamCurveDeriv, Point as KPoint, QuadBez};
use serde::{Deserialize, Serialize};

use crate::model::{KageGlyph, KageStroke, Point, StrokeKind};
use crate::resolver::{resolve_glyph, ComponentStore, ExpandedStroke};
use crate::style::{FontStyle, StyleParams};

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct RenderedStroke {
    pub source_entry_idx: usize,
    pub kind: StrokeKind,
    pub head: u32,
    pub tail: u32,
    pub contours: Vec<Vec<Point>>,
    pub centerline: Vec<Point>,
}

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct RenderedGlyph {
    pub strokes: Vec<RenderedStroke>,
}

#[derive(Debug, Clone, Copy)]
struct SamplePt {
    pos: Point,
    tan: (f32, f32),
    t: f32,
}

pub fn render_glyph(
    glyph: &KageGlyph,
    store: &dyn ComponentStore,
    params: StyleParams,
) -> RenderedGlyph {
    let expanded = resolve_glyph(glyph, store, 16);
    render_expanded_strokes(&expanded, params)
}

pub fn render_expanded_strokes(expanded: &[ExpandedStroke], params: StyleParams) -> RenderedGlyph {
    let strokes = expanded
        .iter()
        .map(|item| render_single_stroke(&item.stroke, item.source_entry_idx, params))
        .collect();
    RenderedGlyph { strokes }
}

pub fn render_single_stroke(
    stroke: &KageStroke,
    source_entry_idx: usize,
    params: StyleParams,
) -> RenderedStroke {
    let samples = sample_stroke_centerline(stroke);
    let centerline: Vec<Point> = samples.iter().map(|s| s.pos).collect();

    if samples.len() < 2 {
        return RenderedStroke {
            source_entry_idx,
            kind: stroke.kind,
            head: stroke.head,
            tail: stroke.tail,
            contours: Vec::new(),
            centerline,
        };
    }

    let mut contours = Vec::new();
    let ribbon = build_variable_ribbon(stroke, &samples, params);
    if ribbon.len() >= 3 {
        contours.push(ribbon);
    }

    if params.style != FontStyle::Wireframe {
        add_head_ornaments(stroke, &samples, params, &mut contours);
        add_tail_ornaments(stroke, &samples, params, &mut contours);
    }

    for poly in &mut contours {
        ensure_cw_winding(poly);
    }

    RenderedStroke {
        source_entry_idx,
        kind: stroke.kind,
        head: stroke.head,
        tail: stroke.tail,
        contours,
        centerline,
    }
}

fn ensure_cw_winding(poly: &mut [Point]) {
    if poly.len() < 3 {
        return;
    }
    let mut area2 = 0.0f32;
    for i in 0..poly.len() {
        let a = poly[i];
        let b = poly[(i + 1) % poly.len()];
        area2 += a.x * b.y - b.x * a.y;
    }
    if area2 < 0.0 {
        poly.reverse();
    }
}

fn kp(p: Point) -> KPoint {
    KPoint::new(p.x as f64, p.y as f64)
}

fn normalize(dx: f32, dy: f32) -> (f32, f32) {
    let len = (dx * dx + dy * dy).sqrt();
    if len < 1e-4 {
        (1.0, 0.0)
    } else {
        (dx / len, dy / len)
    }
}

fn sample_stroke_centerline(stroke: &KageStroke) -> Vec<SamplePt> {
    let pts = &stroke.points;
    match stroke.kind {
        StrokeKind::Straight => {
            if pts.len() < 2 {
                return Vec::new();
            }
            let p0 = pts[0];
            let p1 = pts[1];
            let tan = normalize(p1.x - p0.x, p1.y - p0.y);
            let steps = 8usize;
            (0..=steps)
                .map(|i| {
                    let t = i as f32 / steps as f32;
                    SamplePt {
                        pos: p0.lerp(p1, t),
                        tan,
                        t,
                    }
                })
                .collect()
        }
        StrokeKind::Curve => {
            if pts.len() < 3 {
                return Vec::new();
            }
            let bez = QuadBez::new(kp(pts[0]), kp(pts[1]), kp(pts[2]));
            sample_quad(bez, 22, 0.0, 1.0)
        }
        StrokeKind::Cubic => {
            if pts.len() < 4 {
                return Vec::new();
            }
            let bez = CubicBez::new(kp(pts[0]), kp(pts[1]), kp(pts[2]), kp(pts[3]));
            sample_cubic(bez, 28)
        }
        StrokeKind::Bend => {
            if pts.len() < 3 {
                return Vec::new();
            }
            sample_polyline_with_fillet(&[pts[0], pts[1], pts[2]], 0.0)
        }
        StrokeKind::Otsu => {
            if pts.len() < 3 {
                return Vec::new();
            }
            let p0 = pts[0];
            let p1 = pts[1];
            let p2 = pts[2];
            let d1 = p0.dist(p1);
            let d2 = p1.dist(p2);
            let fillet = d1.min(d2).clamp(4.0, 26.0) * 0.42;
            sample_polyline_with_fillet(&[p0, p1, p2], fillet)
        }
        StrokeKind::VertCurve => {
            if pts.len() < 4 {
                return Vec::new();
            }
            let p0 = pts[0];
            let p1 = pts[1];
            let p2 = pts[2];
            let p3 = pts[3];
            let l1 = p0.dist(p1).max(1.0);
            let bez = QuadBez::new(kp(p1), kp(p2), kp(p3));
            let l2 = p1.dist(p2) + p2.dist(p3);
            let total = (l1 + l2).max(1.0);
            let split_t = (l1 / total).clamp(0.1, 0.85);
            let tan1 = normalize(p1.x - p0.x, p1.y - p0.y);
            let mut out = Vec::new();
            for i in 0..6 {
                let u = i as f32 / 6.0;
                out.push(SamplePt {
                    pos: p0.lerp(p1, u),
                    tan: tan1,
                    t: u * split_t,
                });
            }
            let mut curve_pts = sample_quad(bez, 18, split_t, 1.0);
            out.append(&mut curve_pts);
            out
        }
    }
}

fn sample_quad(bez: QuadBez, steps: usize, t_start: f32, t_end: f32) -> Vec<SamplePt> {
    let deriv = bez.deriv();
    (0..=steps)
        .map(|i| {
            let u = i as f64 / steps as f64;
            let p = bez.eval(u);
            let d = deriv.eval(u);
            let tan = normalize(d.x as f32, d.y as f32);
            SamplePt {
                pos: Point::new(p.x as f32, p.y as f32),
                tan,
                t: t_start + (t_end - t_start) * (u as f32),
            }
        })
        .collect()
}

fn sample_cubic(bez: CubicBez, steps: usize) -> Vec<SamplePt> {
    let deriv = bez.deriv();
    (0..=steps)
        .map(|i| {
            let u = i as f64 / steps as f64;
            let p = bez.eval(u);
            let d = deriv.eval(u);
            let tan = if d.x.abs() + d.y.abs() < 1e-4 {
                let u2 = (u + if u < 0.5 { 0.02 } else { -0.02 }).clamp(0.0, 1.0);
                let p2 = bez.eval(u2);
                let sign = if u < 0.5 { 1.0 } else { -1.0 };
                normalize(((p2.x - p.x) * sign) as f32, ((p2.y - p.y) * sign) as f32)
            } else {
                normalize(d.x as f32, d.y as f32)
            };
            SamplePt {
                pos: Point::new(p.x as f32, p.y as f32),
                tan,
                t: u as f32,
            }
        })
        .collect()
}

fn sample_polyline_with_fillet(pts: &[Point; 3], fillet: f32) -> Vec<SamplePt> {
    let [p0, p1, p2] = *pts;
    let d1 = p0.dist(p1).max(0.5);
    let d2 = p1.dist(p2).max(0.5);
    let f = fillet.min(d1 * 0.45).min(d2 * 0.45);
    let tan1 = normalize(p1.x - p0.x, p1.y - p0.y);
    let tan2 = normalize(p2.x - p1.x, p2.y - p1.y);

    if f < 1.0 {
        let split = d1 / (d1 + d2);
        let mut out = Vec::new();
        for i in 0..4 {
            let u = i as f32 / 4.0;
            out.push(SamplePt {
                pos: p0.lerp(p1, u),
                tan: tan1,
                t: u * split,
            });
        }
        let mid_tan = normalize(tan1.0 + tan2.0, tan1.1 + tan2.1);
        out.push(SamplePt {
            pos: p1,
            tan: mid_tan,
            t: split,
        });
        for i in 1..=4 {
            let u = i as f32 / 4.0;
            out.push(SamplePt {
                pos: p1.lerp(p2, u),
                tan: tan2,
                t: split + (1.0 - split) * u,
            });
        }
        return out;
    }

    let c1 = Point::new(p1.x - tan1.0 * f, p1.y - tan1.1 * f);
    let c2 = Point::new(p1.x + tan2.0 * f, p1.y + tan2.1 * f);
    let mut out = Vec::new();
    for i in 0..4 {
        let u = i as f32 / 4.0;
        out.push(SamplePt {
            pos: p0.lerp(c1, u),
            tan: tan1,
            t: u * 0.45,
        });
    }
    let bez = QuadBez::new(kp(c1), kp(p1), kp(c2));
    let mut arc = sample_quad(bez, 10, 0.45, 0.65);
    out.append(&mut arc);
    for i in 1..=4 {
        let u = i as f32 / 4.0;
        out.push(SamplePt {
            pos: c2.lerp(p2, u),
            tan: tan2,
            t: 0.65 + u * 0.35,
        });
    }
    out
}

fn base_half_width(stroke: &KageStroke, tan: (f32, f32), params: StyleParams) -> f32 {
    let narrow_mul = if stroke.narrow { 0.78 } else { 1.0 };
    let w = match params.style {
        FontStyle::Wireframe => params.wireframe_half_width,
        FontStyle::Gothic => params.gothic_half_width,
        FontStyle::Mincho => {
            // Horizontal (|tx| near 1) -> thin; vertical (|ty| near 1) -> thick
            let h_ratio = tan.0 * tan.0;
            let v_ratio = tan.1 * tan.1;
            params.min_half_h * h_ratio + params.min_half_v * v_ratio
        }
    };
    w * narrow_mul
}

fn half_width_at(stroke: &KageStroke, s: SamplePt, params: StyleParams) -> f32 {
    let base = base_half_width(stroke, s.tan, params);
    if params.style == FontStyle::Wireframe {
        return base;
    }
    let head = stroke.head_shape();
    let tail = stroke.tail_shape();

    let mut mul = 1.0f32;
    if head == 7 && s.t < 0.22 {
        let u = (s.t / 0.22).clamp(0.0, 1.0);
        mul *= 0.18 + 0.82 * u.sqrt();
    } else if head == 0 && s.t < 0.08 && params.style == FontStyle::Mincho {
        let u = (s.t / 0.08).clamp(0.0, 1.0);
        mul *= 0.85 + 0.15 * u;
    }

    match tail {
        // Left sweep (払い): tapers smoothly to sharp point
        7 => {
            let start_taper = if matches!(stroke.kind, StrokeKind::VertCurve) {
                0.55
            } else {
                0.20
            };
            if s.t > start_taper {
                let u = ((s.t - start_taper) / (1.0 - start_taper)).clamp(0.0, 1.0);
                mul *= (1.0 - 0.88 * u * u).max(0.10);
            }
        }
        // Right sweep (右払い): swells before sweeping to a sharp tail
        4 => {
            if s.t > 0.65 && s.t <= 0.84 {
                let u = (s.t - 0.65) / 0.19;
                mul *= 1.0 + 0.42 * u;
            } else if s.t > 0.84 {
                let u = (s.t - 0.84) / 0.16;
                mul *= (1.42 * (1.0 - u) + 0.10 * u).max(0.10);
            }
        }
        // Stop dot (止め): subtle calligraphic swell at terminal
        8 => {
            if s.t > 0.78 {
                let u = (s.t - 0.78) / 0.22;
                mul *= 1.0 + 0.28 * (1.0 - (u - 0.6).abs() * 1.4).max(0.0);
            }
        }
        _ => {}
    }

    (base * mul).max(0.45)
}

fn build_variable_ribbon(stroke: &KageStroke, samples: &[SamplePt], params: StyleParams) -> Vec<Point> {
    let mut left = Vec::with_capacity(samples.len());
    let mut right = Vec::with_capacity(samples.len());
    let head = stroke.head_shape();
    let tail = stroke.tail_shape();

    for (idx, &s) in samples.iter().enumerate() {
        let hw = half_width_at(stroke, s, params);
        let nx = -s.tan.1;
        let ny = s.tan.0;
        let mut pos = s.pos;
        if params.style != FontStyle::Wireframe {
            if idx == 0 && matches!(head, 2 | 12 | 22 | 32) {
                pos.x -= s.tan.0 * hw * 0.65;
                pos.y -= s.tan.1 * hw * 0.65;
            }
            if idx + 1 == samples.len() && matches!(tail, 2 | 13 | 23 | 24 | 32) {
                pos.x += s.tan.0 * hw * 0.65;
                pos.y += s.tan.1 * hw * 0.65;
            }
        }
        left.push(Point::new(pos.x + nx * hw, pos.y + ny * hw));
        right.push(Point::new(pos.x - nx * hw, pos.y - ny * hw));
    }

    let mut poly = left;
    right.reverse();
    poly.extend(right);
    poly
}

fn add_head_ornaments(
    stroke: &KageStroke,
    samples: &[SamplePt],
    params: StyleParams,
    contours: &mut Vec<Vec<Point>>,
) {
    let first = samples[0];
    let head = stroke.head_shape();
    let hw = base_half_width(stroke, first.tan, params);
    let nx = -first.tan.1;
    let ny = first.tan.0;
    let (tx, ty) = first.tan;

    if params.style == FontStyle::Gothic {
        if matches!(head, 0 | 12 | 22) {
            // Clean perpendicular square/slightly rounded start extension
            let ext = hw * 0.35;
            contours.push(vec![
                Point::new(first.pos.x - tx * ext + nx * hw, first.pos.y - ty * ext + ny * hw),
                Point::new(first.pos.x + tx * 1.0 + nx * hw, first.pos.y + ty * 1.0 + ny * hw),
                Point::new(first.pos.x + tx * 1.0 - nx * hw, first.pos.y + ty * 1.0 - ny * hw),
                Point::new(first.pos.x - tx * ext - nx * hw, first.pos.y - ty * ext - ny * hw),
            ]);
        }
        return;
    }

    // Mincho entry serifs
    let is_mostly_vertical = ty.abs() >= tx.abs();
    match head {
        0 => {
            if is_mostly_vertical {
                // Mincho angled top-left brush entry serif
                let k = params.serif_scale * hw;
                contours.push(vec![
                    Point::new(first.pos.x - k * 1.35, first.pos.y - k * 0.55),
                    Point::new(first.pos.x + k * 0.95, first.pos.y - k * 0.10),
                    Point::new(first.pos.x + k * 0.85, first.pos.y + k * 0.95),
                    Point::new(first.pos.x - k * 0.85, first.pos.y + k * 0.45),
                ]);
            } else {
                // Small horizontal entry cap
                let k = params.serif_scale * hw;
                contours.push(vec![
                    Point::new(first.pos.x - tx * k * 0.6, first.pos.y - ty * k * 0.6 - k * 1.1),
                    Point::new(first.pos.x + tx * k * 1.0, first.pos.y + ty * k * 1.0 - k * 0.8),
                    Point::new(first.pos.x + tx * k * 0.8, first.pos.y + ty * k * 0.8 + k * 0.9),
                    Point::new(first.pos.x - tx * k * 0.6, first.pos.y - ty * k * 0.6 + k * 0.9),
                ]);
            }
        }
        12 => {
            // Top-left box corner (左上カド)
            let w = params.min_half_v;
            contours.push(vec![
                Point::new(first.pos.x - w, first.pos.y - w * 0.7),
                Point::new(first.pos.x + w, first.pos.y - w * 0.7),
                Point::new(first.pos.x + w, first.pos.y + w * 0.9),
                Point::new(first.pos.x - w, first.pos.y + w * 0.9),
            ]);
        }
        22 => {
            // Top-right corner with classic Mincho triangular shoulder (右上カド)
            let w = params.min_half_v * params.serif_scale.max(0.5);
            contours.push(vec![
                Point::new(first.pos.x - w * 0.8, first.pos.y - w * 0.9),
                Point::new(first.pos.x + w * 1.45, first.pos.y - w * 0.25),
                Point::new(first.pos.x + w * 0.95, first.pos.y + w * 1.15),
                Point::new(first.pos.x - w * 0.9, first.pos.y + w * 0.6),
            ]);
        }
        _ => {}
    }
}

fn add_tail_ornaments(
    stroke: &KageStroke,
    samples: &[SamplePt],
    params: StyleParams,
    contours: &mut Vec<Vec<Point>>,
) {
    let last = *samples.last().unwrap();
    let tail = stroke.tail_shape();
    let hw = base_half_width(stroke, last.tan, params);
    let nx = -last.tan.1;
    let ny = last.tan.0;
    let (tx, ty) = last.tan;
    let is_mostly_horizontal = tx.abs() > ty.abs();

    match tail {
        0 => {
            if params.style == FontStyle::Mincho && is_mostly_horizontal {
                // Classic Mincho "uroko" (triangle) on horizontal stroke end
                let u = params.serif_scale * hw.max(2.0);
                contours.push(vec![
                    Point::new(last.pos.x - tx * u * 2.2, last.pos.y - ty * u * 2.2 + ny * u * 0.8),
                    Point::new(last.pos.x - tx * u * 0.4, last.pos.y - ty * u * 0.4 - u * 2.9),
                    Point::new(last.pos.x + tx * u * 1.5, last.pos.y + ty * u * 1.5 + ny * u * 0.9),
                ]);
            } else if params.style == FontStyle::Mincho {
                // Vertical rounded/tapered foot
                contours.push(vec![
                    Point::new(last.pos.x - nx * hw, last.pos.y - ny * hw),
                    Point::new(last.pos.x + nx * hw, last.pos.y + ny * hw),
                    Point::new(last.pos.x + tx * hw * 0.9, last.pos.y + ty * hw * 0.9),
                ]);
            } else {
                // Gothic cap
                contours.push(vec![
                    Point::new(last.pos.x + nx * hw, last.pos.y + ny * hw),
                    Point::new(last.pos.x + tx * hw * 0.4 + nx * hw, last.pos.y + ty * hw * 0.4 + ny * hw),
                    Point::new(last.pos.x + tx * hw * 0.4 - nx * hw, last.pos.y + ty * hw * 0.4 - ny * hw),
                    Point::new(last.pos.x - nx * hw, last.pos.y - ny * hw),
                ]);
            }
        }
        // Leftward hook (左ハネ)
        5 => {
            let hook_len = (hw * 3.6).clamp(10.0, 22.0);
            let p_tip = Point::new(last.pos.x - hook_len, last.pos.y - hook_len * 0.35);
            contours.push(vec![
                Point::new(last.pos.x + nx * hw * 0.4, last.pos.y + ny * hw * 0.4),
                Point::new(last.pos.x - nx * hw * 0.9, last.pos.y + hw * 0.8),
                p_tip,
            ]);
        }
        // Upward hook (上ハネ)
        6 => {
            let hook_len = (hw * 3.4).clamp(10.0, 22.0);
            let p_tip = Point::new(last.pos.x + hw * 0.35, last.pos.y - hook_len);
            contours.push(vec![
                Point::new(last.pos.x - hw * 0.4, last.pos.y - hw * 0.8),
                Point::new(last.pos.x + hw * 1.1, last.pos.y + hw * 0.6),
                p_tip,
            ]);
        }
        // Right sweep tip extension (右払い)
        4 => {
            let ext = hw * 2.2;
            contours.push(vec![
                Point::new(last.pos.x + nx * hw * 0.35, last.pos.y + ny * hw * 0.35),
                Point::new(last.pos.x + tx * ext, last.pos.y + ty * ext + hw * 0.15),
                Point::new(last.pos.x - nx * hw * 0.35, last.pos.y - ny * hw * 0.35),
            ]);
        }
        // Stop dot (止め): teardrop circle-like octagon
        8 => {
            let r = hw * 1.15;
            let mut oct = Vec::with_capacity(8);
            for i in 0..8 {
                let ang = std::f32::consts::TAU * (i as f32 / 8.0);
                oct.push(Point::new(last.pos.x + ang.cos() * r, last.pos.y + ang.sin() * r));
            }
            contours.push(oct);
        }
        // Box bottom corners (13 / 23 / 24)
        13 | 23 | 24 => {
            let w = params.min_half_v.max(hw);
            contours.push(vec![
                Point::new(last.pos.x - w, last.pos.y - w * 0.6),
                Point::new(last.pos.x + w, last.pos.y - w * 0.6),
                Point::new(last.pos.x + w, last.pos.y + w * 0.9),
                Point::new(last.pos.x - w, last.pos.y + w * 0.9),
            ]);
        }
        _ => {}
    }
}
