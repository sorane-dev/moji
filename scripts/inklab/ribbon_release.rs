//! Continue a lifted stem into an exposed end seen on another letter.
//! Split two real cubics at the level just above a return. Keep all joins
//! outside that interval exactly as they were, including handle lengths.
use super::{P, clamp, length, minus, plus, times, xyz};
type Curve = [P; 4];

fn between(a: P, b: P, t: f64) -> P {
    plus(times(a, 1. - t), times(b, t))
}
fn pair(c: Curve, t: f64) -> (Curve, Curve) {
    let [a, b, c, d] = c;
    let p = between(a, b, t);
    let q = between(b, c, t);
    let r = between(c, d, t);
    let s = between(p, q, t);
    let u = between(q, r, t);
    let z = between(s, u, t);
    ([a, p, s, z], [z, u, r, d])
}
fn local(c: Curve, y: f64) -> (Curve, Curve) {
    let mut lo = 0.;
    let mut hi = 1.;
    for _ in 0..38 {
        let t = 0.5 * (lo + hi);
        let (p, _) = pair(c, t);
        if (p[3][1] > y) == (c[0][1] > y) {
            lo = t
        } else {
            hi = t
        }
    }
    pair(c, 0.5 * (lo + hi))
}
fn read(x: &[f64], i: usize) -> Curve {
    let k = i * 6;
    [
        xyz(x, k),
        xyz(x, k + 2),
        xyz(x, k + 4),
        xyz(x, (k + 6) % x.len()),
    ]
}
fn write(x: &mut [f64], i: usize, c: Curve) {
    let n = x.len() / 6;
    for (j, p) in c.into_iter().take(3).enumerate() {
        let k = (i % n) * 6 + 2 * j;
        x[k..k + 2].copy_from_slice(&p);
    }
}
fn fill(x: &mut [f64], mut i: usize, count: usize, mut curve: Curve) {
    for k in (2..=count).rev() {
        let (first, last) = pair(curve, 1. / k as f64);
        write(x, i, first);
        i += 1;
        curve = last;
    }
    write(x, i, curve)
}
fn bridge(a: P, b: P, arm: P, tilt: f64) -> Curve {
    let size = length(minus(b, a));
    let unit = times(arm, 1. / length(arm).max(1e-8));
    let next = times([tilt, 1.], 1. / (1. + tilt * tilt).sqrt());
    let head = if unit[1] < 0.36 { next } else { unit };
    [
        a,
        plus(a, times(head, 0.37 * size)),
        minus(b, times(next, 0.28 * size)),
        b,
    ]
}

