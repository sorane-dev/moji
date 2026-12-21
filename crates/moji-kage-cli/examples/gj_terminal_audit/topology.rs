//! Compare completed masks, including offsetting joins and breaks.

struct Regions {
    labels: Vec<usize>,
    count: usize,
}

fn neighbours(i: usize, side: usize) -> impl Iterator<Item = usize> {
    let x = i % side;
    let y = i / side;
    (y.saturating_sub(1)..=(y + 1).min(side - 1)).flat_map(move |row| {
        (x.saturating_sub(1)..=(x + 1).min(side - 1)).map(move |col| row * side + col)
    })
}

// 8-connected ink and 4-connected white. All outside paper shares label 0.
fn regions(mask: &[u8], side: usize, threshold: u8) -> Regions {
    let mut labels = vec![usize::MAX; mask.len()];
    let mut count = 1;
    let mut stack = Vec::new();
    for start in 0..mask.len() {
        if labels[start] != usize::MAX {
            continue;
        }
        let ink = mask[start] >= threshold;
        let mut border = false;
        stack.clear();
        stack.push(start);
        labels[start] = count;
        let mut pos = 0;
        while pos < stack.len() {
            let i = stack[pos];
            pos += 1;
            let x = i % side;
            border |= x == 0 || x + 1 == side || i < side || i >= side * (side - 1);
            for j in neighbours(i, side) {
                if labels[j] != usize::MAX || (mask[j] >= threshold) != ink {
                    continue;
                }
                if !ink && j % side != x && j / side != i / side {
                    continue;
                }
                labels[j] = count;
                stack.push(j);
            }
        }
        if border && !ink {
            for &i in &stack {
                labels[i] = 0;
            }
        } else {
            count += 1;
        }
    }
    Regions { labels, count }
}

// Every old region must overlap exactly one new region and vice versa.
// Pin the outside paper so opening a counter is detected even at the edge.
fn same_connections(a: &[u8], b: &[u8], old: &Regions, new: &Regions, threshold: u8) -> bool {
    if old.count != new.count {
        return false;
    }
    let mut forward = vec![None; old.count];
    let mut reverse = vec![None; new.count];
    forward[0] = Some(0);
    reverse[0] = Some(0);
    for i in 0..a.len() {
        if (a[i] >= threshold) != (b[i] >= threshold) {
            continue;
        }
        let left = old.labels[i];
        let right = new.labels[i];
        if *forward[left].get_or_insert(right) != right
            || *reverse[right].get_or_insert(left) != left
        {
            return false;
        }
    }
    forward.iter().all(Option::is_some) && reverse.iter().all(Option::is_some)
}

pub(super) fn supported(
    before: &[u8],
    after: &[u8],
    reference: &[u8],
    side: usize,
    threshold: u8,
) -> bool {
    // Apply only pixel changes corroborated by the reference. The remaining
    // differences may adjust thickness, but cannot supply a missing bridge.
    let mut corroborated = Vec::with_capacity(before.len());
    let mut changed = false;
    let mut disputed = false;
    for ((&a, &b), &r) in before.iter().zip(after).zip(reference) {
        let differs = (a >= threshold) != (b >= threshold);
        let agrees = (b >= threshold) == (r >= threshold);
        changed |= differs;
        disputed |= differs && !agrees;
        corroborated.push(if agrees { b } else { a });
    }
    if !changed || !disputed {
        return true;
    }
    let new = regions(after, side, threshold);
    let old = regions(before, side, threshold);
    if same_connections(before, after, &old, &new, threshold) {
        return true;
    }
    let evidence = regions(&corroborated, side, threshold);
    same_connections(&corroborated, after, &evidence, &new, threshold)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn repairs_only_the_reference_bridge() {
        let mut intact = [0; 81];
        intact[19..26].fill(255);
        intact[55..62].fill(255);
        let mut broken = intact;
        broken[22] = 0;
        let mut swapped = intact;
        swapped[58] = 0;
        assert!(supported(&broken, &intact, &intact, 9, 128));
        assert!(!supported(&broken, &intact, &broken, 9, 128));
        assert!(!supported(&broken, &swapped, &intact, 9, 128));
    }

    #[test]
    fn an_unrelated_reference_difference_does_not_block_a_repair() {
        let mut reference = [0; 81];
        reference[19..26].fill(255);
        reference[60] = 255;
        let mut repaired = reference;
        repaired[60] = 0;
        let mut broken = repaired;
        broken[22] = 0;
        assert!(supported(&broken, &repaired, &reference, 9, 128));
        assert!(!supported(&repaired, &broken, &reference, 9, 128));
    }

    #[test]
    fn growing_a_stroke_does_not_create_a_temporary_dot() {
        let mut short = [0; 49];
        short[25] = 255;
        let mut long = short;
        long[22..25].fill(255);
        assert!(supported(&short, &long, &short, 7, 128));
    }

    #[test]
    fn a_majority_of_the_bridge_is_insufficient() {
        let mut joined = [0; 81];
        joined[19..26].fill(255);
        let mut separated = joined;
        separated[21..24].fill(0);
        let mut reference = joined;
        reference[22] = 0;
        assert!(!supported(&separated, &joined, &reference, 9, 128));
        assert!(supported(&separated, &joined, &joined, 9, 128));
    }

    #[test]
    fn preserves_the_reference_counter_and_dot() {
        let mut ring = [0; 49];
        for i in [16, 17, 18, 23, 25, 30, 31, 32] {
            ring[i] = 255;
        }
        let mut filled = ring;
        filled[24] = 255;
        assert!(supported(&filled, &ring, &ring, 7, 128));
        assert!(!supported(&ring, &filled, &ring, 7, 128));
        let mut dot = [0; 49];
        dot[24] = 255;
        assert!(!supported(&dot, &[0; 49], &dot, 7, 128));
    }
}
