//! Compare fewer, equal and more strokes in a single candidate pool.
//! Neither the altered slot nor any expected identity is available here.
use super::*;
#[path = "place.rs"]
pub(crate) mod place;
#[path = "residual.rs"]
pub(crate) mod residual;
#[path = "retrieve.rs"]
pub(super) mod retrieve;

const SIDE: usize = 20;
pub(super) type Thumb = [f32; SIDE * SIDE];

pub(super) fn thumb(ink: &[f32], b: Bounds) -> Thumb {
    let [l, t, r, b] = b.map(|p| (p * 0.64).round() as usize);
    let mut image = [0.; SIDE * SIDE];
    for y in t..b {
        for x in l..r {
            let u = (x - l) * SIDE / (r - l);
            let v = (y - t) * SIDE / (b - t);
            image[v * SIDE + u] += ink[y * N + x];
        }
    }
    let length = image.iter().map(|v| v * v).sum::<f32>().sqrt().max(1e-6);
    image.map(|v| v / length)
}
fn similarity(a: &Thumb, b: &Thumb) -> f32 {
    a.iter().zip(b).map(|(x, y)| x * y).sum()
}

// The crown and sibling keep their placement. Use the remaining reference
// pixels close to this slot even if a deleted peripheral stroke shrank it.
fn residual(reference: &[f32], fixed: &[f32], b: Bounds) -> Option<ShapeView> {
    let [l, t, r, b] = b.map(|x| x * 0.64);
    let residual: Vec<_> = reference
        .iter()
        .zip(fixed)
        .enumerate()
        .map(|(k, (&v, &occupied))| {
            let x = (k % N) as f32;
            let y = (k / N) as f32;
            if x >= l - 11. && x <= r + 11. && y >= t - 11. && y <= b + 11. && occupied < 0.4 {
                v
            } else {
                0.
            }
        })
        .collect();
    let bounds = transfer::bounds(&residual)?;
    Some(ShapeView {
        bounds,
        thumb: thumb(&residual, bounds),
    })
}
struct ShapeView {
    bounds: Bounds,
    thumb: Thumb,
}

struct Choice<'a> {
    donor: &'a Donor,
    wide_only: bool,
    paths: Vec<&'static str>,
}

fn ranked<'a>(
    catalog: &'a [Donor],
    role: &str,
    old: &Shape,
    source: &Thumb,
) -> (Vec<Choice<'a>>, Vec<&'a Donor>) {
    let mut choices = [vec![], vec![], vec![]];
    let mut similar = Vec::new();
    let mut addition = Vec::new();
    for d in catalog.iter().filter(|d| d.sample.role == role) {
        let step = d.shape.strokes.len() as isize - old.strokes.len() as isize;
        if step.abs() > 1 {
            continue;
        }
        let prev = similarity(&old.thumb, &d.shape.thumb);
        let target = similarity(source, &d.shape.thumb);
        if step == 0 {
            // A separate order for creating controls, without reference pixels.
            similar.push((prev, d));
        } else if step == 1
            && let Some((dist, _)) = extra(&old.strokes, &d.shape.strokes)
        {
            addition.push((dist, d));
        }
        let score = 0.75 * target + 0.25 * prev;
        if score >= 0.30 {
            choices[(step + 1) as usize].push((score, d))
        }
    }
    similar.sort_by(|a, b| b.0.total_cmp(&a.0));
    addition.sort_by(|a, b| a.0.total_cmp(&b.0));
    let mut shortlist = Vec::new();
    for mut group in choices {
        group.sort_by(|a, b| b.0.total_cmp(&a.0));
        // Preserve the first two placements for the narrow comparison.
        // Then fill up to four distinct base characters per stroke count.
        let mut bases = BTreeSet::new();
        for (i, (_, donor)) in group.into_iter().enumerate() {
            let base = donor.sample.name.split(['-', '@']).next().unwrap();
            if bases.insert(base) || i < 2 {
                shortlist.push(Choice {
                    paths: vec![],
                    donor,
                    wide_only: i >= 2,
                });
            }
            if bases.len() == 4 {
                break;
            }
        }
    }
    if let Some((_, d)) = addition.first() {
        if let Some(found) = shortlist.iter_mut().find(|p| p.donor.index == d.index) {
            found.wide_only = false;
        } else {
            shortlist.push(Choice {
                paths: vec![],
                donor: d,
                wide_only: false,
            })
        }
    }
    (shortlist, similar.into_iter().map(|x| x.1).collect())
}

