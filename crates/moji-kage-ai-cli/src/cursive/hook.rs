//! Recover a missing upright return on a rightward pen stroke. The model
//! remains a v1 brush. Never extrapolate through white space to find a tip.
use super::*;
use moji_kage_format::doc::Point;
use trim::SIZE;

const SCALE: f32 = SIZE as f32 / 200.;

fn extension(path: &BrushPath, target: &[u8], ink: &[u8]) -> Option<(BrushCurve, Vec<BrushCurve>)> {
    let last = path.curves.last()?;
    let end = last.end;
    let prev = path
        .curves
        .iter()
        .rev()
        .nth(1)
        .map_or(path.start, |c| c.end);
    // A rightward approach ending in a broad, blunt cap.
    if last.end_radius < 4. || end.x - prev.x < 2. || end.y > prev.y + 2. {
        return None;
    }
    let mut x = (end.x * SCALE).floor() as usize;
    let y = (end.y * SCALE).floor() as usize;
    if end.x < 0. || end.y < 0. || x >= SIZE || y >= SIZE || target[y * SIZE + x] < 128 {
        return None;
    }
    let mut rows = vec![];
    let mut missed = 0;
    for j in (0..y).rev() {
        let row = &target[j * SIZE..(j + 1) * SIZE];
        if row[x] < 128 {
            break;
        }
        let mut l = x;
        let mut r = x + 1;
        while l > 0 && row[l - 1] >= 128 {
            l -= 1;
        }
        while r < SIZE && row[r] >= 128 {
            r += 1;
        }
        // The baseline can be much wider than the upstroke.
        if (r - l) as f32 > 11. * SCALE {
            if (y - j) as f32 > 12. * SCALE || !rows.is_empty() {
                return None;
            }
            continue;
        }
        let middle = (l + r) as f32 * 0.5;
        if (middle / SCALE - end.x).abs() > 6. {
            return None;
        }
        x = (l + r) / 2;
        if ink[j * SIZE + x] < 64 {
            missed += 1;
        }
        rows.push((
            Point::new(middle / SCALE, (j as f32 + 0.5) / SCALE),
            (r - l) as f32 / (2. * SCALE),
        ));
    }
    let n = rows.len();
    if !(20..=96).contains(&n) || missed * 4 < n * 3 || rows[n * 3 / 4].1 > 4. {
        return None;
    }
    let (mid, mr) = rows[n / 2];
    let (mut tip, _) = rows[n - 1];
    // Stop the sweep just inside the measured tip, allowing for the nib.
    let tr = rows[n - 4].1.clamp(0.8, 2.5);
    tip.y += tr;
    let line = |a: Point, b: Point, width: f32, radius: f32| BrushCurve {
        c1: a.lerp(b, 1. / 3.),
        c2: a.lerp(b, 2. / 3.),
        end: b,
        mid_radius: width,
        end_radius: radius,
    };
    let (neck, nr) = rows[n / 6];
    let mut cap = *last;
    let mut extra = vec![
        line(end, neck, rows[n / 12].1, nr),
        line(neck, mid, rows[n / 3].1, mr),
        line(mid, tip, rows[n * 3 / 4].1, tr),
    ];
    // Some returns have an angular projection on the outside of the turn.
    // Require a distinct step in the right contour before adding that corner.
    let center = (end.x * SCALE) as usize;
    let reach = (last.end_radius * SCALE) as usize;
    let right_at = |j: usize| {
        let r = &target[j * SIZE..(j + 1) * SIZE];
        (center..SIZE).take_while(|&k| r[k] >= 128).last()
    };
    if let Some((j, k)) = (y.saturating_sub(reach)..(y + reach + 1).min(SIZE))
        .filter_map(|j| Some((j, right_at(j)?)))
        .find(|&(j, k)| {
            j >= 4
                && k > center + reach * 3 / 4
                && k < center + reach * 3 / 2
                && right_at(j - 4).is_some_and(|old| k >= old + 5)
        })
    {
        let corner = Point::new((k as f32 + 1.) / SCALE - 0.8, j as f32 / SCALE + 0.8);
        let root = Point::new(end.x, corner.y - 3.);
        if root.y > neck.y + 1. {
            // Leave room for the outside corner. A large round nib centered
            // at the old endpoint would obscure its contour.
            if corner.x > end.x + 4. {
                cap.end.y += cap.end_radius * 0.4;
                cap.end.x -= cap.end_radius * 0.22;
                cap.end_radius *= 0.66;
            }
            extra.splice(
                0..1,
                [
                    line(end, corner, 3.3, 0.9),
                    line(corner, root, 1.6, nr),
                    line(root, neck, nr, nr),
                ],
            );
        }
    }
    // For a cut nib, follow the edge with a short, fine sweep. Estimate the
    // edge from the first supported pixel of each column inside the tip.
    let (p, r) = rows[n - 5];
    let edge = |x: f32| {
        let col = (x * SCALE) as usize;
        let y = (p.y * SCALE) as usize;
        let top = (0..=y)
            .rev()
            .take_while(|j| target[*j * SIZE + col] >= 128)
            .last()?;
        Some(Point::new(x, top as f32 / SCALE + 0.7))
    };
    if r >= 1.8
        && let (Some(left), Some(right)) = (edge(p.x - r + 0.7), edge(p.x + r - 0.7))
        && (left.y - right.y).abs() <= 2.5
        && left.y.min(right.y) >= rows[n - 1].0.y - 0.3
    {
        extra.push(line(tip, right, tr * 0.65, 0.7));
        extra.push(line(right, left, 0.7, 0.7));
    }
    Some((cap, extra))
}

