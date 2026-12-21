//! Deterministic, WASM-safe KAGE grammar and ornament naturalness analyzer.
//!
//! Detects typographic defects that pixel-overlap metrics (IoU/Dice/Chamfer) miss:
//! spurious interior/split-bar uroko, reversed strokes, illegal horizontal ornaments,
//! hairpin/looping curves, micro-patch filler strokes, buried duplicate patch strokes,
//! tiny stubs, tilted stems, and unconnected vertical tops.

use serde::{Deserialize, Serialize};

use crate::doc::{KageEntry, KageGlyph, expand_doc_glyph};
use crate::{ExpandedStroke, GlyphStore, Point2};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum DefectSeverity {
    P0,
    P1,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum DefectKind {
    // P0 (blocks HighConfidence / GoodFit)
    InteriorUroko,
    SplitBarUroko,
    ReversedStroke,
    IllegalHorizOrnament,
    HairpinOrLoop,
    MicroPatch,
    BuriedPatchStroke,
    // P1 (craftsmanship / naturalness score penalty)
    TinyLineStub,
    TiltedStem,
    UnconnectedVertTop,
    UnnecessaryFlatten,
}

impl DefectKind {
    pub const fn severity(self) -> DefectSeverity {
        match self {
            Self::InteriorUroko
            | Self::SplitBarUroko
            | Self::ReversedStroke
            | Self::IllegalHorizOrnament
            | Self::HairpinOrLoop
            | Self::MicroPatch
            | Self::BuriedPatchStroke => DefectSeverity::P0,
            Self::TinyLineStub
            | Self::TiltedStem
            | Self::UnconnectedVertTop
            | Self::UnnecessaryFlatten => DefectSeverity::P1,
        }
    }

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::InteriorUroko => "interior_uroko",
            Self::SplitBarUroko => "split_bar_uroko",
            Self::ReversedStroke => "reversed_stroke",
            Self::IllegalHorizOrnament => "illegal_horiz_orn",
            Self::HairpinOrLoop => "hairpin_or_loop",
            Self::MicroPatch => "micro_patch",
            Self::BuriedPatchStroke => "buried_patch",
            Self::TinyLineStub => "tiny_line_stub",
            Self::TiltedStem => "tilted_stem",
            Self::UnconnectedVertTop => "unconnected_vert_top",
            Self::UnnecessaryFlatten => "unnecessary_flatten",
        }
    }

    pub const fn label_ja(self) -> &'static str {
        match self {
            Self::InteriorUroko => "枠内鱗",
            Self::SplitBarUroko => "分断鱗",
            Self::ReversedStroke => "逆向き画",
            Self::IllegalHorizOrnament => "横不正端飾",
            Self::HairpinOrLoop => "ヘアピン/ループ",
            Self::MicroPatch => "極短パッチ",
            Self::BuriedPatchStroke => "埋没パッチ",
            Self::TinyLineStub => "極短スタブ",
            Self::TiltedStem => "傾き幹",
            Self::UnconnectedVertTop => "縦上端浮き",
            Self::UnnecessaryFlatten => "部品全展開",
        }
    }

    pub const fn badge_char(self) -> &'static str {
        match self {
            Self::InteriorUroko | Self::SplitBarUroko => "鱗",
            Self::ReversedStroke => "逆",
            Self::IllegalHorizOrnament => "端",
            Self::HairpinOrLoop => "折",
            Self::MicroPatch | Self::BuriedPatchStroke => "重",
            Self::TinyLineStub => "短",
            Self::TiltedStem => "傾",
            Self::UnconnectedVertTop => "浮",
            Self::UnnecessaryFlatten => "展",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct StrokeDefect {
    pub stroke_index: usize,
    pub kind: DefectKind,
    pub severity: DefectSeverity,
    pub anchor: [f64; 2],
    pub detail: String,
}

fn default_naturalness_score() -> f32 {
    1.0
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct NaturalnessSummary {
    #[serde(default)]
    pub p0_count: usize,
    #[serde(default)]
    pub p1_count: usize,
    #[serde(default)]
    pub interior_uroko: usize,
    #[serde(default)]
    pub split_bar_uroko: usize,
    #[serde(default)]
    pub reversed_strokes: usize,
    #[serde(default)]
    pub illegal_horiz_ornaments: usize,
    #[serde(default)]
    pub hairpin_or_loops: usize,
    #[serde(default)]
    pub micro_patches: usize,
    #[serde(default)]
    pub buried_patches: usize,
    #[serde(default)]
    pub tiny_line_stubs: usize,
    #[serde(default)]
    pub tilted_stems: usize,
    #[serde(default)]
    pub unconnected_vert_tops: usize,
    #[serde(default)]
    pub unnecessary_flatten: bool,
    #[serde(default = "default_naturalness_score")]
    pub naturalness_score: f32,
}

impl Default for NaturalnessSummary {
    fn default() -> Self {
        Self {
            p0_count: 0,
            p1_count: 0,
            interior_uroko: 0,
            split_bar_uroko: 0,
            reversed_strokes: 0,
            illegal_horiz_ornaments: 0,
            hairpin_or_loops: 0,
            micro_patches: 0,
            buried_patches: 0,
            tiny_line_stubs: 0,
            tilted_stems: 0,
            unconnected_vert_tops: 0,
            unnecessary_flatten: false,
            naturalness_score: 1.0,
        }
    }
}

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct NaturalnessReport {
    pub summary: NaturalnessSummary,
    pub defects: Vec<StrokeDefect>,
}

#[derive(Clone, Copy)]
enum StrokeGeom {
    Straight {
        head: u16,
        tail: u16,
        pts: [Point2; 2],
    },
    Quad {
        head: u16,
        head_raw: i32,
        tail: u16,
        pts: [Point2; 3],
    },
    Bend {
        pts: [Point2; 3],
    },
    Otsu {
        pts: [Point2; 3],
    },
    Cubic {
        head: u16,
        head_raw: i32,
        tail: u16,
        pts: [Point2; 4],
    },
    VertSweep {
        pts: [Point2; 4],
    },
}

impl StrokeGeom {
    fn try_from_expanded(s: &ExpandedStroke) -> Option<Self> {
        match *s {
            ExpandedStroke::Straight {
                head, tail, p1, p2, ..
            } => Some(Self::Straight {
                head: head.base,
                tail: tail.base,
                pts: [p1, p2],
            }),
            ExpandedStroke::QuadCurve {
                head,
                tail,
                p1,
                p2,
                p3,
                ..
            } => Some(Self::Quad {
                head: head.base,
                head_raw: head.raw,
                tail: tail.base,
                pts: [p1, p2, p3],
            }),
            ExpandedStroke::Bend { p1, p2, p3, .. } => Some(Self::Bend { pts: [p1, p2, p3] }),
            ExpandedStroke::OtsuCurve { p1, p2, p3, .. } => Some(Self::Otsu { pts: [p1, p2, p3] }),
            ExpandedStroke::CubicCurve {
                head,
                tail,
                p1,
                p2,
                p3,
                p4,
                ..
            } => Some(Self::Cubic {
                head: head.base,
                head_raw: head.raw,
                tail: tail.base,
                pts: [p1, p2, p3, p4],
            }),
            ExpandedStroke::VertSweep {
                p1, p2, p3, p4, ..
            } => Some(Self::VertSweep {
                pts: [p1, p2, p3, p4],
            }),
            ExpandedStroke::FillShape { .. } => None,
        }
    }

    fn points(&self) -> &[Point2] {
        match self {
            Self::Straight { pts, .. } => pts,
            Self::Quad { pts, .. } | Self::Bend { pts, .. } | Self::Otsu { pts, .. } => pts,
            Self::Cubic { pts, .. } | Self::VertSweep { pts, .. } => pts,
        }
    }

    fn sample_at(&self, t: f64) -> Point2 {
        let omt = 1.0 - t;
        match *self {
            Self::Straight { pts: [p0, p1], .. } => {
                Point2::new(p0.x * omt + p1.x * t, p0.y * omt + p1.y * t)
            }
            Self::Quad {
                pts: [p0, p1, p2], ..
            }
            | Self::Otsu { pts: [p0, p1, p2] } => Point2::new(
                omt * omt * p0.x + 2.0 * omt * t * p1.x + t * t * p2.x,
                omt * omt * p0.y + 2.0 * omt * t * p1.y + t * t * p2.y,
            ),
            Self::Cubic {
                pts: [p0, p1, p2, p3],
                ..
            }
            | Self::VertSweep {
                pts: [p0, p1, p2, p3],
            } => {
                let b0 = omt * omt * omt;
                let b1 = 3.0 * omt * omt * t;
                let b2 = 3.0 * omt * t * t;
                let b3 = t * t * t;
                Point2::new(
                    b0 * p0.x + b1 * p1.x + b2 * p2.x + b3 * p3.x,
                    b0 * p0.y + b1 * p1.y + b2 * p2.y + b3 * p3.y,
                )
            }
            Self::Bend { pts: [p0, p1, p2] } => {
                let l1 = dist(p0, p1);
                let l2 = dist(p1, p2);
                let total = l1 + l2;
                if total <= 1e-6 {
                    return p0;
                }
                let s = t * total;
                if s <= l1 {
                    let u = if l1 > 1e-6 { s / l1 } else { 0.0 };
                    Point2::new(p0.x + (p1.x - p0.x) * u, p0.y + (p1.y - p0.y) * u)
                } else {
                    let u = if l2 > 1e-6 { (s - l1) / l2 } else { 1.0 };
                    Point2::new(p1.x + (p2.x - p1.x) * u, p1.y + (p2.y - p1.y) * u)
                }
            }
        }
    }

    fn tangent_at(&self, t: f64) -> Option<(f64, f64)> {
        let (dx, dy) = match *self {
            Self::Straight { pts: [p0, p1], .. } => (p1.x - p0.x, p1.y - p0.y),
            _ => {
                let a = self.sample_at((t - 0.02).max(0.0));
                let b = self.sample_at((t + 0.02).min(1.0));
                (b.x - a.x, b.y - a.y)
            }
        };
        let len = dx.hypot(dy);
        if len <= 1e-6 {
            None
        } else {
            Some((dx / len, dy / len))
        }
    }
}

#[inline]
fn dist(a: Point2, b: Point2) -> f64 {
    (b.x - a.x).hypot(b.y - a.y)
}

#[inline]
fn polyline_len(pts: &[Point2]) -> f64 {
    pts.windows(2).map(|w| dist(w[0], w[1])).sum()
}

#[inline]
fn pt_seg_dist_t(p: Point2, a: Point2, b: Point2) -> (f64, f64) {
    let abx = b.x - a.x;
    let aby = b.y - a.y;
    let l2 = abx * abx + aby * aby;
    if l2 <= 1e-6 {
        return (dist(p, a), 0.0);
    }
    let t = ((p.x - a.x) * abx + (p.y - a.y) * aby) / l2;
    let tc = t.clamp(0.0, 1.0);
    let proj = Point2::new(a.x + tc * abx, a.y + tc * aby);
    (dist(p, proj), t)
}

#[inline]
fn pt_stroke_dist(p: Point2, pts: &[Point2]) -> f64 {
    pts.windows(2)
        .map(|w| pt_seg_dist_t(p, w[0], w[1]).0)
        .fold(f64::INFINITY, f64::min)
}

#[inline]
fn pt_stroke_min_dist_with_dir(p: Point2, pts: &[Point2]) -> (f64, Option<(f64, f64)>) {
    let mut best_d = f64::INFINITY;
    let mut best_dir = None;
    for w in pts.windows(2) {
        let d = pt_seg_dist_t(p, w[0], w[1]).0;
        if d < best_d {
            best_d = d;
            let dx = w[1].x - w[0].x;
            let dy = w[1].y - w[0].y;
            let len = dx.hypot(dy);
            best_dir = if len <= 1e-6 {
                None
            } else {
                Some((dx / len, dy / len))
            };
        }
    }
    (best_d, best_dir)
}

fn is_calligraphic_kana_strokes(strokes: &[ExpandedStroke]) -> bool {
    use crate::{HeadShape, TailShape};
    let mut core_count = 0usize;
    let mut n_bend = 0usize;
    let mut n_conn_bend = 0usize;
    let mut n_otsu_vsweep = 0usize;
    let mut n_brush = 0usize;
    let mut n_cvc = 0usize;
    let mut n_dot_stop = 0usize;
    let mut n_sob = 0usize;
    let mut min_len = f64::INFINITY;

    for s in strokes {
        let head = s.head();
        if head.raw >= 1000 {
            continue;
        }
        core_count += 1;
        min_len = min_len.min(polyline_len(&s.all_points()));

        let hs = head.head_shape();
        let ts = s.tail().tail_shape();
        match s {
            ExpandedStroke::Bend { .. } => {
                n_bend += 1;
                if matches!(hs, HeadShape::ConnectVert | HeadShape::ThinConnect) {
                    n_conn_bend += 1;
                }
            }
            ExpandedStroke::OtsuCurve { .. } | ExpandedStroke::VertSweep { .. } => {
                n_otsu_vsweep += 1;
            }
            ExpandedStroke::QuadCurve { .. } | ExpandedStroke::CubicCurve { .. } => {
                if matches!(hs, HeadShape::ThinStart | HeadShape::ConnectVert)
                    && matches!(ts, TailShape::SweepSharp | TailShape::DotStop)
                {
                    n_brush += 1;
                }
                if hs == HeadShape::ConnectVert {
                    n_cvc += 1;
                }
                if ts == TailShape::DotStop {
                    n_dot_stop += 1;
                }
            }
            ExpandedStroke::Straight { .. } => {
                if matches!(
                    hs,
                    HeadShape::Open
                        | HeadShape::ConnectHoriz
                        | HeadShape::CornerTopLeft
                        | HeadShape::CornerTopRight
                ) && matches!(
                    ts,
                    TailShape::Open
                        | TailShape::ConnectHoriz
                        | TailShape::ConnectVert
                        | TailShape::CornerBottomLeft
                        | TailShape::CornerBottomRight
                        | TailShape::CornerBottomRightAlt
                ) {
                    n_sob += 1;
                }
            }
            ExpandedStroke::FillShape { .. } => {
                core_count = core_count.saturating_sub(1);
            }
        }
    }

    if core_count == 0 {
        return false;
    }

    let sob_ok = n_sob == 0 || (n_sob == 1 && n_brush >= 5);
    let all_brush_hentaigana =
        core_count >= 5 && n_brush == core_count && n_sob == 0 && n_bend == 0 && n_otsu_vsweep == 0;
    let brush_ok = ((n_brush * 2 >= core_count)
        && (n_cvc >= 1 || (core_count == 3 && n_brush == 3 && min_len >= 65.0)))
        || all_brush_hentaigana;
    let bend_ok = n_otsu_vsweep == 0
        && (n_bend == 0
            || (n_bend == 1 && n_conn_bend == 1 && n_sob == 0 && n_dot_stop >= 2 && n_brush >= 4));

    bend_ok && n_dot_stop >= 1 && sob_ok && brush_ok
}

/// Analyze flattened primitive strokes for grammar and naturalness defect landmarks.
pub fn analyze_expanded_strokes(
    strokes: &[ExpandedStroke],
    raw_component_count: usize,
    has_fractional_coords: bool,
) -> NaturalnessReport {
    let is_kana = is_calligraphic_kana_strokes(strokes);
    let geoms: Vec<StrokeGeom> = strokes
        .iter()
        .filter_map(StrokeGeom::try_from_expanded)
        .collect();
    let n = geoms.len();
    let mut summary = NaturalnessSummary::default();
    let mut defects = Vec::new();

    let push_defect = |summary: &mut NaturalnessSummary,
                       defects: &mut Vec<StrokeDefect>,
                       stroke_index: usize,
                       kind: DefectKind,
                       anchor: [f64; 2],
                       detail: String| {
        let severity = kind.severity();
        match severity {
            DefectSeverity::P0 => summary.p0_count += 1,
            DefectSeverity::P1 => summary.p1_count += 1,
        }
        match kind {
            DefectKind::InteriorUroko => summary.interior_uroko += 1,
            DefectKind::SplitBarUroko => summary.split_bar_uroko += 1,
            DefectKind::ReversedStroke => summary.reversed_strokes += 1,
            DefectKind::IllegalHorizOrnament => summary.illegal_horiz_ornaments += 1,
            DefectKind::HairpinOrLoop => summary.hairpin_or_loops += 1,
            DefectKind::MicroPatch => summary.micro_patches += 1,
            DefectKind::BuriedPatchStroke => summary.buried_patches += 1,
            DefectKind::TinyLineStub => summary.tiny_line_stubs += 1,
            DefectKind::TiltedStem => summary.tilted_stems += 1,
            DefectKind::UnconnectedVertTop => summary.unconnected_vert_tops += 1,
            DefectKind::UnnecessaryFlatten => {}
        }
        defects.push(StrokeDefect {
            stroke_index,
            kind,
            severity,
            anchor,
            detail,
        });
    };

    for (i, &g) in geoms.iter().enumerate() {
        let pts = g.points();
        if pts.len() < 2 {
            continue;
        }
        let p_first = pts[0];
        let p_last = pts[pts.len() - 1];
        let dx = p_last.x - p_first.x;
        let dy = p_last.y - p_first.y;
        let chord = dx.hypot(dy);
        let plen = polyline_len(pts);

        match g {
            StrokeGeom::Straight { head, tail, .. } => {
                let is_h = dx.abs() >= 10.0 && dy.abs() <= 6.0;
                let is_v = dy.abs() >= 10.0 && dx.abs() <= 6.0;

                // P0-1: Strict interior uroko
                if tail == 0 && dx >= 10.0 && dy.abs() <= 6.0 {
                    let mut hit_wall = false;
                    for (j, &og) in geoms.iter().enumerate() {
                        if i == j {
                            continue;
                        }
                        let opts = og.points();
                        for seg in opts.windows(2) {
                            let (a, b) = (seg[0], seg[1]);
                            if (b.y - a.y).abs() < 16.0 || (b.x - a.x).abs() > 10.0 {
                                continue;
                            }
                            let (ymin, ymax) = (a.y.min(b.y), a.y.max(b.y));
                            if !(ymin + 3.0 <= p_last.y && p_last.y <= ymax - 3.0) {
                                continue;
                            }
                            let t = (p_last.y - a.y) / (b.y - a.y);
                            let wx = a.x + t * (b.x - a.x);
                            let gap = wx - p_last.x;
                            if (-3.5..=8.5).contains(&gap) {
                                if gap.abs() <= 3.5 {
                                    hit_wall = true;
                                    break;
                                }
                                // Enclosed box bar (e.g. GJ008108 #6 inside 自):
                                // left endpoint touches a left vertical wall and right endpoint
                                // stops just short of the right vertical wall.
                                'left_search: for (m, &mg) in geoms.iter().enumerate() {
                                    if m == i || m == j {
                                        continue;
                                    }
                                    for mseg in mg.points().windows(2) {
                                        let (ma, mb) = (mseg[0], mseg[1]);
                                        if (mb.y - ma.y).abs() < 14.0 || (mb.x - ma.x).abs() > 10.0
                                        {
                                            continue;
                                        }
                                        let (mymin, mymax) = (ma.y.min(mb.y), ma.y.max(mb.y));
                                        if mymin - 4.0 <= p_first.y && p_first.y <= mymax + 4.0 {
                                            let mt = ((p_first.y - ma.y) / (mb.y - ma.y))
                                                .clamp(0.0, 1.0);
                                            let mwx = ma.x + mt * (mb.x - ma.x);
                                            if (mwx - p_first.x).abs() <= 6.0 {
                                                hit_wall = true;
                                                break 'left_search;
                                            }
                                        }
                                    }
                                }
                                if hit_wall {
                                    break;
                                }
                            }
                        }
                        if hit_wall {
                            break;
                        }
                    }
                    if hit_wall {
                        push_defect(
                            &mut summary,
                            &mut defects,
                            i,
                            DefectKind::InteriorUroko,
                            [p_last.x, p_last.y],
                            format!(
                                "#{i}: 横画終端 ({:.1},{:.1}) が縦画手前/内接で a2=0（不要鱗）",
                                p_last.x, p_last.y
                            ),
                        );
                    }

                    // P0-2: Split collinear bar uroko (overlapping/touching or explicit head=2 continuation)
                    let mut hit_split = false;
                    for (j, &og) in geoms.iter().enumerate() {
                        if i == j {
                            continue;
                        }
                        if let StrokeGeom::Straight {
                            head: ohead,
                            pts: [op0, op1],
                            ..
                        } = og
                        {
                            let odx = op1.x - op0.x;
                            let ody = op1.y - op0.y;
                            if odx >= 10.0 && ody.abs() <= 6.0 && (op0.y - p_last.y).abs() <= 2.0 {
                                let x_gap = op0.x - p_last.x;
                                let overlaps = (-6.0..=-0.5).contains(&x_gap);
                                let connected_continuation =
                                    (-6.0..=8.0).contains(&x_gap) && ohead == 2;
                                if overlaps || connected_continuation {
                                    hit_split = true;
                                    break;
                                }
                            }
                        }
                    }
                    if hit_split {
                        push_defect(
                            &mut summary,
                            &mut defects,
                            i,
                            DefectKind::SplitBarUroko,
                            [p_last.x, p_last.y],
                            format!(
                                "#{i}: 分断された横画の中間端 ({:.1},{:.1}) に a2=0（不要鱗）",
                                p_last.x, p_last.y
                            ),
                        );
                    }
                }

                // P0-3: Reversed stroke (right-to-left horizontal/shallow or bottom-to-top vertical)
                if (dx < -8.0 && dy.abs() < dx.abs() * 0.7) || (dx.abs() <= 6.0 && dy < -8.0) {
                    push_defect(
                        &mut summary,
                        &mut defects,
                        i,
                        DefectKind::ReversedStroke,
                        [(p_first.x + p_last.x) * 0.5, (p_first.y + p_last.y) * 0.5],
                        format!("#{i}: 逆向き直線 (dx={dx:.1}, dy={dy:.1})"),
                    );
                }

                // P0-4: Illegal horizontal ornament
                if is_h && (!(head == 0 || head == 2) || !(tail == 0 || tail == 2)) {
                    let anchor = if !(head == 0 || head == 2) {
                        [p_first.x, p_first.y]
                    } else {
                        [p_last.x, p_last.y]
                    };
                    push_defect(
                        &mut summary,
                        &mut defects,
                        i,
                        DefectKind::IllegalHorizOrnament,
                        anchor,
                        format!("#{i}: 横画に文法外の端飾コード ({head}:{tail})"),
                    );
                }

                // P1-1: Tiny line stub (excluding standard dot stops)
                if chord < 15.0 && !(head == 0 && tail == 8) && !(head == 7 && tail == 8) {
                    push_defect(
                        &mut summary,
                        &mut defects,
                        i,
                        DefectKind::TinyLineStub,
                        [(p_first.x + p_last.x) * 0.5, (p_first.y + p_last.y) * 0.5],
                        format!("#{i}: 極短直線スタブ (len={chord:.1})"),
                    );
                }

                // P1-2: Slightly tilted near-axis stem
                if chord >= 25.0 {
                    let ang = dy.abs().atan2(dx.abs()).to_degrees();
                    if (2.5..=11.0).contains(&ang) || (79.0..=87.5).contains(&ang) {
                        push_defect(
                            &mut summary,
                            &mut defects,
                            i,
                            DefectKind::TiltedStem,
                            [(p_first.x + p_last.x) * 0.5, (p_first.y + p_last.y) * 0.5],
                            format!("#{i}: 軸からわずかに傾いた直線 ({ang:.1}°)"),
                        );
                    }
                }

                // P1-3: Unconnected vertical top touching a horizontal bar's interior
                if is_v && dy >= 12.0 && head == 0 {
                    for (j, &og) in geoms.iter().enumerate() {
                        if i == j {
                            continue;
                        }
                        if let StrokeGeom::Straight {
                            pts: [op0, op1], ..
                        } = og
                            && (op1.y - op0.y).abs() <= 6.0
                            && (op1.x - op0.x).abs() >= 12.0
                        {
                            let (d, t) = pt_seg_dist_t(p_first, op0, op1);
                            if d <= 6.0 && (0.08..=0.92).contains(&t) {
                                push_defect(
                                    &mut summary,
                                    &mut defects,
                                    i,
                                    DefectKind::UnconnectedVertTop,
                                    [p_first.x, p_first.y],
                                    format!(
                                        "#{i}: 横画内接の縦画上端 ({:.1},{:.1}) が a1=0",
                                        p_first.x, p_first.y
                                    ),
                                );
                                break;
                            }
                        }
                    }
                }
            }
            StrokeGeom::Quad { tail, pts: [_, c, _], .. } => {
                // P0-5: Hairpin / loop
                let hairpin_ratio = if is_kana { 0.12 } else { 0.35 };
                if plen >= 8.0 && chord / plen < hairpin_ratio {
                    push_defect(
                        &mut summary,
                        &mut defects,
                        i,
                        DefectKind::HairpinOrLoop,
                        [c.x, c.y],
                        format!("#{i}: 自己折返し曲線 (chord/len={:.2})", chord / plen),
                    );
                }
                // P0-6: Micro curve patch
                if plen < 16.0 && tail == 0 {
                    push_defect(
                        &mut summary,
                        &mut defects,
                        i,
                        DefectKind::MicroPatch,
                        [c.x, c.y],
                        format!("#{i}: 極短曲線パッチ (len={plen:.1}, a2=0)"),
                    );
                }
            }
            StrokeGeom::Bend { pts: [p0, p1, p2] } => {
                let mut hairpin = plen >= 8.0 && chord / plen < 0.35;
                if !hairpin {
                    let (v1x, v1y) = (p1.x - p0.x, p1.y - p0.y);
                    let (v2x, v2y) = (p2.x - p1.x, p2.y - p1.y);
                    let l1 = v1x.hypot(v1y);
                    let l2 = v2x.hypot(v2y);
                    if l1 > 1.0 && l2 > 1.0 {
                        let cos_a = (v1x * v2x + v1y * v2y) / (l1 * l2);
                        if cos_a < -0.55 {
                            hairpin = true;
                        }
                    }
                }
                if hairpin {
                    push_defect(
                        &mut summary,
                        &mut defects,
                        i,
                        DefectKind::HairpinOrLoop,
                        [p1.x, p1.y],
                        format!("#{i}: 鋭角ヘアピン折れ (len={plen:.1})"),
                    );
                }
                if plen < 20.0 {
                    push_defect(
                        &mut summary,
                        &mut defects,
                        i,
                        DefectKind::MicroPatch,
                        [p1.x, p1.y],
                        format!("#{i}: 極短折れパッチ (len={plen:.1})"),
                    );
                }
            }
            StrokeGeom::Cubic {
                pts: [p0, c1, c2, p3],
                ..
            } => {
                let margin = if is_kana { 65.0 } else { 35.0 };
                let hairpin_ratio = if is_kana { 0.08 } else { 0.35 };
                let min_x = p0.x.min(p3.x) - margin;
                let max_x = p0.x.max(p3.x) + margin;
                let min_y = p0.y.min(p3.y) - margin;
                let max_y = p0.y.max(p3.y) + margin;
                let wild = [c1, c2]
                    .iter()
                    .any(|c| c.x < min_x || c.x > max_x || c.y < min_y || c.y > max_y);
                if (plen >= 8.0 && chord / plen < hairpin_ratio) || wild {
                    push_defect(
                        &mut summary,
                        &mut defects,
                        i,
                        DefectKind::HairpinOrLoop,
                        [c1.x, c1.y],
                        format!(
                            "#{i}: ループ/暴走三次曲線 (chord/len={:.2}, wild={wild})",
                            if plen > 0.0 { chord / plen } else { 0.0 }
                        ),
                    );
                }
            }
            StrokeGeom::Otsu { .. } | StrokeGeom::VertSweep { .. } => {}
        }

        // P0-7: Buried duplicate patch stroke (all 6 sampled points within 5.0u of other strokes)
        let exempt_kana_chain = if is_kana {
            match g {
                StrokeGeom::Quad {
                    head,
                    head_raw,
                    tail,
                    ..
                }
                | StrokeGeom::Cubic {
                    head,
                    head_raw,
                    tail,
                    ..
                } => {
                    head_raw >= 1000
                        || (matches!(head, 7 | 32)
                            && matches!(tail, 0 | 7 | 8)
                            && geoms.iter().enumerate().any(|(j, og)| {
                                if j == i
                                    || !matches!(og, StrokeGeom::Quad { .. } | StrokeGeom::Cubic { .. })
                                {
                                    return false;
                                }
                                let opts = og.points();
                                pt_stroke_dist(p_first, opts) <= 10.0
                                    || pt_stroke_dist(p_last, opts) <= 10.0
                            }))
                }
                _ => false,
            }
        } else {
            false
        };
        if !exempt_kana_chain && n > 1 && plen < 42.0 {
            const TS: [f64; 6] = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0];
            let mut all_near = true;
            let mut aligned_hits = 0usize;
            for &t in &TS {
                let sp = g.sample_at(t);
                let my_dir = g.tangent_at(t);
                let mut hit_any = false;
                let mut hit_aligned = false;
                for (j, og) in geoms.iter().enumerate() {
                    if j == i {
                        continue;
                    }
                    let (d, other_dir) = pt_stroke_min_dist_with_dir(sp, og.points());
                    if d <= 5.0 {
                        hit_any = true;
                        if plen < 18.0 {
                            hit_aligned = true;
                        } else {
                            match (my_dir, other_dir) {
                                (Some(d1), Some(d2)) => {
                                    if (d1.0 * d2.0 + d1.1 * d2.1).abs() >= 0.35 {
                                        hit_aligned = true;
                                    }
                                }
                                _ => {
                                    hit_aligned = true;
                                }
                            }
                        }
                    }
                }
                if !hit_any {
                    all_near = false;
                    break;
                }
                if hit_aligned {
                    aligned_hits += 1;
                }
            }
            let all_buried = all_near && (plen < 18.0 || aligned_hits >= 3);
            if all_buried {
                let mid = g.sample_at(0.5);
                push_defect(
                    &mut summary,
                    &mut defects,
                    i,
                    DefectKind::BuriedPatchStroke,
                    [mid.x, mid.y],
                    format!("#{i}: 既存画に埋もれた二重パッチ画 (len={plen:.1})"),
                );
            }
        }
    }

    // P1 metadata flag: unnecessary flattening (does not inflate p1_count)
    if raw_component_count == 0 && n >= 8 && has_fractional_coords {
        summary.unnecessary_flatten = true;
    }

    let p0_pen = (0.22 * summary.p0_count as f32).min(0.85);
    let p1_pen = (0.05 * summary.p1_count as f32).min(0.25);
    summary.naturalness_score = (1.0 - p0_pen - p1_pen).clamp(0.0, 1.0);

    NaturalnessReport { summary, defects }
}