fn merge(store: &MemoryGlyphStore, d: &Donor) -> Option<MemoryGlyphStore> {
    let mut next = store.clone();
    for (name, raw) in &d.sample.deps {
        if store.get(name).is_some_and(|known| known != raw) {
            return None;
        }
        next.insert(name, raw)
    }
    Some(next)
}

fn change(g: &KageGlyph, slot: usize, entry: ComponentRef) -> KageGlyph {
    let mut next = g.clone();
    next.entries[slot] = KageEntry::Component(entry);
    next
}

fn run_counts(mask: &[bool]) -> [u16; N * 2] {
    let mut counts = [0; N * 2];
    for (k, &on) in mask.iter().enumerate() {
        if !on {
            continue;
        }
        let x = k % N;
        let y = k / N;
        counts[y] += u16::from(x == 0 || !mask[k - 1]);
        counts[N + x] += u16::from(y == 0 || !mask[k - N]);
    }
    counts
}
fn binary(ink: &[f32]) -> Vec<bool> {
    ink.iter().map(|&a| a >= 0.4).collect()
}

struct Reference<'a> {
    target: &'a TargetGlyph,
    labels: Vec<u32>,
    mask: Vec<bool>,
    distance: Vec<f32>,
    runs: [u16; N * 2],
    high: Vec<f32>,
    links: BTreeSet<(u32, u32)>,
    high_links: BTreeSet<(u32, u32)>,
}
impl Reference<'_> {
    fn scores(&self, ink: &[f32]) -> Value {
        let bin = binary(ink);
        let dist = edt_2d(&bin, N, N, true);
        let mut missing = 0;
        let mut excess = 0;
        for i in 0..N * N {
            missing += usize::from(self.mask[i] && dist[i] >= 3.);
            excess += usize::from(bin[i] && self.distance[i] >= 3.);
        }
        let runs = run_counts(&bin)
            .iter()
            .zip(self.runs)
            .map(|(a, b)| a.abs_diff(b) as usize)
            .sum::<usize>();
        json!({"missing":missing,"excess":excess,"runs":runs})
    }

    fn assess(
        &self,
        g: &KageGlyph,
        store: &MemoryGlyphStore,
        slot: usize,
        save_images: bool,
    ) -> Value {
        self.measure(g, store, slot, save_images).0
    }

    fn measure(
        &self,
        g: &KageGlyph,
        store: &MemoryGlyphStore,
        slot: usize,
        save_images: bool,
    ) -> (Value, QualityReport, bool, f32) {
        let view = render_doc_glyph(g, store, style());
        let ink = rasterize_rendered(&view, 128);
        let q = moji_kage_ai::evaluate_rendered_128(self.target, &ink, 0, g.component_count());
        let hi = rasterize_rendered(&view, 256);
        let high_iou = iou_masks(&self.high, &hi, 0.4);
        let safe = spacing::conflicts(&self.labels, &spacing::labels(&ink)).is_subset(&self.links)
            && high_links(&self.high, &hi).is_subset(&self.high_links);
        let mut support = 1.0f32;
        for s in view.strokes.iter().filter(|s| s.source_entry_idx == slot) {
            let stroke = rasterize_path_f32(&s.outline, 128);
            let mut total = 0;
            let mut matched = 0;
            for (&a, &dist) in stroke.iter().zip(&self.distance) {
                if a >= 0.4 {
                    total += 1;
                    matched += usize::from(dist <= 1.);
                }
            }
            support = support.min(matched as f32 / total.max(1) as f32);
        }
        let mut result = json!({"iou":q.iou,"high":high_iou,"links":q.connectivity,"topology":q.topology,"safe":safe,
            "support":support,"residual":self.scores(&ink),"kage":g.to_kage_string()});
        if save_images {
            result["image"] = json!(encode_ink_to_png_data_url(&ink, 128, [26, 35, 32]));
            result["image256"] = json!(encode_ink_to_png_data_url(&hi, 256, [26, 35, 32]));
        }
        (result, q, safe, support)
    }
}

