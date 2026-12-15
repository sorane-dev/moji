//! Signed area of the entire drawing and its derivative with respect to
//! smooth translations of the joins. The cubic positions and quadratic
//! velocities make a degree-five integrand, so three nodes are sufficient.
use super::{P, clamp, length, minus, plus, times, xyz};

fn accumulate(x: &[f64], sizes: &[f64]) -> (f64, Vec<P>, Vec<f64>) {
    let mut g = vec![[0.; 2]; x.len() / 6];
    let mut support = vec![0.; x.len() / 6];
    let mut area = 0.;
    let mut start = 0;
    for &v in sizes {
        let size = v as usize;
        for u in 0..size {
            let i = start + u;
            let j = start + (u + 1) % size;
            let a = xyz(x, 6 * i);
            let b = xyz(x, 6 * i + 2);
            let c = xyz(x, 6 * i + 4);
            let d = xyz(x, 6 * j);
            for (s, w) in [
                (0.11270166537925831, 5. / 18.),
                (0.5, 8. / 18.),
                (0.8872983346207417, 5. / 18.),
            ] {
                let q = 1. - s;
                let p = plus(
                    plus(times(a, q * q * q), times(b, 3. * q * q * s)),
                    plus(times(c, 3. * q * s * s), times(d, s * s * s)),
                );
                let vel = plus(
                    plus(
                        times(minus(b, a), 3. * q * q),
                        times(minus(c, b), 6. * q * s),
                    ),
                    times(minus(d, c), 3. * s * s),
                );
                let normal = [vel[1] * w, -vel[0] * w];
                area += 0.5 * (normal[0] * p[0] + normal[1] * p[1]);
                let h = (3. - 2. * s) * s * s;
                for (k, t) in [(i, 1. - h), (j, h)] {
                    g[k] = plus(g[k], times(normal, t));
                    support[k] += t * length(normal);
                }
            }
        }
        start += size;
    }
    (area, g, support)
}

pub fn conserve(x: &[f64], y: &mut [f64], sizes: &[f64], share: f64) {
    if share <= 0. {
        return;
    }
    let initial = accumulate(x, sizes).0;
    let (area, g, support) = accumulate(y, sizes);
    let gap = (initial - area) * share;
    if gap.abs() < 1e-8 {
        return;
    }
    let mut d: Vec<P> = g
        .iter()
        .zip(&support)
        .map(|(&p, &r)| times(p, 1. / r.max(0.7)))
        .collect();
    // Suppress alternating in/out shifts in tightly sampled corners.
    let mut start = 0;
    for &v in sizes {
        let n = v as usize;
        let u = d[start..start + n].to_vec();
        for i in 0..n {
            let mut step = u[i];
            for j in [(i + n - 1) % n, (i + 1) % n] {
                let dist = length(minus(xyz(y, 6 * (i + start)), xyz(y, 6 * (j + start))));
                step = plus(
                    step,
                    times(minus(u[j], u[i]), 0.22 / (1. + (dist / 2.).powi(2))),
                );
            }
            d[start + i] = step
        }
        start += n;
    }
    let norm = d
        .iter()
        .zip(&g)
        .map(|(p, n)| p[0] * n[0] + p[1] * n[1])
        .sum::<f64>();
    let t = clamp(gap / norm.max(1e-4), 0.49);
    let mut start = 0;
    for &v in sizes {
        let n = v as usize;
        for i in 0..n {
            let j = (i + 1) % n;
            for k in 0..2 {
                let r = 6 * (i + start) + k;
                y[r] += t * d[i + start][k];
                y[r + 2] += t * d[i + start][k];
                y[r + 4] += t * d[j + start][k];
            }
        }
        start += n;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn quad(w: f64) -> Vec<f64> {
        let mut p = Vec::new();
        for (i, &k) in [[0., 0.], [w, 0.], [w, 10.], [0., 10.]].iter().enumerate() {
            let next = [[w, 0.], [w, 10.], [0., 10.], [0., 0.]][i];
            p.extend(k);
            p.extend(k);
            p.extend(next);
        }
        p
    }
    #[test]
    fn square() {
        let base = quad(22.);
        let mut large = quad(23.);
        assert!((accumulate(&base, &[4.]).0 - 220.).abs() < 1e-8);
        conserve(&base, &mut large, &[4.], 1.);
        assert!((accumulate(&large, &[4.]).0 - 220.).abs() < 0.15);
    }
}

/// Integrate p (p x p') over each ring. Degree eight needs five nodes.
/// Twice area appears in the denominator; the homogeneity factor is 2/3.
fn center(x: &[f64], sizes: &[f64]) -> P {
    let mut idx = 0;
    let mut moment = [0.; 2];
    let mut twice = 0.;
    for &v in sizes {
        let n = v as usize;
        for i in 0..n {
            let j = idx + i;
            let a = xyz(x, j * 6);
            let b = xyz(x, j * 6 + 2);
            let c = xyz(x, j * 6 + 4);
            let d = xyz(x, (idx + (i + 1) % n) * 6);
            for (s, w) in [
                (0.046910077030668, 0.118463442528095),
                (0.230765344947158, 0.239314335249683),
                (0.5, 0.284444444444444),
                (0.769234655052842, 0.239314335249683),
                (0.953089922969332, 0.118463442528095),
            ] {
                let q = 1. - s;
                let p = plus(
                    plus(times(a, q * q * q), times(b, 3. * q * q * s)),
                    plus(times(c, 3. * q * s * s), times(d, s * s * s)),
                );
                let vel = plus(
                    plus(
                        times(minus(b, a), 3. * q * q),
                        times(minus(c, b), 6. * q * s),
                    ),
                    times(minus(d, c), 3. * s * s),
                );
                let power = w * (p[0] * vel[1] - p[1] * vel[0]);
                twice += power;
                moment = plus(moment, times(p, power));
            }
        }
        idx += n
    }
    if twice.abs() < 1e-5 {
        [0.; 2]
    } else {
        times(moment, 2. / (3. * twice))
    }
}

pub fn anchor(x: &[f64], y: &mut [f64], sizes: &[f64], share: f64) {
    if share <= 0. {
        return;
    }
    let d = times(minus(center(x, sizes), center(y, sizes)), share);
    let h = times(d, (2.5 / length(d).max(1e-8)).min(1.));
    for p in y.chunks_exact_mut(2) {
        p[0] += h[0];
        p[1] += h[1]
    }
}