pub(super) fn recover(
    base: &[BrushPath],
    high: &[u8],
    reference: &[u8],
    t: &TargetGlyph,
) -> Option<Vec<BrushPath>> {
    let segments = base.iter().map(|p| p.curves.len()).sum::<usize>();
    if base.is_empty() || base.len() > 64 || segments + 3 > 128 {
        return None;
    }
    let ink = pen::draw(base, SIZE);
    let mut best = None;
    let mut gain = 0.;
    for (i, path) in base.iter().enumerate() {
        let Some((cap, extra)) = extension(path, high, &ink) else {
            continue;
        };
        if segments + extra.len() > 128 {
            continue;
        }
        let mut trial = base.to_vec();
        *trial[i].curves.last_mut()? = cap;
        pen::fit_terminal(&mut trial, i, high, &extra);
        let proposed = pen::draw(&trial, SIZE);
        let (iou, soft) = compute_ious(&proposed, high);
        let (old, old_soft) = compute_ious(&ink, high);
        if iou - old > gain
            && soft > old_soft
            && select::preserves_fit(t, reference, &pen::draw(&trial, 128), &pen::draw(base, 128))
        {
            best = Some(trial);
            gain = iou - old;
        }
    }
    best
}

#[cfg(test)]
mod tests {
    use super::*;

    fn baseline() -> BrushPath {
        BrushPath {
            start: Point::new(40., 160.),
            radius: 5.,
            curves: vec![BrushCurve {
                c1: Point::new(67., 160.),
                c2: Point::new(90., 160.),
                end: Point::new(120., 160.),
                mid_radius: 5.,
                end_radius: 6.,
            }],
        }
    }

    #[test]
    fn restore_only_a_continuous_missing_return() {
        let path = baseline();
        let base = std::slice::from_ref(&path);
        let ink = pen::draw(base, SIZE);
        let mut target = ink.clone();
        assert!(extension(&path, &target, &ink).is_none());
        let x = (120. * SCALE) as usize;
        for y in 232..310 {
            target[y * SIZE + x - 5..y * SIZE + x + 6].fill(255);
        }
        assert!(extension(&path, &target, &target).is_none());
        let (_, extra) = extension(&path, &target, &ink).unwrap();
        assert_eq!(extra.len(), 5);
        let mut trial = base.to_vec();
        pen::fit_terminal(&mut trial, 0, &target, &extra);
        assert_eq!(trial[0].start, path.start);
        assert_eq!(trial[0].radius, path.radius);
        assert!(compute_ious(&pen::draw(&trial, SIZE), &target).0 > compute_ious(&ink, &target).0);
        // An isolated stroke separated by white must not be attached.
        target[281 * SIZE..295 * SIZE].fill(0);
        assert!(extension(&path, &target, &ink).is_none());
    }
}
