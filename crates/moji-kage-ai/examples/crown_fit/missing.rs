//! A local hypothesis test for one extra stroke. The only image used to
//! request a search is the reference, never a hidden decomposition.
use super::*;
use moji_glyph_io::{TargetGlyph, connected_components, edt_2d};
use moji_kage_engine::{iou_masks, rasterize_path_f32, rasterize_rendered, render_doc_glyph};
use moji_kage_format::{
    GlyphStore,
    doc::{ComponentRef, KageStroke, resolve_glyph},
};
use std::collections::BTreeSet;

type Bounds = [f32; 4];
const N: usize = 128;
#[path = "missing/rank.rs"]
pub(super) mod rank;

#[derive(Deserialize)]
struct Sample {
    #[serde(default)]
    eligible: bool,
    #[serde(default)]
    support: usize,
    name: String,
    role: String,
    entry: String,
    deps: BTreeMap<String, String>,
}
pub(super) struct Donor {
    index: usize,
    sample: Sample,
    entry: ComponentRef,
    shape: Shape,
}

struct Shape {
    bounds: Bounds,
    strokes: Vec<KageStroke>,
    thumb: rank::Thumb,
    soft: rank::Thumb,
}
fn style() -> StyleParams {
    StyleParams::for_style(FontStyle::Mincho)
}

fn shape(e: &KageEntry, store: &MemoryGlyphStore) -> Option<Shape> {
    let glyph = KageGlyph {
        entries: vec![e.clone()],
    };
    let ex = expand_doc_glyph(&glyph, store, 16);
    if ex.truncated_depth || !ex.missing_refs.is_empty() || ex.strokes.is_empty() {
        return None;
    }
    let ink = rasterize_doc_glyph(&glyph, store, style(), 128);
    let bounds = transfer::bounds(&ink)?;
    let mut strokes = Vec::new();
    for s in ex.strokes {
        let mut stroke = KageStroke::from_expanded_stroke(&s);
        for q in &mut stroke.points {
            q.x = (q.x - bounds[0]) / (bounds[2] - bounds[0]);
            q.y = (q.y - bounds[1]) / (bounds[3] - bounds[1]);
        }
        strokes.push(stroke);
    }
    let thumb = rank::thumb(&ink, bounds);
    Some(Shape {
        bounds,
        strokes,
        thumb,
        soft: rank::retrieve::smooth(&thumb),
    })
}

pub(super) fn load(path: &str) -> io::Result<Vec<Donor>> {
    let samples: Vec<Sample> = serde_json::from_reader(std::fs::File::open(path)?)?;
    Ok(samples
        .into_par_iter()
        .enumerate()
        .filter_map(|(index, sample)| {
            let mut store = MemoryGlyphStore::new();
            store.ignore_version = false;
            for (k, v) in &sample.deps {
                store.insert(k, v)
            }
            let g = parse_kage_doc(&sample.entry).ok()?;
            let [KageEntry::Component(c)] = g.entries.as_slice() else {
                return None;
            };
            if c.name != sample.name {
                return None;
            }
            Some(Donor {
                index,
                sample,
                entry: c.clone(),
                shape: shape(&g.entries[0], &store)?,
            })
        })
        .collect())
}

// Match the existing strokes without assuming a fixed order. A change
// in where a stroke starts or ends is allowed, a different kind is not.
fn extra(old: &[KageStroke], new: &[KageStroke]) -> Option<(f32, usize)> {
    if old.is_empty() || old.len() + 1 != new.len() {
        return None;
    }
    let mut pairs = Vec::new();
    for (i, a) in old.iter().enumerate() {
        for (j, b) in new.iter().enumerate() {
            if a.kind != b.kind || a.points.len() != b.points.len() {
                continue;
            }
            let dist = a
                .points
                .iter()
                .zip(&b.points)
                .map(|(u, v)| u.dist(*v))
                .sum::<f32>()
                / a.points.len() as f32;
            if dist <= 0.27 {
                pairs.push((dist, i, j))
            }
        }
    }
    pairs.sort_by(|a, b| a.0.total_cmp(&b.0));
    let mut seen = vec![false; old.len()];
    let mut used = vec![false; new.len()];
    let mut sum = 0.;
    for (d, i, j) in pairs {
        if !seen[i] && !used[j] {
            seen[i] = true;
            used[j] = true;
            sum += d
        }
    }
    let mean = sum / old.len() as f32;
    if seen.contains(&false) || mean > 0.14 {
        return None;
    }
    Some((mean, used.iter().position(|x| !*x)?))
}

