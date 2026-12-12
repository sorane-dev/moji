use std::fmt::Write;

use kurbo::{BezPath, CubicBez, ParamCurve, Point, QuadBez, Vec2};
use moji_kage_format::doc::{KageGlyph, ResolvedStroke, expand_doc_glyph};
use moji_kage_format::{EndpointCode, ExpandedStroke, GlyphStore, Point2, StrokeKind};

use crate::gothic::{
    GothicRenderOptions, gothic_framing_affine, render_gothic_strokes_per_stroke,
};
use crate::mincho::{RenderOptions, framing_affine, render_strokes_per_stroke};
use crate::ribbon::{RibbonCap, RibbonSample, build_ribbon, normalize_positive_winding, unit_or_default};
use crate::style::{FontStyle, StyleParams};
use crate::svg::to_svg_path;

#[derive(Debug, Clone)]
pub struct RenderedStroke {
    pub source_entry_idx: usize,
    pub kind: StrokeKind,
    pub head: EndpointCode,
    pub tail: EndpointCode,
    pub outline: BezPath,
    pub centerline: BezPath,
}

impl PartialEq for RenderedStroke {
    fn eq(&self, other: &Self) -> bool {
        self.source_entry_idx == other.source_entry_idx
            && self.kind == other.kind
            && self.head == other.head
            && self.tail == other.tail
            && self.outline.elements() == other.outline.elements()
            && self.centerline.elements() == other.centerline.elements()
    }
}

#[derive(Debug, Clone, Default, PartialEq)]
pub struct RenderedGlyph {
    pub strokes: Vec<RenderedStroke>,
}

#[inline]
fn pt(p: Point2) -> Point {
    Point::new(p.x, p.y)
}

/// Build the skeleton centerline `BezPath` in 200x200 KAGE space for an expanded stroke.
pub fn stroke_centerline(stroke: &ExpandedStroke) -> BezPath {
    let mut path = BezPath::new();
    match stroke {
        ExpandedStroke::Straight { p1, p2, .. } => {
            path.move_to(pt(*p1));
            path.line_to(pt(*p2));
        }
        ExpandedStroke::QuadCurve { p1, p2, p3, .. } => {
            path.move_to(pt(*p1));
            path.quad_to(pt(*p2), pt(*p3));
        }
        ExpandedStroke::Bend { p1, p2, p3, .. } => {
            path.move_to(pt(*p1));
            path.line_to(pt(*p2));
            path.line_to(pt(*p3));
        }
        ExpandedStroke::OtsuCurve { p1, p2, p3, .. } => {
            let a = pt(*p1);
            let b = pt(*p2);
            let c = pt(*p3);
            let v1 = b - a;
            let v2 = c - b;
            let l1 = v1.hypot();
            let l2 = v2.hypot();
            let fillet = l1.min(l2).clamp(4.0, 26.0) * 0.42;
            let f = fillet.min(l1 * 0.45).min(l2 * 0.45);
            path.move_to(a);
            if f >= 1.0 && l1 > 1e-4 && l2 > 1e-4 {
                let c_in = b - (v1 / l1) * f;
                let c_out = b + (v2 / l2) * f;
                path.line_to(c_in);
                path.quad_to(b, c_out);
                path.line_to(c);
            } else {
                path.line_to(b);
                path.line_to(c);
            }
        }
        ExpandedStroke::CubicCurve { p1, p2, p3, p4, .. } => {
            path.move_to(pt(*p1));
            path.curve_to(pt(*p2), pt(*p3), pt(*p4));
        }
        ExpandedStroke::VertSweep { p1, p2, p3, p4, .. } => {
            path.move_to(pt(*p1));
            path.line_to(pt(*p2));
            path.quad_to(pt(*p3), pt(*p4));
        }
    }
    path
}

fn push_sampled_curve<F>(samples: &mut Vec<RibbonSample>, n: usize, eval: F, half_w: f64)
where
    F: Fn(f64) -> (Point, Vec2),
{
    for i in 0..=n {
        let u = i as f64 / n as f64;
        let (pos, tan) = eval(u);
        samples.push(RibbonSample {
            pos,
            tangent: tan,
            top_w: half_w,
            bot_w: half_w,
        });
    }
}

