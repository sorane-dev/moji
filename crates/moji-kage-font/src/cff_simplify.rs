use kurbo::{BezPath, PathEl, Point, Vec2};

use crate::cff::{IPoint, QuantContour, QuantSeg};
use crate::cff_subr::t2_int_len;

#[derive(Debug, Clone, Copy)]
enum EmSeg {
    Line {
        p0: Point,
        p1: Point,
    },
    Cubic {
        p0: Point,
        c1: Point,
        c2: Point,
        p3: Point,
    },
}

impl EmSeg {
    #[inline]
    fn p0(&self) -> Point {
        match *self {
            Self::Line { p0, .. } => p0,
            Self::Cubic { p0, .. } => p0,
        }
    }

    #[inline]
    fn end(&self) -> Point {
        match *self {
            Self::Line { p1, .. } => p1,
            Self::Cubic { p3, .. } => p3,
        }
    }

    #[inline]
    fn set_p0(&mut self, new_p0: Point) {
        match self {
            Self::Line { p0, .. } => *p0 = new_p0,
            Self::Cubic { p0, .. } => *p0 = new_p0,
        }
    }

    #[inline]
    fn is_micro(&self, min_len: f64) -> bool {
        match *self {
            Self::Line { p0, p1 } => (p1 - p0).hypot() < min_len,
            Self::Cubic { p0, c1, c2, p3 } => {
                (c1 - p0).hypot() + (c2 - c1).hypot() + (p3 - c2).hypot() < min_len
            }
        }
    }
}

fn path_to_em_segs(sub: &BezPath) -> Vec<EmSeg> {
    let mut segs = Vec::new();
    let mut start = Point::ZERO;
    let mut cur = Point::ZERO;
    let mut has_start = false;

    for el in sub.elements() {
        match *el {
            PathEl::MoveTo(p) => {
                start = p;
                cur = p;
                has_start = true;
            }
            PathEl::LineTo(p) => {
                if !has_start {
                    start = p;
                    has_start = true;
                } else {
                    segs.push(EmSeg::Line { p0: cur, p1: p });
                }
                cur = p;
            }
            PathEl::QuadTo(q1, q2) => {
                if !has_start {
                    start = q2;
                    has_start = true;
                } else {
                    let c1 = cur + (2.0 / 3.0) * (q1 - cur);
                    let c2 = q2 + (2.0 / 3.0) * (q1 - q2);
                    segs.push(EmSeg::Cubic {
                        p0: cur,
                        c1,
                        c2,
                        p3: q2,
                    });
                }
                cur = q2;
            }
            PathEl::CurveTo(c1, c2, p3) => {
                if !has_start {
                    start = p3;
                    has_start = true;
                } else {
                    segs.push(EmSeg::Cubic {
                        p0: cur,
                        c1,
                        c2,
                        p3,
                    });
                }
                cur = p3;
            }
            PathEl::ClosePath => {
                if has_start && (cur - start).hypot() >= 1e-6 {
                    segs.push(EmSeg::Line { p0: cur, p1: start });
                    cur = start;
                }
            }
        }
    }

    if has_start && !segs.is_empty() && (segs.last().unwrap().end() - start).hypot() >= 1e-6 {
        segs.push(EmSeg::Line {
            p0: segs.last().unwrap().end(),
            p1: start,
        });
    }

    segs
}

fn drop_micro_segments(segs: &mut Vec<EmSeg>, min_len: f64) {
    let mut changed = true;
    while changed && segs.len() > 3 {
        changed = false;
        let mut i = 0usize;
        while i < segs.len() && segs.len() > 3 {
            if segs[i].is_micro(min_len) {
                let keep_p0 = segs[i].p0();
                segs.remove(i);
                let next_idx = if i < segs.len() { i } else { 0 };
                segs[next_idx].set_p0(keep_p0);
                changed = true;
            } else {
                i += 1;
            }
        }
    }
}

fn flatten_flat_cubics(segs: &mut [EmSeg], flat_tol: f64) {
    for seg in segs.iter_mut() {
        if let EmSeg::Cubic { p0, c1, c2, p3 } = *seg {
            let chord = p3 - p0;
            let l2 = chord.hypot2();
            if l2 < 1e-8 {
                continue;
            }
            let l = l2.sqrt();
            let t1 = (c1 - p0).dot(chord) / l2;
            let t2 = (c2 - p0).dot(chord) / l2;
            if (-0.05..=1.05).contains(&t1) && (-0.05..=1.05).contains(&t2) {
                let d1 = (c1 - p0).cross(chord).abs() / l;
                let d2 = (c2 - p0).cross(chord).abs() / l;
                if 0.75 * d1.max(d2) <= flat_tol {
                    *seg = EmSeg::Line { p0, p1: p3 };
                }
            }
        }
    }
}

#[inline]
fn is_protected_h(d: Vec2, s: f64) -> bool {
    d.y.abs() <= 0.25 * s && d.x.abs() >= 10.0 * s
}

#[inline]
fn is_protected_v(d: Vec2, s: f64) -> bool {
    d.x.abs() <= 0.25 * s && d.y.abs() >= 10.0 * s
}

fn can_merge_line_chain(pts: &[Point], s: f64, line_tol: f64) -> bool {
    if pts.len() < 3 {
        return false;
    }
    let p_start = pts[0];
    let p_end = *pts.last().unwrap();
    let d_merged = p_end - p_start;
    let l_merged = d_merged.hypot();
    if l_merged < 1e-6 {
        return false;
    }

    let mut any_prot_h = false;
    let mut any_prot_v = false;
    for w in pts.windows(2) {
        let d = w[1] - w[0];
        if is_protected_h(d, s) {
            any_prot_h = true;
        }
        if is_protected_v(d, s) {
            any_prot_v = true;
        }
    }

    if any_prot_h && any_prot_v {
        return false;
    }

    if any_prot_h {
        if d_merged.y.abs() > 0.25 * s || d_merged.x.abs() < 1e-6 {
            return false;
        }
        for w in pts.windows(2) {
            let d = w[1] - w[0];
            if d.y.abs() > 0.25 * s || d.x * d_merged.x <= 0.0 {
                return false;
            }
        }
    } else if any_prot_v {
        if d_merged.x.abs() > 0.25 * s || d_merged.y.abs() < 1e-6 {
            return false;
        }
        for w in pts.windows(2) {
            let d = w[1] - w[0];
            if d.x.abs() > 0.25 * s || d.y * d_merged.y <= 0.0 {
                return false;
            }
        }
    } else {
        let u_merged = d_merged / l_merged;
        for w in pts.windows(2) {
            let d = w[1] - w[0];
            let l = d.hypot();
            if l > 1e-6 && (d / l).dot(u_merged) < 0.996 {
                return false;
            }
        }
    }

    for &p in &pts[1..pts.len() - 1] {
        let perp = (p - p_start).cross(d_merged).abs() / l_merged;
        if perp > line_tol {
            return false;
        }
    }
    true
}

fn merge_collinear_lines(segs: &mut Vec<EmSeg>, s: f64, line_tol: f64) {
    if segs.len() <= 3 {
        return;
    }

    // Rotate so index 0 is not mid-mergeable-line-run if any break exists.
    let n = segs.len();
    let mut rot_idx = None;
    for i in 0..n {
        let prev = segs[(i + n - 1) % n];
        let cur = segs[i];
        match (prev, cur) {
            (EmSeg::Line { p0: a, p1: b }, EmSeg::Line { p1: c, .. }) => {
                if !can_merge_line_chain(&[a, b, c], s, line_tol) {
                    rot_idx = Some(i);
                    break;
                }
            }
            _ => {
                rot_idx = Some(i);
                break;
            }
        }
    }
    if let Some(r) = rot_idx
        && r > 0
    {
        segs.rotate_left(r);
    }

    let mut out = Vec::with_capacity(segs.len());
    let mut i = 0usize;
    while i < segs.len() {
        if let EmSeg::Line { p0, p1 } = segs[i] {
            let mut chain_pts = vec![p0, p1];
            let mut j = i + 1;
            while j < segs.len() {
                if let EmSeg::Line { p1: next_end, .. } = segs[j] {
                    chain_pts.push(next_end);
                    if can_merge_line_chain(&chain_pts, s, line_tol) {
                        j += 1;
                    } else {
                        chain_pts.pop();
                        break;
                    }
                } else {
                    break;
                }
            }
            out.push(EmSeg::Line {
                p0: chain_pts[0],
                p1: *chain_pts.last().unwrap(),
            });
            i = j;
        } else {
            out.push(segs[i]);
            i += 1;
        }
    }
    if out.len() >= 3 {
        *segs = out;
    }
}

#[inline]
fn cubic_unit_tangents(p0: Point, c1: Point, c2: Point, p3: Point) -> Option<(Vec2, Vec2)> {
    let v0 = if (c1 - p0).hypot2() >= 1e-8 {
        c1 - p0
    } else if (c2 - p0).hypot2() >= 1e-8 {
        c2 - p0
    } else {
        p3 - p0
    };
    let v1 = if (p3 - c2).hypot2() >= 1e-8 {
        p3 - c2
    } else if (p3 - c1).hypot2() >= 1e-8 {
        p3 - c1
    } else {
        p3 - p0
    };
    let l0 = v0.hypot();
    let l1 = v1.hypot();
    if l0 < 1e-6 || l1 < 1e-6 {
        return None;
    }
    Some((v0 / l0, v1 / l1))
}

#[inline]
fn eval_cubic(p0: Point, c1: Point, c2: Point, p3: Point, t: f64) -> Point {
    let mt = 1.0 - t;
    let mt2 = mt * mt;
    let t2 = t * t;
    let a = mt2 * mt;
    let b = 3.0 * mt2 * t;
    let c = 3.0 * mt * t2;
    let d = t2 * t;
    Point::new(
        a * p0.x + b * c1.x + c * c2.x + d * p3.x,
        a * p0.y + b * c1.y + c * c2.y + d * p3.y,
    )
}

#[inline]
fn eval_cubic_derivs(p0: Point, c1: Point, c2: Point, p3: Point, t: f64) -> (Vec2, Vec2) {
    let mt = 1.0 - t;
    let d1 = p0.to_vec2() * (-3.0 * mt * mt)
        + c1.to_vec2() * (3.0 * mt * mt - 6.0 * mt * t)
        + c2.to_vec2() * (6.0 * mt * t - 3.0 * t * t)
        + p3.to_vec2() * (3.0 * t * t);
    let d2 = p0.to_vec2() * (6.0 * mt)
        + c1.to_vec2() * (-12.0 * mt + 6.0 * t)
        + c2.to_vec2() * (6.0 * mt - 12.0 * t)
        + p3.to_vec2() * (6.0 * t);
    (d1, d2)
}

fn cubic_exact_bbox(p0: Point, c1: Point, c2: Point, p3: Point) -> [f64; 4] {
    let mut min_x = p0.x.min(p3.x);
    let mut max_x = p0.x.max(p3.x);
    let mut min_y = p0.y.min(p3.y);
    let mut max_y = p0.y.max(p3.y);

    let check_axis = |v0: f64, v1: f64, v2: f64, v3: f64, mn: &mut f64, mx: &mut f64| {
        // Derivative of cubic is 3 * (a t^2 + 2 b t + c)
        let a = -v0 + 3.0 * v1 - 3.0 * v2 + v3;
        let b = 2.0 * (v0 - 2.0 * v1 + v2);
        let c = v1 - v0;
        if a.abs() < 1e-12 {
            if b.abs() > 1e-12 {
                let t = -c / b;
                if t > 0.0 && t < 1.0 {
                    let mt = 1.0 - t;
                    let val =
                        mt * mt * mt * v0 + 3.0 * mt * mt * t * v1 + 3.0 * mt * t * t * v2 + t * t * t * v3;
                    *mn = (*mn).min(val);
                    *mx = (*mx).max(val);
                }
            }
        } else {
            let disc = b * b - 4.0 * a * c;
            if disc >= 0.0 {
                let sq = disc.sqrt();
                for t in [(-b + sq) / (2.0 * a), (-b - sq) / (2.0 * a)] {
                    if t > 0.0 && t < 1.0 {
                        let mt = 1.0 - t;
                        let val = mt * mt * mt * v0
                            + 3.0 * mt * mt * t * v1
                            + 3.0 * mt * t * t * v2
                            + t * t * t * v3;
                        *mn = (*mn).min(val);
                        *mx = (*mx).max(val);
                    }
                }
            }
        }
    };
    check_axis(p0.x, c1.x, c2.x, p3.x, &mut min_x, &mut max_x);
    check_axis(p0.y, c1.y, c2.y, p3.y, &mut min_y, &mut max_y);
    [min_x, min_y, max_x, max_y]
}

