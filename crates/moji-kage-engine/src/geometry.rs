use kurbo::{Affine, BezPath, CubicBez, ParamCurve, Point, QuadBez, Vec2};
use moji_kage_format::{EndpointCode, ExpandedStroke, FillShapeKind, HeadShape, Point2, TailShape};

use crate::EngineError;
use crate::analyze::{AnalyzedStroke, DensityConfig, GlyphTopology, analyze_strokes_with_topology};
use crate::boolean::{remove_overlaps, remove_overlaps_checked};
use crate::ribbon::{normalize_positive_winding, unit_or_default};

#[inline]
pub(crate) fn pt(p: Point2) -> Point {
    Point::new(p.x, p.y)
}

#[inline]
pub(crate) fn framing_affine_xy(
    scale_x: f64,
    scale_y: f64,
    offset_x: f64,
    offset_y: f64,
) -> Affine {
    Affine::translate(Vec2::new(100.0 + offset_x, 100.0 + offset_y))
        * Affine::scale_non_uniform(scale_x, scale_y)
        * Affine::translate(Vec2::new(-100.0, -100.0))
}

#[inline]
pub(crate) fn extended_head_scales(head: EndpointCode) -> (f64, f64) {
    if head.raw >= 1000 {
        let tier = (head.raw / 1000).clamp(0, 9) as f64;
        // Gentle, continuous attenuation for extended head tiers (e.g. 4032, 7032, 8032)
        // so symbol/punctuation vertical stems slim modestly without crushing horizontal bars.
        let scale_v = (1.0 - 0.022 * tier).clamp(0.80, 1.0);
        let scale_h = (1.0 - 0.010 * tier).clamp(0.92, 1.0);
        (scale_h, scale_v)
    } else {
        (1.0, 1.0)
    }
}

#[inline]
pub(crate) fn is_horiz_delta(dx: f64, dy: f64) -> bool {
    dy <= dx * 0.35 + 1.0
}

