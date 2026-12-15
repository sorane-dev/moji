//! Invert one interior KAGE stretch pivot per axis for exact and noisy copies.
//! Also refine loose affine fits. No source reference,
//! expected location or learned catalog-specific settings are needed.
use super::{
    ComponentRef, KageEntry, MemoryGlyphStore, Pattern, Point, entry, parse_kage_doc, resolve_glyph,
};

#[path = "noise.rs"]
mod noise;

// Three strokes allow a very flexible fit. Only rescue such short
// templates when they cover all the explicit strokes in the glyph.
pub(super) fn minimum(g: &super::KageGlyph, include_short: bool) -> usize {
    if include_short
        || g.entries
            .iter()
            .filter(|e| matches!(e, KageEntry::Stroke(_)))
            .count()
            == 3
    {
        3
    } else {
        4
    }
}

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
    check(pattern, points, store, x, y, 0.1001)
}

fn pairs(src: &[Point], dst: &[Point], coord: fn(&Point) -> f32) -> Vec<(f64, f64)> {
    src.iter()
        .zip(dst)
        .map(|(a, b)| (coord(a) as f64, coord(b) as f64))
        .collect()
}

pub(super) fn recover_noisy(
    pattern: &Pattern,
    points: &[Point],
    store: &MemoryGlyphStore,
) -> Option<(ComponentRef, f32)> {
    if pattern.points.len() != points.len() {
        return None;
    }
    let x = noise::axis(&pairs(&pattern.points, points, |p| p.x))?;
    let y = noise::axis(&pairs(&pattern.points, points, |p| p.y))?;
    // Output box coordinates are independently rounded to tenths too.
    check(pattern, points, store, x, y, 2.1001)
}

fn check(
    pattern: &Pattern,
    points: &[Point],
    store: &MemoryGlyphStore,
    x: Axis,
    y: Axis,
    tolerance: f32,
) -> Option<(ComponentRef, f32)> {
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
    replay(&c, points.iter().copied(), store, tolerance)
}

