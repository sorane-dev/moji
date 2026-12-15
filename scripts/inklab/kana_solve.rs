//! Constrained posterior update of a family of cubic contours.
//! The sufficient measurements and their uncertainty are supplied by
//! a reference panel. No target image or its boundary enters this solver.
use super::kana_lens::{D, Feature, Film, Loops, properties};
use super::kana_pressure;
#[path = "kana_bands.rs"]
mod bands;

fn clean(g: &Loops, p: &[f64], black: usize) -> bool {
    let n = 7 + g.lengths.len() + p.len();
    let ptr = kana_pressure::reserve(n);
    if ptr.is_null() {
        return false;
    }
    // SAFETY: reserve and solve access one thread-local vector. This
    // temporary reference ends before solve can replace that vector.
    {
        let out = unsafe { std::slice::from_raw_parts_mut(ptr, n) };
        out[..7].fill(0.);
        for (i, &count) in g.lengths.iter().enumerate() {
            out[7 + i] = count as f64;
        }
        out[7 + g.lengths.len()..].copy_from_slice(p);
    }
    let check = kana_pressure::solve(g.lengths.len(), black, 6, 0);
    // SAFETY: mode 6 returns either null or a single valid double
    // copied here before the next change to kana_pressure's workspace.
    !check.is_null() && unsafe { check.read() } != 0.
}

struct Span(Vec<(usize, f64)>);
impl Span {
    fn push(&mut self, i: usize, w: f64) {
        if w.abs() > 1e-10 {
            self.0.push((i, w));
        }
    }
    fn pair(&mut self, i: usize, x: f64, y: f64) {
        self.push(i, x);
        self.push(i + 1, y);
    }
    fn vector(&self, g: &[Feature]) -> Feature {
        let mut v = [0.; D];
        for &(i, w) in &self.0 {
            for (d, &u) in v.iter_mut().zip(&g[i]) {
                *d += w * u;
            }
        }
        v
    }
    fn add(&self, x: &mut [f64], c: f64) {
        for &(i, w) in &self.0 {
            x[i] += w * c;
        }
    }
}

// Transport the two handles at a join by a single local linear map.
// G1 joins stay G1, sharp corners retain their two independent tangents.
fn knot(g: &Loops, x: &[f64], out: &mut Span, i: usize, axis: usize, w: f64) {
    let a = 6 * i;
    let b = 6 * g.prev[i];
    out.push(a + axis, w);
    out.push(a + axis + 2, w);
    out.push(b + axis + 4, w);
    for neighbor in [g.prev[i], g.next[i]] {
        let dx = x[6 * neighbor] - x[a];
        let dy = x[6 * neighbor + 1] - x[a + 1];
        let slope = -0.43 * w / (dx * dx + dy * dy + 0.25);
        // Own handle depends on d_neighbor - d_i. At the neighbor the
        // two indices swap, but so does the orientation of the chord.
        for center in [i, neighbor] {
            for h in [6 * center + 2, 6 * g.prev[center] + 4] {
                let u = x[h] - x[6 * center];
                let v = x[h + 1] - x[6 * center + 1];
                out.push(h + axis, slope * (u * dx + v * dy));
            }
        }
    }
}