fn solve_hermite_handles(
    q0: Point,
    q3: Point,
    t0: Vec2,
    t3: Vec2,
    samples: &[(Point, f64)],
    arc_len: f64,
) -> Option<(Point, Point)> {
    let mut a11 = 0.0;
    let mut a12 = 0.0;
    let mut a22 = 0.0;
    let mut rhs1 = 0.0;
    let mut rhs2 = 0.0;

    for &(pk, u) in samples {
        let mt = 1.0 - u;
        let mt2 = mt * mt;
        let u2 = u * u;
        let b0 = mt2 * mt;
        let b1 = 3.0 * mt2 * u;
        let b2 = 3.0 * mt * u2;
        let b3 = u2 * u;

        let base = Point::new(
            (b0 + b1) * q0.x + (b2 + b3) * q3.x,
            (b0 + b1) * q0.y + (b2 + b3) * q3.y,
        );
        let r = pk - base;
        let v1 = t0 * b1;
        let v2 = -t3 * b2;

        a11 += v1.dot(v1);
        a12 += v1.dot(v2);
        a22 += v2.dot(v2);
        rhs1 += v1.dot(r);
        rhs2 += v2.dot(r);
    }

    let det = a11 * a22 - a12 * a12;
    if det.abs() <= 1e-9 || !det.is_finite() {
        return None;
    }
    let alpha = (rhs1 * a22 - rhs2 * a12) / det;
    let beta = (a11 * rhs2 - a12 * rhs1) / det;
    if !alpha.is_finite()
        || !beta.is_finite()
        || alpha <= 0.0
        || beta <= 0.0
        || alpha > 1.5 * arc_len
        || beta > 1.5 * arc_len
    {
        return None;
    }
    Some((q0 + t0 * alpha, q3 - t3 * beta))
}

fn fit_hermite_cubic_chain(chain: &[EmSeg], curve_tol: f64, s: f64) -> Option<EmSeg> {
    if chain.len() < 2 {
        return None;
    }
    let EmSeg::Cubic {
        p0: q0,
        c1: fc1,
        c2: fc2,
        p3: fp3,
    } = chain[0]
    else {
        return None;
    };
    let EmSeg::Cubic {
        p0: lp0,
        c1: lc1,
        c2: lc2,
        p3: q3,
    } = *chain.last().unwrap()
    else {
        return None;
    };

    let (t0, _) = cubic_unit_tangents(q0, fc1, fc2, fp3)?;
    let (_, t3) = cubic_unit_tangents(lp0, lc1, lc2, q3)?;

    // Sample interior points + compute cumulative chord arc length.
    let mut dense_pts: Vec<Point> = Vec::with_capacity(chain.len() * 8 + 1);
    let mut seg_arc_lens = Vec::with_capacity(chain.len());
    let mut total_arc = 0.0;
    let mut orig_bbox = [q0.x, q0.y, q0.x, q0.y];

    for seg in chain {
        let EmSeg::Cubic { p0, c1, c2, p3 } = *seg else {
            return None;
        };
        let bb = cubic_exact_bbox(p0, c1, c2, p3);
        orig_bbox[0] = orig_bbox[0].min(bb[0]);
        orig_bbox[1] = orig_bbox[1].min(bb[1]);
        orig_bbox[2] = orig_bbox[2].max(bb[2]);
        orig_bbox[3] = orig_bbox[3].max(bb[3]);

        let mut seg_len = 0.0;
        let mut prev = p0;
        for step in 1..=8 {
            let t = f64::from(step) / 8.0;
            let pt = eval_cubic(p0, c1, c2, p3, t);
            seg_len += (pt - prev).hypot();
            dense_pts.push(pt);
            prev = pt;
        }
        seg_arc_lens.push(seg_len);
        total_arc += seg_len;
    }
    if total_arc < 1e-4 {
        return None;
    }

    // Build fit sample list (4 interior samples per cubic).
    let mut fit_samples: Vec<(Point, f64)> = Vec::with_capacity(chain.len() * 4);
    let mut eval_samples: Vec<(Point, f64)> = Vec::with_capacity(dense_pts.len());
    let mut cum = 0.0;
    let mut dense_idx = 0usize;
    for (idx, seg) in chain.iter().enumerate() {
        let EmSeg::Cubic { p0, c1, c2, p3 } = *seg else {
            return None;
        };
        let sl = seg_arc_lens[idx];
        for step in 1..=8 {
            let pt = dense_pts[dense_idx];
            dense_idx += 1;
            let u = ((cum + sl * (f64::from(step) / 8.0)) / total_arc).clamp(0.0, 1.0);
            eval_samples.push((pt, u));
        }
        for step in 1..=4 {
            let t = f64::from(step) / 5.0;
            let pt = eval_cubic(p0, c1, c2, p3, t);
            let u = ((cum + sl * t) / total_arc).clamp(0.0, 1.0);
            fit_samples.push((pt, u));
        }
        cum += sl;
    }

    let (mut q1, mut q2) = solve_hermite_handles(q0, q3, t0, t3, &fit_samples, total_arc)?;

    // 1 Newton-Raphson parameter refinement step on fit_samples & re-solve if it improves error.
    let mut refined = Vec::with_capacity(fit_samples.len());
    for &(pk, u) in &fit_samples {
        let d = eval_cubic(q0, q1, q2, q3, u) - pk;
        let (qp, qpp) = eval_cubic_derivs(q0, q1, q2, q3, u);
        let denom = qp.dot(qp) + d.dot(qpp);
        let u_new = if denom.abs() > 1e-9 {
            (u - d.dot(qp) / denom).clamp(0.0, 1.0)
        } else {
            u
        };
        refined.push((pk, u_new));
    }

    let check_candidate = |c1: Point, c2: Point| -> Option<f64> {
        let bb = cubic_exact_bbox(q0, c1, c2, q3);
        let bb_tol = 1.4 * s;
        if (bb[0] - orig_bbox[0]).abs() > bb_tol
            || (bb[1] - orig_bbox[1]).abs() > bb_tol
            || (bb[2] - orig_bbox[2]).abs() > bb_tol
            || (bb[3] - orig_bbox[3]).abs() > bb_tol
        {
            return None;
        }
        let mut max_err = 0.0f64;
        for &(pk, u_init) in &eval_samples {
            let mut u = u_init;
            for _ in 0..2 {
                let d = eval_cubic(q0, c1, c2, q3, u) - pk;
                let (qp, qpp) = eval_cubic_derivs(q0, c1, c2, q3, u);
                let denom = qp.dot(qp) + d.dot(qpp);
                if denom.abs() > 1e-9 {
                    u = (u - d.dot(qp) / denom).clamp(0.0, 1.0);
                }
            }
            let err = (eval_cubic(q0, c1, c2, q3, u) - pk).hypot();
            if !err.is_finite() || err > curve_tol {
                return None;
            }
            max_err = max_err.max(err);
        }
        Some(max_err)
    };

    let err1 = check_candidate(q1, q2);
    if let Some((rq1, rq2)) = solve_hermite_handles(q0, q3, t0, t3, &refined, total_arc)
        && let Some(err2) = check_candidate(rq1, rq2)
        && err1.is_none_or(|e1| err2 < e1)
    {
        q1 = rq1;
        q2 = rq2;
        return Some(EmSeg::Cubic {
            p0: q0,
            c1: q1,
            c2: q2,
            p3: q3,
        });
    }

    err1.map(|_| EmSeg::Cubic {
        p0: q0,
        c1: q1,
        c2: q2,
        p3: q3,
    })
}

#[inline]
fn is_g1_pair(a: EmSeg, b: EmSeg) -> bool {
    match (a, b) {
        (
            EmSeg::Cubic {
                p0: ap0,
                c1: ac1,
                c2: ac2,
                p3: ap3,
            },
            EmSeg::Cubic {
                p0: bp0,
                c1: bc1,
                c2: bc2,
                p3: bp3,
            },
        ) => {
            let Some((_, ta)) = cubic_unit_tangents(ap0, ac1, ac2, ap3) else {
                return false;
            };
            let Some((tb, _)) = cubic_unit_tangents(bp0, bc1, bc2, bp3) else {
                return false;
            };
            ta.dot(tb) >= 0.98
        }
        _ => false,
    }
}

#[inline]
fn is_em_cubic_flat(p0: Point, c1: Point, c2: Point, p3: Point, flat_tol: f64) -> bool {
    let chord = p3 - p0;
    let l2 = chord.hypot2();
    if l2 < 1e-8 {
        return false;
    }
    let l = l2.sqrt();
    let t1 = (c1 - p0).dot(chord) / l2;
    let t2 = (c2 - p0).dot(chord) / l2;
    if (-0.05..=1.05).contains(&t1) && (-0.05..=1.05).contains(&t2) {
        let d1 = (c1 - p0).cross(chord).abs() / l;
        let d2 = (c2 - p0).cross(chord).abs() / l;
        return 0.75 * d1.max(d2) <= flat_tol;
    }
    false
}

#[inline]
fn is_quant_cubic_flat(cur: crate::cff::IPoint, c1: crate::cff::IPoint, c2: crate::cff::IPoint, p3: crate::cff::IPoint) -> bool {
    let chord_x = i64::from(p3.x) - i64::from(cur.x);
    let chord_y = i64::from(p3.y) - i64::from(cur.y);
    let l2 = chord_x * chord_x + chord_y * chord_y;
    if l2 <= 0 {
        return false;
    }
    let l2f = l2 as f64;
    let lf = l2f.sqrt();
    let v1x = (i64::from(c1.x) - i64::from(cur.x)) as f64;
    let v1y = (i64::from(c1.y) - i64::from(cur.y)) as f64;
    let v2x = (i64::from(c2.x) - i64::from(cur.x)) as f64;
    let v2y = (i64::from(c2.y) - i64::from(cur.y)) as f64;
    let cx = chord_x as f64;
    let cy = chord_y as f64;
    let t1 = (v1x * cx + v1y * cy) / l2f;
    let t2 = (v2x * cx + v2y * cy) / l2f;
    if (-0.05..=1.05).contains(&t1) && (-0.05..=1.05).contains(&t2) {
        let d1 = (v1x * cy - v1y * cx).abs() / lf;
        let d2 = (v2x * cy - v2y * cx).abs() / lf;
        return 0.75 * d1.max(d2) <= 0.35;
    }
    false
}

fn merge_g1_cubic_chains(segs: &mut Vec<EmSeg>, curve_tol: f64, s: f64) {
    if segs.len() < 3 {
        return;
    }

    let n = segs.len();
    for i in 0..n {
        let prev = segs[(i + n - 1) % n];
        let cur = segs[i];
        if !is_g1_pair(prev, cur) {
            if i > 0 {
                segs.rotate_left(i);
            }
            break;
        }
    }

    let mut out = Vec::with_capacity(segs.len());
    let mut i = 0usize;
    while i < segs.len() {
        if !matches!(segs[i], EmSeg::Cubic { .. }) {
            out.push(segs[i]);
            i += 1;
            continue;
        }
        let mut run_end = i;
        while run_end + 1 < segs.len() && is_g1_pair(segs[run_end], segs[run_end + 1]) {
            run_end += 1;
        }
        let mut cur = i;
        while cur <= run_end {
            let mut best_j = cur;
            let mut best_seg = segs[cur];
            let max_j = (cur + 15).min(run_end);
            for j in (cur + 1)..=max_j {
                if let Some(fitted) = fit_hermite_cubic_chain(&segs[cur..=j], curve_tol, s) {
                    best_j = j;
                    best_seg = fitted;
                } else {
                    break;
                }
            }
            out.push(best_seg);
            cur = best_j + 1;
        }
        i = run_end + 1;
    }

    if out.len() >= 2 {
        *segs = out;
    }
}

