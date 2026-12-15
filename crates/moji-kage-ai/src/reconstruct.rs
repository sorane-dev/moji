//! Bounded local edits for the final shortlist. Estimate edits using independent
//! masks, then render the complete rounded definition before accepting a change.
use crate::{QualityReport, ReviewRanker, evaluate_kage};
use moji_glyph_io::TargetGlyph;
use moji_kage_engine::{FontStyle, StyleParams, raster::StrokeRasterCache};
use moji_kage_format::{
    GlyphStore,
    doc::{ComponentRef, KageEntry, KageGlyph, KageStroke, Point, StrokeKind, parse_kage_doc},
};
use std::collections::HashMap;

struct Edit {
    remove: Vec<usize>,
    add: Vec<KageEntry>,
    kind: &'static str,
    gain: i32,
}

fn line(a: Point, b: Point) -> KageEntry {
    KageEntry::Stroke(KageStroke::new(StrokeKind::Straight, 2, 2, vec![a, b]))
}

// Follow complete reference runs, not just the missing interval: the ends of
// a divider must meet the enclosing strokes. Require a narrow central ridge.
fn ridges(target: &[f32], present: &[u8]) -> Vec<KageEntry> {
    let mut hits = Vec::new();
    for vertical in [true, false] {
        let idx = |a: usize, b: usize| if vertical { a * 128 + b } else { b * 128 + a };
        for b in 2..126 {
            let mut start = 0;
            let mut missing = 0;
            let mut center = 0;
            for a in 0..=128 {
                if a < 128 && target[idx(a, b)] >= 0.4 {
                    if present[idx(a, b)] == 0
                        && present[idx(a, b - 1)] == 0
                        && present[idx(a, b + 1)] == 0
                    {
                        missing += 1;
                    }
                    let mut lo = b;
                    let mut hi = b;
                    while lo > 0 && b - lo < 7 && target[idx(a, lo - 1)] >= 0.4 {
                        lo -= 1;
                    }
                    while hi < 127 && hi - b < 7 && target[idx(a, hi + 1)] >= 0.4 {
                        hi += 1;
                    }
                    if (1..=10).contains(&(hi - lo)) && (hi + lo) / 2 == b {
                        center += 1;
                    }
                } else {
                    let len = a - start;
                    if len >= 8 && missing >= 3 && center >= 3 && center * 5 >= len {
                        let p = |t: f32| {
                            let fixed = (b as f32 + 0.5) * 200. / 128.;
                            let along = t * 200. / 128.;
                            if vertical {
                                Point::new(fixed, along)
                            } else {
                                Point::new(along, fixed)
                            }
                        };
                        hits.push((
                            missing * 2 + center,
                            line(p(start as f32 + 1.), p(a as f32 - 1.)),
                        ));
                    }
                    start = a + 1;
                    missing = 0;
                    center = 0;
                }
            }
        }
    }
    hits.sort_by_key(|h| std::cmp::Reverse(h.0));
    hits.into_iter().take(16).map(|(_, e)| e).collect()
}

// Probe simple oblique runs through the residual after removing a curve.
// Rank by newly explained centre-line pixels, then verify the full ink mask.
fn diagonals(target: &[f32], present: &[u8]) -> Vec<KageEntry> {
    let mut hits = Vec::new();
    for slope in [-4, -2, -1, 1, 2, 4] {
        for b in -128..256 {
            let mut start = 0;
            let mut missing = 0;
            let point = |x: i32| (x, b + (x * slope) / 4);
            for t in 0..=128 {
                let (x, y) = point(t);
                if x < 128 && (0..128).contains(&y) && target[(y * 128 + x) as usize] >= 0.4 {
                    missing += i32::from(present[(y * 128 + x) as usize] == 0);
                } else {
                    if missing >= 8 && t - start >= 14 {
                        let p = |i| {
                            let (x, y) = point(i);
                            Point::new(
                                (x as f32 + 0.5) * 200. / 128.,
                                (y as f32 + 0.5) * 200. / 128.,
                            )
                        };
                        hits.push((missing, line(p(start + 1), p(t - 2))));
                    }
                    start = t + 1;
                    missing = 0;
                }
            }
        }
    }
    hits.sort_by_key(|h| std::cmp::Reverse(h.0));
    hits.into_iter().take(12).map(|(_, e)| e).collect()
}

