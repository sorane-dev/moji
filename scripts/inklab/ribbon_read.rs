//! Decode two latent layers into measurements in the original 128-unit square.
use super::ribbon_dense::Section;
use super::ribbon_optics::{Frame, N, at};
use super::ribbon_search::Trace;

const BINS: usize = 33;

fn run(data: &[u8], vert: bool, i: usize, mu: f64, h: f64) -> (f64, f64, bool) {
    let target = (mu.floor() as i32).clamp(0, 127) as usize;
    let v = |j: usize| data[at(vert, i, j)] as f64 / 255.;
    if v(target) <= 0.39 {
        return (mu, h, false);
    }
    let mut a = target;
    let mut b = target;
    while a > 0 && v(a) > 0.39 {
        a -= 1
    }
    while b < N - 1 && v(b) > 0.39 {
        b += 1
    }
    let mut mass = 0.;
    let mut x = 0.;
    for j in a..=b {
        let cov = v(j);
        mass += cov;
        x += (j as f64 + 0.5) * cov;
    }
    let y = x / mass.max(0.02);
    if (mass - h).abs() < (1.65 + 0.31 * h) && (mu - y).abs() < (1.25 + 0.2 * h) {
        (y, mass, true)
    } else {
        (mu, h, false)
    }
}

fn project(a: &[[f64; BINS]; 4]) -> [[f64; 2]; 4] {
    let mut matrix = [[0.; 6]; 4];
    matrix[2][2] = 0.04;
    matrix[3][3] = 0.10;
    for i in 0..BINS {
        let z = 2. * (0.035 + 0.93 * i as f64 / (BINS - 1) as f64) - 1.;
        let weight = 0.35 + 0.65 * a[3][i];
        let row = [1., z, z * z - 1. / 3., z * (z * z - 0.6), a[0][i], a[1][i]];
        for k in 0..4 {
            for (j, v) in row.iter().enumerate() {
                matrix[k][j] += weight * row[k] * v
            }
        }
    }
    for k in 0..4 {
        let diag = matrix[k][k];
        for p in &mut matrix[k] {
            *p /= diag;
        }
        let pivot = matrix[k];
        for (i, row) in matrix.iter_mut().enumerate() {
            if i != k {
                let r = row[k];
                for j in k..6 {
                    row[j] -= r * pivot[j]
                }
            }
        }
    }
    std::array::from_fn(|i| [matrix[i][4], matrix[i][5]])
}

/// Filter invalid proposals; return the same 150 columns as ribbon_shape.
pub fn mark(data: &[u8], vert: bool, p: &Trace, net: &Section) -> Option<Vec<f64>> {
    let frame = Frame::new(p, vert);
    let input = frame.crop(data);
    let layers = net.predict(&input);
    let mut mass = [0.; N];
    let mut pos = [0.; N];
    let mut covered = [0.; N];
    let mut matched = 0.;
    frame.scan(&layers, |x, y, a, b| {
        mass[x] += a;
        pos[x] += a * (y as f64 + 0.5);
        covered[x] += a * b;
        matched += a * (data[at(vert, x, y)] as f64 / 255.);
    });
    let total = mass.iter().sum::<f64>();
    if total < 20. {
        return None;
    }
    let mut quant: Vec<f64> = mass.iter().copied().filter(|&h| h > 0.12).collect();
    if quant.is_empty() {
        return None;
    }
    quant.sort_by(f64::total_cmp);
    let i = (quant.len() - 1) as f64 * 0.65;
    let a = quant[i.floor() as usize];
    let b = quant[i.ceil() as usize];
    let limit = 0.75_f64.max(0.28 * (a + (b - a) * i.fract()));
    let mut idx = Vec::<usize>::new();
    let mut keep = Vec::<usize>::new();
    for (k, x) in mass.iter().enumerate() {
        if *x <= limit {
            continue;
        }
        if idx.last().is_some_and(|&j| k > j + 3) {
            if idx.len() > keep.len() {
                std::mem::swap(&mut idx, &mut keep)
            }
            idx.clear();
        }
        idx.push(k)
    }
    if idx.len() > keep.len() {
        keep = idx;
    }
    if keep.len() < 16 {
        return None;
    }
    let left = keep[0];
    let width = (keep[keep.len() - 1] + 1 - left) as f64;
    let body = (3 * p.points.len()) as f64;
    let mean = keep.iter().map(|&i| mass[i]).sum::<f64>() / keep.len() as f64;
    if width < 0.56 * body
        || width > body * 1.45
        || matched < total * 0.64
        || mean > width * 0.65
        || mean < 0.85
    {
        return None;
    }
    let mut values = [[0.; 4]; N];
    for &i in &keep {
        let (m, h, aligned) = run(data, vert, i, pos[i] / mass[i], mass[i]);
        values[i] = [m, h, covered[i] / mass[i], f64::from(aligned)]
    }
    let mut a = [[0.; BINS]; 4];
    for j in 0..BINS {
        let t = left as f64 + (0.035 + 0.93 * j as f64 / (BINS - 1) as f64) * width - 0.5;
        let next = keep.partition_point(|&i| (i as f64) < t);
        let p = keep[next.saturating_sub(1)];
        let q = keep[next.min(keep.len() - 1)];
        let u = if p == q {
            0.
        } else {
            (t - p as f64) / (q - p) as f64
        };
        for k in 0..4 {
            a[k][j] = values[p][k] + u * (values[q][k] - values[p][k])
        }
    }
    if a[0]
        .windows(2)
        .any(|p| (p[1] - p[0]).abs() > 4.5_f64.max(0.105 * width))
    {
        return None;
    }
    let coeff = project(&a);
    let avg = |v: &[f64]| v.iter().sum::<f64>() / v.len() as f64;
    let mut features = vec![
        f64::from(vert),
        left as f64,
        width,
        p.score,
        matched / total,
        body,
        avg(&a[2]),
        avg(&a[3]),
        2. * coeff[1][0] / width,
        -coeff[2][0] / width,
        coeff[3][0] / width,
        coeff[0][0],
        coeff[0][1],
        coeff[1][1],
        coeff[2][1],
        coeff[3][1],
        avg(&a[1][..4]),
        avg(&a[1][BINS - 4..]),
    ];
    for v in a {
        features.extend(v)
    }
    Some(features)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn straight() {
        let t = project(&[[40.; 33], [10.; 33], [0.; 33], [1.; 33]]);
        assert!((t[0][0] - 40.).abs() < 1e-7 && (t[0][1] - 10.).abs() < 1e-7);
        for r in &t[1..] {
            assert!(r[0].abs() < 1e-7 && r[1].abs() < 1e-7)
        }
    }
}
