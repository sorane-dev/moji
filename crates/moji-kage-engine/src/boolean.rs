#[cfg(feature = "boolean-ops")]
use kurbo::{Affine, Point, Vec2};
use kurbo::{BezPath, PathEl, Shape};
#[cfg(feature = "boolean-ops")]
use linesweeper::sweep::Correctness;
#[cfg(feature = "boolean-ops")]
use linesweeper::topology::Topology;

use crate::EngineError;

/// Summary metrics for an outline's topology and cleanliness.
#[derive(Debug, Clone, Copy, Default)]
pub struct OutlineStats {
    pub contour_count: usize,
    pub element_count: usize,
    pub outer_contours: usize,
    pub hole_contours: usize,
    pub non_finite_coords: usize,
}

/// Inspect basic contour and segment counts of a glyph outline.
pub fn inspect_outline(path: &BezPath) -> OutlineStats {
    let mut stats = OutlineStats::default();
    let mut sub = BezPath::new();

    for el in path.elements() {
        stats.element_count += 1;
        match el {
            PathEl::MoveTo(p) => {
                if !p.x.is_finite() || !p.y.is_finite() {
                    stats.non_finite_coords += 1;
                }
                if !sub.elements().is_empty() {
                    classify_sub(&sub, &mut stats);
                    sub = BezPath::new();
                }
                sub.move_to(*p);
            }
            PathEl::LineTo(p) => {
                if !p.x.is_finite() || !p.y.is_finite() {
                    stats.non_finite_coords += 1;
                }
                sub.line_to(*p);
            }
            PathEl::QuadTo(p1, p2) => {
                if !p1.x.is_finite() || !p1.y.is_finite() || !p2.x.is_finite() || !p2.y.is_finite()
                {
                    stats.non_finite_coords += 1;
                }
                sub.quad_to(*p1, *p2);
            }
            PathEl::CurveTo(p1, p2, p3) => {
                if !p1.x.is_finite()
                    || !p1.y.is_finite()
                    || !p2.x.is_finite()
                    || !p2.y.is_finite()
                    || !p3.x.is_finite()
                    || !p3.y.is_finite()
                {
                    stats.non_finite_coords += 1;
                }
                sub.curve_to(*p1, *p2, *p3);
            }
            PathEl::ClosePath => {
                sub.close_path();
                classify_sub(&sub, &mut stats);
                sub = BezPath::new();
            }
        }
    }
    if !sub.elements().is_empty() {
        classify_sub(&sub, &mut stats);
    }
    stats
}

fn classify_sub(sub: &BezPath, stats: &mut OutlineStats) {
    stats.contour_count += 1;
    if sub.area() >= 0.0 {
        stats.outer_contours += 1;
    } else {
        stats.hole_contours += 1;
    }
}

