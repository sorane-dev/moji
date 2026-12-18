//! Public stroke-local API. Inference reads the original context;
//! a successful replacement immediately becomes a neighbour for the
//! collision check on the next stroke in drawing order.
use super::{
    Mode, Pen,
    cues::Neighbors,
    cut::{Cut, role},
    guard::{Decision, Layer, examine},
};
use crate::AnalyzedStroke;
use kurbo::BezPath;

#[derive(Debug, Clone, Copy, serde::Serialize)]
pub struct Mark {
    pub index: usize,
    pub kind: usize,
    pub decision: Decision,
    /// Number of alternate seams or reduced reaches tried.
    pub retries: u8,
}

impl Pen {
    /// Use a validated design with one layer per analysed stroke.
    /// The returned decisions include unchanged and unsupported attempts.
    pub fn apply(
        &self,
        items: &[AnalyzedStroke],
        layers: &mut [BezPath],
        weight: i8,
        mode: Mode,
    ) -> Result<Vec<Mark>, String> {
        self.apply_with_skip(items, layers, weight, mode, &[])
    }

    pub fn apply_with_skip(
        &self,
        items: &[AnalyzedStroke],
        layers: &mut [BezPath],
        weight: i8,
        mode: Mode,
        skip: &[bool],
    ) -> Result<Vec<Mark>, String> {
        if items.len() != layers.len()
            || !(-1..=2).contains(&weight)
            || self.style() == "wide" && weight != 0
        {
            return Err("expected one layer per stroke and a supported weight".into());
        }
        let context = Neighbors::new(items);
        let mut outlines: Vec<_> = layers.iter().cloned().map(Layer::new).collect();
        let mut decisions = vec![];
        for (i, a) in items.iter().enumerate() {
            if skip.get(i).copied().unwrap_or(false) {
                continue;
            }
            let Some(k) = role(a.stroke) else { continue };
            let source = layers[i].clone();
            let mut try_one = |cut: &Cut, room: f64| {
                let feat = context.cues(a, i, cut, weight as f64);
                let Some(cap) = self.bounded(cut, &feat, mode, room) else {
                    return Decision::Unsupported;
                };
                let Some(candidate) = cut.finish(&cap) else {
                    return Decision::Fold;
                };
                let next = Layer::new(candidate);
                let decision = examine(i, cut, &cap, &next, &outlines);
                if decision == Decision::Changed {
                    layers[i] = next.path().clone();
                    outlines[i] = next;
                }
                decision
            };
            let mut mark = Mark {
                index: i,
                kind: k,
                decision: Decision::NoCut,
                retries: 0,
            };
            if let Some(mut cut) = Cut::new(k, &source) {
                mark.decision = try_one(&cut, 1.);
                if mark.decision != Decision::Changed {
                    let attempts: &[f64] = match k {
                        0 => &[0.86, 0.72, 0.60],
                        1 | 2 => &[1., 1., 1.],
                        _ => &[0.86, 0.73, 0.62],
                    };
                    for &room in attempts {
                        if k == 1 || k == 2 {
                            let Some(shorter) = Cut::limited(k, &source, cut.depth - 0.5) else {
                                break;
                            };
                            cut = shorter;
                        }
                        mark.retries += 1;
                        if try_one(&cut, room) == Decision::Changed {
                            mark.decision = Decision::Changed;
                            break;
                        }
                    }
                }
            }
            decisions.push(mark)
        }
        Ok(decisions)
    }