fn attach(x: &mut [f64], v: &[f64]) -> bool {
    let (tx, ty, angle, h, tilt, mid, cx, w, g) =
        (v[0], v[1], v[2], v[3], v[4], v[5], v[6], v[7], v[8]);
    let n = x.len() / 6;
    let cut = mid - 0.83 * g.max(5.);
    if n < 7
        || !(2.0..=26.).contains(&h)
        || angle.abs() > 1.
        || !(0.22..2.5).contains(&(1. - angle * tilt))
    {
        return false;
    }
    let mut entry = None;
    let mut exit = None;
    let mut left = 130_f64;
    let mut right = 0_f64;
    for i in 0..n {
        let [a, _, _, b] = read(x, i);
        if a[1] > cut {
            left = left.min(a[0]);
            right = right.max(a[0]);
            if (a[0] - cx).abs() > w * 0.79 || a[1] > mid + 1.6 * g {
                return false;
            }
            if b[1] <= cut && exit.replace(i).is_some() {
                return false;
            }
        } else if b[1] > cut && entry.replace(i).is_some() {
            return false;
        }
    }
    let (Some(i), Some(j)) = (entry, exit) else {
        return false;
    };
    let count = (j + n - i) % n;
    if count < 4 || right - left < 0.62 * w || count > n / 2 || left > cx - 0.18 * w {
        return false;
    }
    let (start, _) = local(read(x, i), cut);
    let (_, end) = local(read(x, j), cut);
    let (a, b) = (start[3], end[0]);
    let gap = (a[0] - b[0]).abs();
    let distance = ty - cut;
    if gap < h * 0.55 || gap > h * 1.83 || distance < 0.43 * h || distance > 2.9 * h {
        return false;
    }
    let continuation = (a[0] + b[0]) * 0.5 + tilt * distance;
    if (tx - continuation).abs() > h * 1.27 {
        return false;
    }
    let adj = clamp(tx - continuation, h * 0.13);
    let tip = [continuation + adj, ty];
    let side = 0.5 * h * (1. + tilt * tilt).sqrt() / (1. - angle * tilt) * (a[0] - b[0]).signum();
    let normal = [side, side * angle];
    let p = plus(tip, normal);
    let q = minus(tip, normal);
    if p[1].min(q[1]) < cut + 1. {
        return false;
    }
    let enter = bridge(a, p, minus(a, start[2]), tilt);
    let mut leave = bridge(b, q, minus(b, end[1]), tilt);
    leave.reverse();
    let cap = [p, between(p, q, 1. / 3.), between(p, q, 2. / 3.), q];
    let before = (count - 2) / 2;
    let after = count - 2 - before;
    write(x, i, start);
    fill(x, i + 1, before, enter);
    write(x, i + before + 1, cap);
    fill(x, i + before + 2, after, leave);
    write(x, j, end);
    true
}

