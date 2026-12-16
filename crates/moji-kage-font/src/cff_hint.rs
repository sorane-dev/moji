use std::collections::{BTreeMap, HashMap};

use kurbo::{BezPath, Point, Shape};
use serde::{Deserialize, Serialize};

use crate::cff::{CffGlyphData, IPoint, QuantContour, QuantSeg};
use crate::metrics::FontMetrics;

const MAX_H_STEMS: usize = 23;
const MAX_V_STEMS: usize = 23;

/// Hinting strategy applied to generated OpenType/CFF (`CFF `) tables and Type 2 CharStrings.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum CffHinting {
    /// Emit unhinted CFF outlines (`defaultWidthX`/`nominalWidthX` only in Private DICT).
    None,
    /// Emit full CFF/Type 2 hinting (Private DICT calibration + per-glyph `hstem`/`vstem`/`cntrmask`/`hintmask`).
    #[default]
    Auto,
}

/// Script/width Font DICT classification for multi-FD CID-keyed CFF1 fonts.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord, Default, Serialize, Deserialize)]
pub enum CffFdKind {
    #[default]
    Ideograph,
    Kana,
    Halfwidth,
}

impl CffFdKind {
    pub fn name_suffix(self) -> &'static str {
        match self {
            Self::Ideograph => "Ideograph",
            Self::Kana => "Kana",
            Self::Halfwidth => "Halfwidth",
        }
    }

    pub fn default_nominal_widths(self, metrics: &FontMetrics) -> (u16, u16) {
        match self {
            Self::Ideograph | Self::Kana => (
                metrics.default_advance_width,
                metrics.default_advance_width / 2,
            ),
            Self::Halfwidth => (
                metrics.default_advance_width / 2,
                metrics.default_advance_width / 2,
            ),
        }
    }
}

/// Classify a glyph into `Ideograph`, `Kana`, or `Halfwidth` FD based on codepoints and advance width.
pub fn classify_glyph_fd(codepoints: &[char], advance_width: Option<u16>, upem: u16) -> CffFdKind {
    let hw_width = upem / 2;
    let is_hw_cp = codepoints.iter().any(|&ch| {
        matches!(
            ch as u32,
            0x0020..=0x007E | 0x00A0..=0x036F | 0x2018..=0x201D | 0xFF61..=0xFFDC | 0xFFE8..=0xFFEE
        )
    });
    if advance_width == Some(hw_width) || (is_hw_cp && advance_width != Some(upem)) {
        return CffFdKind::Halfwidth;
    }

    if let Some(&ch) = codepoints.first()
        && matches!(
            ch as u32,
            0x3040..=0x309F | 0x30A0..=0x30FF | 0x31F0..=0x31FF | 0x1B000..=0x1B16F
        )
    {
        return CffFdKind::Kana;
    }

    CffFdKind::Ideograph
}

/// Font-wide or per-FD CFF Private DICT hinting parameters derived from CFF glyph stems and metrics.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CffPrivateHintParams {
    pub blue_values: Vec<i32>,
    pub blue_scale_str: &'static str,
    pub blue_shift: i32,
    pub blue_fuzz: i32,
    pub std_hw: i32,
    pub std_vw: i32,
    pub stem_snap_h: Vec<i32>,
    pub stem_snap_v: Vec<i32>,
    pub force_bold: bool,
    pub language_group: i32,
}

impl CffPrivateHintParams {
    /// Calibrate Private DICT hinting parameters from glyph stem histograms and font metrics.
    pub fn from_glyphs(glyphs: &[CffGlyphData], metrics: &FontMetrics, force_bold: bool) -> Self {
        let refs: Vec<&CffGlyphData> = glyphs.iter().collect();
        Self::from_glyphs_for_fd(&refs, glyphs, metrics, force_bold, CffFdKind::Ideograph)
    }

    /// Calibrate Private DICT hinting parameters for a specific FD slice with global fallback when sparse.
    pub fn from_glyphs_for_fd(
        fd_glyphs: &[&CffGlyphData],
        fallback_glyphs: &[CffGlyphData],
        metrics: &FontMetrics,
        force_bold: bool,
        kind: CffFdKind,
    ) -> Self {
        let upem = metrics.units_per_em;
        let (blue_values, language_group) = match kind {
            CffFdKind::Ideograph | CffFdKind::Kana => {
                let b_bot = -scale_1000(250, upem);
                let b_top = scale_1000(1100, upem);
                (vec![b_bot, b_bot, b_top, b_top], 1)
            }
            CffFdKind::Halfwidth => {
                let base_ov = -scale_1000(10, upem);
                let cap_lo = scale_1000(710, upem);
                let cap_hi = scale_1000(720, upem);
                (vec![base_ov, 0, cap_lo, cap_hi], 0)
            }
        };

        let mut h_hist: BTreeMap<i32, usize> = BTreeMap::new();
        let mut v_hist: BTreeMap<i32, usize> = BTreeMap::new();
        for g in fd_glyphs {
            for &w in &g.h_stem_widths {
                if w > 0 {
                    *h_hist.entry(i32::from(w)).or_insert(0) += 1;
                }
            }
            for &w in &g.v_stem_widths {
                if w > 0 {
                    *v_hist.entry(i32::from(w)).or_insert(0) += 1;
                }
            }
        }

        let h_count: usize = h_hist.values().sum();
        let v_count: usize = v_hist.values().sum();
        if (h_count < 5 || v_count < 5) && !fallback_glyphs.is_empty() {
            let mut fb_h: BTreeMap<i32, usize> = BTreeMap::new();
            let mut fb_v: BTreeMap<i32, usize> = BTreeMap::new();
            for g in fallback_glyphs {
                for &w in &g.h_stem_widths {
                    if w > 0 {
                        *fb_h.entry(i32::from(w)).or_insert(0) += 1;
                    }
                }
                for &w in &g.v_stem_widths {
                    if w > 0 {
                        *fb_v.entry(i32::from(w)).or_insert(0) += 1;
                    }
                }
            }
            if h_count < 5 && !fb_h.is_empty() {
                h_hist = fb_h;
            }
            if v_count < 5 && !fb_v.is_empty() {
                v_hist = fb_v;
            }
        }

        let (std_hw, stem_snap_h) = calibrate_stem_hist(&h_hist, scale_1000(30, upem), upem);
        let (std_vw, stem_snap_v) = calibrate_stem_hist(&v_hist, scale_1000(60, upem), upem);

        Self {
            blue_values,
            blue_scale_str: "0.039625",
            blue_shift: 7,
            blue_fuzz: 1,
            std_hw,
            std_vw,
            stem_snap_h,
            stem_snap_v,
            force_bold,
            language_group,
        }
    }
}

fn calibrate_stem_hist(hist: &BTreeMap<i32, usize>, fallback: i32, upem: u16) -> (i32, Vec<i32>) {
    let total: usize = hist.values().sum();
    if total == 0 {
        let fb = fallback.max(1);
        return (fb, vec![fb]);
    }

    let mut ranked: Vec<(i32, usize)> = hist.iter().map(|(&w, &c)| (w, c)).collect();
    ranked.sort_by(|a, b| b.1.cmp(&a.1).then_with(|| a.0.cmp(&b.0)));

    let std_w = ranked[0].0;
    let min_gap = scale_1000(5, upem).max(4);
    let min_count = (total / 50).max(1);

    let mut modes = vec![std_w];
    for &(w, cnt) in &ranked {
        if modes.len() >= 6 {
            break;
        }
        if cnt < min_count {
            break;
        }
        if modes.iter().all(|&m| (m - w).abs() >= min_gap) {
            modes.push(w);
        }
    }
    modes.sort_unstable();
    modes.dedup();
    modes.truncate(12);
    debug_assert!(modes.contains(&std_w));
    (std_w, modes)
}

