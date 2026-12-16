//! Refine a small, ordered list of proposed reusable parts by rendering it.
//!
//! The attribution model supplies the names and the initial visible bounds.
//! Only the boxes can move here. Never add compensating strokes, drop a dot,
//! or write to the caller's component store. This is a source of drafts.

pub mod graft;
pub mod spacing;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Placement {
    pub name: String,
    pub rect: [i32; 4],
}

impl Placement {
    fn valid(&self) -> bool {
        let [x1, y1, x2, y2] = self.rect;
        (1..=128).contains(&self.name.len())
            && self
                .name
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'.' | b'_' | b'@'))
            && self.rect.iter().all(|&v| (-160..=360).contains(&v))
            && (12..=420).contains(&(x2 - x1))
            && (12..=420).contains(&(y2 - y1))
    }
}

#[derive(Debug, Clone, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Draft {
    pub id: String,
    pub parts: Vec<Placement>,
    /// Prior from the independent search. Preserved separately from print similarity.
    pub confidence: f64,
}

impl Draft {
    pub fn kage(&self) -> Option<String> {
        if !(1..=4).contains(&self.parts.len())
            || !(0.0..=1.0).contains(&self.confidence)
            || self.id.is_empty()
            || self.id.len() > 128
            || !self.parts.iter().all(Placement::valid)
        {
            return None;
        }
        Some(
            self.parts
                .iter()
                .map(|p| {
                    let [a, b, c, d] = p.rect;
                    format!("99:0:0:{a}:{b}:{c}:{d}:{}", p.name)
                })
                .collect::<Vec<_>>()
                .join("$"),
        )
    }
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize)]
pub struct Fit {
    /// Mean agreement between ink fields at two fixed viewing sizes.
    pub likeness: f64,
    /// Binary ink intersection over union at the input resolution.
    pub iou: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Trial {
    pub draft: Draft,
    pub kage: String,
    pub initial: Fit,
    pub fitted: Fit,
    pub renders: usize,
}

impl Trial {
    /// Same prior for rewriting and for an anonymous impression.
    pub fn rank(&self) -> f64 {
        self.fitted.likeness + 0.24 * self.draft.confidence
    }
}

/// Use both local ink and its four-pixel average. White margins should
/// not inflate scores for sparse characters. Integer sums avoid ties
/// changing with SIMD width. Does not decide whether a shape is correct.
pub struct Reference {
    side: usize,
    hi: Vec<u8>,
    lo: Vec<u32>,
}

fn pool(x: &[u8], side: usize) -> Vec<u32> {
    x.chunks_exact(4 * side)
        .flat_map(|rows| {
            (0..side).step_by(4).map(move |i| {
                let mut total = 0;
                for k in 0..4 {
                    let j = k * side + i;
                    total += u32::from(rows[j])
                        + u32::from(rows[j + 1])
                        + u32::from(rows[j + 2])
                        + u32::from(rows[j + 3]);
                }
                total
            })
        })
        .collect()
}

fn agreement<T: Copy + Into<i64>>(a: &[T], b: &[T]) -> f64 {
    let (mut delta, mut total) = (0i64, 0i64);
    for (&x, &y) in a.iter().zip(b) {
        let (x, y) = (x.into(), y.into());
        delta += (x - y) * (x - y);
        total += x * x + y * y;
    }
    1. - delta as f64 / total.max(1) as f64
}

impl Reference {
    pub fn new(hi: Vec<u8>, side: usize) -> Option<Self> {
        if !(32..=256).contains(&side)
            || !side.is_multiple_of(4)
            || side * side != hi.len()
            || !hi.iter().any(|&p| p >= 128)
        {
            return None;
        }
        Some(Self {
            side,
            lo: pool(&hi, side),
            hi,
        })
    }

    pub fn compare(&self, pic: &[u8]) -> Option<Fit> {
        if self.hi.len() != pic.len() {
            return None;
        }
        let (mut inter, mut union) = (0u32, 0u32);
        for (&x, &y) in self.hi.iter().zip(pic) {
            inter += u32::from(x.min(y) >= 128);
            union += u32::from(x.max(y) >= 128);
        }
        let likeness =
            0.68 * agreement(&self.hi, pic) + 0.32 * agreement(&self.lo, &pool(pic, self.side));
        Some(Fit {
            likeness,
            iou: f64::from(inter) / f64::from(union.max(1)),
        })
    }

    pub fn refine<F>(&self, draft: Draft, steps: &[i32], mut render: F) -> Option<Trial>
    where
        F: FnMut(&str) -> Option<Vec<u8>>,
    {
        self.refine_with_cost(draft, steps, |text| Some((render(text)?, 0.0)))
            .map(|(trial, _)| trial)
    }

