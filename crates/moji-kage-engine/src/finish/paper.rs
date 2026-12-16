//! Second veto on the *assembled* letter. A small gap between strokes
//! can turn into a wall of black at text sizes. Compare paper components
//! to the original rendering at the same weight, without a target font.
//! Approximate coordinate rounding at both 1000/em (current CFF) and
//! 2048/em (the high-resolution proof and the TrueType design grid).
//! Actual TTF and CFF files are checked independently after export.
use super::{Decision, Mark, Mode, Pen};
use crate::{AnalyzedStroke, raster::rasterize_path_u8};
use kurbo::BezPath;

const SIDE: usize = 128;
const N: usize = SIDE * SIDE;
const PAPER: usize = 16;

fn mask(parts: &[BezPath]) -> Vec<u8> {
    let mut full = BezPath::new();
    for v in parts {
        full.extend(v.iter())
    }
    rasterize_path_u8(&full, SIDE as u32)
}

// A CFF1 preview has its own decision boundary. Round absolute
// coordinates, and promote quadratic controls before snapping, just as
// the writer does. Quantize the controls, never the raster pixels.
fn print_mask(parts: &[BezPath], scale: f64, ascent: f64) -> Vec<u8> {
    use kurbo::{PathEl::*, Point};
    let snap = |p: Point| {
        let x = (p.x * scale).round();
        let y = (ascent - p.y * scale).round();
        Point::new(x / scale, (ascent - y) / scale)
    };
    let mut out = BezPath::new();
    for part in parts.iter().rev() {
        let mut pos = Point::ZERO;
        for op in part.reverse_subpaths().iter() {
            match op {
                MoveTo(p) => {
                    out.move_to(snap(p));
                    pos = p
                }
                LineTo(p) => {
                    out.line_to(snap(p));
                    pos = p
                }
                QuadTo(a, b) => {
                    out.curve_to(
                        snap(pos.lerp(a, 2. / 3.)),
                        snap(b.lerp(a, 2. / 3.)),
                        snap(b),
                    );
                    pos = b
                }
                CurveTo(a, b, c) => {
                    out.curve_to(snap(a), snap(b), snap(c));
                    pos = c
                }
                ClosePath => out.close_path(),
            }
        }
    }
    rasterize_path_u8(&out, SIDE as u32)
}

struct Map {
    ids: Vec<usize>,
    n: Vec<usize>,
}

fn links(i: usize) -> [usize; 4] {
    [
        if i >= SIDE { i - SIDE } else { i },
        if i + SIDE < N { i + SIDE } else { i },
        if i % SIDE > 0 { i - 1 } else { i },
        if i % SIDE + 1 < SIDE { i + 1 } else { i },
    ]
}

impl Map {
    fn make(image: &[u8], level: u8) -> Self {
        let mut ids = vec![0; N];
        let mut n = vec![0, 0];
        let mut todo = Vec::with_capacity(N);
        for i in 0..N {
            if image[i] >= level || ids[i] != 0 {
                continue;
            }
            let id = n.len();
            let mut border = false;
            todo.clear();
            todo.push(i);
            ids[i] = id;
            let mut pos = 0;
            while pos < todo.len() {
                let q = todo[pos];
                pos += 1;
                border |= q < SIDE || q >= N - SIDE || q % SIDE == 0 || q % SIDE + 1 == SIDE;
                for j in links(q) {
                    if image[j] < level && ids[j] == 0 {
                        todo.push(j);
                        ids[j] = id
                    }
                }
            }
            if border {
                n[1] += todo.len();
                for &j in &todo {
                    ids[j] = 1
                }
            } else {
                n.push(todo.len())
            }
        }
        Self { ids, n }
    }
}