fn collapse_em_hairpins(segs: &mut Vec<EmSeg>, upem: u16) {
    if segs.len() < 3 {
        return;
    }
    let s = f64::from(upem.max(1)) / 1000.0;
    let max_hairpin = (f64::from(upem) / 40.0).max(12.0);
    let max_iters = segs.len() + 2;

    for _ in 0..max_iters {
        let k = segs.len();
        if k < 3 {
            break;
        }
        let mut changed = false;
        for i in 0..k {
            let prev = (i + k - 1) % k;
            let (
                EmSeg::Line { p0: a, p1: b },
                EmSeg::Line { p1: c, .. },
            ) = (segs[prev], segs[i])
            else {
                continue;
            };
            let u = b - a;
            let v = c - b;
            let lu = u.hypot();
            let lv = v.hypot();
            if lu < 1e-6 {
                segs.remove(prev);
                let next_idx = if prev < segs.len() { prev } else { 0 };
                segs[next_idx].set_p0(a);
                changed = true;
                break;
            }
            if lv < 1e-6 {
                segs.remove(i);
                let next_idx = if i < segs.len() { i } else { 0 };
                segs[next_idx].set_p0(b);
                changed = true;
                break;
            }
            if u.dot(v) >= 0.0 {
                continue;
            }
            let min_len = lu.min(lv);
            if min_len > max_hairpin {
                continue;
            }
            if (c - a).hypot() < 1e-4 && k >= 4 {
                let hi = prev.max(i);
                let lo = prev.min(i);
                segs.remove(hi);
                segs.remove(lo);
                let next_idx = if i == 0 || prev >= segs.len() { 0 } else { prev };
                segs[next_idx].set_p0(a);
                changed = true;
                break;
            }
            let max_len = lu.max(lv);
            let cos_a = u.dot(v) / (lu * lv);
            let perp = u.cross(v).abs() / max_len;
            if cos_a < -0.9985 && perp <= 1.2 * s && k >= 4 && (c - a).hypot() >= 1e-6 {
                if prev < i {
                    segs[prev] = EmSeg::Line { p0: a, p1: c };
                    segs.remove(i);
                } else {
                    segs[prev] = EmSeg::Line { p0: a, p1: c };
                    segs.remove(0);
                }
                changed = true;
                break;
            }
        }
        if !changed {
            break;
        }
    }
}

/// Simplify a single closed EM-space subpath (already PostScript-wound: CCW outer / CW hole)
/// prior to `i16` quantization and Type 2 hinting/encoding.
pub(crate) fn simplify_em_subpath(sub: &BezPath, upem: u16) -> BezPath {
    let mut segs = path_to_em_segs(sub);
    if segs.len() < 3 {
        return sub.clone();
    }

    let s = f64::from(upem.max(1)) / 1000.0;
    let min_len = 0.6 * s;
    let flat_tol = 0.65 * s;
    let line_tol = 0.50 * s;
    let curve_tol = 1.15 * s;

    drop_micro_segments(&mut segs, min_len);
    merge_g1_cubic_chains(&mut segs, curve_tol, s);
    flatten_flat_cubics(&mut segs, flat_tol);
    merge_collinear_lines(&mut segs, s, line_tol);
    collapse_em_hairpins(&mut segs, upem);
    merge_g1_cubic_chains(&mut segs, curve_tol, s);
    flatten_flat_cubics(&mut segs, flat_tol);
    merge_collinear_lines(&mut segs, s, line_tol);
    collapse_em_hairpins(&mut segs, upem);

    if segs.len() < 2 {
        return sub.clone();
    }

    let mut out = BezPath::new();
    out.move_to(segs[0].p0());
    for (idx, seg) in segs.iter().enumerate() {
        let is_last = idx + 1 == segs.len();
        match *seg {
            EmSeg::Line { p1, .. } => {
                if !is_last || (p1 - segs[0].p0()).hypot() >= 1e-6 {
                    out.line_to(p1);
                }
            }
            EmSeg::Cubic { c1, c2, p3, .. } => {
                out.curve_to(c1, c2, p3);
            }
        }
    }
    out.close_path();
    out
}

fn paths_to_em_segs_synced(subs: &[BezPath]) -> Option<Vec<Vec<EmSeg>>> {
    let m_count = subs.len();
    if m_count == 0 {
        return None;
    }
    let ref_els = subs[0].elements();
    let el_len = ref_els.len();
    if subs.iter().any(|s| s.elements().len() != el_len) {
        return None;
    }

    let mut segs_by_m: Vec<Vec<EmSeg>> = vec![Vec::new(); m_count];
    let mut starts = vec![Point::ZERO; m_count];
    let mut curs = vec![Point::ZERO; m_count];
    let mut has_start = false;

    for (idx, &ref_el) in ref_els.iter().enumerate() {
        match ref_el {
            PathEl::MoveTo(_) => {
                for m in 0..m_count {
                    let PathEl::MoveTo(p) = subs[m].elements()[idx] else {
                        return None;
                    };
                    starts[m] = p;
                    curs[m] = p;
                }
                has_start = true;
            }
            PathEl::LineTo(_) => {
                let mut pts = Vec::with_capacity(m_count);
                for sub in subs {
                    let PathEl::LineTo(p) = sub.elements()[idx] else {
                        return None;
                    };
                    pts.push(p);
                }
                if !has_start {
                    starts.copy_from_slice(&pts);
                    has_start = true;
                } else {
                    for m in 0..m_count {
                        segs_by_m[m].push(EmSeg::Line {
                            p0: curs[m],
                            p1: pts[m],
                        });
                    }
                }
                curs.copy_from_slice(&pts);
            }
            PathEl::QuadTo(..) => {
                let mut qpts = Vec::with_capacity(m_count);
                for sub in subs {
                    let PathEl::QuadTo(q1, q2) = sub.elements()[idx] else {
                        return None;
                    };
                    qpts.push((q1, q2));
                }
                if !has_start {
                    for m in 0..m_count {
                        starts[m] = qpts[m].1;
                        curs[m] = qpts[m].1;
                    }
                    has_start = true;
                } else {
                    for m in 0..m_count {
                        let (q1, q2) = qpts[m];
                        let cur = curs[m];
                        let c1 = cur + (2.0 / 3.0) * (q1 - cur);
                        let c2 = q2 + (2.0 / 3.0) * (q1 - q2);
                        segs_by_m[m].push(EmSeg::Cubic {
                            p0: cur,
                            c1,
                            c2,
                            p3: q2,
                        });
                        curs[m] = q2;
                    }
                }
            }
            PathEl::CurveTo(..) => {
                let mut cpts = Vec::with_capacity(m_count);
                for sub in subs {
                    let PathEl::CurveTo(c1, c2, p3) = sub.elements()[idx] else {
                        return None;
                    };
                    cpts.push((c1, c2, p3));
                }
                if !has_start {
                    for m in 0..m_count {
                        starts[m] = cpts[m].2;
                        curs[m] = cpts[m].2;
                    }
                    has_start = true;
                } else {
                    for m in 0..m_count {
                        let (c1, c2, p3) = cpts[m];
                        segs_by_m[m].push(EmSeg::Cubic {
                            p0: curs[m],
                            c1,
                            c2,
                            p3,
                        });
                        curs[m] = p3;
                    }
                }
            }
            PathEl::ClosePath => {
                for sub in subs {
                    if !matches!(sub.elements()[idx], PathEl::ClosePath) {
                        return None;
                    }
                }
                if has_start && (0..m_count).any(|m| (curs[m] - starts[m]).hypot() >= 1e-6) {
                    for m in 0..m_count {
                        segs_by_m[m].push(EmSeg::Line {
                            p0: curs[m],
                            p1: starts[m],
                        });
                        curs[m] = starts[m];
                    }
                }
            }
        }
    }

    if has_start
        && !segs_by_m[0].is_empty()
        && (0..m_count).any(|m| (segs_by_m[m].last().unwrap().end() - starts[m]).hypot() >= 1e-6)
    {
        for m in 0..m_count {
            let last_end = segs_by_m[m].last().unwrap().end();
            segs_by_m[m].push(EmSeg::Line {
                p0: last_end,
                p1: starts[m],
            });
        }
    }

    Some(segs_by_m)
}

fn drop_micro_segments_synced(segs_by_m: &mut [Vec<EmSeg>], min_len: f64) {
    let m_count = segs_by_m.len();
    let mut changed = true;
    while changed && segs_by_m[0].len() > 3 {
        changed = false;
        let mut i = 0usize;
        while i < segs_by_m[0].len() && segs_by_m[0].len() > 3 {
            if (0..m_count).all(|m| segs_by_m[m][i].is_micro(min_len)) {
                let next_idx_after = if i + 1 < segs_by_m[0].len() { i } else { 0 };
                for segs in segs_by_m.iter_mut() {
                    let keep_p0 = segs[i].p0();
                    segs.remove(i);
                    segs[next_idx_after].set_p0(keep_p0);
                }
                changed = true;
            } else {
                i += 1;
            }
        }
    }
}

fn flatten_flat_cubics_synced(segs_by_m: &mut [Vec<EmSeg>], flat_tol: f64) {
    let m_count = segs_by_m.len();
    let n = segs_by_m[0].len();
    for i in 0..n {
        let all_flat = (0..m_count).all(|m| {
            matches!(
                segs_by_m[m][i],
                EmSeg::Cubic { p0, c1, c2, p3 } if is_em_cubic_flat(p0, c1, c2, p3, flat_tol)
            )
        });
        if all_flat {
            for segs in segs_by_m.iter_mut() {
                if let EmSeg::Cubic { p0, p3, .. } = segs[i] {
                    segs[i] = EmSeg::Line { p0, p1: p3 };
                }
            }
        }
    }
}

fn merge_collinear_lines_synced(segs_by_m: &mut [Vec<EmSeg>], s: f64, line_tol: f64) {
    let m_count = segs_by_m.len();
    let n = segs_by_m[0].len();
    if n <= 3 {
        return;
    }

    let mut rot_idx = None;
    for i in 0..n {
        let prev_idx = (i + n - 1) % n;
        let all_mergeable = (0..m_count).all(|m| {
            matches!(
                (segs_by_m[m][prev_idx], segs_by_m[m][i]),
                (EmSeg::Line { p0: a, p1: b }, EmSeg::Line { p1: c, .. })
                    if can_merge_line_chain(&[a, b, c], s, line_tol)
            )
        });
        if !all_mergeable {
            rot_idx = Some(i);
            break;
        }
    }
    if let Some(r) = rot_idx
        && r > 0
    {
        for segs in segs_by_m.iter_mut() {
            segs.rotate_left(r);
        }
    }

    let mut outs: Vec<Vec<EmSeg>> = vec![Vec::with_capacity(n); m_count];
    let mut chains: Vec<Vec<Point>> = vec![Vec::new(); m_count];
    let mut i = 0usize;
    while i < n {
        if matches!(segs_by_m[0][i], EmSeg::Line { .. }) {
            for m in 0..m_count {
                let EmSeg::Line { p0, p1 } = segs_by_m[m][i] else {
                    unreachable!();
                };
                chains[m].clear();
                chains[m].push(p0);
                chains[m].push(p1);
            }
            let mut j = i + 1;
            while j < n {
                if !matches!(segs_by_m[0][j], EmSeg::Line { .. }) {
                    break;
                }
                for m in 0..m_count {
                    let EmSeg::Line { p1: next_end, .. } = segs_by_m[m][j] else {
                        unreachable!();
                    };
                    chains[m].push(next_end);
                }
                if (0..m_count).all(|m| can_merge_line_chain(&chains[m], s, line_tol)) {
                    j += 1;
                } else {
                    for chain in &mut chains {
                        chain.pop();
                    }
                    break;
                }
            }
            for m in 0..m_count {
                outs[m].push(EmSeg::Line {
                    p0: chains[m][0],
                    p1: *chains[m].last().unwrap(),
                });
            }
            i = j;
        } else {
            for m in 0..m_count {
                outs[m].push(segs_by_m[m][i]);
            }
            i += 1;
        }
    }

    if outs[0].len() >= 3 {
        for (segs, out) in segs_by_m.iter_mut().zip(outs) {
            *segs = out;
        }
    }
}

fn merge_g1_cubic_chains_synced(segs_by_m: &mut [Vec<EmSeg>], curve_tol: f64, s: f64) {
    let m_count = segs_by_m.len();
    let n = segs_by_m[0].len();
    if n < 3 {
        return;
    }

    let all_g1_pair = |segs_all: &[Vec<EmSeg>], a_idx: usize, b_idx: usize| -> bool {
        (0..m_count).all(|m| is_g1_pair(segs_all[m][a_idx], segs_all[m][b_idx]))
    };

    for i in 0..n {
        let prev_idx = (i + n - 1) % n;
        if !all_g1_pair(segs_by_m, prev_idx, i) {
            if i > 0 {
                for segs in segs_by_m.iter_mut() {
                    segs.rotate_left(i);
                }
            }
            break;
        }
    }

    let mut outs: Vec<Vec<EmSeg>> = vec![Vec::with_capacity(n); m_count];
    let mut best_segs: Vec<EmSeg> = vec![
        EmSeg::Line {
            p0: Point::ZERO,
            p1: Point::ZERO
        };
        m_count
    ];
    let mut trial_segs: Vec<EmSeg> = Vec::with_capacity(m_count);

    let mut i = 0usize;
    while i < n {
        if !matches!(segs_by_m[0][i], EmSeg::Cubic { .. }) {
            for m in 0..m_count {
                outs[m].push(segs_by_m[m][i]);
            }
            i += 1;
            continue;
        }
        let mut run_end = i;
        while run_end + 1 < n && all_g1_pair(segs_by_m, run_end, run_end + 1) {
            run_end += 1;
        }
        let mut cur = i;
        while cur <= run_end {
            let mut best_j = cur;
            for m in 0..m_count {
                best_segs[m] = segs_by_m[m][cur];
            }
            let max_j = (cur + 15).min(run_end);
            for j in (cur + 1)..=max_j {
                trial_segs.clear();
                let mut ok_all = true;
                for segs in segs_by_m.iter() {
                    if let Some(fitted) = fit_hermite_cubic_chain(&segs[cur..=j], curve_tol, s) {
                        trial_segs.push(fitted);
                    } else {
                        ok_all = false;
                        break;
                    }
                }
                if ok_all {
                    best_j = j;
                    best_segs.copy_from_slice(&trial_segs);
                } else {
                    break;
                }
            }
            for m in 0..m_count {
                outs[m].push(best_segs[m]);
            }
            cur = best_j + 1;
        }
        i = run_end + 1;
    }

    if outs[0].len() >= 2 {
        for (segs, out) in segs_by_m.iter_mut().zip(outs) {
            *segs = out;
        }
    }
}