#[cfg(feature = "boolean-ops")]
fn split_closed_subpaths(path: &BezPath) -> Vec<BezPath> {
    const MIN_SEG_LEN: f64 = 1e-4;
    const MIN_AREA: f64 = 1e-3;

    let mut subpaths = Vec::new();
    let mut cur_els: Vec<PathEl> = Vec::new();
    let mut start_pt = Point::ZERO;
    let mut cursor = Point::ZERO;

    let flush = |subpaths: &mut Vec<BezPath>, els: &mut Vec<PathEl>, start: Point| {
        while matches!(els.last(), Some(PathEl::LineTo(p)) if (*p - start).hypot() < MIN_SEG_LEN) {
            els.pop();
        }
        let drawing_ops = els.len().saturating_sub(1);
        if els.is_empty() || drawing_ops < 2 {
            els.clear();
            return;
        }
        let mut sub = BezPath::new();
        for el in els.iter() {
            sub.push(*el);
        }
        els.clear();
        sub.close_path();

        let area = sub.area();
        if !area.is_finite() || area.abs() < MIN_AREA {
            return;
        }
        let bb = sub.bounding_box();
        if !bb.width().is_finite()
            || !bb.height().is_finite()
            || (bb.width() < 1e-6 && bb.height() < 1e-6)
        {
            return;
        }
        subpaths.push(sub);
    };

    for el in path.elements() {
        match *el {
            PathEl::MoveTo(p) => {
                flush(&mut subpaths, &mut cur_els, start_pt);
                cur_els.push(PathEl::MoveTo(p));
                start_pt = p;
                cursor = p;
            }
            PathEl::LineTo(p) => {
                if !cur_els.is_empty() && (p - cursor).hypot() >= MIN_SEG_LEN {
                    cur_els.push(PathEl::LineTo(p));
                    cursor = p;
                }
            }
            PathEl::QuadTo(p1, p2) => {
                if !cur_els.is_empty() {
                    let cpoly = (p1 - cursor).hypot() + (p2 - p1).hypot();
                    if cpoly >= MIN_SEG_LEN {
                        cur_els.push(PathEl::QuadTo(p1, p2));
                        cursor = p2;
                    }
                }
            }
            PathEl::CurveTo(p1, p2, p3) => {
                if !cur_els.is_empty() {
                    let cpoly = (p1 - cursor).hypot() + (p2 - p1).hypot() + (p3 - p2).hypot();
                    if cpoly >= MIN_SEG_LEN {
                        cur_els.push(PathEl::CurveTo(p1, p2, p3));
                        cursor = p3;
                    }
                }
            }
            PathEl::ClosePath => {
                if !cur_els.is_empty() {
                    flush(&mut subpaths, &mut cur_els, start_pt);
                }
            }
        }
    }
    flush(&mut subpaths, &mut cur_els, start_pt);
    subpaths
}

#[cfg(feature = "boolean-ops")]
fn find_root(parent: &mut [usize], mut x: usize) -> usize {
    while parent[x] != x {
        parent[x] = parent[parent[x]];
        x = parent[x];
    }
    x
}

#[cfg(feature = "boolean-ops")]
fn union_roots(parent: &mut [usize], a: usize, b: usize) {
    let ra = find_root(parent, a);
    let rb = find_root(parent, b);
    if ra != rb {
        parent[rb] = ra;
    }
}

#[cfg(feature = "boolean-ops")]
fn split_connected_components(subpaths: Vec<BezPath>) -> Vec<Vec<BezPath>> {
    let n = subpaths.len();
    if n <= 1 {
        return if n == 0 { vec![] } else { vec![subpaths] };
    }

    const PAD: f64 = 1e-3;
    let boxes: Vec<[f64; 4]> = subpaths
        .iter()
        .map(|s| {
            let bb = s.bounding_box();
            [
                bb.min_x() - PAD,
                bb.min_y() - PAD,
                bb.max_x() + PAD,
                bb.max_y() + PAD,
            ]
        })
        .collect();

    let mut parent: Vec<usize> = (0..n).collect();
    for i in 0..n {
        let a = boxes[i];
        for (j, b) in boxes.iter().enumerate().skip(i + 1) {
            if a[0] <= b[2] && a[2] >= b[0] && a[1] <= b[3] && a[3] >= b[1] {
                union_roots(&mut parent, i, j);
            }
        }
    }

    let mut groups: Vec<Vec<BezPath>> = Vec::new();
    let mut root_slot: Vec<Option<usize>> = vec![None; n];
    for (idx, sub) in subpaths.into_iter().enumerate() {
        let root = find_root(&mut parent, idx);
        let slot = match root_slot[root] {
            Some(s) => s,
            None => {
                let s = groups.len();
                root_slot[root] = Some(s);
                groups.push(Vec::new());
                s
            }
        };
        groups[slot].push(sub);
    }
    groups
}

