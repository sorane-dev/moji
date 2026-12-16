//! A latent cut per side, coalescing duplicate component classes. The
//! partition predictor can be mistaken about ownership of e.g. a dot.
//! Sum support from all observed splits *before* comparing draft pairs.
//! Learned in scripts/inklab/kage_bench/parts_lab/pool.py.
use super::Reading;
use crate::{Candidate, Check, Placement, Reader, Trial};
use serde::{Deserialize, Serialize};
use std::{collections::BTreeMap, sync::OnceLock};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Evidence {
    version: u8,
    fit: String,
    coefficients: [f64; 30],
    intercept: f64,
    together: f64,
}

fn features(horizontal: f64, read: &Reading, j: usize, r: usize) -> [f64; 30] {
    let s = &read.parts[j][r];
    let other = &read.parts[1 - j][0];
    let [x, y, a, b] = s.placement.rect;
    let [_, _, w, h] = read.regions[j];
    let prob = if read.axis == 0 {
        horizontal
    } else {
        1. - horizontal
    };
    let delta = |key: fn(&Candidate) -> f32| {
        let rival = read.parts[j]
            .iter()
            .enumerate()
            .filter(|(i, _)| *i != r)
            .map(|(_, v)| f64::from(key(v)))
            .reduce(f64::max)
            .unwrap_or(0.);
        (f64::from(key(s)) - rival).clamp(-0.3, 0.3)
    };
    let flag = |test: bool| if test { 1. } else { 0. };
    let n = f64::from(s.total).ln_1p();
    let m = f64::from(s.neural);
    let u = f64::from(s.shape);
    let (p, q) = if read.axis == 0 { (w, h) } else { (h, w) };
    [
        prob,
        prob.min(0.5),
        read.axis as f64,
        j as f64,
        flag(read.method == "model"),
        flag(read.method == "seam"),
        flag(r == 0),
        r as f64,
        m,
        u,
        s.score.into(),
        delta(|t| t.neural),
        delta(|t| t.shape),
        delta(|t| t.score),
        other.neural.into(),
        other.shape.into(),
        other.score.into(),
        (0.5 - (read.mass - 0.5).abs()).max(0.),
        read.cut.min(0.08),
        flag(read.cut == 0.),
        p as f64 / 128.,
        q as f64 / 128.,
        f64::from(x.abs() + (a - 200).abs()) / 200.,
        f64::from(y.abs() + (b - 200).abs()) / 200.,
        n,
        flag(s.total > 0),
        flag(r == 0 && read.method == "model"),
        m * u,
        m.min(other.neural.into()),
        n * m,
    ]
}

#[derive(Serialize)]
pub struct ReadingPair {
    pub axis: usize,
    /// Log of summed weights. Differences rank pairs for one print only.
    pub support: f64,
    pub scalars: [u32; 2],
    pub entries: [usize; 2],
    pub methods: [&'static str; 2],
    pub seeds: [usize; 2],
    pub starts: [Placement; 2],
    pub trial: Option<Trial>,
}

#[derive(Clone, Copy)]
struct Observation<'a> {
    logit: f64,
    split: usize,
    candidate: &'a Candidate,
}

impl Evidence {
    fn get() -> Check<&'static Self> {
        static COEF: OnceLock<Check<Evidence>> = OnceLock::new();
        COEF.get_or_init(|| {
            let result: Self = serde_json::from_slice(include_bytes!("coherence.json"))
                .map_err(|_| "bad evidence record")?;
            if result.version != 1
                || result.fit.len() != 64
                || result.together < 1.
                || !result.together.is_finite()
            {
                return Err("bad split prior".into());
            }
            Ok(result)
        })
        .as_ref()
        .map_err(Clone::clone)
    }
    fn ordering(&self, horizontal: f32, predictions: &[Reading]) -> Vec<ReadingPair> {
        let mut lists = [[Vec::new(), Vec::new()], [Vec::new(), Vec::new()]];
        for (split, item) in predictions.iter().enumerate() {
            for (j, band) in item.parts.iter().enumerate() {
                for (r, candidate) in band.iter().enumerate() {
                    let x = features(f64::from(horizontal), item, j, r);
                    let logit = self.intercept
                        + self
                            .coefficients
                            .iter()
                            .zip(x)
                            .map(|(w, v)| w * v)
                            .sum::<f64>();
                    lists[item.axis][j].push(Observation {
                        logit,
                        split,
                        candidate,
                    })
                }
            }
        }
        let mut groups = BTreeMap::<_, Vec<_>>::new();
        let preference = self.together.ln();
        for (axis, [left, right]) in lists.iter().enumerate() {
            for a in left {
                for b in right {
                    let logit =
                        a.logit + b.logit + if a.split == b.split { preference } else { 0. };
                    groups
                        .entry((axis, [a.candidate.scalar, b.candidate.scalar]))
                        .or_default()
                        .push((logit, [a, b]));
                }
            }
        }
        let mut rank = Vec::with_capacity(groups.len());
        for ((axis, scalars), items) in groups {
            // Ties retain the first observation in input order.
            let &(peak, best) = items
                .iter()
                .rev()
                .max_by(|a, b| a.0.total_cmp(&b.0))
                .unwrap();
            let support = peak + items.iter().map(|it| (it.0 - peak).exp()).sum::<f64>().ln();
            rank.push(ReadingPair {
                axis,
                scalars,
                support,
                entries: best.map(|v| v.split),
                methods: best.map(|v| predictions[v.split].method),
                seeds: best.map(|v| predictions[v.split].seed),
                starts: best.map(|v| v.candidate.placement.clone()),
                trial: None,
            });
        }
        rank.sort_by(|a, b| b.support.total_cmp(&a.support));
        rank.truncate(5);
        rank
    }
}

