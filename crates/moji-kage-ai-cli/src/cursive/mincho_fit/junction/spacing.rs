//! Look for neighboring strokes that overlap different reference components.
//! Keep the T junction fixed throughout the search. The Python pass verifies
//! component correspondence at both resolutions before selecting an outline.
use super::*;
use kurbo::{BezPath, CubicBez, Line, ParamCurve, PathEl, PathSeg, Point, QuadBez, Shape, Vec2};

const N: usize = 128;
fn small(ink: &[u8]) -> Vec<bool> {
    (0..N * N)
        .map(|i| {
            let j = (i / N) * 512 + (i % N) * 2;
            [0, 1, 256, 257]
                .iter()
                .map(|a| ink[j + a] as u16)
                .sum::<u16>()
                >= 510
        })
        .collect()
}

fn neighbors(i: usize) -> impl Iterator<Item = usize> {
    let (x, y) = (i % N, i / N);
    (y.saturating_sub(1)..=(y + 1).min(N - 1))
        .flat_map(move |v| (x.saturating_sub(1)..=(x + 1).min(N - 1)).map(move |u| v * N + u))
}

fn labels(mask: &[bool]) -> (Vec<usize>, usize) {
    let mut ids = vec![0; N * N];
    let mut pending = Vec::new();
    let mut count = 0;
    for start in 0..mask.len() {
        if !mask[start] || ids[start] != 0 {
            continue;
        }
        pending.clear();
        pending.push(start);
        ids[start] = count + 1;
        let mut head = 0;
        while head < pending.len() {
            for i in neighbors(pending[head]) {
                if mask[i] && ids[i] == 0 {
                    ids[i] = count + 1;
                    pending.push(i)
                }
            }
            head += 1;
        }
        if pending.len() >= 4 {
            count += 1
        } else {
            for &i in &pending {
                ids[i] = usize::MAX;
            }
        }
    }
    for id in &mut ids {
        if *id == usize::MAX {
            *id = 0
        }
    }
    (ids, count)
}

struct Contact {
    a: usize,
    b: usize,
    x: f64,
    y: f64,
    direction: Vec2,
}

fn contacts(masks: &[Vec<bool>], reference: &[bool]) -> Vec<Contact> {
    let (ids, count) = labels(reference);
    let mut owners = vec![Vec::new(); N * N];
    let mut regions = Vec::new();
    let mut pixels = BTreeMap::<(usize, usize), Vec<usize>>::new();
    for (a, mask) in masks.iter().enumerate() {
        let mut support = vec![0; count + 1];
        for (&on, &id) in mask.iter().zip(&ids) {
            if on && id > 0 {
                support[id] += 1
            }
        }
        let region = support
            .iter()
            .enumerate()
            .max_by_key(|(_, v)| **v)
            .unwrap()
            .0;
        regions.push(region);
        if support[region] < 4 || support[region] * 4 < support.iter().sum::<usize>() * 3 {
            continue;
        }
        for (i, &on) in mask.iter().enumerate() {
            if !on {
                continue;
            }
            for j in neighbors(i) {
                for &b in &owners[j] {
                    if regions[b] != region {
                        pixels.entry((a, b)).or_default().push(i);
                    }
                }
            }
        }
        for (i, &on) in mask.iter().enumerate() {
            if on {
                owners[i].push(a);
            }
        }
    }
    pixels
        .into_iter()
        .filter_map(|((a, b), v)| {
            let x = v.iter().map(|i| i % N).sum::<usize>() as f64 / v.len() as f64;
            let y = v.iter().map(|i| i / N).sum::<usize>() as f64 / v.len() as f64;
            if v.iter()
                .any(|i| ((i % N) as f64 - x).abs() > 8. || ((i / N) as f64 - y).abs() > 8.)
            {
                return None;
            }
            // Estimate the local normal using the reference, not the
            // overall center of each (possibly very large) component.
            let center = |region| {
                let mut sum = Vec2::ZERO;
                let mut total = 0.;
                for v in (y as usize).saturating_sub(8)..=(y as usize + 8).min(N - 1) {
                    for u in (x as usize).saturating_sub(8)..=(x as usize + 8).min(N - 1) {
                        if ids[v * N + u] != region {
                            continue;
                        }
                        let d = Vec2::new(u as f64 - x, v as f64 - y);
                        let weight = 1. / (1. + d.hypot2());
                        sum += d * weight;
                        total += weight;
                    }
                }
                if total == 0. { None } else { Some(sum / total) }
            };
            let diff = center(regions[a])? - center(regions[b])?;
            if diff.hypot() < 1. {
                return None;
            }
            Some(Contact {
                a,
                b,
                x: x * 2. + 1.,
                y: y * 2. + 1.,
                direction: diff.normalize(),
            })
        })
        .collect()
}