struct Gap {
    pixels: Vec<usize>,
    rect: Bounds,
}
fn gaps(reference: &[f32], ink: &[f32]) -> Vec<Gap> {
    let distance = edt_2d(
        &ink.iter().map(|&x| x >= 0.4).collect::<Vec<_>>(),
        N,
        N,
        true,
    );
    let missing = reference
        .iter()
        .zip(distance)
        .map(|(&r, d)| r >= 0.4 && d >= 3.)
        .collect::<Vec<_>>();
    let (labels, count) = connected_components(&missing, N, N);
    let mut sets = vec![Vec::new(); count + 1];
    for (i, r) in labels.into_iter().enumerate() {
        if r > 0 {
            sets[r as usize].push(i)
        }
    }
    sets.into_iter()
        .filter_map(|pixels| {
            if pixels.len() < 12 {
                return None;
            }
            let mut rect = [128., 128., 0., 0.];
            for &k in &pixels {
                let (x, y) = ((k % N) as f32, (k / N) as f32);
                rect[0] = f32::min(rect[0], x);
                rect[1] = f32::min(rect[1], y);
                rect[2] = f32::max(rect[2], x + 1.);
                rect[3] = f32::max(rect[3], y + 1.);
            }
            if (rect[2] - rect[0]).max(rect[3] - rect[1]) < 8. {
                return None;
            }
            Some(Gap {
                pixels,
                rect: rect.map(|x| x / 0.64),
            })
        })
        .collect()
}

fn near(rect: Bounds, b: Bounds) -> bool {
    (0..2).all(|i| {
        let mid = (rect[i] + rect[i + 2]) * 0.5;
        mid > b[i] - 13. && mid < b[i + 2] + 13.
    })
}

pub(crate) fn roles(a: Bounds, b: Bounds) -> Option<(&'static str, &'static str)> {
    let dx = (b[0] + b[2] - a[0] - a[2]) * 0.5;
    let dy = (b[1] + b[3] - a[1] - a[3]) * 0.5;
    if dx.abs() > dy.abs() * 1.5 && dx.abs() > 40. {
        Some(if dx > 0. {
            ("left", "right")
        } else {
            ("right", "left")
        })
    } else if dy.abs() > dx.abs() * 1.5 && dy.abs() > 30. {
        Some(if dy > 0. {
            ("top", "bottom")
        } else {
            ("bottom", "top")
        })
    } else {
        None
    }
}

fn map(d: &Donor, to: Bounds) -> Option<ComponentRef> {
    let mut c = d.entry.clone();
    let b = d.shape.bounds;
    (c.x1, c.x2) = transfer::mapped(c.x1, c.x2, [b[0], b[2]], [to[0], to[2]])?;
    (c.y1, c.y2) = transfer::mapped(c.y1, c.y2, [b[1], b[3]], [to[1], to[3]])?;
    Some(c)
}