fn same_line(a: &KageEntry, b: &KageEntry) -> bool {
    let (KageEntry::Stroke(a), KageEntry::Stroke(b)) = (a, b) else {
        return false;
    };
    if a.kind != StrokeKind::Straight || b.kind != StrokeKind::Straight {
        return false;
    }
    (a.points[0].dist(b.points[0]) < 8. && a.points[1].dist(b.points[1]) < 8.)
        || (a.points[0].dist(b.points[1]) < 8. && a.points[1].dist(b.points[0]) < 8.)
}

fn pixels(mask: &[f32]) -> Vec<usize> {
    mask.iter()
        .enumerate()
        .filter_map(|(i, v)| (*v >= 0.4).then_some(i))
        .collect()
}

fn tight_ink_bbox_kage(
    mask: &[f32],
    rx0: f32,
    ry0: f32,
    rx1: f32,
    ry1: f32,
) -> Option<(f32, f32, f32, f32)> {
    let px0 = ((rx0 * 0.64).floor() as isize).clamp(0, 127) as usize;
    let py0 = ((ry0 * 0.64).floor() as isize).clamp(0, 127) as usize;
    let px1 = ((rx1 * 0.64).ceil() as isize).clamp(0, 127) as usize;
    let py1 = ((ry1 * 0.64).ceil() as isize).clamp(0, 127) as usize;
    if px0 > px1 || py0 > py1 {
        return None;
    }
    let mut min_x = usize::MAX;
    let mut min_y = usize::MAX;
    let mut max_x = 0usize;
    let mut max_y = 0usize;
    let mut found = false;
    for y in py0..=py1 {
        for x in px0..=px1 {
            if mask[y * 128 + x] >= 0.4 {
                found = true;
                min_x = min_x.min(x);
                min_y = min_y.min(y);
                max_x = max_x.max(x);
                max_y = max_y.max(y);
            }
        }
    }
    if !found {
        return None;
    }
    Some((
        min_x as f32 * 200.0 / 128.0,
        min_y as f32 * 200.0 / 128.0,
        (max_x + 1) as f32 * 200.0 / 128.0,
        (max_y + 1) as f32 * 200.0 / 128.0,
    ))
}

fn fit_component_box_to_region(
    comp: &ComponentRef,
    unit_norm: (f32, f32, f32, f32),
    target: &[f32],
) -> Option<ComponentRef> {
    let pad = 14.0f32;
    let rx0 = (comp.x1.min(comp.x2) - pad).clamp(0.0, 200.0);
    let ry0 = (comp.y1.min(comp.y2) - pad).clamp(0.0, 200.0);
    let rx1 = (comp.x1.max(comp.x2) + pad).clamp(0.0, 200.0);
    let ry1 = (comp.y1.max(comp.y2) + pad).clamp(0.0, 200.0);
    let (tx0, ty0, tx1, ty1) = tight_ink_bbox_kage(target, rx0, ry0, rx1, ry1)?;
    if tx1 - tx0 < 6.0 || ty1 - ty0 < 6.0 {
        return None;
    }
    let x_pad = 4.5f32.min((tx1 - tx0) * 0.15);
    let y_pad = 2.0f32.min((ty1 - ty0) * 0.10);
    let cx0 = tx0 + x_pad;
    let cx1 = tx1 - x_pad;
    let cy0 = ty0 + y_pad;
    let cy1 = ty1 - y_pad;
    let (nx0, ny0, nx1, ny1) = unit_norm;
    let span_x = (nx1 - nx0).max(0.15);
    let span_y = (ny1 - ny0).max(0.15);
    let new_w = (cx1 - cx0) / span_x;
    let new_h = (cy1 - cy0) / span_y;
    let x1 = (cx0 - nx0 * new_w).clamp(0.0, 192.0);
    let y1 = (cy0 - ny0 * new_h).clamp(0.0, 192.0);
    let x2 = (x1 + new_w).clamp(x1 + 8.0, 200.0);
    let y2 = (y1 + new_h).clamp(y1 + 8.0, 200.0);
    let diff = (x1 - comp.x1)
        .abs()
        .max((y1 - comp.y1).abs())
        .max((x2 - comp.x2).abs())
        .max((y2 - comp.y2).abs());
    if diff < 3.0 {
        return None;
    }
    let mut fitted = comp.clone();
    fitted.x1 = x1;
    fitted.y1 = y1;
    fitted.x2 = x2;
    fitted.y2 = y2;
    Some(fitted)
}