/// Synchronously simplify closed EM-space subpaths across all masters while preserving identical
/// segment counts and `Line`/`Curve` operator sequences for variable-font (`CFF2` / cubic `GLYF`) interpolation.
pub fn simplify_em_subpaths_synced(subs: &[BezPath], upem: u16) -> Vec<BezPath> {
    if subs.is_empty() {
        return Vec::new();
    }
    if subs.len() == 1 {
        return vec![simplify_em_subpath(&subs[0], upem)];
    }

    let Some(mut segs_by_m) = paths_to_em_segs_synced(subs) else {
        return subs.to_vec();
    };
    if segs_by_m[0].len() < 3 {
        return subs.to_vec();
    }

    let s = f64::from(upem.max(1)) / 1000.0;
    let min_len = 0.6 * s;
    let flat_tol = 0.65 * s;
    let line_tol = 0.50 * s;
    let curve_tol = 1.15 * s;

    drop_micro_segments_synced(&mut segs_by_m, min_len);
    merge_g1_cubic_chains_synced(&mut segs_by_m, curve_tol, s);
    flatten_flat_cubics_synced(&mut segs_by_m, flat_tol);
    merge_collinear_lines_synced(&mut segs_by_m, s, line_tol);
    merge_g1_cubic_chains_synced(&mut segs_by_m, curve_tol, s);
    flatten_flat_cubics_synced(&mut segs_by_m, flat_tol);
    merge_collinear_lines_synced(&mut segs_by_m, s, line_tol);

    let n = segs_by_m[0].len();
    if n < 2 {
        return subs.to_vec();
    }

    let omit_closing_line = segs_by_m.iter().all(|segs| {
        matches!(
            segs[n - 1],
            EmSeg::Line { p1, .. } if (p1 - segs[0].p0()).hypot() < 1e-6
        )
    });

    segs_by_m
        .iter()
        .map(|segs| {
            let mut out = BezPath::new();
            out.move_to(segs[0].p0());
            for (idx, seg) in segs.iter().enumerate() {
                let is_last = idx + 1 == n;
                match *seg {
                    EmSeg::Line { p1, .. } => {
                        if !(is_last && omit_closing_line) {
                            out.line_to(p1);
                        }
                    }
                    EmSeg::Cubic { c1, c2, p3, .. } => {
                        out.curve_to(c1, c2, p3);
                    }
                }
            }
            out.close_path();
            out
        })
        .collect()
}

/// Post-quantization cleanup on integer `i16` contour segments: drops zero-length lines, converts
/// integer-flat cubics to lines, merges exact forward-collinear integer lines, and strips
/// redundant closing lines.
pub(crate) fn cleanup_quant_contour(contour: &mut QuantContour) {
    cleanup_quant_contours_synced(std::slice::from_mut(contour));
}

#[inline]
fn quant_seg_end(seg: QuantSeg) -> IPoint {
    match seg {
        QuantSeg::Line(p) | QuantSeg::Curve(_, _, p) => p,
    }
}

#[inline]
fn moveto_est_bytes(dx: i32, dy: i32) -> usize {
    if dx == 0 && dy != 0 {
        1 + t2_int_len(dy)
    } else if dy == 0 && dx != 0 {
        1 + t2_int_len(dx)
    } else {
        1 + t2_int_len(dx) + t2_int_len(dy)
    }
}

/// Snap nearly axis-aligned incoming/outgoing cubic handles onto the anchor coordinate so
/// `hvcurveto` / `vhcurveto` / `hhcurveto` / `vvcurveto` fire reliably without visible drift.
fn snap_quant_handles(contour: &mut QuantContour, upem: u16) {
    let snap = i32::from((upem / 1000).clamp(1, 2));
    let min_major = 8 * snap;
    let mut cur = contour.start;
    for seg in &mut contour.segs {
        match seg {
            QuantSeg::Line(p) => cur = *p,
            QuantSeg::Curve(c1, c2, p3) => {
                let dx1 = i32::from(c1.x) - i32::from(cur.x);
                let dy1 = i32::from(c1.y) - i32::from(cur.y);
                if dy1 != 0 && dy1.abs() <= snap && dx1.abs() >= min_major {
                    c1.y = cur.y;
                } else if dx1 != 0 && dx1.abs() <= snap && dy1.abs() >= min_major {
                    c1.x = cur.x;
                }

                let dx3 = i32::from(p3.x) - i32::from(c2.x);
                let dy3 = i32::from(p3.y) - i32::from(c2.y);
                if dy3 != 0 && dy3.abs() <= snap && dx3.abs() >= min_major {
                    c2.y = p3.y;
                } else if dx3 != 0 && dx3.abs() <= snap && dy3.abs() >= min_major {
                    c2.x = p3.x;
                }

                cur = *p3;
            }
        }
    }
}

/// Collapse quantized reverse needles and sub-pixel acute hairpins across consecutive lines
/// (including across the implicit closing segment wrap-around).
fn collapse_quant_hairpins(contour: &mut QuantContour, upem: u16) -> bool {
    let mut full_segs = contour.segs.clone();
    if full_segs.is_empty() {
        return false;
    }
    let mut start = contour.start;
    if quant_seg_end(*full_segs.last().unwrap()) != start {
        full_segs.push(QuantSeg::Line(start));
    }
    if full_segs.len() < 3 {
        return false;
    }

    let s = f64::from(upem.max(1)) / 1000.0;
    let max_hairpin = (f64::from(upem) / 40.0).max(12.0);
    let mut any_changed = false;
    let max_iters = full_segs.len() + 2;

    for _ in 0..max_iters {
        let k = full_segs.len();
        if k < 3 {
            break;
        }
        let mut starts = Vec::with_capacity(k);
        let mut cur = start;
        for seg in &full_segs {
            starts.push(cur);
            cur = quant_seg_end(*seg);
        }

        let mut step_changed = false;
        for i in 0..k {
            let prev = (i + k - 1) % k;
            let (QuantSeg::Line(_), QuantSeg::Line(c)) = (full_segs[prev], full_segs[i]) else {
                continue;
            };
            let a = starts[prev];
            let b = starts[i];
            if a == b {
                full_segs.remove(prev);
                if prev == 0 {
                    start = b;
                }
                step_changed = true;
                break;
            }
            if b == c {
                full_segs.remove(i);
                if i == 0 {
                    start = c;
                }
                step_changed = true;
                break;
            }

            let ux = i64::from(b.x) - i64::from(a.x);
            let uy = i64::from(b.y) - i64::from(a.y);
            let vx = i64::from(c.x) - i64::from(b.x);
            let vy = i64::from(c.y) - i64::from(b.y);
            let dot = ux * vx + uy * vy;
            if dot >= 0 {
                continue;
            }

            let lu = ((ux * ux + uy * uy) as f64).sqrt();
            let lv = ((vx * vx + vy * vy) as f64).sqrt();
            let min_len = lu.min(lv);
            if min_len > max_hairpin {
                continue;
            }
            if a == c && lu <= max_hairpin && k >= 4 {
                let hi = prev.max(i);
                let lo = prev.min(i);
                full_segs.remove(hi);
                full_segs.remove(lo);
                if i == 0 || prev == 0 {
                    start = a;
                }
                step_changed = true;
                break;
            }

            let max_len = lu.max(lv);
            let cross = ux * vy - uy * vx;
            let exact_rev = cross == 0 && min_len <= max_hairpin;
            let cos_a = (dot as f64) / (lu * lv);
            let perp = (cross.abs() as f64) / max_len;
            let subpixel_hairpin = cos_a < -0.9985 && min_len <= max_hairpin && perp <= 1.2 * s;
            if (exact_rev || subpixel_hairpin) && k >= 4 {
                if prev < i {
                    full_segs[prev] = QuantSeg::Line(c);
                    full_segs.remove(i);
                } else {
                    full_segs.remove(0);
                    *full_segs.last_mut().unwrap() = QuantSeg::Line(c);
                    start = c;
                }
                step_changed = true;
                break;
            }
        }

        if step_changed {
            any_changed = true;
        } else {
            break;
        }
    }

    if any_changed {
        while matches!(full_segs.last(), Some(QuantSeg::Line(p)) if *p == start) {
            full_segs.pop();
        }
        contour.start = start;
        contour.segs = full_segs;
    }
    any_changed
}

#[inline]
fn line_seg_est_bytes(a: IPoint, b: IPoint) -> usize {
    moveto_est_bytes(
        i32::from(b.x) - i32::from(a.x),
        i32::from(b.y) - i32::from(a.y),
    )
}

/// Rotate closed contour segments to start after an explicit line (turning the costliest line
/// into the free 0-byte implicit CFF closing edge without splitting curve chains), breaking
/// ties deterministically by lexicographically smallest `(y, x)` vertex.
fn canonicalize_quant_contour_start(contour: &mut QuantContour) {
    let mut full_segs = std::mem::take(&mut contour.segs);
    if full_segs.is_empty() {
        return;
    }
    if quant_seg_end(*full_segs.last().unwrap()) != contour.start {
        full_segs.push(QuantSeg::Line(contour.start));
    }
    if full_segs.len() < 2 {
        contour.segs = full_segs;
        return;
    }

    let k = full_segs.len();
    let mut starts = Vec::with_capacity(k);
    let mut cur = contour.start;
    for seg in &full_segs {
        starts.push(cur);
        cur = quant_seg_end(*seg);
    }

    let best_idx = (0..k)
        .min_by_key(|&i| {
            let prev = (i + k - 1) % k;
            if matches!(full_segs[prev], QuantSeg::Line(_)) {
                (
                    false,
                    std::cmp::Reverse(line_seg_est_bytes(starts[prev], starts[i])),
                    starts[i].y,
                    starts[i].x,
                    i,
                )
            } else {
                (true, std::cmp::Reverse(0usize), starts[i].y, starts[i].x, i)
            }
        })
        .unwrap_or(0);
    if best_idx > 0 {
        full_segs.rotate_left(best_idx);
        contour.start = starts[best_idx];
    }

    while matches!(full_segs.last(), Some(QuantSeg::Line(p)) if *p == contour.start) {
        full_segs.pop();
    }
    contour.segs = full_segs;
}

/// Full CFF1 post-quantization outline hygiene: handle axis snap, quantized segment cleanup,
/// quantized hairpin/needle collapse, and canonical contour start rotation.
pub(crate) fn hygiene_quant_contour(contour: &mut QuantContour, upem: u16) {
    snap_quant_handles(contour, upem);
    cleanup_quant_contour(contour);
    if collapse_quant_hairpins(contour, upem) {
        cleanup_quant_contour(contour);
    }
    canonicalize_quant_contour_start(contour);
}