// Treat the original as a competing candidate. Keep all other positions
// fixed. Both the original and a replacement get the same coordinate search.
pub(crate) fn fit_one(
    target: &TargetGlyph,
    store: &MemoryGlyphStore,
    slot: usize,
    initial: &KageGlyph,
) -> Option<(f32, KageGlyph)> {
    let (saved, _, score) = optimize(target, initial, slot, store)?;
    let mut best = (score, saved.clone());
    for delta in [-3., -1.5, 1.5, 3.] {
        for axis in 0..4 {
            let mut next = saved.clone();
            let KageEntry::Component(c) = &mut next.entries[slot] else {
                return None;
            };
            match axis {
                0 => c.x1 += delta,
                1 => c.y1 += delta,
                2 => c.x2 += delta,
                _ => c.y2 += delta,
            }
            if c.x1 >= c.x2 || c.y1 >= c.y2 {
                continue;
            }
            let parsed = parse_kage_doc(&next.to_kage_string()).ok()?;
            let ink = rasterize_doc_glyph(&parsed, store, style(), 128);
            let score = iou_masks(&target.features_128.ink, &ink, 0.4);
            if score > best.0 {
                best = (score, parsed)
            }
        }
    }
    Some(best)
}

#[derive(Deserialize)]
pub(crate) struct Seed {
    slot: usize,
    index: usize,
    entry: String,
}

pub(crate) struct Pool<'a> {
    pub catalog: &'a [Donor],
    pub seeds: &'a [Seed],
    pub seen: Option<&'a [Vec<usize>; 2]>,
    pub residual_plan: Option<&'a [residual::Plan; 2]>,
    pub layouts: Option<&'a [place::Layout]>,
}

