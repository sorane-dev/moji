//! Explore alternate readings of the same layers of ink. The split
//! network may put a detached dot on the wrong side of a radical.
//! Never swap a pixel for background, or add ink that was not there.
use crate::{
    Candidate, Check, Reader,
    image::{self, N, SIDE, Segment},
};
use serde::Serialize;

#[path = "pool.rs"]
mod pool;
pub use pool::ReadingPair;

#[derive(Serialize)]
pub struct Reading {
    #[serde(skip)]
    ink: Vec<u8>,
    axis: usize,
    method: &'static str,
    seed: usize,
    mass: f64,
    cut: f64,
    regions: [image::Rect; 2],
    parts: [Vec<Candidate>; 2],
}

fn point(axis: usize, d: usize, k: usize) -> usize {
    if axis == 0 {
        k * SIDE + d
    } else {
        d * SIDE + k
    }
}

fn notches(src: &[u8], axis: usize) -> Vec<usize> {
    let mut x = [0u32; SIDE];
    for (d, b) in x.iter_mut().enumerate() {
        for k in 0..SIDE {
            *b += src[point(axis, d, k)] as u32;
        }
    }
    let total: u32 = x.iter().sum();
    let mut mass = 0u32;
    let mut bx = vec![];
    for k in 1..SIDE {
        mass += x[k - 1];
        if (15..=SIDE - 15).contains(&k) && mass.min(total - mass) * 16 >= total {
            let valley = (x[k - 2] + 2 * x[k - 1] + 2 * x[k] + x[k + 1]) * 2 + x[k - 3] + x[k + 2];
            bx.push((valley, k.abs_diff(SIDE / 2), k))
        }
    }
    bx.sort_unstable();
    let mut kept = Vec::new();
    for (_, _, k) in bx {
        if kept.iter().all(|&old| k.abs_diff(old) >= 9) {
            kept.push(k);
            if kept.len() == 5 {
                break;
            }
        }
    }
    kept
}

// Find an inexpensive route *between* pixels. Penalize crossing ink,
// movement across the scanline and distance to a nearby straight cut.
fn seam(src: &[u8], axis: usize, seed: usize) -> [usize; SIDE] {
    let (lo, hi) = (seed.saturating_sub(19).max(8), (seed + 19).min(SIDE - 8));
    let mut dst = [0; SIDE];
    let mut previous = [[0u8; SIDE]; SIDE];
    for (k, parent) in previous.iter_mut().enumerate() {
        let mut row = [0; SIDE];
        for d in lo..=hi {
            let a = src[point(axis, d - 1, k)] as u32;
            let b = src[point(axis, d, k)] as u32;
            let delta = seed.abs_diff(d) as u32;
            let value = 6 * a.min(b) + a + b + delta * delta / 3;
            let candidates = d.saturating_sub(2).max(lo)..=(d + 2).min(hi);
            let (score, _, prior) = candidates
                .map(|j| (dst[j] + 14 * d.abs_diff(j) as u32, j.abs_diff(d), j))
                .min()
                .unwrap();
            row[d] = score + value;
            parent[d] = prior as u8;
        }
        dst = row;
    }
    let mut route = [0; SIDE];
    let mut step = (lo..=hi)
        .min_by_key(|&d| (dst[d], seed.abs_diff(d)))
        .unwrap();
    for k in (0..SIDE).rev() {
        route[k] = step;
        step = previous[k][step] as usize;
    }
    route
}

fn partition(src: &[u8], axis: usize, line: &[usize; SIDE]) -> Vec<u8> {
    let mut out = vec![0; N];
    for (i, &border) in line.iter().enumerate() {
        for d in 0..border {
            let p = point(axis, d, i);
            out[p] = src[p];
        }
    }
    out
}

fn stats(map: &[Segment; 2]) -> (f64, f64) {
    let weights = map
        .each_ref()
        .map(|item| item.ink.iter().map(|&v| v as u32).sum::<u32>());
    let mut cut = 0u32;
    for (k, &v) in map[0].ink.iter().enumerate() {
        if v == 0 {
            continue;
        }
        for i in [k.saturating_sub(1), k + 1, k.saturating_sub(SIDE), k + SIDE] {
            if i < N && (k / SIDE == i / SIDE || k.abs_diff(i) == SIDE) {
                cut += v.min(map[1].ink[i]) as u32;
            }
        }
    }
    let total = f64::from(weights[0] + weights[1]).max(1.);
    (f64::from(weights[0]) / total, f64::from(cut) / total)
}

impl Reader {
    pub fn divisions(&self, src: &[u8], skip: Option<u32>) -> Check<(f32, Vec<Reading>)> {
        if src.len() != N || !(24..=12800).contains(&src.iter().filter(|&&v| v > 90).count()) {
            return Err("一字分の印字が必要です。".into());
        }
        let (horizontal, field) = self.model.divide(&image::down(src));
        let mut rows = Vec::new();
        for axis in 0..=1 {
            let mut seen = Vec::<Vec<u8>>::new();
            let mut propose = |method, seed, map: Check<[Segment; 2]>| {
                let Ok(map) = map else { return };
                if seen.contains(&map[0].ink) {
                    return;
                }
                let (mass, cut) = stats(&map);
                if !(0.025..=0.975).contains(&mass) {
                    return;
                }
                let mut result = self.classify(map, axis, horizontal, skip);
                seen.push(result.ink.clone());
                for (j, choices) in result.parts.iter_mut().enumerate() {
                    self.order.apply(choices, axis * 2 + j);
                    let mut keys = Vec::new();
                    choices.retain(|v| {
                        if keys.len() < 4 && !keys.contains(&v.scalar) {
                            keys.push(v.scalar);
                            true
                        } else {
                            false
                        }
                    });
                }
                if result.parts.iter().any(Vec::is_empty) {
                    return;
                }
                rows.push(Reading {
                    ink: result.ink,
                    axis,
                    method,
                    seed,
                    mass,
                    cut,
                    regions: result.regions,
                    parts: result.parts,
                })
            };
            propose("model", 0, image::split(src, &field, axis));
            for seed in notches(src, axis) {
                for (method, line) in [("rule", [seed; SIDE]), ("seam", seam(src, axis, seed))] {
                    let first = partition(src, axis, &line);
                    propose(method, seed, image::edited(src, &first))
                }
            }
        }
        Ok((horizontal, rows))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn keeps_both_marks() {
        for axis in 0..2 {
            let mut src = vec![0; N];
            for k in 3..120 {
                let centre = 52 + (k / 3) % 9;
                for d in 10..114 {
                    if d != centre && d != centre + 1 {
                        src[point(axis, d, k)] = 224
                    }
                }
            }
            let line = seam(&src, axis, 55);
            assert!(line.windows(2).all(|v| v[1].abs_diff(v[0]) <= 2));
            let first = partition(&src, axis, &line);
            let map = image::edited(&src, &first).unwrap();
            for (i, &source) in src.iter().enumerate() {
                assert_eq!(map[0].ink[i] + map[1].ink[i], source);
                assert_eq!(map[0].ink[i].min(map[1].ink[i]), 0);
            }
        }
    }
}