fn variants(t: &Trial, p: &MinchoParams, c: &Contact) -> Vec<Trial> {
    let points = t.stroke.all_points();
    let n = points.len();
    let mut options = Vec::new();
    for (k, j) in [(0, 1), (n - 1, n - 2)] {
        let q = points[k];
        let x = ((q.x - 100.) * p.scale_x + 100. + p.offset_x) * 1.28;
        let y = ((q.y - 100.) * p.scale_y + 100. + p.offset_y) * 1.28;
        if (c.x - x).hypot(c.y - y) > 23. {
            continue;
        }
        let dx = (points[j].x - q.x) * 1.28 * p.scale_x;
        let dy = (points[j].y - q.y) * 1.28 * p.scale_y;
        let length = dx.hypot(dy);
        if length < 4. {
            continue;
        }
        // Shorten an end along its own tangent. A small lateral change is
        // allowed at curved tips only, never on a straight Mincho stem.
        for step in 1..=18 {
            let amount = f64::from(step) * 0.5;
            if amount > length * 0.4 {
                break;
            }
            for side in [0., -0.5, 0.5] {
                if side != 0.
                    && (!matches!(
                        t.stroke,
                        Stroke::QuadCurve { .. } | Stroke::CubicCurve { .. }
                    ) || step % 2 != 0)
                {
                    continue;
                }
                let mut moved = t.clone();
                let mut i = 0;
                moved.stroke.map_points(|v| {
                    i += 1;
                    if i - 1 != k {
                        return v;
                    }
                    P::new(
                        v.x + amount * (dx - side * dy) / (length * 1.28 * p.scale_x),
                        v.y + amount * (dy + side * dx) / (length * 1.28 * p.scale_y),
                    )
                });
                options.push(moved);
            }
        }
    }
    // For a short mark touching a stem, try moving it intact.
    let a = points[0];
    let b = points[n - 1];
    if (a.x - b.x).hypot(a.y - b.y) < 45. {
        for step in 1..=8 {
            let d = f64::from(step) * 0.5 / 1.28;
            for (x, y) in [(d, 0.), (-d, 0.), (0., d), (0., -d)] {
                options.push(t.moved(x, y, false));
            }
        }
    }
    options
}

fn agreement(a: &[u8], b: &[u8]) -> f64 {
    let (mut common, mut union) = (0, 0);
    for (&x, &y) in a.iter().zip(b) {
        common += usize::from(x >= 128 && y >= 128);
        union += usize::from(x >= 128 || y >= 128);
    }
    common as f64 / union.max(1) as f64
}

