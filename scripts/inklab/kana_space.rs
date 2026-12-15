//! Bend a connected region around a counter. Work at a smaller number of
//! degrees of freedom than the knots, transporting both handles of a join
//! by the differential of the same smooth map. With a quadratic prior this
//! is also a small conditional model of *possible* edits to a design.
#[path = "kana_finish.rs"]
pub mod finish;

use finish::kana_lens::{D, Feature, Film, Loops, properties};
use finish::kana_pressure;
use std::cell::RefCell;

const U: usize = D + 1;
type Column = [f64; U];

#[derive(Clone, Copy)]
struct Hole {
    center: [f64; 2],
    radius: f64,
}

// A = integral x dy, dA = integral (dx_new dy_old - dy_new dx_old).
// For cubic boundaries these line integrands have degree at most five.
// The centroid's degree-eight moments use a five point rule as well.
fn interior(g: &Loops, p: &[f64], black: usize) -> Option<(f64, Vec<f64>, Vec<Hole>)> {
    let mut result = Vec::new();
    let mut da = vec![0.; p.len()];
    let mut offset = 0;
    let mut sum = 0.;
    for (r, &n) in g.lengths.iter().enumerate() {
        if r < black {
            offset += n;
            continue;
        }
        let mut a = 0.;
        let mut mx = 0.;
        let mut my = 0.;
        for i in offset..offset + n {
            let ids = [6 * i, 6 * i + 2, 6 * i + 4, 6 * g.next[i]];
            for (t, w) in [
                (0.046910077030668, 0.118463442528095),
                (0.230765344947158, 0.239314335249683),
                (0.5, 0.284444444444444),
                (0.769234655052842, 0.239314335249683),
                (0.953089922969332, 0.118463442528095),
            ] {
                let u = 1. - t;
                let b = [u * u * u, 3. * u * u * t, 3. * u * t * t, t * t * t];
                let d = [
                    -3. * u * u,
                    3. * u * (u - 2. * t),
                    3. * t * (2. * u - t),
                    3. * t * t,
                ];
                let value = |basis: [f64; 4], axis| -> f64 {
                    (0..4).map(|k| basis[k] * p[ids[k] + axis]).sum()
                };
                let (x, y) = (value(b, 0usize), value(b, 1));
                let (dx, dy) = (w * value(d, 0), w * value(d, 1));
                a += x * dy;
                mx += 0.5 * x * x * dy;
                my -= 0.5 * y * y * dx;
                for k in 0..4 {
                    da[ids[k]] += b[k] * dy;
                    da[ids[k] + 1] -= b[k] * dx;
                }
            }
        }
        if a < 0.015 || !a.is_finite() {
            return None;
        }
        result.push(Hole {
            center: [mx / a, my / a],
            radius: (a / std::f64::consts::PI).sqrt(),
        });
        sum += a;
        offset += n;
    }
    if sum <= 0. {
        return None;
    }
    Some((sum, da, result))
}

fn clean(g: &Loops, p: &[f64], black: usize) -> bool {
    let n = 7 + g.lengths.len() + p.len();
    let ptr = kana_pressure::reserve(n);
    if ptr.is_null() {
        return false;
    }
    {
        // SAFETY: reserve returns a unique slot of this length, no other
        // call to the optical solver occurs during the copy.
        let v = unsafe { std::slice::from_raw_parts_mut(ptr, n) };
        v[..7].fill(0.);
        for (i, &length) in g.lengths.iter().enumerate() {
            v[7 + i] = length as f64;
        }
        v[7 + g.lengths.len()..].copy_from_slice(p);
    }
    let ok = kana_pressure::solve(g.lengths.len(), black, 6, 0);
    // SAFETY: mode six yields one status double on success.
    !ok.is_null() && unsafe { ok.read() } != 0.
}

fn field(g: &Loops, p: &[f64], pole: [f64; 2], s: f64, axis: usize, w: f64) -> Vec<f64> {
    let mut delta = vec![0.; p.len()];
    let inv = 1. / (s * s);
    for i in 0..g.next.len() {
        let a = 6 * i;
        let x = [p[a] - pole[0], p[a + 1] - pole[1]];
        let z = (x[0] * x[0] + x[1] * x[1]) * inv;
        let weight = w * (-0.5 * z).exp();
        for h in [a, a + 2, 6 * g.prev[i] + 4] {
            let y = [p[h] - p[a], p[h + 1] - p[a + 1]];
            let dw = -weight * inv * (x[0] * y[0] + x[1] * y[1]);
            if axis < 2 {
                delta[h + axis] = weight + dw;
            } else {
                // Isotropic expansion at the center, falling off smoothly.
                for k in 0..2 {
                    delta[h + k] = (weight + dw) * x[k] + weight * y[k];
                }
            }
        }
    }
    delta
}

