//! Second veto on the *assembled* letter. A small gap between strokes
//! can turn into a wall of black at text sizes. Compare paper components
//! to the original rendering at the same weight, without a target font.
//! Approximate coordinate rounding at both 1000/em (current CFF) and
//! 2048/em (the high-resolution proof and the TrueType design grid).
//! Actual TTF and CFF files are checked independently after export.
use super::{Decision, Mark, Mode, Pen};
use crate::{
    AnalyzedStroke,
    raster::{rasterize_bezpaths_into, rasterize_skia_path_into},
};
use kurbo::BezPath;

const SIDE: usize = 128;
const N: usize = SIDE * SIDE;
const PAPER: usize = 16;

const _: () = assert!(SIDE == 128 && SIDE <= u8::MAX as usize && N <= u16::MAX as usize);

// A CFF1 preview has its own decision boundary. Round absolute
// coordinates, and promote quadratic controls before snapping, just as
// the writer does. Quantize the controls, never the raster pixels.
fn print_mask_into(
    parts: &[BezPath],
    scale: f64,
    ascent: f64,
    pixmap: &mut tiny_skia::Pixmap,
    out: &mut Vec<u8>,
) {
    use kurbo::{PathEl::*, Point};
    let snap = |p: Point| {
        let x = (p.x * scale).round();
        let y = (ascent - p.y * scale).round();
        Point::new(x / scale, (ascent - y) / scale)
    };
    let mut pb = tiny_skia::PathBuilder::new();
    for part in parts.iter().rev() {
        let mut pos = Point::ZERO;
        for op in part.reverse_subpaths().iter() {
            match op {
                MoveTo(p) => {
                    let s = snap(p);
                    pb.move_to(s.x as f32, s.y as f32);
                    pos = p;
                }
                LineTo(p) => {
                    let s = snap(p);
                    pb.line_to(s.x as f32, s.y as f32);
                    pos = p;
                }
                QuadTo(a, b) => {
                    let c1 = snap(pos.lerp(a, 2. / 3.));
                    let c2 = snap(b.lerp(a, 2. / 3.));
                    let end = snap(b);
                    pb.cubic_to(
                        c1.x as f32,
                        c1.y as f32,
                        c2.x as f32,
                        c2.y as f32,
                        end.x as f32,
                        end.y as f32,
                    );
                    pos = b;
                }
                CurveTo(a, b, c) => {
                    let c1 = snap(a);
                    let c2 = snap(b);
                    let end = snap(c);
                    pb.cubic_to(
                        c1.x as f32,
                        c1.y as f32,
                        c2.x as f32,
                        c2.y as f32,
                        end.x as f32,
                        end.y as f32,
                    );
                    pos = c;
                }
                ClosePath => pb.close(),
            }
        }
    }
    let Some(skia_path) = pb.finish() else {
        out.resize(N, 0);
        out.fill(0);
        return;
    };
    rasterize_skia_path_into(&skia_path, pixmap, out);
}

#[derive(Clone, Copy)]
struct Run {
    y: u8,
    x0: u8,
    x1: u8,
    root: u16,
}

struct Map {
    ids: Vec<u16>,
    n: Vec<usize>,
    enclosed_runs: Vec<(u16, u16, u16)>,
}

struct CclScratch {
    runs: Vec<Run>,
    parent: Vec<u16>,
    is_border: Vec<bool>,
    comp_size: Vec<usize>,
    final_id: Vec<u16>,
}

struct Scratch {
    ccl: CclScratch,
    new_map: Map,
}

impl Scratch {
    fn new() -> Self {
        Self {
            ccl: CclScratch {
                runs: Vec::with_capacity(512),
                parent: Vec::with_capacity(512),
                is_border: Vec::with_capacity(512),
                comp_size: Vec::with_capacity(512),
                final_id: Vec::with_capacity(512),
            },
            new_map: Map::new(),
        }
    }
}

#[inline]
fn find_root(parent: &mut [u16], mut x: u16) -> u16 {
    while parent[x as usize] != x {
        let p = parent[x as usize];
        parent[x as usize] = parent[p as usize];
        x = p;
    }
    x
}

