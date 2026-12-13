use moji_kage_format::{ExpandedStroke, HeadShape, Point2, TailShape};

use crate::params::{GothicParams, MinchoParams};

/// Style-agnostic density & topology compensation parameters passed to [`analyze_strokes_with_density`].
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct DensityConfig {
    pub density_strength: f64,
    pub density_min_scale: f64,
    pub density_global_thresh: f64,
    pub modifier_thin_scale: f64,
    pub global_slope: f64,
    pub global_tau: f64,
    pub count_curved_crowding: bool,
    pub smooth_combine: bool,
    pub chain_all_connect_starts: bool,
}

impl DensityConfig {
    pub const fn from_mincho(p: &MinchoParams) -> Self {
        Self {
            density_strength: p.density_strength,
            density_min_scale: p.density_min_scale,
            density_global_thresh: p.density_global_thresh,
            modifier_thin_scale: p.modifier_thin_scale,
            global_slope: 0.015,
            global_tau: 64.0,
            count_curved_crowding: false,
            smooth_combine: false,
            chain_all_connect_starts: false,
        }
    }

    pub const fn from_gothic(p: &GothicParams) -> Self {
        Self {
            density_strength: p.density_strength,
            density_min_scale: p.density_min_scale,
            density_global_thresh: p.density_global_thresh,
            modifier_thin_scale: p.modifier_thin_scale,
            global_slope: 0.030,
            global_tau: 20.0,
            count_curved_crowding: false,
            smooth_combine: false,
            chain_all_connect_starts: true,
        }
    }
}

#[derive(Debug, Clone)]
pub struct AnalyzedStroke<'a> {
    pub stroke: &'a ExpandedStroke,
    pub scale_h: f64,
    pub scale_v: f64,
    pub uroko_scale: f64,
    pub modifier_scale: f64,
    pub dot_tail_chained: bool,
}

#[derive(Debug, Clone, Copy)]
struct BBox {
    x0: f64,
    x1: f64,
    y0: f64,
    y1: f64,
    is_horiz: bool,
    is_vert: bool,
    is_curved_horiz: bool,
    is_curved_vert: bool,
}

fn stroke_bbox(stroke: &ExpandedStroke) -> BBox {
    let pts = stroke.all_points();
    let mut x0 = f64::INFINITY;
    let mut x1 = f64::NEG_INFINITY;
    let mut y0 = f64::INFINITY;
    let mut y1 = f64::NEG_INFINITY;
    for p in pts {
        x0 = x0.min(p.x);
        x1 = x1.max(p.x);
        y0 = y0.min(p.y);
        y1 = y1.max(p.y);
    }
    let s = stroke.start_point();
    let e = stroke.end_point();
    let dx = (e.x - s.x).abs();
    let dy = (e.y - s.y).abs();
    let bw = x1 - x0;
    let bh = y1 - y0;
    let is_straight = matches!(stroke, ExpandedStroke::Straight { .. });
    let is_horiz = is_straight && dy <= dx * 0.35 + 1.0;
    let is_vert = is_straight && dx <= dy * 0.35 + 1.0;
    let is_curved_horiz = !is_straight && bw >= 12.0 && bh <= bw * 0.45 + 2.0;
    let is_curved_vert = !is_straight && bh >= 12.0 && bw <= bh * 0.45 + 2.0;
    BBox {
        x0,
        x1,
        y0,
        y1,
        is_horiz,
        is_vert,
        is_curved_horiz,
        is_curved_vert,
    }
}

fn point_to_segment_dist(p: Point2, a: Point2, b: Point2) -> (f64, f64) {
    let vx = b.x - a.x;
    let vy = b.y - a.y;
    let len2 = vx * vx + vy * vy;
    if len2 < 1e-6 {
        return (((p.x - a.x).powi(2) + (p.y - a.y).powi(2)).sqrt(), 0.0);
    }
    let t = (((p.x - a.x) * vx + (p.y - a.y) * vy) / len2).clamp(0.0, 1.0);
    let qx = a.x + t * vx;
    let qy = a.y + t * vy;
    (((p.x - qx).powi(2) + (p.y - qy).powi(2)).sqrt(), t)
}

/// Analyze stroke neighborhood density and junction proximity for Mincho optical compensation.
pub fn analyze_strokes<'a>(
    strokes: &'a [ExpandedStroke],
    params: &MinchoParams,
) -> Vec<AnalyzedStroke<'a>> {
    analyze_strokes_with_density(strokes, &DensityConfig::from_mincho(params))
}