#[inline]
pub(crate) fn scale_1000(v_1000: i32, upem: u16) -> i32 {
    let u = i64::from(upem.max(1));
    if v_1000 >= 0 {
        ((i64::from(v_1000) * u + 500) / 1000) as i32
    } else {
        -((i64::from(-v_1000) * u + 500) / 1000) as i32
    }
}

/// A Type 2 stem hint along one axis.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct CffStem {
    /// Bottom edge for `hstem`, left edge for `vstem` (or `y_min + 21` for `-21` ghost).
    pub edge: i32,
    /// Stem width (`> 0` for real stems, `-21` bottom ghost, `-20` top ghost).
    pub width: i32,
    pub span_lo: i32,
    pub span_hi: i32,
    pub support_span: i32,
    pub from_curve: bool,
    pub owner_contours: Vec<usize>,
}

/// Complete CFF/Type 2 hinting plan for a single glyph.
#[derive(Debug, Clone, Default)]
pub(crate) struct GlyphCffHints {
    pub h_stems: Vec<CffStem>,
    pub v_stems: Vec<CffStem>,
    pub uses_masks: bool,
    pub has_overlap: bool,
    pub cntrmasks: Vec<Vec<u8>>,
    pub contour_masks: Vec<Vec<u8>>,
    pub segment_mask_overrides: HashMap<(usize, usize), Vec<u8>>,
    pub h_stem_widths: Vec<i16>,
    pub v_stem_widths: Vec<i16>,
}

#[derive(Debug, Clone, Copy)]
struct StemEdge {
    contour_idx: usize,
    coord: i32,
    span_lo: i32,
    span_hi: i32,
    /// For H edges (`dx = x1 - x0`): `+1` = bottom edge (ink above), `-1` = top edge (ink below).
    /// For V edges (`dy = y1 - y0`): `-1` = left edge (ink right), `+1` = right edge (ink left).
    dir: i8,
    is_curve: bool,
}

#[derive(Debug, Clone, Copy)]
struct ContourMeta {
    is_outer: bool,
    x_min: i32,
    y_min: i32,
    x_max: i32,
    y_max: i32,
}

fn contour_meta(c: &QuantContour) -> ContourMeta {
    let mut path = BezPath::new();
    let start = Point::new(f64::from(c.start.x), f64::from(c.start.y));
    path.move_to(start);

    let mut x_min = i32::from(c.start.x);
    let mut y_min = i32::from(c.start.y);
    let mut x_max = x_min;
    let mut y_max = y_min;

    let mut update = |pt: IPoint| {
        x_min = x_min.min(i32::from(pt.x));
        y_min = y_min.min(i32::from(pt.y));
        x_max = x_max.max(i32::from(pt.x));
        y_max = y_max.max(i32::from(pt.y));
    };

    for &seg in &c.segs {
        match seg {
            QuantSeg::Line(p) => {
                update(p);
                path.line_to((f64::from(p.x), f64::from(p.y)));
            }
            QuantSeg::Curve(c1, c2, p3) => {
                update(c1);
                update(c2);
                update(p3);
                path.curve_to(
                    (f64::from(c1.x), f64::from(c1.y)),
                    (f64::from(c2.x), f64::from(c2.y)),
                    (f64::from(p3.x), f64::from(p3.y)),
                );
            }
        }
    }
    path.close_path();

    // Y-up PostScript outer contours are CCW -> positive Green's theorem area.
    ContourMeta {
        is_outer: path.area() > 0.0,
        x_min,
        y_min,
        x_max,
        y_max,
    }
}

#[inline]
fn eval_cubic_1d(p0: f64, c1: f64, c2: f64, p3: f64, t: f64) -> f64 {
    let mt = 1.0 - t;
    mt * mt * mt * p0 + 3.0 * mt * mt * t * c1 + 3.0 * mt * t * t * c2 + t * t * t * p3
}

#[inline]
fn eval_cubic_deriv_1d(p0: f64, c1: f64, c2: f64, p3: f64, t: f64) -> f64 {
    let mt = 1.0 - t;
    3.0 * (mt * mt * (c1 - p0) + 2.0 * mt * t * (c2 - c1) + t * t * (p3 - c2))
}

fn quadratic_roots_unit(a: f64, b_half: f64, c: f64) -> [Option<f64>; 2] {
    if a.abs() < 1e-6 {
        if b_half.abs() < 1e-6 {
            return [None, None];
        }
        return [Some(-c / (2.0 * b_half)), None];
    }
    let disc = b_half * b_half - a * c;
    if disc < 0.0 {
        return [None, None];
    }
    let s = disc.sqrt();
    [Some((-b_half - s) / a), Some((-b_half + s) / a)]
}

