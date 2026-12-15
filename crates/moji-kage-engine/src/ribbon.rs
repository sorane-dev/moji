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