pub(super) fn release(a: &[f64], rings: usize) -> Option<Vec<f64>> {
    if rings == 0
        || rings > 128
        || a.len() < 9 + rings
        || a.iter().any(|t| !t.is_finite() || t.abs() > 5000.)
    {
        return None;
    }
    let sizes = &a[..rings];
    if sizes.iter().any(|&h| h < 1. || h > 4096. || h != h.round()) {
        return None;
    }
    let n = sizes.iter().map(|&h| h as usize).sum::<usize>() * 6;
    if a.len() != rings + n + 9 && a.len() != rings + n + 16 {
        return None;
    }
    let (x, tip) = a[rings..].split_at(n);
    let mut result = x.to_vec();
    let mut offset = 0;
    let mut done = false;
    for &k in sizes {
        let end = offset + 6 * (k as usize);
        if through(&mut result[offset..end], tip).is_some() || attach(&mut result[offset..end], tip)
        {
            if done {
                return None;
            }
            done = true
        }
        offset = end;
    }
    done.then_some(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn subcurves() {
        let curve = [[6., 12.], [8., 9.], [12., 6.], [17., 2.]];
        let (p, q) = local(curve, 7.);
        assert!(length(minus(p[3], q[0])) < 1e-10);
        assert!((p[3][1] - 7.).abs() < 1e-8);
    }
}

/// Reuse the centre and pressure of a strongly corresponding stem when
/// the measured end is exposed and the other mark is a straight bar.
fn through(x: &mut [f64], v: &[f64]) -> Option<()> {
    if v.len() != 16 {
        return None;
    }
    let n = x.len() / 6;
    let low = v[9];
    let high = v[1];
    let span = high - low;
    if span < 32. || n < 12 {
        return None;
    }
    let mut levels = Vec::<(f64, f64)>::new();
    for i in 0..n {
        let [a, b, c, d] = read(x, i);
        if [b, c, d].iter().any(|p| (p[1] - a[1]).abs() > 1e-6) {
            continue;
        }
        let width = (a[0] - d[0]).abs();
        if let Some(z) = levels.iter_mut().find(|z| (z.0 - a[1]).abs() < 1e-6) {
            z.1 += width;
        } else {
            levels.push((a[1], width))
        }
    }
    levels.retain(|w| w.1 > 32. && w.0 > low + 6. && w.0 < high - 8.);
    levels.sort_by(|a, b| a.0.total_cmp(&b.0));
    if levels.len() != 2 || levels[1].0 - levels[0].0 > 30. {
        return None;
    }
    // A folded return makes the last samples of a paired stem spuriously
    // wide. The independent measurement of the exposed cut anchors its tip.
    let close = v[10] + v[11] + v[12];
    let retreat = clamp(v[0] - close, 4.) * 0.77;
    let mut candidate = x.to_vec();
    for (up, (base, _)) in [(true, levels[0]), (false, levels[1])] {
        let sign = if up { -1. } else { 1. };
        let extreme = if up { low } else { high };
        let slope = if up { 0. } else { v[2] };
        let mut a = None;
        let mut b = None;
        for i in 0..n {
            let [p, _, _, q] = read(x, i);
            if (p[1] - base).abs() < 1e-6 && (q[1] - base) * sign > 1e-6 {
                if a.replace(i).is_some() {
                    return None;
                }
            } else if (p[1] - base) * sign > 1e-6 && (q[1] - base).abs() < 1e-6 {
                if b.replace((i + 1) % n).is_some() {
                    return None;
                }
            }
            if (p[1] - base) * sign > 1e-6 && (p[1] - extreme) * sign > v[3] * 1.35 {
                return None;
            }
        }
        let i = a?;
        let j = b?;
        let count = (j + n - i) % n;
        if count < 4 || count > n / 2 {
            return None;
        }
        let first = x[i * 6];
        let last = x[j * 6];
        let mut sides = [[[0.; 2]; 4]; 2];
        let mut shift = [(0., 0.); 2];
        for (z, side) in [-1., 1.].into_iter().enumerate() {
            let a = v[10] + side * v[13] * 0.5;
            let b = v[11] + side * v[14] * 0.5;
            let c = v[12] + retreat + side * v[15] * 0.5;
            let position = |y: f64| {
                let t = (y - low) / span;
                [a + b * t + c * t * t, y]
            };
            let direction = |y: f64| [(b + 2. * c * (y - low) / span) / span, 1.];
            let mid = if up { v[10] } else { close + retreat };
            let mut y = extreme;
            for _ in 0..12 {
                y = extreme + slope * (position(y)[0] - mid)
            }
            if (y - extreme).abs() > v[3] * 0.62 {
                return None;
            }
            let p = position(base);
            let q = position(y);
            let h = (y - base) / 3.;
            let tangent = plus(p, times(direction(base), h));
            let handle = minus(q, times(direction(y), h));
            sides[z] = [p, tangent, handle, q];
            shift[z] = (
                if z == 0 {
                    first.min(last)
                } else {
                    first.max(last)
                },
                p[0],
            );
        }
        if shift[1].1 - shift[0].1 < 1. {
            return None;
        }
        // Move the two joins on the straight, preserving the order of
        // every intermediate handle on that same edge.
        for (z, (old, new)) in shift.into_iter().enumerate() {
            let side = if z == 0 { -1. } else { 1. };
            let locs: Vec<usize> = (0..x.len())
                .step_by(2)
                .filter(|&k| (x[k + 1] - base).abs() < 1e-6 && (x[k] - old) * side >= -1e-6)
                .collect();
            let len = locs.iter().map(|&k| (x[k] - old) * side).fold(0., f64::max);
            let limit = old + len * side;
            if len < 3. || (limit - new) * side < 2. || (new - old).abs() > 1.2 * v[3] {
                return None;
            }
            for k in locs {
                candidate[k] = limit + (x[k] - limit) * (new - limit) / (old - limit)
            }
        }
        let idx = usize::from(first > last);
        let one = sides[idx];
        let mut other = sides[1 - idx];
        let (p, q) = (one[3], other[3]);
        other.reverse();
        let before = (count - 1) / 2;
        let after = count - 1 - before;
        fill(&mut candidate, i, before, one);
        write(
            &mut candidate,
            i + before,
            [p, between(p, q, 1. / 3.), between(p, q, 2. / 3.), q],
        );
        fill(&mut candidate, i + before + 1, after, other);
    }
    x.copy_from_slice(&candidate);
    Some(())
}