fn modes(g: &Loops, x: &[f64], local: f64, ink: f64, extras: &[f64]) -> Vec<Span> {
    let mut table: Vec<Span> = (0..11).map(|_| Span(Vec::new())).collect();
    for i in (0..x.len()).step_by(2) {
        let u = x[i] - 64.;
        let v = x[i + 1] - 64.;
        table[0].push(i, 3.);
        table[1].push(i + 1, 3.);
        table[2].push(i, u * 0.071);
        table[3].push(i + 1, v * 0.071);
        table[4].push(i, v * 0.046);
        table[5].push(i + 1, u * 0.026);
    }
    // Normal displacements decomposed by slant of the contour.
    for i in 0..g.next.len() {
        let a = 6 * i;
        let b = 6 * g.prev[i];
        let c = 6 * g.next[i];
        let normal = |k: usize, t: usize, l: usize| {
            let mut dx = x[k] - x[a];
            let mut dy = x[k + 1] - x[a + 1];
            if dx * dx + dy * dy < 0.002 {
                dx = x[t] - x[a];
                dy = x[t + 1] - x[a + 1];
            }
            let inv = if l == 0 { -1. } else { 1. } / (dx * dx + dy * dy).sqrt().max(1e-9);
            (-dy * inv, dx * inv)
        };
        let (ux, uy) = normal(b + 4, b, 0);
        let (vx, vy) = normal(a + 2, c, 1);
        let d = ((ux + vx).powi(2) + (uy + vy).powi(2)).sqrt().max(1e-8);
        let s = (ux + vx) / d;
        let t = (uy + vy) / d;
        let factor = ink / (s * vx + t * vy).max(0.66);
        let c = s * s - t * t;
        let q = 2. * s * t;
        let series = [
            0.96,
            0.62 * c,
            0.44 * q,
            0.22 * (2. * c * c - 1.),
            0.16 * 2. * c * q,
        ];
        for (m, v) in series.iter().enumerate() {
            let step = factor * v;
            for j in [a, a + 2, b + 4] {
                table[m + 6].pair(j, step * s, step * t);
            }
        }
    }
    if local > 0. {
        for i in 0..g.next.len() {
            let size = |k: usize| (x[i * 6] - x[k * 6]).hypot(x[i * 6 + 1] - x[k * 6 + 1]);
            let left = 0.15 + 0.13 / (1. + 0.09 * size(g.prev[i]).powi(2));
            let right = 0.15 + 0.13 / (1. + 0.09 * size(g.next[i]).powi(2));
            for axis in [0, 1] {
                let mut basis = Span(Vec::with_capacity(36));
                for (j, scale) in [
                    (i, 1. - left - right),
                    (g.prev[i], left),
                    (g.next[i], right),
                ] {
                    knot(g, x, &mut basis, j, axis, local * scale);
                }
                table.push(basis);
            }
        }
    }
    for proposal in extras.chunks_exact(x.len()) {
        let mut observe = Span(Vec::new());
        for (i, v) in proposal.iter().enumerate() {
            observe.push(i, *v);
        }
        table.push(observe);
    }
    table
}

fn solve(mut l: [Feature; D], mut b: Feature) -> Option<Feature> {
    for j in 0..D {
        for i in 0..=j {
            let mut entry = l[j][i];
            for k in 0..i {
                entry -= l[j][k] * l[i][k];
            }
            if i == j {
                if entry <= 0. || !entry.is_finite() {
                    return None;
                }
                l[j][j] = entry.sqrt();
            } else {
                l[j][i] = entry / l[i][i];
            }
        }
        for i in 0..j {
            b[j] -= l[j][i] * b[i];
        }
        b[j] /= l[j][j];
    }
    for j in (0..D).rev() {
        for i in j + 1..D {
            b[j] -= l[i][j] * b[i];
        }
        b[j] /= l[j][j];
    }
    Some(b)
}

fn posterior(
    metric: &bands::Metric,
    m: &[Span],
    a: &[Feature],
    offset: &[f64],
    tol: &[f64],
    mut y: Feature,
) -> Option<Vec<f64>> {
    let mut gram = [[0.; D]; D];
    for (i, &d) in tol.iter().enumerate() {
        gram[i][i] = d * d;
    }
    for (row, h) in a.iter().zip(offset) {
        for (v, d) in y.iter_mut().zip(row) {
            *v += h * d;
        }
    }
    let mut effects: Vec<Feature> = m.iter().map(|v| v.vector(a)).collect();
    metric.transform(&mut effects);
    for q in &effects {
        for (j, &d) in q.iter().enumerate() {
            for (entry, v) in gram[j][..=j].iter_mut().zip(q) {
                *entry += d * v;
            }
        }
    }
    let beta = solve(gram, y)?;
    let mut correction = vec![0.; a.len()];
    let mut mixture: Vec<f64> = effects
        .iter()
        .map(|v| v.iter().zip(beta).map(|(j, t)| j * t).sum())
        .collect();
    metric.backwards(&mut mixture);
    for (basis, c) in m.iter().zip(mixture) {
        basis.add(&mut correction, c);
    }
    Some(correction)
}