fn edits(
    g: &KageGlyph,
    target: &[f32],
    store: &dyn GlyphStore,
    style: FontStyle,
    parts: &[KageEntry],
    allow_topo_edits: bool,
) -> Vec<Edit> {
    let cache = StrokeRasterCache::build(g, store, StyleParams::for_style(style), 128);
    let masks: Vec<_> = (0..g.entries.len())
        .map(|i| pixels(cache.entry_mask(i).unwrap()))
        .collect();
    let mut count = vec![0u8; 128 * 128];
    for &i in masks.iter().flatten() {
        count[i] += 1;
    }
    let axes = ridges(target, &count);
    let render = |e: &KageEntry| pixels(&cache.rasterize_single_entry(e, store));
    let axis_masks: Vec<_> = axes.iter().map(render).collect();
    let mut out = Vec::new();
    let mut delta = vec![0i16; 128 * 128];
    let mut touched = Vec::new();
    let mut submit = |remove: Vec<usize>, add: Vec<KageEntry>, ink: &[&[usize]], kind| {
        for &j in &remove {
            for &i in &masks[j] {
                delta[i] -= 1;
                touched.push(i);
            }
        }
        for &m in ink {
            for &i in m {
                delta[i] += 1;
                touched.push(i);
            }
        }
        let mut gain = 0;
        for i in touched.drain(..) {
            let old = count[i] > 0;
            let new = i16::from(count[i]) + delta[i] > 0;
            if old != new {
                gain += if new == (target[i] >= 0.4) { 1 } else { -1 };
            }
            delta[i] = 0;
        }
        if (gain > 0 || (allow_topo_edits && gain >= -12 && kind != "add"))
            && (kind != "add" || gain >= 16)
        {
            out.push(Edit {
                remove,
                add,
                kind,
                gain,
            });
        }
    };
    // An observed placement may replace several traced strokes at once.
    // Compare the actual ink footprint, not the usually oversized 99 box.
    let mut footprint = vec![false; 128 * 128];
    let mut dilated = vec![false; 128 * 128];
    let mut unit_boxes: HashMap<&str, Option<(f32, f32, f32, f32)>> = HashMap::new();
    let mut try_reuse_part = |part: &KageEntry| -> bool {
        if g.entries.contains(part) {
            return false;
        }
        let ink = render(part);
        let hits = ink.iter().filter(|&&i| target[i] >= 0.4).count();
        let overlaps = ink.len() >= 48 && hits * 4 >= ink.len();
        if ink.len() < 64 || hits * 4 < ink.len() * 3 {
            return overlaps;
        }
        for &i in &ink {
            footprint[i] = true;
            let px = i % 128;
            let py = i / 128;
            for ny in py.saturating_sub(2)..=(py + 2).min(127) {
                let row = ny * 128;
                for nx in px.saturating_sub(2)..=(px + 2).min(127) {
                    dilated[row + nx] = true;
                }
            }
        }
        let remove: Vec<_> = masks
            .iter()
            .enumerate()
            .filter_map(|(j, m)| {
                if m.is_empty() {
                    return None;
                }
                let exact_hits = m.iter().filter(|&&i| footprint[i]).count();
                let dil_hits = m.iter().filter(|&&i| dilated[i]).count();
                (exact_hits * 2 >= m.len() || dil_hits * 3 >= m.len() * 2).then_some(j)
            })
            .collect();
        for &i in &ink {
            footprint[i] = false;
            let px = i % 128;
            let py = i / 128;
            for ny in py.saturating_sub(2)..=(py + 2).min(127) {
                let row = ny * 128;
                for nx in px.saturating_sub(2)..=(px + 2).min(127) {
                    dilated[row + nx] = false;
                }
            }
        }
        if !remove.is_empty() && remove.len() < g.entries.len() {
            submit(remove, vec![part.clone()], &[&ink], "reuse");
        }
        overlaps
    };
    for part in parts.iter().take(256) {
        let KageEntry::Component(comp) = part else {
            continue;
        };
        let raw_overlaps = try_reuse_part(part);
        if raw_overlaps && (comp.x2 - comp.x1 < 185.0 || comp.y2 - comp.y1 < 185.0) {
            let unit_norm = *unit_boxes.entry(comp.name.as_str()).or_insert_with(|| {
                let probe = KageEntry::Component(ComponentRef {
                    a1: 0,
                    a2: 0,
                    x1: 0.0,
                    y1: 0.0,
                    x2: 200.0,
                    y2: 200.0,
                    name: comp.name.clone(),
                    stretch: None,
                });
                let m = cache.rasterize_single_entry(&probe, store);
                tight_ink_bbox_kage(&m, 0.0, 0.0, 200.0, 200.0).map(|(x0, y0, x1, y1)| {
                    let xp = 4.5f32.min((x1 - x0) * 0.15);
                    let yp = 2.0f32.min((y1 - y0) * 0.10);
                    (
                        (x0 + xp) / 200.0,
                        (y0 + yp) / 200.0,
                        (x1 - xp) / 200.0,
                        (y1 - yp) / 200.0,
                    )
                })
            });
            if let Some(unit) = unit_norm
                && let Some(fitted) = fit_component_box_to_region(comp, unit, target)
            {
                try_reuse_part(&KageEntry::Component(fitted));
            }
        }
    }
    for (e, m) in axes.iter().zip(&axis_masks) {
        // A short slice through thick ink (e.g. a curved sweep) can look
        // like a new square dot. Require a stroke-length run for additions.
        if matches!(e, KageEntry::Stroke(s) if s.points[0].dist(s.points[1]) >= 20.)
            && !g.entries.iter().any(|prev| same_line(prev, e))
        {
            submit(vec![], vec![e.clone()], &[m], "add");
        }
    }
    for (j, e) in g.entries.iter().enumerate() {
        let KageEntry::Stroke(s) = e else {
            continue;
        };
        submit(vec![j], vec![], &[], "delete");
        let a = s.points[0];
        let b = *s.points.last().unwrap();
        // A loop traced as one curve may cover several unrelated bars.
        // Remove it temporarily and refit the supported axes together;
        // deleting the curve alone can open a counter.
        let excess = masks[j]
            .iter()
            .filter(|&&i| target[i] < 0.4 && count[i] == 1)
            .count();
        if excess >= 25 && excess * 8 >= masks[j].len() && s.kind != StrokeKind::Straight {
            let mut without = count.clone();
            for &i in &masks[j] {
                without[i] -= 1;
            }
            let mut add = Vec::new();
            let mut cover = Vec::new();
            let mut erased = vec![false; 128 * 128];
            for &i in &masks[j] {
                erased[i] = true;
            }
            // Include slanting strokes missed by the axial search.
            let oblique = diagonals(target, &without);
            for axis in ridges(target, &without)
                .into_iter()
                .filter(
                    |e| matches!(e, KageEntry::Stroke(s) if s.points[0].dist(s.points[1]) >= 20.),
                )
                .chain(oblique)
            {
                if add.iter().any(|prev| same_line(prev, &axis)) {
                    continue;
                }
                let ink = render(&axis);
                if ink
                    .iter()
                    .filter(|&&i| erased[i] && without[i] == 0)
                    .count()
                    < 6
                {
                    continue;
                }
                let gain: i32 = ink
                    .iter()
                    .filter(|&&i| without[i] == 0)
                    .map(|&i| if target[i] >= 0.4 { 1 } else { -1 })
                    .sum();
                if gain < 16 {
                    continue;
                }
                for &i in &ink {
                    without[i] = 1;
                }
                add.push(axis);
                cover.extend(ink);
                if add.len() >= 2 {
                    submit(vec![j], add.clone(), &[&cover], "split");
                }
                if add.len() == 5 {
                    break;
                }
            }
        }
        if s.kind == StrokeKind::Straight && excess >= 12 && a.dist(b) > 32. {
            // Preserve a supported terminal (e.g. the hook of a vertical)
            // when an erroneous long stroke crosses empty space.
            for (start, end) in [(a, b), (b, a)] {
                for t in [0.2, 0.35, 0.5, 0.65, 0.8] {
                    let cut = start.lerp(end, t);
                    if cut.dist(start) < 10. {
                        continue;
                    }
                    let mut shorter = s.clone();
                    if start == a {
                        shorter.points[1] = cut;
                        shorter.tail = 2;
                    } else {
                        shorter.points[0] = cut;
                        shorter.head = 2;
                    }
                    let entry = KageEntry::Stroke(shorter);
                    submit(vec![j], vec![entry.clone()], &[&render(&entry)], "trim");
                }
            }
        }
        if s.kind != StrokeKind::Straight {
            let chord = line(a, b);
            submit(
                vec![j],
                vec![chord.clone()],
                &[&render(&chord)],
                "straighten",
            );
            for c in [Point::new(a.x, b.y), Point::new(b.x, a.y), s.points[1]] {
                if a.dist(c) < 10. || b.dist(c) < 10. {
                    continue;
                }
                let x = line(a, c);
                let y = line(c, b);
                submit(
                    vec![j],
                    vec![x.clone(), y.clone()],
                    &[&render(&x), &render(&y)],
                    "split",
                );
            }
            continue;
        }
        for (k, other) in g.entries.iter().enumerate().take(j) {
            let KageEntry::Stroke(t) = other else {
                continue;
            };
            if t.kind != StrokeKind::Straight {
                continue;
            }
            let c = t.points[0];
            let d = t.points[1];
            for (p, q, r, u) in [(a, b, c, d), (a, b, d, c), (b, a, c, d), (b, a, d, c)] {
                if q.dist(r) > 12. || p.dist(u) < 12. {
                    continue;
                }
                let joined = if p.dist(u) > 0.94 * (p.dist(q) + r.dist(u)) {
                    line(p, u)
                } else {
                    KageEntry::Stroke(KageStroke::new(
                        StrokeKind::Bend,
                        0,
                        0,
                        vec![p, q.lerp(r, 0.5), u],
                    ))
                };
                submit(
                    vec![k, j],
                    vec![joined.clone()],
                    &[&render(&joined)],
                    "merge",
                );
                break;
            }
        }
    }
    out.sort_by_key(|e| std::cmp::Reverse(e.gain + if e.kind == "reuse" { 8 } else { 0 }));
    out
}