/// Compute greedy hintmask-grouped nearest-neighbor contour permutation so contours sharing an
/// active hintmask stay adjacent while shrinking `rmoveto` deltas within each group.
pub(crate) fn compute_contour_order(
    contours: &[QuantContour],
    entry_masks: Option<&[Vec<u8>]>,
    exit_masks: Option<&[Vec<u8>]>,
) -> Vec<usize> {
    let n = contours.len();
    if n <= 1 {
        return (0..n).collect();
    }

    let first_idx = contours
        .iter()
        .enumerate()
        .min_by_key(|&(idx, c)| (c.start.y, c.start.x, idx))
        .map(|(idx, _)| idx)
        .unwrap_or(0);

    let mut used = vec![false; n];
    used[first_idx] = true;
    let mut order = Vec::with_capacity(n);
    order.push(first_idx);

    let mut cur_end = contours[first_idx]
        .segs
        .last()
        .copied()
        .map_or(contours[first_idx].start, quant_seg_end);
    let mut cur_mask: Option<&[u8]> = exit_masks
        .and_then(|e| e.get(first_idx))
        .or_else(|| entry_masks.and_then(|m| m.get(first_idx)))
        .map(Vec::as_slice);

    for _ in 1..n {
        let pick_nearest = |filter_mask: Option<&[u8]>| -> Option<usize> {
            let mut best: Option<(i32, usize, i16, i16, usize)> = None;
            for (idx, c) in contours.iter().enumerate() {
                if used[idx] {
                    continue;
                }
                if let (Some(want), Some(masks)) = (filter_mask, entry_masks)
                    && masks[idx].as_slice() != want
                {
                    continue;
                }
                let dx = i32::from(c.start.x) - i32::from(cur_end.x);
                let dy = i32::from(c.start.y) - i32::from(cur_end.y);
                let key = (
                    dx.abs() + dy.abs(),
                    moveto_est_bytes(dx, dy),
                    c.start.y,
                    c.start.x,
                    idx,
                );
                if best.is_none_or(|b_key| key < b_key) {
                    best = Some(key);
                }
            }
            best.map(|(_, _, _, _, idx)| idx)
        };

        let chosen = cur_mask
            .and_then(|cm| pick_nearest(Some(cm)))
            .or_else(|| pick_nearest(None))
            .expect("remaining contours must be non-empty");
        used[chosen] = true;
        order.push(chosen);
        cur_end = contours[chosen]
            .segs
            .last()
            .copied()
            .map_or(contours[chosen].start, quant_seg_end);
        cur_mask = exit_masks
            .and_then(|e| e.get(chosen))
            .or_else(|| entry_masks.and_then(|m| m.get(chosen)))
            .map(Vec::as_slice);
    }

    order
}

/// Order independent contours by greedy nearest-neighbor pen travel from the lowest-left start
/// vertex to shrink `rmoveto` deltas and normalize component ordering across glyphs.
#[cfg_attr(not(test), allow(dead_code))]
pub(crate) fn order_contours_nearest_neighbor(contours: &mut Vec<QuantContour>) {
    if contours.len() <= 1 {
        return;
    }
    let order = compute_contour_order(contours, None, None);
    let mut remaining: Vec<Option<QuantContour>> = contours.drain(..).map(Some).collect();
    for idx in order {
        contours.push(remaining[idx].take().expect("valid contour permutation"));
    }
}

/// Synchronized post-quantization cleanup across all variable masters: every removal, flatten,
/// merge, or wrap-around trim is performed only when valid in ALL masters simultaneously.
pub(crate) fn cleanup_quant_contours_synced(contours: &mut [QuantContour]) {
    let m_count = contours.len();
    if m_count == 0 {
        return;
    }
    let ref_len = contours[0].segs.len();
    if contours.iter().any(|c| c.segs.len() != ref_len) {
        return;
    }

    for _pass in 0..2 {
        let mut changed = false;
        let seg_len = contours[0].segs.len();

        // 1. Drop zero-length lines & convert integer-flat cubics to lines only when valid in all masters.
        let mut next: Vec<Vec<QuantSeg>> = vec![Vec::with_capacity(seg_len); m_count];
        let mut curs: Vec<_> = contours.iter().map(|c| c.start).collect();
        for idx in 0..seg_len {
            let ref_seg = contours[0].segs[idx];
            match ref_seg {
                QuantSeg::Line(_) => {
                    let all_zero = (0..m_count).all(|m| {
                        matches!(contours[m].segs[idx], QuantSeg::Line(p) if p == curs[m])
                    });
                    if all_zero {
                        changed = true;
                    } else {
                        for m in 0..m_count {
                            let QuantSeg::Line(p) = contours[m].segs[idx] else {
                                return;
                            };
                            next[m].push(QuantSeg::Line(p));
                            curs[m] = p;
                        }
                    }
                }
                QuantSeg::Curve(..) => {
                    let all_flat = (0..m_count).all(|m| {
                        matches!(
                            contours[m].segs[idx],
                            QuantSeg::Curve(c1, c2, p3) if is_quant_cubic_flat(curs[m], c1, c2, p3)
                        )
                    });
                    if all_flat {
                        for m in 0..m_count {
                            let QuantSeg::Curve(_, _, p3) = contours[m].segs[idx] else {
                                return;
                            };
                            next[m].push(QuantSeg::Line(p3));
                            curs[m] = p3;
                        }
                        changed = true;
                    } else {
                        for m in 0..m_count {
                            let QuantSeg::Curve(c1, c2, p3) = contours[m].segs[idx] else {
                                return;
                            };
                            next[m].push(QuantSeg::Curve(c1, c2, p3));
                            curs[m] = p3;
                        }
                    }
                }
            }
        }

        // 2. Merge consecutive exact forward-collinear integer lines only when true in all masters.
        let n_next = next[0].len();
        let mut merged: Vec<Vec<QuantSeg>> = vec![Vec::with_capacity(n_next); m_count];
        let mut prev_starts: Vec<_> = contours.iter().map(|c| c.start).collect();
        let mut cur_pts: Vec<_> = contours.iter().map(|c| c.start).collect();
        for idx in 0..n_next {
            match next[0][idx] {
                QuantSeg::Line(_) => {
                    let can_merge_all = !merged[0].is_empty()
                        && (0..m_count).all(|m| {
                            if let (Some(QuantSeg::Line(p1)), QuantSeg::Line(p2)) =
                                (merged[m].last(), next[m][idx])
                            {
                                let dx1 = i64::from(p1.x) - i64::from(prev_starts[m].x);
                                let dy1 = i64::from(p1.y) - i64::from(prev_starts[m].y);
                                let dx2 = i64::from(p2.x) - i64::from(p1.x);
                                let dy2 = i64::from(p2.y) - i64::from(p1.y);
                                dx1 * dy2 - dy1 * dx2 == 0 && dx1 * dx2 + dy1 * dy2 > 0
                            } else {
                                false
                            }
                        });
                    if can_merge_all {
                        for m in 0..m_count {
                            let QuantSeg::Line(p2) = next[m][idx] else {
                                unreachable!();
                            };
                            if let Some(QuantSeg::Line(p1)) = merged[m].last_mut() {
                                *p1 = p2;
                            }
                            cur_pts[m] = p2;
                        }
                        changed = true;
                    } else {
                        for m in 0..m_count {
                            let QuantSeg::Line(p2) = next[m][idx] else {
                                return;
                            };
                            prev_starts[m] = cur_pts[m];
                            cur_pts[m] = p2;
                            merged[m].push(QuantSeg::Line(p2));
                        }
                    }
                }
                QuantSeg::Curve(..) => {
                    for m in 0..m_count {
                        let QuantSeg::Curve(c1, c2, p3) = next[m][idx] else {
                            return;
                        };
                        prev_starts[m] = cur_pts[m];
                        cur_pts[m] = p3;
                        merged[m].push(QuantSeg::Curve(c1, c2, p3));
                    }
                }
            }
        }

        while !merged[0].is_empty()
            && (0..m_count).all(|m| matches!(merged[m].last(), Some(QuantSeg::Line(p)) if *p == contours[m].start))
        {
            for m_seg in &mut merged {
                m_seg.pop();
            }
            changed = true;
        }

        // 3. Check wrap-around exact collinearity across contour.start -> merged[0] in all masters.
        if merged[0].len() >= 3
            && (0..m_count).all(|m| {
                let QuantSeg::Line(p1) = merged[m][0] else {
                    return false;
                };
                let last_end = match *merged[m].last().unwrap() {
                    QuantSeg::Line(p) | QuantSeg::Curve(_, _, p) => p,
                };
                let dx1 = i64::from(contours[m].start.x) - i64::from(last_end.x);
                let dy1 = i64::from(contours[m].start.y) - i64::from(last_end.y);
                let dx2 = i64::from(p1.x) - i64::from(contours[m].start.x);
                let dy2 = i64::from(p1.y) - i64::from(contours[m].start.y);
                dx1 * dy2 - dy1 * dx2 == 0 && dx1 * dx2 + dy1 * dy2 > 0
            })
        {
            for m in 0..m_count {
                let QuantSeg::Line(p1) = merged[m].remove(0) else {
                    unreachable!();
                };
                contours[m].start = p1;
            }
            changed = true;
        }

        for (c, m_seg) in contours.iter_mut().zip(merged) {
            c.segs = m_seg;
        }
        if !changed {
            break;
        }
    }
}

/// Synchronized post-quantization handle axis snap across all variable masters: snaps incoming or
/// outgoing cubic handles only when every master qualifies simultaneously.
fn snap_quant_handles_synced(contours: &mut [QuantContour], upem: u16) {
    let m_count = contours.len();
    if m_count == 0 {
        return;
    }
    let seg_len = contours[0].segs.len();
    if contours.iter().any(|c| c.segs.len() != seg_len) {
        return;
    }

    let snap = i32::from((upem / 1000).clamp(1, 2));
    let min_major = 8 * snap;
    let mut cur: Vec<IPoint> = contours.iter().map(|c| c.start).collect();

    for s_idx in 0..seg_len {
        match contours[0].segs[s_idx] {
            QuantSeg::Line(_) => {
                for m in 0..m_count {
                    let QuantSeg::Line(p) = contours[m].segs[s_idx] else {
                        return;
                    };
                    cur[m] = p;
                }
            }
            QuantSeg::Curve(..) => {
                if contours
                    .iter()
                    .any(|c| !matches!(c.segs[s_idx], QuantSeg::Curve(..)))
                {
                    return;
                }

                let mut all_in_h = true;
                let mut any_in_h_nz = false;
                let mut all_in_v = true;
                let mut any_in_v_nz = false;
                let mut all_out_h = true;
                let mut any_out_h_nz = false;
                let mut all_out_v = true;
                let mut any_out_v_nz = false;

                for (m, c) in contours.iter().enumerate() {
                    let QuantSeg::Curve(c1, c2, p3) = c.segs[s_idx] else {
                        unreachable!();
                    };
                    let dx1 = i32::from(c1.x) - i32::from(cur[m].x);
                    let dy1 = i32::from(c1.y) - i32::from(cur[m].y);
                    if dy1.abs() > snap || dx1.abs() < min_major {
                        all_in_h = false;
                    } else if dy1 != 0 {
                        any_in_h_nz = true;
                    }
                    if dx1.abs() > snap || dy1.abs() < min_major {
                        all_in_v = false;
                    } else if dx1 != 0 {
                        any_in_v_nz = true;
                    }

                    let dx3 = i32::from(p3.x) - i32::from(c2.x);
                    let dy3 = i32::from(p3.y) - i32::from(c2.y);
                    if dy3.abs() > snap || dx3.abs() < min_major {
                        all_out_h = false;
                    } else if dy3 != 0 {
                        any_out_h_nz = true;
                    }
                    if dx3.abs() > snap || dy3.abs() < min_major {
                        all_out_v = false;
                    } else if dx3 != 0 {
                        any_out_v_nz = true;
                    }
                }

                let snap_in_h = all_in_h && any_in_h_nz;
                let snap_in_v = !snap_in_h && all_in_v && any_in_v_nz;
                let snap_out_h = all_out_h && any_out_h_nz;
                let snap_out_v = !snap_out_h && all_out_v && any_out_v_nz;

                for (m, c) in contours.iter_mut().enumerate() {
                    let QuantSeg::Curve(c1, c2, p3) = &mut c.segs[s_idx] else {
                        unreachable!();
                    };
                    if snap_in_h {
                        c1.y = cur[m].y;
                    } else if snap_in_v {
                        c1.x = cur[m].x;
                    }
                    if snap_out_h {
                        c2.y = p3.y;
                    } else if snap_out_v {
                        c2.x = p3.x;
                    }
                    cur[m] = *p3;
                }
            }
        }
    }
}