/// Style-agnostic neighborhood density and topology analyzer shared by Mincho and Gothic.
pub fn analyze_strokes_with_density<'a>(
    strokes: &'a [ExpandedStroke],
    cfg: &DensityConfig,
) -> Vec<AnalyzedStroke<'a>> {
    let n = strokes.len();
    let boxes: Vec<BBox> = strokes.iter().map(stroke_bbox).collect();

    let excess_strokes = (n as f64 - cfg.density_global_thresh).max(0.0);
    // Sub-linear saturation prevents 23-30+ stroke kanji from over-thinning while keeping
    // mid-density (11-15 stroke) weight and local crowding compensation intact.
    let effective_excess = excess_strokes / (1.0 + excess_strokes / cfg.global_tau);
    let global_thin = (1.0 - cfg.density_strength * cfg.global_slope * effective_excess)
        .clamp(cfg.density_min_scale, 1.0);

    let thin_connect_starts: Vec<(usize, Point2)> = strokes
        .iter()
        .enumerate()
        .filter(|(_, s)| {
            let h = s.head().head_shape();
            if cfg.chain_all_connect_starts {
                matches!(h, HeadShape::ConnectVert | HeadShape::ThinConnect)
            } else {
                h == HeadShape::ConnectVert && s.tail().tail_shape() == TailShape::DotStop
            }
        })
        .map(|(idx, s)| (idx, s.start_point()))
        .collect();

    let mut out = Vec::with_capacity(n);
    for (i, stroke) in strokes.iter().enumerate() {
        let bi = boxes[i];
        let mut crowd_h = 0.0_f64;
        let mut crowd_v = 0.0_f64;

        for (j, bj) in boxes.iter().enumerate() {
            if i == j {
                continue;
            }
            let x_overlap = bi.x0.max(bj.x0) <= bi.x1.min(bj.x1) + 6.0;
            let y_overlap = bi.y0.max(bj.y0) <= bi.y1.min(bj.y1) + 6.0;

            let h_weight = if bj.is_horiz {
                1.0
            } else if cfg.count_curved_crowding && bj.is_curved_horiz {
                0.65
            } else {
                0.0
            };
            if h_weight > 0.0 && x_overlap {
                let y_dist = if bi.y1 < bj.y0 {
                    bj.y0 - bi.y1
                } else if bj.y1 < bi.y0 {
                    bi.y0 - bj.y1
                } else {
                    0.0
                };
                if y_dist <= 26.0 {
                    crowd_h += h_weight;
                }
            }

            let v_weight = if bj.is_vert {
                1.0
            } else if cfg.count_curved_crowding && bj.is_curved_vert {
                0.65
            } else {
                0.0
            };
            if v_weight > 0.0 && y_overlap {
                let x_dist = if bi.x1 < bj.x0 {
                    bj.x0 - bi.x1
                } else if bj.x1 < bi.x0 {
                    bi.x0 - bj.x1
                } else {
                    0.0
                };
                if x_dist <= 26.0 {
                    crowd_v += v_weight;
                }
            }
        }

        let local_h = (1.0 - cfg.density_strength * 0.065 * (crowd_h - 1.0).max(0.0))
            .clamp(cfg.density_min_scale, 1.0);
        let local_v = (1.0 - cfg.density_strength * 0.055 * (crowd_v - 1.0).max(0.0))
            .clamp(cfg.density_min_scale, 1.0);

        let (scale_h, scale_v) = if cfg.smooth_combine {
            (
                (global_thin * (0.48 + 0.52 * local_h)).clamp(cfg.density_min_scale, 1.0),
                (global_thin * (0.48 + 0.52 * local_v)).clamp(cfg.density_min_scale, 1.0),
            )
        } else {
            (
                global_thin.min(local_h).clamp(cfg.density_min_scale, 1.0),
                global_thin.min(local_v).clamp(cfg.density_min_scale, 1.0),
            )
        };

        // Attenuate uroko when a horizontal bar clearly meets a vertical/curved stem at its right tip
        // or sits inside a crowded horizontal stack.
        let mut uroko_scale = scale_h;
        if bi.is_horiz && stroke.tail().tail_shape() == TailShape::Open {
            let end_pt = stroke.end_point();
            for (j, other) in strokes.iter().enumerate() {
                if i == j {
                    continue;
                }
                if boxes[j].is_vert {
                    let (dist, t) =
                        point_to_segment_dist(end_pt, other.start_point(), other.end_point());
                    if dist <= 3.0 && t > 0.08 && t < 0.96 {
                        uroko_scale *= 0.25;
                        break;
                    }
                }
            }
        }

        let modifier_scale = if stroke.modifier() > 0 {
            cfg.modifier_thin_scale
        } else {
            1.0
        };

        let dot_tail_chained = if stroke.tail().tail_shape() == TailShape::DotStop
            && !thin_connect_starts.is_empty()
        {
            let end_pt = stroke.end_point();
            thin_connect_starts.iter().any(|&(j, sp)| {
                j != i && (sp.x - end_pt.x).hypot(sp.y - end_pt.y) <= 10.0
            })
        } else {
            false
        };

        out.push(AnalyzedStroke {
            stroke,
            scale_h,
            scale_v,
            uroko_scale,
            modifier_scale,
            dot_tail_chained,
        });
    }

    out
}
