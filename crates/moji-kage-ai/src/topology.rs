//! Detect whole missing marks and opened or newly closed counters.
//! Use complementary connectivity so diagonal ink contact seals a counter.
use serde::{Deserialize, Serialize};

const SIDE: usize = 128;
const PIXELS: usize = SIDE * SIDE;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct Topology {
    pub missing_marks: usize,
    pub opened_counters: usize,
    pub new_counters: usize,
}

impl Topology {
    pub fn errors(self) -> usize {
        self.missing_marks + self.opened_counters + self.new_counters
    }
}

#[derive(Default)]
pub(crate) struct Differences {
    pub marks: Vec<Vec<usize>>,
    pub opened: Vec<Vec<usize>>,
    pub closed: Vec<Vec<usize>>,
}

impl Differences {
    pub fn summary(&self) -> Topology {
        Topology {
            missing_marks: self.marks.len(),
            opened_counters: self.opened.len(),
            new_counters: self.closed.len(),
        }
    }
}

fn regions(mask: &[bool], ink: bool) -> Vec<Vec<usize>> {
    let mut seen = vec![false; PIXELS];
    let mut result = Vec::new();
    let mut pixels = Vec::new();
    for start in 0..PIXELS {
        if seen[start] || mask[start] != ink {
            continue;
        }
        pixels.clear();
        pixels.push(start);
        seen[start] = true;
        let mut border = false;
        let mut cursor = 0;
        while cursor < pixels.len() {
            let i = pixels[cursor];
            cursor += 1;
            let x = i % SIDE;
            let y = i / SIDE;
            border |= x == 0 || y == 0 || x == SIDE - 1 || y == SIDE - 1;
            for row in y.saturating_sub(1)..=(y + 1).min(SIDE - 1) {
                for col in x.saturating_sub(1)..=(x + 1).min(SIDE - 1) {
                    if !ink && x != col && y != row {
                        continue;
                    }
                    let j = row * SIDE + col;
                    if !seen[j] && mask[j] == ink {
                        seen[j] = true;
                        pixels.push(j);
                    }
                }
            }
        }
        if (ink && pixels.len() >= 12) || (!ink && !border && pixels.len() >= 4) {
            result.push(std::mem::take(&mut pixels));
        }
    }
    result
}

fn unmatched(counters: &[Vec<usize>], other: &[Vec<usize>]) -> Vec<Vec<usize>> {
    // A single white region cannot stand in for both cells of a broken 日.
    // Assign each opposing region to the cell with the largest overlap.
    let mut labels = vec![0usize; PIXELS];
    for (id, cell) in counters.iter().enumerate() {
        for &pixel in cell {
            labels[pixel] = id + 1;
        }
    }
    let mut covered = vec![false; counters.len() + 1];
    let mut overlap = vec![0usize; counters.len() + 1];
    for cell in other {
        overlap.fill(0);
        for &pixel in cell {
            overlap[labels[pixel]] += 1;
        }
        let mut best = 0;
        overlap[0] = 0;
        for id in 1..overlap.len() {
            if overlap[id] > overlap[best] {
                best = id;
            }
        }
        covered[best] = true;
    }
    counters
        .iter()
        .enumerate()
        .filter(|(id, c)| c.len() >= 32 && !covered[id + 1])
        .map(|(_, c)| c.clone())
        .collect()
}

fn compare(target: &[f32], rendered: &[f32], threshold: f32) -> Differences {
    let ink: Vec<_> = target.iter().map(|&v| v >= threshold).collect();
    let output: Vec<_> = rendered.iter().map(|&v| v >= threshold).collect();
    let marks = regions(&ink, true)
        .into_iter()
        .filter(|part| !part.iter().any(|&i| output[i]))
        .collect();
    let reference = regions(&ink, false);
    let candidate = regions(&output, false);
    Differences {
        marks,
        opened: unmatched(&reference, &candidate),
        closed: unmatched(&candidate, &reference),
    }
}

fn retain_matching(regions: &mut Vec<Vec<usize>>, other: &[Vec<usize>]) {
    regions.retain(|r| other.iter().any(|o| o.contains(&r[0]) || r.contains(&o[0])));
}

pub(crate) fn differences(target: &[f32], rendered: &[f32]) -> Differences {
    let mut diff = compare(target, rendered, 0.40);
    for threshold in [0.30, 0.50] {
        if diff.summary().errors() == 0 {
            break;
        }
        let other = compare(target, rendered, threshold);
        retain_matching(&mut diff.marks, &other.marks);
        retain_matching(&mut diff.opened, &other.opened);
        retain_matching(&mut diff.closed, &other.closed);
    }
    diff
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mark_and_counter_need_consistent_evidence_at_the_same_location() {
        let mut ink = vec![0.; PIXELS];
        for y in 30..80 {
            for x in 30..80 {
                if !(34..76).contains(&x) || !(34..76).contains(&y) {
                    ink[y * SIDE + x] = 1.;
                }
            }
        }
        let mut divided = ink.clone();
        divided[55 * SIDE + 34..55 * SIDE + 76].fill(1.);
        assert_eq!(differences(&divided, &ink).summary().opened_counters, 1);
        assert_eq!(differences(&ink, &divided).summary().new_counters, 1);
        let mut open = ink.clone();
        for y in 76..80 {
            open[y * SIDE + 48..y * SIDE + 56].fill(0.);
        }
        assert_eq!(differences(&ink, &open).summary().opened_counters, 1);
        assert_eq!(differences(&open, &ink).summary().new_counters, 1);
        for y in 76..80 {
            open[y * SIDE + 48..y * SIDE + 56].fill(0.35);
        }
        assert_eq!(differences(&ink, &open).summary().errors(), 0);
        let mut dotted = ink.clone();
        for y in 40..45 {
            dotted[y * SIDE + 40..y * SIDE + 45].fill(1.);
        }
        assert_eq!(differences(&dotted, &ink).summary().missing_marks, 1);
        assert_eq!(differences(&dotted, &dotted).summary().errors(), 0);
    }
}