#[cfg(feature = "boolean-ops")]
fn is_simple_convex_polygon(sub: &BezPath) -> bool {
    let mut pts: Vec<Point> = Vec::with_capacity(5);
    let mut seen_close = false;

    for el in sub.elements() {
        if seen_close {
            return false;
        }
        match *el {
            PathEl::MoveTo(p) => {
                if !pts.is_empty() {
                    return false;
                }
                pts.push(p);
            }
            PathEl::LineTo(p) => {
                let Some(&last) = pts.last() else {
                    return false;
                };
                if (p - last).hypot2() > 1e-18 {
                    pts.push(p);
                }
            }
            PathEl::ClosePath => {
                seen_close = true;
            }
            PathEl::QuadTo(..) | PathEl::CurveTo(..) => return false,
        }
    }

    if pts.len() >= 2 && (*pts.last().unwrap() - pts[0]).hypot2() <= 1e-18 {
        pts.pop();
    }
    if !(3..=4).contains(&pts.len()) {
        return false;
    }
    if sub.area().abs() <= 1e-4 {
        return false;
    }

    let m = pts.len();
    let mut all_pos = true;
    let mut all_neg = true;
    for k in 0..m {
        let e1 = pts[(k + 1) % m] - pts[k];
        let e2 = pts[(k + 2) % m] - pts[(k + 1) % m];
        let cross = e1.cross(e2);
        if cross <= 1e-6 {
            all_pos = false;
        }
        if cross >= -1e-6 {
            all_neg = false;
        }
    }
    all_pos || all_neg
}

#[cfg(feature = "boolean-ops")]
fn max_abs_coord(path: &BezPath) -> Option<f64> {
    let bb = path.bounding_box();
    let max_abs = bb
        .min_x()
        .abs()
        .max(bb.min_y().abs())
        .max(bb.max_x().abs())
        .max(bb.max_y().abs());
    max_abs.is_finite().then_some(max_abs)
}

#[cfg(feature = "boolean-ops")]
fn linesweeper_raw(path: &BezPath, eps: f64, correctness: Correctness) -> Result<BezPath, String> {
    const MIN_CONTOUR_AREA: f64 = 1e-3;

    let topology =
        Topology::<i32>::from_paths_with_correctness(std::iter::once((path, ())), eps, correctness)
            .map_err(|e| format!("{e:?}"))?;
    let contours = topology.contours(|&w| w != 0);

    let mut out = BezPath::new();
    for contour in contours.contours() {
        // linesweeper 0.5.0 orients every contour path directly from face winding
        // (outer/island CW = positive area in y-down, hole CCW = negative area), which
        // stays correct even when a zero-area tangent pinch confuses parent/outer links.
        let area = contour.path.area();
        if !area.is_finite() || area.abs() < MIN_CONTOUR_AREA {
            continue;
        }
        for el in contour.path.elements() {
            out.push(*el);
        }
    }
    Ok(out)
}

#[cfg(feature = "boolean-ops")]
enum SweepError {
    #[cfg(not(target_arch = "wasm32"))]
    TimedOut,
    Failed(String),
}

#[cfg(feature = "boolean-ops")]
impl From<SweepError> for EngineError {
    fn from(err: SweepError) -> Self {
        match err {
            #[cfg(not(target_arch = "wasm32"))]
            SweepError::TimedOut => {
                EngineError::BooleanOp("linesweeper component timed out".into())
            }
            SweepError::Failed(msg) => EngineError::BooleanOp(msg),
        }
    }
}

#[cfg(all(feature = "boolean-ops", not(target_arch = "wasm32")))]
mod worker {
    use std::cell::RefCell;
    use std::sync::atomic::{AtomicUsize, Ordering};
    use std::sync::mpsc::{self, Receiver, RecvTimeoutError, Sender};
    use std::thread;
    use std::time::Duration;

    use kurbo::BezPath;
    use linesweeper::sweep::Correctness;

    use super::{SweepError, linesweeper_raw};

    const COMPONENT_TIMEOUT: Duration = Duration::from_millis(500);
    const MAX_ABANDONED_WORKERS: usize = 4;

    static ABANDONED_WORKERS: AtomicUsize = AtomicUsize::new(0);

    struct SweepWorker {
        tx: Sender<(BezPath, f64, Correctness)>,
        rx: Receiver<Result<BezPath, String>>,
    }

    thread_local! {
        static SWEEP_WORKER: RefCell<Option<SweepWorker>> = const { RefCell::new(None) };
    }

