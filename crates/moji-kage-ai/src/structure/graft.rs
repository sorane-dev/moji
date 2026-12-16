//! Reconcile an old definition with the *structure* of a recovered program.
//! A disagreement is evidence for a draft, never a reason to publish a fix.
//! A single-stroke edit can touch only a literal root entry. A larger draft
//! replaces one of the inferred regions and keeps every other entry verbatim.
//! Shared part definitions, modifiers, and transforms are never edited here.
use super::{Trial, spacing::Spacing};
use moji_kage_format::{
    ExpandResult,
    doc::{KageEntry, KageGlyph, KageStroke, StrokeKind, parse_kage_doc},
};
use serde::Serialize;
use std::collections::BTreeSet;

#[derive(Debug, Clone, Serialize)]
pub struct Graft {
    pub kind: &'static str,
    /// Zero-based indices of literal entries in the original string.
    pub remove: Vec<usize>,
    /// Indices into the expanded, locally fitted explanation.
    pub witness: Vec<usize>,
    /// Replacement enters at the first removed entry.
    pub insert: String,
    pub kage: String,
}

fn apply(old: &[&str], entries: &[usize], insert: &str) -> Option<String> {
    if insert.is_empty()
        || entries.is_empty()
        || !entries.windows(2).all(|p| p[0] < p[1])
        || *entries.last()? >= old.len()
    {
        return None;
    }
    let mut next = Vec::new();
    for (i, &s) in old.iter().enumerate() {
        if i == entries[0] {
            next.push(insert);
        }
        if entries.binary_search(&i).is_err() {
            next.push(s);
        }
    }
    Some(next.join("$"))
}

#[derive(Clone, Copy)]
struct Sample(f32, f32);

fn measure(t: &KageStroke) -> [Sample; 9] {
    // Bezier interpolation for the two elementary curved primitives.
    // Elbows retain their corners for the distance estimate.
    let p = &t.points;
    std::array::from_fn(|i| {
        let u = i as f32 / 8.;
        let v = 1. - u;
        let mix = |a: &[f32], b: &[f32]| a.iter().zip(b).map(|(x, y)| x * y).sum::<f32>();
        let point = |axis: fn(&moji_kage_format::doc::Point) -> f32| {
            let mut a = [0.; 4];
            for (x, k) in a.iter_mut().zip(p) {
                *x = axis(k)
            }
            match t.kind {
                StrokeKind::Curve => mix(&a, &[v * v, 2. * u * v, u * u]),
                StrokeKind::Cubic => {
                    mix(&a, &[v * v * v, 3. * u * v * v, 3. * v * u * u, u * u * u])
                }
                _ => {
                    let step = u * (p.len() - 1) as f32;
                    let k = (step as usize).min(p.len() - 2);
                    a[k] + (a[k + 1] - a[k]) * (step - k as f32)
                }
            }
        };
        Sample(point(|p| p.x), point(|p| p.y))
    })
}

fn distance(a: &[Sample; 9], b: &[Sample; 9]) -> f32 {
    a.iter()
        .zip(b)
        .map(|(x, y)| (x.0 - y.0).powi(2) + (x.1 - y.1).powi(2))
        .sum::<f32>()
        / 9.
}

fn closest(a: &[Sample; 9], b: &[Sample; 9]) -> f32 {
    a.iter()
        .map(|x| {
            b.iter()
                .map(|y| (x.0 - y.0).powi(2) + (x.1 - y.1).powi(2))
                .fold(f32::MAX, f32::min)
        })
        .sum::<f32>()
        / 9.
}

