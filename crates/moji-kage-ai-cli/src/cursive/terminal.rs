//! Local Mincho pen endings. Trace only exposed contours supported by the
//! reference, then leave the larger validation raster out of selection.
use super::*;
use moji_kage_format::doc::Point;
use trim::SIZE;

const S: f32 = SIZE as f32 / 200.;
const TIP: f32 = 0.65;

fn line(a: Point, b: Point, mid_radius: f32, end_radius: f32) -> BrushCurve {
    BrushCurve {
        c1: a.lerp(b, 1. / 3.),
        c2: a.lerp(b, 2. / 3.),
        end: b,
        mid_radius,
        end_radius,
    }
}

fn previous(p: &BrushPath) -> Point {
    p.curves.iter().rev().nth(1).map_or(p.start, |c| c.end)
}

// Only follow the connected ink under the endpoint, never the next stroke.
fn bottom(ink: &[u8], x: usize, y: usize) -> Option<usize> {
    (y..SIZE).take_while(|&j| ink[j * SIZE + x] >= 128).last()
}

fn band(ink: &[u8], x: usize, y: usize) -> Option<(usize, usize)> {
    let row = &ink[y * SIZE..(y + 1) * SIZE];
    let l = (0..=x).rev().take_while(|&i| row[i] >= 128).last()?;
    let r = (x..SIZE).take_while(|&i| row[i] >= 128).last()?;
    Some((l, r))
}

// Split off the end of a long shaft so local fitting cannot move its axis.
fn isolate(path: &mut BrushPath, stop: Point) {
    let start = previous(path);
    let d = start.dist(stop);
    if d <= 12. {
        return;
    }
    let radius = path
        .curves
        .iter()
        .rev()
        .nth(1)
        .map_or(path.radius, |c| c.end_radius);
    let old = path.curves.pop().unwrap();
    let f = ((d - 8.) / start.dist(old.end)).clamp(0.05, 0.92);
    path.curves.push(trim::section(start, radius, old, 0., f));
    path.curves.push(trim::section(start, radius, old, f, 1.));
    quantize(std::slice::from_mut(path));
}

fn foot(path: &mut BrushPath, ink: &[u8], x: usize, y: usize) -> Option<Vec<BrushCurve>> {
    let prev = previous(path);
    let last = path.curves.last_mut()?;
    let b = bottom(ink, x, y)?;
    if b < 6 || b - y > 18 || (last.end.x - prev.x).abs() > 2. || last.end.y - prev.y < 4. {
        return None;
    }
    let (l, r) = band(ink, x, b - 3)?;
    if !(12..=32).contains(&(r - l)) || x - l < 5 || r - x < 5 || (l + r).abs_diff(2 * x) > 5 {
        return None;
    }
    // A square ending must span the entire shaft, including both corners.
    if !(l..=r).all(|i| bottom(ink, i, b - 5).is_some_and(|v| v.abs_diff(b) <= 1)) {
        return None;
    }
    let radius = (r + 1 - l) as f32 / (2. * S);
    let center = (l + r + 1) as f32 / (2. * S);
    let base = (b + 1) as f32 / S;
    let p = Point::new(center, base - radius);
    if p.y < prev.y + 1. || (radius - last.end_radius).abs() > 2.5 {
        return None;
    }
    isolate(path, p);
    let last = path.curves.last_mut()?;
    last.end = p;
    last.end_radius = radius;
    // Fold a taper into one corner, cross the flat edge and return to the center.
    let a = Point::new(l as f32 / S + TIP, base - TIP);
    let c = Point::new((r + 1) as f32 / S - TIP, base - TIP);

    Some(vec![
        line(p, a, radius * 0.54, TIP),
        line(a, c, TIP, TIP),
        line(c, p, radius * 0.54, radius),
    ])
}