#[inline]
fn union_runs(parent: &mut [u16], is_border: &mut [bool], a: u16, b: u16) {
    let ra = find_root(parent, a);
    let rb = find_root(parent, b);
    if ra != rb {
        let (lo, hi) = if ra < rb { (ra, rb) } else { (rb, ra) };
        parent[hi as usize] = lo;
        is_border[lo as usize] |= is_border[hi as usize];
    }
}

fn links(i: usize) -> [usize; 4] {
    let row = i >> 7;
    let col = i & 127;
    [
        if row > 0 { i - SIDE } else { i },
        if row + 1 < SIDE { i + SIDE } else { i },
        if col > 0 { i - 1 } else { i },
        if col + 1 < SIDE { i + 1 } else { i },
    ]
}

impl Map {
    fn new() -> Self {
        Self {
            ids: vec![0; N],
            n: Vec::with_capacity(64),
            enclosed_runs: Vec::with_capacity(256),
        }
    }

    fn make_into(&mut self, image: &[u8], level: u8, ccl: &mut CclScratch) {
        ccl.runs.clear();
        ccl.parent.clear();
        ccl.is_border.clear();

        let mut prev_start = 0usize;
        let mut prev_end = 0usize;
        for y in 0..SIDE {
            let row = &image[y * SIDE..(y + 1) * SIDE];
            let cur_start = ccl.runs.len();
            let edge_y = y == 0 || y + 1 == SIDE;
            let mut x = 0usize;
            while x < SIDE {
                if row[x] >= level {
                    x += 1;
                    continue;
                }
                let x0 = x;
                x += 1;
                while x < SIDE && row[x] < level {
                    x += 1;
                }
                let x1 = x;
                let idx = ccl.runs.len() as u16;
                ccl.parent.push(idx);
                ccl.is_border.push(edge_y || x0 == 0 || x1 == SIDE);
                ccl.runs.push(Run {
                    y: y as u8,
                    x0: x0 as u8,
                    x1: x1 as u8,
                    root: idx,
                });
            }
            let cur_end = ccl.runs.len();
            if y > 0 && prev_start < prev_end && cur_start < cur_end {
                let mut p = prev_start;
                let mut c = cur_start;
                while p < prev_end && c < cur_end {
                    let rp = ccl.runs[p];
                    let rc = ccl.runs[c];
                    if rp.x1 <= rc.x0 {
                        p += 1;
                    } else if rc.x1 <= rp.x0 {
                        c += 1;
                    } else {
                        union_runs(&mut ccl.parent, &mut ccl.is_border, p as u16, c as u16);
                        if rp.x1 <= rc.x1 {
                            p += 1;
                        } else {
                            c += 1;
                        }
                    }
                }
            }
            prev_start = cur_start;
            prev_end = cur_end;
        }

        let run_count = ccl.runs.len();
        ccl.comp_size.clear();
        ccl.comp_size.resize(run_count, 0);
        for (idx, run) in ccl.runs.iter_mut().enumerate() {
            let root = find_root(&mut ccl.parent, idx as u16);
            run.root = root;
            ccl.comp_size[root as usize] += (run.x1 - run.x0) as usize;
        }

        ccl.final_id.clear();
        ccl.final_id.resize(run_count, 0);
        self.n.clear();
        self.n.push(0);
        self.n.push(0);
        for root in 0..run_count {
            if ccl.parent[root] != root as u16 {
                continue;
            }
            if ccl.is_border[root] {
                self.n[1] += ccl.comp_size[root];
                ccl.final_id[root] = 1;
            } else {
                ccl.final_id[root] = self.n.len() as u16;
                self.n.push(ccl.comp_size[root]);
            }
        }

        self.ids.fill(0);
        self.enclosed_runs.clear();
        for run in &ccl.runs {
            let fid = ccl.final_id[run.root as usize];
            if fid >= 2 {
                let row_off = (run.y as usize) * SIDE;
                let s = row_off + (run.x0 as usize);
                let e = row_off + (run.x1 as usize);
                self.ids[s..e].fill(fid);
                self.enclosed_runs.push((s as u16, e as u16, fid));
            }
        }
    }
}