// Extra input: 26 target attributes, 26 tolerances, local and normal
// mode scales, thickness penalty, then zero or more (scaled) learned variations of the outline.
pub fn fit(
    g: &Loops,
    origin: &[f64],
    black: usize,
    steps: usize,
    extra: &[f64],
) -> Option<Vec<f64>> {
    let head = extra.get(..2 * D + 3)?;
    let goal = &head[..D];
    let tol = &head[D..2 * D];
    let variants = &extra[2 * D + 3..];
    if !variants.len().is_multiple_of(origin.len())
        || variants.len() > origin.len() * 12
        || tol.iter().any(|v| *v < 1e-6)
    {
        return None;
    }
    let m = modes(g, origin, head[2 * D], head[2 * D + 1], variants);
    let metric = bands::Metric::form(g, origin, &m, head[2 * D + 2])?;
    let mut current = origin.to_vec();
    let mut best = f64::INFINITY;
    let mut out = vec![];
    let mut ok = clean(g, &current, black);
    for iteration in 0..=steps {
        let active = iteration < steps && ok;
        let screen = Film::paint(g, &current, active);
        let (v, j) = if active {
            screen.linearize(g)?
        } else {
            (properties(&screen.alpha)?, vec![])
        };
        let offset: Vec<f64> = current.iter().zip(origin).map(|(a, b)| a - b).collect();
        let error: Feature = std::array::from_fn(|k| goal[k] - v[k]);
        let score = error
            .iter()
            .zip(tol)
            .map(|(&e, &d)| (1. + (e / d).powi(2)).sqrt() - 1.)
            .sum::<f64>()
            / D as f64;
        if score < best {
            best = score;
            let peak = offset.iter().map(|x| x.abs()).fold(0., f64::max);
            out.clear();
            out.extend([score, iteration as f64, if ok { 1. } else { 0. }, peak]);
            out.extend(v);
            out.extend(&current);
        } else if score > 1.1 * best {
            break;
        }
        if !active || score < 0.0001 {
            break;
        }
        let d = posterior(&metric, &m, &j, &offset, tol, error)?;
        let max = d
            .iter()
            .zip(&offset)
            .map(|(v, a)| (v - a).abs())
            .fold(0., f64::max);
        let rate = if iteration == 0 { 0.87f64 } else { 0.72f64 }.min(7.0 / max.max(1e-6));
        let mut applied = false;
        for scale in [1., 0.72, 0.5, 0.28, 0.15, 0.065] {
            let candidate: Vec<_> = origin
                .iter()
                .zip(&d)
                .zip(&offset)
                .map(|((&x, &h), &a)| x + a + (h - a) * (scale * rate))
                .collect();
            if clean(g, &candidate, black) {
                current = candidate;
                applied = true;
                ok = true;
                break;
            }
        }
        if !applied {
            break;
        }
    }
    Some(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn example() -> (Loops, Vec<f64>) {
        let g = Loops::new(&[4.]).unwrap();
        let x = vec![
            38., 40., 38., 56., 38., 72., 38., 88., 40., 88., 42., 88., 44., 88., 44., 72., 44.,
            56., 44., 40., 42., 40., 40., 40.,
        ];
        (g, x)
    }

    #[test]
    fn translation_has_no_width_penalty() {
        let (g, x) = example();
        let table = modes(&g, &x, 1.2, 1., &[]);
        let metric = bands::Metric::form(&g, &x, &table, 3.).unwrap();
        let mut v = vec![[0.; D]; table.len()];
        v[0][0] = 1.;
        v[1][1] = 1.;
        v[6][2] = 1.;
        metric.transform(&mut v);
        let mut result = vec![0.; v.len()];
        for (j, t) in v.iter().enumerate() {
            result[j] = t[2];
            if j < 2 {
                assert!((t[j] - 1.).abs() < 1e-10);
            } else {
                assert!(t[0].abs() + t[1].abs() < 1e-10);
            }
        }
        let sum = result.iter().map(|x| x * x).sum::<f64>();
        metric.backwards(&mut result);
        assert!((sum - result[6]).abs() < 1e-10);
        assert!(sum < 0.8 && sum > 0.);
    }

    #[test]
    fn reprint_goal() {
        let (g, x) = example();
        let reference: Vec<_> = x.chunks(2).flat_map(|p| [p[0] + 2.5, p[1] - 1.2]).collect();
        let v = properties(&Film::paint(&g, &reference, false).alpha).unwrap();
        let mut setup = v.to_vec();
        setup.extend([0.003; D]);
        setup.extend([1.4, 0.64, 1.]);
        let answer = fit(&g, &x, 1, 4, &setup).unwrap();
        assert_eq!(answer[2], 1.);
        assert!(answer[1] > 0.);
        assert!((answer[5] - v[1]).abs() < 0.001 && (answer[6] - v[2]).abs() < 0.001);
    }
}
