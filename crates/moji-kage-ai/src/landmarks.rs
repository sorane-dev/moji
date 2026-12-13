//! Local shape checks complement whole marks and enclosed white regions.
//! A diagonal terminal is a proxy for a sweep, not a stroke-order inference.
use moji_glyph_io::{connected_components, zhang_suen_thinning};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct Connectivity {
    pub breaks: usize,
    pub joins: usize,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct LandmarkErrors {
    pub crossings: usize,
    pub junctions: usize,
    pub bends: usize,
    pub sweeps: usize,
    pub ends: usize,
}

impl LandmarkErrors {
    pub fn total(self) -> usize {
        self.crossings + self.junctions + self.bends + self.sweeps + self.ends
    }
}

// Match regions by shared ink. They may split or merge in different
// places even when the glyph has the same total connected-component count.
// Ignore incidental contacts smaller than the mark threshold in topology.
pub(crate) fn connectivity(reference: &[bool], rendered: &[bool]) -> Connectivity {
    let (a, n) = connected_components(reference, 128, 128);
    let (b, m) = connected_components(rendered, 128, 128);
    let mut seen_a = vec![false; n + 1];
    let mut seen_b = vec![false; m + 1];
    let mut overlap = std::collections::BTreeMap::new();
    let mut result = Connectivity::default();
    for (u, v) in a.into_iter().zip(b) {
        if u == 0 || v == 0 {
            continue;
        }
        let area = overlap.entry((u, v)).or_insert(0);
        *area += 1;
        if *area == 12 {
            result.breaks += usize::from(std::mem::replace(&mut seen_a[u as usize], true));
            result.joins += usize::from(std::mem::replace(&mut seen_b[v as usize], true));
        }
    }
    result
}

type Marks = [Vec<(i32, i32)>; 5];

fn marks(skeleton: &[f32]) -> Marks {
    // Directions of the arms leaving a 9x9 square. Collapse adjacent hits
    // (including those straddling the seam) before counting the arms.
    let mut out = Marks::default();
    let ring = |x: i32, y: i32| {
        let mut bits = 0u32;
        for i in 0..8 {
            for (j, (dx, dy)) in [(i - 4, -4), (4, i - 4), (4, 4 - i), (-4, 4 - i)]
                .iter()
                .enumerate()
            {
                if skeleton[((y + dy) * 128 + x + dx) as usize] > 0.0 {
                    bits |= 1 << (8 * j + i as usize);
                }
            }
        }
        bits & !bits.rotate_left(1)
    };
    for y in 4..124 {
        for x in 4..124 {
            let i = (y * 128 + x) as usize;
            if skeleton[i] == 0.0 {
                continue;
            }
            let arms = ring(x, y);
            let k = match arms.count_ones() {
                4.. => 0,
                3 => 1,
                2 => {
                    let gap = 31 - arms.leading_zeros() - arms.trailing_zeros();
                    if !(6..=10).contains(&gap.min(32 - gap)) {
                        continue;
                    }
                    2
                }
                1 => {
                    let nearby = [-129, -128, -127, -1, 1, 127, 128, 129]
                        .iter()
                        .filter(|&&d| skeleton[(i as i32 + d) as usize] > 0.0)
                        .count();
                    if nearby != 1 {
                        continue;
                    }
                    if (2..=6).contains(&(arms.trailing_zeros() % 8)) {
                        4
                    } else {
                        3
                    }
                }
                _ => continue,
            };
            if !out[k]
                .iter()
                .rev()
                .take_while(|(_, b)| y - b <= 5)
                .any(|(a, b)| (x - a).pow(2) + (y - b).pow(2) <= 25)
            {
                out[k].push((x, y));
            }
        }
    }
    out
}

fn unmatched(a: &[(i32, i32)], b: &mut Vec<(i32, i32)>) -> usize {
    let mut missed = 0;
    for (x, y) in a {
        let nearest = b
            .iter()
            .enumerate()
            .map(|(i, (u, v))| ((u - x).pow(2) + (v - y).pow(2), i))
            .min();
        if let Some((0..=36, i)) = nearest {
            b.swap_remove(i);
        } else {
            missed += 1;
        }
    }
    missed + b.len()
}

pub(crate) fn differences(reference_skeleton: &[f32], ink: &[f32]) -> LandmarkErrors {
    let a = marks(reference_skeleton);
    let mask: Vec<_> = ink.iter().map(|v| *v >= 0.45).collect();
    let mut b = marks(&zhang_suen_thinning(&mask, 128, 128));
    let [crossings, junctions, bends, sweeps, ends] =
        std::array::from_fn(|i| unmatched(&a[i], &mut b[i]));
    LandmarkErrors {
        crossings,
        junctions,
        bends,
        sweeps,
        ends,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn simultaneous_break_and_join_are_not_cancelled() {
        let mut a = vec![false; 128 * 128];
        let mut b = a.clone();
        a[0..60].fill(true);
        a[70..100].fill(true);
        b[0..20].fill(true);
        b[30..100].fill(true);
        assert_eq!(
            connectivity(&a, &b),
            Connectivity {
                breaks: 1,
                joins: 1
            }
        );
        assert_eq!(connectivity(&a, &a), Connectivity::default());
    }

    #[test]
    fn separate_crossing_junction_bend_and_diagonal_end() {
        let mut ink = vec![0.; 128 * 128];
        for i in 12..50 {
            ink[30 * 128 + i] = 1.;
            ink[i * 128 + 30] = 1.;
            ink[80 * 128 + i] = 1.;
            ink[(i + 53) * 128 + 30] = 1.;
            ink[(i + 62) * 128 + i + 65] = 1.;
            ink[30 * 128 + i + 52] = 1.;
            ink[(i + 18) * 128 + 64] = 1.;
        }
        // Drop the lower arm of the second cross to form a T.
        for y in 81..103 {
            ink[y * 128 + 30] = 0.;
        }
        let features = marks(&ink);
        assert!(!features[0].is_empty());
        assert!(!features[1].is_empty());
        assert!(!features[2].is_empty());
        assert!(features[3].len() >= 2);
        assert_eq!(differences(&ink, &ink).total(), 0);
        assert!(differences(&ink, &vec![0.; 128 * 128]).crossings > 0);
    }
}