/// Synchronized collapse of quantized reverse needles and sub-pixel acute hairpins across all
/// variable masters: a collapse fires only when every master qualifies simultaneously.
fn collapse_quant_hairpins_synced(contours: &mut [QuantContour], upem: u16) -> bool {
    let m_count = contours.len();
    if m_count == 0 || contours[0].segs.is_empty() {
        return false;
    }
    let ref_len = contours[0].segs.len();
    if contours.iter().any(|c| c.segs.len() != ref_len) {
        return false;
    }

    let mut full_segs: Vec<Vec<QuantSeg>> = contours.iter().map(|c| c.segs.clone()).collect();
    let mut starts: Vec<IPoint> = contours.iter().map(|c| c.start).collect();
    if (0..m_count).any(|m| quant_seg_end(*full_segs[m].last().unwrap()) != starts[m]) {
        for m in 0..m_count {
            full_segs[m].push(QuantSeg::Line(starts[m]));
        }
    }
    if full_segs[0].len() < 3 {
        return false;
    }

    let s = f64::from(upem.max(1)) / 1000.0;
    let max_hairpin = (f64::from(upem) / 40.0).max(12.0);
    let mut any_changed = false;
    let max_iters = full_segs[0].len() + 2;

    for _ in 0..max_iters {
        let k = full_segs[0].len();
        if k < 3 {
            break;
        }
        let mut seg_starts: Vec<Vec<IPoint>> = Vec::with_capacity(m_count);
        for m in 0..m_count {
            let mut ms = Vec::with_capacity(k);
            let mut cur = starts[m];
            for seg in &full_segs[m] {
                ms.push(cur);
                cur = quant_seg_end(*seg);
            }
            seg_starts.push(ms);
        }

        let mut step_changed = false;
        for i in 0..k {
            let prev = (i + k - 1) % k;
            let all_lines = (0..m_count).all(|m| {
                matches!(
                    (full_segs[m][prev], full_segs[m][i]),
                    (QuantSeg::Line(_), QuantSeg::Line(_))
                )
            });
            if !all_lines {
                continue;
            }

            if (0..m_count).all(|m| seg_starts[m][prev] == seg_starts[m][i]) {
                for m in 0..m_count {
                    full_segs[m].remove(prev);
                    if prev == 0 {
                        starts[m] = seg_starts[m][i];
                    }
                }
                step_changed = true;
                break;
            }
            if (0..m_count).all(|m| seg_starts[m][i] == quant_seg_end(full_segs[m][i])) {
                for m in 0..m_count {
                    let c = quant_seg_end(full_segs[m][i]);
                    full_segs[m].remove(i);
                    if i == 0 {
                        starts[m] = c;
                    }
                }
                step_changed = true;
                break;
            }

            if k < 4 {
                continue;
            }

            let all_needle = (0..m_count).all(|m| {
                let a = seg_starts[m][prev];
                let b = seg_starts[m][i];
                let c = quant_seg_end(full_segs[m][i]);
                if a != c {
                    return false;
                }
                let ux = i64::from(b.x) - i64::from(a.x);
                let uy = i64::from(b.y) - i64::from(a.y);
                let vx = i64::from(c.x) - i64::from(b.x);
                let vy = i64::from(c.y) - i64::from(b.y);
                let dot = ux * vx + uy * vy;
                let lu = ((ux * ux + uy * uy) as f64).sqrt();
                let lv = ((vx * vx + vy * vy) as f64).sqrt();
                dot < 0 && lu.min(lv) <= max_hairpin && lu <= max_hairpin
            });
            if all_needle {
                let hi = prev.max(i);
                let lo = prev.min(i);
                for m in 0..m_count {
                    full_segs[m].remove(hi);
                    full_segs[m].remove(lo);
                    if i == 0 || prev == 0 {
                        starts[m] = seg_starts[m][prev];
                    }
                }
                step_changed = true;
                break;
            }

            let all_hairpin = (0..m_count).all(|m| {
                let a = seg_starts[m][prev];
                let b = seg_starts[m][i];
                let c = quant_seg_end(full_segs[m][i]);
                let ux = i64::from(b.x) - i64::from(a.x);
                let uy = i64::from(b.y) - i64::from(a.y);
                let vx = i64::from(c.x) - i64::from(b.x);
                let vy = i64::from(c.y) - i64::from(b.y);
                let dot = ux * vx + uy * vy;
                if dot >= 0 {
                    return false;
                }
                let lu = ((ux * ux + uy * uy) as f64).sqrt();
                let lv = ((vx * vx + vy * vy) as f64).sqrt();
                let min_len = lu.min(lv);
                if min_len > max_hairpin {
                    return false;
                }
                let max_len = lu.max(lv);
                let cross = ux * vy - uy * vx;
                let exact_rev = cross == 0 && min_len <= max_hairpin;
                let cos_a = (dot as f64) / (lu * lv);
                let perp = (cross.abs() as f64) / max_len;
                let subpixel_hairpin =
                    cos_a < -0.9985 && min_len <= max_hairpin && perp <= 1.2 * s;
                exact_rev || subpixel_hairpin
            });
            if all_hairpin {
                for m in 0..m_count {
                    let c = quant_seg_end(full_segs[m][i]);
                    if prev < i {
                        full_segs[m][prev] = QuantSeg::Line(c);
                        full_segs[m].remove(i);
                    } else {
                        full_segs[m].remove(0);
                        *full_segs[m].last_mut().unwrap() = QuantSeg::Line(c);
                        starts[m] = c;
                    }
                }
                step_changed = true;
                break;
            }
        }

        if step_changed {
            any_changed = true;
        } else {
            break;
        }
    }

    if any_changed {
        while !full_segs[0].is_empty()
            && (0..m_count)
                .all(|m| matches!(full_segs[m].last(), Some(QuantSeg::Line(p)) if *p == starts[m]))
        {
            for ms in &mut full_segs {
                ms.pop();
            }
        }
        for (m, c) in contours.iter_mut().enumerate() {
            c.start = starts[m];
            c.segs = std::mem::take(&mut full_segs[m]);
        }
    }
    any_changed
}

/// Synchronously rotate closed contour segments across all variable masters to turn the costliest
/// shared explicit line into the free implicit closing edge, breaking ties by default master `(y, x)`.
fn canonicalize_quant_contour_start_synced(contours: &mut [QuantContour], def_idx: usize) {
    let m_count = contours.len();
    if m_count == 0 || contours[0].segs.is_empty() {
        return;
    }
    let ref_len = contours[0].segs.len();
    if contours.iter().any(|c| c.segs.len() != ref_len) {
        return;
    }

    let mut full_segs: Vec<Vec<QuantSeg>> = contours.iter().map(|c| c.segs.clone()).collect();
    if (0..m_count).any(|m| quant_seg_end(*full_segs[m].last().unwrap()) != contours[m].start) {
        for m in 0..m_count {
            full_segs[m].push(QuantSeg::Line(contours[m].start));
        }
    }
    let k = full_segs[0].len();
    if k < 2 {
        for (m, c) in contours.iter_mut().enumerate() {
            c.segs = std::mem::take(&mut full_segs[m]);
        }
        return;
    }

    let mut starts: Vec<Vec<IPoint>> = Vec::with_capacity(m_count);
    for m in 0..m_count {
        let mut ms = Vec::with_capacity(k);
        let mut cur = contours[m].start;
        for seg in &full_segs[m] {
            ms.push(cur);
            cur = quant_seg_end(*seg);
        }
        starts.push(ms);
    }

    let best_idx = (0..k)
        .min_by_key(|&i| {
            let prev = (i + k - 1) % k;
            let all_line_prev = (0..m_count).all(|m| matches!(full_segs[m][prev], QuantSeg::Line(_)));
            if all_line_prev {
                let line_cost: usize = (0..m_count)
                    .map(|m| line_seg_est_bytes(starts[m][prev], starts[m][i]))
                    .sum();
                (
                    false,
                    std::cmp::Reverse(line_cost),
                    starts[def_idx][i].y,
                    starts[def_idx][i].x,
                    i,
                )
            } else {
                (
                    true,
                    std::cmp::Reverse(0usize),
                    starts[def_idx][i].y,
                    starts[def_idx][i].x,
                    i,
                )
            }
        })
        .unwrap_or(0);

    if best_idx > 0 {
        for m in 0..m_count {
            full_segs[m].rotate_left(best_idx);
            contours[m].start = starts[m][best_idx];
        }
    }

    while !full_segs[0].is_empty()
        && (0..m_count).all(|m| {
            matches!(full_segs[m].last(), Some(QuantSeg::Line(p)) if *p == contours[m].start)
        })
    {
        for ms in &mut full_segs {
            ms.pop();
        }
    }

    for (m, c) in contours.iter_mut().enumerate() {
        c.segs = std::mem::take(&mut full_segs[m]);
    }
}

/// Returns `true` iff `vals` spans exactly `1` EM and is neither non-decreasing nor non-increasing
/// (i.e., pure rounding oscillation rather than monotonic weight growth).
fn is_non_monotonic_span1(vals: &[i16]) -> bool {
    let (Some(&min_v), Some(&max_v)) = (vals.iter().min(), vals.iter().max()) else {
        return false;
    };
    if i32::from(max_v) - i32::from(min_v) != 1 {
        return false;
    }
    let non_dec = vals.windows(2).all(|w| w[0] <= w[1]);
    let non_inc = vals.windows(2).all(|w| w[0] >= w[1]);
    !non_dec && !non_inc
}

/// Returns `true` if a coordinate across masters should snap to the default master value.
fn should_snap_jitter(vals: &[i16], on_curve: bool) -> bool {
    if on_curve {
        is_non_monotonic_span1(vals)
    } else {
        let (Some(&min_v), Some(&max_v)) = (vals.iter().min(), vals.iter().max()) else {
            return false;
        };
        i32::from(max_v) - i32::from(min_v) == 1
    }
}

/// Synchronized sub-EM rounding jitter snap across all variable masters: on-curve vertices snap
/// only on non-monotonic 1-EM rounding oscillation (preserving monotonic 1-EM thin stroke growth);
/// off-curve cubic handles snap whenever the full span is 1 EM (<= 0.44 EM interior shift).
/// Runs on absolute vertices before relative differencing so there is zero cumulative drift.
fn snap_static_master_jitter_synced(contours: &mut [QuantContour], def_idx: usize) {
    let m_count = contours.len();
    if m_count <= 1 {
        return;
    }
    let seg_len = contours[0].segs.len();
    if contours.iter().any(|c| c.segs.len() != seg_len) {
        return;
    }

    let mut vals = Vec::with_capacity(m_count);

    let mut snap_all =
        |contours: &mut [QuantContour], get: fn(&QuantContour) -> i16, set: fn(&mut QuantContour, i16)| {
            vals.clear();
            for c in contours.iter() {
                vals.push(get(c));
            }
            if should_snap_jitter(&vals, true) {
                let def_v = get(&contours[def_idx]);
                for c in contours.iter_mut() {
                    set(c, def_v);
                }
            }
        };

    snap_all(contours, |c| c.start.x, |c, v| c.start.x = v);
    snap_all(contours, |c| c.start.y, |c, v| c.start.y = v);

    let mut snap_seg_coord = |contours: &mut [QuantContour],
                              s_idx: usize,
                              on_curve: bool,
                              get: fn(&QuantSeg) -> Option<i16>,
                              set: fn(&mut QuantSeg, i16)| {
        vals.clear();
        for c in contours.iter() {
            let Some(v) = get(&c.segs[s_idx]) else {
                return;
            };
            vals.push(v);
        }
        if should_snap_jitter(&vals, on_curve) {
            let Some(def_v) = get(&contours[def_idx].segs[s_idx]) else {
                return;
            };
            for c in contours.iter_mut() {
                set(&mut c.segs[s_idx], def_v);
            }
        }
    };

    for s_idx in 0..seg_len {
        match contours[0].segs[s_idx] {
            QuantSeg::Line(_) => {
                snap_seg_coord(
                    contours,
                    s_idx,
                    true,
                    |s| match *s {
                        QuantSeg::Line(p) => Some(p.x),
                        _ => None,
                    },
                    |s, v| {
                        if let QuantSeg::Line(p) = s {
                            p.x = v;
                        }
                    },
                );
                snap_seg_coord(
                    contours,
                    s_idx,
                    true,
                    |s| match *s {
                        QuantSeg::Line(p) => Some(p.y),
                        _ => None,
                    },
                    |s, v| {
                        if let QuantSeg::Line(p) = s {
                            p.y = v;
                        }
                    },
                );
            }
            QuantSeg::Curve(..) => {
                snap_seg_coord(
                    contours,
                    s_idx,
                    false,
                    |s| match *s {
                        QuantSeg::Curve(c1, _, _) => Some(c1.x),
                        _ => None,
                    },
                    |s, v| {
                        if let QuantSeg::Curve(c1, _, _) = s {
                            c1.x = v;
                        }
                    },
                );
                snap_seg_coord(
                    contours,
                    s_idx,
                    false,
                    |s| match *s {
                        QuantSeg::Curve(c1, _, _) => Some(c1.y),
                        _ => None,
                    },
                    |s, v| {
                        if let QuantSeg::Curve(c1, _, _) = s {
                            c1.y = v;
                        }
                    },
                );
                snap_seg_coord(
                    contours,
                    s_idx,
                    false,
                    |s| match *s {
                        QuantSeg::Curve(_, c2, _) => Some(c2.x),
                        _ => None,
                    },
                    |s, v| {
                        if let QuantSeg::Curve(_, c2, _) = s {
                            c2.x = v;
                        }
                    },
                );
                snap_seg_coord(
                    contours,
                    s_idx,
                    false,
                    |s| match *s {
                        QuantSeg::Curve(_, c2, _) => Some(c2.y),
                        _ => None,
                    },
                    |s, v| {
                        if let QuantSeg::Curve(_, c2, _) = s {
                            c2.y = v;
                        }
                    },
                );
                snap_seg_coord(
                    contours,
                    s_idx,
                    true,
                    |s| match *s {
                        QuantSeg::Curve(_, _, p3) => Some(p3.x),
                        _ => None,
                    },
                    |s, v| {
                        if let QuantSeg::Curve(_, _, p3) = s {
                            p3.x = v;
                        }
                    },
                );
                snap_seg_coord(
                    contours,
                    s_idx,
                    true,
                    |s| match *s {
                        QuantSeg::Curve(_, _, p3) => Some(p3.y),
                        _ => None,
                    },
                    |s, v| {
                        if let QuantSeg::Curve(_, _, p3) = s {
                            p3.y = v;
                        }
                    },
                );
            }
        }
    }
}