pub(crate) fn search(
    target: &TargetGlyph,
    path: &kurbo::BezPath,
    root: &KageGlyph,
    store: &MemoryGlyphStore,
    before: &QualityReport,
    prior: &[f32],
    candidates: Pool,
) -> Value {
    let Pool {
        catalog,
        seeds,
        seen,
        residual_plan,
        layouts,
    } = candidates;
    let mut result = json!({"slots":[]});
    let [_, a, b] = root.entries.as_slice() else {
        return result;
    };
    let (Some(left), Some(right)) = (shape(a, store), shape(b, store)) else {
        return result;
    };
    let Some((one, two)) = roles(left.bounds, right.bounds) else {
        return result;
    };
    let reference = &target.features_128.ink;
    let high = rasterize_path_f32(path, 256);
    let high_prior = rasterize_doc_glyph(root, store, style(), 256);
    let mask = binary(reference);
    let labels = spacing::labels(reference);
    let ctx = Reference {
        target,
        distance: edt_2d(&mask, N, N, true),
        runs: run_counts(&mask),
        mask,
        links: spacing::conflicts(&labels, &spacing::labels(prior)),
        labels,
        high_links: high_links(&high, &high_prior),
        high,
    };
    result["original"] = json!({"iou":before.iou,"high":iou_masks(&ctx.high,&high_prior,0.4),
        "residual":ctx.scores(prior),"links":before.connectivity,"topology":before.topology});
    for (slot, old, role) in [(1, left, one), (2, right, two)] {
        let mut fixed = root.clone();
        fixed.entries.remove(slot);
        let rest = rasterize_doc_glyph(&fixed, store, style(), 128);
        let Some(source) = residual(reference, &rest, old.bounds) else {
            continue;
        };
        if let Some(jobs) = layouts {
            let task = place::Slot {
                root,
                store,
                slot,
                role,
                old: old.bounds,
                source: source.bounds,
            };
            let trials = task.search(&ctx, before, catalog, jobs);
            result["slots"]
                .as_array_mut()
                .unwrap()
                .push(json!({"slot":slot,"trials":trials}));
            continue;
        }
        let mut orders = None;
        let (shortlist, near) = if let Some(plans) = residual_plan {
            let solo = KageGlyph {
                entries: vec![root.entries[slot].clone()],
            };
            let query = residual::Query {
                old: &old,
                source: &source,
                role,
                reference,
                fixed: &rest,
                own: &rasterize_doc_glyph(&solo, store, style(), 128),
            };
            let (lists, extra) = query.rank(catalog, &plans[slot - 1]);
            orders = Some(lists);
            (extra, vec![])
        } else if let Some(skip) = seen {
            (
                retrieve::additional(
                    catalog,
                    role,
                    &old,
                    &source.thumb,
                    &rest,
                    reference,
                    &skip[slot - 1],
                ),
                vec![],
            )
        } else {
            ranked(catalog, role, &old, &source.thumb)
        };
        let mut replacements = vec![];
        for d in near.iter().take(10) {
            if let Some(c) = map(d, old.bounds) {
                replacements
                    .push(json!({"index":d.index,"kage":change(root,slot,c).to_kage_string()}))
            }
        }
        let Some((score, ctrl)) = fit_one(target, store, slot, root) else {
            continue;
        };
        let control = ctx.assess(&ctrl, store, slot, false);
        let mut trials = Vec::new();
        // Keep the previous search's independently fitted +1 proposals
        // in the pool. In particular, its safe placement can be better
        // than the one with maximal ink overlap.
        for seed in seeds.iter().filter(|s| s.slot == slot) {
            let Some(d) = catalog
                .iter()
                .find(|d| d.index == seed.index && d.sample.role == role)
            else {
                continue;
            };
            let Some(local) = merge(store, d) else {
                continue;
            };
            let Ok(g) = parse_kage_doc(&seed.entry) else {
                continue;
            };
            let [KageEntry::Component(c)] = g.entries.as_slice() else {
                continue;
            };
            if c.name != d.sample.name {
                continue;
            }
            let fit = ctx.assess(&change(root, slot, c.clone()), &local, slot, true);
            trials.push(
                json!({"index":d.index,"count":d.shape.strokes.len(),"previous":true,"fit":fit}),
            );
        }
        for Choice {
            donor: d,
            wide_only,
            paths,
        } in shortlist
        {
            let Some(local) = merge(store, d) else {
                continue;
            };
            let entry = [old.bounds, source.bounds]
                .into_iter()
                .filter_map(|b| {
                    let g = change(root, slot, map(d, b)?);
                    let ink = rasterize_doc_glyph(&g, &local, style(), 128);
                    Some((iou_masks(reference, &ink, 0.4), g))
                })
                .max_by(|a, b| a.0.total_cmp(&b.0));
            let Some((seed, g)) = entry else { continue };
            let mut t = json!({"index":d.index,"count":d.shape.strokes.len(),"seed":seed,"wide_only":wide_only});
            if !paths.is_empty() {
                t["paths"] = json!(paths)
            }
            if seed >= score - 0.055
                && let Some((iou, fit)) = fit_one(target, &local, slot, &g)
                && iou > score
            {
                t["fit"] = ctx.assess(&fit, &local, slot, true);
            }
            trials.push(t)
        }
        let mut entry = json!({"slot":slot,"role":role,"count":old.strokes.len(),"control":control,"trials":trials,"swaps":replacements});
        if let Some(indices) = orders {
            entry["orders"] = indices;
        }
        result["slots"].as_array_mut().unwrap().push(entry);
    }
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn intervals_do_not_wrap_between_rows() {
        let mut ink = vec![false; N * N];
        for k in [0, 1, N - 1, N, 2 * N, 2 * N + 2] {
            ink[k] = true;
        }
        let counts = run_counts(&ink);
        assert_eq!(&counts[..3], &[2, 1, 2]);
        assert_eq!(&counts[N..N + 3], &[1, 1, 1]);
        assert_eq!(counts[2 * N - 1], 1);
    }

    #[test]
    fn normalize_translation_and_ignore_empty_masks() {
        let mut a = vec![0.0; N * N];
        let mut b = a.clone();
        for x in 0..10 {
            a[x + N * 2] = 1.;
            b[x + 4 + N * 7] = 1.;
        }
        let sa = thumb(&a, transfer::bounds(&a).unwrap());
        let sb = thumb(&b, transfer::bounds(&b).unwrap());
        assert!((similarity(&sa, &sb) - 1.).abs() < 1e-5);
        assert_eq!(similarity(&sa, &thumb(&a, [0.; 4])), 0.);
    }

    #[test]
    fn residual_removes_sibling_and_distant_ink() {
        let mut reference = vec![0.; N * N];
        let mut fixed = reference.clone();
        for y in 30..45 {
            for x in 30..40 {
                reference[y * N + x] = 1.;
                fixed[y * N + x] = 1.;
            }
        }
        let bounds = transfer::bounds(&reference).unwrap();
        reference[100 * N + 90] = 1.;
        assert!(residual(&reference, &fixed, bounds).is_none());
        for x in 32..40 {
            reference[27 * N + x] = 1.;
        }
        let result = residual(&reference, &fixed, bounds).unwrap();
        assert!((result.bounds[1] * 0.64 - 27.).abs() < 1e-4);
        assert!((result.bounds[3] * 0.64 - 28.).abs() < 1e-4);
    }
}
