use kurbo::{BezPath, Point, Shape, Vec2};

/// Normalize a closed `BezPath` so its signed area is positive in KAGE y-down space.
///
/// Ensuring every individual stroke contour has consistent winding prevents opposite
/// contours from canceling out under non-zero winding fills and boolean unions.
pub fn normalize_positive_winding(path: &mut BezPath) {
    if path.area() < 0.0 {
        *path = path.reverse_subpaths();
    }
}

/// Centerline sample used to construct a variable-width smooth cubic Bezier ribbon.
#[derive(Debug, Clone, Copy)]
pub struct RibbonSample {
    pub pos: Point,
    pub tangent: Vec2,
    pub top_w: f64,
    pub bot_w: f64,
}

/// Cap style for the start or end of a ribbon.
#[derive(Debug, Clone, Copy)]
pub enum RibbonCap {
    /// Flat segment connecting top and bottom offset points.
    Flat,
    /// Rounded semicircular/teardrop cap bulging outward by `bulge` * half_width.
    Round { bulge: f64 },
    /// Sharp tip converging to a point offset by `tip_ext` along tangent.
    Pointed { tip_ext: f64 },
    /// Custom polygon/Bezier points inserted on the cap transition from top to bottom (or reverse).
    Custom(CustomCap),
}

#[derive(Debug, Clone, Copy)]
pub struct CustomCap {
    pub p1: Point,
    pub p2: Point,
    pub p3: Point,
    pub count: u8,
}

impl RibbonCap {
    pub fn custom1(p1: Point) -> Self {
        Self::Custom(CustomCap {
            p1,
            p2: p1,
            p3: p1,
            count: 1,
        })
    }

    pub fn custom2(p1: Point, p2: Point) -> Self {
        Self::Custom(CustomCap {
            p1,
            p2,
            p3: p2,
            count: 2,
        })
    }

    pub fn custom3(p1: Point, p2: Point, p3: Point) -> Self {
        Self::Custom(CustomCap {
            p1,
            p2,
            p3,
            count: 3,
        })
    }
}

/// Unit normal pointing to the "top" (left of forward tangent in y-down space).
#[inline]
pub fn top_normal(tangent: Vec2) -> Vec2 {
    let len = tangent.hypot();
    if len < 1e-9 {
        Vec2::new(0.0, -1.0)
    } else {
        Vec2::new(tangent.y / len, -tangent.x / len)
    }
}

#[inline]
fn line_intersection_clamped(
    a: Point,
    b: Point,
    c: Point,
    d: Point,
    fallback: Point,
    max_dist: f64,
) -> Point {
    let u = b - a;
    let v = d - c;
    let denom = u.x * v.y - u.y * v.x;
    if denom.abs() > 1e-6 {
        let w = c - a;
        let s = (w.x * v.y - w.y * v.x) / denom;
        if (-0.25..=1.5).contains(&s) {
            let p = a + u * s;
            if p.x.is_finite() && p.y.is_finite() && (p - fallback).hypot() <= max_dist {
                return p;
            }
        }
    }
    fallback
}

/// Remove inner offset bowties where high curvature causes edge segments to fold backwards
/// relative to the centerline progression, preserving `pts[0]` and `pts[n - 1]` for caps.
fn remove_inner_cusps(samples: &[RibbonSample], pts: &[Point]) -> Vec<Point> {
    let n = pts.len();
    if n < 4 || samples.len() != n {
        return pts.to_vec();
    }

    let c_dir: Vec<Vec2> = samples.windows(2).map(|w| w[1].pos - w[0].pos).collect();
    let is_fold = |k: usize| -> bool {
        c_dir[k].hypot2() > 1e-12 && (pts[k + 1] - pts[k]).dot(c_dir[k]) < -1e-6
    };

    let mut out = Vec::with_capacity(n);
    out.push(pts[0]);

    let mut i = 1usize;
    while i + 1 < n {
        if i + 2 < n && is_fold(i) {
            let mut end = i;
            while end + 3 < n && is_fold(end + 1) {
                end += 1;
            }
            let last_kept = *out.last().unwrap();
            let mid = pts[i].midpoint(pts[end + 1]);
            let local_max_w = samples[i..=(end + 1).min(n - 1)]
                .iter()
                .map(|s| s.top_w.max(s.bot_w))
                .fold(1.0_f64, f64::max);
            let miter = line_intersection_clamped(
                last_kept,
                pts[i],
                pts[end + 1],
                pts[end + 2],
                mid,
                3.0 * local_max_w,
            );
            out.push(miter);
            i = end + 2;
        } else {
            out.push(pts[i]);
            i += 1;
        }
    }

    out.push(pts[n - 1]);
    out
}