fn score(q: &QualityReport, base: &QualityReport, model: Option<&ReviewRanker>) -> f32 {
    let preference = model.map_or(0., |m| {
        0.002 * (m.preference(q) - m.preference(base)).tanh()
    });
    q.iou - 0.008 * q.topology.errors() as f32 - 0.00035 * q.landmarks.total() as f32 + preference
}

fn quick_mask_iou(target: &[f32], rendered: &[f32]) -> f32 {
    let mut inter = 0u32;
    let mut union = 0u32;
    for i in 0..target.len().min(rendered.len()) {
        let t = target[i] >= 0.4;
        let r = rendered[i] >= 0.4;
        if t && r {
            inter += 1;
        }
        if t || r {
            union += 1;
        }
    }
    if union == 0 {
        0.0
    } else {
        inter as f32 / union as f32
    }
}

fn micro_polish_added(
    target: &[f32],
    trial: &mut KageGlyph,
    start_new: usize,
    store: &dyn GlyphStore,
    params: StyleParams,
) {
    if start_new >= trial.entries.len() {
        return;
    }
    let prefix = KageGlyph {
        entries: trial.entries[..start_new].to_vec(),
    };
    let prefix_mask = moji_kage_engine::rasterize_doc_glyph(&prefix, store, params, 128);
    let max_idx = trial.entries.len().min(start_new + 3);
    for idx in start_new..max_idx {
        let mut rest_mask = prefix_mask.clone();
        for (j, e) in trial.entries.iter().enumerate() {
            if j >= start_new && j != idx {
                let m = moji_kage_engine::rasterize_doc_glyph(
                    &KageGlyph {
                        entries: vec![e.clone()],
                    },
                    store,
                    params,
                    128,
                );
                for (dst, src) in rest_mask.iter_mut().zip(m) {
                    if src > *dst {
                        *dst = src;
                    }
                }
            }
        }
        let render_with = |entry: &KageEntry| {
            let m = moji_kage_engine::rasterize_doc_glyph(
                &KageGlyph {
                    entries: vec![entry.clone()],
                },
                store,
                params,
                128,
            );
            let mut combined = rest_mask.clone();
            for (dst, src) in combined.iter_mut().zip(m) {
                if src > *dst {
                    *dst = src;
                }
            }
            quick_mask_iou(target, &combined)
        };
        let mut best_entry = trial.entries[idx].clone();
        let mut best_iou = render_with(&best_entry);
        let orig = best_entry.clone();
        match orig {
            KageEntry::Component(ref comp) => {
                for delta in [-4.0f32, 4.0] {
                    for (dx, dy) in [(delta, 0.0), (0.0, delta)] {
                        let mut c = comp.clone();
                        c.x1 = (c.x1 + dx).clamp(0.0, 200.0);
                        c.x2 = (c.x2 + dx).clamp(0.0, 200.0);
                        c.y1 = (c.y1 + dy).clamp(0.0, 200.0);
                        c.y2 = (c.y2 + dy).clamp(0.0, 200.0);
                        if c.x2 >= c.x1 + 8.0 && c.y2 >= c.y1 + 8.0 {
                            let cand = KageEntry::Component(c);
                            let score = render_with(&cand);
                            if score > best_iou + 1e-4 {
                                best_iou = score;
                                best_entry = cand;
                            }
                        }
                    }
                    for edge in 0..4 {
                        let mut c = comp.clone();
                        match edge {
                            0 => c.x1 = (c.x1 + delta).clamp(0.0, c.x2 - 8.0),
                            1 => c.y1 = (c.y1 + delta).clamp(0.0, c.y2 - 8.0),
                            2 => c.x2 = (c.x2 + delta).clamp(c.x1 + 8.0, 200.0),
                            _ => c.y2 = (c.y2 + delta).clamp(c.y1 + 8.0, 200.0),
                        }
                        let cand = KageEntry::Component(c);
                        let score = render_with(&cand);
                        if score > best_iou + 1e-4 {
                            best_iou = score;
                            best_entry = cand;
                        }
                    }
                }
            }
            KageEntry::Stroke(ref s) if s.points.len() >= 2 => {
                for (dx, dy) in [(-3.0f32, 0.0), (3.0, 0.0), (0.0, -3.0), (0.0, 3.0)] {
                    let mut ns = s.clone();
                    for p in &mut ns.points {
                        p.x = (p.x + dx).clamp(0.0, 200.0);
                        p.y = (p.y + dy).clamp(0.0, 200.0);
                    }
                    let cand = KageEntry::Stroke(ns);
                    let score = render_with(&cand);
                    if score > best_iou + 1e-4 {
                        best_iou = score;
                        best_entry = cand;
                    }
                }
                for end in [0, s.points.len() - 1] {
                    let p = s.points[end];
                    let other = s.points[if end == 0 { 1 } else { end - 1 }];
                    let dist = p.dist(other);
                    if dist >= 4.0 {
                        for delta in [-4.0f32, 4.0] {
                            let mut ns = s.clone();
                            ns.points[end] = p.lerp(other, delta / dist);
                            let cand = KageEntry::Stroke(ns);
                            let score = render_with(&cand);
                            if score > best_iou + 1e-4 {
                                best_iou = score;
                                best_entry = cand;
                            }
                        }
                    }
                }
            }
            _ => {}
        }
        trial.entries[idx] = best_entry;
    }
}

