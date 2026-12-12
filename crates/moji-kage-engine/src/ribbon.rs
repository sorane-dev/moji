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

/// Emit a smooth Catmull-Rom cubic spline through `pts` using `path.curve_to`.
fn append_smooth_polyline(path: &mut BezPath, pts: &[Point]) {
    let n = pts.len();
    if n < 2 {
        return;
    }
    if n == 2 {
        path.line_to(pts[1]);
        return;
    }

    let mut dirs = vec![Vec2::ZERO; n];
    for i in 0..n {
        let d = if i == 0 {
            pts[1] - pts[0]
        } else if i + 1 == n {
            pts[n - 1] - pts[n - 2]
        } else {
            pts[i + 1] - pts[i - 1]
        };
        let len = d.hypot();
        dirs[i] = if len > 1e-9 { d / len } else { Vec2::ZERO };
    }

    for i in 0..n - 1 {
        let p0 = pts[i];
        let p1 = pts[i + 1];
        let chord = (p1 - p0).hypot();
        if chord < 1e-6 {
            continue;
        }
        let handle = chord / 3.0;
        let c1 = if dirs[i].hypot2() > 0.5 {
            p0 + dirs[i] * handle
        } else {
            p0.lerp(p1, 1.0 / 3.0)
        };
        let c2 = if dirs[i + 1].hypot2() > 0.5 {
            p1 - dirs[i + 1] * handle
        } else {
            p0.lerp(p1, 2.0 / 3.0)
        };
        path.curve_to(c1, c2, p1);
    }
}

/// Build a closed, positive-winding variable-width Bezier ribbon from centerline samples.
pub fn build_ribbon(
    samples: &[RibbonSample],
    start_cap: RibbonCap,
    end_cap: RibbonCap,
) -> BezPath {
    let mut path = BezPath::new();
    if samples.len() < 2 {
        return path;
    }

    let mut top_pts = Vec::with_capacity(samples.len());
    let mut bot_pts = Vec::with_capacity(samples.len());

    for s in samples {
        if !s.pos.x.is_finite()
            || !s.pos.y.is_finite()
            || !s.top_w.is_finite()
            || !s.bot_w.is_finite()
        {
            return path;
        }
        let n_top = top_normal(s.tangent);
        top_pts.push(s.pos + n_top * s.top_w.max(0.05));
        bot_pts.push(s.pos - n_top * s.bot_w.max(0.05));
    }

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
            path.curve_to(p_top + t * (w * bulge * k), mid + top_normal(t) * (w * k), mid);
            path.curve_to(mid - top_normal(t) * (w * k), p_bot + t * (w * bulge * k), p_bot);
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
            path.curve_to(p_bot + t * (w * bulge * k), mid - top_normal(-t) * (w * k), mid);
            path.curve_to(mid + top_normal(-t) * (w * k), p_top + t * (w * bulge * k), p_top);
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
