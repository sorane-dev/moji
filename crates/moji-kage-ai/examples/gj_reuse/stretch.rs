//! Invert one interior KAGE stretch pivot per axis for nearly exact copies.
//! Also refine loose affine fits. No source reference,
//! expected location or learned catalog-specific settings are needed.
use super::{
    ComponentRef, KageEntry, MemoryGlyphStore, Pattern, Point, entry, parse_kage_doc, resolve_glyph,
};

struct Axis {
    start: f32,
    end: f32,
    source: i32,
    dest: i32,
}

// At the two extremes KAGE fixes the child coordinates. In between, moving
// the pivot by d adds d times a triangular basis function to every coordinate.
fn axis(src: &[Point], dst: &[Point], coord: fn(&Point) -> f32) -> Option<Axis> {
    let mut lo = f32::INFINITY;
    let mut hi = f32::NEG_INFINITY;
    let (mut left, mut right) = (0., 0.);
    for (a, b) in src.iter().zip(dst) {
        let (u, v) = (coord(a), coord(b));
        if u < lo {
            lo = u;
            left = v;
        }
        if u > hi {
            hi = u;
            right = v;
        }
    }
    if hi - lo < 8. {
        return None;
    }
    let scale = (right - left) / (hi - lo);
    let start = left - lo * scale;
    let end = start + 200. * scale;
    if !(0.12..=2.).contains(&scale) || start < -220. || end > 420. {
        return None;
    }
    let mut best = Axis {
        start,
        end,
        source: 100,
        dest: 100,
    };
    let mut residuals = Vec::with_capacity(src.len());
    let mut worst = 0_f32;
    for (a, b) in src.iter().zip(dst) {
        let (u, v) = (coord(a), coord(b));
        let err = v - (start + scale * u);
        if (u == lo || u == hi) && err.abs() > 0.1 {
            return None;
        }
        worst = worst.max(err.abs());
        residuals.push((u, err));
    }
    if worst <= 0.1 {
        return Some(best);
    }
    let mut loss = f32::INFINITY;
    for pivot in 1..200 {
        let p = pivot as f32;
        if p <= lo + 1. || p >= hi - 1. {
            continue;
        }
        let weight = |u: f32| scale * ((u - lo) / (p - lo)).min((hi - u) / (hi - p));
        let (mut xy, mut xx) = (0., 0.);
        for &(u, err) in &residuals {
            let w = weight(u);
            xy += w * err;
            xx += w * w;
        }
        if xx == 0. {
            continue;
        }
        let d = (xy / xx).round();
        let q = p + d;
        if d == 0. || q <= lo || q >= hi || !(1.0..200.).contains(&q) {
            continue;
        }
        let error: f32 = residuals
            .iter()
            .map(|&(u, err)| (err - d * weight(u)).powi(2))
            .sum();
        if error < loss {
            loss = error;
            best.source = pivot;
            best.dest = q as i32;
        }
    }
    (loss <= src.len() as f32 * 0.01).then_some(best)
}

pub(super) fn recover(
    pattern: &Pattern,
    points: &[Point],
    store: &MemoryGlyphStore,
) -> Option<(ComponentRef, f32)> {
    if pattern.points.len() != points.len() {
        return None;
    }
    let x = axis(&pattern.points, points, |p| p.x)?;
    let y = axis(&pattern.points, points, |p| p.y)?;
    if x.source == x.dest && y.source == y.dest {
        return None;
    }
    let c = ComponentRef {
        a1: x.dest + 100,
        a2: y.dest - 100,
        x1: x.start,
        y1: y.start,
        x2: x.end,
        y2: y.end,
        name: pattern.name.clone(),
        stretch: Some([0., (x.source - 100) as f32, (y.source - 100) as f32]),
    };
    // Check the actual saved, one-decimal KAGE entry with the normal resolver.
    // Allow at most a tenth per coordinate for rounding both input and box.
    replay(&c, points.iter().copied(), store)
}

pub(super) fn replay(
    c: &ComponentRef,
    mut points: impl Iterator<Item = Point>,
    store: &MemoryGlyphStore,
) -> Option<(ComponentRef, f32)> {
    let glyph = parse_kage_doc(&entry(c)).ok()?;
    let restored = resolve_glyph(&glyph, store, 16);
    let mut error = 0.;
    let mut count = 0;
    for a in restored.iter().flat_map(|s| &s.stroke.points) {
        let b = points.next()?;
        if (a.x - b.x).abs() > 0.1001 || (a.y - b.y).abs() > 0.1001 {
            return None;
        }
        error += a.dist(b).powi(2);
        count += 1;
    }
    let KageEntry::Component(saved) = glyph.entries.into_iter().next()? else {
        return None;
    };
    (count > 0 && points.next().is_none()).then(|| (saved, (error / count as f32).sqrt()))
}

