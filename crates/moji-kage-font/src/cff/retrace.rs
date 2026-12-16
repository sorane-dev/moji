//! Trim short retraced segments introduced by rounding a ribbon cap.
//!
//! A line A -> B followed by a cubic starting exactly back towards A
//! leaves a zero-angle cusp. Some CFF rasterizers expand that join far
//! outside the glyph when stem darkening is active. Never touch a normal
//! corner. Only discard a prefix whose *entire control polygon* lies
//! within half a font unit of the line it retraces.
use super::{IPoint, QuantSeg};
use kurbo::Point;

fn point(p: IPoint) -> Point {
    Point::new(f64::from(p.x), f64::from(p.y))
}

fn round(p: Point) -> IPoint {
    // De Casteljau subdivision stays within the original i16 control hull.
    IPoint {
        x: p.x.round() as i16,
        y: p.y.round() as i16,
    }
}

fn remove_turn(a: IPoint, b: IPoint, next: QuantSeg, max_span: f64) -> Option<QuantSeg> {
    let first = match next {
        QuantSeg::Line(c) | QuantSeg::Curve(c, ..) => c,
    };
    let (p, q, r) = (point(a), point(b), point(first));
    let u = q - p;
    let v = r - q;
    // Exact comparisons: products of 16-bit coordinate differences are
    // exactly representable as f64, even for points near the design limits.
    if u.cross(v) != 0.0 || u.dot(v) >= 0.0 || u.hypot2() > max_span * max_span {
        return None;
    }
    let QuantSeg::Curve(_, c2, end) = next else {
        return Some(next);
    };
    let (s, t) = (point(c2), point(end));
    let split = |x| {
        let a = q.lerp(r, x);
        let b = r.lerp(s, x);
        let c = s.lerp(t, x);
        let d = a.lerp(b, x);
        let e = b.lerp(c, x);
        (a, d, d.lerp(e, x), e, c)
    };
    // Leave long folds or loops to the designer. Look for a point above
    // A (projected onto AB) in the first half of the cubic.
    let (mut lo, mut hi) = (0.0, 0.5);
    if (split(hi).2 - p).dot(u) > 0.0 {
        return None;
    }
    for _ in 0..28 {
        let mid = (lo + hi) * 0.5;
        if (split(mid).2 - p).dot(u) > 0.0 {
            lo = mid;
        } else {
            hi = mid;
        }
    }
    let (x, y, z, m, n) = split(hi);
    let close = |w: Point| {
        let f = ((w - p).dot(u) / u.hypot2()).clamp(0., 1.);
        w.distance_squared(p.lerp(q, f)) <= 0.25
    };
    if !close(x) || !close(y) || z.distance_squared(p) > 0.25 {
        return None;
    }
    // z rounds to A. Re-quantize only the control points of the suffix;
    // the end point, the remainder and neighbouring strokes stay fixed.
    Some(QuantSeg::Curve(round(m), round(n), end))
}

pub(super) fn trim(start: IPoint, segs: &mut Vec<QuantSeg>, upem: u16) {
    let limit = f64::from(upem) / 40.;
    let mut i = 0;
    let mut a = start;
    while i + 1 < segs.len() {
        if let QuantSeg::Line(b) = segs[i]
            && let Some(tail) = remove_turn(a, b, segs[i + 1], limit)
        {
            segs.remove(i);
            if tail == QuantSeg::Line(a) {
                segs.remove(i);
            } else {
                segs[i] = tail;
            }
            continue;
        }
        a = match segs[i] {
            QuantSeg::Line(p) | QuantSeg::Curve(_, _, p) => p,
        };
        i += 1;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use QuantSeg::{Curve, Line};

    fn p(x: i16, y: i16) -> IPoint {
        IPoint { x, y }
    }

    #[test]
    fn folds_at_caps_are_cut_at_the_return_to_the_edge() {
        let a = p(100, 100);
        let b = p(108, 108);
        let end = p(60, 60);
        let extra = Line(p(20, 35));
        let mut q = vec![Line(a), Line(b), Curve(p(92, 92), p(76, 76), end), extra];
        trim(p(155, 89), &mut q, 1000);
        assert_eq!(q.len(), 3);
        assert_eq!(q[0], Line(a));
        let Curve(x, y, z) = q[1] else {
            panic!("expected a cubic")
        };
        assert!(x.x < 100 && x.x == x.y && x.x > y.x && y.x == y.y);
        assert_eq!(z, end);
        assert_eq!(q[2], extra);
        let mut line = vec![Line(b), Line(end), extra];
        trim(a, &mut line, 1000);
        assert_eq!(line, vec![Line(end), extra]);
    }

    #[test]
    fn ordinary_corners_and_visible_folds_survive() {
        let a = p(100, 100);
        for (b, c, d) in [
            (p(108, 108), p(85, 86), p(72, 72)),     // non-collinear
            (p(108, 108), p(119, 119), p(125, 125)), // same direction
            (p(108, 108), p(99, 99), p(90, 180)),    // visible loop
            (p(135, 135), p(104, 104), p(83, 83)),   // long
        ] {
            let mut q = vec![Line(b), Curve(c, d, p(65, 65))];
            let expected = q.clone();
            trim(a, &mut q, 1000);
            assert_eq!(q, expected);
        }
    }
}