// Displace only the outline adjacent to the contact. The smoothstep has
// zero derivative at each boundary. At most 5px of displacement over a
// 12px transition bounds the displacement gradient below one.
fn inset(path: &BezPath, c: &Contact, shift: Vec2) -> BezPath {
    let center = Point::new(c.x / 1.28, c.y / 1.28);
    let warp = |q: Point| {
        let t = ((14. - q.distance(center) * 1.28) / 12.).clamp(0., 1.);
        q + shift * (t * t * (3. - 2. * t) / 1.28)
    };
    fn segment(
        out: &mut BezPath,
        seg: PathSeg,
        center: Point,
        warp: &impl Fn(Point) -> Point,
        depth: u8,
    ) {
        let rect = seg.bounding_box();
        let radius = 14. / 1.28;
        if depth < 10
            && rect.width().max(rect.height()) > 1.4
            && rect.x0 < center.x + radius
            && rect.x1 > center.x - radius
            && rect.y0 < center.y + radius
            && rect.y1 > center.y - radius
        {
            let (a, b) = seg.subdivide();
            segment(out, a, center, warp, depth + 1);
            segment(out, b, center, warp, depth + 1);
        } else {
            match seg {
                PathSeg::Line(q) => out.line_to(warp(q.p1)),
                PathSeg::Quad(q) => out.quad_to(warp(q.p1), warp(q.p2)),
                PathSeg::Cubic(q) => out.curve_to(warp(q.p1), warp(q.p2), warp(q.p3)),
            }
        }
    }
    let mut out = BezPath::new();
    let mut start = Point::ORIGIN;
    let mut last = start;
    for &el in path.elements() {
        let seg = match el {
            PathEl::MoveTo(p) => {
                start = p;
                last = p;
                out.move_to(warp(p));
                continue;
            }
            PathEl::LineTo(p) => PathSeg::Line(Line::new(last, p)),
            PathEl::QuadTo(p, q) => PathSeg::Quad(QuadBez::new(last, p, q)),
            PathEl::CurveTo(p, q, r) => PathSeg::Cubic(CubicBez::new(last, p, q, r)),
            PathEl::ClosePath => {
                if last != start {
                    segment(
                        &mut out,
                        PathSeg::Line(Line::new(last, start)),
                        center,
                        &warp,
                        0,
                    )
                }
                out.close_path();
                last = start;
                continue;
            }
        };
        last = seg.end();
        segment(&mut out, seg, center, &warp, 0)
    }
    out
}

fn combine(parts: &[BezPath], c: &Contact, da: f64, db: f64) -> BezPath {
    let mut path = BezPath::new();
    for (i, part) in parts.iter().enumerate() {
        let delta = if i == c.a {
            da
        } else if i == c.b {
            -db
        } else {
            0.
        };
        if delta == 0. {
            path.extend(part.elements().iter().copied())
        } else {
            path.extend(
                inset(part, c, c.direction * delta)
                    .elements()
                    .iter()
                    .copied(),
            )
        }
    }
    path
}

