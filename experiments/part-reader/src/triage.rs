//! Rank *which side to inspect* in the first automatic proposal. Never
//! use a component id as a feature, let a second variant vote as a new
//! class, or replace a definition on the strength of this score alone.
use super::{Check, Readout, base};
use serde::{Deserialize, Serialize};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Model {
    version: u32,
    coef: [f64; 16],
    intercept: f64,
    cut: f64,
}

#[derive(Serialize)]
pub struct Inspection {
    /// Logits for ordering a proof queue. These are not confidence levels.
    pub priority: [f64; 2],
    /// Use the frozen development-set threshold, separately on each side.
    pub check: [bool; 2],
}

fn features(row: &Readout, j: usize) -> Option<[f64; 16]> {
    let (first, others) = row.trials.split_first()?;
    let selected = &first.draft.parts.get(j)?.name;
    let hits = row.parts.get(j)?;
    let item = hits.iter().find(|c| &c.placement.name == selected)?;
    let mut best = [[f64::NEG_INFINITY; 3]; 2];
    let mut count = 0u32;
    let mut role = 0u32;
    for c in hits {
        let rival = c.scalar != item.scalar;
        if !rival {
            role = role.max(c.role);
            count += 1;
        }
        let peak = &mut best[usize::from(rival)];
        for (value, score) in peak.iter_mut().zip([c.neural, c.shape, c.score]) {
            *value = value.max(f64::from(score));
        }
    }
    let [nn, shape, score] = best[0];
    let [a, b, c] = std::array::from_fn(|i| {
        let other = best[1][i];
        let gap = if other.is_finite() {
            best[0][i] - other
        } else {
            best[0][i]
        };
        gap.clamp(-0.3, 0.3)
    });
    let mut runner: Option<f64> = None;
    for t in others {
        if base(&t.draft.parts.get(j)?.name)? != item.scalar {
            runner = Some(runner.map_or(t.fitted.likeness, |x| x.max(t.fitted.likeness)));
        }
    }
    let lead = first.fitted.likeness;
    let h = f64::from(row.horizontal);
    let role = f64::from(role);
    let total = f64::from(item.total);
    Some([
        nn,
        shape,
        score,
        a,
        b,
        c,
        role.ln_1p(),
        total.ln_1p(),
        (role + 0.25) / (total + 1.),
        f64::from(count.min(8)),
        (if row.axis == 0 { 1.0 - h } else { h }).min(0.5),
        first.fitted.iou,
        lead,
        lead - first.initial.likeness,
        if runner.is_some() { 1. } else { 0. },
        runner.map_or(0.12, |s| (lead - s).clamp(-0.12, 0.12)),
    ])
}

impl Model {
    pub(crate) fn load() -> Check<Self> {
        let m: Self = serde_json::from_slice(include_bytes!("triage.json"))
            .map_err(|_| "invalid inspection model".to_owned())?;
        if m.version != 1 {
            return Err("unknown inspection model".into());
        }
        Ok(m)
    }

    pub(crate) fn inspect(&self, row: &Readout) -> Option<Inspection> {
        let priority = [features(row, 0)?, features(row, 1)?].map(|x| {
            self.intercept
                + x.into_iter()
                    .zip(self.coef)
                    .map(|(v, w)| v * w)
                    .sum::<f64>()
        });
        Some(Inspection {
            priority,
            check: priority.map(|v| v >= self.cut),
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{Candidate, Draft, Placement, Trial};
    use moji_kage_ai::structure::Fit;

    #[test]
    fn another_form_of_the_same_component_is_not_a_rival() {
        let hit = |name: &str, score: f32| Candidate {
            scalar: base(name).unwrap(),
            placement: Placement {
                name: name.to_owned(),
                rect: [10, 10, 110, 190],
            },
            score,
            neural: score,
            shape: score,
            role: 3,
            total: 10,
        };
        let a = hit("u624c-01", 0.75);
        let b = hit("u624c-01-var-001", 0.875);
        let c = hit("u624d", 0.625);
        let trial = |v: &Candidate, likeness: f64| {
            let fitted = Fit { likeness, iou: 0.7 };
            Trial {
                draft: Draft {
                    id: "trial".into(),
                    parts: vec![v.placement.clone(), c.placement.clone()],
                    confidence: 0.9,
                },
                initial: fitted,
                fitted,
                kage: String::new(),
                renders: 1,
            }
        };
        let mut r = Readout {
            axis: 0,
            horizontal: 0.75,
            regions: [[0; 4]; 2],
            ink: Vec::new(),
            parts: [vec![a.clone(), b.clone(), c.clone()], vec![c.clone()]],
            trials: vec![trial(&a, 0.75), trial(&b, 0.875)],
            inspection: None,
            recovery: None,
            contact: None,
        };
        let x = features(&r, 0).unwrap();
        assert_eq!(
            [x[0], x[3], x[9], x[10], x[14], x[15]],
            [0.875, 0.25, 2., 0.25, 0., 0.12]
        );
        r.trials.push(trial(&c, 0.8125));
        let x = features(&r, 0).unwrap();
        assert_eq!([x[14], x[15]], [1., -0.0625]);
        let m = Model::load().unwrap();
        assert!(
            m.inspect(&r)
                .unwrap()
                .priority
                .iter()
                .all(|x| x.is_finite())
        );
        r.trials.clear();
        assert!(m.inspect(&r).is_none());
    }
}
