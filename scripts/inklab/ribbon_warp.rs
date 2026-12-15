//! Place a smooth displacement field around measured marks on a typed glyph.
//! Keep the coordinates of joins shared. Transport both adjacent handles
//! through the same local map, preserving the intentional direction changes.
mod ribbon_balance;
mod ribbon_edge;
mod ribbon_release;
use std::cell::RefCell;
type P = [f64; 2];

fn length(x: P) -> f64 {
    (x[0] * x[0] + x[1] * x[1]).sqrt()
}
fn plus(x: P, y: P) -> P {
    [x[0] + y[0], x[1] + y[1]]
}
fn minus(x: P, y: P) -> P {
    [x[0] - y[0], x[1] - y[1]]
}
fn times(x: P, t: f64) -> P {
    [x[0] * t, x[1] * t]
}
fn xyz(a: &[f64], i: usize) -> P {
    [a[i], a[i + 1]]
}
fn direction(p: P, vert: bool) -> P {
    if vert { [p[1], p[0]] } else { p }
}
fn clamp(h: f64, a: f64) -> f64 {
    h.clamp(-a, a)
}
fn mix(a: f64, b: f64, t: f64) -> f64 {
    a + (b - a) * t
}
fn evaluate(x: &[f64; 10], t: f64) -> P {
    let b = t * t - 1. / 3.;
    let c = t * (t * t - 0.6);
    let y = x[3] + x[5] * (0.5 * t * x[0] - x[1] * b + x[2] * c);
    let h = x[6].exp() * (1. + t * x[7] + b * x[8] + c * x[9]).clamp(0.38, 2.);
    [y, h]
}
struct Mark {
    vertical: bool,
    trust: f64,
    rigid: f64,
    square: bool,
    before: [f64; 10],
    after: [f64; 10],
}
impl Mark {
    fn parse(z: &[f64], opt: &[f64]) -> Option<Self> {
        let strength = z[1].clamp(0., 1.);
        let rigid = (z[2] * opt[6]).clamp(0., 1.);
        let old: [f64; 10] = z[4..14].try_into().ok()?;
        let desired = &z[14..24];
        if !(12.0..=136.).contains(&old[5]) || old[6].abs() > 5. {
            return None;
        }
        let size = old[5];
        let mut next = old;
        for i in 0..10 {
            let factor = match i {
                0 => mix(opt[0], 1., rigid),
                1 => mix(opt[1], 1., rigid),
                2 => mix(0.65 * opt[1], 1., rigid),
                3 | 4 => opt[2],
                5 => opt[3],
                6 => opt[4],
                _ => mix(opt[5], 1., rigid),
            };
            let bound = [
                0.16,
                0.12,
                0.11,
                7.,
                8.,
                size * 0.24,
                0.33,
                0.41,
                0.47,
                0.56,
            ][i];
            next[i] += factor * clamp(desired[i] - old[i], bound);
        }
        Some(Mark {
            vertical: z[0] > 0.5,
            square: z[3] >= 0.52,
            trust: strength,
            rigid,
            before: old,
            after: next,
        })
    }
    fn suggest(&self, p: P, numerator: &mut P, denominator: &mut P) {
        let [x, y] = direction(p, self.vertical);
        let a = &self.before;
        let r = &self.after;
        let t = 2. * (x - a[4]) / a[5];
        if t.abs() > 2.5 {
            return;
        }
        let v = clamp(t, 1.025);
        let [m, h] = evaluate(a, v);
        let [n, w] = evaluate(r, v);
        let dist = (y - m).abs();
        let gap = (dist - 0.55 * h).max(0.);
        let over = ((t.abs() - 1.) * a[5] * 0.5).max(0.);
        let radius = 3.0 + 0.38 * h;
        let focus = 1. / (1. + (gap / radius).powi(2) + (over / radius).powi(2));
        let influence = focus * focus * self.trust;
        if influence < 1e-4 {
            return;
        }
        let along = (r[4] - a[4]) + v * 0.5 * (r[5] - a[5]);
        let delta = n - m + clamp((y - m) / h, 0.66) * (w - h);
        let share = (0.27 + 0.32 * v.abs().powi(2)) * influence;
        let force = influence * (1. + self.rigid * 3.);
        for (j, (val, power)) in [(along, share), (delta, force)].into_iter().enumerate() {
            let k = if self.vertical { 1 - j } else { j };
            numerator[k] += clamp(val, 7.5) * power;
            denominator[k] += power;
        }
    }
}

fn displace(p: P, marks: &[Mark]) -> P {
    let mut num = [0.; 2];
    let mut den = [0.105; 2];
    for mark in marks {
        mark.suggest(p, &mut num, &mut den)
    }
    [num[0] / den[0], num[1] / den[1]]
}