#[allow(clippy::too_many_arguments)]
pub(super) fn search(
    dir: &Path,
    case: &Case,
    trials: &[Trial],
    ctx: &[AnalyzedStroke<'_>],
    p: &MinchoParams,
    target: &[u8],
    before: &[u8],
    ink: &[u8],
) -> Result<(), String> {
    let masks: Vec<_> = trials
        .iter()
        .zip(ctx)
        .map(|(t, a)| small(&rasterize_kage_path(&t.path(a, p), 256)))
        .collect();
    let conflicts = contacts(&masks, &small(target));
    let baseline = agreement(before, target).max(agreement(ink, target));
    let parts: Vec<_> = trials.iter().zip(ctx).map(|(t, a)| t.path(a, p)).collect();
    let original = labels(&small(ink)).1;
    let mut found = Vec::new();
    for c in &conflicts {
        for (mode, i) in [
            ("stroke", c.a),
            ("stroke", c.b),
            ("outline", c.a),
            ("outline", c.b),
            ("paired", c.a),
        ] {
            let mut options = Vec::new();
            let choices: Vec<_> = if mode == "stroke" {
                variants(&trials[i], p, c)
                    .into_iter()
                    .map(|changed| {
                        let mut next = trials.to_vec();
                        next[i] = changed;
                        image(&next, ctx, p)
                    })
                    .collect()
            } else {
                (1..=10)
                    .map(|step| {
                        let d = f64::from(step) * 0.5;
                        combine(
                            &parts,
                            c,
                            if i == c.a { d } else { 0. },
                            if i == c.b || mode == "paired" { d } else { 0. },
                        )
                    })
                    .collect()
            };
            for shape in choices {
                let mask = rasterize_kage_path(&shape, 256);
                if !case.hits.iter().all(|h| h.covered(&mask)) {
                    continue;
                }
                let score = agreement(&mask, target);
                if score < baseline || labels(&small(&mask)).1 <= original {
                    continue;
                }
                let mut far = 0;
                let mut peak = 0;
                for (pos, (&a, &b)) in mask.iter().zip(ink).enumerate() {
                    if a == b {
                        continue;
                    }
                    if ((pos % 256) as f64 - c.x).abs() > 15.
                        || ((pos / 256) as f64 - c.y).abs() > 15.
                    {
                        peak = peak.max(a.abs_diff(b));
                        far += usize::from((a >= 128) != (b >= 128));
                    }
                }
                if peak > 32 || far > 3 {
                    continue;
                }
                options.push((score, mask, shape));
            }
            options.sort_by(|a, b| b.0.total_cmp(&a.0));
            for (score, mask, shape) in options.into_iter().take(3) {
                let svg = shape.to_svg();
                let replay = kurbo::BezPath::from_svg(&svg).map_err(|e| e.to_string())?;
                if rasterize_kage_path(&replay, 256) != mask {
                    return Err("spacing replay mismatch".into());
                }
                found.push((
                    mask,
                    json!({"svg":svg,"score":score,"strokes":[c.a,c.b],"stroke":i,"mode":mode,"x":c.x,"y":c.y}),
                ));
            }
        }
    }
    let path = dir.join(case.index.to_string());
    let mut writer =
        BufWriter::new(fs::File::create(path.with_extension("bin")).map_err(|e| e.to_string())?);
    for (mask, _) in &found {
        writer.write_all(mask).map_err(|e| e.to_string())?
    }
    writer.flush().map_err(|e| e.to_string())?;
    let proposals: Vec<_> = found.into_iter().map(|(_, meta)| meta).collect();
    let meta = json!({"index":case.index,"kage":case.input.kage,"contacts":conflicts.len(),"proposals":proposals});
    fs::write(
        path.with_extension("json"),
        serde_json::to_vec(&meta).map_err(|e| e.to_string())?,
    )
    .map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_contacts_between_distinct_reference_regions_are_candidates() {
        let rect = |left, right| {
            let mut m = vec![false; N * N];
            for y in 40..46 {
                for x in left..right {
                    m[y * N + x] = true;
                }
            }
            m
        };
        let strokes = [rect(32, 49), rect(49, 65)];
        let joined = rect(32, 65);
        assert!(contacts(&strokes, &joined).is_empty());
        let mut reference = joined.clone();
        for y in 40..46 {
            reference[y * N + 48] = false;
            reference[y * N + 49] = false;
        }
        let pairs = contacts(&strokes, &reference);
        assert_eq!(pairs.len(), 1);
        assert!(pairs[0].direction.x > 0.9);
        assert_eq!(labels(&joined).1, 1);
        assert_eq!(labels(&reference).1, 2);
    }

    #[test]
    fn compact_displacement_preserves_distant_vertices_and_closed_contours() {
        let contact = Contact {
            a: 0,
            b: 1,
            x: 128.,
            y: 128.,
            direction: Vec2::new(1., 0.),
        };
        let mut outline = BezPath::new();
        outline.move_to((100., 100.));
        outline.line_to((100., 120.));
        outline.line_to((145., 120.));
        outline.close_path();
        let result = inset(&outline, &contact, Vec2::new(3.84, 0.));
        assert_eq!(result.elements()[0], PathEl::MoveTo(Point::new(103., 100.)));
        assert!(
            result
                .elements()
                .contains(&PathEl::LineTo(Point::new(145., 120.)))
        );
        assert_eq!(result.elements().last(), Some(&PathEl::ClosePath));
    }
}