fn render_wireframe_stroke(stroke: &ExpandedStroke, half_w: f64) -> BezPath {
    let hw = half_w.max(0.35);
    let mut samples = Vec::with_capacity(28);

    match stroke {
        ExpandedStroke::Straight { p1, p2, .. } => {
            let a = pt(*p1);
            let b = pt(*p2);
            let d = b - a;
            let len = d.hypot();
            if len < 0.2 {
                return BezPath::new();
            }
            let tan = d / len;
            push_sampled_curve(&mut samples, 6, |u| (a.lerp(b, u), tan), hw);
        }
        ExpandedStroke::QuadCurve { p1, p2, p3, .. } => {
            let q = QuadBez::new(pt(*p1), pt(*p2), pt(*p3));
            let len = (q.p1 - q.p0).hypot() + (q.p2 - q.p1).hypot();
            if len < 0.2 {
                return BezPath::new();
            }
            push_sampled_curve(
                &mut samples,
                18,
                |u| {
                    let deriv = (q.p1 - q.p0) * (2.0 * (1.0 - u)) + (q.p2 - q.p1) * (2.0 * u);
                    let tan = if deriv.hypot2() > 1e-12 {
                        deriv / deriv.hypot()
                    } else {
                        unit_or_default(q.p2 - q.p0, Vec2::new(1.0, 0.0))
                    };
                    (q.eval(u), tan)
                },
                hw,
            );
        }
        ExpandedStroke::CubicCurve { p1, p2, p3, p4, .. } => {
            let c = CubicBez::new(pt(*p1), pt(*p2), pt(*p3), pt(*p4));
            let len = (c.p1 - c.p0).hypot() + (c.p2 - c.p1).hypot() + (c.p3 - c.p2).hypot();
            if len < 0.2 {
                return BezPath::new();
            }
            push_sampled_curve(
                &mut samples,
                22,
                |u| {
                    let mt = 1.0 - u;
                    let deriv = (c.p1 - c.p0) * (3.0 * mt * mt)
                        + (c.p2 - c.p1) * (6.0 * mt * u)
                        + (c.p3 - c.p2) * (3.0 * u * u);
                    let tan = if deriv.hypot2() > 1e-12 {
                        deriv / deriv.hypot()
                    } else {
                        unit_or_default(c.p3 - c.p0, Vec2::new(1.0, 0.0))
                    };
                    (c.eval(u), tan)
                },
                hw,
            );
        }
        ExpandedStroke::VertSweep { p1, p2, p3, p4, .. } => {
            let a = pt(*p1);
            let b = pt(*p2);
            let q = QuadBez::new(b, pt(*p3), pt(*p4));
            let l1 = (b - a).hypot();
            let l2 = (q.p1 - q.p0).hypot() + (q.p2 - q.p1).hypot();
            if l1 + l2 < 0.2 {
                return BezPath::new();
            }
            let split = (l1 / (l1 + l2)).clamp(0.08, 0.85);
            let tan1 = unit_or_default(b - a, Vec2::new(0.0, 1.0));
            push_sampled_curve(
                &mut samples,
                20,
                |u| {
                    if u <= split {
                        let lu = (u / split).clamp(0.0, 1.0);
                        (a.lerp(b, lu), tan1)
                    } else {
                        let lu = ((u - split) / (1.0 - split)).clamp(0.0, 1.0);
                        let deriv =
                            (q.p1 - q.p0) * (2.0 * (1.0 - lu)) + (q.p2 - q.p1) * (2.0 * lu);
                        let tan = if deriv.hypot2() > 1e-12 {
                            deriv / deriv.hypot()
                        } else {
                            unit_or_default(q.p2 - q.p0, Vec2::new(-1.0, 1.0))
                        };
                        (q.eval(lu), tan)
                    }
                },
                hw,
            );
        }
        ExpandedStroke::Bend { p1, p2, p3, .. } | ExpandedStroke::OtsuCurve { p1, p2, p3, .. } => {
            let is_otsu = matches!(stroke, ExpandedStroke::OtsuCurve { .. });
            let a = pt(*p1);
            let b = pt(*p2);
            let c = pt(*p3);
            let v1 = b - a;
            let v2 = c - b;
            let l1 = v1.hypot();
            let l2 = v2.hypot();
            if l1 < 0.2 || l2 < 0.2 {
                return BezPath::new();
            }
            let d1 = v1 / l1;
            let d2 = v2 / l2;
            let target_r: f64 = if is_otsu { 24.0 } else { 8.0 };
            let r = target_r.min(0.44 * l1.min(l2)).max(1.0);
            let c_in = b - d1 * r;
            let c_out = b + d2 * r;
            let corner_q = QuadBez::new(c_in, b, c_out);

            for i in 0..5 {
                let u = i as f64 / 5.0;
                samples.push(RibbonSample {
                    pos: a.lerp(c_in, u),
                    tangent: d1,
                    top_w: hw,
                    bot_w: hw,
                });
            }
            for i in 0..=8 {
                let u = i as f64 / 8.0;
                let deriv = (corner_q.p1 - corner_q.p0) * (2.0 * (1.0 - u))
                    + (corner_q.p2 - corner_q.p1) * (2.0 * u);
                let tan = unit_or_default(deriv, d1.lerp(d2, u));
                samples.push(RibbonSample {
                    pos: corner_q.eval(u),
                    tangent: tan,
                    top_w: hw,
                    bot_w: hw,
                });
            }
            for i in 1..=5 {
                let u = i as f64 / 5.0;
                samples.push(RibbonSample {
                    pos: c_out.lerp(c, u),
                    tangent: d2,
                    top_w: hw,
                    bot_w: hw,
                });
            }
        }
    }

    if samples.len() < 2 {
        return BezPath::new();
    }

    let cap = RibbonCap::Round { bulge: 0.5 };
    let mut path = build_ribbon(&samples, cap, cap);
    normalize_positive_winding(&mut path);
    path
}