fn is_collinear_run(clean: &[Point], i: usize, j: usize) -> bool {
    let span = clean[j] - clean[i];
    let len = span.hypot();
    if len < 1e-6 {
        return false;
    }
    let dir = span / len;
    let mut prev_proj = 0.0_f64;
    for p in &clean[(i + 1)..j] {
        let rel = *p - clean[i];
        let proj = rel.dot(dir);
        if proj <= prev_proj {
            return false;
        }
        let perp = (dir.x * rel.y - dir.y * rel.x).abs();
        if perp >= 1e-3 {
            return false;
        }
        prev_proj = proj;
    }
    len > prev_proj
}

/// Emit `pts` by collapsing collinear straight runs to `LineTo` and emitting C1-joined
/// Catmull-Rom `CurveTo` splines across curved spans.
fn append_smooth_polyline(path: &mut BezPath, pts: &[Point]) {
    if pts.len() < 2 {
        return;
    }

    let mut clean = Vec::with_capacity(pts.len());
    clean.push(pts[0]);
    for &p in &pts[1..] {
        if (p - *clean.last().unwrap()).hypot() >= 1e-6 {
            clean.push(p);
        }
    }
    if let Some(&last_pt) = pts.last() {
        if (last_pt - clean[0]).hypot() < 1e-6 {
            return;
        }
        if clean.len() < 2 {
            clean.push(last_pt);
        } else {
            *clean.last_mut().unwrap() = last_pt;
        }
    }

    let m = clean.len();
    if m == 2 {
        path.line_to(clean[1]);
        return;
    }

    let mut straight_runs: Vec<(usize, usize)> = Vec::new();
    let mut idx = 0usize;
    while idx + 2 < m {
        if is_collinear_run(&clean, idx, idx + 2) {
            let mut end = idx + 2;
            while end + 1 < m && is_collinear_run(&clean, idx, end + 1) {
                end += 1;
            }
            straight_runs.push((idx, end));
            idx = end;
        } else {
            idx += 1;
        }
    }

    let emit_curved_span = |path: &mut BezPath,
                            span_start: usize,
                            span_end: usize,
                            start_tan: Option<Vec2>,
                            end_tan: Option<Vec2>| {
        let count = span_end - span_start + 1;
        if count < 2 {
            return;
        }
        if count == 2 && start_tan.is_none() && end_tan.is_none() {
            path.line_to(clean[span_end]);
            return;
        }
        let mut dirs = vec![Vec2::ZERO; count];
        for (local, dir_slot) in dirs.iter_mut().enumerate() {
            let g = span_start + local;
            if local == 0
                && let Some(t) = start_tan
            {
                *dir_slot = t;
                continue;
            }
            if local + 1 == count
                && let Some(t) = end_tan
            {
                *dir_slot = t;
                continue;
            }
            let d = if g == 0 {
                clean[1] - clean[0]
            } else if g + 1 == m {
                clean[m - 1] - clean[m - 2]
            } else {
                clean[g + 1] - clean[g - 1]
            };
            let len = d.hypot();
            *dir_slot = if len > 1e-9 { d / len } else { Vec2::ZERO };
        }
        for local in 0..count - 1 {
            let p0 = clean[span_start + local];
            let p1 = clean[span_start + local + 1];
            let chord = (p1 - p0).hypot();
            if chord < 1e-6 {
                continue;
            }
            let handle = chord / 3.0;
            let c1 = if dirs[local].hypot2() > 0.5 {
                p0 + dirs[local] * handle
            } else {
                p0.lerp(p1, 1.0 / 3.0)
            };
            let c2 = if dirs[local + 1].hypot2() > 0.5 {
                p1 - dirs[local + 1] * handle
            } else {
                p0.lerp(p1, 2.0 / 3.0)
            };
            path.curve_to(c1, c2, p1);
        }
    };

    let mut pos = 0usize;
    for run_idx in 0..straight_runs.len() {
        let (s, e) = straight_runs[run_idx];
        if pos < s {
            let prev_tan = if run_idx > 0 && straight_runs[run_idx - 1].1 == pos {
                let (ps, pe) = straight_runs[run_idx - 1];
                Some(unit_or_default(clean[pe] - clean[ps], Vec2::ZERO))
            } else {
                None
            };
            let next_tan = Some(unit_or_default(clean[e] - clean[s], Vec2::ZERO));
            emit_curved_span(path, pos, s, prev_tan, next_tan);
        }
        path.line_to(clean[e]);
        pos = e;
    }

    if pos + 1 < m {
        let prev_tan = straight_runs.last().and_then(|&(ps, pe)| {
            if pe == pos {
                Some(unit_or_default(clean[pe] - clean[ps], Vec2::ZERO))
            } else {
                None
            }
        });
        emit_curved_span(path, pos, m - 1, prev_tan, None);
    }
}