fn evidence_with_maps(
    a: &[u8],
    b: &[u8],
    level: u8,
    cached_old: &mut Option<Map>,
    scratch: &mut Scratch,
) -> Option<Vec<usize>> {
    if !a
        .iter()
        .zip(b.iter())
        .any(|(&x, &y)| (x < level) != (y < level))
    {
        return None;
    }
    let old = cached_old.get_or_insert_with(|| {
        let mut m = Map::new();
        m.make_into(a, level, &mut scratch.ccl);
        m
    });
    let new = &mut scratch.new_map;
    new.make_into(b, level, &mut scratch.ccl);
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
    let (l, n) = active(old);
    let (r, m) = active(new);
    let mut hits = vec![0; n * m];
    for &(s, e, oid) in &old.enclosed_runs {
        let p = l[oid as usize];
        if p == 0 {
            continue;
        }
        let row_hits = &mut hits[p * m..(p + 1) * m];
        for &nid in &new.ids[s as usize..e as usize] {
            let q = r[nid as usize];
            if q > 0 {
                row_hits[q] += 1;
            }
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
    let sensitive = |i: usize| lost[old.ids[i] as usize] || born[new.ids[i] as usize];
    let mut points = vec![];
    for i in 0..N {
        if (a[i] < level) != (b[i] < level) && (sensitive(i) || links(i).into_iter().any(sensitive))
        {
            points.push(i)
        }
    }
    Some(points)
}

#[cfg(test)]
fn evidence(a: &[u8], b: &[u8], level: u8) -> Option<Vec<usize>> {
    let mut cached_old = None;
    let mut scratch = Scratch::new();
    evidence_with_maps(a, b, level, &mut cached_old, &mut scratch)
}

fn restore(source: &[BezPath], work: &mut [BezPath], marks: &mut [Mark]) {
    if !marks.iter().any(|m| m.decision == Decision::Changed) {
        return;
    }
    let Some(mut pixmap) = tiny_skia::Pixmap::new(SIDE as u32, SIDE as u32) else {
        return;
    };
    let mut before = Vec::with_capacity(N);
    rasterize_bezpaths_into(source, &mut pixmap, &mut before);
    let mut after = Vec::with_capacity(N);
    let mut exported = Vec::with_capacity(N);
    let mut attr_a = Vec::with_capacity(N);
    let mut attr_b = Vec::with_capacity(N);
    let mut before_maps: [Option<Map>; 4] = [None, None, None, None];
    let mut grid_sources: [Option<Vec<u8>>; 2] = [None, None];
    let mut grid_maps: [[Option<Map>; 3]; 2] = [[None, None, None], [None, None, None]];
    let mut scratch = Scratch::new();
    const BEFORE_LEVELS: [u8; 4] = [102, 77, 128, 135];
    const GRID_LEVELS: [u8; 3] = [102, 77, 128];
    const GRID_PARAMS: [(f64, f64); 2] = [(5., 880.), (10.24, 1802.)];
    loop {
        rasterize_bezpaths_into(work, &mut pixmap, &mut after);
        let Some(points) = BEFORE_LEVELS
            .iter()
            .enumerate()
            .find_map(|(li, &v)| {
                evidence_with_maps(&before, &after, v, &mut before_maps[li], &mut scratch)
            })
            .or_else(|| {
                GRID_PARAMS.iter().enumerate().find_map(|(gi, &(s, a))| {
                    let quantized = grid_sources[gi].get_or_insert_with(|| {
                        let mut buf = Vec::with_capacity(N);
                        print_mask_into(source, s, a, &mut pixmap, &mut buf);
                        buf
                    });
                    print_mask_into(work, s, a, &mut pixmap, &mut exported);
                    GRID_LEVELS.iter().enumerate().find_map(|(li, &v)| {
                        evidence_with_maps(
                            quantized,
                            &exported,
                            v,
                            &mut grid_maps[gi][li],
                            &mut scratch,
                        )
                    })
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
                rasterize_bezpaths_into(
                    std::slice::from_ref(&source[m.index]),
                    &mut pixmap,
                    &mut attr_a,
                );
                rasterize_bezpaths_into(
                    std::slice::from_ref(&work[m.index]),
                    &mut pixmap,
                    &mut attr_b,
                );
                (
                    pos,
                    points
                        .iter()
                        .map(|&i| attr_a[i].abs_diff(attr_b[i]) as u64)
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

#[cfg(feature = "ink-models")]
struct MasterPaperCache<'a> {
    source: &'a [BezPath],
    before: Vec<u8>,
    before_maps: [Option<Map>; 4],
    grid_sources: [Option<Vec<u8>>; 2],
    grid_maps: [[Option<Map>; 3]; 2],
}

#[cfg(feature = "ink-models")]
fn restore_synced(
    sources: &[Vec<BezPath>],
    works: &mut [Vec<BezPath>],
    default_idx: usize,
    marks: &mut [Mark],
) {
    if !marks.iter().any(|m| m.decision == Decision::Changed) || sources.is_empty() {
        return;
    }
    let Some(mut pixmap) = tiny_skia::Pixmap::new(SIDE as u32, SIDE as u32) else {
        return;
    };
    const BEFORE_LEVELS: [u8; 4] = [102, 77, 128, 135];
    const GRID_LEVELS: [u8; 3] = [102, 77, 128];
    const GRID_PARAMS: [(f64, f64); 2] = [(5., 880.), (10.24, 1802.)];

    let m_count = sources.len();
    let mut order: Vec<usize> = Vec::with_capacity(m_count);
    order.push(default_idx.min(m_count - 1));
    if !order.contains(&(m_count - 1)) {
        order.push(m_count - 1);
    }
    for m in 0..m_count {
        if !order.contains(&m) {
            order.push(m);
        }
    }

    let mut caches: Vec<MasterPaperCache<'_>> = sources
        .iter()
        .map(|src| {
            let mut before = Vec::with_capacity(N);
            rasterize_bezpaths_into(src, &mut pixmap, &mut before);
            MasterPaperCache {
                source: src,
                before,
                before_maps: [None, None, None, None],
                grid_sources: [None, None],
                grid_maps: [[None, None, None], [None, None, None]],
            }
        })
        .collect();

    let mut after = Vec::with_capacity(N);
    let mut exported = Vec::with_capacity(N);
    let mut attr_a = Vec::with_capacity(N);
    let mut attr_b = Vec::with_capacity(N);
    let mut scratch = Scratch::new();

    loop {
        let mut culprit: Option<(usize, Vec<usize>)> = None;
        for &k in &order {
            let c = &mut caches[k];
            rasterize_bezpaths_into(&works[k], &mut pixmap, &mut after);
            let pts = BEFORE_LEVELS
                .iter()
                .enumerate()
                .find_map(|(li, &v)| {
                    evidence_with_maps(&c.before, &after, v, &mut c.before_maps[li], &mut scratch)
                })
                .or_else(|| {
                    GRID_PARAMS.iter().enumerate().find_map(|(gi, &(s, a))| {
                        let quantized = c.grid_sources[gi].get_or_insert_with(|| {
                            let mut buf = Vec::with_capacity(N);
                            print_mask_into(c.source, s, a, &mut pixmap, &mut buf);
                            buf
                        });
                        print_mask_into(&works[k], s, a, &mut pixmap, &mut exported);
                        GRID_LEVELS.iter().enumerate().find_map(|(li, &v)| {
                            evidence_with_maps(
                                quantized,
                                &exported,
                                v,
                                &mut c.grid_maps[gi][li],
                                &mut scratch,
                            )
                        })
                    })
                });
            if let Some(points) = pts {
                culprit = Some((k, points));
                break;
            }
        }
        let Some((k, points)) = culprit else {
            return;
        };
        let idx = marks
            .iter()
            .enumerate()
            .filter(|(_, m)| m.decision == Decision::Changed)
            .map(|(pos, m)| {
                rasterize_bezpaths_into(
                    std::slice::from_ref(&sources[k][m.index]),
                    &mut pixmap,
                    &mut attr_a,
                );
                rasterize_bezpaths_into(
                    std::slice::from_ref(&works[k][m.index]),
                    &mut pixmap,
                    &mut attr_b,
                );
                (
                    pos,
                    points
                        .iter()
                        .map(|&i| attr_a[i].abs_diff(attr_b[i]) as u64)
                        .sum::<u64>(),
                )
            })
            .max_by_key(|x| x.1);
        let Some((pos, value)) = idx else { return };
        if value == 0 {
            for m in marks.iter_mut().filter(|m| m.decision == Decision::Changed) {
                for master in 0..m_count {
                    works[master][m.index] = sources[master][m.index].clone();
                }
                m.decision = Decision::Paper;
            }
            return;
        }
        let stroke_idx = marks[pos].index;
        for master in 0..m_count {
            works[master][stroke_idx] = sources[master][stroke_idx].clone();
        }
        marks[pos].decision = Decision::Paper;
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
        self.apply_for_print_skipping(items, layers, weight, mode, &[])
    }

    pub fn apply_for_print_skipping(
        &self,
        items: &[AnalyzedStroke],
        layers: &mut [BezPath],
        weight: i8,
        mode: Mode,
        skip: &[bool],
    ) -> Result<Vec<Mark>, String> {
        let source = layers.to_vec();
        let mut marks = self.apply_with_skip(items, layers, weight, mode, skip)?;
        restore(&source, layers, &mut marks);
        Ok(marks)
    }

    #[cfg(feature = "ink-models")]
    #[allow(clippy::too_many_arguments)]
    pub(super) fn apply_for_print_synced_skipping(
        &self,
        items: &[AnalyzedStroke],
        masters: &mut [Vec<BezPath>],
        weights: &[i8],
        default_idx: usize,
        mode: Mode,
        skip: &[bool],
    ) -> Result<Vec<Mark>, String> {
        let sources: Vec<Vec<BezPath>> = masters.to_vec();
        let mut marks =
            self.apply_synced_with_skip(items, masters, weights, default_idx, mode, skip)?;
        restore_synced(&sources, masters, default_idx, &mut marks);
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

    #[test]
    fn run_ccl_matches_bfs_on_multi_hole_mask() {
        fn bfs_map(image: &[u8], level: u8) -> (Vec<usize>, Vec<usize>) {
            let mut ids = vec![0usize; N];
            let mut n = vec![0usize, 0];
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
                    border |=
                        !(SIDE..N - SIDE).contains(&q) || q.is_multiple_of(SIDE) || q % SIDE + 1 == SIDE;
                    for j in links(q) {
                        if image[j] < level && ids[j] == 0 {
                            todo.push(j);
                            ids[j] = id;
                        }
                    }
                }
                if border {
                    n[1] += todo.len();
                    for &j in &todo {
                        ids[j] = 1;
                    }
                } else {
                    n.push(todo.len());
                }
            }
            (ids, n)
        }

        fn bfs_evidence(a: &[u8], b: &[u8], level: u8) -> Option<Vec<usize>> {
            let (old_ids, old_n) = bfs_map(a, level);
            let (new_ids, new_n) = bfs_map(b, level);
            if old_n[2..].iter().chain(&new_n[2..]).all(|&s| s < PAPER) {
                return None;
            }
            let active = |n_vec: &[usize]| -> (Vec<usize>, usize) {
                let mut count = 1;
                let mut ids = vec![0; n_vec.len()];
                for (k, &s) in n_vec.iter().enumerate().skip(2) {
                    if s >= PAPER / 2 {
                        ids[k] = count;
                        count += 1;
                    }
                }
                (ids, count)
            };
            let (l, n) = active(&old_n);
            let (r, m) = active(&new_n);
            let mut hits = vec![0; n * m];
            for j in 0..N {
                let p = l[old_ids[j]];
                let q = r[new_ids[j]];
                if p > 0 && q > 0 {
                    hits[p * m + q] += 1;
                }
            }
            let mut f = vec![0; n];
            let mut g = vec![0; m];
            for i in 1..n {
                for j in 1..m {
                    let v = hits[i * m + j];
                    if v > hits[i * m + f[i]] {
                        f[i] = j;
                    }
                    if v > hits[g[j] * m + j] {
                        g[j] = i;
                    }
                }
            }
            let mut left_size = vec![0; n];
            let mut right_size = vec![0; m];
            for (i, &j) in l.iter().enumerate() {
                left_size[j] = old_n[i];
            }
            for (i, &j) in r.iter().enumerate() {
                right_size[j] = new_n[i];
            }
            let lost: Vec<_> = l
                .iter()
                .enumerate()
                .map(|(id, &p)| {
                    let q = f[p];
                    p > 0
                        && old_n[id] >= PAPER
                        && (q == 0
                            || g[q] != p
                            || hits[p * m + q] * 3 < old_n[id]
                            || old_n[id] >= 32 && right_size[q] < 32)
                })
                .collect();
            let born: Vec<_> = r
                .iter()
                .enumerate()
                .map(|(id, &q)| {
                    let p = g[q];
                    q > 0
                        && new_n[id] >= PAPER
                        && (p == 0
                            || f[p] != q
                            || hits[p * m + q] * 3 < new_n[id]
                            || new_n[id] >= 32 && left_size[p] < 32)
                })
                .collect();
            if !lost.contains(&true) && !born.contains(&true) {
                return None;
            }
            let sensitive = |i: usize| lost[old_ids[i]] || born[new_ids[i]];
            let mut points = vec![];
            for i in 0..N {
                if (a[i] < level) != (b[i] < level)
                    && (sensitive(i) || links(i).into_iter().any(sensitive))
                {
                    points.push(i);
                }
            }
            Some(points)
        }

        // Solid ink canvas with: border-connected U-pocket, U-shaped enclosed hole,
        // dust (<16 px) hole, and >=32 shrinking pocket with graded alpha values.
        let mut a = vec![240u8; N];
        // Border notch at top edge
        for y in 0..8 {
            for x in 5..14 {
                a[y * SIDE + x] = 20;
            }
        }
        // U-shaped interior hole spanning rows 20..36 (non-convex: two legs meet at row 30..36)
        for y in 20..30 {
            for x in 20..26 {
                a[y * SIDE + x] = 40;
            }
            for x in 32..38 {
                a[y * SIDE + x] = 40;
            }
        }
        for y in 30..36 {
            for x in 20..38 {
                a[y * SIDE + x] = 90;
            }
        }
        // Dust pocket (3x3 = 9 px < 16)
        for y in 50..53 {
            for x in 50..53 {
                a[y * SIDE + x] = 10;
            }
        }
        // >=32 pocket (6x6 = 36 px)
        for y in 70..76 {
            for x in 70..76 {
                a[y * SIDE + x] = 60;
            }
        }

        // Modified image: bridges U legs slightly, fills part of 36px pocket to <32px, merges dust.
        let mut b = a.clone();
        for y in 70..73 {
            for x in 70..76 {
                b[y * SIDE + x] = 180;
            }
        }
        for y in 30..34 {
            for x in 26..32 {
                b[y * SIDE + x] = 120;
            }
        }

        let mut scratch = Scratch::new();
        let mut map = Map::new();
        for level in [77u8, 102, 128, 135] {
            for (label, img) in [("a", &a), ("b", &b)] {
                map.make_into(img, level, &mut scratch.ccl);
                let (bfs_ids, bfs_n) = bfs_map(img, level);
                assert_eq!(map.n, bfs_n, "component size mismatch for {label} @ {level}");
                for i in 0..N {
                    let expected = if bfs_ids[i] >= 2 { bfs_ids[i] as u16 } else { 0 };
                    assert_eq!(map.ids[i], expected, "pixel {i} mismatch for {label} @ {level}");
                }
            }
            assert_eq!(
                evidence(&a, &b, level),
                bfs_evidence(&a, &b, level),
                "evidence mismatch @ {level}"
            );
        }
    }
}