    fn spawn_worker() -> Result<SweepWorker, SweepError> {
        if ABANDONED_WORKERS.load(Ordering::Relaxed) >= MAX_ABANDONED_WORKERS {
            return Err(SweepError::Failed(
                "abandoned linesweeper worker cap reached".into(),
            ));
        }
        let (req_tx, req_rx) = mpsc::channel::<(BezPath, f64, Correctness)>();
        let (resp_tx, resp_rx) = mpsc::channel::<Result<BezPath, String>>();
        thread::Builder::new()
            .name("linesweeper-worker".into())
            .spawn(move || {
                while let Ok((path, eps, correctness)) = req_rx.recv() {
                    let res = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                        linesweeper_raw(&path, eps, correctness)
                    }))
                    .unwrap_or_else(|_| Err("linesweeper panicked".to_string()));
                    if resp_tx.send(res).is_err() {
                        break;
                    }
                }
            })
            .map_err(|e| SweepError::Failed(format!("failed to spawn sweep worker: {e}")))?;
        Ok(SweepWorker {
            tx: req_tx,
            rx: resp_rx,
        })
    }

    pub(super) fn run_raw_with_timeout(
        path: &BezPath,
        eps: f64,
        correctness: Correctness,
    ) -> Result<BezPath, SweepError> {
        SWEEP_WORKER.with(|cell| {
            let mut slot = cell.borrow_mut();
            if slot.is_none() {
                *slot = Some(spawn_worker()?);
            }
            if let Some(worker) = slot.as_ref()
                && worker.tx.send((path.clone(), eps, correctness)).is_err()
            {
                *slot = Some(spawn_worker()?);
                let worker = slot.as_ref().unwrap();
                worker
                    .tx
                    .send((path.clone(), eps, correctness))
                    .map_err(|_| SweepError::Failed("failed to send to sweep worker".into()))?;
            }
            let recv_res = slot.as_ref().unwrap().rx.recv_timeout(COMPONENT_TIMEOUT);
            match recv_res {
                Ok(res) => res.map_err(SweepError::Failed),
                Err(RecvTimeoutError::Timeout) => {
                    *slot = None;
                    ABANDONED_WORKERS.fetch_add(1, Ordering::Relaxed);
                    Err(SweepError::TimedOut)
                }
                Err(RecvTimeoutError::Disconnected) => {
                    *slot = None;
                    Err(SweepError::Failed("linesweeper worker disconnected".into()))
                }
            }
        })
    }
}

#[cfg(all(feature = "boolean-ops", target_arch = "wasm32"))]
mod worker {
    use kurbo::BezPath;
    use linesweeper::sweep::Correctness;

    use super::{SweepError, linesweeper_raw};

    pub(super) fn run_raw_with_timeout(
        path: &BezPath,
        eps: f64,
        correctness: Correctness,
    ) -> Result<BezPath, SweepError> {
        let res = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            linesweeper_raw(path, eps, correctness)
        }))
        .unwrap_or_else(|_| Err("linesweeper panicked".to_string()));
        res.map_err(SweepError::Failed)
    }
}

#[cfg(feature = "boolean-ops")]
fn run_linesweeper_component(comp: &BezPath) -> Result<BezPath, EngineError> {
    const RETRY_ANGLE_RAD: f64 = 0.01731;

    let max_abs = max_abs_coord(comp)
        .ok_or_else(|| EngineError::BooleanOp("non-finite coordinates in input".into()))?;
    let eps = (max_abs * 1e-6).max(1e-4);

    if let Ok(out) = worker::run_raw_with_timeout(comp, eps, Correctness::GoodEnough) {
        return Ok(out);
    }

    let bb = comp.bounding_box();
    let center = Vec2::new(
        0.5 * (bb.min_x() + bb.max_x()),
        0.5 * (bb.min_y() + bb.max_y()),
    );
    let rot =
        Affine::translate(center) * Affine::rotate(RETRY_ANGLE_RAD) * Affine::translate(-center);
    let inv =
        Affine::translate(center) * Affine::rotate(-RETRY_ANGLE_RAD) * Affine::translate(-center);

    let mut rotated = comp.clone();
    rotated.apply_affine(rot);

    let max_abs_rot = max_abs_coord(&rotated).ok_or_else(|| {
        EngineError::BooleanOp("non-finite coordinates after retry rotation".into())
    })?;
    let eps_retry = (max_abs_rot * 2e-6).max(2e-4);

    let mut out = worker::run_raw_with_timeout(&rotated, eps_retry, Correctness::ReallyCorrect)
        .map_err(EngineError::from)?;
    out.apply_affine(inv);
    Ok(out)
}