// Apply exactly the same single-slot optimization to the unchanged component
// and its challenger. No global shift and no movement of the other entries.
fn optimize(
    target: &TargetGlyph,
    root: &KageGlyph,
    idx: usize,
    store: &MemoryGlyphStore,
) -> Option<(KageGlyph, Vec<f32>, f32)> {
    let config = OptimizeConfig {
        global_align: false,
        optimize_strokes: false,
        optimize_ornaments: false,
        prune_redundant_strokes: false,
        max_rounds: 4,
        ..Default::default()
    };
    let (adjusted, _) = optimize_kage(target, root, store, &config);
    let mut trial = root.clone();
    trial.entries[idx] = adjusted.entries[idx].clone();
    [root, &trial]
        .into_iter()
        .filter_map(|g| {
            let saved = parse_kage_doc(&g.to_kage_string()).ok()?;
            let ink = rasterize_doc_glyph(&saved, store, style(), 128);
            let score = iou_masks(&target.features_128.ink, &ink, 0.4);
            Some((saved, ink, score))
        })
        .max_by(|a, b| a.2.total_cmp(&b.2))
}

// A new stroke must actually cover the missing area. A box translation
// that scores well elsewhere is not sufficient.
fn coverage(gaps: &[&Gap], stroke: &[f32]) -> Option<(usize, Bounds)> {
    gaps.iter()
        .filter_map(|gap| {
            let hit = gap.pixels.iter().filter(|&&k| stroke[k] >= 0.4).count();
            (hit >= 10 && hit * 2 >= gap.pixels.len()).then_some((hit, gap.rect))
        })
        .max_by_key(|x| x.0)
}

fn high_links(reference: &[f32], ink: &[f32]) -> BTreeSet<(u32, u32)> {
    let label = |img: &[f32]| {
        connected_components(&img.iter().map(|&x| x >= 0.4).collect::<Vec<_>>(), 256, 256).0
    };
    spacing::conflicts_at(&label(reference), &label(ink), 48)
}

fn placements(g: &KageGlyph, idx: usize) -> Vec<KageGlyph> {
    let mut choices = Vec::new();
    for delta in [-8., -5., -3., -1.5, 1.5, 3., 5., 8.] {
        for edge in 0..6 {
            let mut trial = g.clone();
            let KageEntry::Component(c) = &mut trial.entries[idx] else {
                continue;
            };
            match edge {
                0 => c.x1 += delta,
                1 => c.x2 += delta,
                2 => c.y1 += delta,
                3 => c.y2 += delta,
                4 => {
                    c.x1 += delta;
                    c.x2 += delta
                }
                _ => {
                    c.y1 += delta;
                    c.y2 += delta
                }
            }
            if c.x1 < c.x2
                && c.y1 < c.y2
                && let Ok(saved) = parse_kage_doc(&trial.to_kage_string())
            {
                choices.push(saved)
            }
        }
    }
    choices
}