fn basis(g: &Loops, p: &[f64], cells: &[Hole], amplitude: f64, radial: f64) -> Vec<Vec<f64>> {
    let mut draw = vec![];
    if amplitude > 0. {
        for i in 0..6 {
            for j in 0..6 {
                for k in 0..2 {
                    draw.push(field(
                        g,
                        p,
                        [9. + i as f64 * 22., 9. + j as f64 * 22.],
                        15.,
                        k,
                        amplitude,
                    ));
                }
            }
        }
    }
    if radial > 0. {
        for c in cells {
            draw.push(field(
                g,
                p,
                c.center,
                (c.radius + 2.).clamp(4., 27.),
                2,
                radial,
            ));
        }
    }
    draw
}

fn whiten(mut a: [[f64; U]; U], mut z: Column) -> Option<Column> {
    for i in 0..U {
        for j in 0..=i {
            let mut v = a[i][j];
            for k in 0..j {
                v -= a[i][k] * a[j][k];
            }
            if i == j {
                if v <= 0. || !v.is_finite() {
                    return None;
                }
                a[i][j] = v.sqrt();
            } else {
                a[i][j] = v / a[j][j];
                z[i] -= a[i][j] * z[j];
            }
        }
        z[i] /= a[i][i];
    }
    for i in (0..U).rev() {
        for j in i + 1..U {
            z[i] -= a[j][i] * z[j];
        }
        z[i] /= a[i][i];
    }
    Some(z)
}

fn direction(axes: &[Vec<f64>], j: &[Column], weights: &Column, error: Column) -> Option<Vec<f64>> {
    let mut gram = [[0.; U]; U];
    for k in 0..U {
        gram[k][k] = weights[k].powi(2);
    }
    let mut effects = Vec::with_capacity(axes.len());
    for h in axes {
        let mut e = [0.; U];
        for (val, col) in h.iter().zip(j) {
            for k in 0..U {
                e[k] += val * col[k];
            }
        }
        for i in 0..U {
            for q in 0..=i {
                gram[i][q] += e[i] * e[q];
            }
        }
        effects.push(e);
    }
    let coeff = whiten(gram, error)?;
    let mut d = vec![0.; j.len()];
    for (v, e) in axes.iter().zip(effects) {
        let f = (0..U).map(|i| coeff[i] * e[i]).sum::<f64>();
        for (s, r) in d.iter_mut().zip(v) {
            *s += f * r;
        }
    }
    Some(d)
}

fn observation(area: f64, x: Feature) -> Column {
    let mut v = [0.; U];
    v[..D].copy_from_slice(&x);
    v[D] = area.ln() - 128f64.ln() * 2. - x[3] - x[4];
    v
}

fn weights(tolerance: f64, hold: f64) -> Column {
    let mut w = [0.022; U];
    w[..10].copy_from_slice(&[
        0.006, 0.004, 0.004, 0.015, 0.015, 0.023, 0.024, 0.027, 0.033, 0.043,
    ]);
    for y in &mut w[..D] {
        *y *= hold;
    }
    w[D] = tolerance;
    w
}

fn edit(g: &Loops, x: &[f64], black: usize, steps: usize, setup: &[f64]) -> Option<Vec<f64>> {
    let &[target, tolerance, hold, amplitude, radial] = setup else {
        return None;
    };
    if !(0.001..=2.).contains(&tolerance)
        || !(0.01..=100.).contains(&hold)
        || !(0.0..=10.).contains(&amplitude)
        || !(0.0..=2.).contains(&radial)
        || target.abs() > 14.
    {
        return None;
    }
    let scale = weights(tolerance, hold);
    let mut goal = None;
    let mut current = x.to_vec();
    let mut best = f64::INFINITY;
    let mut out = Vec::new();
    let ok = clean(g, &current, black);
    for step in 0..=steps {
        let (area, da, cells) = interior(g, &current, black)?;
        let update = step < steps && ok;
        let film = Film::paint(g, &current, update);
        let (v, j) = if update {
            film.linearize(g)?
        } else {
            (properties(&film.alpha)?, vec![])
        };
        let feature = observation(area, v);
        let plan = goal.get_or_insert_with(|| {
            let mut y = feature;
            y[D] = target;
            y
        });
        let err: Column = std::array::from_fn(|i| plan[i] - feature[i]);
        let score = (0..U).map(|i| (err[i] / scale[i]).powi(2)).sum::<f64>();
        if score < best {
            best = score;
            out.clear();
            let delta = current
                .iter()
                .zip(x)
                .map(|(a, b)| (a - b).abs())
                .fold(0., f64::max);
            out.extend([score, step as f64, delta, area, if ok { 1. } else { 0. }]);
            out.extend(feature);
            out.extend(&current);
        } else if score > 1.15 * best {
            break;
        }
        if !update || score < 0.001 {
            break;
        }
        let derivative: Vec<Column> = j
            .into_iter()
            .zip(da)
            .map(|(row, a)| {
                let mut z = [0.; U];
                z[..D].copy_from_slice(&row);
                z[D] = a / area - row[3] - row[4];
                z
            })
            .collect();
        let axes = basis(g, &current, &cells, amplitude, radial);
        let d = direction(&axes, &derivative, &scale, err)?;
        let peak = d.iter().map(|t| t.abs()).fold(0., f64::max);
        let rate = 0.87f64.min(2.7 / peak.max(1e-5));
        let mut shifted = false;
        for factor in [1., 0.65, 0.4, 0.2, 0.09] {
            let p: Vec<f64> = current
                .iter()
                .zip(&d)
                .map(|(a, v)| a + factor * rate * v)
                .collect();
            if clean(g, &p, black) && interior(g, &p, black).is_some() {
                current = p;
                shifted = true;
                break;
            }
        }
        if !shifted {
            break;
        }
    }
    Some(out)
}