fn serif(path: &mut BrushPath, ink: &[u8], x: usize, y: usize) -> Option<Vec<BrushCurve>> {
    let end = path.curves.last()?.end;
    let b = bottom(ink, x, y)?;
    if b < 8 || b - y > 22 {
        return None;
    }
    // The horizontal stem approaches the right end along the lower edge.
    let (l, r) = band(ink, x, b - 5)?;
    if r - l < 39 || r - x > 27 || r < 35 || r + 2 >= SIZE {
        return None;
    }
    let top = |i: usize| {
        (0..=b - 5)
            .rev()
            .take_while(|&j| ink[j * SIZE + i] >= 128)
            .last()
    };
    let (peak, t) = (r - 30..r - 5)
        .filter_map(|i| Some((i, top(i)?)))
        .min_by_key(|&(_, j)| j)?;
    if !(19..=39).contains(&(b - t)) || !(10..=26).contains(&(r - peak)) || peak < 14 {
        return None;
    }
    // A rising and a falling edge above a flat baseline. Reject intersections.
    if top(peak - 9)? < t + 6
        || top(peak + 8)? < t + 5
        || !(peak - 8..=r - 3).all(|i| bottom(ink, i, b - 5).is_some_and(|v| v.abs_diff(b) <= 2))
    {
        return None;
    }
    let base = (b + 1) as f32 / S;
    let vertex = Point::new((peak as f32 + 0.5) / S, (t as f32 + 1.8) / S);
    let outer = Point::new((r + 1) as f32 / S - 0.9, base - 2.6);
    let corner = Point::new(outer.x - 1., base - TIP);
    let height = base - vertex.y;
    let lead = Point::new(vertex.x - height * 0.65, base - 2.5);
    if end.x < lead.x || end.x - vertex.x > 12. {
        return None;
    }
    // Replace the terminal bulge, preserving upstream strokes and crossings.
    while path.curves.len() > 1 && previous(path).x > lead.x - 0.5 {
        let p = previous(path);
        if (p.y - base).abs() > 11. || p.x > end.x + 4. {
            return None;
        }
        path.curves.pop();
    }
    let prev = previous(path);
    if prev.x >= lead.x || (prev.y - lead.y).abs() > 2. {
        return None;
    }
    isolate(path, lead);
    let prev = previous(path);
    if prev.x >= lead.x || (lead.y - prev.y).abs() > 2. {
        return None;
    }
    let last = path.curves.last_mut()?;
    *last = line(prev, lead, 2.5, 2.5);
    let core = Point::new(vertex.x, base - height * 0.34);
    Some(vec![
        line(lead, core, 3.4, height * 0.33),
        line(core, vertex, height * 0.18, TIP),
        line(vertex, core, height * 0.18, height * 0.34),
        line(core, outer, height * 0.22, 1.3),
        line(outer, corner, 1., TIP),
        line(corner, core, height * 0.19, height * 0.31),
    ])
}

// Tiny voids in a wedge can disappear at 128px. Reject gaps inside
// uninterrupted reference ink bounded by the rendered nib on both sides.
fn gaps(ink: &[u8], target: &[u8], x: usize, y: usize) -> usize {
    let mut total = 0;
    for j in y.saturating_sub(40)..(y + 24).min(SIZE) {
        let mut left = false;
        let mut gap = 0;
        for i in x.saturating_sub(42)..(x + 30).min(SIZE) {
            let at = j * SIZE + i;
            if target[at] < 200 {
                left = false;
                gap = 0;
            } else if ink[at] >= 128 {
                total += gap;
                left = true;
                gap = 0;
            } else if left {
                gap += 1;
            }
        }
    }
    total
}

