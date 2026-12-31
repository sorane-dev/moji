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
///
/// If curvature exceeds offset radius across the entire stroke span so that both endpoints and
/// the overall chord invert relative to the centerline (e.g. tiny semicircular arcs stroked at
/// Gothic weight), collapse the inverted edge to a single interior pinch point to avoid
/// bowtie self-intersections.
fn remove_inner_cusps(samples: &[RibbonSample], pts: &[Point]) -> Vec<Point> {
    let n = pts.len();
    if n < 4 || samples.len() != n {
        return pts.to_vec();
    }

    let c_dir: Vec<Vec2> = samples.windows(2).map(|w| w[1].pos - w[0].pos).collect();
    let is_fold = |k: usize| -> bool {
        c_dir[k].hypot2() > 1e-12 && (pts[k + 1] - pts[k]).dot(c_dir[k]) < -1e-6
    };

    let fold_count = (0..n - 1).filter(|&k| is_fold(k)).count();
    let center_chord = samples[n - 1].pos - samples[0].pos;
    let side_chord = pts[n - 1] - pts[0];
    let full_inversion = fold_count == n - 1
        || (fold_count >= 2 && center_chord.hypot2() > 1e-6 && side_chord.dot(center_chord) <= 0.0);
    if full_inversion {
        let pinch = if center_chord.hypot2() > 1e-4 {
            samples[0].pos.midpoint(samples[n - 1].pos)
        } else {
            let inv = 1.0 / (n as f64);
            let sum = samples
                .iter()
                .fold(Vec2::ZERO, |acc, s| acc + Vec2::new(s.pos.x, s.pos.y));
            Point::new(sum.x * inv, sum.y * inv)
        };
        return vec![pinch];
    }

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

#[inline]
fn eval_cubic_pos(p0: Point, c1: Point, c2: Point, p3: Point, u: f64) -> Point {
    let mt = 1.0 - u;
    let b0 = mt * mt * mt;
    let b1 = 3.0 * mt * mt * u;
    let b2 = 3.0 * mt * u * u;
    let b3 = u * u * u;
    Point::new(
        b0 * p0.x + b1 * c1.x + b2 * c2.x + b3 * p3.x,
        b0 * p0.y + b1 * c1.y + b2 * c2.y + b3 * p3.y,
    )
}

#[inline]
fn eval_cubic_and_derivs(
    p0: Point,
    c1: Point,
    c2: Point,
    p3: Point,
    u: f64,
) -> (Point, Vec2, Vec2) {
    let mt = 1.0 - u;
    let b0 = mt * mt * mt;
    let b1 = 3.0 * mt * mt * u;
    let b2 = 3.0 * mt * u * u;
    let b3 = u * u * u;
    let q = Point::new(
        b0 * p0.x + b1 * c1.x + b2 * c2.x + b3 * p3.x,
        b0 * p0.y + b1 * c1.y + b2 * c2.y + b3 * p3.y,
    );
    let d1 = (c1 - p0) * 3.0;
    let d2 = (c2 - c1) * 3.0;
    let d3 = (p3 - c2) * 3.0;
    let qp = d1 * (mt * mt) + d2 * (2.0 * mt * u) + d3 * (u * u);
    let qpp = (d2 - d1) * (2.0 * mt) + (d3 - d2) * (2.0 * u);
    (q, qp, qpp)
}

#[inline]
fn solve_cubic_handles(
    pts: &[Point],
    t_hat1: Vec2,
    t_hat2: Vec2,
    u: &[f64],
    chord: f64,
    arc_len: f64,
) -> (Point, Point, bool) {
    let k = pts.len() - 1;
    let p0 = pts[0];
    let p3 = pts[k];

    let mut c00 = 0.0_f64;
    let mut c01 = 0.0_f64;
    let mut c11 = 0.0_f64;
    let mut r0 = 0.0_f64;
    let mut r1 = 0.0_f64;

    for i in 0..=k {
        let ui = u[i];
        let mt = 1.0 - ui;
        let b0 = mt * mt * mt;
        let b1 = 3.0 * mt * mt * ui;
        let b2 = 3.0 * mt * ui * ui;
        let b3 = ui * ui * ui;

        let a1 = t_hat1 * b1;
        let a2 = t_hat2 * b2;
        c00 += a1.dot(a1);
        c01 += a1.dot(a2);
        c11 += a2.dot(a2);

        let b01 = b0 + b1;
        let b23 = b2 + b3;
        let base_x = p0.x * b01 + p3.x * b23;
        let base_y = p0.y * b01 + p3.y * b23;
        let rhs = Vec2::new(pts[i].x - base_x, pts[i].y - base_y);
        r0 += rhs.dot(a1);
        r1 += rhs.dot(a2);
    }

    let det = c00 * c11 - c01 * c01;
    let min_alpha = 1e-5 * arc_len;
    let max_alpha = 0.75 * arc_len;
    if det.abs() > 1e-12 {
        let a1 = (r0 * c11 - r1 * c01) / det;
        let a2 = (c00 * r1 - c01 * r0) / det;
        if a1.is_finite()
            && a2.is_finite()
            && a1 > min_alpha
            && a1 <= max_alpha
            && a2 > min_alpha
            && a2 <= max_alpha
        {
            return (p0 + t_hat1 * a1, p3 + t_hat2 * a2, true);
        }
    }

    let fallback = chord / 3.0;
    (p0 + t_hat1 * fallback, p3 + t_hat2 * fallback, false)
}

fn emit_hermite_span(path: &mut BezPath, pts: &[Point], dirs: &[Vec2]) {
    for i in 0..pts.len() - 1 {
        let p0 = pts[i];
        let p1 = pts[i + 1];
        let d = p1 - p0;
        let chord = d.hypot();
        if chord < 1e-6 {
            continue;
        }
        let dir = d / chord;
        let t0 = if dirs[i].hypot2() > 0.5 { dirs[i] } else { dir };
        let t1 = if dirs[i + 1].hypot2() > 0.5 {
            dirs[i + 1]
        } else {
            dir
        };
        if t0.dot(dir) > 0.0
            && t1.dot(dir) > 0.0
            && t0.cross(dir).abs() <= 0.02
            && t1.cross(dir).abs() <= 0.02
        {
            path.line_to(p1);
            continue;
        }
        let handle = chord / 3.0;
        path.curve_to(p0 + t0 * handle, p1 - t1 * handle, p1);
    }
}

fn fit_cubic_span(path: &mut BezPath, pts: &[Point], dirs: &[Vec2], depth: usize) {
    const FIT_TOL: f64 = 0.06;
    const FIT_TOL_SQ: f64 = FIT_TOL * FIT_TOL;
    const LINE_TOL: f64 = 0.02;

    let k = pts.len() - 1;
    if k == 0 {
        return;
    }
    if k == 1 {
        emit_hermite_span(path, pts, dirs);
        return;
    }

    let p0 = pts[0];
    let p3 = pts[k];
    let chord_vec = p3 - p0;
    let chord = chord_vec.hypot();

    // Shortcut to LineTo if interior points and endpoint tangents are collinear within LINE_TOL.
    if chord >= 1e-6 {
        let cdir = chord_vec / chord;
        let mut straight = true;
        let mut prev_proj = 0.0_f64;
        for &p in &pts[1..k] {
            let rel = p - p0;
            let proj = rel.dot(cdir);
            if proj <= prev_proj || proj >= chord {
                straight = false;
                break;
            }
            if cdir.cross(rel).abs() > LINE_TOL {
                straight = false;
                break;
            }
            prev_proj = proj;
        }
        if straight
            && (dirs[0].hypot2() < 0.5
                || (dirs[0].dot(cdir) > 0.0 && dirs[0].cross(cdir).abs() <= 0.06))
            && (dirs[k].hypot2() < 0.5
                || (dirs[k].dot(cdir) > 0.0 && dirs[k].cross(cdir).abs() <= 0.06))
        {
            path.line_to(p3);
            return;
        }
    }

    let t_hat1 = if dirs[0].hypot2() > 0.5 {
        dirs[0]
    } else {
        unit_or_default(pts[1] - p0, Vec2::new(1.0, 0.0))
    };
    let t_hat2 = -if dirs[k].hypot2() > 0.5 {
        dirs[k]
    } else {
        unit_or_default(p3 - pts[k - 1], Vec2::new(1.0, 0.0))
    };

    let mut stack_u = [0.0_f64; 64];
    let mut heap_u: Vec<f64>;
    let u: &mut [f64] = if k < 64 {
        &mut stack_u[..=k]
    } else {
        heap_u = vec![0.0_f64; k + 1];
        &mut heap_u[..=k]
    };

    let mut arc_len = 0.0_f64;
    u[0] = 0.0;
    for i in 1..=k {
        arc_len += (pts[i] - pts[i - 1]).hypot();
        u[i] = arc_len;
    }
    if arc_len < 1e-6 {
        return;
    }
    let inv_arc = 1.0 / arc_len;
    for ui in &mut u[1..k] {
        *ui *= inv_arc;
    }
    u[k] = 1.0;

    let (mut c1, mut c2, mut ls_valid) =
        solve_cubic_handles(pts, t_hat1, t_hat2, u, chord, arc_len);

    let measure_error = |c1: Point, c2: Point, u: &[f64]| -> (f64, usize) {
        let mut max_sq = 0.0_f64;
        let mut split_idx = k / 2;
        for i in 1..k {
            let q = eval_cubic_pos(p0, c1, c2, p3, u[i]);
            let d2 = (q - pts[i]).hypot2();
            if d2 > max_sq {
                max_sq = d2;
                split_idx = i;
            }
        }
        (max_sq, split_idx)
    };

    let (mut max_err_sq, mut split_idx) = measure_error(c1, c2, u);

    if max_err_sq > FIT_TOL_SQ && max_err_sq < FIT_TOL_SQ * 16.0 {
        for i in 1..k {
            let (q, qp, qpp) = eval_cubic_and_derivs(p0, c1, c2, p3, u[i]);
            let diff = q - pts[i];
            let num = diff.dot(qp);
            let den = qp.dot(qp) + diff.dot(qpp);
            if den.abs() > 1e-12 {
                let u_new = u[i] - num / den;
                if u_new.is_finite() {
                    u[i] = u_new.clamp(0.0, 1.0);
                }
            }
        }
        let solved = solve_cubic_handles(pts, t_hat1, t_hat2, u, chord, arc_len);
        c1 = solved.0;
        c2 = solved.1;
        ls_valid = solved.2;
        let remeasured = measure_error(c1, c2, u);
        max_err_sq = remeasured.0;
        split_idx = remeasured.1;
    }

    if max_err_sq <= FIT_TOL_SQ {
        path.curve_to(c1, c2, p3);
        return;
    }

    if depth >= 6 {
        if ls_valid {
            path.curve_to(c1, c2, p3);
        } else {
            emit_hermite_span(path, pts, dirs);
        }
        return;
    }

    let split = split_idx.clamp(1, k - 1);
    fit_cubic_span(path, &pts[..=split], &dirs[..=split], depth + 1);
    fit_cubic_span(path, &pts[split..], &dirs[split..], depth + 1);
}

/// Emit `pts` by collapsing collinear straight runs to `LineTo` and fitting compact
/// C1/G1 cubic `CurveTo` splines across curved spans.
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
        let mut stack_dirs = [Vec2::ZERO; 64];
        let mut heap_dirs: Vec<Vec2>;
        let dirs: &mut [Vec2] = if count <= 64 {
            &mut stack_dirs[..count]
        } else {
            heap_dirs = vec![Vec2::ZERO; count];
            &mut heap_dirs[..count]
        };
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
        fit_cubic_span(path, &clean[span_start..=span_end], dirs, 0);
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

#[inline]
fn is_collapsed_edge(pts: &[Point]) -> bool {
    pts.len() == 1 || (pts.len() >= 2 && pts.iter().all(|p| (*p - pts[0]).hypot2() < 1e-12))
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
    let top_pinched = is_collapsed_edge(&top_pts);
    let bot_pinched = is_collapsed_edge(&bot_pts);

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
            let c1_top = if top_pinched {
                p_top.lerp(mid, 0.35)
            } else {
                p_top + t * (w * bulge * k)
            };
            let c2_bot = if bot_pinched {
                p_bot.lerp(mid, 0.35)
            } else {
                p_bot + t * (w * bulge * k)
            };
            path.curve_to(c1_top, mid + top_normal(t) * (w * k), mid);
            path.curve_to(mid - top_normal(t) * (w * k), c2_bot, p_bot);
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
            let c1_bot = if bot_pinched {
                p_bot.lerp(mid, 0.35)
            } else {
                p_bot + t * (w * bulge * k)
            };
            let c2_top = if top_pinched {
                p_top.lerp(mid, 0.35)
            } else {
                p_top + t * (w * bulge * k)
            };
            path.curve_to(c1_bot, mid - top_normal(-t) * (w * k), mid);
            path.curve_to(mid + top_normal(-t) * (w * k), c2_top, p_top);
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

/// Intermediate stroke emission unit before ribbon spline fitting so multiple weight masters
/// can synchronize collinear straight-run detection, cubic splits, and contour winding.
#[derive(Debug, Clone)]
pub(crate) enum StrokePart {
    Path(BezPath),
    Ribbon {
        samples: Vec<RibbonSample>,
        start_cap: RibbonCap,
        end_cap: RibbonCap,
    },
}

#[inline]
fn ribbon_cap_matches(a: &RibbonCap, b: &RibbonCap) -> bool {
    match (a, b) {
        (RibbonCap::Flat, RibbonCap::Flat) => true,
        (RibbonCap::Round { .. }, RibbonCap::Round { .. }) => true,
        (RibbonCap::Pointed { .. }, RibbonCap::Pointed { .. }) => true,
        (RibbonCap::Custom(ca), RibbonCap::Custom(cb)) => ca.count == cb.count,
        _ => false,
    }
}

/// Remove inner offset bowties in-place while preserving exact sample length `pts.len()`.
fn remove_inner_cusps_in_place(samples: &[RibbonSample], pts: &[Point]) -> Vec<Point> {
    let n = pts.len();
    if n < 4 || samples.len() != n {
        return pts.to_vec();
    }

    let c_dir: Vec<Vec2> = samples.windows(2).map(|w| w[1].pos - w[0].pos).collect();
    let is_fold = |k: usize| -> bool {
        c_dir[k].hypot2() > 1e-12 && (pts[k + 1] - pts[k]).dot(c_dir[k]) < -1e-6
    };

    let fold_count = (0..n - 1).filter(|&k| is_fold(k)).count();
    let center_chord = samples[n - 1].pos - samples[0].pos;
    let side_chord = pts[n - 1] - pts[0];
    let full_inversion = fold_count == n - 1
        || (fold_count >= 2 && center_chord.hypot2() > 1e-6 && side_chord.dot(center_chord) <= 0.0);
    if full_inversion {
        let pinch = if center_chord.hypot2() > 1e-4 {
            samples[0].pos.midpoint(samples[n - 1].pos)
        } else {
            let inv = 1.0 / (n as f64);
            let sum = samples
                .iter()
                .fold(Vec2::ZERO, |acc, s| acc + Vec2::new(s.pos.x, s.pos.y));
            Point::new(sum.x * inv, sum.y * inv)
        };
        return vec![pinch; n];
    }

    let mut out = pts.to_vec();
    let mut i = 1usize;
    while i + 1 < n {
        if i + 2 < n && is_fold(i) {
            let mut end = i;
            while end + 3 < n && is_fold(end + 1) {
                end += 1;
            }
            let last_kept = out[i - 1];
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
            for slot in &mut out[i..=(end + 1)] {
                *slot = miter;
            }
            i = end + 2;
        } else {
            i += 1;
        }
    }
    out
}

fn emit_hermite_span_synced(paths: &mut [BezPath], spans: &[&[Point]], dirs: &[&[Vec2]]) {
    let m_count = paths.len();
    let segs = spans[0].len().saturating_sub(1);
    for i in 0..segs {
        let mut all_tiny = true;
        let mut all_straight = true;
        for m in 0..m_count {
            let p0 = spans[m][i];
            let p1 = spans[m][i + 1];
            let d = p1 - p0;
            let chord = d.hypot();
            if chord >= 1e-6 {
                all_tiny = false;
                let dir = d / chord;
                let t0 = if dirs[m][i].hypot2() > 0.5 {
                    dirs[m][i]
                } else {
                    dir
                };
                let t1 = if dirs[m][i + 1].hypot2() > 0.5 {
                    dirs[m][i + 1]
                } else {
                    dir
                };
                if !(t0.dot(dir) > 0.0
                    && t1.dot(dir) > 0.0
                    && t0.cross(dir).abs() <= 0.02
                    && t1.cross(dir).abs() <= 0.02)
                {
                    all_straight = false;
                }
            } else {
                all_straight = false;
            }
        }
        if all_tiny {
            continue;
        }
        for m in 0..m_count {
            let p0 = spans[m][i];
            let p1 = spans[m][i + 1];
            if all_straight {
                paths[m].line_to(p1);
            } else {
                let d = p1 - p0;
                let chord = d.hypot();
                if chord < 1e-6 {
                    paths[m].curve_to(p0, p1, p1);
                } else {
                    let dir = d / chord;
                    let t0 = if dirs[m][i].hypot2() > 0.5 {
                        dirs[m][i]
                    } else {
                        dir
                    };
                    let t1 = if dirs[m][i + 1].hypot2() > 0.5 {
                        dirs[m][i + 1]
                    } else {
                        dir
                    };
                    let handle = chord / 3.0;
                    paths[m].curve_to(p0 + t0 * handle, p1 - t1 * handle, p1);
                }
            }
        }
    }
}

fn fit_cubic_span_synced(
    paths: &mut [BezPath],
    spans: &[&[Point]],
    dirs: &[&[Vec2]],
    depth: usize,
) {
    const FIT_TOL: f64 = 0.06;
    const FIT_TOL_SQ: f64 = FIT_TOL * FIT_TOL;
    const LINE_TOL: f64 = 0.02;

    let m_count = paths.len();
    let k = spans[0].len() - 1;
    if k == 0 {
        return;
    }
    if k == 1 {
        emit_hermite_span_synced(paths, spans, dirs);
        return;
    }

    let all_straight = (0..m_count).all(|m| {
        let pts = spans[m];
        let d_m = dirs[m];
        let p0 = pts[0];
        let p3 = pts[k];
        let chord_vec = p3 - p0;
        let chord = chord_vec.hypot();
        if chord < 1e-6 {
            return false;
        }
        let cdir = chord_vec / chord;
        let mut prev_proj = 0.0_f64;
        for &p in &pts[1..k] {
            let rel = p - p0;
            let proj = rel.dot(cdir);
            if proj <= prev_proj || proj >= chord || cdir.cross(rel).abs() > LINE_TOL {
                return false;
            }
            prev_proj = proj;
        }
        (d_m[0].hypot2() < 0.5 || (d_m[0].dot(cdir) > 0.0 && d_m[0].cross(cdir).abs() <= 0.06))
            && (d_m[k].hypot2() < 0.5
                || (d_m[k].dot(cdir) > 0.0 && d_m[k].cross(cdir).abs() <= 0.06))
    });
    if all_straight {
        for m in 0..m_count {
            paths[m].line_to(spans[m][k]);
        }
        return;
    }

    let mut all_zero_arc = true;
    let mut solved_handles: Vec<(Point, Point, bool)> = Vec::with_capacity(m_count);
    let mut worst_err_sq = -1.0_f64;
    let mut worst_split = k / 2;
    let mut all_within_tol = true;
    let mut all_ls_valid = true;

    let mut u = vec![0.0_f64; k + 1];

    for m in 0..m_count {
        let pts = spans[m];
        let d_m = dirs[m];
        let p0 = pts[0];
        let p3 = pts[k];
        let chord = (p3 - p0).hypot();
        let mut arc_len = 0.0_f64;
        u[0] = 0.0;
        for i in 1..=k {
            arc_len += (pts[i] - pts[i - 1]).hypot();
            u[i] = arc_len;
        }
        if arc_len < 1e-6 {
            solved_handles.push((p0, p3, true));
            continue;
        }
        all_zero_arc = false;
        let inv_arc = 1.0 / arc_len;
        for ui in &mut u[1..k] {
            *ui *= inv_arc;
        }
        u[k] = 1.0;

        let t_hat1 = if d_m[0].hypot2() > 0.5 {
            d_m[0]
        } else {
            unit_or_default(pts[1] - p0, Vec2::new(1.0, 0.0))
        };
        let t_hat2 = -if d_m[k].hypot2() > 0.5 {
            d_m[k]
        } else {
            unit_or_default(p3 - pts[k - 1], Vec2::new(1.0, 0.0))
        };

        let (mut c1, mut c2, mut ls_valid) =
            solve_cubic_handles(pts, t_hat1, t_hat2, &u, chord, arc_len);

        let measure_error = |c1: Point, c2: Point, u: &[f64]| -> (f64, usize) {
            let mut max_sq = 0.0_f64;
            let mut split_idx = k / 2;
            for i in 1..k {
                let q = eval_cubic_pos(p0, c1, c2, p3, u[i]);
                let d2 = (q - pts[i]).hypot2();
                if d2 > max_sq {
                    max_sq = d2;
                    split_idx = i;
                }
            }
            (max_sq, split_idx)
        };

        let (mut max_err_sq, mut split_idx) = measure_error(c1, c2, &u);
        if max_err_sq > FIT_TOL_SQ && max_err_sq < FIT_TOL_SQ * 16.0 {
            for i in 1..k {
                let (q, qp, qpp) = eval_cubic_and_derivs(p0, c1, c2, p3, u[i]);
                let diff = q - pts[i];
                let num = diff.dot(qp);
                let den = qp.dot(qp) + diff.dot(qpp);
                if den.abs() > 1e-12 {
                    let u_new = u[i] - num / den;
                    if u_new.is_finite() {
                        u[i] = u_new.clamp(0.0, 1.0);
                    }
                }
            }
            let solved = solve_cubic_handles(pts, t_hat1, t_hat2, &u, chord, arc_len);
            c1 = solved.0;
            c2 = solved.1;
            ls_valid = solved.2;
            let remeasured = measure_error(c1, c2, &u);
            max_err_sq = remeasured.0;
            split_idx = remeasured.1;
        }

        if max_err_sq > FIT_TOL_SQ {
            all_within_tol = false;
        }
        if !ls_valid {
            all_ls_valid = false;
        }
        if max_err_sq > worst_err_sq {
            worst_err_sq = max_err_sq;
            worst_split = split_idx;
        }
        solved_handles.push((c1, c2, ls_valid));
    }

    if all_zero_arc {
        return;
    }

    if all_within_tol {
        for (m, &(c1, c2, _)) in solved_handles.iter().enumerate() {
            paths[m].curve_to(c1, c2, spans[m][k]);
        }
        return;
    }

    if depth >= 6 {
        if all_ls_valid {
            for (m, &(c1, c2, _)) in solved_handles.iter().enumerate() {
                paths[m].curve_to(c1, c2, spans[m][k]);
            }
        } else {
            emit_hermite_span_synced(paths, spans, dirs);
        }
        return;
    }

    let split = worst_split.clamp(1, k - 1);
    let left_spans: Vec<&[Point]> = spans.iter().map(|s| &s[..=split]).collect();
    let left_dirs: Vec<&[Vec2]> = dirs.iter().map(|d| &d[..=split]).collect();
    fit_cubic_span_synced(paths, &left_spans, &left_dirs, depth + 1);

    let right_spans: Vec<&[Point]> = spans.iter().map(|s| &s[split..]).collect();
    let right_dirs: Vec<&[Vec2]> = dirs.iter().map(|d| &d[split..]).collect();
    fit_cubic_span_synced(paths, &right_spans, &right_dirs, depth + 1);
}

fn append_smooth_polyline_synced(paths: &mut [BezPath], master_pts: &[Vec<Point>]) {
    let m_count = paths.len();
    if m_count == 0 || master_pts.len() != m_count {
        return;
    }
    let n = master_pts[0].len();
    if n < 2 || master_pts.iter().any(|p| p.len() != n) {
        return;
    }

    let mut clean: Vec<Vec<Point>> = (0..m_count)
        .map(|m| {
            let mut v = Vec::with_capacity(n);
            v.push(master_pts[m][0]);
            v
        })
        .collect();

    for k in 1..n {
        if (0..m_count).all(|m| (master_pts[m][k] - *clean[m].last().unwrap()).hypot() < 1e-6) {
            continue;
        }
        for m in 0..m_count {
            clean[m].push(master_pts[m][k]);
        }
    }

    if (0..m_count).all(|m| (master_pts[m][n - 1] - clean[m][0]).hypot() < 1e-6) {
        return;
    }
    for m in 0..m_count {
        let last_pt = master_pts[m][n - 1];
        if clean[m].len() < 2 {
            clean[m].push(last_pt);
        } else {
            *clean[m].last_mut().unwrap() = last_pt;
        }
    }

    let m_len = clean[0].len();
    if m_len == 2 {
        for m in 0..m_count {
            paths[m].line_to(clean[m][1]);
        }
        return;
    }

    let mut straight_runs: Vec<(usize, usize)> = Vec::new();
    let mut idx = 0usize;
    while idx + 2 < m_len {
        if (0..m_count).all(|m| is_collinear_run(&clean[m], idx, idx + 2)) {
            let mut end = idx + 2;
            while end + 1 < m_len && (0..m_count).all(|m| is_collinear_run(&clean[m], idx, end + 1))
            {
                end += 1;
            }
            straight_runs.push((idx, end));
            idx = end;
        } else {
            idx += 1;
        }
    }

    let emit_curved_span = |paths: &mut [BezPath],
                            span_start: usize,
                            span_end: usize,
                            prev_run: Option<(usize, usize)>,
                            next_run: Option<(usize, usize)>| {
        let count = span_end - span_start + 1;
        if count < 2 {
            return;
        }
        if count == 2 && prev_run.is_none() && next_run.is_none() {
            for m in 0..m_count {
                paths[m].line_to(clean[m][span_end]);
            }
            return;
        }
        let mut dirs: Vec<Vec<Vec2>> = Vec::with_capacity(m_count);
        for clean_m in &clean {
            let start_tan = prev_run.map(|(ps, pe)| unit_or_default(clean_m[pe] - clean_m[ps], Vec2::ZERO));
            let end_tan = next_run.map(|(ns, ne)| unit_or_default(clean_m[ne] - clean_m[ns], Vec2::ZERO));
            let mut d_m = vec![Vec2::ZERO; count];
            for (local, dir_slot) in d_m.iter_mut().enumerate() {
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
                    clean_m[1] - clean_m[0]
                } else if g + 1 == m_len {
                    clean_m[m_len - 1] - clean_m[m_len - 2]
                } else {
                    clean_m[g + 1] - clean_m[g - 1]
                };
                let len = d.hypot();
                *dir_slot = if len > 1e-9 { d / len } else { Vec2::ZERO };
            }
            dirs.push(d_m);
        }
        let spans_ref: Vec<&[Point]> = clean.iter().map(|c| &c[span_start..=span_end]).collect();
        let dirs_ref: Vec<&[Vec2]> = dirs.iter().map(Vec::as_slice).collect();
        fit_cubic_span_synced(paths, &spans_ref, &dirs_ref, 0);
    };

    let mut pos = 0usize;
    for run_idx in 0..straight_runs.len() {
        let (s, e) = straight_runs[run_idx];
        if pos < s {
            let prev_run = (run_idx > 0 && straight_runs[run_idx - 1].1 == pos)
                .then(|| straight_runs[run_idx - 1]);
            emit_curved_span(paths, pos, s, prev_run, Some((s, e)));
        }
        for m in 0..m_count {
            paths[m].line_to(clean[m][e]);
        }
        pos = e;
    }

    if pos + 1 < m_len {
        let prev_run = straight_runs
            .last()
            .copied()
            .filter(|&(_, pe)| pe == pos);
        emit_curved_span(paths, pos, m_len - 1, prev_run, None);
    }
}

/// Build compatible, synchronized-topology variable-width Bezier ribbons across multiple masters.
///
/// Falls back to independent `build_ribbon` per master only if sample counts or cap variants differ.
pub fn build_ribbon_synced(
    master_samples: &[Vec<RibbonSample>],
    start_caps: &[RibbonCap],
    end_caps: &[RibbonCap],
    default_idx: usize,
) -> Vec<BezPath> {
    let m_count = master_samples.len();
    if m_count == 0 {
        return Vec::new();
    }
    if start_caps.len() != m_count || end_caps.len() != m_count {
        return vec![BezPath::new(); m_count];
    }

    let ref_idx = default_idx.min(m_count - 1);
    let ref_len = master_samples[ref_idx].len();
    if ref_len < 2 {
        return vec![BezPath::new(); m_count];
    }

    let topology_compatible = master_samples.iter().enumerate().all(|(m, s)| {
        s.len() == ref_len
            && ribbon_cap_matches(&start_caps[m], &start_caps[ref_idx])
            && ribbon_cap_matches(&end_caps[m], &end_caps[ref_idx])
            && s.iter().all(|pt| {
                pt.pos.x.is_finite()
                    && pt.pos.y.is_finite()
                    && pt.top_w.is_finite()
                    && pt.bot_w.is_finite()
            })
    });

    if !topology_compatible {
        return (0..m_count)
            .map(|m| build_ribbon(&master_samples[m], start_caps[m], end_caps[m]))
            .collect();
    }

    let mut top_pts: Vec<Vec<Point>> = Vec::with_capacity(m_count);
    let mut bot_pts: Vec<Vec<Point>> = Vec::with_capacity(m_count);
    let mut top_pinched: Vec<bool> = Vec::with_capacity(m_count);
    let mut bot_pinched: Vec<bool> = Vec::with_capacity(m_count);
    for samples in master_samples {
        let mut raw_top = Vec::with_capacity(ref_len);
        let mut raw_bot = Vec::with_capacity(ref_len);
        for s in samples {
            let n_top = top_normal(s.tangent);
            raw_top.push(s.pos + n_top * s.top_w.max(0.05));
            raw_bot.push(s.pos - n_top * s.bot_w.max(0.05));
        }
        let tp = remove_inner_cusps_in_place(samples, &raw_top);
        let bp = remove_inner_cusps_in_place(samples, &raw_bot);
        top_pinched.push(is_collapsed_edge(&tp));
        bot_pinched.push(is_collapsed_edge(&bp));
        top_pts.push(tp);
        bot_pts.push(bp);
    }

    let mut paths = vec![BezPath::new(); m_count];
    for m in 0..m_count {
        paths[m].move_to(top_pts[m][0]);
    }
    append_smooth_polyline_synced(&mut paths, &top_pts);

    for m in 0..m_count {
        let last = master_samples[m][ref_len - 1];
        let p_top = top_pts[m][ref_len - 1];
        let p_bot = bot_pts[m][ref_len - 1];
        match end_caps[m] {
            RibbonCap::Flat => {
                paths[m].line_to(p_bot);
            }
            RibbonCap::Round { bulge } => {
                let t = unit_or_default(last.tangent, Vec2::new(1.0, 0.0));
                let w = 0.5 * (last.top_w + last.bot_w).max(0.1);
                let mid = last.pos + t * (w * bulge);
                let k = 0.552_284_75;
                let c1_top = if top_pinched[m] {
                    p_top.lerp(mid, 0.35)
                } else {
                    p_top + t * (w * bulge * k)
                };
                let c2_bot = if bot_pinched[m] {
                    p_bot.lerp(mid, 0.35)
                } else {
                    p_bot + t * (w * bulge * k)
                };
                paths[m].curve_to(c1_top, mid + top_normal(t) * (w * k), mid);
                paths[m].curve_to(mid - top_normal(t) * (w * k), c2_bot, p_bot);
            }
            RibbonCap::Pointed { tip_ext } => {
                let t = unit_or_default(last.tangent, Vec2::new(1.0, 0.0));
                let tip = last.pos + t * tip_ext;
                paths[m].line_to(tip);
                paths[m].line_to(p_bot);
            }
            RibbonCap::Custom(c) => {
                if c.count >= 1 {
                    paths[m].line_to(c.p1);
                }
                if c.count >= 2 {
                    paths[m].line_to(c.p2);
                }
                if c.count >= 3 {
                    paths[m].line_to(c.p3);
                }
                paths[m].line_to(p_bot);
            }
        }
    }

    let bot_rev: Vec<Vec<Point>> = bot_pts
        .iter()
        .map(|b| b.iter().copied().rev().collect())
        .collect();
    append_smooth_polyline_synced(&mut paths, &bot_rev);

    for m in 0..m_count {
        let first = master_samples[m][0];
        let p_bot = bot_pts[m][0];
        let p_top = top_pts[m][0];
        match start_caps[m] {
            RibbonCap::Flat => {}
            RibbonCap::Round { bulge } => {
                let t = -unit_or_default(first.tangent, Vec2::new(1.0, 0.0));
                let w = 0.5 * (first.top_w + first.bot_w).max(0.1);
                let mid = first.pos + t * (w * bulge);
                let k = 0.552_284_75;
                let c1_bot = if bot_pinched[m] {
                    p_bot.lerp(mid, 0.35)
                } else {
                    p_bot + t * (w * bulge * k)
                };
                let c2_top = if top_pinched[m] {
                    p_top.lerp(mid, 0.35)
                } else {
                    p_top + t * (w * bulge * k)
                };
                paths[m].curve_to(c1_bot, mid - top_normal(-t) * (w * k), mid);
                paths[m].curve_to(mid + top_normal(-t) * (w * k), c2_top, p_top);
            }
            RibbonCap::Pointed { tip_ext } => {
                let t = -unit_or_default(first.tangent, Vec2::new(1.0, 0.0));
                let tip = first.pos + t * tip_ext;
                paths[m].line_to(tip);
            }
            RibbonCap::Custom(c) => {
                if c.count >= 1 {
                    paths[m].line_to(c.p1);
                }
                if c.count >= 2 {
                    paths[m].line_to(c.p2);
                }
                if c.count >= 3 {
                    paths[m].line_to(c.p3);
                }
            }
        }
        paths[m].close_path();
    }

    if paths[ref_idx].area() < 0.0 {
        for p in &mut paths {
            *p = p.reverse_subpaths();
        }
    }
    paths
}

/// Resample a [`RibbonSample`] polyline by cumulative arc length to exactly `target_len` samples,
/// preserving the first and last samples verbatim.
pub fn resample_ribbon_samples(samples: &[RibbonSample], target_len: usize) -> Vec<RibbonSample> {
    let n = samples.len();
    if n == target_len || target_len < 2 || n < 2 {
        return samples.to_vec();
    }
    let mut cum = Vec::with_capacity(n);
    cum.push(0.0_f64);
    for i in 1..n {
        cum.push(cum[i - 1] + (samples[i].pos - samples[i - 1].pos).hypot());
    }
    let total = cum[n - 1];
    let mut out = Vec::with_capacity(target_len);
    out.push(samples[0]);
    let mut seg = 0usize;
    for k in 1..(target_len - 1) {
        let frac = k as f64 / (target_len - 1) as f64;
        let (a, b, t) = if total < 1e-9 {
            let fidx = frac * (n - 1) as f64;
            let i0 = (fidx.floor() as usize).min(n - 2);
            (samples[i0], samples[i0 + 1], fidx - i0 as f64)
        } else {
            let target_s = frac * total;
            while seg + 1 < n - 1 && cum[seg + 1] < target_s {
                seg += 1;
            }
            let len = cum[seg + 1] - cum[seg];
            let u = if len > 1e-9 {
                ((target_s - cum[seg]) / len).clamp(0.0, 1.0)
            } else {
                0.0
            };
            (samples[seg], samples[seg + 1], u)
        };
        let pos = a.pos.lerp(b.pos, t);
        let top_w = a.top_w + (b.top_w - a.top_w) * t;
        let bot_w = a.bot_w + (b.bot_w - a.bot_w) * t;
        let raw_tan = a.tangent + (b.tangent - a.tangent) * t;
        let tangent = unit_or_default(raw_tan, unit_or_default(b.pos - a.pos, Vec2::new(1.0, 0.0)));
        out.push(RibbonSample {
            pos,
            tangent,
            top_w,
            bot_w,
        });
    }
    out.push(samples[n - 1]);
    out
}

fn coerce_cap_to_ref(
    cap: RibbonCap,
    ref_cap: RibbonCap,
    master_anchor: Point,
    ref_anchor: Point,
) -> RibbonCap {
    if ribbon_cap_matches(&cap, &ref_cap) {
        return cap;
    }
    match ref_cap {
        RibbonCap::Flat => RibbonCap::Flat,
        RibbonCap::Round { bulge } => RibbonCap::Round { bulge },
        RibbonCap::Pointed { tip_ext } => RibbonCap::Pointed { tip_ext },
        RibbonCap::Custom(rc) => {
            if let RibbonCap::Custom(mc) = cap {
                let pts = [mc.p1, mc.p2, mc.p3];
                let last_idx = (mc.count as usize).clamp(1, 3) - 1;
                let pick = |i: usize| pts[i.min(last_idx)];
                RibbonCap::Custom(CustomCap {
                    p1: pick(0),
                    p2: pick(1),
                    p3: pick(2),
                    count: rc.count,
                })
            } else {
                let delta = master_anchor - ref_anchor;
                RibbonCap::Custom(CustomCap {
                    p1: rc.p1 + delta,
                    p2: rc.p2 + delta,
                    p3: rc.p3 + delta,
                    count: rc.count,
                })
            }
        }
    }
}

/// Same as [`build_ribbon_synced`], but first resamples any master whose sample count differs from
/// `default_idx` and coerces mismatched cap variants so multi-box component masters
/// (`CWDT`/`CHGT`/`DENS`) stay topology-synchronized.
pub fn build_ribbon_synced_resampled(
    master_samples: &[Vec<RibbonSample>],
    start_caps: &[RibbonCap],
    end_caps: &[RibbonCap],
    default_idx: usize,
) -> Vec<BezPath> {
    let m_count = master_samples.len();
    if m_count == 0 {
        return Vec::new();
    }
    let ref_idx = default_idx.min(m_count - 1);
    let ref_len = master_samples[ref_idx].len();
    if ref_len < 2 || start_caps.len() != m_count || end_caps.len() != m_count {
        return build_ribbon_synced(master_samples, start_caps, end_caps, default_idx);
    }
    let ref_start_cap = start_caps[ref_idx];
    let ref_end_cap = end_caps[ref_idx];
    let caps_ok = (0..m_count).all(|m| {
        ribbon_cap_matches(&start_caps[m], &ref_start_cap)
            && ribbon_cap_matches(&end_caps[m], &ref_end_cap)
    });
    let lens_ok = master_samples.iter().all(|s| s.len() == ref_len);
    if lens_ok && caps_ok {
        return build_ribbon_synced(master_samples, start_caps, end_caps, default_idx);
    }

    let ref_start_pt = master_samples[ref_idx][0].pos;
    let ref_end_pt = master_samples[ref_idx][ref_len - 1].pos;
    let resampled: Vec<Vec<RibbonSample>> = master_samples
        .iter()
        .enumerate()
        .map(|(m, s)| {
            if m == ref_idx || s.len() == ref_len || s.len() < 2 {
                s.clone()
            } else {
                resample_ribbon_samples(s, ref_len)
            }
        })
        .collect();
    let coerced_start: Vec<RibbonCap> = (0..m_count)
        .map(|m| {
            let anchor = resampled[m].first().map(|s| s.pos).unwrap_or(ref_start_pt);
            coerce_cap_to_ref(start_caps[m], ref_start_cap, anchor, ref_start_pt)
        })
        .collect();
    let coerced_end: Vec<RibbonCap> = (0..m_count)
        .map(|m| {
            let anchor = resampled[m].last().map(|s| s.pos).unwrap_or(ref_end_pt);
            coerce_cap_to_ref(end_caps[m], ref_end_cap, anchor, ref_end_pt)
        })
        .collect();
    build_ribbon_synced(&resampled, &coerced_start, &coerced_end, default_idx)
}

#[inline]
pub fn unit_or_default(v: Vec2, default: Vec2) -> Vec2 {
    let l = v.hypot();
    if l < 1e-9 { default } else { v / l }
}