fn bend_loop(a: &[f64], marks: &[Mark], smooth: f64, output: &mut [f64]) {
    let n = a.len() / 6;
    let knots: Vec<P> = (0..n).map(|i| xyz(a, i * 6)).collect();
    let gaps: Vec<f64> = (0..n)
        .map(|i| length(minus(knots[(i + 1) % n], knots[i])))
        .collect();
    let mut u: Vec<P> = knots.iter().map(|&p| displace(p, marks)).collect();
    let mut b = u.clone();
    // Keep very short segments from collapsing. Smooth in the contour's
    // own arclength. A long straight may have only two control knots.
    for _ in 0..3 {
        for i in 0..n {
            let prev = (i + n - 1) % n;
            let next = (i + 1) % n;
            let mut z = u[i];
            for (j, g) in [(prev, gaps[prev]), (next, gaps[i])] {
                let power = 0.255 * smooth / (1. + (g / 4.8).powi(2));
                z = plus(z, times(minus(u[j], u[i]), power))
            }
            b[i] = z
        }
        std::mem::swap(&mut u, &mut b);
    }
    let transport = |i: usize, v: P| {
        let mut xx = 0.078;
        let mut yy = 0.078;
        let mut xy = 0.;
        let mut xu = [0.; 2];
        let mut yu = [0.; 2];
        // Fit one local linear map to the two incident secants. For a
        // smooth segment the least-squares limit is a rank-one update.
        for j in [(i + n - 1) % n, (i + 1) % n] {
            let d = minus(knots[j], knots[i]);
            let change = minus(u[j], u[i]);
            let power = 1. / (d[0] * d[0] + d[1] * d[1] + 0.66);
            xx += power * d[0] * d[0];
            xy += power * d[0] * d[1];
            yy += power * d[1] * d[1];
            xu = plus(xu, times(change, power * d[0]));
            yu = plus(yu, times(change, power * d[1]));
        }
        let det = xx * yy - xy * xy;
        let step = times(
            plus(
                times(xu, yy * v[0] - xy * v[1]),
                times(yu, xx * v[1] - xy * v[0]),
            ),
            1. / det,
        );
        times(step, (0.58 * length(v) / length(step).max(1e-8)).min(1.))
    };
    for i in 0..n {
        let j = (i + 1) % n;
        let t = i * 6;
        let first = transport(i, minus(xyz(a, t + 2), knots[i]));
        let last = transport(j, minus(xyz(a, t + 4), knots[j]));
        for k in 0..2 {
            output[t + k] = a[t + k] + u[i][k];
            output[t + k + 2] = a[t + k + 2] + u[i][k] + first[k];
            output[t + k + 4] = a[t + k + 4] + u[j][k] + last[k];
        }
    }
}

pub fn bend(a: &[f64], rings: usize, count: usize) -> Option<Vec<f64>> {
    if rings == 0
        || rings > 128
        || count > 40
        || a.len() < 11 + rings
        || a.iter().any(|t| !t.is_finite() || t.abs() > 5000.)
    {
        return None;
    }
    let opt = &a[..11];
    let sizes = &a[11..11 + rings];
    if sizes.iter().any(|&h| h < 1. || h > 4096. || h != h.round()) {
        return None;
    }
    let n = sizes.iter().map(|&h| h as usize).sum::<usize>() * 6;
    if a.len() != 11 + rings + n + count * 24 {
        return None;
    }
    let (x, r) = a[11 + rings..].split_at(n);
    let mut marks = Vec::new();
    for z in r.chunks_exact(24) {
        marks.push(Mark::parse(z, opt)?);
    }
    let mut out = vec![0.; n];
    let mut q = 0;
    for &h in sizes {
        let k = q + 6 * h as usize;
        bend_loop(&x[q..k], &marks, opt[7].clamp(0., 1.5), &mut out[q..k]);
        q = k
    }
    ribbon_balance::conserve(x, &mut out, sizes, opt[8].clamp(0., 1.));
    ribbon_edge::flatten(&mut out, sizes, &marks, opt[10].clamp(0., 1.));
    ribbon_balance::anchor(x, &mut out, sizes, opt[9].clamp(0., 1.));
    Some(out)
}

thread_local! {
    static DATA:RefCell<Vec<f64>>=const{RefCell::new(Vec::new())};
}
#[unsafe(no_mangle)]
pub extern "C" fn request(n: usize) -> *mut f64 {
    if n > 250000 {
        return std::ptr::null_mut();
    }
    DATA.with_borrow_mut(|v| {
        v.resize(n, 0.);
        v.as_mut_ptr()
    })
}
#[unsafe(no_mangle)]
pub extern "C" fn draw(rings: usize, count: usize) -> *const f64 {
    DATA.with_borrow_mut(|v| match bend(v, rings, count) {
        Some(w) => {
            *v = w;
            v.as_ptr()
        }
        None => std::ptr::null(),
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn shorten(rings: usize) -> *const f64 {
    DATA.with_borrow_mut(|v| match ribbon_release::release(v, rings) {
        Some(w) => {
            *v = w;
            v.as_ptr()
        }
        None => std::ptr::null(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn identity() {
        let mut a = vec![1.; 11];
        a.push(1.);
        a.extend([2., 1., 0., 3., 1., 2.]);
        assert_eq!(bend(&a, 1, 0).unwrap(), a[12..]);
        assert!(bend(&a, 1, 1).is_none());
        a[11] = f64::NAN;
        assert!(bend(&a, 1, 0).is_none());
    }
}