fn push_curve_extrema_edges(
    contour_idx: usize,
    [p0, c1, c2, p3]: [IPoint; 4],
    upem: u16,
    h_edges: &mut Vec<StemEdge>,
    v_edges: &mut Vec<StemEdge>,
) {
    let min_span = scale_1000(14, upem);
    let max_dev = scale_1000(4, upem);
    let half_span = scale_1000(18, upem);
    let min_end_tan = scale_1000(6, upem);

    let (p0x, p0y) = (f64::from(p0.x), f64::from(p0.y));
    let (c1x, c1y) = (f64::from(c1.x), f64::from(c1.y));
    let (c2x, c2y) = (f64::from(c2.x), f64::from(c2.y));
    let (p3x, p3y) = (f64::from(p3.x), f64::from(p3.y));

    let x_min = i32::from(p0.x.min(c1.x).min(c2.x).min(p3.x));
    let x_max = i32::from(p0.x.max(c1.x).max(c2.x).max(p3.x));
    let y_min = i32::from(p0.y.min(c1.y).min(c2.y).min(p3.y));
    let y_max = i32::from(p0.y.max(c1.y).max(c2.y).max(p3.y));

    let dx_chord = i32::from(p3.x) - i32::from(p0.x);
    let dy_chord = i32::from(p3.y) - i32::from(p0.y);

    // Horizontal: either nearly-flat cubic segment or extrema / endpoint horizontal tangents.
    if y_max - y_min <= max_dev
        && dx_chord.abs() >= min_span
        && dy_chord.abs() * 10 <= dx_chord.abs()
    {
        h_edges.push(StemEdge {
            contour_idx,
            coord: (i32::from(p0.y) + i32::from(p3.y)) / 2,
            span_lo: i32::from(p0.x.min(p3.x)),
            span_hi: i32::from(p0.x.max(p3.x)),
            dir: if dx_chord > 0 { 1 } else { -1 },
            is_curve: false,
        });
    } else {
        let v0 = c1y - p0y;
        let v1 = c2y - c1y;
        let v2 = p3y - c2y;
        let a = v0 - 2.0 * v1 + v2;
        let b_half = v1 - v0;
        let c = v0;
        for root in quadratic_roots_unit(a, b_half, c).into_iter().flatten() {
            if root > 0.02 && root < 0.98 {
                let dxdt = eval_cubic_deriv_1d(p0x, c1x, c2x, p3x, root);
                if dxdt.abs() >= 1.0 {
                    let xt = eval_cubic_1d(p0x, c1x, c2x, p3x, root).round() as i32;
                    let yt = eval_cubic_1d(p0y, c1y, c2y, p3y, root).round() as i32;
                    let sl = (xt - half_span).max(x_min);
                    let sh = (xt + half_span).min(x_max);
                    h_edges.push(StemEdge {
                        contour_idx,
                        coord: yt,
                        span_lo: sl,
                        span_hi: sh.max(sl + 1),
                        dir: if dxdt > 0.0 { 1 } else { -1 },
                        is_curve: true,
                    });
                }
            }
        }
        if (i32::from(c1.y) - i32::from(p0.y)).abs() <= 1
            && (i32::from(c1.x) - i32::from(p0.x)).abs() >= min_end_tan
        {
            let sl = (i32::from(p0.x) - half_span).max(x_min);
            let sh = (i32::from(p0.x) + half_span).min(x_max);
            h_edges.push(StemEdge {
                contour_idx,
                coord: i32::from(p0.y),
                span_lo: sl,
                span_hi: sh.max(sl + 1),
                dir: if c1.x > p0.x { 1 } else { -1 },
                is_curve: true,
            });
        }
        if (i32::from(p3.y) - i32::from(c2.y)).abs() <= 1
            && (i32::from(p3.x) - i32::from(c2.x)).abs() >= min_end_tan
        {
            let sl = (i32::from(p3.x) - half_span).max(x_min);
            let sh = (i32::from(p3.x) + half_span).min(x_max);
            h_edges.push(StemEdge {
                contour_idx,
                coord: i32::from(p3.y),
                span_lo: sl,
                span_hi: sh.max(sl + 1),
                dir: if p3.x > c2.x { 1 } else { -1 },
                is_curve: true,
            });
        }
    }

    // Vertical: either nearly-flat cubic segment or extrema / endpoint vertical tangents.
    if x_max - x_min <= max_dev
        && dy_chord.abs() >= min_span
        && dx_chord.abs() * 10 <= dy_chord.abs()
    {
        v_edges.push(StemEdge {
            contour_idx,
            coord: (i32::from(p0.x) + i32::from(p3.x)) / 2,
            span_lo: i32::from(p0.y.min(p3.y)),
            span_hi: i32::from(p0.y.max(p3.y)),
            dir: if dy_chord < 0 { -1 } else { 1 },
            is_curve: false,
        });
    } else {
        let u0 = c1x - p0x;
        let u1 = c2x - c1x;
        let u2 = p3x - c2x;
        let a = u0 - 2.0 * u1 + u2;
        let b_half = u1 - u0;
        let c = u0;
        for root in quadratic_roots_unit(a, b_half, c).into_iter().flatten() {
            if root > 0.02 && root < 0.98 {
                let dydt = eval_cubic_deriv_1d(p0y, c1y, c2y, p3y, root);
                if dydt.abs() >= 1.0 {
                    let xt = eval_cubic_1d(p0x, c1x, c2x, p3x, root).round() as i32;
                    let yt = eval_cubic_1d(p0y, c1y, c2y, p3y, root).round() as i32;
                    let sl = (yt - half_span).max(y_min);
                    let sh = (yt + half_span).min(y_max);
                    v_edges.push(StemEdge {
                        contour_idx,
                        coord: xt,
                        span_lo: sl,
                        span_hi: sh.max(sl + 1),
                        dir: if dydt < 0.0 { -1 } else { 1 },
                        is_curve: true,
                    });
                }
            }
        }
        if (i32::from(c1.x) - i32::from(p0.x)).abs() <= 1
            && (i32::from(c1.y) - i32::from(p0.y)).abs() >= min_end_tan
        {
            let sl = (i32::from(p0.y) - half_span).max(y_min);
            let sh = (i32::from(p0.y) + half_span).min(y_max);
            v_edges.push(StemEdge {
                contour_idx,
                coord: i32::from(p0.x),
                span_lo: sl,
                span_hi: sh.max(sl + 1),
                dir: if c1.y < p0.y { -1 } else { 1 },
                is_curve: true,
            });
        }
        if (i32::from(p3.x) - i32::from(c2.x)).abs() <= 1
            && (i32::from(p3.y) - i32::from(c2.y)).abs() >= min_end_tan
        {
            let sl = (i32::from(p3.y) - half_span).max(y_min);
            let sh = (i32::from(p3.y) + half_span).min(y_max);
            v_edges.push(StemEdge {
                contour_idx,
                coord: i32::from(p3.x),
                span_lo: sl,
                span_hi: sh.max(sl + 1),
                dir: if p3.y < c2.y { -1 } else { 1 },
                is_curve: true,
            });
        }
    }
}

fn extract_edges(
    contours: &[QuantContour],
    upem: u16,
) -> (Vec<StemEdge>, Vec<StemEdge>, Vec<ContourMeta>) {
    let min_span = scale_1000(14, upem);
    let max_dev = scale_1000(4, upem);

    let mut h_edges = Vec::new();
    let mut v_edges = Vec::new();
    let mut metas = Vec::with_capacity(contours.len());

    for (c_idx, contour) in contours.iter().enumerate() {
        metas.push(contour_meta(contour));
        let mut cur = contour.start;
        let push_line = |p0: IPoint, p1: IPoint, he: &mut Vec<StemEdge>, ve: &mut Vec<StemEdge>| {
            let dx = i32::from(p1.x) - i32::from(p0.x);
            let dy = i32::from(p1.y) - i32::from(p0.y);
            if dx.abs() >= min_span && dy.abs() <= max_dev && dy.abs() * 10 <= dx.abs() {
                he.push(StemEdge {
                    contour_idx: c_idx,
                    coord: (i32::from(p0.y) + i32::from(p1.y)) / 2,
                    span_lo: i32::from(p0.x.min(p1.x)),
                    span_hi: i32::from(p0.x.max(p1.x)),
                    dir: if dx > 0 { 1 } else { -1 },
                    is_curve: false,
                });
            }
            if dy.abs() >= min_span && dx.abs() <= max_dev && dx.abs() * 10 <= dy.abs() {
                ve.push(StemEdge {
                    contour_idx: c_idx,
                    coord: (i32::from(p0.x) + i32::from(p1.x)) / 2,
                    span_lo: i32::from(p0.y.min(p1.y)),
                    span_hi: i32::from(p0.y.max(p1.y)),
                    dir: if dy < 0 { -1 } else { 1 },
                    is_curve: false,
                });
            }
        };

        for &seg in &contour.segs {
            match seg {
                QuantSeg::Line(p1) => {
                    push_line(cur, p1, &mut h_edges, &mut v_edges);
                    cur = p1;
                }
                QuantSeg::Curve(c1, c2, p3) => {
                    push_curve_extrema_edges(
                        c_idx,
                        [cur, c1, c2, p3],
                        upem,
                        &mut h_edges,
                        &mut v_edges,
                    );
                    cur = p3;
                }
            }
        }
        if cur != contour.start {
            push_line(cur, contour.start, &mut h_edges, &mut v_edges);
        }
    }

    coalesce_edges(&mut h_edges);
    coalesce_edges(&mut v_edges);
    (h_edges, v_edges, metas)
}

fn coalesce_edges(edges: &mut Vec<StemEdge>) {
    if edges.len() <= 1 {
        return;
    }
    edges.sort_by_key(|e| (e.contour_idx, e.dir, e.coord, e.span_lo));
    let mut out: Vec<StemEdge> = Vec::with_capacity(edges.len());
    for e in edges.drain(..) {
        if let Some(last) = out.last_mut()
            && last.contour_idx == e.contour_idx
            && last.dir == e.dir
            && (last.coord - e.coord).abs() <= 1
            && e.span_lo <= last.span_hi + 2
            && last.span_lo <= e.span_hi + 2
        {
            if !e.is_curve && last.is_curve {
                last.coord = e.coord;
                last.is_curve = false;
            }
            last.span_lo = last.span_lo.min(e.span_lo);
            last.span_hi = last.span_hi.max(e.span_hi);
        } else {
            out.push(e);
        }
    }
    *edges = out;
}

