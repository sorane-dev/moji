//! Distinguish a deliberate straight from a small polynomial tilt.
//! A line is admitted only with two approximately parallel sides on the
//! drawing. A free cap has both side edges and no continuation beyond it.

use super::{Mark, direction, mix, xyz};

fn sides(x: &[f64], k: &Mark) -> Vec<i8> {
    let n = x.len() / 6;
    let v = k.vertical;
    let y = k.after[3];
    let center = k.after[4];
    let span = k.after[5];
    let h = k.after[6].exp();
    let tolerance = 0.21 * h + 0.55;
    let mut result = vec![0; n];
    for (i, r) in result.iter_mut().enumerate() {
        let a = direction(xyz(x, 6 * i), v);
        let b = direction(xyz(x, 6 * ((i + 1) % n)), v);
        let dx = (a[0] - b[0]).abs();
        if !k.square && ((a[0] + b[0]) * 0.5 - center).abs() > span * 0.5 - h * 0.83 {
            continue;
        }
        if ((a[0] + b[0]) * 0.5 - center).abs() > span * 0.51
            || (a[1] - b[1]).abs() > 0.29 * dx + 0.19
            || dx < 0.12
        {
            continue;
        }
        let sign = if (a[1] + b[1]) * 0.5 < y { -1 } else { 1 };
        let level = y + (sign as f64) * h * 0.5;
        if (a[1] - level).abs().max((b[1] - level).abs()) > tolerance {
            continue;
        }
        if [2, 4]
            .into_iter()
            .any(|t| (direction(xyz(x, 6 * i + t), v)[1] - level).abs() > 1.21 * tolerance)
        {
            continue;
        }
        *r = sign
    }
    result
}

fn set(x: &mut [f64], i: usize, axis: usize, val: f64, share: f64) {
    let n = x.len();
    let delta = (val - x[6 * i + axis]) * share;
    x[6 * i + axis] += delta;
    x[6 * i + axis + 2] += delta;
    x[(6 * i + axis + n - 2) % n] += delta;
}

fn align(x: &mut [f64], claim: &[i8], m: &Mark, share: f64, mid: f64) {
    let n = claim.len();
    let a = usize::from(m.vertical);
    let b = 1 - a;
    let half = m.after[6].exp() * 0.5;
    let mut caps = vec![false; n];
    // Test candidate free ends before making any changes. Curved returns
    // and a continuing perpendicular stem must not be cut into a terminal.
    for i in 0..n {
        if claim[i] == 0 || claim[(i + 1) % n] != 0 {
            continue;
        }
        let j = (i + 1) % n;
        let count = (1..n).take_while(|d| claim[(i + *d) % n] == 0).count();
        if count > 9 || claim[(j + count) % n] != -claim[i] {
            continue;
        }
        let sign = (x[j * 6 + a] - m.after[4]).signum();
        let edge = m.after[4] + sign * 0.5 * m.after[5];
        let region = (0..=count).all(|t| {
            let k = (j + t) % n;
            (x[k * 6 + a] - edge).abs() < 1.27 * half + 0.50
                && (x[k * 6 + b] - mid).abs() < 1.5 * half + 0.4
        });
        if region && m.square {
            // Almost square in the original as well as the proposed cut.
            for t in 0..count {
                caps[(j + t) % n] = true
            }
        }
    }
    for i in 0..n {
        let prev = claim[(i + n - 1) % n];
        let r = if claim[i] != 0 { claim[i] } else { prev };
        if r != 0 {
            set(x, i, b, mid + (r as f64) * half, share)
        }
    }
    for j in 0..n {
        if !caps[j] || caps[(j + n - 1) % n] {
            continue;
        }
        let count = (0..n).take_while(|t| caps[(j + *t) % n]).count();
        let sign = (x[j * 6 + a] - m.after[4]).signum();
        let tip = m.after[4] + sign * 0.5 * m.after[5];
        let v = x[j * 6 + b];
        let w = x[((j + count) % n) * 6 + b];
        for k in 0..=count {
            let i = (j + k) % n;
            set(x, i, a, tip, share);
            if k > 0 && k < count {
                set(x, i, b, mix(v, w, (k as f64) / (count as f64)), share);
            }
        }
    }
    for i in 0..n {
        if claim[i] == 0 && !caps[i] {
            continue;
        }
        let j = (i + 1) % n;
        for d in 0..2 {
            for t in 1..=2 {
                let r = 6 * i + t * 2 + d;
                x[r] = mix(x[r], mix(x[6 * i + d], x[6 * j + d], t as f64 / 3.), share);
            }
        }
    }
}

/// Fit one global level to all visible portions (even across two rings).
pub(super) fn flatten(x: &mut [f64], sizes: &[f64], marks: &[Mark], strength: f64) {
    for m in marks {
        let share = m.rigid * strength;
        if share < 0.01 {
            continue;
        }
        let mut width = [0.; 2];
        let mut bias = 0.;
        let mut by = Vec::new();
        let a = usize::from(m.vertical);
        let b = 1 - a;
        let h = m.after[6].exp();
        let mut start = 0;
        for &size in sizes {
            let n = size as usize;
            let part = &x[start..start + n * 6];
            let claim = sides(part, m);
            for (i, &s) in claim.iter().enumerate() {
                if s != 0 {
                    let j = (i + 1) % n;
                    let dx = (part[6 * j + a] - part[6 * i + a]).abs();
                    width[usize::from(s > 0)] += dx;
                    bias += dx
                        * ((part[6 * j + b] + part[6 * i + b]) * 0.5
                            - m.after[3]
                            - (s as f64) * 0.5 * h);
                }
            }
            by.push(claim);
            start += n * 6;
        }
        if width[0].min(width[1]) < m.after[5] * 0.31 {
            continue;
        }
        let mid = m.after[3] + 0.42 * bias / (width[0] + width[1]);
        start = 0;
        for claim in by {
            let n = claim.len() * 6;
            align(&mut x[start..start + n], &claim, m, share, mid);
            start += n
        }
    }
}