fn evidence(a: &[u8], b: &[u8], level: u8) -> Option<Vec<usize>> {
    let old = Map::make(a, level);
    let new = Map::make(b, level);
    if old.n[2..].iter().chain(&new.n[2..]).all(|&s| s < PAPER) {
        return None;
    }
    // Exclude dust before building the intersection matrix. This also
    // bounds memory even for an irregular imported glyph.
    fn active(v: &Map) -> (Vec<usize>, usize) {
        let mut count = 1;
        let mut ids = vec![0; v.n.len()];
        for (k, &s) in v.n.iter().enumerate().skip(2) {
            if s >= PAPER / 2 {
                ids[k] = count;
                count += 1
            }
        }
        (ids, count)
    }
    let (l, n) = active(&old);
    let (r, m) = active(&new);
    let mut hits = vec![0; n * m];
    for j in 0..N {
        let p = l[old.ids[j]];
        let q = r[new.ids[j]];
        if p > 0 && q > 0 {
            hits[p * m + q] += 1
        }
    }
    let mut f = vec![0; n];
    let mut g = vec![0; m];
    for i in 1..n {
        for j in 1..m {
            let v = hits[i * m + j];
            if v > hits[i * m + f[i]] {
                f[i] = j
            }
            if v > hits[g[j] * m + j] {
                g[j] = i
            }
        }
    }
    // A 32-pixel enclosed region is the smallest reported by
    // quality-audit. A small pocket can cross that threshold even
    // if the topological number of enclosed regions is unchanged.
    let mut left_size = vec![0; n];
    let mut right_size = vec![0; m];
    for (i, &j) in l.iter().enumerate() {
        left_size[j] = old.n[i];
    }
    for (i, &j) in r.iter().enumerate() {
        right_size[j] = new.n[i];
    }
    let lost: Vec<_> = l
        .iter()
        .enumerate()
        .map(|(id, &p)| {
            let q = f[p];
            p > 0
                && old.n[id] >= PAPER
                && (q == 0
                    || g[q] != p
                    || hits[p * m + q] * 3 < old.n[id]
                    || old.n[id] >= 32 && right_size[q] < 32)
        })
        .collect();
    let born: Vec<_> = r
        .iter()
        .enumerate()
        .map(|(id, &q)| {
            let p = g[q];
            q > 0
                && new.n[id] >= PAPER
                && (p == 0
                    || f[p] != q
                    || hits[p * m + q] * 3 < new.n[id]
                    || new.n[id] >= 32 && left_size[p] < 32)
        })
        .collect();
    if !lost.contains(&true) && !born.contains(&true) {
        return None;
    }
    let sensitive = |i: usize| lost[old.ids[i]] || born[new.ids[i]];
    let mut points = vec![];
    for i in 0..N {
        if (a[i] < level) != (b[i] < level) && (sensitive(i) || links(i).into_iter().any(sensitive))
        {
            points.push(i)
        }
    }
    Some(points)
}

fn restore(source: &[BezPath], work: &mut [BezPath], marks: &mut [Mark]) {
    if !marks.iter().any(|m| m.decision == Decision::Changed) {
        return;
    }
    let before = mask(source);
    let grids = [(5., 880.), (10.24, 1802.)].map(|(s, a)| (s, a, print_mask(source, s, a)));
    loop {
        let after = mask(work);
        let Some(points) = [102u8, 77, 128, 135]
            .into_iter()
            .find_map(|v| evidence(&before, &after, v))
            .or_else(|| {
                grids.iter().find_map(|(s, a, quantized)| {
                    let exported = print_mask(work, *s, *a);
                    [102u8, 77, 128]
                        .into_iter()
                        .find_map(|v| evidence(quantized, &exported, v))
                })
            })
        else {
            return;
        };
        let idx = marks
            .iter()
            .enumerate()
            .filter(|(_, m)| m.decision == Decision::Changed)
            .map(|(pos, m)| {
                let a = rasterize_path_u8(&source[m.index], SIDE as u32);
                let b = rasterize_path_u8(&work[m.index], SIDE as u32);
                (
                    pos,
                    points
                        .iter()
                        .map(|&i| a[i].abs_diff(b[i]) as u64)
                        .sum::<u64>(),
                )
            })
            .max_by_key(|x| x.1);
        let Some((pos, value)) = idx else { return };
        if value == 0 {
            // Cannot attribute this change reliably. Retain all original
            // strokes in this glyph rather than guessing which one did it.
            for m in marks.iter_mut().filter(|m| m.decision == Decision::Changed) {
                work[m.index] = source[m.index].clone();
                m.decision = Decision::Paper;
            }
            return;
        }
        let m = &mut marks[pos];
        work[m.index] = source[m.index].clone();
        m.decision = Decision::Paper;
    }
}

impl Pen {
    /// Apply the same local checks as `apply`, then test the combined
    /// impression for a loss, merge, split or gain of enclosed white.
    pub fn apply_for_print(
        &self,
        items: &[AnalyzedStroke],
        layers: &mut [BezPath],
        weight: i8,
        mode: Mode,
    ) -> Result<Vec<Mark>, String> {
        let source = layers.to_vec();
        let mut marks = self.apply(items, layers, weight, mode)?;
        restore(&source, layers, &mut marks);
        Ok(marks)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn open_and_closed() {
        let mut a = vec![0; N];
        for x in 10..40 {
            for y in 10..33 {
                if x == 10 || x == 39 || y == 10 || y == 32 {
                    a[y * SIDE + x] = 255
                }
            }
        }
        let mut b = a.clone();
        b[10 * SIDE + 18] = 0;
        assert!(evidence(&a, &a, 100).is_none());
        assert!(evidence(&a, &b, 100).is_some_and(|v| !v.is_empty()));
        assert!(evidence(&b, &a, 100).is_some_and(|v| !v.is_empty()));
    }
    #[test]
    fn equal_counts_changed_position() {
        let mut a = vec![255; N];
        let mut b = a.clone();
        for i in 10..17 {
            for j in 12..42 {
                a[i * SIDE + j] = 0;
                b[i * SIDE + j + 50] = 0
            }
        }
        assert!(evidence(&a, &b, 100).is_some());
    }
}