#[inline]
pub(crate) fn is_vert_delta(dx: f64, dy: f64) -> bool {
    dx <= dy * 0.35 + 1.0
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum StraightOrientation {
    Horizontal,
    Vertical,
    Diagonal,
}

#[inline]
pub(crate) fn classify_straight_delta(delta: Vec2) -> StraightOrientation {
    let dx = delta.x.abs();
    let dy = delta.y.abs();
    if is_horiz_delta(dx, dy) {
        StraightOrientation::Horizontal
    } else if is_vert_delta(dx, dy) {
        StraightOrientation::Vertical
    } else {
        StraightOrientation::Diagonal
    }
}

#[inline]
#[allow(clippy::too_many_arguments)]
pub(crate) fn directional_half_w(
    tangent: Vec2,
    horiz_half_w: f64,
    vert_half_w: f64,
    diag_contrast: f64,
    scale_h: f64,
    scale_v: f64,
    mod_scale: f64,
    min_w: f64,
) -> f64 {
    let t = unit_or_default(tangent, Vec2::new(1.0, 0.0));
    let sin2 = t.y * t.y;
    let h = horiz_half_w * scale_h;
    let v = vert_half_w * scale_v;
    let blend = h + (v - h) * (sin2 * diag_contrast + (1.0 - diag_contrast) * sin2.sqrt());
    (blend * mod_scale).max(min_w)
}

#[derive(Debug, Clone, Copy)]
pub(crate) struct StrokeRole {
    pub is_right_sweep: bool,
    pub is_short_dot: bool,
    pub is_teardrop_dot: bool,
}

#[inline]
pub(crate) fn classify_straight_role(
    head: EndpointCode,
    tail: EndpointCode,
    p1: Point,
    p2: Point,
    len: f64,
    short_dot_max_len: f64,
    dot_tail_chained: bool,
) -> StrokeRole {
    let h_shape = head.head_shape();
    let t_shape = tail.tail_shape();
    let is_right_sweep = h_shape == HeadShape::ThinStart
        && t_shape == TailShape::Open
        && p2.x > p1.x + 15.0
        && p2.y >= p1.y - 5.0;
    let is_short_dot = len <= short_dot_max_len;
    let is_teardrop_dot = t_shape == TailShape::DotStop
        && h_shape == HeadShape::ThinStart
        && !dot_tail_chained
        && p2.y > p1.y;
    StrokeRole {
        is_right_sweep,
        is_short_dot,
        is_teardrop_dot,
    }
}

#[inline]
#[allow(clippy::too_many_arguments)]
pub(crate) fn classify_curved_role(
    head: EndpointCode,
    tail: EndpointCode,
    p0: Point,
    pn: Point,
    cl: &Centerline,
    len: f64,
    short_dot_max_len: f64,
    dot_tail_chained: bool,
) -> StrokeRole {
    let h_shape = head.head_shape();
    let t_shape = tail.tail_shape();
    let is_right_sweep = h_shape == HeadShape::ThinStart
        && t_shape == TailShape::Open
        && pn.x > p0.x + 15.0
        && pn.y >= p0.y - 5.0;
    let is_short_dot = len <= short_dot_max_len;
    let is_teardrop_dot = t_shape == TailShape::DotStop
        && h_shape == HeadShape::ThinStart
        && !cl.is_cubic()
        && !dot_tail_chained
        && !cl.is_quad_kana_arc();
    StrokeRole {
        is_right_sweep,
        is_short_dot,
        is_teardrop_dot,
    }
}

pub(crate) enum Centerline {
    Quad(QuadBez),
    Cubic(CubicBez),
    VertSweep {
        p1: Point,
        p2: Point,
        p3: Point,
        p4: Point,
    },
}

impl Centerline {
    #[inline]
    pub(crate) fn is_cubic(&self) -> bool {
        matches!(self, Self::Cubic(_))
    }

    #[inline]
    pub(crate) fn is_quad_kana_arc(&self) -> bool {
        matches!(self, Self::Quad(q) if q.p2.y <= q.p0.y)
    }

    pub(crate) fn eval_pos_tan(&self, t: f64) -> (Point, Vec2) {
        let t = t.clamp(0.0, 1.0);
        match self {
            Self::Quad(q) => {
                let p = q.eval(t);
                // derivative of quadratic Bezier
                let d1 = q.p1 - q.p0;
                let d2 = q.p2 - q.p1;
                let deriv = d1 * (2.0 * (1.0 - t)) + d2 * (2.0 * t);
                let tan = if deriv.hypot2() > 1e-12 {
                    deriv
                } else {
                    q.p2 - q.p0
                };
                (p, unit_or_default(tan, Vec2::new(0.0, 1.0)))
            }
            Self::Cubic(c) => {
                let p = c.eval(t);
                let d1 = c.p1 - c.p0;
                let d2 = c.p2 - c.p1;
                let d3 = c.p3 - c.p2;
                let mt = 1.0 - t;
                let deriv = d1 * (3.0 * mt * mt) + d2 * (6.0 * mt * t) + d3 * (3.0 * t * t);
                let tan = if deriv.hypot2() > 1e-12 {
                    deriv
                } else {
                    c.p3 - c.p0
                };
                (p, unit_or_default(tan, Vec2::new(0.0, 1.0)))
            }
            Self::VertSweep { p1, p2, p3, p4 } => {
                let q = QuadBez::new(*p2, *p3, *p4);
                let split = self.straight_split().unwrap_or(0.4);
                if t <= split {
                    let lt = (t / split).clamp(0.0, 1.0);
                    let pos = p1.lerp(*p2, lt);
                    let tan = unit_or_default(*p2 - *p1, Vec2::new(0.0, 1.0));
                    (pos, tan)
                } else {
                    let lt = ((t - split) / (1.0 - split)).clamp(0.0, 1.0);
                    let pos = q.eval(lt);
                    let d1 = q.p1 - q.p0;
                    let d2 = q.p2 - q.p1;
                    let deriv = d1 * (2.0 * (1.0 - lt)) + d2 * (2.0 * lt);
                    let tan = if deriv.hypot2() > 1e-12 {
                        deriv
                    } else {
                        q.p2 - q.p0
                    };
                    (pos, unit_or_default(tan, Vec2::new(-1.0, 1.0)))
                }
            }
        }
    }

    pub(crate) fn straight_split(&self) -> Option<f64> {
        match self {
            Self::VertSweep { p1, p2, p3, p4 } => {
                let straight_len = (*p2 - *p1).hypot();
                let curve_len = (*p3 - *p2).hypot() + (*p4 - *p3).hypot();
                let split = if straight_len + curve_len > 1e-6 {
                    (straight_len / (straight_len + curve_len)).clamp(0.08, 0.85)
                } else {
                    0.4
                };
                Some(split)
            }
            _ => None,
        }
    }

    pub(crate) fn approx_len(&self) -> f64 {
        match self {
            Self::Quad(q) => (q.p1 - q.p0).hypot() + (q.p2 - q.p1).hypot(),
            Self::Cubic(c) => (c.p1 - c.p0).hypot() + (c.p2 - c.p1).hypot() + (c.p3 - c.p2).hypot(),
            Self::VertSweep { p1, p2, p3, p4 } => {
                (*p2 - *p1).hypot() + (*p3 - *p2).hypot() + (*p4 - *p3).hypot()
            }
        }
    }
}

pub(crate) struct BendGeometry {
    pub d1: Vec2,
    pub d2: Vec2,
    pub l1: f64,
    pub l2: f64,
    pub r: f64,
    pub c_in: Point,
    pub c_out: Point,
    pub corner_q: QuadBez,
}

impl BendGeometry {
    pub(crate) fn new(
        p1: Point,
        p2: Point,
        p3: Point,
        target_r: f64,
        max_r_frac: f64,
    ) -> Option<Self> {
        let v1 = p2 - p1;
        let v2 = p3 - p2;
        let l1 = v1.hypot();
        let l2 = v2.hypot();
        if l1 < 0.2 || l2 < 0.2 {
            return None;
        }
        let d1 = v1 / l1;
        let d2 = v2 / l2;
        let max_r = max_r_frac * l1.min(l2);
        let r = target_r.min(max_r).max(1.0);
        let c_in = p2 - d1 * r;
        let c_out = p2 + d2 * r;
        let corner_q = QuadBez::new(c_in, p2, c_out);
        Some(Self {
            d1,
            d2,
            l1,
            l2,
            r,
            c_in,
            c_out,
            corner_q,
        })
    }
}

pub(crate) fn append_paths(combined: &mut BezPath, paths: Vec<BezPath>) {
    for sp in paths {
        if sp.elements().is_empty() {
            continue;
        }
        for el in sp.elements() {
            combined.push(*el);
        }
    }
}

pub(crate) trait StrokeStylist {
    fn density_config(&self) -> DensityConfig;
    fn framing_affine(&self) -> Affine;
    fn framing_affine_for_topology(&self, _topo: &GlyphTopology) -> Affine {
        self.framing_affine()
    }
    fn build_stroke(&self, a: &AnalyzedStroke<'_>, out: &mut Vec<BezPath>);
}

pub(crate) fn build_fill_shape_path(kind: FillShapeKind, points: &[Point2]) -> BezPath {
    let mut path = BezPath::new();
    match kind {
        FillShapeKind::Rect => {
            if points.len() < 2 {
                return path;
            }
            let x0 = points[0].x.min(points[1].x);
            let y0 = points[0].y.min(points[1].y);
            let x1 = points[0].x.max(points[1].x);
            let y1 = points[0].y.max(points[1].y);
            if x1 - x0 <= 1e-4 || y1 - y0 <= 1e-4 {
                return path;
            }
            path.move_to(Point::new(x0, y0));
            path.line_to(Point::new(x1, y0));
            path.line_to(Point::new(x1, y1));
            path.line_to(Point::new(x0, y1));
            path.close_path();
        }
        FillShapeKind::Ellipse => {
            if points.len() < 2 {
                return path;
            }
            let x0 = points[0].x.min(points[1].x);
            let y0 = points[0].y.min(points[1].y);
            let x1 = points[0].x.max(points[1].x);
            let y1 = points[0].y.max(points[1].y);
            let rx = 0.5 * (x1 - x0);
            let ry = 0.5 * (y1 - y0);
            if rx <= 1e-4 || ry <= 1e-4 {
                return path;
            }
            let cx = 0.5 * (x0 + x1);
            let cy = 0.5 * (y0 + y1);
            const K: f64 = 0.5522847498307936;
            let kx = rx * K;
            let ky = ry * K;
            path.move_to(Point::new(cx + rx, cy));
            path.curve_to(
                Point::new(cx + rx, cy + ky),
                Point::new(cx + kx, cy + ry),
                Point::new(cx, cy + ry),
            );
            path.curve_to(
                Point::new(cx - kx, cy + ry),
                Point::new(cx - rx, cy + ky),
                Point::new(cx - rx, cy),
            );
            path.curve_to(
                Point::new(cx - rx, cy - ky),
                Point::new(cx - kx, cy - ry),
                Point::new(cx, cy - ry),
            );
            path.curve_to(
                Point::new(cx + kx, cy - ry),
                Point::new(cx + rx, cy - ky),
                Point::new(cx + rx, cy),
            );
            path.close_path();
        }
        FillShapeKind::Polygon => {
            if points.len() < 3 {
                return path;
            }
            path.move_to(pt(points[0]));
            for p in &points[1..] {
                path.line_to(pt(*p));
            }
            path.close_path();
        }
    }
    if !path.elements().is_empty() {
        normalize_positive_winding(&mut path);
    }
    path
}

#[inline]
pub(crate) fn is_edge_tiling_fill_glyph(strokes: &[ExpandedStroke]) -> bool {
    if strokes.is_empty() {
        return false;
    }
    let mut touches_edge = false;
    for s in strokes {
        match s {
            ExpandedStroke::FillShape {
                points,
                cutout: false,
                ..
            } => {
                for p in points {
                    if p.x <= 1.0 || p.x >= 199.0 || p.y <= 1.0 || p.y >= 199.0 {
                        touches_edge = true;
                    }
                }
            }
            _ => return false,
        }
    }
    touches_edge
}

pub(crate) fn render_stylist_strokes<S: StrokeStylist>(
    stylist: &S,
    strokes: &[ExpandedStroke],
    remove_overlaps_flag: bool,
) -> Result<BezPath, EngineError> {
    let cfg = stylist.density_config();
    let (analyzed, topo, _) = analyze_strokes_with_topology(strokes, &cfg);

    let mut stroke_paths: Vec<BezPath> = Vec::with_capacity(analyzed.len() * 2);
    for a in &analyzed {
        if let ExpandedStroke::FillShape {
            kind,
            points,
            cutout: true,
        } = a.stroke
        {
            let outer = build_fill_shape_path(*kind, points);
            let mut fg_path = BezPath::new();
            append_paths(&mut fg_path, std::mem::take(&mut stroke_paths));
            if !fg_path.elements().is_empty() {
                let (clean_fg, _) = remove_overlaps_checked(&fg_path);
                let neg_fg = clean_fg.reverse_subpaths();
                if !outer.elements().is_empty() {
                    stroke_paths.push(outer);
                }
                stroke_paths.push(neg_fg);
            } else if !outer.elements().is_empty() {
                stroke_paths.push(outer);
            }
        } else {
            stylist.build_stroke(a, &mut stroke_paths);
        }
    }

    let mut combined = BezPath::new();
    append_paths(&mut combined, stroke_paths);

    if remove_overlaps_flag && !combined.elements().is_empty() {
        combined = remove_overlaps(&combined)?;
    }

    let framing = if is_edge_tiling_fill_glyph(strokes) {
        Affine::IDENTITY
    } else {
        stylist.framing_affine_for_topology(&topo)
    };
    combined.apply_affine(framing);

    Ok(combined)
}

pub(crate) fn render_stylist_strokes_per_stroke<S: StrokeStylist>(
    stylist: &S,
    strokes: &[ExpandedStroke],
    remove_overlaps_flag: bool,
) -> Result<Vec<BezPath>, EngineError> {
    let cfg = stylist.density_config();
    let (analyzed, topo, _) = analyze_strokes_with_topology(strokes, &cfg);
    let framing = if is_edge_tiling_fill_glyph(strokes) {
        Affine::IDENTITY
    } else {
        stylist.framing_affine_for_topology(&topo)
    };
    let mut out = Vec::with_capacity(analyzed.len());

    for a in &analyzed {
        let mut per = Vec::with_capacity(4);
        if let ExpandedStroke::FillShape {
            kind,
            points,
            cutout: true,
        } = a.stroke
        {
            let outer = build_fill_shape_path(*kind, points);
            if !outer.elements().is_empty() {
                per.push(outer);
            }
        } else {
            stylist.build_stroke(a, &mut per);
        }
        let mut combined = BezPath::new();
        append_paths(&mut combined, per);
        if remove_overlaps_flag && !combined.elements().is_empty() {
            combined = remove_overlaps(&combined)?;
        }
        if !combined.elements().is_empty() {
            combined.apply_affine(framing);
        }
        out.push(combined);
    }

    Ok(out)
}

pub(crate) fn render_stylist_strokes_for_source_entry<S: StrokeStylist>(
    stylist: &S,
    strokes: &[ExpandedStroke],
    sources: &[usize],
    target_entry_idx: usize,
) -> BezPath {
    let cfg = stylist.density_config();
    let (analyzed, topo, _) = analyze_strokes_with_topology(strokes, &cfg);
    let mut stroke_paths = Vec::with_capacity(4);

    for (idx, a) in analyzed.iter().enumerate() {
        if sources.get(idx).copied() == Some(target_entry_idx) {
            stylist.build_stroke(a, &mut stroke_paths);
        }
    }

    let mut combined = BezPath::new();
    append_paths(&mut combined, stroke_paths);
    if !combined.elements().is_empty() {
        let framing = if is_edge_tiling_fill_glyph(strokes) {
            Affine::IDENTITY
        } else {
            stylist.framing_affine_for_topology(&topo)
        };
        combined.apply_affine(framing);
    }
    combined
}
