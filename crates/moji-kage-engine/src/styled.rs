use std::fmt::Write;

use kurbo::{Affine, BezPath, ParamCurve, Point, Vec2};
use moji_kage_format::doc::{KageGlyph, ResolvedStroke, expand_doc_glyph};
use moji_kage_format::{EndpointCode, ExpandedStroke, GlyphStore, StrokeKind};

use crate::geometry::{BendGeometry, Centerline, StrokeStylist, pt};
use crate::gothic::{GothicRenderOptions, render_gothic_strokes_per_stroke};
use crate::mincho::{RenderOptions, render_strokes_per_stroke};
use crate::ribbon::{
    RibbonCap, RibbonSample, build_ribbon, normalize_positive_winding, unit_or_default,
};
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
        ExpandedStroke::FillShape { kind, points, .. } => {
            return crate::geometry::build_fill_shape_path(*kind, points);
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
            let cl = Centerline::Quad(kurbo::QuadBez::new(pt(*p1), pt(*p2), pt(*p3)));
            if cl.approx_len() < 0.2 {
                return BezPath::new();
            }
            push_sampled_curve(&mut samples, 18, |u| cl.eval_pos_tan(u), hw);
        }
        ExpandedStroke::CubicCurve { p1, p2, p3, p4, .. } => {
            let cl = Centerline::Cubic(kurbo::CubicBez::new(pt(*p1), pt(*p2), pt(*p3), pt(*p4)));
            if cl.approx_len() < 0.2 {
                return BezPath::new();
            }
            push_sampled_curve(&mut samples, 22, |u| cl.eval_pos_tan(u), hw);
        }
        ExpandedStroke::VertSweep { p1, p2, p3, p4, .. } => {
            let cl = Centerline::VertSweep {
                p1: pt(*p1),
                p2: pt(*p2),
                p3: pt(*p3),
                p4: pt(*p4),
            };
            if cl.approx_len() < 0.2 {
                return BezPath::new();
            }
            push_sampled_curve(&mut samples, 20, |u| cl.eval_pos_tan(u), hw);
        }
        ExpandedStroke::Bend { p1, p2, p3, .. } | ExpandedStroke::OtsuCurve { p1, p2, p3, .. } => {
            let is_otsu = matches!(stroke, ExpandedStroke::OtsuCurve { .. });
            let a = pt(*p1);
            let b = pt(*p2);
            let c = pt(*p3);
            let target_r: f64 = if is_otsu { 24.0 } else { 8.0 };
            let Some(bg) = BendGeometry::new(a, b, c, target_r, 0.44) else {
                return BezPath::new();
            };

            for i in 0..5 {
                let u = i as f64 / 5.0;
                samples.push(RibbonSample {
                    pos: a.lerp(bg.c_in, u),
                    tangent: bg.d1,
                    top_w: hw,
                    bot_w: hw,
                });
            }
            for i in 0..=8 {
                let u = i as f64 / 8.0;
                let deriv = (bg.corner_q.p1 - bg.corner_q.p0) * (2.0 * (1.0 - u))
                    + (bg.corner_q.p2 - bg.corner_q.p1) * (2.0 * u);
                let tan = unit_or_default(deriv, bg.d1.lerp(bg.d2, u));
                samples.push(RibbonSample {
                    pos: bg.corner_q.eval(u),
                    tangent: tan,
                    top_w: hw,
                    bot_w: hw,
                });
            }
            for i in 1..=5 {
                let u = i as f64 / 5.0;
                samples.push(RibbonSample {
                    pos: bg.c_out.lerp(c, u),
                    tangent: bg.d2,
                    top_w: hw,
                    bot_w: hw,
                });
            }
        }
        ExpandedStroke::FillShape { kind, points, .. } => {
            return crate::geometry::build_fill_shape_path(*kind, points);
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

fn build_rendered_strokes(
    strokes: &[ExpandedStroke],
    sources: &[usize],
    outlines: Vec<BezPath>,
    framing: Option<Affine>,
) -> RenderedGlyph {
    let rendered = strokes
        .iter()
        .enumerate()
        .map(|(i, s)| {
            let outline = outlines.get(i).cloned().unwrap_or_default();
            let mut centerline = stroke_centerline(s);
            if let Some(af) = framing {
                centerline.apply_affine(af);
            }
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
            let topo = crate::analyze::classify_glyph_topology(strokes);
            let framing = params.mincho.framing_affine_for_topology(&topo);
            let outlines = render_strokes_per_stroke(strokes, &options).unwrap_or_default();
            build_rendered_strokes(strokes, sources, outlines, Some(framing))
        }
        FontStyle::Gothic => {
            let options = GothicRenderOptions {
                params: params.gothic,
                max_depth: 16,
                remove_overlaps: false,
            };
            let topo = crate::analyze::classify_glyph_topology(strokes);
            let framing = params.gothic.framing_affine_for_topology(&topo);
            let outlines = render_gothic_strokes_per_stroke(strokes, &options).unwrap_or_default();
            build_rendered_strokes(strokes, sources, outlines, Some(framing))
        }
        FontStyle::Wireframe => {
            let hw = params.wireframe_half_width;
            let outlines: Vec<BezPath> = strokes
                .iter()
                .map(|s| render_wireframe_stroke(s, hw))
                .collect();
            build_rendered_strokes(strokes, sources, outlines, None)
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