    /// Search the same set of box edits with an additional design cost.
    /// The score reported for print similarity is always the actual fit.
    /// Cost is returned separately; a higher cost makes a position worse.
    pub fn refine_with_cost<F>(
        &self,
        mut draft: Draft,
        steps: &[i32],
        mut render: F,
    ) -> Option<(Trial, f64)>
    where
        F: FnMut(&str) -> Option<(Vec<u8>, f64)>,
    {
        let mut cache = HashMap::new();
        let mut evaluate = |key: &str| {
            let (image, cost) = render(key)?;
            if !cost.is_finite() || cost < 0. {
                return None;
            }
            Some((self.compare(&image)?, cost))
        };
        let first = draft.kage()?;
        let (initial, mut cost) = evaluate(&first)?;
        cache.insert(first, (initial, cost));
        let mut fitted = initial;
        for &step in steps {
            if !(1..=24).contains(&step) {
                return None;
            }
            // Try rigid moves first, followed by changes to one edge.
            for slot in 0..draft.parts.len() {
                for axes in [
                    [1, 0, 1, 0],
                    [0, 1, 0, 1],
                    [1, 0, 0, 0],
                    [0, 1, 0, 0],
                    [0, 0, 1, 0],
                    [0, 0, 0, 1],
                ] {
                    let old = draft.parts[slot].rect;
                    let mut best = old;
                    for s in [-step, step] {
                        let test = std::array::from_fn(|i| old[i] + s * axes[i]);
                        draft.parts[slot].rect = test;
                        let Some(key) = draft.kage() else { continue };
                        let score = if let Some(score) = cache.get(&key) {
                            *score
                        } else {
                            let Some(score) = evaluate(&key) else {
                                continue;
                            };
                            cache.insert(key, score);
                            score
                        };
                        if score.0.likeness - score.1 > fitted.likeness - cost + 1e-7 {
                            (fitted, cost) = score;
                            best = test;
                        }
                    }
                    draft.parts[slot].rect = best;
                }
            }
        }
        Some((
            Trial {
                kage: draft.kage()?,
                draft,
                initial,
                fitted,
                renders: cache.len(),
            },
            cost,
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn item() -> Draft {
        Draft {
            id: "a".into(),
            confidence: 0.8,
            parts: vec![Placement {
                name: "u4e00-03".into(),
                rect: [4, 0, 31, 32],
            }],
        }
    }

    #[test]
    fn defer_to_white_space_without_changing_the_print_metric() {
        let ink = |x: i32| {
            (0..1024)
                .map(|i| if i % 32 >= x { 255 } else { 0 })
                .collect::<Vec<u8>>()
        };
        let target = Reference::new(ink(7), 32).unwrap();
        let (t, c) = target
            .refine_with_cost(item(), &[2, 1], |text| {
                let x = text.split(':').nth(3)?.parse().ok()?;
                Some((ink(x), if x >= 7 { 1. } else { 0. }))
            })
            .unwrap();
        assert_eq!(c, 0.);
        assert_eq!(t.draft.parts[0].rect[0], 6);
        assert_eq!(t.fitted.iou, target.compare(&ink(6)).unwrap().iou);
        for bad in [-0.1, f64::INFINITY, f64::NAN] {
            assert!(
                target
                    .refine_with_cost(item(), &[1], |_| Some((ink(7), bad)))
                    .is_none()
            );
        }
    }

    #[test]
    fn preserves_structure_and_moves_an_edge() {
        let ink = |start: usize| {
            (0..1024)
                .map(|i| if i % 32 >= start { 255 } else { 0 })
                .collect::<Vec<_>>()
        };
        let target = Reference::new(ink(7), 32).unwrap();
        let result = target
            .refine(item(), &[2, 1], |k| {
                let x = k.split(':').nth(3)?.parse().ok()?;
                Some(ink(x))
            })
            .unwrap();
        assert!((result.fitted.iou - 1.).abs() < 1e-10);
        assert!(result.initial.likeness < result.fitted.likeness);
        assert!(result.kage.starts_with("99:0:0:7:"));
        assert!(result.kage.ends_with(":u4e00-03"));
    }
    #[test]
    fn fails_closed_on_ambiguous_or_incomplete_data() {
        let mut d = item();
        assert!(Reference::new(vec![0; 1024], 32).is_none());
        let r = Reference::new(vec![255; 1024], 32).unwrap();
        assert!(r.compare(&[255]).is_none());
        assert!(r.refine(d.clone(), &[1], |_| None).is_none());
        d.parts[0].rect[0] = i32::MIN;
        assert!(d.kage().is_none());
        d.parts[0].rect[0] = 2;
        d.parts[0].name.push_str("$1:0:0:0:0:100:20");
        assert!(d.kage().is_none());
    }
}