pub(super) fn fit(
    base: &[BrushPath],
    high: &[u8],
    reference: &[u8],
    t: &TargetGlyph,
) -> Option<(Vec<BrushPath>, Vec<Value>)> {
    if base.is_empty() || base.len() > 64 {
        return None;
    }
    let mut paths = base.to_vec();
    let mut changes = vec![];
    let mut current = None;
    for (i, p) in base.iter().enumerate() {
        let last = p.curves.last()?;
        let end = last.end;
        if !(0.0..200.).contains(&end.x) || !(0.0..200.).contains(&end.y) || last.end_radius < 3. {
            continue;
        }
        let (x, y) = ((end.x * S) as usize, (end.y * S) as usize);
        if x >= SIZE || y >= SIZE {
            continue;
        }
        let mut path = p.clone();
        let (kind, extra) = if let Some(v) = foot(&mut path, high, x, y) {
            ("foot", v)
        } else if let Some(v) = serif(&mut path, high, x, y) {
            ("serif", v)
        } else {
            continue;
        };
        let (prev, low, old_mask) = current.get_or_insert_with(|| {
            let mask = pen::draw(&paths, SIZE);
            (compute_ious(&mask, high), pen::draw(&paths, 128), mask)
        });
        let validate = |trial: &[BrushPath]| {
            if trial.iter().map(|p| p.curves.len()).sum::<usize>() > 128 {
                return None;
            }
            let mask = pen::draw(trial, SIZE);
            let score = compute_ious(&mask, high);
            if score.0 <= prev.0
                || score.1 <= prev.1
                || gaps(&mask, high, x, y) > gaps(old_mask, high, x, y)
            {
                return None;
            }
            let next = pen::draw(trial, 128);
            select::preserves_fit(t, reference, &next, low).then_some((score, next, mask))
        };
        let mut trial = paths.clone();
        trial[i] = path;
        pen::fit_terminal(&mut trial, i, high, &extra);
        let proposal = validate(&trial).or_else(|| {
            // At a raster boundary, moving the shaft by a fraction of a unit
            // can shift the entire edge. Also try extending the saved cap.
            if kind != "foot" {
                return None;
            }
            trial[i] = p.clone();
            trial[i].curves.extend(extra);
            quantize(std::slice::from_mut(&mut trial[i]));
            validate(&trial)
        });
        let Some(metrics) = proposal else {
            continue;
        };
        changes.push(json!({"kind":kind,"path":i,"x":end.x,"y":end.y}));
        paths = trial;
        current = Some(metrics);
    }
    (!changes.is_empty()).then_some((paths, changes))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn straight(a: Point, b: Point, r: f32) -> BrushPath {
        BrushPath {
            start: a,
            radius: r,
            curves: vec![line(a, b, r, r)],
        }
    }

    #[test]
    fn square_foot_requires_a_flat_exposed_edge() {
        let p = straight(Point::new(50., 30.), Point::new(50., 95.), 5.);
        let mut ink = vec![0; SIZE * SIZE];
        for j in 58..192 {
            ink[j * SIZE + 86..j * SIZE + 106].fill(255);
        }
        let mut candidate = p.clone();
        assert!(foot(&mut candidate, &ink, 96, 182).is_some());
        assert!(candidate.curves.len() > 1);
        assert_eq!(candidate.start, p.start);
        for j in 192..197 {
            ink[j * SIZE + 88..j * SIZE + 92].fill(255);
        }
        assert!(foot(&mut p.clone(), &ink, 96, 182).is_none());
        assert!(foot(&mut p.clone(), &pen::draw(&[p], SIZE), 96, 182).is_none());
    }

    #[test]
    fn serif_requires_a_peak_and_rejects_crossings() {
        let p = straight(Point::new(30., 97.5), Point::new(101., 97.5), 2.5);
        let mut ink = vec![0; SIZE * SIZE];
        for j in 182..192 {
            ink[j * SIZE + 58..j * SIZE + 211].fill(255);
        }
        assert!(serif(&mut p.clone(), &ink, 194, 187).is_none());
        for j in 160..182 {
            let w = (j - 160) * 16 / 22;
            ink[j * SIZE + 193 - w..j * SIZE + 194 + w].fill(255);
        }
        assert!(serif(&mut p.clone(), &ink, 194, 187).is_some());
        for j in 192..212 {
            ink[j * SIZE + 191..j * SIZE + 196].fill(255);
        }
        assert!(serif(&mut p.clone(), &ink, 194, 187).is_none());
    }

    #[test]
    fn small_voids_only_count_inside_continuous_ink() {
        let mut ink = vec![255; SIZE * SIZE];
        ink[SIZE * 20 + 18] = 0;
        assert_eq!(gaps(&ink, &vec![255; SIZE * SIZE], 18, 20), 1);
        assert_eq!(gaps(&ink, &ink, 18, 20), 0);
    }
}
