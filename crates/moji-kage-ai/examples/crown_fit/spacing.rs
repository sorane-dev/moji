//! Locate spurious connections by matching ink regions, then move only the
//! component boxes involved. Input is a previously serialized draft.
use super::*;
use moji_glyph_io::{TargetGlyph, connected_components};
use std::collections::{BTreeMap, BTreeSet};

type Links = BTreeSet<(u32, u32)>;

pub(super) fn labels(ink: &[f32]) -> Vec<u32> {
    connected_components(&ink.iter().map(|v| *v >= 0.4).collect::<Vec<_>>(), 128, 128).0
}

// Keep the same threshold as landmarks::connectivity. A single rendered
// region joining three reference regions implies three conflicting pairs.
pub(super) fn conflicts(reference: &[u32], rendered: &[u32]) -> Links {
    conflicts_at(reference, rendered, 12)
}

pub(super) fn conflicts_at(reference: &[u32], rendered: &[u32], min_area: usize) -> Links {
    let mut hits = BTreeMap::<(u32, u32), usize>::new();
    for (&a, &b) in reference.iter().zip(rendered) {
        if a != 0 && b != 0 {
            *hits.entry((b, a)).or_default() += 1;
        }
    }
    let mut groups = BTreeMap::<u32, Vec<u32>>::new();
    let mut links = Links::new();
    for ((b, a), count) in hits {
        if count < min_area {
            continue;
        }
        let group = groups.entry(b).or_default();
        for &prev in group.iter() {
            links.insert((prev, a));
        }
        group.push(a);
    }
    links
}

fn acceptable(q: &QualityReport, old: &QualityReport) -> bool {
    q.connectivity.joins < old.connectivity.joins
        && q.connectivity.breaks <= old.connectivity.breaks
        && q.topology.new_counters <= old.topology.new_counters
        && q.topology.opened_counters <= old.topology.opened_counters
        && q.topology.missing_marks <= old.topology.missing_marks
        && q.iou + 0.035 >= old.iou
}

pub(super) fn refine(raw: &str, target: &TargetGlyph, store: &MemoryGlyphStore) -> Option<Value> {
    let glyph = parse_kage_doc(raw).ok()?;
    let expanded = expand_doc_glyph(&glyph, store, 12);
    if glyph.component_count() != glyph.entries.len()
        || expanded.truncated_depth
        || expanded.strokes.is_empty()
        || !expanded.missing_refs.is_empty()
    {
        return None;
    }
    let render = |g: &KageGlyph| {
        rasterize_doc_glyph(g, store, StyleParams::for_style(FontStyle::Mincho), 128)
    };
    let regions = labels(&target.features_128.ink);
    let original = evaluate_kage(target, &glyph, store, FontStyle::Mincho);
    let links = conflicts(&regions, &labels(&render(&glyph)));
    let parts: Vec<_> = glyph
        .entries
        .iter()
        .map(|e| {
            render(&KageGlyph {
                entries: vec![e.clone()],
            })
        })
        .collect();
    // For each involved region, infer its owner from the most overlapping
    // rendered part. This attribution is a diagnostic, not a character label.
    let extent = |region: u32| {
        let mut support = vec![0; parts.len()];
        let (mut x, mut y, mut n) = (0, 0, 0);
        for (k, &label) in regions.iter().enumerate() {
            if label != region {
                continue;
            }
            x += k % 128;
            y += k / 128;
            n += 1;
            for (count, mask) in support.iter_mut().zip(&parts) {
                *count += usize::from(mask[k] >= 0.4);
            }
        }
        let index = (0..support.len()).max_by_key(|i| support[*i]).unwrap();
        (index, x as f32 / n as f32, y as f32 / n as f32)
    };
    let mut best = (glyph.clone(), original.clone());
    let mut kinds = BTreeSet::new();
    let mut consider = |trial: KageGlyph| -> Option<()> {
        let candidate = parse_kage_doc(&trial.to_kage_string()).ok()?;
        let ink = render(&candidate);
        let next = conflicts(&regions, &labels(&ink));
        if next.len() >= links.len() || !next.is_subset(&links) {
            return Some(());
        }
        let q = moji_kage_ai::evaluate_rendered_128(target, &ink, 0, candidate.component_count());
        if acceptable(&q, &original)
            && (errors(&q) < errors(&best.1)
                || (errors(&q) == errors(&best.1) && q.iou > best.1.iou))
        {
            best = (candidate, q);
        }
        Some(())
    };
    for &(a, b) in &links {
        let (i, x1, y1) = extent(a);
        let (j, x2, y2) = extent(b);
        kinds.insert(if i == j {
            "inside"
        } else if i == 0 || j == 0 {
            "crown"
        } else {
            "siblings"
        });
        let horizontal = (x1 - x2).abs() > (y1 - y2).abs();
        let forward = if horizontal { x1 < x2 } else { y1 < y2 };
        let (first, second) = if forward { (i, j) } else { (j, i) };
        for delta in [2., 4., 7., 10.] {
            // For two adjacent parts try opening the seam from each side.
            // Within a single part allow expansion, never edit its strokes.
            for (left, right) in [(delta, 0.), (0., delta), (delta, delta)] {
                let mut trial = glyph.clone();
                for (idx, e) in trial.entries.iter_mut().enumerate() {
                    let KageEntry::Component(c) = e else {
                        return None;
                    };
                    let (lo, hi) = if horizontal {
                        (&mut c.x1, &mut c.x2)
                    } else {
                        (&mut c.y1, &mut c.y2)
                    };
                    if i == j && idx == i {
                        *lo -= left;
                        *hi += right;
                    } else if idx == first {
                        if first == 0 && !horizontal {
                            // The crown crossbar lies at 39/200.
                            *lo += left;
                            *hi -= left * 161. / 39.;
                        } else {
                            *hi -= left;
                        }
                    } else if idx == second {
                        *lo += right;
                    }
                }
                consider(trial)?;
            }
        }
    }
    let (g, q) = best;
    Some(json!({"before":original,"quality":q,"sources":kinds,
        "kage":g.to_kage_string(),"image":encode_ink_to_png_data_url(&render(&g),128,[26,35,32])}))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn a_new_link_cannot_replace_an_old_one() {
        let ids = |xs: &[u32]| xs.iter().flat_map(|&x| [x; 12]).collect::<Vec<_>>();
        let a = ids(&[1, 2, 3]);
        let old = conflicts(&a, &ids(&[1, 1, 2]));
        assert_eq!(old, Links::from([(1, 2)]));
        assert!(!conflicts(&a, &ids(&[1, 2, 2])).is_subset(&old));
        assert!(conflicts(&a, &a).is_empty());
        assert!(conflicts(&a[..23], &[1; 23]).is_empty());
    }
}