impl Reader {
    /// Try several splits, then fit the first three pairs as normal KAGE
    /// drafts. The same class reached by several splits only gets one slot.
    /// Keep unusable proposals visible in the scores with a null trial.
    pub fn recover(&self, src: &[u8], skip: Option<u32>) -> Check<Vec<ReadingPair>> {
        let (horizontal, items) = self.divisions(src, skip)?;
        self.fit_readings(src, horizontal, &items, skip)
    }

    fn fit_readings(
        &self,
        src: &[u8],
        horizontal: f32,
        items: &[Reading],
        skip: Option<u32>,
    ) -> Check<Vec<ReadingPair>> {
        let mut result = Evidence::get()?.ordering(horizontal, items);
        for (rank, q) in result.iter_mut().take(3).enumerate() {
            if let Ok(mut trial) = self.refit(src, q.starts.to_vec(), skip) {
                trial.draft.id = format!("{}-pool-{rank}", if q.axis == 0 { "lr" } else { "tb" });
                q.trial = Some(trial);
            }
        }
        Ok(result)
    }

    /// The editing canvas has a single axis and a lossless paint mask.
    /// For a mixed reading initialise the brush from the first side.
    /// Never blend two masks or clip either rendered component with it.
    pub fn reread(
        &self,
        src: &[u8],
        axis: Option<usize>,
        skip: Option<u32>,
    ) -> Check<crate::Readout> {
        let (horizontal, mut items) = self.divisions(src, skip)?;
        if let Some(axis) = axis {
            items.retain(|m| m.axis == axis)
        }
        let mut pairs = self.fit_readings(src, horizontal, &items, skip)?;
        let first = pairs
            .iter()
            .find(|p| p.trial.is_some())
            .ok_or("組み直せる候補がありません。")?;
        let axis = first.axis;
        let first_cut = &items[first.entries[0]];
        let parts = std::array::from_fn(|j| {
            let mut values = Vec::<Candidate>::new();
            for pair in &pairs {
                if pair.axis != axis {
                    continue;
                }
                let slot = &items[pair.entries[j]];
                let found = slot.parts[j]
                    .iter()
                    .find(|v| v.scalar == pair.scalars[j])
                    .unwrap();
                if values
                    .iter()
                    .all(|v| v.placement.name != found.placement.name)
                {
                    values.push(found.clone())
                }
            }
            for v in &items[first.entries[j]].parts[j] {
                if values.iter().all(|w| v.placement.name != w.placement.name) {
                    values.push(v.clone())
                }
            }
            values
        });
        let regions = std::array::from_fn(|j| items[first.entries[j]].regions[j]);
        let mut trials = Vec::new();
        pairs.retain_mut(|p| {
            if p.axis == axis
                && let Some(t) = p.trial.take()
            {
                trials.push(t);
                true
            } else {
                false
            }
        });
        Ok(crate::Readout {
            axis,
            horizontal,
            regions,
            ink: first_cut.ink.clone(),
            parts,
            trials,
            inspection: None,
            contact: None,
            recovery: Some(pairs),
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn observation(a: u32, b: u32) -> Reading {
        let candidate = |scalar| Candidate {
            scalar,
            placement: Placement {
                name: format!("u{scalar:x}"),
                rect: [0, 0, 200, 200],
            },
            neural: 0.94,
            shape: 0.9,
            score: 0.91,
            total: 52,
            role: 44,
        };
        Reading {
            ink: Vec::new(),
            axis: 0,
            method: "rule",
            seed: 64,
            mass: 0.44,
            cut: 0.,
            regions: [[2, 3, 60, 123], [67, 1, 58, 122]],
            parts: [vec![candidate(a)], vec![candidate(b)]],
        }
    }

    #[test]
    fn prior_and_marginalisation_are_separate() {
        let model = Evidence::get().unwrap();
        let a = 0x4ebb;
        let b = 0x5fc4;
        let same = 0x540c;
        let alt = 0x53f8;
        let all = model.ordering(0.99, &[observation(a, same), observation(b, alt)]);
        assert_eq!(all.len(), 4);
        assert_eq!(all[0].entries, [0, 0]);
        assert_eq!(all[1].entries, [1, 1]);
        assert!((all[0].support - all[2].support - model.together.ln()).abs() < 1e-10);
        assert!(
            all.iter()
                .any(|r| r.scalars == [b, same] && r.entries == [1, 0])
        );
        let doubled = model.ordering(0.99, &[observation(a, same), observation(a, same)]);
        assert_eq!(doubled.len(), 1);
        assert_eq!(doubled[0].entries, [0, 0]);
        assert!(doubled[0].support > all[0].support);
    }
}
