//! Retrieve additional placements without changing the fit or acceptance rules.
//! Supply the existing trial indices so both methods spend their budget on new
//! candidates. No expected component, damaged slot or kind of edit is supplied.
use super::*;

const LIMIT: usize = 4;

// Tolerate small positional differences within each normalized component.
pub(crate) fn smooth(src: &Thumb) -> Thumb {
    let mut dest = [0.; SIDE * SIDE];
    for (k, v) in dest.iter_mut().enumerate() {
        let x = k % SIDE;
        let y = k / SIDE;
        for row in y.saturating_sub(1)..=(y + 1).min(SIDE - 1) {
            for col in x.saturating_sub(1)..=(x + 1).min(SIDE - 1) {
                let weight = if row == y { 2. } else { 1. } * if col == x { 2. } else { 1. };
                *v += src[row * SIDE + col] * weight;
            }
        }
    }
    let norm = dest.iter().map(|v| v * v).sum::<f32>().sqrt().max(1e-6);
    dest.map(|x| x / norm)
}

// Divide into sixteen tiles. A single local mismatch (e.g. a missing mark)
// contributes only a quarter of its squared distance. Keep a cost even there.
pub(super) fn partial(a: &Thumb, b: &Thumb) -> f32 {
    let mut errors = [0.; 16];
    for (k, (&x, &y)) in a.iter().zip(b).enumerate() {
        let i = (k / SIDE / 5) * 4 + (k % SIDE / 5);
        errors[i] += (x - y) * (x - y);
    }
    let largest = errors.iter().copied().fold(0., f32::max);
    1. - 0.5 * (errors.iter().sum::<f32>() - 0.75 * largest)
}

// Avoid letting a few pixels left behind at the neighboring component's edge
// stretch the crop. This second view is used only to retrieve, never to fit.
pub(super) fn cropped(reference: &[f32], fixed: &[f32], old: Bounds) -> Option<Thumb> {
    let [l, t, r, b] = old.map(|x| x * 0.64);
    let dist = edt_2d(&binary(fixed), N, N, true);
    let mut ink = vec![0.; N * N];
    let mut cols = [0usize; N];
    let mut rows = [0usize; N];
    for (i, &v) in reference.iter().enumerate() {
        let (x, y) = (i % N, i / N);
        if v >= 0.4
            && dist[i] >= 2.
            && (l - 11. ..=r + 11.).contains(&(x as f32))
            && (t - 11. ..=b + 11.).contains(&(y as f32))
        {
            ink[i] = v;
            rows[y] += 1;
            cols[x] += 1;
        }
    }
    let n = rows.iter().sum::<usize>();
    if n < 12 {
        return None;
    }
    let edge = |hist: &[usize]| {
        let mut sum = 0;
        hist.iter()
            .position(|&count| {
                sum += count;
                sum > n / 100
            })
            .unwrap()
    };
    let (x, y) = (edge(&cols), edge(&rows));
    cols.reverse();
    rows.reverse();
    let bounds = [x, y, N - edge(&cols), N - edge(&rows)].map(|x| x as f32 / 0.64);
    Some(smooth(&thumb(&ink, bounds)))
}

pub(super) fn additional<'a>(
    catalog: &'a [Donor],
    role: &str,
    old: &Shape,
    source: &Thumb,
    fixed: &[f32],
    reference: &[f32],
    seen: &[usize],
) -> Vec<Choice<'a>> {
    let alt = cropped(reference, fixed, old.bounds);
    let residual = smooth(source);
    let mut found = BTreeMap::<usize, Choice>::new();
    // The two frequency bands never compete for retrieval slots. Each
    // comparison can be reconstructed from the per-trial path lists.
    let mut groups: [Vec<_>; 6] = std::array::from_fn(|_| Vec::new());
    for d in catalog.iter().filter(|d| d.sample.role == role) {
        let delta = d.shape.strokes.len() as isize - old.strokes.len() as isize;
        if delta.abs() > 1 || seen.contains(&d.index) {
            continue;
        }
        let original = similarity(&old.thumb, &d.shape.thumb);
        let plain = 0.75 * similarity(source, &d.shape.thumb) + 0.25 * original;
        let first = partial(&residual, &d.shape.soft);
        let second = alt.as_ref().map_or(first, |a| partial(a, &d.shape.soft));
        let local = 0.80 * second.max(first) + 0.10 * second.min(first) + 0.10 * original;
        let group = (delta + 1) as usize + if d.sample.support < 10 { 3 } else { 0 };
        groups[group].push((d, [plain, local]));
    }
    for (i, group) in groups.iter_mut().enumerate() {
        let paths = if i < 3 {
            ["deeper", "partial"]
        } else {
            ["rare", "rare_partial"]
        };
        for (j, path) in paths.into_iter().enumerate() {
            group
                .sort_unstable_by(|a, b| b.1[j].total_cmp(&a.1[j]).then(a.0.index.cmp(&b.0.index)));
            let mut bases = BTreeSet::new();
            for &(donor, scores) in group.iter() {
                if scores[j] < 0.30 {
                    break;
                }
                if !bases.insert(donor.sample.name.split(['-', '@']).next().unwrap()) {
                    continue;
                }
                found
                    .entry(donor.index)
                    .or_insert_with(|| Choice {
                        donor,
                        wide_only: false,
                        paths: vec![],
                    })
                    .paths
                    .push(path);
                if bases.len() == LIMIT {
                    break;
                }
            }
        }
    }
    found.into_values().collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn soft_view_tolerates_small_shifts_only() {
        let dot = |i: usize| {
            let mut m = [0.; SIDE * SIDE];
            m[i] = 1.;
            smooth(&m)
        };
        let a = dot(22);
        assert!((similarity(&a, &a) - 1.).abs() < 1e-5);
        assert!(similarity(&a, &dot(23)) > 0.5);
        assert_eq!(similarity(&a, &dot(35)), 0.);
    }

    #[test]
    fn prefer_one_local_mismatch_to_equal_distributed_error() {
        let mut a = [0.; SIDE * SIDE];
        let mut near = a;
        let mut far = a;
        a[0] = 1.;
        near[1] = 1.;
        far[16] = 1.;
        assert_eq!(similarity(&a, &near), similarity(&a, &far));
        assert!(partial(&a, &near) > partial(&a, &far));
        assert!(partial(&a, &near) < partial(&a, &a));
    }

    #[test]
    fn alternative_bounds_ignore_sparse_border_pixels() {
        let mut ink = vec![0.; N * N];
        let fixed = ink.clone();
        for y in 50..70 {
            for x in 45..60 {
                ink[y * N + x] = 1.;
            }
        }
        let b = transfer::bounds(&ink).unwrap();
        let clean = cropped(&ink, &fixed, b).unwrap();
        ink[41 * N + 40] = 1.;
        assert_eq!(cropped(&ink, &fixed, b).unwrap(), clean);
        assert!(cropped(&ink, &ink, b).is_none());
    }
}