thread_local! {
    static DATA:RefCell<Vec<f64>>=const{RefCell::new(Vec::new())};
}

#[unsafe(no_mangle)]
pub extern "C" fn chamber(size: usize) -> *mut f64 {
    if size > 200000 {
        return std::ptr::null_mut();
    }
    DATA.with_borrow_mut(|v| {
        v.resize(size, 0.);
        v.as_mut_ptr()
    })
}

// rings, cubic triples, [log target in standardized coordinates,
// its tolerance, multiplier of other tolerances, field scale, radial scale].
fn run(v: &[f64], rings: usize, black: usize, steps: usize, method: usize) -> Option<Vec<f64>> {
    if black == 0
        || black >= rings
        || steps > 8
        || v.iter().any(|x| !x.is_finite() || x.abs() > 4096.)
    {
        return None;
    }
    let g = Loops::new(v.get(..rings)?)?;
    let n = 6 * g.next.len();
    let x = v.get(rings..rings + n)?;
    if method == 0 && v.len() == rings + n {
        let (a, j, _) = interior(&g, x, black)?;
        let mut out = vec![a];
        out.extend(j);
        return Some(out);
    }
    if method != 1 {
        return None;
    }
    edit(&g, x, black, steps, &v[rings + n..])
}

#[unsafe(no_mangle)]
pub extern "C" fn widen(rings: usize, black: usize, steps: usize, method: usize) -> *const f64 {
    DATA.with_borrow_mut(|v| {
        let Some(y) = run(v, rings, black, steps, method) else {
            return std::ptr::null();
        };
        if !y.iter().all(|v| v.is_finite()) {
            return std::ptr::null();
        }
        *v = y;
        v.as_ptr()
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn frame() -> (Loops, Vec<f64>) {
        let g = Loops::new(&[4., 4.]).unwrap();
        let mut v = vec![];
        for vs in [
            [[12., 20.], [12., 108.], [116., 108.], [116., 20.]],
            [[42., 41.], [86., 41.], [86., 87.], [42., 87.]],
        ] {
            for i in 0..4 {
                for k in 0..3 {
                    for q in 0..2 {
                        v.push(vs[i][q] + (vs[(i + 1) % 4][q] - vs[i][q]) * (k as f64 / 3.));
                    }
                }
            }
        }
        (g, v)
    }
    #[test]
    fn independent_area() {
        let (g, p) = frame();
        let (a, j, c) = interior(&g, &p, 1).unwrap();
        assert!((a - 44. * 46.).abs() < 1e-8);
        assert!(c[0].center.iter().all(|x| (x - 64.).abs() < 1e-8));
        for i in 0..p.len() {
            let mut shifted = p.clone();
            shifted[i] += 0.01;
            let b = interior(&g, &shifted, 1).unwrap().0;
            assert!(((b - a) * 100. - j[i]).abs() < 1e-7);
        }
    }
    #[test]
    fn counter_direction() {
        let (g, p) = frame();
        let a = interior(&g, &p, 1).unwrap().0;
        let init = observation(a, properties(&Film::paint(&g, &p, false).alpha).unwrap());
        for d in [-0.19, 0.19] {
            let v = edit(&g, &p, 1, 3, &[init[D] + d, 0.055, 1., 1.8, 0.2]).unwrap();
            assert!((v[5 + D] - init[D]) * d > 0.);
            assert!((v[5] - init[0]).abs() < 0.02);
            assert!(clean(&g, &v[5 + U..], 1));
        }
    }
    #[test]
    fn malformed_input() {
        assert!(run(&[], 1, 1, 2, 0).is_none());
        assert!(run(&[4., 4., f64::NAN], 2, 1, 2, 1).is_none());
    }
}
