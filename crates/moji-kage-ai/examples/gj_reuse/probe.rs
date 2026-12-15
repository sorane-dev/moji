//! Sensitivity of the balanced placement. Never feeds the selection loop.
use super::{ComponentRef, MemoryGlyphStore, Point, Value, json, stretch};

fn neighbors(center: &ComponentRef, mut visit: impl FnMut(ComponentRef)) {
    let Some([_, sx, sy]) = center.stretch else {
        return;
    };
    // Vary only active destinations. KAGE encodes x with an extra 200.
    let offsets = [0, -1, 1, -2, 2];
    for dx in offsets {
        if dx != 0 && center.a1 == 200 + sx as i32 {
            continue;
        }
        for dy in offsets {
            if dy != 0 && center.a2 == sy as i32 {
                continue;
            }
            let moved = dx != 0 || dy != 0;
            let steps: &[f32] = if moved {
                &[0., -0.3, 0.3]
            } else {
                &[0., -0.3, 0.3, -0.6, 0.6]
            };
            for mut i in usize::from(!moved)..steps.len().pow(4) {
                let mut t = center.clone();
                t.a1 += dx;
                t.a2 += dy;
                if !(101..300).contains(&t.a1) || !(-99..100).contains(&t.a2) {
                    continue;
                }
                for v in [&mut t.x1, &mut t.x2, &mut t.y1, &mut t.y2] {
                    *v += steps[i % steps.len()];
                    i /= steps.len();
                }
                if t.x1 < t.x2 && t.y1 < t.y2 {
                    visit(t);
                }
            }
        }
    }
}

pub(super) fn nearby(
    center: &ComponentRef,
    points: &[Point],
    store: &MemoryGlyphStore,
    baseline: [f32; 3],
    mut measure: impl FnMut(ComponentRef) -> [f32; 3],
) -> Value {
    let (mut tested, mut bounded, mut large, mut all, mut all_bounded) = (0, 0, 0, 0, 0);
    neighbors(center, |t| {
        // The wider band is a diagnostic control, never a retrieval tolerance.
        let Some((saved, _)) = stretch::replay(&t, points.iter().copied(), store, 8.) else {
            return;
        };
        let within = stretch::replay(&saved, points.iter().copied(), store, 2.1001).is_some();
        tested += 1;
        bounded += i32::from(within);
        let scores = measure(saved);
        if scores[0] >= baseline[0] && scores[1] >= baseline[1] {
            large += 1;
            if scores[2] >= baseline[2] {
                all += 1;
                all_bounded += i32::from(within);
            }
        }
    });
    json!({"tested":tested, "bounded":bounded, "large":large, "all":all, "all_bounded":all_bounded})
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{KageEntry, entry, parse_kage_doc};
    use std::collections::HashSet;

    #[test]
    fn visit_distinct_boxes_and_only_active_pivots() {
        let raw = "99:158:0:72.4:54.4:194.7:104.1:frame:0:-31:0";
        let KageEntry::Component(center) = parse_kage_doc(raw).unwrap().entries.remove(0) else {
            unreachable!()
        };
        let mut seen = HashSet::new();
        neighbors(&center, |t| {
            assert_eq!(t.a2, 0);
            assert_eq!(t.stretch, center.stretch);
            assert!(seen.insert(entry(&t)));
        });
        assert!(!seen.contains(&entry(&center)));
        assert_eq!(seen.len(), 624 + 4 * 81);
    }
}
