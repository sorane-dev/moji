//! Alternative shortlists at the same per-slot budget. Neither the identity of
//! the target nor any held-out component is passed to the scoring functions.
use super::*;
use retrieve::{cropped, partial, smooth};

#[derive(Deserialize)]
pub(crate) struct Plan {
    // The first search and legacy single-stroke proposals are frozen.
    retained: Vec<usize>,
    // The previous additional list determines the budget and cache hits.
    previous: Vec<usize>,
}

pub(super) struct Query<'a> {
    pub old: &'a Shape,
    pub source: &'a ShapeView,
    pub role: &'a str,
    pub reference: &'a [f32],
    pub fixed: &'a [f32],
    pub own: &'a [f32],
}

// Reduce the weight of pixels better explained by either fixed component.
// Retain ink that neither explains, even on the edge of the current shape.
fn isolate(reference: &[f32], own: &[f32], fixed: &[f32], bounds: Bounds) -> Vec<f32> {
    let other = edt_2d(&binary(fixed), N, N, true);
    let here = edt_2d(&binary(own), N, N, true);
    let [l, t, r, b] = bounds.map(|x| x * 0.64);
    let mut out = vec![0.; N * N];
    for (k, &v) in reference.iter().enumerate() {
        let (x, y) = ((k % N) as f32, (k / N) as f32);
        if v < 0.4 || x < l - 11. || x > r + 11. || y < t - 11. || y > b + 11. {
            continue;
        }
        let diff = other[k] - here[k];
        let share = (0.5 + diff / 6.).clamp(0., 1.);
        let unexplained = ((other[k] - 2.) / 4.).clamp(0., 1.);
        out[k] = v * share.max(unexplained);
    }
    out
}

fn normalized(ink: &[f32]) -> Option<Thumb> {
    // Use the central 98% of projected mass to reject detached fringe pixels.
    let mut cols = [0.; N];
    let mut rows = [0.; N];
    for (k, &v) in ink.iter().enumerate() {
        rows[k / N] += v;
        cols[k % N] += v;
    }
    let total = cols.iter().sum::<f32>();
    if total < 12. {
        return None;
    }
    let edge = |hist: &[f32]| {
        let mut sum = 0.;
        hist.iter()
            .position(|v| {
                sum += v;
                sum > total * 0.01
            })
            .unwrap()
    };
    let (x, y) = (edge(&cols), edge(&rows));
    cols.reverse();
    rows.reverse();
    let b = [x, y, N - edge(&cols), N - edge(&rows)].map(|p| p as f32 / 0.64);
    Some(thumb(ink, b))
}

impl Query<'_> {
    pub(super) fn rank<'a>(&self, catalog: &'a [Donor], plan: &Plan) -> (Value, Vec<Choice<'a>>) {
        let budget = plan.previous.len();
        if budget == 0 {
            return (json!({"pooled":[],"wide":[],"owned":[]}), vec![]);
        }
        let old = self.old;
        let raw = smooth(&self.source.thumb);
        let trim = cropped(self.reference, self.fixed, old.bounds).unwrap_or(raw);
        let ink = isolate(self.reference, self.own, self.fixed, old.bounds);
        let isolated = normalized(&ink).unwrap_or(self.source.thumb);
        let soft = smooth(&isolated);
        let mut rows = Vec::new();
        for d in catalog.iter().filter(|d| {
            d.sample.eligible && d.sample.role == self.role && !plan.retained.contains(&d.index)
        }) {
            if map(d, old.bounds).is_none() && map(d, self.source.bounds).is_none() {
                continue;
            }
            let delta = d.shape.strokes.len().abs_diff(old.strokes.len());
            let original = similarity(&old.thumb, &d.shape.thumb);
            let first = partial(&raw, &d.shape.soft);
            let second = partial(&trim, &d.shape.soft);
            let baseline = 0.80 * second.max(first) + 0.10 * second.min(first) + 0.10 * original;
            let owned = 0.65 * partial(&soft, &d.shape.soft)
                + 0.20 * similarity(&isolated, &d.shape.thumb)
                + 0.15 * baseline;
            rows.push((d, delta, [baseline, baseline, owned]));
        }
        let mut orders = json!({});
        let mut uncached = BTreeMap::new();
        for (j, method) in ["pooled", "wide", "owned"].iter().enumerate() {
            rows.sort_unstable_by(|a, b| b.2[j].total_cmp(&a.2[j]).then(a.0.index.cmp(&b.0.index)));
            let mut bases = BTreeSet::new();
            let mut list = Vec::with_capacity(budget);
            for &(donor, delta, _) in &rows {
                if j == 0 && delta > 1 {
                    continue;
                }
                let base = donor.sample.name.split(['-', '@']).next().unwrap();
                if !bases.insert(base) {
                    continue;
                }
                list.push(donor.index);
                if !plan.previous.contains(&donor.index) {
                    uncached.entry(donor.index).or_insert(Choice {
                        donor,
                        wide_only: false,
                        paths: vec!["probe"],
                    });
                }
                if list.len() == budget {
                    break;
                }
            }
            // Sparse roles may have fewer distinct families than the old
            // separate frequency bands. Reuse old placements for the balance.
            for &idx in &plan.previous {
                if list.len() == budget {
                    break;
                }
                if !list.contains(&idx) {
                    list.push(idx)
                }
            }
            orders[*method] = json!(list);
        }
        (orders, uncached.into_values().collect())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fixed_ink_is_discounted_without_erasing_missing_strokes() {
        let at = |x| 40 * N + x;
        let mut own = vec![0.; N * N];
        let mut fixed = own.clone();
        let mut source = own.clone();
        own[at(36)] = 1.;
        fixed[at(48)] = 1.;
        for x in [10, 26, 36, 42, 47, 48] {
            source[at(x)] = 1.;
        }
        let out = isolate(&source, &own, &fixed, [50., 50., 75., 90.]);
        assert_eq!(out[at(10)], 0.);
        assert_eq!(out[at(26)], 1.);
        assert_eq!(out[at(36)], 1.);
        assert_eq!(out[at(42)], 1.);
        assert_eq!(out[at(47)], 0.);
        assert_eq!(out[at(48)], 0.);
    }

    #[test]
    fn overlap_splits_evidence_and_crop_rejects_sparse_edges() {
        let mut mask = vec![0.; N * N];
        assert!(normalized(&mask).is_none());
        for y in 40..60 {
            for x in 20..30 {
                mask[y * N + x] = 1.;
            }
        }
        let half = isolate(&mask, &mask, &mask, [0., 0., 200., 200.]);
        assert_eq!(half[45 * N + 24], 0.5);
        let expected = normalized(&mask).unwrap();
        mask[90 * N + 90] = 1.;
        assert_eq!(normalized(&mask).unwrap(), expected);
    }
}