fn pair_stems(
    edges: &[StemEdge],
    metas: &[ContourMeta],
    upem: u16,
    horizontal: bool,
) -> Vec<CffStem> {
    let min_w = scale_1000(10, upem);
    let max_w = scale_1000(135, upem);
    let min_ov_flat = scale_1000(12, upem).max(2);
    let min_ov_curve = scale_1000(6, upem).max(1);
    let blocker_ov_min = scale_1000(4, upem).max(2);

    let (lo_dir, hi_dir) = if horizontal { (1i8, -1i8) } else { (-1i8, 1i8) };

    let valid_geometry = |e_lo: &StemEdge, e_hi: &StemEdge| -> Option<(i32, i32, i32, i32)> {
        let w = e_hi.coord - e_lo.coord;
        if w < min_w || w > max_w {
            return None;
        }
        let ov_lo = e_lo.span_lo.max(e_hi.span_lo);
        let ov_hi = e_lo.span_hi.min(e_hi.span_hi);
        let ov = ov_hi - ov_lo;
        let req_ov = if e_lo.is_curve || e_hi.is_curve {
            min_ov_curve
        } else {
            min_ov_flat
        };
        if ov < req_ov {
            return None;
        }
        // Reject bridging across a counter or white gap containing another edge.
        // Edges from a third CCW outer contour (overlapping KAGE strokes) represent ink union,
        // not a white gap, so only same-contour edges or CW hole edges can block a stem.
        let blocked = edges.iter().any(|mid| {
            (mid.contour_idx == e_lo.contour_idx
                || mid.contour_idx == e_hi.contour_idx
                || !metas[mid.contour_idx].is_outer)
                && mid.coord > e_lo.coord + 1
                && mid.coord < e_hi.coord - 1
                && (mid.span_hi.min(ov_hi) - mid.span_lo.max(ov_lo)) >= blocker_ov_min
        });
        if blocked {
            return None;
        }
        Some((w, ov, ov_lo, ov_hi))
    };

    let mut has_pass1_match = vec![false; edges.len()];
    let mut raw_stems: Vec<CffStem> = Vec::new();

    // Pass 1: same contour OR opposite winding (CCW outer <-> CW hole).
    for (i_lo, e_lo) in edges.iter().enumerate() {
        if e_lo.dir != lo_dir {
            continue;
        }
        let mut best: Option<(usize, i32, i32, i32, i32)> = None;
        for (i_hi, e_hi) in edges.iter().enumerate() {
            if e_hi.dir != hi_dir {
                continue;
            }
            let same_contour = e_lo.contour_idx == e_hi.contour_idx;
            let outer_hole = metas[e_lo.contour_idx].is_outer != metas[e_hi.contour_idx].is_outer;
            if !same_contour && !outer_hole {
                continue;
            }
            if let Some((w, ov, ov_lo, ov_hi)) = valid_geometry(e_lo, e_hi) {
                has_pass1_match[i_lo] = true;
                has_pass1_match[i_hi] = true;
                let better = match best {
                    None => true,
                    Some((_, bw, bov, _, _)) => (w, -ov) < (bw, -bov),
                };
                if better {
                    best = Some((i_hi, w, ov, ov_lo, ov_hi));
                }
            }
        }
        if let Some((i_hi, w, ov, ov_lo, ov_hi)) = best {
            let e_hi = &edges[i_hi];
            let mut owners = vec![e_lo.contour_idx];
            if e_hi.contour_idx != e_lo.contour_idx {
                owners.push(e_hi.contour_idx);
            }
            owners.sort_unstable();
            owners.dedup();
            raw_stems.push(CffStem {
                edge: e_lo.coord,
                width: w,
                span_lo: ov_lo,
                span_hi: ov_hi,
                support_span: ov,
                from_curve: e_lo.is_curve && e_hi.is_curve,
                owner_contours: owners,
            });
        }
    }

    // Pass 2: hole-to-hole bridges (e.g., middle bar of Clean '日'/'目'/'田' between two CW holes)
    // when neither hole edge had a Pass-1 match. Never pair two distinct CCW outer contours,
    // since overlapping KAGE stroke end-caps would synthesize bogus half-width stems.
    for (i_lo, e_lo) in edges.iter().enumerate() {
        if e_lo.dir != lo_dir || has_pass1_match[i_lo] || metas[e_lo.contour_idx].is_outer {
            continue;
        }
        let mut best: Option<(usize, i32, i32, i32, i32)> = None;
        for (i_hi, e_hi) in edges.iter().enumerate() {
            if e_hi.dir != hi_dir || has_pass1_match[i_hi] || metas[e_hi.contour_idx].is_outer {
                continue;
            }
            if let Some((w, ov, ov_lo, ov_hi)) = valid_geometry(e_lo, e_hi) {
                let better = match best {
                    None => true,
                    Some((_, bw, bov, _, _)) => (w, -ov) < (bw, -bov),
                };
                if better {
                    best = Some((i_hi, w, ov, ov_lo, ov_hi));
                }
            }
        }
        if let Some((i_hi, w, ov, ov_lo, ov_hi)) = best {
            let e_hi = &edges[i_hi];
            let mut owners = vec![e_lo.contour_idx];
            if e_hi.contour_idx != e_lo.contour_idx {
                owners.push(e_hi.contour_idx);
            }
            owners.sort_unstable();
            owners.dedup();
            raw_stems.push(CffStem {
                edge: e_lo.coord,
                width: w,
                span_lo: ov_lo,
                span_hi: ov_hi,
                support_span: ov,
                from_curve: e_lo.is_curve && e_hi.is_curve,
                owner_contours: owners,
            });
        }
    }

    merge_coaligned_stems(raw_stems)
}

fn merge_coaligned_stems(mut stems: Vec<CffStem>) -> Vec<CffStem> {
    if stems.len() <= 1 {
        return stems;
    }
    stems.sort_by_key(|s| (s.edge, s.width, -s.support_span));
    let mut merged: Vec<CffStem> = Vec::with_capacity(stems.len());
    for s in stems {
        if let Some(existing) = merged
            .iter_mut()
            .find(|m| (m.edge - s.edge).abs() <= 1 && (m.width - s.width).abs() <= 2)
        {
            let w0 = i64::from(existing.support_span.max(1));
            let w1 = i64::from(s.support_span.max(1));
            let total = w0 + w1;
            existing.edge = ((i64::from(existing.edge) * w0 + i64::from(s.edge) * w1 + total / 2)
                / total) as i32;
            existing.width =
                ((i64::from(existing.width) * w0 + i64::from(s.width) * w1 + total / 2) / total)
                    as i32;
            existing.span_lo = existing.span_lo.min(s.span_lo);
            existing.span_hi = existing.span_hi.max(s.span_hi);
            existing.support_span = existing.support_span.saturating_add(s.support_span);
            existing.from_curve = existing.from_curve && s.from_curve;
            existing.owner_contours.extend_from_slice(&s.owner_contours);
            existing.owner_contours.sort_unstable();
            existing.owner_contours.dedup();
        } else {
            merged.push(s);
        }
    }
    merged
}

#[inline]
fn stem_range(stem: &CffStem) -> (i32, i32) {
    if stem.width == -21 {
        let p = stem.edge - 21;
        (p, p)
    } else if stem.width == -20 {
        (stem.edge, stem.edge)
    } else {
        (stem.edge, stem.edge + stem.width)
    }
}

#[inline]
fn stems_conflict(a: &CffStem, b: &CffStem) -> bool {
    let (a0, a1) = stem_range(a);
    let (b0, b1) = stem_range(b);
    a0 <= b1 + 1 && b0 <= a1 + 1
}