pub(super) fn search(
    target: &TargetGlyph,
    path: &kurbo::BezPath,
    root: &KageGlyph,
    store: &MemoryGlyphStore,
    before: &QualityReport,
    prior: &[f32],
    catalog: &[Donor],
) -> Value {
    let reference = &target.features_128.ink;
    let gaps = gaps(reference, prior);
    let mut report = json!({"gaps":gaps.iter().map(|g|g.rect).collect::<Vec<_>>(),"trials":[]});
    let [_, a, b] = root.entries.as_slice() else {
        return report;
    };
    let (Some(left), Some(right)) = (shape(a, store), shape(b, store)) else {
        return report;
    };
    let Some((one, two)) = roles(left.bounds, right.bounds) else {
        return report;
    };
    report["roles"] = json!([one, two]);
    if gaps.is_empty() {
        return report;
    }
    let regions = spacing::labels(reference);
    let links = spacing::conflicts(&regions, &spacing::labels(prior));
    let hi_ref = rasterize_path_f32(path, 256);
    let hi_old = rasterize_doc_glyph(root, store, style(), 256);
    let hi_base = iou_masks(&hi_ref, &hi_old, 0.4);
    let mut offers = Vec::new();
    for (idx, old, role) in [(1, left, one), (2, right, two)] {
        let local: Vec<_> = gaps.iter().filter(|g| near(g.rect, old.bounds)).collect();
        if local.is_empty() {
            continue;
        }
        let mut shortlist: Vec<_> = catalog
            .iter()
            .filter(|d| d.sample.role == role)
            .filter_map(|d| extra(&old.strokes, &d.shape.strokes).map(|(cost, j)| (cost, j, d)))
            .collect();
        shortlist.sort_by(|a, b| a.0.total_cmp(&b.0));
        if shortlist.is_empty() {
            continue;
        }
        let Some((control, _, score)) = optimize(target, root, idx, store) else {
            continue;
        };
        let c256 = rasterize_doc_glyph(&control, store, style(), 256);
        let high_control = iou_masks(&hi_ref, &c256, 0.4).max(hi_base);
        let offset = resolve_glyph(root, store, 16)
            .iter()
            .take_while(|s| s.source_entry_idx < idx)
            .count();
        for (cost, j, d) in shortlist.into_iter().take(6) {
            let mut merged = store.clone();
            if d.sample
                .deps
                .iter()
                .any(|(k, v)| store.get(k).is_some_and(|old| old != v))
            {
                continue;
            }
            for (k, v) in &d.sample.deps {
                merged.insert(k, v)
            }
            let mut trial = json!({"slot":idx,"donor":d.index,"distance":cost,"extra":j,"control":score,"control256":high_control});
            let mut boxes = vec![old.bounds];
            for gap in &local {
                let mut extended = old.bounds;
                for k in 0..2 {
                    extended[k] = extended[k].min(gap.rect[k]);
                    extended[k + 2] = extended[k + 2].max(gap.rect[k + 2]);
                }
                if !boxes.contains(&extended) {
                    boxes.push(extended)
                }
            }
            let best = boxes
                .into_iter()
                .filter_map(|bounds| {
                    let mut seed = root.clone();
                    seed.entries[idx] = KageEntry::Component(map(d, bounds)?);
                    optimize(target, &seed, idx, &merged)
                })
                .max_by(|a, b| a.2.total_cmp(&b.2));
            let Some((saved, _, iou)) = best else {
                continue;
            };
            trial["initial_iou"] = json!(iou);
            // The closest fit can press a new stroke against the crown.
            // Search small changes to this box, and give the unchanged
            // component the same search before measuring the gain.
            if iou <= score {
                offers.push(trial);
                continue;
            }
            let view = render_doc_glyph(&saved, &merged, style());
            let Some(added) = view.strokes.get(offset + j) else {
                continue;
            };
            if coverage(&local, &rasterize_path_f32(&added.outline, 128)).is_none() {
                offers.push(trial);
                continue;
            }
            let mut base_score = score.max(before.iou);
            let mut base_high = high_control;
            for g in placements(&control, idx) {
                let v = render_doc_glyph(&g, store, style());
                let low = iou_masks(reference, &rasterize_rendered(&v, 128), 0.4);
                if low >= base_score - 0.003 {
                    base_score = base_score.max(low);
                    base_high =
                        base_high.max(iou_masks(&hi_ref, &rasterize_rendered(&v, 256), 0.4));
                }
            }
            trial["control"] = json!(base_score);
            trial["control256"] = json!(base_high);
            let mut best = 0.;
            let high_before = high_links(&hi_ref, &hi_old);
            let mut viable = 0;
            for candidate in std::iter::once(saved.clone()).chain(placements(&saved, idx)) {
                let view = render_doc_glyph(&candidate, &merged, style());
                let ink = rasterize_rendered(&view, 128);
                let iou = iou_masks(reference, &ink, 0.4);
                if iou <= base_score || iou < best {
                    continue;
                }
                let mask = rasterize_path_f32(&view.strokes[offset + j].outline, 128);
                let Some((covered, rect)) = coverage(&local, &mask) else {
                    continue;
                };
                let q = moji_kage_ai::evaluate_rendered_128(
                    target,
                    &ink,
                    0,
                    candidate.component_count(),
                );
                if q.connectivity.joins > before.connectivity.joins
                    || q.connectivity.breaks > before.connectivity.breaks
                    || q.topology.missing_marks > before.topology.missing_marks
                    || q.topology.opened_counters > before.topology.opened_counters
                    || q.topology.new_counters > before.topology.new_counters
                    || !spacing::conflicts(&regions, &spacing::labels(&ink)).is_subset(&links)
                {
                    continue;
                }
                let high = rasterize_rendered(&view, 256);
                let iou256 = iou_masks(&hi_ref, &high, 0.4);
                if iou256 <= base_high || !high_links(&hi_ref, &high).is_subset(&high_before) {
                    continue;
                }
                viable += 1;
                best = iou;
                // Check how much of each proposed stroke is supported by
                // reference ink. A +1 stroke substitution may leave an
                // unrelated mark in place elsewhere in the component.
                let mut support = Vec::new();
                for s in view.strokes.iter().filter(|s| s.source_entry_idx == idx) {
                    let m = rasterize_path_f32(&s.outline, 128);
                    let (mut area, mut hit) = (0, 0);
                    for (&v, &r) in m.iter().zip(reference) {
                        if v >= 0.4 {
                            area += 1;
                            hit += usize::from(r >= 0.4)
                        }
                    }
                    support.push(hit as f32 / area.max(1) as f32);
                }
                trial["support"] = json!(support);
                trial["iou"] = json!(iou);
                trial["covered"] = json!(covered);
                trial["rect"] = json!(rect);
                trial["iou256"] = json!(iou256);
                trial["base256"] = json!(hi_base);
                trial["fit"] = json!({"image":encode_ink_to_png_data_url(&ink,128,[26,35,32]),"image256":encode_ink_to_png_data_url(&high,256,[26,35,32]),
                   "kage":candidate.to_kage_string(),"quality":q});
            }
            trial["viable"] = json!(viable);
            offers.push(trial);
        }
    }
    report["trials"] = json!(offers);
    report
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_format::doc::{Point, StrokeKind};

    fn bar(y: f32) -> KageStroke {
        KageStroke::new(
            StrokeKind::Straight,
            0,
            0,
            vec![Point::new(0., y), Point::new(1., y)],
        )
    }

    #[test]
    fn identifies_only_one_unmatched_stroke() {
        let old = [bar(0.3), bar(0.9)];
        assert_eq!(extra(&old, &[bar(0.9), bar(0.1), bar(0.3)]), Some((0., 1)));
        assert!(extra(&old, &[bar(0.3), bar(0.31), bar(0.29)]).is_none());
        assert!(extra(&old, &old).is_none());
        assert!(extra(&[bar(0.3), bar(0.35)], &[bar(0.34), bar(0.8), bar(1.)]).is_none());
    }

    #[test]
    fn residual_requires_extent_and_separation() {
        let mut original = vec![0.; N * N];
        original[12 * N + 17..12 * N + 37].fill(1.);
        let blank = vec![0.; N * N];
        let mut reference = original.clone();
        reference[14 * N + 17..14 * N + 37].fill(1.);
        reference[50 * N + 17..50 * N + 23].fill(1.);
        assert!(gaps(&reference, &original).is_empty());
        reference[44 * N + 17..44 * N + 37].fill(1.);
        let hits = gaps(&reference, &original);
        assert_eq!(hits.len(), 1);
        let loc = vec![&hits[0]];
        assert!(coverage(&loc, &original).is_none());
        assert!(coverage(&loc, &blank).is_none());
        assert_eq!(coverage(&loc, &reference).unwrap().0, 20);
    }

    #[test]
    fn overlapping_centers_have_no_role() {
        let left = [10., 8., 65., 190.];
        let right = [100., 8., 190., 190.];
        assert_eq!(roles(left, right), Some(("left", "right")));
        assert_eq!(roles(right, left), Some(("right", "left")));
        assert_eq!(roles(left, left), None);
    }
}
