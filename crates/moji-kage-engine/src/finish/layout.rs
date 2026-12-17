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
            || !(-1..=1).contains(&weight)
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
}