#[inline]
fn set_mask_bit(mask: &mut [u8], bit: usize) {
    mask[bit >> 3] |= 1u8 << (7 - (bit & 7));
}

#[inline]
fn intervals_overlap_len(a0: i32, a1: i32, b0: i32, b1: i32) -> i32 {
    a1.min(b1) - a0.max(b0)
}

#[inline]
fn interval_distance(a0: i32, a1: i32, b0: i32, b1: i32) -> i32 {
    if a1 < b0 {
        b0 - a1
    } else if b1 < a0 {
        a0 - b1
    } else {
        0
    }
}

fn select_counter_masks(h_stems: &[CffStem], v_stems: &[CffStem], mask_len: usize) -> Vec<Vec<u8>> {
    if h_stems.len() < 3 || mask_len == 0 {
        return Vec::new();
    }
    let h_count = h_stems.len();
    // Sort H-stem indices by support_span descending as column seeds.
    let mut seeds: Vec<usize> = (0..h_count).filter(|&i| h_stems[i].width > 0).collect();
    seeds.sort_by(|&a, &b| {
        h_stems[b]
            .support_span
            .cmp(&h_stems[a].support_span)
            .then_with(|| a.cmp(&b))
    });

    let mut groups: Vec<Vec<u8>> = Vec::new();
    let mut covered_h = vec![false; h_count];

    for seed_idx in seeds {
        if groups.len() >= 3 {
            break;
        }
        if covered_h[seed_idx] {
            continue;
        }
        let seed = &h_stems[seed_idx];
        let mut cands: Vec<usize> = (0..h_count)
            .filter(|&i| {
                h_stems[i].width > 0
                    && intervals_overlap_len(
                        h_stems[i].span_lo,
                        h_stems[i].span_hi,
                        seed.span_lo,
                        seed.span_hi,
                    ) > 0
            })
            .collect();
        if cands.len() < 3 {
            continue;
        }
        // Greedily pick non-conflicting H-stems sorted by support_span desc, ensuring >= 3 bars.
        cands.sort_by(|&a, &b| {
            h_stems[b]
                .support_span
                .cmp(&h_stems[a].support_span)
                .then_with(|| a.cmp(&b))
        });
        let mut chosen_h: Vec<usize> = Vec::new();
        for idx in cands {
            if chosen_h
                .iter()
                .all(|&prev| !stems_conflict(&h_stems[prev], &h_stems[idx]))
            {
                chosen_h.push(idx);
            }
        }
        if chosen_h.len() < 3 {
            continue;
        }
        let mut mask = vec![0u8; mask_len];
        let mut y_lo = i32::MAX;
        let mut y_hi = i32::MIN;
        for &hi in &chosen_h {
            set_mask_bit(&mut mask, hi);
            covered_h[hi] = true;
            y_lo = y_lo.min(h_stems[hi].edge);
            y_hi = y_hi.max(h_stems[hi].edge + h_stems[hi].width);
        }

        // Also include mutually non-overlapping V-stems overlapping this group's Y range.
        let mut v_cands: Vec<usize> = (0..v_stems.len())
            .filter(|&vi| {
                intervals_overlap_len(v_stems[vi].span_lo, v_stems[vi].span_hi, y_lo, y_hi) > 0
            })
            .collect();
        v_cands.sort_by(|&a, &b| {
            v_stems[b]
                .support_span
                .cmp(&v_stems[a].support_span)
                .then_with(|| a.cmp(&b))
        });
        let mut chosen_v: Vec<usize> = Vec::new();
        for vi in v_cands {
            if chosen_v
                .iter()
                .all(|&prev| !stems_conflict(&v_stems[prev], &v_stems[vi]))
            {
                chosen_v.push(vi);
                set_mask_bit(&mut mask, h_count + vi);
            }
        }

        if !groups.contains(&mask) {
            groups.push(mask);
        }
    }

    groups
}

fn build_mask_for_contour(
    c_idx: usize,
    meta: &ContourMeta,
    h_stems: &[CffStem],
    v_stems: &[CffStem],
    forced_h: Option<usize>,
    mask_len: usize,
) -> Vec<u8> {
    let mut mask = vec![0u8; mask_len];
    let h_count = h_stems.len();

    // H-stems: forced -> owned by contour -> overlapping X bbox -> nearest X -> support_span desc.
    let mut chosen_h: Vec<usize> = Vec::new();
    if let Some(fh) = forced_h {
        chosen_h.push(fh);
        set_mask_bit(&mut mask, fh);
    }

    let mut owned_h: Vec<usize> = (0..h_count)
        .filter(|&i| Some(i) != forced_h && h_stems[i].owner_contours.contains(&c_idx))
        .collect();
    owned_h.sort_by(|&a, &b| {
        h_stems[b]
            .support_span
            .cmp(&h_stems[a].support_span)
            .then_with(|| a.cmp(&b))
    });
    for hi in owned_h {
        if chosen_h
            .iter()
            .all(|&prev| !stems_conflict(&h_stems[prev], &h_stems[hi]))
        {
            chosen_h.push(hi);
            set_mask_bit(&mut mask, hi);
        }
    }

    let mut other_h: Vec<usize> = (0..h_count)
        .filter(|&i| Some(i) != forced_h && !h_stems[i].owner_contours.contains(&c_idx))
        .collect();
    other_h.sort_by(|&a, &b| {
        let ov_a = intervals_overlap_len(
            h_stems[a].span_lo,
            h_stems[a].span_hi,
            meta.x_min,
            meta.x_max,
        );
        let ov_b = intervals_overlap_len(
            h_stems[b].span_lo,
            h_stems[b].span_hi,
            meta.x_min,
            meta.x_max,
        );
        let has_ov_a = ov_a > 0;
        let has_ov_b = ov_b > 0;
        let dist_a = interval_distance(
            h_stems[a].span_lo,
            h_stems[a].span_hi,
            meta.x_min,
            meta.x_max,
        );
        let dist_b = interval_distance(
            h_stems[b].span_lo,
            h_stems[b].span_hi,
            meta.x_min,
            meta.x_max,
        );
        has_ov_b
            .cmp(&has_ov_a)
            .then_with(|| dist_a.cmp(&dist_b))
            .then_with(|| ov_b.cmp(&ov_a))
            .then_with(|| h_stems[b].support_span.cmp(&h_stems[a].support_span))
            .then_with(|| a.cmp(&b))
    });
    for hi in other_h {
        if chosen_h
            .iter()
            .all(|&prev| !stems_conflict(&h_stems[prev], &h_stems[hi]))
        {
            chosen_h.push(hi);
            set_mask_bit(&mut mask, hi);
        }
    }

    // V-stems: owned by contour -> overlapping Y bbox -> nearest Y -> support_span desc.
    let mut chosen_v: Vec<usize> = Vec::new();
    let mut owned_v: Vec<usize> = (0..v_stems.len())
        .filter(|&i| v_stems[i].owner_contours.contains(&c_idx))
        .collect();
    owned_v.sort_by(|&a, &b| {
        v_stems[b]
            .support_span
            .cmp(&v_stems[a].support_span)
            .then_with(|| a.cmp(&b))
    });
    for vi in owned_v {
        if chosen_v
            .iter()
            .all(|&prev| !stems_conflict(&v_stems[prev], &v_stems[vi]))
        {
            chosen_v.push(vi);
            set_mask_bit(&mut mask, h_count + vi);
        }
    }

    let mut other_v: Vec<usize> = (0..v_stems.len())
        .filter(|&i| !v_stems[i].owner_contours.contains(&c_idx))
        .collect();
    other_v.sort_by(|&a, &b| {
        let ov_a = intervals_overlap_len(
            v_stems[a].span_lo,
            v_stems[a].span_hi,
            meta.y_min,
            meta.y_max,
        );
        let ov_b = intervals_overlap_len(
            v_stems[b].span_lo,
            v_stems[b].span_hi,
            meta.y_min,
            meta.y_max,
        );
        let has_ov_a = ov_a > 0;
        let has_ov_b = ov_b > 0;
        let dist_a = interval_distance(
            v_stems[a].span_lo,
            v_stems[a].span_hi,
            meta.y_min,
            meta.y_max,
        );
        let dist_b = interval_distance(
            v_stems[b].span_lo,
            v_stems[b].span_hi,
            meta.y_min,
            meta.y_max,
        );
        has_ov_b
            .cmp(&has_ov_a)
            .then_with(|| dist_a.cmp(&dist_b))
            .then_with(|| ov_b.cmp(&ov_a))
            .then_with(|| v_stems[b].support_span.cmp(&v_stems[a].support_span))
            .then_with(|| a.cmp(&b))
    });
    for vi in other_v {
        if chosen_v
            .iter()
            .all(|&prev| !stems_conflict(&v_stems[prev], &v_stems[vi]))
        {
            chosen_v.push(vi);
            set_mask_bit(&mut mask, h_count + vi);
        }
    }

    mask
}

