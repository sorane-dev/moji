//! Resampling and ownership of foreground pixels. Ink values increase toward black.
//! Keep each detached dot with its neighbors when the local evidence is ambiguous.

use crate::Check;

pub const SIDE: usize = 128;
pub const EDGE: usize = 48;
pub const N: usize = SIDE * SIDE;

pub fn down(data: &[u8]) -> Vec<u8> {
    let mut small = Vec::with_capacity(4096);
    for y in (0..SIDE).step_by(2) {
        for x in (0..SIDE).step_by(2) {
            let i = y * SIDE + x;
            small.push(
                ((data[i] as u16
                    + data[i + 1] as u16
                    + data[i + SIDE] as u16
                    + data[i + SIDE + 1] as u16
                    + 2)
                    / 4) as u8,
            )
        }
    }
    small
}

pub type Rect = [usize; 4];
pub(crate) fn bounds(x: &[u8]) -> Check<Rect> {
    let (mut left, mut top, mut right, mut bottom) = (SIDE, SIDE, 0, 0);
    for (k, &v) in x.iter().enumerate() {
        if v >= 92 {
            let i = k % SIDE;
            let j = k / SIDE;
            left = left.min(i);
            top = top.min(j);
            right = right.max(i + 1);
            bottom = bottom.max(j + 1);
        }
    }
    if left + 5 > right || top + 5 > bottom {
        return Err("二つの部品に分けられません。組み方を変えるか、上下か左右に分かれる字を試してください。".into());
    }
    Ok([left, top, right - left, bottom - top])
}

/// pixel-center interpolation with replication at the border
fn linear(pos: usize, from: usize, to: usize) -> (usize, usize, f32) {
    let r = ((pos as f32 + 0.5) * from as f32 / to as f32 - 0.5).clamp(0., (from - 1) as f32);
    let i = r.floor() as usize;
    (i, (i + 1).min(from - 1), r - i as f32)
}
fn taps(pos: usize, from: usize, to: usize, area: bool) -> Vec<(usize, f32)> {
    if area {
        let a = pos * from;
        let b = a + from;
        (a / to..b.div_ceil(to))
            .map(|i| {
                (
                    i,
                    ((b.min((i + 1) * to) - a.max(i * to)) as f32) / from as f32,
                )
            })
            .collect()
    } else {
        let (i, j, w) = linear(pos, from, to);
        vec![(i, 1. - w), (j, w)]
    }
}
fn trim(data: &[u8], [left, top, w, h]: Rect) -> Vec<u8> {
    let m = EDGE - 4;
    let area = w >= m && h >= m;
    let x = (0..m).map(|i| taps(i, w, m, area)).collect::<Vec<_>>();
    let mut out = vec![0; EDGE * EDGE];
    for j in 0..m {
        let y = taps(j, h, m, area);
        for (i, wx) in x.iter().enumerate() {
            let mut sum = 0.;
            for &(y, v) in &y {
                for &(x, u) in wx {
                    sum += data[(y + top) * SIDE + x + left] as f32 * u * v
                }
            }
            out[(j + 2) * EDGE + i + 2] = sum.round_ties_even() as u8;
        }
    }
    out
}

pub struct Segment {
    pub rect: Rect,
    pub chip: Vec<u8>,
    pub ink: Vec<u8>,
}

pub fn split(src: &[u8], field: &[f32], axis: usize) -> Check<[Segment; 2]> {
    debug_assert_eq!(field.len(), 8192);
    let samples: Vec<_> = (0..SIDE).map(|i| linear(i, 64, SIDE)).collect();
    let mut mask = Vec::with_capacity(N);
    let read = |x, y| field[(y * 64usize + x) * 2 + axis];
    for &(y, v, b) in &samples {
        for &(x, u, a) in &samples {
            mask.push(
                (1. - b) * ((1. - a) * read(x, y) + a * read(u, y))
                    + b * ((1. - a) * read(x, v) + a * read(u, v)),
            );
        }
    }
    let cutoff = src.iter().filter(|&&v| v >= 64).count() * 21 / 100;
    let mut seen = vec![false; N];
    let mut queue = Vec::new();
    for (i, &s) in src.iter().enumerate() {
        if s < 64 || seen[i] {
            continue;
        }
        seen[i] = true;
        queue.clear();
        queue.push(i);
        let mut pos = 0;
        let mut mass = 0.;
        let mut tally = 0.;
        while pos < queue.len() {
            let k = queue[pos];
            pos += 1;
            mass += src[k] as f32;
            tally += src[k] as f32 * mask[k];
            let x = k % SIDE;
            let y = k / SIDE;
            for v in y.saturating_sub(1)..=(y + 1).min(SIDE - 1) {
                for u in x.saturating_sub(1)..=(x + 1).min(SIDE - 1) {
                    let index = v * SIDE + u;
                    if !seen[index] && src[index] >= 64 {
                        queue.push(index);
                        seen[index] = true;
                    }
                }
            }
        }
        let vote = tally / mass;
        if !(0.2..=0.8).contains(&vote) || queue.len() < cutoff {
            for &k in &queue {
                mask[k] = vote
            }
        }
    }
    let part = |a: bool| -> Check<Segment> {
        let ink: Vec<u8> = src
            .iter()
            .zip(&mask)
            .map(|(&s, &q)| if (q >= 0.5) == a { s } else { 0 })
            .collect();
        let rect = bounds(&ink)?;
        Ok(Segment {
            rect,
            chip: trim(&ink, rect),
            ink,
        })
    };
    Ok([part(true)?, part(false)?])
}

/// A manual correction may transfer ink between the two boxes, but
/// never introduce ink, erase a stroke or change the original print.
pub fn edited(src: &[u8], first: &[u8]) -> Check<[Segment; 2]> {
    if src.len() != N || first.len() != N || src.iter().zip(first).any(|(&a, &b)| b != 0 && b != a)
    {
        return Err("元の印字と合わない分け方です。".into());
    }
    let pack = |ink: Vec<u8>| -> Check<Segment> {
        let rect = bounds(&ink)?;
        Ok(Segment {
            rect,
            chip: trim(&ink, rect),
            ink,
        })
    };
    Ok([
        pack(first.to_vec())?,
        pack(src.iter().zip(first).map(|(&s, &a)| s - a).collect())?,
    ])
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn split_conserves_ink() {
        let mut data = vec![0; N];
        let field = (0..8192)
            .map(|i| if i / 2 % 64 < 32 { 1. } else { 0. })
            .collect::<Vec<_>>();
        for y in 25..101 {
            for x in 10..116 {
                if !(48..80).contains(&x) {
                    data[y * SIDE + x] = 193;
                }
            }
        }
        let [a, b] = split(&data, &field, 0).unwrap();
        assert_eq!(a.rect, [10, 25, 38, 76]);
        assert_eq!(b.rect, [80, 25, 36, 76]);
        assert_eq!(a.chip.iter().filter(|v| **v == 193).count(), 44 * 44);
        for (k, v) in data.iter().enumerate() {
            assert_eq!(*v, a.ink[k] + b.ink[k]);
        }
        assert!(split(&data, &vec![0.; 8192], 1).is_err());
        let [x, y] = edited(&data, &a.ink).unwrap();
        assert_eq!(x.chip, a.chip);
        assert_eq!(y.chip, b.chip);
        let mut broken = x.ink;
        broken[0] = 1;
        assert!(edited(&data, &broken).is_err());
        assert!(edited(&data, &data).is_err());
    }
}