/// Full CFF2 synchronized post-quantization outline hygiene across all variable masters: static
/// master jitter snap, handle axis snap, synced cleanup, synced hairpin/needle collapse, and
/// synced canonical start rotation.
pub(crate) fn hygiene_quant_contours_synced(
    contours: &mut [QuantContour],
    def_idx: usize,
    upem: u16,
) {
    snap_static_master_jitter_synced(contours, def_idx);
    snap_quant_handles_synced(contours, upem);
    cleanup_quant_contours_synced(contours);
    if collapse_quant_hairpins_synced(contours, upem) {
        cleanup_quant_contours_synced(contours);
    }
    canonicalize_quant_contour_start_synced(contours, def_idx);
}

#[cfg(test)]
mod tests {
    use super::*;
    use kurbo::Shape;

    #[test]
    fn flattens_collinear_and_flat_cubics_while_preserving_stems() {
        let mut p = BezPath::new();
        p.move_to((100.0, 200.0));
        // Collinear horizontal steps (should merge cleanly into 1 line)
        p.line_to((200.0, 200.0));
        p.line_to((350.0, 200.0));
        p.line_to((500.0, 200.0));
        // Flat cubic along vertical right stem (max dev < 0.1)
        p.curve_to((500.0, 210.0), (500.1, 225.0), (500.0, 240.0));
        p.line_to((100.0, 240.0));
        p.close_path();

        let sim = simplify_em_subpath(&p, 1000);
        let line_count = sim
            .elements()
            .iter()
            .filter(|e| matches!(e, PathEl::LineTo(_)))
            .count();
        let curve_count = sim
            .elements()
            .iter()
            .filter(|e| matches!(e, PathEl::CurveTo(..)))
            .count();
        assert_eq!(curve_count, 0, "flat cubic should flatten to line");
        assert_eq!(line_count, 3, "rectangle should have 3 LineTo + implicit close");
        assert!((sim.area() - p.area()).abs() < 10.0);
    }

    #[test]
    fn merges_g1_cubic_chain_within_subpixel_tolerance() {
        // Quarter-circle split into 8 sub-cubics of equal tangent direction -> should merge into <= 2 cubics.
        let r = 300.0;
        let sub_angle = std::f64::consts::FRAC_PI_2 / 8.0;
        let k = (4.0 / 3.0) * (sub_angle / 4.0).tan();
        let pt = |a: f64| Point::new(500.0 + r * a.cos(), 500.0 + r * a.sin());
        let tan = |a: f64| Vec2::new(-a.sin(), a.cos());

        let mut p = BezPath::new();
        p.move_to(pt(0.0));
        for i in 0..8 {
            let a0 = (i as f64) * sub_angle;
            let a1 = ((i + 1) as f64) * sub_angle;
            let p0 = pt(a0);
            let p3 = pt(a1);
            let c1 = p0 + tan(a0) * (k * r);
            let c2 = p3 - tan(a1) * (k * r);
            p.curve_to(c1, c2, p3);
        }
        p.line_to((500.0, 500.0));
        p.close_path();

        let sim = simplify_em_subpath(&p, 1000);
        let orig_curves = p
            .elements()
            .iter()
            .filter(|e| matches!(e, PathEl::CurveTo(..)))
            .count();
        let new_curves = sim
            .elements()
            .iter()
            .filter(|e| matches!(e, PathEl::CurveTo(..)))
            .count();
        assert_eq!(orig_curves, 8);
        assert!(
            new_curves <= 2,
            "expected smooth 8-piece arc to merge to <= 2 cubics, got {new_curves}"
        );
        let rel_area_diff = (sim.area() - p.area()).abs() / p.area().abs();
        assert!(
            rel_area_diff < 0.002,
            "area diverged by {rel_area_diff:.5} after cubic merge"
        );
    }

    #[test]
    fn cleanup_quant_contour_removes_trailing_and_collinear_closing_vertex() {
        let mut c = QuantContour {
            start: IPoint { x: 150, y: 100 },
            segs: vec![
                QuantSeg::Line(IPoint { x: 200, y: 100 }),
                QuantSeg::Line(IPoint { x: 200, y: 200 }),
                QuantSeg::Line(IPoint { x: 100, y: 200 }),
                QuantSeg::Line(IPoint { x: 100, y: 100 }),
            ],
        };
        cleanup_quant_contour(&mut c);
        assert_eq!(c.start, IPoint { x: 200, y: 100 });
        assert_eq!(c.segs.len(), 3);
    }

    #[test]
    fn synced_simplification_preserves_topology_across_four_masters() {
        // 4 masters representing scaled quarter-circles + collinear rectangles.
        let sub_angle = std::f64::consts::FRAC_PI_2 / 8.0;
        let k = (4.0 / 3.0) * (sub_angle / 4.0).tan();
        let make_arc = |r: f64| {
            let pt = |a: f64| Point::new(400.0 + r * a.cos(), 400.0 + r * a.sin());
            let tan = |a: f64| Vec2::new(-a.sin(), a.cos());
            let mut p = BezPath::new();
            p.move_to(pt(0.0));
            for i in 0..8 {
                let a0 = (i as f64) * sub_angle;
                let a1 = ((i + 1) as f64) * sub_angle;
                let p0 = pt(a0);
                let p3 = pt(a1);
                p.curve_to(p0 + tan(a0) * (k * r), p3 - tan(a1) * (k * r), p3);
            }
            p.line_to((400.0, 400.0));
            p.close_path();
            p
        };

        let masters: Vec<BezPath> = [220.0, 260.0, 300.0, 360.0].into_iter().map(make_arc).collect();
        let sim = simplify_em_subpaths_synced(&masters, 1000);
        assert_eq!(sim.len(), 4);
        let cmd_disc = |el: &PathEl| std::mem::discriminant(el);
        let ref_sig: Vec<_> = sim[0].elements().iter().map(cmd_disc).collect();
        for (m, (orig, out)) in masters.iter().zip(sim.iter()).enumerate() {
            let sig: Vec<_> = out.elements().iter().map(cmd_disc).collect();
            assert_eq!(sig, ref_sig, "master {m} command signature mismatch");
            let new_curves = out
                .elements()
                .iter()
                .filter(|e| matches!(e, PathEl::CurveTo(..)))
                .count();
            assert!(
                new_curves <= 2,
                "master {m} expected <= 2 merged cubics, got {new_curves}"
            );
            let rel_area_diff = (out.area() - orig.area()).abs() / orig.area().abs();
            assert!(
                rel_area_diff < 0.002,
                "master {m} area diverged by {rel_area_diff:.5}"
            );
        }
    }

    #[test]
    fn synced_simplification_respects_non_flat_outlier_master_and_quant_cleanup() {
        let make_box = |bow_x: f64, y_bot: f64| {
            let mut p = BezPath::new();
            p.move_to((100.0, 200.0));
            p.line_to((250.0, 200.0));
            p.line_to((500.0, 200.0));
            p.curve_to((500.0 + bow_x, 210.0), (500.0 + bow_x, 225.0), (500.0, y_bot));
            p.line_to((100.0, y_bot));
            p.close_path();
            p
        };
        // Master 1 bows outward by 4 EM units -> cubic must stay across ALL masters even though M0 is flat.
        let masters = vec![make_box(0.05, 240.0), make_box(4.0, 260.0)];
        let sim = simplify_em_subpaths_synced(&masters, 1000);
        for (m, out) in sim.iter().enumerate() {
            let curves = out
                .elements()
                .iter()
                .filter(|e| matches!(e, PathEl::CurveTo(..)))
                .count();
            let lines = out
                .elements()
                .iter()
                .filter(|e| matches!(e, PathEl::LineTo(_)))
                .count();
            assert_eq!(curves, 1, "master {m} must keep curved cubic because M1 is bowed");
            assert_eq!(lines, 2, "collinear top lines should merge in all masters");
        }

        // Synced quant cleanup: M0 has collinear closing vertex, M1 has a kink -> keep vertex in both!
        let mut q_keep = vec![
            QuantContour {
                start: IPoint { x: 150, y: 100 },
                segs: vec![
                    QuantSeg::Line(IPoint { x: 200, y: 100 }),
                    QuantSeg::Line(IPoint { x: 200, y: 200 }),
                    QuantSeg::Line(IPoint { x: 100, y: 200 }),
                    QuantSeg::Line(IPoint { x: 100, y: 100 }),
                ],
            },
            QuantContour {
                start: IPoint { x: 150, y: 95 },
                segs: vec![
                    QuantSeg::Line(IPoint { x: 210, y: 100 }),
                    QuantSeg::Line(IPoint { x: 210, y: 220 }),
                    QuantSeg::Line(IPoint { x: 90, y: 220 }),
                    QuantSeg::Line(IPoint { x: 90, y: 100 }),
                ],
            },
        ];
        cleanup_quant_contours_synced(&mut q_keep);
        assert_eq!(q_keep[0].segs.len(), 4);
        assert_eq!(q_keep[1].segs.len(), 4);

        // When collinear in ALL masters, both drop the closing vertex together.
        q_keep[1].start = IPoint { x: 150, y: 100 };
        cleanup_quant_contours_synced(&mut q_keep);
        assert_eq!(q_keep[0].segs.len(), 3);
        assert_eq!(q_keep[1].segs.len(), 3);
        assert_eq!(q_keep[1].start, IPoint { x: 210, y: 100 });
    }

    #[test]
    fn hygiene_snaps_near_axis_handles_and_collapses_hairpins() {
        // 1. Handle snap: 1-unit off-axis handles snap to anchor while true diagonals survive.
        let mut handle_c = QuantContour {
            start: IPoint { x: 100, y: 100 },
            segs: vec![
                QuantSeg::Curve(
                    IPoint { x: 140, y: 101 },
                    IPoint { x: 199, y: 160 },
                    IPoint { x: 200, y: 200 },
                ),
                QuantSeg::Curve(
                    IPoint { x: 185, y: 185 },
                    IPoint { x: 125, y: 125 },
                    IPoint { x: 100, y: 140 },
                ),
            ],
        };
        snap_quant_handles(&mut handle_c, 1000);
        assert_eq!(
            handle_c.segs[0],
            QuantSeg::Curve(
                IPoint { x: 140, y: 100 },
                IPoint { x: 200, y: 160 },
                IPoint { x: 200, y: 200 },
            )
        );
        assert_eq!(
            handle_c.segs[1],
            QuantSeg::Curve(
                IPoint { x: 185, y: 185 },
                IPoint { x: 125, y: 125 },
                IPoint { x: 100, y: 140 },
            )
        );

        // 2. Exact needle A -> B -> A collapses completely.
        let mut needle_c = QuantContour {
            start: IPoint { x: 100, y: 100 },
            segs: vec![
                QuantSeg::Line(IPoint { x: 200, y: 100 }),
                QuantSeg::Line(IPoint { x: 208, y: 100 }),
                QuantSeg::Line(IPoint { x: 200, y: 100 }),
                QuantSeg::Line(IPoint { x: 200, y: 200 }),
                QuantSeg::Line(IPoint { x: 100, y: 200 }),
            ],
        };
        assert!(collapse_quant_hairpins(&mut needle_c, 1000));
        assert_eq!(needle_c.segs.len(), 3);
        assert!(!needle_c.segs.contains(&QuantSeg::Line(IPoint { x: 208, y: 100 })));

        // 3. Wrap-around backtrack + sub-pixel acute spike collapse cleanly.
        let mut wrap_c = QuantContour {
            start: IPoint { x: 112, y: 100 },
            segs: vec![
                QuantSeg::Line(IPoint { x: 103, y: 100 }),
                QuantSeg::Line(IPoint { x: 103, y: 200 }),
                QuantSeg::Line(IPoint { x: 200, y: 200 }),
                QuantSeg::Line(IPoint { x: 200, y: 100 }),
                QuantSeg::Line(IPoint { x: 100, y: 100 }),
            ],
        };
        assert!(collapse_quant_hairpins(&mut wrap_c, 1000));
        assert!(!wrap_c.segs.contains(&QuantSeg::Line(IPoint { x: 112, y: 100 })));

        let mut acute_c = QuantContour {
            start: IPoint { x: 100, y: 100 },
            segs: vec![
                QuantSeg::Line(IPoint { x: 200, y: 100 }),
                QuantSeg::Line(IPoint { x: 220, y: 100 }),
                QuantSeg::Line(IPoint { x: 200, y: 101 }),
                QuantSeg::Line(IPoint { x: 200, y: 200 }),
                QuantSeg::Line(IPoint { x: 100, y: 200 }),
            ],
        };
        assert!(collapse_quant_hairpins(&mut acute_c, 1000));
        assert!(!acute_c.segs.contains(&QuantSeg::Line(IPoint { x: 220, y: 100 })));

        // 4. Genuine taper / sharp corner (perp > 1.2) is preserved.
        let mut corner_c = QuantContour {
            start: IPoint { x: 100, y: 100 },
            segs: vec![
                QuantSeg::Line(IPoint { x: 200, y: 100 }),
                QuantSeg::Line(IPoint { x: 220, y: 100 }),
                QuantSeg::Line(IPoint { x: 200, y: 106 }),
                QuantSeg::Line(IPoint { x: 200, y: 200 }),
                QuantSeg::Line(IPoint { x: 100, y: 200 }),
            ],
        };
        assert!(!collapse_quant_hairpins(&mut corner_c, 1000));
        assert_eq!(corner_c.segs.len(), 5);
    }