/// Correlate missing or damaged strokes with independently retrieved parts.
/// This never looks at the component names of the original in order to select
/// a match. Unresolved source references, ambiguous transforms and unsupported
/// documents yield no drafts.
pub fn propose(raw: &str, e: &ExpandResult, trial: &Trial, copy: &Spacing) -> Vec<Graft> {
    let mut edits = vec![];
    let Ok(doc) = parse_kage_doc(raw) else {
        return edits;
    };
    let Ok(fit) = parse_kage_doc(&copy.kage) else {
        return edits;
    };
    let old: Vec<_> = raw.split('$').collect();
    let n = trial.draft.parts.len();
    let m = copy.origin.len();
    if n != 2
        || old.len() != doc.entries.len()
        || e.strokes.len() != e.source_entry_indices.len()
        || e.truncated_depth
        || e.used_box_transform
        || !e.cycle_refs.is_empty()
        || !e.missing_refs.is_empty()
        || !(2..=72).contains(&m)
        || !(2..=96).contains(&e.strokes.len())
        || fit.entries.len() != m
        || copy.origin.iter().any(|&i| i >= n)
        || doc
            .entries
            .iter()
            .any(|q| matches!(q, KageEntry::Transform(_)))
    {
        return edits;
    }
    let stroke: Vec<_> = fit
        .entries
        .iter()
        .filter_map(|q| match q {
            KageEntry::Stroke(s) => Some(s),
            _ => None,
        })
        .collect();
    if stroke.len() != m {
        return edits;
    }
    let model: Vec<_> = stroke.iter().map(|q| measure(q)).collect();
    let actual: Vec<_> = e
        .strokes
        .iter()
        .map(|s| measure(&KageStroke::from_expanded_stroke(s)))
        .collect();
    let mut seen = BTreeSet::from([raw.to_string(), copy.kage.clone(), trial.kage.clone()]);
    let mut add = |kind: &'static str, remove: Vec<usize>, witness: Vec<usize>, insert: String| {
        if let Some(kage) = apply(&old, &remove, &insert)
            && seen.insert(kage.clone())
        {
            edits.push(Graft {
                kind,
                remove,
                witness,
                insert,
                kage,
            });
        }
    };
    let mut partition = vec![BTreeSet::new(); old.len()];
    let mut directed = Vec::new();
    for (k, u) in actual.iter().enumerate() {
        let src = e.source_entry_indices[k];
        if src >= old.len() {
            return vec![];
        }
        let mut d = [f32::MAX; 2];
        for (j, v) in model.iter().enumerate() {
            let dist = distance(u, v);
            let w = copy.origin[j];
            d[w] = d[w].min(0.8 * closest(u, v) + 0.2 * dist.min(35. * 35.));
            if dist <= 10. * 10. {
                directed.push((dist, k, j))
            }
        }
        partition[src].insert(usize::from(d[1] < d[0]));
    }
    // Only whole, unambiguous root entries may change region.
    if partition.iter().all(|q| q.len() == 1) {
        for side in 0..n {
            let remove: Vec<_> = partition
                .iter()
                .enumerate()
                .filter_map(|(i, p)| p.contains(&side).then_some(i))
                .collect();
            let witness: Vec<_> = copy
                .origin
                .iter()
                .enumerate()
                .filter_map(|(i, &a)| (a == side).then_some(i))
                .collect();
            if remove.is_empty()
                || remove.len() == old.len()
                || witness.is_empty()
                || witness.len() == m
            {
                continue;
            }
            if let Some(line) = trial.kage.split('$').nth(side) {
                add(
                    "part_reference",
                    remove.clone(),
                    witness.clone(),
                    line.to_string(),
                );
            }
            let block = KageGlyph {
                entries: witness.iter().map(|&i| fit.entries[i].clone()).collect(),
            };
            add("part_copy", remove, witness, block.to_kage_string());
        }
    }
    directed.sort_by(|a, b| a.0.total_cmp(&b.0));
    let mut used = [BTreeSet::new(), BTreeSet::new()];
    for (err, k, j) in directed {
        let i = e.source_entry_indices[k];
        let KageEntry::Stroke(s) = &doc.entries[i] else {
            continue;
        };
        let t = stroke[j];
        if t.kind != s.kind
            || s.narrow
            || t.narrow
            || s.head >= 100
            || s.tail >= 100
            || t.head >= 100
            || t.tail >= 100
            || used[0].contains(&i)
            || used[1].contains(&j)
        {
            continue;
        }
        used[0].insert(i);
        used[1].insert(j);
        let mut change = |key: &'static str, q: KageStroke| {
            if q != *s {
                add(
                    key,
                    vec![i],
                    vec![j],
                    KageGlyph {
                        entries: vec![KageEntry::Stroke(q)],
                    }
                    .to_kage_string(),
                );
            }
        };
        if err <= 36. {
            if s.head != t.head || s.tail != t.tail {
                let mut trial = s.clone();
                trial.head = t.head;
                trial.tail = t.tail;
                change("role", trial)
            }
            // Transfer one terminal's position along the stem. Restrict
            // movement so the rest of this primitive is undisturbed.
            if s.kind == StrokeKind::Straight {
                for vert in [false, true] {
                    let coord = |p: &moji_kage_format::doc::Point| if vert { p.y } else { p.x };
                    let first = |q: &KageStroke| coord(&q.points[0]);
                    let last = |q: &KageStroke| coord(&q.points[1]);
                    if (first(s) - last(s)).abs() < 6. || (first(t) - last(t)).abs() < 6. {
                        continue;
                    }
                    let cross = |p: &moji_kage_format::doc::Point| if vert { p.x } else { p.y };
                    if (cross(&s.points[0]) - cross(&s.points[1])).abs() > 0.0001
                        || (cross(&t.points[0]) - cross(&t.points[1])).abs() > 0.001
                    {
                        continue;
                    }
                    for at in [0, 1] {
                        let delta = coord(&t.points[at]) - coord(&s.points[at]);
                        if delta.abs() < 0.24 {
                            continue;
                        }
                        let delta = (delta * 2.).round().clamp(-3., 3.) * 0.5;
                        let mut trial = s.clone();
                        let p = &mut trial.points[at];
                        if vert {
                            p.y += delta
                        } else {
                            p.x += delta
                        }
                        change("along", trial);
                    }
                }
            }
        }
        if err >= 0.03 || s.head != t.head || s.tail != t.tail {
            change("stroke", t.clone());
        }
    }
    edits
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::structure::{Draft, Fit, Placement};
    use moji_kage_format::{MemoryGlyphStore, expand_kage};
    fn source() -> (MemoryGlyphStore, Trial, Spacing) {
        let mut store = MemoryGlyphStore::new();
        let left = "1:0:0:8:20:88:20$1:0:0:30:35:30:190";
        let right = "1:2:2:110:40:177:40$1:12:13:110:40:110:180";
        store.insert("u4e00", left);
        store.insert("u4e01", right);
        let parts = ["u4e00", "u4e01"]
            .map(|s| Placement {
                name: s.into(),
                rect: [0, 0, 200, 200],
            })
            .to_vec();
        let draft = Draft {
            id: "match".into(),
            parts,
            confidence: 0.9,
        };
        let fitted = Fit {
            iou: 0.9,
            likeness: 0.91,
        };
        let trial = Trial {
            kage: draft.kage().unwrap(),
            draft,
            initial: fitted,
            fitted,
            renders: 1,
        };
        let copy = Spacing {
            kage: format!("{left}${right}"),
            origin: vec![0, 0, 1, 1],
            fitted,
            maximum_shift: 0.,
            paper_loss: 0.,
            renders: 1,
        };
        (store, trial, copy)
    }
    #[test]
    fn repairs_one_literal_and_preserves_reference_verbatim() {
        let (store, t, c) = source();
        let old = "99:0:0:0:0:200:200:u4e00$1:0:0:111:40:177:40$1:12:13:110:40:110:180";
        let e = expand_kage(&store, old, 12);
        let v = propose(old, &e, &t, &c);
        let role = v.iter().find(|p| p.kind == "role").unwrap();
        assert_eq!(role.remove, [1]);
        assert_eq!(role.witness, [2]);
        assert_eq!(role.kage, old.replace("1:0:0:111", "1:2:2:111"));
        let stretch = v.iter().find(|p| p.kind == "along").unwrap();
        assert_eq!(stretch.kage, old.replace(":111:", ":110:"));
        assert!(v.iter().all(|p| p.remove != [0] || p.kind == "part_copy"));
        let bad = expand_kage(&store, "99:0:0:0:0:200:200:u4e02", 12);
        assert!(propose(old, &bad, &t, &c).is_empty());
    }
    #[test]
    fn root_substitution_is_scoped_and_replayable() {
        let (store, t, c) = source();
        let old = "1:0:0:10:20:86:20$1:0:0:111:40:177:40$1:0:0:30:37:30:189$1:12:13:110:40:110:180";
        let e = expand_kage(&store, old, 12);
        let v = propose(old, &e, &t, &c);
        let block = v
            .iter()
            .find(|p| p.kind == "part_reference" && p.remove == [0, 2])
            .unwrap();
        assert_eq!(block.witness, [0, 1]);
        assert_eq!(
            block.kage,
            "99:0:0:0:0:200:200:u4e00$1:0:0:111:40:177:40$1:12:13:110:40:110:180"
        );
        assert_eq!(expand_kage(&store, &block.kage, 12).strokes.len(), 4);
        let old = old.split('$').collect::<Vec<_>>();
        for patch in v {
            assert_eq!(apply(&old, &patch.remove, &patch.insert), Some(patch.kage));
        }
        assert!(apply(&old, &[2, 1], "x").is_none());
        assert!(apply(&old, &[1, 1], "x").is_none());
        assert!(apply(&old, &[9], "x").is_none());
    }
}
