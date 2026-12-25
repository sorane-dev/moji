//! Fit short runs in arc-length order. A control polygon with very long arms
//! can jump across a counter despite interpolating the sampled vertices. Avoid
//! these fits, check the spans between samples, and split at the worst point.

use kurbo::{BezPath, PathEl, Point, Vec2, flatten};

fn bezier(a: Point, b: Point, c: Point, d: Point, t: f64) -> Point {
    a.lerp(b, t)
        .lerp(b.lerp(c, t), t)
        .lerp(b.lerp(c, t).lerp(c.lerp(d, t), t), t)
}

fn fit(p: &[Point], tol: f64) -> Result<PathEl, usize> {
    let n = p.len() - 1;
    let (a, d) = (p[0], p[n]);
    if n == 1 {
        return Ok(PathEl::LineTo(d));
    }
    let length = (d - a).hypot();
    let mut arc = Vec::with_capacity(p.len());
    arc.push(0.);
    let mut distance = 0.;
    let mut line_error = 0.;
    let mut split = 1;
    for (i, pair) in p.windows(2).enumerate() {
        distance += (pair[1] - pair[0]).hypot();
        arc.push(distance);
        if i + 1 < n {
            let t = ((pair[1] - a).dot(d - a) / length.powi(2).max(1e-20)).clamp(0., 1.);
            let err = (pair[1] - a.lerp(d, t)).hypot();
            if err > line_error {
                line_error = err;
                split = i + 1;
            }
        }
    }
    if line_error <= tol && distance <= length + 2. * tol {
        return Ok(PathEl::LineTo(d));
    }
    if n < 4 || length < distance * 0.56 {
        return Err(split);
    }
    let mut times: Vec<_> = arc.iter().map(|x| x / distance).collect();
    for round in 0..4 {
        let (mut aa, mut ab, mut bb) = (0., 0., 0.);
        let (mut u, mut v) = (Vec2::ZERO, Vec2::ZERO);
        for i in 1..n {
            let t = times[i];
            let w = arc[i + 1] - arc[i - 1];
            let b1 = 3. * t * (1. - t).powi(2);
            let b2 = 3. * t * t * (1. - t);
            let rhs = p[i].to_vec2() - a.to_vec2() * (1. - t).powi(3) - d.to_vec2() * t.powi(3);
            aa += w * b1 * b1;
            ab += w * b1 * b2;
            bb += w * b2 * b2;
            u += rhs * (b1 * w);
            v += rhs * (b2 * w);
        }
        let det = aa * bb - ab * ab;
        if det < 1e-14 {
            return Err(split);
        }
        let b = ((u * bb - v * ab) / det).to_point();
        let c = ((v * aa - u * ab) / det).to_point();
        let arms = (b - a).hypot() + (c - b).hypot() + (d - c).hypot();
        if !arms.is_finite() || arms > 1.6 * distance {
            return Err(split);
        }
        let mut worst = 0.;
        for i in 0..n {
            let t = times[i];
            let q = bezier(a, b, c, d, t);
            let err = (q - p[i]).hypot();
            let mid = bezier(a, b, c, d, (t + times[i + 1]) * 0.5);
            let edge = p[i + 1] - p[i];
            let s = ((mid - p[i]).dot(edge) / edge.hypot2().max(1e-16)).clamp(0., 1.);
            let gap = (mid - p[i].lerp(p[i + 1], s)).hypot();
            if err > worst {
                worst = err;
                split = i.clamp(1, n - 1);
            }
            if gap > worst {
                worst = gap;
                split = (i + 1).min(n - 1);
            }
        }
        if worst <= tol {
            return Ok(PathEl::CurveTo(b, c, d));
        }
        if round == 3 || worst > 10. * tol {
            break;
        }
        for i in 1..n {
            let t = times[i];
            let tangent =
                ((b - a) * (1. - t).powi(2) + (c - b) * (2. * t * (1. - t)) + (d - c) * t.powi(2))
                    * 3.;
            let err = p[i] - bezier(a, b, c, d, t);
            let update = err.dot(tangent) / tangent.hypot2().max(1e-14);
            times[i] = (t + update).clamp((times[i - 1] + t) * 0.5, (times[i + 1] + t) * 0.5);
        }
    }
    Err(split)
}

fn contour(p: &mut Vec<Point>, tolerance: f64, cosine: f64, out: &mut BezPath) {
    if p.len() < 3 {
        p.clear();
        return;
    }
    if (p[0] - *p.last().unwrap()).hypot2() < 1e-14 {
        p.pop();
    }
    if p.len() < 3 {
        p.clear();
        return;
    }
    let n = p.len();
    let mut corners = Vec::new();
    for i in 0..n {
        let before = p[i] - p[(i + n - 1) % n];
        let after = p[(i + 1) % n] - p[i];
        if before.dot(after) < cosine * before.hypot() * after.hypot() {
            corners.push(i);
        }
    }
    let shift = corners.first().copied().unwrap_or(0);
    p.rotate_left(shift);
    for idx in &mut corners {
        *idx -= shift;
    }
    if corners.is_empty() {
        corners.push(0);
    }
    if corners.len() < 2 {
        corners.push(n / 2);
    }
    p.push(p[0]);
    corners.push(n);
    out.move_to(p[0]);
    for bounds in corners.windows(2) {
        let mut work = vec![(bounds[0], bounds[1])];
        while let Some((start, end)) = work.pop() {
            match fit(&p[start..=end], tolerance) {
                Ok(segment) => out.push(segment),
                Err(i) => {
                    work.push((start + i, end));
                    work.push((start, start + i));
                }
            }
        }
    }
    out.close_path();
    p.clear();
}

pub(super) fn simplify(path: &BezPath, tolerance: f64, cosine: f64) -> BezPath {
    let mut out = BezPath::new();
    let mut p = Vec::new();
    flatten(
        path.iter(),
        (tolerance * 0.2).clamp(0.004, 0.04),
        |e| match e {
            PathEl::MoveTo(a) => p.push(a),
            PathEl::LineTo(a) => {
                let base = *p.last().unwrap();
                let length = (a - base).hypot();
                if length > 1e-7 {
                    let steps = (length / 2.).ceil() as usize;
                    for k in 1..=steps {
                        p.push(base.lerp(a, k as f64 / steps as f64));
                    }
                }
            }
            PathEl::ClosePath => contour(&mut p, tolerance, cosine, &mut out),
            _ => unreachable!(),
        },
    );
    out
}
