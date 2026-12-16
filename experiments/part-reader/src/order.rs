//! Two conditional logit models fitted only on the training split.
//! Pick the component first, then a position-specific form of that
//! component. A label with many identical variants must not get multiple
//! votes. No score here is a probability of correct identification.
use crate::{Check, lookup::Candidate};
use serde::Deserialize;
use std::collections::BTreeMap;

#[derive(Deserialize)]
pub struct Ordering {
    classes: [f64; 12],
    roles: [f64; 15],
}

fn evaluate<const N: usize>(w: [f64; N], x: [f64; N]) -> f64 {
    w.iter().zip(x).map(|(a, b)| a * b).sum()
}
fn features(v: &Candidate, slot: usize) -> [f64; 15] {
    let [x, y, r, b] = v.placement.rect.map(f64::from);
    let dx = (x.abs() + (r - 200.).abs()) / 200.;
    let dy = (y.abs() + (b - 200.).abs()) / 200.;
    let oversize = ((r - x) / 200. - 1.).max(0.) + ((b - y) / 200. - 1.).max(0.);
    let role = v.placement.name.split_once('-').map_or("", |(_, s)| s);
    let expected = role.split('-').next() == Some(["01", "02", "03", "04"][slot]);
    let flag = |yes: bool| if yes { 1.0 } else { 0.0 };
    let count = f64::from(v.role);
    [
        v.neural.into(),
        v.shape.into(),
        v.score.into(),
        dx,
        dy,
        oversize,
        count.ln_1p(),
        (count + 0.3) / (f64::from(v.total) + 1.2),
        flag(v.role > 0),
        flag(expected),
        flag(matches!(role, "j" | "jn")),
        flag(role.is_empty()),
        flag(role.contains("var-")),
        flag(slot == 3 && matches!(role, "07" | "08")),
        flag(role == "jn"),
    ]
}
impl Ordering {
    pub fn load() -> Check<Self> {
        serde_json::from_slice(include_bytes!("order.json"))
            .map_err(|_| "invalid role model".to_owned())
    }

    pub fn apply(&self, items: &mut [Candidate], slot: usize) {
        let mut groups = BTreeMap::<u32, Vec<(usize, [f64; 15])>>::new();
        for (i, v) in items.iter().enumerate() {
            groups
                .entry(v.scalar)
                .or_default()
                .push((i, features(v, slot)));
        }
        let mut priorities = vec![(0., 0.); items.len()];
        for group in groups.into_values() {
            let max = |j: usize| {
                group
                    .iter()
                    .map(|(_, v)| v[j])
                    .fold(f64::NEG_INFINITY, f64::max)
            };
            let min = |j: usize| {
                group
                    .iter()
                    .map(|(_, v)| v[j])
                    .fold(f64::INFINITY, f64::min)
            };
            let used = f64::from(items[group[0].0].total);
            let cls = evaluate(
                self.classes,
                [
                    max(0),
                    max(1),
                    max(2),
                    min(3),
                    min(4),
                    used.ln_1p(),
                    if used > 0. { 1. } else { 0. },
                    max(6),
                    max(7),
                    max(9),
                    max(10),
                    (group.len() as f64).ln_1p(),
                ],
            );
            let best = group
                .iter()
                .map(|(_, v)| evaluate(self.roles, *v))
                .fold(f64::NEG_INFINITY, f64::max);
            for (i, row) in group {
                let excess = evaluate(self.roles, row) - best;
                priorities[i] = (cls + excess, cls);
            }
        }
        let mut ids: Vec<_> = (0..items.len()).collect();
        ids.sort_by(|&a, &b| {
            priorities[b]
                .0
                .total_cmp(&priorities[a].0)
                .then_with(|| priorities[b].1.total_cmp(&priorities[a].1))
        });
        let old = items.to_vec();
        for (item, i) in items.iter_mut().zip(ids) {
            item.clone_from(&old[i]);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_ai::structure::Placement;
    #[test]
    fn choose_a_role_without_counting_identical_shapes_twice() {
        let sample = |name: &str, role: u32| Candidate {
            scalar: 0x725b,
            score: 0.9,
            shape: 0.87,
            neural: 0.96,
            role,
            total: 38,
            placement: Placement {
                name: name.into(),
                rect: [76, 0, 197, 200],
            },
        };
        let mut rows = [
            sample("u725b", 0),
            sample("u725b-j", 38),
            sample("u725b-var-001", 0),
        ];
        Ordering::load().unwrap().apply(&mut rows, 1);
        assert_eq!(rows[0].placement.name, "u725b-j");
    }
}
