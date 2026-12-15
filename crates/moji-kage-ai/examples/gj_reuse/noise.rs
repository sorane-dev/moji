//! Bounded placement of one axis with a possible interior KAGE pivot.
use super::Axis;

// ±2 KAGE units plus input quantization to tenths.
pub(super) const BAND: f64 = 2.0501;

// Every lower bound on translation must be <= every upper bound. Each
// pair yields a lower or upper bound on scale, or a contradiction.
pub(super) fn scales(pairs: &[(f64, f64)], tol: f64) -> Option<(f64, f64)> {
    let (mut low, mut high) = (0.12_f64, 2.0_f64);
    let mut constrain = |dx: f64, dy: f64| {
        if dx > 0. {
            low = low.max(dy / dx);
        } else if dx < 0. {
            high = high.min(dy / dx);
        } else if dy > 0. {
            return false;
        }
        low <= high
    };
    for &(u, v) in pairs {
        if !constrain(u - 200., v - tol - 420.) || !constrain(-u, -220. - v - tol) {
            return None;
        }
        for &(x, y) in pairs {
            if !constrain(u - x, v - y - 2. * tol) {
                return None;
            }
        }
    }
    Some((low, high))
}

// Choose a feasible scale close to the unconstrained least-squares fit,
// then project the mean translation onto the common interval.
fn solve(pairs: &[(f64, f64)], source: i32, dest: i32) -> Option<(Axis, f64)> {
    let (low, high) = scales(pairs, BAND)?;
    let (mut x, mut y, mut xx, mut xy) = (0., 0., 0., 0.);
    for &(u, v) in pairs {
        x += u;
        y += v;
        xx += u * u;
        xy += u * v;
    }
    let n = pairs.len() as f64;
    let var = xx - x * x / n;
    if var < 16. * n {
        return None;
    }
    let scale = ((xy - x * y / n) / var).clamp(low, high);
    let (mut left, mut right) = (-220_f64, 420. - 200. * scale);
    for &(u, v) in pairs {
        let t = v - u * scale;
        left = left.max(t - BAND);
        right = right.min(t + BAND);
    }
    if left > right + 1e-8 {
        return None;
    }
    let start = ((y - x * scale) / n).max(left).min(right);
    let loss = pairs
        .iter()
        .map(|&(u, v)| (v - start - u * scale).powi(2))
        .sum();
    Some((
        Axis {
            start: start as f32,
            end: (start + 200. * scale) as f32,
            source,
            dest,
        },
        loss,
    ))
}

pub(super) fn axis(pairs: &[(f64, f64)]) -> Option<Axis> {
    let &(lo, left) = pairs.iter().min_by(|a, b| a.0.total_cmp(&b.0))?;
    let &(hi, right) = pairs.iter().max_by(|a, b| a.0.total_cmp(&b.0))?;
    if hi - lo < 8. {
        return None;
    }
    // Positive scaling and an interior pivot preserve coordinate order.
    for &(x, y) in pairs {
        if pairs.iter().any(|&(u, v)| u <= x && v > y + 2. * BAND) {
            return None;
        }
    }
    if let Some((plain, _)) = solve(pairs, 100, 100) {
        return Some(plain);
    }
    if right <= left {
        return None;
    }
    let scale = (right - left) / (hi - lo);
    let mut basis = Vec::with_capacity(pairs.len());
    let mut warped = Vec::with_capacity(pairs.len());
    let mut best = None;
    let mut loss = f64::INFINITY;
    for pivot in 1..200 {
        let p = pivot as f64;
        if p <= lo + 1. || p >= hi - 1. {
            continue;
        }
        // Interpolation between the two observed extremes can be off by
        // BAND. The target can be off by another BAND. Intersect these
        // necessary intervals before testing integer displacements.
        let mut lower = lo.floor().max(0.) + 1. - p;
        let mut upper = hi.ceil().min(200.) - 1. - p;
        basis.clear();
        for &(u, v) in pairs {
            let w = ((u - lo) / (p - lo)).min((hi - u) / (hi - p));
            basis.push(w);
            if w > 0. {
                let err = v - left - scale * (u - lo);
                lower = lower.max((err - 2. * BAND) / (scale * w));
                upper = upper.min((err + 2. * BAND) / (scale * w));
                if lower > upper {
                    break;
                }
            }
        }
        if lower > upper {
            continue;
        }
        for delta in lower.ceil() as i32..=upper.floor() as i32 {
            if delta == 0 {
                continue;
            }
            warped.clear();
            warped.extend(
                pairs
                    .iter()
                    .zip(&basis)
                    .map(|(&(x, y), w)| (x + w * delta as f64, y)),
            );
            if let Some((axis, error)) = solve(&warped, pivot, pivot + delta)
                && error < loss
            {
                loss = error;
                best = Some(axis);
            }
        }
    }
    best
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn do_not_bend_affine_or_impossible_axes() {
        let plain = axis(&[(0., 1.), (100., 98.), (100., 102.), (200., 199.)]).unwrap();
        assert_eq!(plain.source, plain.dest);
        assert!(axis(&[(0., 0.), (100., 140.), (100., 145.), (200., 200.)]).is_none());
        assert!(axis(&[(0., 0.), (100., 140.), (120., 130.), (200., 200.)]).is_none());
        assert!(axis(&[(10., 0.), (13., 40.)]).is_none());
        assert!(axis(&[]).is_none());
    }
}