/// Remove self-overlaps across closed subpaths using `linesweeper`'s non-zero union.
///
/// Outer contours are emitted with positive area and inner hole contours with negative area.
pub fn remove_overlaps(path: &BezPath) -> Result<BezPath, EngineError> {
    #[cfg(not(feature = "boolean-ops"))]
    {
        let _ = path;
        Err(EngineError::BooleanOp(
            "boolean-ops feature is disabled".into(),
        ))
    }

    #[cfg(feature = "boolean-ops")]
    {
        if path.elements().is_empty() {
            return Ok(BezPath::new());
        }
        if inspect_outline(path).non_finite_coords > 0 || max_abs_coord(path).is_none() {
            return Err(EngineError::BooleanOp(
                "non-finite coordinates in input".into(),
            ));
        }

        let subpaths = split_closed_subpaths(path);
        if subpaths.is_empty() {
            return Ok(BezPath::new());
        }

        let components = split_connected_components(subpaths);
        let mut out = BezPath::new();

        for comp in components {
            if comp.len() == 1 && is_simple_convex_polygon(&comp[0]) {
                let mut p = comp.into_iter().next().unwrap();
                if p.area() < 0.0 {
                    p = p.reverse_subpaths();
                }
                for el in p.elements() {
                    out.push(*el);
                }
            } else {
                let mut comp_path = BezPath::new();
                for sub in &comp {
                    for el in sub.elements() {
                        comp_path.push(*el);
                    }
                }
                let cleaned = run_linesweeper_component(&comp_path)?;
                for el in cleaned.elements() {
                    out.push(*el);
                }
            }
        }

        Ok(out)
    }
}

/// Safely remove self-overlaps with panic catching and bounding-box / coordinate sanity checks.
///
/// Returns `(cleaned_path, true)` when overlap removal succeeds cleanly, or `(original_path, false)`
/// on fallback so batch font builds never panic or silently corrupt a glyph.
pub fn remove_overlaps_checked(path: &BezPath) -> (BezPath, bool) {
    if path.elements().is_empty() {
        return (path.clone(), cfg!(feature = "boolean-ops"));
    }

    #[cfg(not(feature = "boolean-ops"))]
    {
        (path.clone(), false)
    }

    #[cfg(feature = "boolean-ops")]
    {
        if inspect_outline(path).non_finite_coords > 0 {
            return (path.clone(), false);
        }
        let raw_bb = path.bounding_box();
        let raw_w = raw_bb.width();
        let raw_h = raw_bb.height();
        if !raw_w.is_finite() || !raw_h.is_finite() {
            return (path.clone(), false);
        }

        let res = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| remove_overlaps(path)));
        let Ok(Ok(cleaned)) = res else {
            return (path.clone(), false);
        };
        if cleaned.elements().is_empty() || inspect_outline(&cleaned).non_finite_coords > 0 {
            return (path.clone(), false);
        }
        let clean_bb = cleaned.bounding_box();
        let clean_w = clean_bb.width();
        let clean_h = clean_bb.height();
        if !clean_w.is_finite()
            || !clean_h.is_finite()
            || clean_w < raw_w * 0.85 - 2.0
            || clean_w > raw_w * 1.15 + 2.0
            || clean_h < raw_h * 0.85 - 2.0
            || clean_h > raw_h * 1.15 + 2.0
        {
            return (path.clone(), false);
        }
        (cleaned, true)
    }
}

#[cfg(all(test, feature = "boolean-ops"))]
mod tests {
    use super::*;

    fn rect_path(x0: f64, y0: f64, x1: f64, y1: f64, ccw: bool) -> BezPath {
        let mut p = BezPath::new();
        p.move_to(Point::new(x0, y0));
        if ccw {
            p.line_to(Point::new(x0, y1));
            p.line_to(Point::new(x1, y1));
            p.line_to(Point::new(x1, y0));
        } else {
            p.line_to(Point::new(x1, y0));
            p.line_to(Point::new(x1, y1));
            p.line_to(Point::new(x0, y1));
        }
        p.close_path();
        p
    }

