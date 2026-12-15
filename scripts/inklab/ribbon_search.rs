//! Find long ink paths as weak prompts for the learned profile reader.
//! An observation has no explicit strokes, crossing labels or glyph ID.
//! Work in two coordinate systems, horizontal and its transpose.
use std::cell::RefCell;
const N: usize = 128;
const STEP: usize = 3;
const SPAN: usize = 43;
const K: usize = 5;
const INVALID: f64 = -1e6;

#[derive(Clone, Copy)]
struct Cell {
    reward: f64,
    radius: usize,
}

fn survey(img: &[f64], vert: bool) -> Vec<Cell> {
    let mut field = vec![
        Cell {
            reward: -6.25,
            radius: 3
        };
        N * SPAN
    ];
    for i in 0..SPAN {
        let x = i * STEP + 1;
        let at = |y: usize| if vert { img[x * N + y] } else { img[y * N + x] };
        let mut y = 0;
        while y < N {
            if at(y) < 0.38 {
                y += 1;
                continue;
            }
            let start = y;
            while y < N && at(y) >= 0.38 {
                y += 1
            }
            let edge = |a: usize, prev: Option<usize>| {
                let l = at(a);
                let r = prev.map(at).unwrap_or(0.);
                ((l - 0.38) / (l - r).max(1e-8)).clamp(0., 1.)
            };
            let p = start as f64 + 0.5 - edge(start, start.checked_sub(1));
            let q = y as f64 - 0.5 + edge(y - 1, (y < N).then_some(y));
            let width = q - p;
            let reliability = 1. / (1. + (width / 29.).powi(6));
            for j in start..y {
                let error = (j as f64 + 0.5 - 0.5 * (p + q)) / (0.8 + width * 0.36);
                let center = (-error * error).exp();
                let score = 0.13 + reliability * (0.12 + 0.76 * center);
                field[i * N + j] = Cell {
                    reward: score * (0.65 + 0.35 * at(j)),
                    radius: (0.84 * width).round().clamp(3., 13.) as usize,
                };
            }
        }
    }
    field
}

#[derive(Clone)]
pub struct Trace {
    pub score: f64,
    pub start: usize,
    pub points: Vec<usize>,
}

fn best(field: &[Cell]) -> Trace {
    // States are sample row and incoming slope, in units of 1/3.
    let mut prev = vec![INVALID; N * K];
    let mut here = vec![INVALID; N * K];
    let mut link = vec![u8::MAX; SPAN * N * K];
    let mut top = (0., 0, 0);
    for i in 0..SPAN {
        for y in 0..N {
            let local = field[i * N + y].reward;
            for v in 0..K {
                let delta = v as isize - 2;
                let a = y as isize - delta;
                let pos = y * K + v;
                let mut z = 0.;
                if (0..N as isize).contains(&a) {
                    for k in 0..K {
                        let ds = v as f64 - k as f64;
                        let option = prev[a as usize * K + k] - 0.17 * ds * ds;
                        if option > z {
                            z = option;
                            link[i * N * K + pos] = k as u8
                        }
                    }
                }
                here[pos] = local + z - 0.080 * (delta * delta) as f64;
                if here[pos] > top.0 {
                    top = (here[pos], i, pos)
                }
            }
        }
        std::mem::swap(&mut prev, &mut here);
    }
    let (score, mut i, mut pos) = top;
    let mut points = vec![];
    loop {
        let y = pos / K;
        points.push(y);
        let k = link[i * N * K + pos];
        if k == u8::MAX {
            break;
        }
        let prior = y + 2 - pos % K;
        pos = prior * K + k as usize;
        i -= 1;
    }
    points.reverse();
    Trace {
        score,
        start: i,
        points,
    }
}

pub fn search(img: &[f64], vert: bool, num: usize) -> Vec<Trace> {
    let mut field = survey(img, vert);
    let mut out = vec![];
    for _ in 0..num {
        let q = best(&field);
        if q.score < 5.5 || q.points.len() < 7 {
            break;
        }
        for (i, &v) in q.points.iter().enumerate() {
            let pos = (q.start + i) * N;
            let r = field[pos + v].radius;
            for k in v.saturating_sub(r)..=(v + r).min(N - 1) {
                field[pos + k].reward = -3.75;
            }
        }
        if q.score > 0.36 * q.points.len() as f64 {
            out.push(q);
        }
    }
    out
}

thread_local! {
    static TRACK:RefCell<Vec<f64>>=const{RefCell::new(Vec::new())};
}
#[unsafe(no_mangle)]
pub extern "C" fn field() -> *mut f64 {
    TRACK.with_borrow_mut(|s| {
        s.resize(N * N, 0.);
        s.as_mut_ptr()
    })
}
#[unsafe(no_mangle)]
pub extern "C" fn propose(axes: usize, num: usize) -> *const f64 {
    TRACK.with_borrow_mut(|s| {
        if s.len() != N * N
            || !s.iter().all(|v| (0.0..=1.).contains(v))
            || num > 12
            || axes == 0
            || axes > 3
        {
            return std::ptr::null();
        }
        let mut w = vec![0.];
        for k in 0..2 {
            if axes & (1 << k) == 0 {
                continue;
            }
            for q in search(s, k == 1, num) {
                w.extend([
                    k as f64,
                    q.score,
                    (q.start * STEP) as f64 + 1.5,
                    q.points.len() as f64,
                ]);
                w.extend(q.points.iter().map(|v| *v as f64 + 0.5));
            }
        }
        w[0] = w.len() as f64;
        *s = w;
        s.as_ptr()
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn crosses() {
        let mut a = vec![0.; N * N];
        for y in 10..110 {
            for x in 19..100 {
                if (44..53).contains(&x) || (23..31).contains(&y) || (53..61).contains(&y) {
                    a[y * N + x] = 1.
                }
            }
        }
        let h = search(&a, false, 6);
        assert_eq!(h.len(), 2);
        for t in h {
            assert_eq!(t.points.len(), 27)
        }
        let v = search(&a, true, 6);
        assert_eq!(v.len(), 1);
        assert_eq!(v[0].points.len(), 34);
    }
    #[test]
    fn blank() {
        assert!(search(&vec![0.; N * N], false, 4).is_empty());
    }
}