/// Convenience helper: expand a `KageGlyph` document against `store` and analyze naturalness.
pub fn analyze_kage_doc<S: GlyphStore + ?Sized>(
    glyph: &KageGlyph,
    store: &S,
) -> NaturalnessReport {
    let expanded = expand_doc_glyph(glyph, store, 12);
    let has_fractional_coords = glyph.entries.iter().any(|entry| match entry {
        KageEntry::Stroke(s) => s
            .points
            .iter()
            .any(|p| (p.x - p.x.round()).abs() > 1e-3 || (p.y - p.y.round()).abs() > 1e-3),
        _ => false,
    });
    analyze_expanded_strokes(&expanded.strokes, glyph.component_count(), has_fractional_coords)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::MemoryGlyphStore;
    use crate::doc::parse_kage_lossy;

    fn analyze_raw(raw: &str) -> NaturalnessReport {
        let store = MemoryGlyphStore::new();
        let (glyph, _) = parse_kage_lossy(raw);
        analyze_kage_doc(&glyph, &store)
    }

    #[test]
    fn clean_box_glyph_has_zero_defects() {
        // 日: proper a2=2 on interior crossbar and vertical connections
        let raw = "1:12:13:50:30:50:170$1:2:2:50:30:150:30$1:22:23:150:30:150:170$1:2:2:50:100:150:100$1:2:2:50:170:150:170";
        let rep = analyze_raw(raw);
        assert_eq!(rep.summary.p0_count, 0, "defects: {:?}", rep.defects);
        assert_eq!(rep.summary.p1_count, 0, "defects: {:?}", rep.defects);
        assert_eq!(rep.summary.naturalness_score, 1.0);
    }

    #[test]
    fn gj008108_triggers_expected_p0_defects() {
        let raw = "2:0:7:125.9:13.8:114.8:21.4:116.9:29.9$2:2:7:110.6:94:98.9:111.1:63.5:124.5$3:22:5:136:95.3:136.6:110.1:178.6:108.6$1:12:13:90.8:30.6:90.8:72.9$1:2:2:90.8:30.6:157.6:30.6$1:22:23:157.6:30.6:157.6:72.9$1:2:0:90.8:44.4:151.4:44.4$1:2:2:90.8:58.2:151.4:58.2$1:2:2:90.8:72.9:157.6:72.9$2:7:8:31.4:17:48.1:24.7:57.3:41.3$2:7:8:20.4:54.8:33.5:60.3:45.4:73.7$1:0:2:17.2:111.6:59.8:113.8$1:22:0:49.3:109.8:49.3:156.8$2:0:7:17.1:179.7:36.8:168.2:52.5:152.7$6:7:0:50.6:151.6:64.8:172.4:85.6:182.7:181.4:177.6$2:7:0:75:78.6:81.4:94.2:66.5:107.2$1:2:2:74.2:89.4:183.7:89.4$2:22:7:173.4:87.4:168.4:93.5:162.3:101.2$1:7:8:161.3:114.9:152.3:160.2$1:12:0:116.9:127.4:104.2:148.8$1:2:2:79.2:126.1:167.4:126.1$3:0:0:128.9:16.8:119.4:14.3:119.3:14.8$2:0:0:43.5:25.1:54.6:27.4:59.7:43.5$2:12:0:39.7:68.2:42.6:73.9:47:81.6$1:0:0:102.7:150.8:77.6:161.9$1:0:2:126.8:156.3:150.4:156.3$3:0:0:150.8:160.8:145.5:162.8:143:158.6$1:0:2:175.9:175.7:189.8:172.7";
        let rep = analyze_raw(raw);
        assert!(
            rep.summary.interior_uroko >= 1,
            "expected interior_uroko, got {:?}",
            rep.summary
        );
        assert!(
            rep.summary.reversed_strokes >= 1,
            "expected reversed_strokes, got {:?}",
            rep.summary
        );
        assert!(
            rep.summary.micro_patches >= 2,
            "expected micro_patches, got {:?}",
            rep.summary
        );
        assert!(
            rep.summary.buried_patches >= 2,
            "expected buried_patches, got {:?}",
            rep.summary
        );
        assert!(rep.summary.p0_count >= 5, "got {:?}", rep.summary);
        assert!(rep.summary.unnecessary_flatten);
    }

    #[test]
    fn individual_defect_rules_fire() {
        // Reversed horizontal
        let r1 = analyze_raw("1:0:0:150:100:50:100");
        assert_eq!(r1.summary.reversed_strokes, 1);

        // Illegal horizontal ornament
        let r2 = analyze_raw("1:7:8:40:100:140:100");
        assert_eq!(r2.summary.illegal_horiz_ornaments, 1);

        // Hairpin bend
        let r3 = analyze_raw("3:0:0:40:40:90:40:45:44");
        assert_eq!(r3.summary.hairpin_or_loops, 1);

        // Tiny curve patch
        let r4 = analyze_raw("2:0:0:100:100:106:101:110:98");
        assert_eq!(r4.summary.micro_patches, 1);

        // Split bar uroko (overlapping collinear)
        let r5 = analyze_raw("1:0:0:40:100:100:100$1:0:2:98:100:160:100");
        assert_eq!(r5.summary.split_bar_uroko, 1);

        // Tilted stem (not extreme enough to be reversed)
        let r6 = analyze_raw("1:0:0:40:100:140:110");
        assert_eq!(r6.summary.tilted_stems, 1);
    }

    #[test]
    fn calligraphic_kana_chained_entry_and_loop_has_zero_p0() {
        // Calligraphic Kana idiom: chained 2:7:8 -> 2:32:7 + closed cubic 6:32:8 loop + 2:7:8 entry
        let raw = concat!(
            "2:7:8:40:30:45:42:62:42$",
            "2:32:7:62:42:110:38:150:48$",
            "2:7:8:100:25:95:85:88:145$",
            "6:32:8:88:145:40:160:40:95:140:110$",
            "2:7:8:140:110:155:130:135:155$",
            "2:32:7:135:155:115:175:85:172"
        );
        let rep = analyze_raw(raw);
        assert_eq!(rep.summary.p0_count, 0, "unexpected P0: {:?}", rep.defects);
    }

    #[test]
    fn calligraphic_kana_still_catches_reversed_and_buried_straight() {
        // Same Kana body plus a reversed vertical straight and a stray buried straight patch
        let raw = concat!(
            "2:7:8:40:30:45:42:62:42$",
            "2:32:7:62:42:110:38:150:48$",
            "2:7:8:100:25:95:85:88:145$",
            "6:32:8:88:145:40:160:40:95:140:110$",
            "2:7:8:140:110:155:130:135:155$",
            "1:32:32:103:138:104:22$",
            "1:0:0:66:42:96:40"
        );
        let rep = analyze_raw(raw);
        assert_eq!(
            rep.summary.reversed_strokes, 1,
            "expected reversed straight P0, got {:?}",
            rep.defects
        );
        assert_eq!(
            rep.summary.buried_patches, 1,
            "expected buried straight P0, got {:?}",
            rep.defects
        );
    }

    #[test]
    fn narrow_crossbar_perpendicular_to_three_stems_is_not_buried() {
        // GJ008848 / GJ008902 geometry: 41u horizontal bar crossed perpendicularly by 3 vertical stems
        let raw = concat!(
            "1:0:13:35.6:12.6:35.6:60.7$",
            "1:0:23:68.6:12.6:68.6:62$",
            "1:32:5:51.7:56.9:51.7:186.7$",
            "1:2:2:30.9:59.1:72.1:59.1"
        );
        let rep = analyze_raw(raw);
        assert_eq!(
            rep.summary.buried_patches, 0,
            "perpendicular crossbar must not be flagged as buried: {:?}",
            rep.defects
        );

        // Short (<18u) perpendicular gap-filler bridging vertical stem and horizontal bar still fires
        let gap_raw = concat!(
            "1:0:0:74:17.6:74:57.3$",
            "1:0:0:17.4:66.3:185.6:66.3$",
            "2:0:7:75.8:58.2:74.2:62.2:72.5:66.2"
        );
        let gap_rep = analyze_raw(gap_raw);
        assert!(
            gap_rep.summary.buried_patches >= 1,
            "short <18u gap-filler must still be flagged as buried: {:?}",
            gap_rep.defects
        );
    }
}