/// Parts must be resolvable in the same store as the original definition.
pub fn reconstruct(
    target: &TargetGlyph,
    initial: &KageGlyph,
    store: &dyn GlyphStore,
    style: FontStyle,
    parts: &[KageEntry],
    model: Option<&ReviewRanker>,
) -> (KageGlyph, QualityReport, Vec<&'static str>) {
    let mut g = initial.clone();
    let mut q = evaluate_kage(target, &g, store, style);
    let mut steps = Vec::new();
    let initial_errors = q.landmarks.total();
    let connections = q.connectivity;
    let params = StyleParams::for_style(style);
    if g.entries.len() > 64
        || g.entries
            .iter()
            .any(|e| matches!(e, KageEntry::Transform(_)))
    {
        return (g, q, steps);
    }
    for round in 0..10 {
        if round >= 6 && q.topology.errors() == 0 {
            break;
        }
        let options = edits(
            &g,
            &target.features_128.ink,
            store,
            style,
            if round == 0 { parts } else { &[] },
            q.topology.errors() > 0,
        );
        let mut best = None;
        let mut best_score = score(&q, &q, model);
        for (opt_idx, op) in options.into_iter().take(10).enumerate() {
            let mut trial = g.clone();
            for &j in op.remove.iter().rev() {
                trial.entries.remove(j);
            }
            let start_new = trial.entries.len();
            trial.entries.extend(op.add);
            if trial.entries.is_empty() || trial.entries.len() > 64 {
                continue;
            }
            if opt_idx < 6 {
                micro_polish_added(
                    &target.features_128.ink,
                    &mut trial,
                    start_new,
                    store,
                    params,
                );
            }
            let Ok(trial) = parse_kage_doc(&trial.to_kage_string()) else {
                continue;
            };
            let report = evaluate_kage(target, &trial, store, style);
            let old = q.topology;
            let new = report.topology;
            let rank = score(&report, &q, model);
            let topo_improved = new.errors() < old.errors() && report.iou + 0.005 >= q.iou;
            let landmarks_ok = report.landmarks.total() <= initial_errors
                || (topo_improved && report.landmarks.total() <= initial_errors + 6);
            if (report.iou > q.iou || topo_improved)
                && new.missing_marks <= old.missing_marks
                && new.opened_counters <= old.opened_counters
                && new.new_counters <= old.new_counters
                && report.connectivity.breaks <= connections.breaks
                && report.connectivity.joins <= connections.joins
                && landmarks_ok
                && rank > best_score
            {
                best_score = rank;
                best = Some((trial, report, op.kind));
            }
        }
        let Some((trial, report, kind)) = best else {
            break;
        };
        steps.push(kind);
        g = trial;
        q = report;
    }
    (g, q, steps)
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_glyph_io::{ScriptHint, build_target_glyph};
    use moji_kage_engine::rasterize_doc_glyph;
    use moji_kage_format::MemoryGlyphStore;

    fn reference(kage: &str, store: &MemoryGlyphStore) -> TargetGlyph {
        let glyph = parse_kage_doc(kage).unwrap();
        let ink = rasterize_doc_glyph(
            &glyph,
            store,
            StyleParams::for_style(FontStyle::Mincho),
            128,
        );
        build_target_glyph("test", ink, ScriptHint::Kanji, 0., 1, false)
    }

    #[test]
    fn restore_divider_without_touching_exact_glyph() {
        let store = MemoryGlyphStore::new();
        let open =
            "1:0:0:30:30:30:170$1:0:0:30:30:170:30$1:0:0:170:30:170:170$1:0:0:30:170:170:170";
        let full = format!("{open}$1:2:2:100:30:100:170");
        let target = reference(&full, &store);
        let (out, q, ops) = reconstruct(
            &target,
            &parse_kage_doc(open).unwrap(),
            &store,
            FontStyle::Mincho,
            &[],
            None,
        );
        assert!(ops.contains(&"add"));
        assert!(out.stroke_count() > 4);
        assert_eq!(q.topology.errors(), 0);
        let (_, q, ops) = reconstruct(
            &target,
            &parse_kage_doc(&full).unwrap(),
            &store,
            FontStyle::Mincho,
            &[],
            None,
        );
        assert!(ops.is_empty());
        assert_eq!(q.iou, 1.);
    }

    #[test]
    fn reusable_part_can_replace_multiple_strokes() {
        let mut store = MemoryGlyphStore::new();
        store.insert("left", "1:0:0:30:20:30:170$1:0:0:50:20:50:170");
        let part = "99:0:0:0:0:200:200:left";
        let target = reference(&format!("{part}$1:0:0:160:20:160:170"), &store);
        let seed =
            parse_kage_doc("1:0:0:33:20:33:170$1:0:0:53:20:53:170$1:0:0:160:20:160:170").unwrap();
        let (out, q, ops) = reconstruct(
            &target,
            &seed,
            &store,
            FontStyle::Mincho,
            &parse_kage_doc(part).unwrap().entries,
            None,
        );
        assert_eq!(ops, ["reuse"]);
        assert_eq!(out.component_count(), 1);
        assert_eq!(q.iou, 1.);
    }

    #[test]
    fn learning_can_change_a_close_choice_but_has_bounded_weight() {
        let store = MemoryGlyphStore::new();
        let raw = "1:0:0:30:20:30:170";
        let mut a = evaluate_kage(
            &reference(raw, &store),
            &parse_kage_doc(raw).unwrap(),
            &store,
            FontStyle::Mincho,
        );
        a.iou = 0.85;
        a.landmarks.ends = 10;
        let mut b = a.clone();
        b.landmarks.ends = 0;
        b.landmarks.bends = 10;
        b.iou -= 0.0005;
        let model = ReviewRanker::fit(&[(b.clone(), a.clone())]);
        assert!(score(&a, &a, None) > score(&b, &a, None));
        assert!(score(&a, &a, model.as_ref()) < score(&b, &a, model.as_ref()));
        b.iou -= 0.003;
        assert!(score(&a, &a, model.as_ref()) > score(&b, &a, model.as_ref()));
    }

    #[test]
    fn fitted_component_box_reuse_aligns_misplaced_part() {
        let mut store = MemoryGlyphStore::new();
        store.insert(
            "partbox",
            "1:0:0:20:20:180:20$1:0:0:20:20:20:180$1:0:0:180:20:180:180$1:0:0:20:180:180:180",
        );
        let target = reference("99:0:0:0:0:90:200:partbox$1:0:0:160:20:160:180", &store);
        let seed = parse_kage_doc(
            "1:0:0:12:20:76:20$1:0:0:12:20:12:180$1:0:0:76:20:76:180$1:0:0:12:180:76:180$1:0:0:160:20:160:180",
        )
        .unwrap();
        let misplaced_part = parse_kage_doc("99:0:0:0:0:105:200:partbox")
            .unwrap()
            .entries;
        let (out, q, ops) = reconstruct(
            &target,
            &seed,
            &store,
            FontStyle::Mincho,
            &misplaced_part,
            None,
        );
        assert!(
            ops.contains(&"reuse"),
            "ops={ops:?} out={}",
            out.to_kage_string()
        );
        assert_eq!(out.component_count(), 1);
        assert!(q.iou > 0.92, "iou={}", q.iou);
    }
}