/// Render already-expanded strokes into a styled `RenderedGlyph`.
///
/// `sources` maps each stroke index in `strokes` to its top-level `KageEntry` index;
/// if `sources` is shorter than `strokes`, missing indices default to `idx`.
pub fn render_styled_strokes(
    strokes: &[ExpandedStroke],
    sources: &[usize],
    params: StyleParams,
) -> RenderedGlyph {
    match params.style {
        FontStyle::Mincho => {
            let options = RenderOptions {
                params: params.mincho,
                max_depth: 16,
                remove_overlaps: false,
            };
            let framing = framing_affine(&params.mincho);
            let outlines = render_strokes_per_stroke(strokes, &options).unwrap_or_default();
            let rendered = strokes
                .iter()
                .enumerate()
                .map(|(i, s)| {
                    let outline = outlines.get(i).cloned().unwrap_or_default();
                    let mut centerline = stroke_centerline(s);
                    centerline.apply_affine(framing);
                    RenderedStroke {
                        source_entry_idx: sources.get(i).copied().unwrap_or(i),
                        kind: s.kind(),
                        head: s.head(),
                        tail: s.tail(),
                        outline,
                        centerline,
                    }
                })
                .collect();
            RenderedGlyph { strokes: rendered }
        }
        FontStyle::Gothic => {
            let options = GothicRenderOptions {
                params: params.gothic,
                max_depth: 16,
                remove_overlaps: false,
            };
            let framing = gothic_framing_affine(&params.gothic);
            let outlines = render_gothic_strokes_per_stroke(strokes, &options).unwrap_or_default();
            let rendered = strokes
                .iter()
                .enumerate()
                .map(|(i, s)| {
                    let outline = outlines.get(i).cloned().unwrap_or_default();
                    let mut centerline = stroke_centerline(s);
                    centerline.apply_affine(framing);
                    RenderedStroke {
                        source_entry_idx: sources.get(i).copied().unwrap_or(i),
                        kind: s.kind(),
                        head: s.head(),
                        tail: s.tail(),
                        outline,
                        centerline,
                    }
                })
                .collect();
            RenderedGlyph { strokes: rendered }
        }
        FontStyle::Wireframe => {
            let hw = params.wireframe_half_width;
            let rendered = strokes
                .iter()
                .enumerate()
                .map(|(i, s)| RenderedStroke {
                    source_entry_idx: sources.get(i).copied().unwrap_or(i),
                    kind: s.kind(),
                    head: s.head(),
                    tail: s.tail(),
                    outline: render_wireframe_stroke(s, hw),
                    centerline: stroke_centerline(s),
                })
                .collect();
            RenderedGlyph { strokes: rendered }
        }
    }
}

/// Expand and render an editable `KageGlyph` document using the requested `StyleParams`.
pub fn render_doc_glyph<S: GlyphStore + ?Sized>(
    glyph: &KageGlyph,
    store: &S,
    params: StyleParams,
) -> RenderedGlyph {
    let expanded = expand_doc_glyph(glyph, store, 16);
    render_styled_strokes(&expanded.strokes, &expanded.source_entry_indices, params)
}

/// Render pre-resolved editable strokes into a styled `RenderedGlyph`.
pub fn render_expanded_doc_strokes(
    expanded: &[ResolvedStroke],
    params: StyleParams,
) -> RenderedGlyph {
    let mut strokes = Vec::with_capacity(expanded.len());
    let mut sources = Vec::with_capacity(expanded.len());
    for item in expanded {
        if let Some(ex) = item.stroke.to_expanded_stroke() {
            strokes.push(ex);
            sources.push(item.source_entry_idx);
        }
    }
    render_styled_strokes(&strokes, &sources, params)
}

pub fn stroke_to_svg_path(stroke: &RenderedStroke) -> String {
    to_svg_path(&stroke.outline)
}

pub fn centerline_to_svg_path(stroke: &RenderedStroke) -> String {
    to_svg_path(&stroke.centerline)
}

pub fn rendered_to_svg(rendered: &RenderedGlyph, size_px: u32) -> String {
    let mut svg = format!(
        r#"<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="{size_px}" height="{size_px}">"#
    );
    for stroke in &rendered.strokes {
        let d = stroke_to_svg_path(stroke);
        if !d.is_empty() {
            let _ = write!(
                svg,
                r#"<path d="{d}" fill="currentColor" data-entry="{}"/>"#,
                stroke.source_entry_idx
            );
        }
    }
    svg.push_str("</svg>");
    svg
}