pub(super) fn replay(
    c: &ComponentRef,
    mut points: impl Iterator<Item = Point>,
    store: &MemoryGlyphStore,
    tolerance: f32,
) -> Option<(ComponentRef, f32)> {
    let glyph = parse_kage_doc(&entry(c)).ok()?;
    let restored = resolve_glyph(&glyph, store, 16);
    let mut error = 0.;
    let mut count = 0;
    for a in restored.iter().flat_map(|s| &s.stroke.points) {
        let b = points.next()?;
        if (a.x - b.x).abs() > tolerance || (a.y - b.y).abs() > tolerance {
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

// An affine box may be feasible even when the least-squares fit leaves
// an individual point outside the permitted band.
pub(super) fn bounded(src: &[Point], dst: &[Point], tolerance: f64) -> bool {
    !src.is_empty()
        && src.len() == dst.len()
        && noise::scales(&pairs(src, dst, |p| p.x), tolerance).is_some()
        && noise::scales(&pairs(src, dst, |p| p.y), tolerance).is_some()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{Stretch, find, index, scattered::Trie};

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
        let exact = Some(Stretch {
            store: &store,
            min_noisy: None,
        });
        let lib = index(vec!["frame".into()], &store).unwrap();
        let g = parse_kage_doc(FLAT).unwrap();
        assert!(find(&g, &lib, None).is_empty());
        let hits = find(&g, &lib, exact);
        assert_eq!(hits.len(), 1);
        assert!(hits[0].c.stretch.is_some());
        assert!(hits[0].rms < 0.1);
        let raw = FLAT.replacen('$', "$1:0:0:50:31:150:31$", 1);
        let g = parse_kage_doc(&raw).unwrap();
        assert!(find(&g, &lib, exact).is_empty());
        let sparse = Trie::new(&lib).find(&g, exact);
        assert_eq!(sparse.len(), 1);
        assert_eq!(sparse[0].indices, [0, 2, 3, 4]);
        assert_eq!(sparse[0].c, hits[0].c);
    }

    #[test]
    fn keep_exact_affine_and_reject_inconsistent_points() {
        let mut store = MemoryGlyphStore::new();
        store.insert("frame", RAW);
        let exact = Some(Stretch {
            store: &store,
            min_noisy: None,
        });
        let lib = index(vec!["frame".into()], &store).unwrap();
        let g = parse_kage_doc(RAW).unwrap();
        let hits = find(&g, &lib, exact);
        assert_eq!(hits.len(), 1);
        assert!(hits[0].c.stretch.is_none());
        let points = lib.values().next().unwrap()[0].points.clone();
        assert!(replay(&hits[0].c, points.iter().copied(), &store, 0.1001).is_some());
        assert!(replay(&hits[0].c, points.iter().copied().skip(1), &store, 0.1001).is_none());
        assert!(
            replay(
                &hits[0].c,
                points.iter().copied().chain([points[0]]),
                &store,
                0.1001
            )
            .is_none()
        );
        for bad in [
            FLAT.replacen("51.7", "48.0", 1),
            FLAT.replace("153.2", "16.0"),
            FLAT.replace("153.2", "20.1"),
        ] {
            assert!(find(&parse_kage_doc(&bad).unwrap(), &lib, exact).is_empty());
        }
    }

    #[test]
    fn short_templates_must_cover_all_explicit_strokes() {
        let three = RAW.rsplit_once('$').unwrap().0;
        let raw = format!("99:0:0:0:0:200:200:other${three}");
        assert_eq!(minimum(&parse_kage_doc(&raw).unwrap(), false), 3);
        let four = parse_kage_doc(RAW).unwrap();
        assert_eq!(minimum(&four, false), 4);
        assert_eq!(minimum(&four, true), 3);
    }

    #[test]
    fn recheck_noisy_two_axis_fit_after_serialization() {
        let mut store = MemoryGlyphStore::new();
        store.insert("frame", RAW);
        let lib = index(vec!["frame".into()], &store).unwrap();
        let pattern = &lib.values().next().unwrap()[0];
        let source = parse_kage_doc("99:190:68:5:1:185:193:frame:0:-46:44").unwrap();
        let mut strokes = resolve_glyph(&source, &store, 16);
        let mut g = parse_kage_doc(RAW).unwrap();
        let mut i = 0;
        let mut points = vec![];
        for (entry, resolved) in g.entries.iter_mut().zip(&mut strokes) {
            let KageEntry::Stroke(stroke) = entry else {
                unreachable!()
            };
            for point in &mut resolved.stroke.points {
                point.x += if i % 2 == 0 { 2. } else { -2. };
                point.y += if i % 3 == 0 { 1.9 } else { -1.8 };
                points.push(*point);
                i += 1;
            }
            *stroke = resolved.stroke.clone();
        }
        assert!(!bounded(&pattern.points, &points, noise::BAND));
        assert!(recover(pattern, &points, &store).is_none());
        let opts = Some(Stretch {
            store: &store,
            min_noisy: Some(4),
        });
        let hits = find(&g, &lib, opts);
        assert_eq!(hits.len(), 1);
        let c = &hits[0].c;
        assert!(c.stretch.is_some());
        assert!(replay(c, points.iter().copied(), &store, 0.1001).is_none());
        assert!(replay(c, points.iter().copied(), &store, 2.1001).is_some());
        g.entries.insert(
            1,
            parse_kage_doc("1:0:0:50:31:150:31")
                .unwrap()
                .entries
                .remove(0),
        );
        let sparse = Trie::new(&lib).find(&g, opts);
        assert_eq!(sparse.len(), 1);
        assert_eq!(sparse[0].indices, [0, 2, 3, 4]);
        assert_eq!(&sparse[0].c, c);
    }
}