    #[test]
    fn three_level_nested_contours_preserve_island_orientation() {
        let mut input = BezPath::new();
        // Outer square (positive area), inner hole (negative), inner solid island (positive)
        input.extend(rect_path(10.0, 10.0, 190.0, 190.0, false).elements().iter().copied());
        input.extend(rect_path(40.0, 40.0, 160.0, 160.0, true).elements().iter().copied());
        input.extend(rect_path(75.0, 75.0, 125.0, 125.0, false).elements().iter().copied());

        let cleaned = remove_overlaps(&input).expect("nested remove_overlaps succeeds");
        let stats = inspect_outline(&cleaned);
        assert_eq!(stats.contour_count, 3, "stats: {stats:?}");
        assert_eq!(stats.outer_contours, 2, "stats: {stats:?}");
        assert_eq!(stats.hole_contours, 1, "stats: {stats:?}");
        // Signed area must be 180^2 - 120^2 + 50^2 = 32400 - 14400 + 2500 = 20500
        assert!((cleaned.area() - 20500.0).abs() < 1.0, "area={}", cleaned.area());
    }

    #[test]
    fn u2793_mincho_cutout_preserves_zero_counter_and_island() {
        use moji_kage_format::{MemoryGlyphStore, expand_glyph};

        let mut store = MemoryGlyphStore::new();
        store.insert(
            "u1d7e3",
            "2:32:8:16:48:30:48:50:39$1:32:13:50:172:50:27",
        );
        store.insert(
            "u1d7e2",
            "6:32:0:15:100:16:57:32:35:50:35$6:32:0:15:100:16:143:32:165:50:165$6:32:0:85:100:84:143:68:165:50:165$6:32:0:85:100:84:57:68:35:50:35",
        );
        store.insert(
            "u2793",
            "99:0:0:41:36:175:164:u1d7e3$99:0:0:91:36:225:164:u1d7e2$0:94:1:12:12:188:188",
        );
        let expanded = expand_glyph(&store, "u2793", 10);

        let options = crate::mincho::RenderOptions {
            params: crate::MinchoParams::default(),
            remove_overlaps: true,
            max_depth: 10,
        };
        let path = crate::mincho::render_strokes(&expanded.strokes, &options)
            .expect("u2793 renders with remove_overlaps");

        let mut areas = Vec::new();
        let mut sub = BezPath::new();
        for el in path.elements() {
            match *el {
                PathEl::MoveTo(p) => {
                    if !sub.elements().is_empty() {
                        areas.push(sub.area());
                        sub = BezPath::new();
                    }
                    sub.move_to(p);
                }
                PathEl::ClosePath => {
                    sub.close_path();
                    areas.push(sub.area());
                    sub = BezPath::new();
                }
                other => sub.push(other),
            }
        }
        if !sub.elements().is_empty() {
            areas.push(sub.area());
        }

        assert!(
            areas.iter().all(|a| a.is_finite() && a.abs() >= 1e-3),
            "degenerate zero-area contours remain: {areas:?}"
        );
        let outer = areas.iter().filter(|&&a| a > 0.0).count();
        let holes = areas.iter().filter(|&&a| a < 0.0).count();
        assert!(areas.len() >= 4, "expected >=4 contours, got {areas:?}");
        assert!(outer >= 2, "expected outer disc + '0' island, got {areas:?}");
        assert!(holes >= 2, "expected '1' hole + '0' outer hole, got {areas:?}");
        assert!(
            areas.iter().any(|&a| a > 20000.0),
            "missing outer disc in {areas:?}"
        );
        assert!(
            areas.iter().any(|&a| a < -3000.0),
            "missing '0' outer hole in {areas:?}"
        );
        assert!(
            areas.iter().any(|&a| a > 1000.0 && a < 5000.0),
            "missing '0' inner counter island in {areas:?}"
        );
    }
}

