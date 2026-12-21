//! Fit the reference to unchanged context only, never to the proposed edit.
use serde::Serialize;

const SIDE: usize = 128;
const RADIUS: usize = 3;

#[derive(Clone, Copy, Debug, Default, Serialize, PartialEq)]
pub(super) struct Fit {
    dx: i32,
    dy: i32,
    // Half-pixel steps of greyscale dilation (+) or erosion (-).
    width: i32,
}

impl Fit {
    pub(super) fn sample(self, target: &[u8], i: usize) -> u8 {
        let x = i % SIDE;
        let y = i / SIDE;
        let x = x as i32 + self.dx;
        let y = y as i32 + self.dy;
        if !(1..127).contains(&x) || !(1..127).contains(&y) {
            return target[i];
        }
        let j = y as usize * SIDE + x as usize;
        let v = target[j];
        if self.width == 0 {
            return v;
        }
        let extreme = [j - 1, j + 1, j - SIDE, j + SIDE]
            .into_iter()
            .fold(v, |a, k| {
                if self.width > 0 {
                    a.max(target[k])
                } else {
                    a.min(target[k])
                }
            });
        ((v as i32 * (2 - self.width.abs()) + extreme as i32 * self.width.abs()) / 2) as u8
    }
}

#[derive(Debug, Serialize)]
pub(super) struct Alignment {
    pub fit: Fit,
    pub context_error_before: u64,
    pub context_error_after: u64,
    pub movement: i64,
    pub raw_gain: i64,
    pub aligned_gain: i64,
}

fn error_gain(a: u8, b: u8, r: u8) -> i64 {
    i64::from(a.abs_diff(r)) - i64::from(b.abs_diff(r))
}

pub(super) fn measure(before: &[u8], after: &[u8], target: &[u8]) -> Option<Alignment> {
    let mut min_x = SIDE;
    let mut min_y = SIDE;
    let mut max_x = 0;
    let mut max_y = 0;
    let mut movement = 0;
    let mut raw_gain = 0;
    for (i, (&a, &b)) in before.iter().zip(after).enumerate() {
        if a == b {
            continue;
        }
        movement += i64::from(a.abs_diff(b));
        raw_gain += error_gain(a, b, target[i]);
        min_x = min_x.min(i % SIDE);
        max_x = max_x.max(i % SIDE);
        min_y = min_y.min(i / SIDE);
        max_y = max_y.max(i / SIDE);
    }
    if movement < 255
        || min_x <= RADIUS
        || min_y <= RADIUS
        || max_x + RADIUS + 1 >= SIDE
        || max_y + RADIUS + 1 >= SIDE
    {
        return None;
    }
    let mut context = Vec::new();
    for y in min_y.saturating_sub(8).max(RADIUS + 1)..=(max_y + 8).min(SIDE - RADIUS - 2) {
        for x in min_x.saturating_sub(8).max(RADIUS + 1)..=(max_x + 8).min(SIDE - RADIUS - 2) {
            let i = y * SIDE + x;
            if before[i] == after[i] {
                context.push(i)
            }
        }
    }
    if context.iter().filter(|&&i| before[i] >= 128).count() < 16 {
        return None;
    }
    let loss = |f: Fit| {
        context
            .iter()
            .map(|&i| u64::from(before[i].abs_diff(f.sample(target, i))))
            .sum::<u64>()
    };
    let mut fit = Fit::default();
    let initial = loss(fit);
    let mut best = initial;
    for dx in -(RADIUS as i32)..=RADIUS as i32 {
        for dy in -(RADIUS as i32)..=RADIUS as i32 {
            for width in -2..=2 {
                let candidate = Fit { dx, dy, width };
                let error = loss(candidate);
                // Require at least one pixel of evidence per unit of correction.
                let cost = error + 255 * (dx.abs() + dy.abs() + width.abs()) as u64;
                if cost < best {
                    best = cost;
                    fit = candidate;
                }
            }
        }
    }
    let aligned_gain = before
        .iter()
        .zip(after)
        .enumerate()
        .filter(|(_, (a, b))| a != b)
        .map(|(i, (&a, &b))| error_gain(a, b, fit.sample(target, i)))
        .sum();
    Some(Alignment {
        fit,
        context_error_before: initial,
        context_error_after: loss(fit),
        movement,
        raw_gain,
        aligned_gain,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn no_fit_from_the_edit_alone() {
        let empty = vec![0; SIDE * SIDE];
        let mut dot = empty.clone();
        dot[64 * SIDE + 64] = 255;
        assert!(measure(&empty, &dot, &dot).is_none());
        assert!(measure(&dot, &empty, &dot).is_none());
    }

    #[test]
    fn same_fit_when_reversing_the_edit() {
        let mut target = vec![0; SIDE * SIDE];
        for y in 48..80 {
            for x in 62..66 {
                target[y * SIDE + x] = 255;
            }
        }
        let original = Fit {
            dx: 2,
            dy: 0,
            width: 2,
        };
        let after: Vec<_> = (0..target.len())
            .map(|i| original.sample(&target, i))
            .collect();
        let mut before = after.clone();
        for y in 62..66 {
            before[y * SIDE + 59..y * SIDE + 65].fill(0);
        }
        let result = measure(&before, &after, &target).unwrap();
        let reverse = measure(&after, &before, &target).unwrap();
        assert_eq!(result.fit, original);
        assert_eq!(result.fit, reverse.fit);
        assert_eq!(result.aligned_gain, -reverse.aligned_gain);
        assert_eq!(result.aligned_gain, result.movement);
    }
}