/// Build a closed, positive-winding variable-width Bezier ribbon from centerline samples.
pub fn build_ribbon(samples: &[RibbonSample], start_cap: RibbonCap, end_cap: RibbonCap) -> BezPath {
    let mut path = BezPath::new();
    if samples.len() < 2 {
        return path;
    }

    let mut raw_top = Vec::with_capacity(samples.len());
    let mut raw_bot = Vec::with_capacity(samples.len());

    for s in samples {
        if !s.pos.x.is_finite()
            || !s.pos.y.is_finite()
            || !s.top_w.is_finite()
            || !s.bot_w.is_finite()
        {
            return path;
        }
        let n_top = top_normal(s.tangent);
        raw_top.push(s.pos + n_top * s.top_w.max(0.05));
        raw_bot.push(s.pos - n_top * s.bot_w.max(0.05));
    }

    let top_pts = remove_inner_cusps(samples, &raw_top);
    let bot_pts = remove_inner_cusps(samples, &raw_bot);

    let first = samples[0];
    let last = samples[samples.len() - 1];

    path.move_to(top_pts[0]);
    append_smooth_polyline(&mut path, &top_pts);

    match end_cap {
        RibbonCap::Flat => {
            path.line_to(bot_pts[bot_pts.len() - 1]);
        }
        RibbonCap::Round { bulge } => {
            let t = unit_or_default(last.tangent, Vec2::new(1.0, 0.0));
            let w = 0.5 * (last.top_w + last.bot_w).max(0.1);
            let p_top = top_pts[top_pts.len() - 1];
            let p_bot = bot_pts[bot_pts.len() - 1];
            let mid = last.pos + t * (w * bulge);
            let k = 0.552_284_75;
            path.curve_to(
                p_top + t * (w * bulge * k),
                mid + top_normal(t) * (w * k),
                mid,
            );
            path.curve_to(
                mid - top_normal(t) * (w * k),
                p_bot + t * (w * bulge * k),
                p_bot,
            );
        }
        RibbonCap::Pointed { tip_ext } => {
            let t = unit_or_default(last.tangent, Vec2::new(1.0, 0.0));
            let tip = last.pos + t * tip_ext;
            path.line_to(tip);
            path.line_to(bot_pts[bot_pts.len() - 1]);
        }
        RibbonCap::Custom(c) => {
            if c.count >= 1 {
                path.line_to(c.p1);
            }
            if c.count >= 2 {
                path.line_to(c.p2);
            }
            if c.count >= 3 {
                path.line_to(c.p3);
            }
            path.line_to(bot_pts[bot_pts.len() - 1]);
        }
    }

    let bot_rev: Vec<Point> = bot_pts.iter().copied().rev().collect();
    append_smooth_polyline(&mut path, &bot_rev);

    match start_cap {
        RibbonCap::Flat => {}
        RibbonCap::Round { bulge } => {
            let t = -unit_or_default(first.tangent, Vec2::new(1.0, 0.0));
            let w = 0.5 * (first.top_w + first.bot_w).max(0.1);
            let p_bot = bot_pts[0];
            let p_top = top_pts[0];
            let mid = first.pos + t * (w * bulge);
            let k = 0.552_284_75;
            path.curve_to(
                p_bot + t * (w * bulge * k),
                mid - top_normal(-t) * (w * k),
                mid,
            );
            path.curve_to(
                mid + top_normal(-t) * (w * k),
                p_top + t * (w * bulge * k),
                p_top,
            );
        }
        RibbonCap::Pointed { tip_ext } => {
            let t = -unit_or_default(first.tangent, Vec2::new(1.0, 0.0));
            let tip = first.pos + t * tip_ext;
            path.line_to(tip);
        }
        RibbonCap::Custom(c) => {
            if c.count >= 1 {
                path.line_to(c.p1);
            }
            if c.count >= 2 {
                path.line_to(c.p2);
            }
            if c.count >= 3 {
                path.line_to(c.p3);
            }
        }
    }

    path.close_path();
    normalize_positive_winding(&mut path);
    path
}

#[inline]
pub fn unit_or_default(v: Vec2, default: Vec2) -> Vec2 {
    let l = v.hypot();
    if l < 1e-9 { default } else { v / l }
}