#[inline]
fn mask_has_bit(mask: &[u8], bit: usize) -> bool {
    (mask[bit >> 3] & (1u8 << (7 - (bit & 7)))) != 0
}

#[inline]
fn point_in_stem_band_y(y: i32, s: &CffStem) -> bool {
    let (lo, hi) = stem_range(s);
    y >= lo - 2 && y <= hi + 2
}

/// Analyze quantized post-winding-reversal CFF contours and compute Type 2 stems + masks.
pub(crate) fn compute_glyph_cff_hints(contours: &[QuantContour], upem: u16) -> GlyphCffHints {
    if contours.is_empty() {
        return GlyphCffHints::default();
    }

    let (h_edges, v_edges, metas) = extract_edges(contours, upem);
    let mut h_stems = pair_stems(&h_edges, &metas, upem, true);
    let mut v_stems = pair_stems(&v_edges, &metas, upem, false);

    // Fallback ghost horizontal hints for glyphs with vertical strokes only (e.g., 丨, 川, o).
    if h_stems.is_empty() {
        let mut gy_min = i32::MAX;
        let mut gy_max = i32::MIN;
        for m in &metas {
            gy_min = gy_min.min(m.y_min);
            gy_max = gy_max.max(m.y_max);
        }
        if gy_min < gy_max - 20 && (gy_max - gy_min) >= scale_1000(60, upem) {
            let owners: Vec<usize> = (0..contours.len()).collect();
            h_stems.push(CffStem {
                edge: gy_min + 21,
                width: -21,
                span_lo: metas[0].x_min,
                span_hi: metas[0].x_max,
                support_span: 1,
                from_curve: false,
                owner_contours: owners.clone(),
            });
            h_stems.push(CffStem {
                edge: gy_max,
                width: -20,
                span_lo: metas[0].x_min,
                span_hi: metas[0].x_max,
                support_span: 1,
                from_curve: false,
                owner_contours: owners,
            });
        }
    }

    if h_stems.len() > MAX_H_STEMS {
        h_stems.sort_by(|a, b| {
            a.from_curve
                .cmp(&b.from_curve)
                .then_with(|| b.support_span.cmp(&a.support_span))
        });
        h_stems.truncate(MAX_H_STEMS);
    }
    if v_stems.len() > MAX_V_STEMS {
        v_stems.sort_by(|a, b| {
            a.from_curve
                .cmp(&b.from_curve)
                .then_with(|| b.support_span.cmp(&a.support_span))
        });
        v_stems.truncate(MAX_V_STEMS);
    }

    h_stems.sort_by_key(|s| (s.edge, s.width));
    v_stems.sort_by_key(|s| (s.edge, s.width));

    let h_stem_widths: Vec<i16> = h_stems
        .iter()
        .filter(|s| s.width > 0)
        .map(|s| s.width.clamp(1, i32::from(i16::MAX)) as i16)
        .collect();
    let v_stem_widths: Vec<i16> = v_stems
        .iter()
        .filter(|s| s.width > 0)
        .map(|s| s.width.clamp(1, i32::from(i16::MAX)) as i16)
        .collect();

    let total_stems = h_stems.len() + v_stems.len();
    if total_stems == 0 {
        return GlyphCffHints::default();
    }

    let mut has_overlap = false;
    for i in 0..h_stems.len() {
        for j in (i + 1)..h_stems.len() {
            if stems_conflict(&h_stems[i], &h_stems[j]) {
                has_overlap = true;
                break;
            }
        }
        if has_overlap {
            break;
        }
    }
    if !has_overlap {
        for i in 0..v_stems.len() {
            for j in (i + 1)..v_stems.len() {
                if stems_conflict(&v_stems[i], &v_stems[j]) {
                    has_overlap = true;
                    break;
                }
            }
            if has_overlap {
                break;
            }
        }
    }

    let mask_len = total_stems.div_ceil(8);
    let cntrmasks = select_counter_masks(&h_stems, &v_stems, mask_len);
    let uses_masks = has_overlap || !cntrmasks.is_empty();

    let mut contour_masks = Vec::new();
    let mut segment_mask_overrides: HashMap<(usize, usize), Vec<u8>> = HashMap::new();

    if uses_masks {
        contour_masks.reserve(contours.len());
        for (c_idx, meta) in metas.iter().enumerate() {
            let base_mask = build_mask_for_contour(c_idx, meta, &h_stems, &v_stems, None, mask_len);

            // Detect missed H-stems owned by this contour (e.g., Clean merged contours) and add
            // optional mid-contour hintmask switches without splitting multi-segment runs needlessly.
            let missed_h: Vec<usize> = (0..h_stems.len())
                .filter(|&hi| {
                    h_stems[hi].owner_contours.contains(&c_idx) && !mask_has_bit(&base_mask, hi)
                })
                .collect();

            if !missed_h.is_empty() && !contours[c_idx].segs.is_empty() {
                let segs = &contours[c_idx].segs;
                let n_segs = segs.len();
                let mut pts: Vec<IPoint> = Vec::with_capacity(n_segs + 1);
                pts.push(contours[c_idx].start);
                for &seg in segs {
                    pts.push(match seg {
                        QuantSeg::Line(p) => p,
                        QuantSeg::Curve(_, _, p3) => p3,
                    });
                }

                let mut cur_mask = base_mask.clone();
                for seg_idx in 0..n_segs {
                    let prev_pt = pts[seg_idx];
                    let end_pt = pts[seg_idx + 1];
                    let next_pt = pts[if seg_idx + 2 < pts.len() {
                        seg_idx + 2
                    } else {
                        0
                    }];
                    let p0y = i32::from(prev_pt.y);
                    let ey = i32::from(end_pt.y);
                    let ny = i32::from(next_pt.y);
                    let mut target_mask: Option<Vec<u8>> = None;

                    if let Some(&mh) = missed_h.iter().find(|&&hi| {
                        let s = &h_stems[hi];
                        !mask_has_bit(&cur_mask, hi)
                            && point_in_stem_band_y(ey, s)
                            && (point_in_stem_band_y(p0y, s) || point_in_stem_band_y(ny, s))
                            && !(0..h_stems.len()).any(|act| {
                                mask_has_bit(&cur_mask, act)
                                    && stems_conflict(&h_stems[act], s)
                                    && point_in_stem_band_y(ey, &h_stems[act])
                            })
                    }) {
                        target_mask = Some(build_mask_for_contour(
                            c_idx,
                            meta,
                            &h_stems,
                            &v_stems,
                            Some(mh),
                            mask_len,
                        ));
                    } else if cur_mask != base_mask
                        && (0..h_stems.len()).any(|hi| {
                            mask_has_bit(&base_mask, hi)
                                && !mask_has_bit(&cur_mask, hi)
                                && h_stems[hi].owner_contours.contains(&c_idx)
                                && point_in_stem_band_y(ey, &h_stems[hi])
                                && (point_in_stem_band_y(p0y, &h_stems[hi])
                                    || point_in_stem_band_y(ny, &h_stems[hi]))
                        })
                    {
                        target_mask = Some(base_mask.clone());
                    }

                    if let Some(tm) = target_mask
                        && tm != cur_mask
                    {
                        cur_mask = tm.clone();
                        segment_mask_overrides.insert((c_idx, seg_idx), tm);
                    }
                }
            }

            contour_masks.push(base_mask);
        }
    }

    GlyphCffHints {
        h_stems,
        v_stems,
        uses_masks,
        has_overlap,
        cntrmasks,
        contour_masks,
        segment_mask_overrides,
        h_stem_widths,
        v_stem_widths,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::FontBuildError;
    use crate::cff::{bezpath_to_cff_glyph_with_hinting, decode_quant_contours_for_test};

    #[test]
    fn straight_stems_and_anti_artifact_pairing_on_kanji_shapes() -> Result<(), FontBuildError> {
        let metrics = FontMetrics::cff_default();
        // Standard overlapping '口': 4 separate CCW stroke contours.
        let mut std_kuchi = BezPath::new();
        for (x0, y0, x1, y1) in [
            (35.0, 35.0, 47.0, 165.0),
            (35.0, 35.0, 165.0, 41.2),
            (153.0, 35.0, 165.0, 165.0),
            (35.0, 159.0, 165.0, 165.2),
        ] {
            std_kuchi.move_to((x0, y0));
            std_kuchi.line_to((x1, y0));
            std_kuchi.line_to((x1, y1));
            std_kuchi.line_to((x0, y1));
            std_kuchi.close_path();
        }
        let contours_std = decode_quant_contours_for_test(&std_kuchi, &metrics);
        let hints_std = compute_glyph_cff_hints(&contours_std, metrics.units_per_em);
        assert_eq!(hints_std.h_stems.len(), 2);
        assert_eq!(hints_std.v_stems.len(), 2);
        for v in &hints_std.v_stems {
            assert_eq!(
                v.width, 60,
                "expected 60-unit V-stem without cross-contour artifact: {v:?}"
            );
        }

        // Clean merged '口': 1 CCW outer + 1 CW hole.
        let mut clean_kuchi = BezPath::new();
        clean_kuchi.move_to((35.0, 35.0));
        clean_kuchi.line_to((165.0, 35.0));
        clean_kuchi.line_to((165.0, 165.2));
        clean_kuchi.line_to((35.0, 165.2));
        clean_kuchi.close_path();
        clean_kuchi.move_to((47.0, 41.2));
        clean_kuchi.line_to((47.0, 159.0));
        clean_kuchi.line_to((153.0, 159.0));
        clean_kuchi.line_to((153.0, 41.2));
        clean_kuchi.close_path();
        let contours_clean = decode_quant_contours_for_test(&clean_kuchi, &metrics);
        let hints_clean = compute_glyph_cff_hints(&contours_clean, metrics.units_per_em);
        assert_eq!(hints_clean.h_stems.len(), 2);
        assert_eq!(hints_clean.v_stems.len(), 2);
        assert_eq!(hints_clean.v_stems[0].width, 60);
        assert_eq!(hints_clean.v_stems[1].width, 60);

        // '三': 3 H-stems trigger cntrmask.
        let mut san = BezPath::new();
        for (x0, y0, x1, y1) in [
            (35.0, 40.0, 165.0, 46.0),
            (45.0, 97.0, 155.0, 103.0),
            (20.0, 154.0, 180.0, 160.0),
        ] {
            san.move_to((x0, y0));
            san.line_to((x1, y0));
            san.line_to((x1, y1));
            san.line_to((x0, y1));
            san.close_path();
        }
        let contours_san = decode_quant_contours_for_test(&san, &metrics);
        let hints_san = compute_glyph_cff_hints(&contours_san, metrics.units_per_em);
        assert_eq!(hints_san.h_stems.len(), 3);
        assert!(!hints_san.has_overlap);
        assert!(!hints_san.cntrmasks.is_empty());
        assert!(hints_san.uses_masks);
        Ok(())
    }

    #[test]
    fn curved_extrema_and_vertical_ghost_hints() {
        let metrics = FontMetrics::cff_default();
        // Concentric ring approximated with 4 cubics outer + 4 cubics inner (KAGE y-down).
        let add_circle = |p: &mut BezPath, cx: f64, cy: f64, r: f64, ccw: bool| {
            let k = 0.5522847498 * r;
            if !ccw {
                p.move_to((cx + r, cy));
                p.curve_to((cx + r, cy + k), (cx + k, cy + r), (cx, cy + r));
                p.curve_to((cx - k, cy + r), (cx - r, cy + k), (cx - r, cy));
                p.curve_to((cx - r, cy - k), (cx - k, cy - r), (cx, cy - r));
                p.curve_to((cx + k, cy - r), (cx + r, cy - k), (cx + r, cy));
            } else {
                p.move_to((cx + r, cy));
                p.curve_to((cx + r, cy - k), (cx + k, cy - r), (cx, cy - r));
                p.curve_to((cx - k, cy - r), (cx - r, cy - k), (cx - r, cy));
                p.curve_to((cx - r, cy + k), (cx - k, cy + r), (cx, cy + r));
                p.curve_to((cx + k, cy + r), (cx + r, cy + k), (cx + r, cy));
            }
            p.close_path();
        };
        let mut ring = BezPath::new();
        add_circle(&mut ring, 100.0, 100.0, 60.0, false);
        add_circle(&mut ring, 100.0, 100.0, 48.0, true);
        let contours_ring = decode_quant_contours_for_test(&ring, &metrics);
        let hints_ring = compute_glyph_cff_hints(&contours_ring, metrics.units_per_em);
        assert_eq!(hints_ring.h_stems.len(), 2);
        assert_eq!(hints_ring.v_stems.len(), 2);
        assert_eq!(hints_ring.h_stems[0].width, 60);
        assert_eq!(hints_ring.v_stems[0].width, 60);

        // Vertical-only stroke gets bottom (-21) and top (-20) ghost hints, excluded from h_stem_widths.
        let mut vert = BezPath::new();
        vert.move_to((94.0, 20.0));
        vert.line_to((106.0, 20.0));
        vert.line_to((106.0, 180.0));
        vert.line_to((94.0, 180.0));
        vert.close_path();
        let contours_vert = decode_quant_contours_for_test(&vert, &metrics);
        let hints_vert = compute_glyph_cff_hints(&contours_vert, metrics.units_per_em);
        assert_eq!(hints_vert.v_stems.len(), 1);
        assert_eq!(hints_vert.h_stems.len(), 2);
        assert_eq!(hints_vert.h_stems[0].width, -21);
        assert_eq!(hints_vert.h_stems[1].width, -20);
        assert!(hints_vert.h_stem_widths.is_empty());
        assert_eq!(hints_vert.v_stem_widths, vec![60]);
    }

    #[test]
    fn compound_overlapping_hstems_emit_distinct_hintmasks() {
        let metrics = FontMetrics::cff_default();
        // '明'-like layout: left '日' bars (y=40..150) slightly offset from right '月' bars (y=42..152) -> overlapping H-stems!
        let mut akira = BezPath::new();
        let add_bar = |p: &mut BezPath, x0: f64, y0: f64, x1: f64, y1: f64| {
            p.move_to((x0, y0));
            p.line_to((x1, y0));
            p.line_to((x1, y1));
            p.line_to((x0, y1));
            p.close_path();
        };
        // Left '日' (contours 0,1,2)
        add_bar(&mut akira, 20.0, 40.0, 85.0, 46.0);
        add_bar(&mut akira, 20.0, 95.0, 85.0, 101.0);
        add_bar(&mut akira, 20.0, 145.0, 85.0, 151.0);
        // Right '月' (contours 3,4,5) shifted by 1.5 KAGE units (7.5 EM units) -> overlaps '日' stems!
        add_bar(&mut akira, 110.0, 41.5, 180.0, 47.5);
        add_bar(&mut akira, 110.0, 96.5, 180.0, 102.5);
        add_bar(&mut akira, 110.0, 146.5, 180.0, 152.5);

        let contours = decode_quant_contours_for_test(&akira, &metrics);
        let hints = compute_glyph_cff_hints(&contours, metrics.units_per_em);
        assert!(hints.has_overlap);
        assert!(hints.uses_masks);
        assert!(!hints.cntrmasks.is_empty());
        assert_eq!(hints.contour_masks.len(), 6);
        assert_ne!(
            hints.contour_masks[0], hints.contour_masks[3],
            "left '日' and right '月' must select non-overlapping hintmasks"
        );
    }

    #[test]
    fn stem_cap_and_private_dict_calibration() {
        let metrics = FontMetrics::cff_default();
        // >30 horizontal & vertical bars -> capped cleanly at <=23 H & <=23 V.
        let mut dense = BezPath::new();
        for i in 0..32 {
            let y = 10.0 + (i as f64) * 5.0;
            dense.move_to((10.0, y));
            dense.line_to((190.0, y));
            dense.line_to((190.0, y + 3.0));
            dense.line_to((10.0, y + 3.0));
            dense.close_path();
        }
        let contours = decode_quant_contours_for_test(&dense, &metrics);
        let hints = compute_glyph_cff_hints(&contours, metrics.units_per_em);
        assert!(hints.h_stems.len() <= MAX_H_STEMS);
        assert!(hints.v_stems.len() <= MAX_V_STEMS);

        // Private DICT calibration
        let mut bar = BezPath::new();
        bar.move_to((20.0, 94.0));
        bar.line_to((180.0, 94.0));
        bar.line_to((180.0, 100.0));
        bar.line_to((20.0, 100.0));
        bar.close_path();
        let g =
            bezpath_to_cff_glyph_with_hinting("one", &bar, &metrics, Some(1000), CffHinting::Auto)
                .unwrap();
        assert_eq!(g.h_stem_widths, vec![30]);
        let ph = CffPrivateHintParams::from_glyphs(&[g], &metrics, false);
        assert_eq!(ph.language_group, 1);
        assert_eq!(ph.blue_values, vec![-250, -250, 1100, 1100]);
        assert_eq!(ph.std_hw, 30);
        assert!(ph.stem_snap_h.contains(&ph.std_hw));
        assert!(ph.stem_snap_h.windows(2).all(|w| w[0] < w[1]));
        assert!(ph.stem_snap_v.contains(&ph.std_vw));
        assert!(ph.stem_snap_v.windows(2).all(|w| w[0] < w[1]));
    }

    #[test]
    fn centerline_overlapping_kage_strokes_and_clean_hole_bridges() {
        let metrics = FontMetrics::cff_default();
        let add_rect = |p: &mut BezPath, x0: f64, y0: f64, x1: f64, y1: f64, cw: bool| {
            if !cw {
                p.move_to((x0, y0));
                p.line_to((x1, y0));
                p.line_to((x1, y1));
                p.line_to((x0, y1));
            } else {
                p.move_to((x0, y0));
                p.line_to((x0, y1));
                p.line_to((x1, y1));
                p.line_to((x1, y0));
            }
            p.close_path();
        };

        // 1. Centerline-overlapping Std '口': horizontal bars x=41..159 terminate midway inside
        //    vertical bars x=35..47 and x=153..165. Must preserve full 60-unit V-stems (no 30u split).
        let mut std_kuchi = BezPath::new();
        add_rect(&mut std_kuchi, 35.0, 35.0, 47.0, 165.0, false);
        add_rect(&mut std_kuchi, 41.0, 35.0, 159.0, 41.2, false);
        add_rect(&mut std_kuchi, 153.0, 35.0, 165.0, 165.0, false);
        add_rect(&mut std_kuchi, 41.0, 159.0, 159.0, 165.2, false);
        let contours_kuchi = decode_quant_contours_for_test(&std_kuchi, &metrics);
        let hints_kuchi = compute_glyph_cff_hints(&contours_kuchi, metrics.units_per_em);
        assert_eq!(hints_kuchi.h_stems.len(), 2);
        assert_eq!(hints_kuchi.v_stems.len(), 2);
        assert!(
            hints_kuchi.h_stems.iter().all(|s| s.width == 31),
            "unexpected Std 口 H-stems: {:?}",
            hints_kuchi.h_stems
        );
        assert!(
            hints_kuchi.v_stems.iter().all(|s| s.width == 60),
            "unexpected Std 口 V-stems: {:?}",
            hints_kuchi.v_stems
        );

        // 2. Centerline-overlapping Std '王': vertical stem x=94..106 terminates at y=38 and y=162
        //    midway inside top (35..41.2) and bottom (159..165.2) horizontal bars.
        let mut std_oh = BezPath::new();
        add_rect(&mut std_oh, 25.0, 35.0, 175.0, 41.2, false);
        add_rect(&mut std_oh, 35.0, 97.0, 165.0, 103.0, false);
        add_rect(&mut std_oh, 94.0, 38.0, 106.0, 162.0, false);
        add_rect(&mut std_oh, 15.0, 159.0, 185.0, 165.2, false);
        let contours_oh = decode_quant_contours_for_test(&std_oh, &metrics);
        let hints_oh = compute_glyph_cff_hints(&contours_oh, metrics.units_per_em);
        assert_eq!(hints_oh.h_stems.len(), 3);
        assert_eq!(hints_oh.v_stems.len(), 1);
        assert!(
            hints_oh
                .h_stems
                .iter()
                .all(|s| (30..=31).contains(&s.width)),
            "unexpected Std 王 H-stems: {:?}",
            hints_oh.h_stems
        );
        assert_eq!(hints_oh.v_stems[0].width, 60);

        // 3. Clean merged '日': 1 CCW outer + 2 CW holes. Middle bar requires hole-to-hole Pass 2.
        let mut clean_nichi = BezPath::new();
        add_rect(&mut clean_nichi, 35.0, 30.0, 165.0, 170.0, false);
        add_rect(&mut clean_nichi, 47.0, 36.2, 153.0, 97.0, true);
        add_rect(&mut clean_nichi, 47.0, 103.0, 153.0, 163.8, true);
        let contours_nichi = decode_quant_contours_for_test(&clean_nichi, &metrics);
        let hints_nichi = compute_glyph_cff_hints(&contours_nichi, metrics.units_per_em);
        assert_eq!(hints_nichi.h_stems.len(), 3);
        assert_eq!(hints_nichi.v_stems.len(), 2);
        assert!(
            hints_nichi
                .h_stems
                .iter()
                .all(|s| (30..=31).contains(&s.width)),
            "unexpected Clean 日 H-stems: {:?}",
            hints_nichi.h_stems
        );
        assert!(
            hints_nichi.v_stems.iter().all(|s| s.width == 60),
            "unexpected Clean 日 V-stems: {:?}",
            hints_nichi.v_stems
        );
    }
}