// Is *some* affine box consistent with bounded coordinate noise? The
// least-squares box need not minimize the largest individual residual.
// Each lower bound on translation must be <= every upper bound, which
// gives an interval for scale. Also constrain the ends of the 200-unit box.
pub(super) fn bounded(src: &[Point], dst: &[Point], tolerance: f64) -> bool {
    let axis = |coord: fn(&Point) -> f32| {
        let (mut low, mut high) = (0.12_f64, 2.0_f64);
        let mut constrain = |dx: f64, dy: f64| {
            if dx > 0. {
                low = low.max(dy / dx);
            } else if dx < 0. {
                high = high.min(dy / dx);
            } else if dy > 0. {
                return false;
            }
            low <= high
        };
        for (a, b) in src.iter().zip(dst) {
            let (u, v) = (coord(a) as f64, coord(b) as f64);
            if !constrain(u - 200., v - tolerance - 420.) || !constrain(-u, -220. - v - tolerance) {
                return false;
            }
            for (c, d) in src.iter().zip(dst) {
                if !constrain(u - coord(c) as f64, v - coord(d) as f64 - 2. * tolerance) {
                    return false;
                }
            }
        }
        true
    };
    !src.is_empty() && src.len() == dst.len() && axis(|p| p.x) && axis(|p| p.y)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{find, index, scattered::Trie};

    #[test]
    fn coordinate_bands_need_one_box_for_all_points() {
        let src = [
            Point::new(0., 0.),
            Point::new(100., 100.),
            Point::new(100., 200.),
        ];
        let mut dst = [
            Point::new(3., 4.),
            Point::new(101., 102.),
            Point::new(105., 206.),
        ];
        assert!(bounded(&src, &dst, 2.));
        dst[2].x += 0.1;
        assert!(!bounded(&src, &dst, 2.));
        assert!(!bounded(&src, &dst[..2], 2.));
        assert!(!bounded(&src, &[Point::new(0., 0.); 3], 2.));
        assert!(!bounded(
            &src,
            &src.map(|p| Point::new(p.x + 240., p.y)),
            2.
        ));
        assert!(!bounded(&src, &src.map(|p| Point::new(p.x, -p.y)), 2.));
    }

    // GJ007303 with the component name and surrounding strokes removed.
    const RAW: &str = "7:0:7:54:100:54:135:54:176:14:188$1:0:0:146:100:146:186$1:2:2:54:116:146:116$1:2:2:54:144:146:144";
    const FLAT: &str = "7:0:7:51.7:121.9:51.7:150.5:51.7:180.1:20.1:188.7$1:0:0:153.2:121.9:153.2:187.3$1:2:2:51.7:136.8:153.2:136.8$1:2:2:51.7:157:153.2:157";

    #[test]
    fn recover_two_pivots_in_contiguous_and_interleaved_inputs() {
        let mut store = MemoryGlyphStore::new();
        store.insert("frame", RAW);
        let lib = index(vec!["frame".into()], &store).unwrap();
        let g = parse_kage_doc(FLAT).unwrap();
        assert!(find(&g, &lib, None).is_empty());
        let hits = find(&g, &lib, Some(&store));
        assert_eq!(hits.len(), 1);
        assert!(hits[0].c.stretch.is_some());
        assert!(hits[0].rms < 0.1);
        let raw = FLAT.replacen('$', "$1:0:0:50:31:150:31$", 1);
        let g = parse_kage_doc(&raw).unwrap();
        assert!(find(&g, &lib, Some(&store)).is_empty());
        let sparse = Trie::new(&lib).find(&g, Some(&store));
        assert_eq!(sparse.len(), 1);
        assert_eq!(sparse[0].indices, [0, 2, 3, 4]);
        assert_eq!(sparse[0].c, hits[0].c);
    }

    #[test]
    fn keep_exact_affine_and_reject_inconsistent_points() {
        let mut store = MemoryGlyphStore::new();
        store.insert("frame", RAW);
        let lib = index(vec!["frame".into()], &store).unwrap();
        let g = parse_kage_doc(RAW).unwrap();
        let hits = find(&g, &lib, Some(&store));
        assert_eq!(hits.len(), 1);
        assert!(hits[0].c.stretch.is_none());
        let points = lib.values().next().unwrap()[0].points.clone();
        assert!(replay(&hits[0].c, points.iter().copied(), &store).is_some());
        assert!(replay(&hits[0].c, points.iter().copied().skip(1), &store).is_none());
        assert!(
            replay(
                &hits[0].c,
                points.iter().copied().chain([points[0]]),
                &store
            )
            .is_none()
        );
        for bad in [
            FLAT.replacen("51.7", "48.0", 1),
            FLAT.replace("153.2", "16.0"),
            FLAT.replace("153.2", "20.1"),
        ] {
            assert!(find(&parse_kage_doc(&bad).unwrap(), &lib, Some(&store)).is_empty());
        }
    }
}