    #[cfg(feature = "ink-models")]
    #[allow(clippy::too_many_arguments)]
    pub(super) fn apply_synced_with_skip(
        &self,
        items: &[AnalyzedStroke],
        masters: &mut [Vec<BezPath>],
        weights: &[i8],
        default_idx: usize,
        mode: Mode,
        skip: &[bool],
    ) -> Result<Vec<Mark>, String> {
        let m_count = masters.len();
        if m_count == 0
            || weights.len() != m_count
            || default_idx >= m_count
            || masters.iter().any(|l| l.len() != items.len())
            || weights.iter().any(|w| !(-1..=2).contains(w))
        {
            return Err("invalid synchronized finish master inputs".into());
        }
        let context = Neighbors::new(items);
        let mut outlines: Vec<Vec<Layer>> = masters
            .iter()
            .map(|layers| layers.iter().cloned().map(Layer::new).collect())
            .collect();
        let mut decisions = Vec::new();
        let shared_cuts = |kind: usize, sources: &[BezPath], limit: f64| -> Option<Vec<Cut>> {
            for &depth in Cut::depths(kind) {
                if depth > limit {
                    continue;
                }
                let cuts: Option<Vec<Cut>> = sources
                    .iter()
                    .map(|src| Cut::at_depth(kind, src, depth))
                    .collect();
                let Some(cuts) = cuts else {
                    continue;
                };
                let ref_body = cuts[default_idx].body();
                if cuts
                    .iter()
                    .all(|c| crate::variable::paths_are_compatible(ref_body, c.body()))
                {
                    return Some(cuts);
                }
            }
            None
        };

        for (i, a) in items.iter().enumerate() {
            if skip.get(i).copied().unwrap_or(false) {
                continue;
            }
            let Some(k) = role(a.stroke) else {
                continue;
            };
            let sources: Vec<BezPath> = masters.iter().map(|m| m[i].clone()).collect();
            let mut try_cuts = |cuts: &[Cut], room: f64| -> Decision {
                let feats: Vec<Vec<f32>> = (0..m_count)
                    .map(|m| {
                        let w_cue = if self.style() == "wide" {
                            0.0
                        } else {
                            f64::from(weights[m])
                        };
                        context.cues(a, i, &cuts[m], w_cue)
                    })
                    .collect();
                let Some(caps) = self.bounded_synced(cuts, &feats, default_idx, mode, room) else {
                    return Decision::Unsupported;
                };
                let Some(candidates) = cuts
                    .iter()
                    .zip(&caps)
                    .map(|(cut, cap)| cut.finish(cap))
                    .collect::<Option<Vec<BezPath>>>()
                else {
                    return Decision::Fold;
                };
                if !candidates
                    .iter()
                    .all(|c| crate::variable::paths_are_compatible(&candidates[default_idx], c))
                {
                    return Decision::Fold;
                }
                let nexts: Vec<Layer> = candidates.into_iter().map(Layer::new).collect();
                for m in 0..m_count {
                    let decision = examine(i, &cuts[m], &caps[m], &nexts[m], &outlines[m]);
                    if decision != Decision::Changed {
                        return decision;
                    }
                }
                for (m, next) in nexts.into_iter().enumerate() {
                    masters[m][i] = next.path().clone();
                    outlines[m][i] = next;
                }
                Decision::Changed
            };

            let mut mark = Mark {
                index: i,
                kind: k,
                decision: Decision::NoCut,
                retries: 0,
            };
            if let Some(mut cuts) = shared_cuts(k, &sources, f64::INFINITY) {
                mark.decision = try_cuts(&cuts, 1.);
                if mark.decision != Decision::Changed {
                    let attempts: &[f64] = match k {
                        0 => &[0.86, 0.72, 0.60],
                        1 | 2 => &[1., 1., 1.],
                        _ => &[0.86, 0.73, 0.62],
                    };
                    for &room in attempts {
                        if k == 1 || k == 2 {
                            let cur_depth = cuts[default_idx].depth;
                            let Some(shorter) = shared_cuts(k, &sources, cur_depth - 0.5) else {
                                break;
                            };
                            cuts = shorter;
                        }
                        mark.retries += 1;
                        if try_cuts(&cuts, room) == Decision::Changed {
                            mark.decision = Decision::Changed;
                            break;
                        }
                    }
                }
            }
            decisions.push(mark);
        }
        Ok(decisions)
    }
}