    #[test]
    fn hygiene_canonicalizes_start_and_orders_contours_nearest_neighbor() {
        let mut a = QuantContour {
            start: IPoint { x: 200, y: 200 },
            segs: vec![
                QuantSeg::Line(IPoint { x: 100, y: 200 }),
                QuantSeg::Line(IPoint { x: 100, y: 100 }),
                QuantSeg::Line(IPoint { x: 200, y: 100 }),
            ],
        };
        let mut b = QuantContour {
            start: IPoint { x: 500, y: 300 },
            segs: vec![
                QuantSeg::Line(IPoint { x: 600, y: 300 }),
                QuantSeg::Line(IPoint { x: 600, y: 400 }),
                QuantSeg::Line(IPoint { x: 500, y: 400 }),
            ],
        };
        hygiene_quant_contour(&mut a, 1000);
        hygiene_quant_contour(&mut b, 1000);
        assert_eq!(a.start, IPoint { x: 100, y: 100 });
        assert_eq!(b.start, IPoint { x: 500, y: 300 });

        let rel_deltas = |c: &QuantContour| -> Vec<(i16, i16)> {
            let mut cur = c.start;
            c.segs
                .iter()
                .map(|seg| match *seg {
                    QuantSeg::Line(p) => {
                        let d = (p.x - cur.x, p.y - cur.y);
                        cur = p;
                        d
                    }
                    QuantSeg::Curve(_, _, p) => {
                        let d = (p.x - cur.x, p.y - cur.y);
                        cur = p;
                        d
                    }
                })
                .collect()
        };
        assert_eq!(rel_deltas(&a), rel_deltas(&b));

        // Nearest-neighbor ordering picks close second box before far third box.
        let mut list = vec![
            QuantContour {
                start: IPoint { x: 100, y: 100 },
                segs: vec![
                    QuantSeg::Line(IPoint { x: 150, y: 100 }),
                    QuantSeg::Line(IPoint { x: 150, y: 150 }),
                    QuantSeg::Line(IPoint { x: 100, y: 150 }),
                ],
            },
            QuantContour {
                start: IPoint { x: 800, y: 800 },
                segs: vec![
                    QuantSeg::Line(IPoint { x: 850, y: 800 }),
                    QuantSeg::Line(IPoint { x: 850, y: 850 }),
                    QuantSeg::Line(IPoint { x: 800, y: 850 }),
                ],
            },
            QuantContour {
                start: IPoint { x: 120, y: 160 },
                segs: vec![
                    QuantSeg::Line(IPoint { x: 170, y: 160 }),
                    QuantSeg::Line(IPoint { x: 170, y: 210 }),
                    QuantSeg::Line(IPoint { x: 120, y: 210 }),
                ],
            },
        ];
        order_contours_nearest_neighbor(&mut list);
        assert_eq!(list[0].start, IPoint { x: 100, y: 100 });
        assert_eq!(list[1].start, IPoint { x: 120, y: 160 });
        assert_eq!(list[2].start, IPoint { x: 800, y: 800 });

        // 3 curves + 1 diagonal line rotates so the diagonal line becomes the implicit closing edge.
        let mut curve_with_diag = QuantContour {
            start: IPoint { x: 100, y: 100 },
            segs: vec![
                QuantSeg::Line(IPoint { x: 160, y: 130 }),
                QuantSeg::Curve(
                    IPoint { x: 180, y: 150 },
                    IPoint { x: 190, y: 180 },
                    IPoint { x: 180, y: 200 },
                ),
                QuantSeg::Curve(
                    IPoint { x: 160, y: 220 },
                    IPoint { x: 140, y: 220 },
                    IPoint { x: 120, y: 210 },
                ),
                QuantSeg::Curve(
                    IPoint { x: 100, y: 180 },
                    IPoint { x: 95, y: 140 },
                    IPoint { x: 100, y: 100 },
                ),
            ],
        };
        canonicalize_quant_contour_start(&mut curve_with_diag);
        assert_eq!(curve_with_diag.start, IPoint { x: 160, y: 130 });
        assert_eq!(curve_with_diag.segs.len(), 3);
        assert!(
            curve_with_diag
                .segs
                .iter()
                .all(|s| matches!(s, QuantSeg::Curve(..)))
        );

        // Mask-grouped ordering keeps matching hintmasks contiguous while nearest-neighbor within group.
        let mk_box = |x: i16, y: i16| QuantContour {
            start: IPoint { x, y },
            segs: vec![
                QuantSeg::Line(IPoint { x: x + 20, y }),
                QuantSeg::Line(IPoint { x: x + 20, y: y + 20 }),
                QuantSeg::Line(IPoint { x, y: y + 20 }),
            ],
        };
        let mask_contours = vec![
            mk_box(100, 100), // c0: mask A
            mk_box(105, 110), // c1: mask B (spatially closest to c0, different mask)
            mk_box(300, 300), // c2: mask A
            mk_box(800, 800), // c3: mask B (far from c2)
        ];
        let masks = vec![vec![0x01], vec![0x02], vec![0x01], vec![0x02]];
        let order = compute_contour_order(&mask_contours, Some(&masks), Some(&masks));
        assert_eq!(order, vec![0, 2, 1, 3]);
    }

    #[test]
    fn synced_hygiene_snaps_handles_collapses_hairpins_and_rotates_start_uniformly() {
        // 4 masters with near-axis handles, an exact needle hairpin, and a diagonal closing line.
        let mk = |w: i16, dy_off: i16| QuantContour {
            start: IPoint { x: 100, y: 100 },
            segs: vec![
                QuantSeg::Curve(
                    IPoint { x: 140, y: 100 + dy_off },
                    IPoint { x: 200 + w - 1, y: 160 },
                    IPoint { x: 200 + w, y: 200 },
                ),
                QuantSeg::Line(IPoint { x: 200 + w + 8, y: 200 }),
                QuantSeg::Line(IPoint { x: 200 + w, y: 200 }),
                QuantSeg::Line(IPoint { x: 200 + w, y: 300 }),
                QuantSeg::Line(IPoint { x: 100, y: 100 }),
            ],
        };

        let mut masters = vec![mk(0, 1), mk(4, 1), mk(8, -1), mk(16, 1)];
        hygiene_quant_contours_synced(&mut masters, 1, 1000);
        let ref_len = masters[0].segs.len();
        for (m, c) in masters.iter().enumerate() {
            assert_eq!(c.segs.len(), ref_len, "master {m} segment count diverged");
            let QuantSeg::Curve(c1, c2, p3) = c.segs[0] else {
                panic!("master {m} expected Curve at seg 0");
            };
            assert_eq!(c1.y, c.start.y, "master {m} incoming handle y should snap");
            assert_eq!(c2.x, p3.x, "master {m} outgoing handle x should snap");
            assert!(!c.segs.iter().any(|s| matches!(s, QuantSeg::Line(p) if p.x > 200 + 16)));
        }

        // Outlier master with off-axis handle (dy=4) blocks desynchronized snap across all masters.
        let mut guarded = vec![mk(0, 1), mk(4, 4), mk(8, 1), mk(16, 1)];
        snap_quant_handles_synced(&mut guarded, 1000);
        for (m, c) in guarded.iter().enumerate() {
            let QuantSeg::Curve(c1, _, _) = c.segs[0] else {
                panic!("master {m} expected Curve");
            };
            assert_ne!(
                c1.y, c.start.y,
                "master {m} incoming handle should NOT snap when outlier master exceeds snap tol"
            );
        }

        // Start rotation places the costliest shared explicit line as the free implicit close.
        let mk_rot = |dx: i16| QuantContour {
            start: IPoint { x: 100, y: 100 },
            segs: vec![
                QuantSeg::Line(IPoint { x: 100 + dx + 450, y: 270 }), // diagonal 2-arg costly line
                QuantSeg::Curve(
                    IPoint { x: 560 + dx, y: 290 },
                    IPoint { x: 550 + dx, y: 340 },
                    IPoint { x: 520 + dx, y: 360 },
                ),
                QuantSeg::Curve(
                    IPoint { x: 400 + dx, y: 380 },
                    IPoint { x: 200 + dx, y: 250 },
                    IPoint { x: 100, y: 100 },
                ),
            ],
        };
        let mut rot_masters = vec![mk_rot(0), mk_rot(10), mk_rot(20), mk_rot(30)];
        canonicalize_quant_contour_start_synced(&mut rot_masters, 1);
        for (m, c) in rot_masters.iter().enumerate() {
            assert_eq!(c.segs.len(), 2, "master {m} diagonal line should become implicit close");
            assert!(
                c.segs.iter().all(|s| matches!(s, QuantSeg::Curve(..))),
                "master {m} should keep unbroken curve chain"
            );
        }
    }

    #[test]
    fn static_master_jitter_snaps_span_1_and_preserves_span_2() {
        let mk = |sx: i16, sy: i16, lx: i16, ly: i16, c1x: i16, p3y: i16| QuantContour {
            start: IPoint { x: sx, y: sy },
            segs: vec![
                QuantSeg::Line(IPoint { x: lx, y: ly }),
                QuantSeg::Curve(
                    IPoint { x: c1x, y: 310 },
                    IPoint { x: 290, y: 320 },
                    IPoint { x: 300, y: p3y },
                ),
            ],
        };
        // start.x: non-monotonic span=1 ([101, 100, 100, 101]) -> snap all to def_idx (1) = 100
        // start.y: span=2 ([199, 200, 200, 201]) -> preserve!
        // seg0.x:  non-monotonic span=1 ([250, 251, 251, 250]) -> snap all to def_idx (1) = 251
        // seg0.y:  span=2 ([400, 400, 401, 402]) -> preserve!
        // seg1.c1.x (off-curve): monotonic span=1 ([280, 280, 281, 281]) -> snap all to def_idx (1) = 280
        // seg1.p3.y (on-curve):  monotonic span=1 ([300, 300, 301, 301]) -> preserve!
        let mut cs = vec![
            mk(101, 199, 250, 400, 280, 300),
            mk(100, 200, 251, 400, 280, 300),
            mk(100, 200, 251, 401, 281, 301),
            mk(101, 201, 250, 402, 281, 301),
        ];
        snap_static_master_jitter_synced(&mut cs, 1);
        assert!(cs.iter().all(|c| c.start.x == 100));
        assert_eq!(
            cs.iter().map(|c| c.start.y).collect::<Vec<_>>(),
            vec![199, 200, 200, 201]
        );
        for (m, c) in cs.iter().enumerate() {
            let QuantSeg::Line(p) = c.segs[0] else {
                unreachable!();
            };
            assert_eq!(p.x, 251, "master {m} seg0.x non-monotonic span=1 should snap to def=251");
        }
        let ys: Vec<i16> = cs
            .iter()
            .map(|c| match c.segs[0] {
                QuantSeg::Line(p) => p.y,
                _ => unreachable!(),
            })
            .collect();
        assert_eq!(ys, vec![400, 400, 401, 402]);
        let c1xs: Vec<i16> = cs
            .iter()
            .map(|c| match c.segs[1] {
                QuantSeg::Curve(c1, _, _) => c1.x,
                _ => unreachable!(),
            })
            .collect();
        assert_eq!(c1xs, vec![280, 280, 280, 280]);
        let p3ys: Vec<i16> = cs
            .iter()
            .map(|c| match c.segs[1] {
                QuantSeg::Curve(_, _, p3) => p3.y,
                _ => unreachable!(),
            })
            .collect();
        assert_eq!(p3ys, vec![300, 300, 301, 301]);
    }
}
