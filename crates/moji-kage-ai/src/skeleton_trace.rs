use std::collections::{HashMap, VecDeque};

use kurbo::{CubicBez, ParamCurve, Point as KPoint, QuadBez};
use moji_glyph_io::{connected_components, GlyphFeatures, ScriptHint, TargetGlyph};
use moji_kage::{KageEntry, KageGlyph, KageStroke, Point, StrokeKind};

pub fn trace_target_to_kage(target: &TargetGlyph) -> KageGlyph {
    let f = &target.features_128;
    let strokes = extract_strokes_from_features(f, target.script_hint, 3);
    KageGlyph {
        entries: strokes.into_iter().map(KageEntry::Stroke).collect(),
    }
}

pub fn extract_strokes_from_mask(
    mask_128: &[f32],
    sdf_128: &[f32],
    script_hint: ScriptHint,
    min_chain_px: usize,
) -> Vec<KageStroke> {
    let feat = moji_glyph_io::extract_features_from_ink(mask_128, 128);
    extract_strokes_from_grid(&feat.skeleton, sdf_128, 128, script_hint, min_chain_px)
}

pub fn extract_strokes_from_features(
    feat: &GlyphFeatures,
    script_hint: ScriptHint,
    min_chain_px: usize,
) -> Vec<KageStroke> {
    extract_strokes_from_grid(&feat.skeleton, &feat.sdf, feat.size as usize, script_hint, min_chain_px)
}

fn extract_strokes_from_grid(
    skeleton: &[f32],
    sdf: &[f32],
    size: usize,
    script_hint: ScriptHint,
    min_chain_px: usize,
) -> Vec<KageStroke> {
    let mut skel: Vec<bool> = skeleton.iter().map(|&v| v > 0.5).collect();
    if skel.iter().all(|&b| !b) {
        return Vec::new();
    }

    // Prune tiny noisy 1..3px spurs attached to junctions.
    prune_short_spurs(&mut skel, size, 3);

    let chains = trace_continuous_chains(&skel, sdf, size);
    let scale = 200.0 / size as f32;
    let sdf_px_scale = (size as f32) / 4.0;

    let mut strokes = Vec::new();
    for chain in chains {
        if chain.len() < min_chain_px {
            // Check if it is an isolated dot (like dakuten or radical dot)
            if chain.len() >= 2 {
                let p0 = to_kage_pt(chain[0], scale);
                let p1 = to_kage_pt(*chain.last().unwrap(), scale);
                let mid = p0.lerp(p1, 0.5);
                let p_ctrl = Point::new(mid.x + 2.0, mid.y + 1.0);
                strokes.push(KageStroke::new(StrokeKind::Curve, 7, 8, vec![p0, p_ctrl, p1]));
            }
            continue;
        }
        let pts_kage: Vec<Point> = chain.iter().map(|&xy| to_kage_pt(xy, scale)).collect();
        let widths_kage: Vec<f32> = chain
            .iter()
            .map(|&(x, y)| {
                let s = sdf[y * size + x];
                ((-s) * sdf_px_scale * scale).max(1.2)
            })
            .collect();

        let stroke = fit_kage_stroke(&pts_kage, &widths_kage, script_hint);
        strokes.push(stroke);
    }

    if strokes.is_empty() {
        // Fallback: fit bounding centroids of connected components as short dots
        let bin: Vec<bool> = skeleton.iter().map(|&v| v > 0.5).collect();
        let (labels, cc) = connected_components(&bin, size, size);
        for lbl in 1..=cc {
            let mut min_x = size;
            let mut max_x = 0usize;
            let mut min_y = size;
            let mut max_y = 0usize;
            for y in 0..size {
                for x in 0..size {
                    if labels[y * size + x] == lbl as u32 {
                        min_x = min_x.min(x);
                        max_x = max_x.max(x);
                        min_y = min_y.min(y);
                        max_y = max_y.max(y);
                    }
                }
            }
            if max_x >= min_x && max_y >= min_y {
                let p0 = to_kage_pt((min_x, min_y), scale);
                let p1 = to_kage_pt((max_x.max(min_x + 2), max_y.max(min_y + 2)), scale);
                strokes.push(KageStroke::new(StrokeKind::Straight, 0, 0, vec![p0, p1]));
            }
        }
    }

    strokes
}

fn to_kage_pt((x, y): (usize, usize), scale: f32) -> Point {
    Point::new((x as f32 + 0.5) * scale, (y as f32 + 0.5) * scale)
}

fn neighbors8(skel: &[bool], size: usize, x: usize, y: usize) -> Vec<(usize, usize)> {
    let mut out = Vec::with_capacity(8);
    for dy in -1isize..=1 {
        for dx in -1isize..=1 {
            if dx == 0 && dy == 0 {
                continue;
            }
            let nx = x as isize + dx;
            let ny = y as isize + dy;
            if nx >= 0 && ny >= 0 && (nx as usize) < size && (ny as usize) < size {
                let ux = nx as usize;
                let uy = ny as usize;
                if skel[uy * size + ux] {
                    out.push((ux, uy));
                }
            }
        }
    }
    out
}

fn prune_short_spurs(skel: &mut [bool], size: usize, max_spur_len: usize) {
    for _pass in 0..2 {
        let mut endpoints = Vec::new();
        for y in 0..size {
            for x in 0..size {
                if skel[y * size + x] && neighbors8(skel, size, x, y).len() == 1 {
                    endpoints.push((x, y));
                }
            }
        }
        for ep in endpoints {
            if !skel[ep.1 * size + ep.0] {
                continue;
            }
            let mut path = vec![ep];
            let mut prev = None;
            let mut cur = ep;
            let mut hit_junction = false;
            for _ in 0..max_spur_len {
                let nbs: Vec<_> = neighbors8(skel, size, cur.0, cur.1)
                    .into_iter()
                    .filter(|&p| Some(p) != prev)
                    .collect();
                if nbs.len() >= 2 {
                    hit_junction = true;
                    break;
                }
                if nbs.is_empty() {
                    break;
                }
                prev = Some(cur);
                cur = nbs[0];
                if neighbors8(skel, size, cur.0, cur.1).len() >= 3 {
                    hit_junction = true;
                    break;
                }
                path.push(cur);
            }
            if hit_junction && path.len() <= max_spur_len {
                for (px, py) in path {
                    skel[py * size + px] = false;
                }
            }
        }
    }
}

fn trace_continuous_chains(
    skel: &[bool],
    sdf: &[f32],
    size: usize,
) -> Vec<Vec<(usize, usize)>> {
    // Build edge-visited tracking between adjacent skeleton pixels
    let mut adj: HashMap<(usize, usize), Vec<(usize, usize)>> = HashMap::new();
    for y in 0..size {
        for x in 0..size {
            if skel[y * size + x] {
                adj.insert((x, y), neighbors8(skel, size, x, y));
            }
        }
    }

    let mut visited_edge: HashMap<((usize, usize), (usize, usize)), bool> = HashMap::new();
    let edge_key = |a: (usize, usize), b: (usize, usize)| {
        if a <= b { (a, b) } else { (b, a) }
    };

    let mut chains = Vec::new();
    // Order seed points: endpoints (deg == 1) top-left first, then remaining nodes (loops)
    let mut seeds: Vec<(usize, usize)> = adj
        .iter()
        .filter(|(_, nbs)| nbs.len() == 1)
        .map(|(&pt, _)| pt)
        .collect();
    seeds.sort_by_key(|&(x, y)| (y, x));

    let mut all_nodes: Vec<(usize, usize)> = adj.keys().copied().collect();
    all_nodes.sort_by_key(|&(x, y)| (y, x));
    seeds.extend(all_nodes);

    for start in seeds {
        let nbs = match adj.get(&start) {
            Some(n) => n.clone(),
            None => continue,
        };
        for nb in nbs {
            let k0 = edge_key(start, nb);
            if *visited_edge.get(&k0).unwrap_or(&false) {
                continue;
            }
            visited_edge.insert(k0, true);
            let mut chain = vec![start, nb];
            let mut prev = start;
            let mut cur = nb;

            loop {
                let cur_nbs = &adj[&cur];
                let candidates: Vec<(usize, usize)> = cur_nbs
                    .iter()
                    .copied()
                    .filter(|&nxt| nxt != prev && !*visited_edge.get(&edge_key(cur, nxt)).unwrap_or(&false))
                    .collect();
                if candidates.is_empty() {
                    break;
                }

                // Incoming direction over last up to 4 steps for smooth crossing continuity
                let lookback = chain.len().saturating_sub(5);
                let ref_pt = chain[lookback];
                let in_dx = cur.0 as f32 - ref_pt.0 as f32;
                let in_dy = cur.1 as f32 - ref_pt.1 as f32;
                let in_len = (in_dx * in_dx + in_dy * in_dy).sqrt().max(1e-4);
                let in_ux = in_dx / in_len;
                let in_uy = in_dy / in_len;
                let cur_w = -sdf[cur.1 * size + cur.0];

                let mut best_nxt = candidates[0];
                let mut best_cost = f32::INFINITY;
                for &cand in &candidates {
                    let dx = cand.0 as f32 - cur.0 as f32;
                    let dy = cand.1 as f32 - cur.1 as f32;
                    let len = (dx * dx + dy * dy).sqrt().max(1e-4);
                    let dot = ((dx / len) * in_ux + (dy / len) * in_uy).clamp(-1.0, 1.0);
                    let angle_cost = 1.0 - dot; // 0 = straight ahead, 2 = U-turn
                    let w_diff = ((-sdf[cand.1 * size + cand.0]) - cur_w).abs();
                    let cost = angle_cost + 0.4 * w_diff;
                    if cost < best_cost {
                        best_cost = cost;
                        best_nxt = cand;
                    }
                }

                // Stop at very sharp corners (>115 deg) in Kanji so L-turns can be separate or bend-fitted cleanly
                // Wait: keeping < 120 deg bends intact lets fit_kage_stroke pick Bend(3) or Cubic(6) for Kana!
                if best_cost > 1.55 {
                    break;
                }

                visited_edge.insert(edge_key(cur, best_nxt), true);
                chain.push(best_nxt);
                prev = cur;
                cur = best_nxt;
                if cur == start {
                    break;
                }
            }
            chains.push(chain);
        }
    }

    // Merge tiny collinear fragments whose endpoints are within 4px and aligned
    merge_collinear_fragments(chains)
}

fn merge_collinear_fragments(mut chains: Vec<Vec<(usize, usize)>>) -> Vec<Vec<(usize, usize)>> {
    if chains.len() <= 1 {
        return chains;
    }
    let mut merged = true;
    while merged {
        merged = false;
        'outer: for i in 0..chains.len() {
            if chains[i].len() < 3 {
                continue;
            }
            for j in (i + 1)..chains.len() {
                if chains[j].len() < 3 {
                    continue;
                }
                let a_end = *chains[i].last().unwrap();
                let b_start = chains[j][0];
                let dx = b_start.0 as f32 - a_end.0 as f32;
                let dy = b_start.1 as f32 - a_end.1 as f32;
                if dx * dx + dy * dy <= 16.0 {
                    let a_prev = chains[i][chains[i].len() - 3];
                    let b_next = chains[j][2.min(chains[j].len() - 1)];
                    let u1 = normalize_pt_diff(a_prev, a_end);
                    let u2 = normalize_pt_diff(b_start, b_next);
                    if u1.0 * u2.0 + u1.1 * u2.1 > 0.85 {
                        let tail = chains.remove(j);
                        chains[i].extend(tail);
                        merged = true;
                        break 'outer;
                    }
                }
            }
        }
    }
    chains
}

fn normalize_pt_diff(a: (usize, usize), b: (usize, usize)) -> (f32, f32) {
    let dx = b.0 as f32 - a.0 as f32;
    let dy = b.1 as f32 - a.1 as f32;
    let l = (dx * dx + dy * dy).sqrt().max(1e-4);
    (dx / l, dy / l)
}

fn fit_kage_stroke(pts: &[Point], widths: &[f32], script_hint: ScriptHint) -> KageStroke {
    let p_start = pts[0];
    let p_end = *pts.last().unwrap();
    let (head, tail) = infer_head_tail(pts, widths, script_hint);

    // Total arc length & chord length
    let chord = p_start.dist(p_end);
    let arc_len: f32 = pts.windows(2).map(|w| w[0].dist(w[1])).sum();
    let (max_dev, max_idx) = max_chord_deviation(pts, p_start, p_end);

    // 1. Closed loop or large curvature or Kana/Kuzushiji inflection -> Cubic Bezier (6)
    let inflections = count_curvature_sign_changes(pts);
    if chord < arc_len * 0.45 || inflections >= 1 || (script_hint != ScriptHint::Kanji && max_dev > 7.0) {
        let (c1, c2) = fit_cubic_controls(pts);
        return KageStroke::new(StrokeKind::Cubic, head, tail, vec![p_start, c1, c2, p_end]);
    }

    // 2. Nearly straight line -> Straight (1)
    if max_dev <= 3.6 {
        return KageStroke::new(StrokeKind::Straight, head, tail, vec![p_start, p_end]);
    }

    // 3. Vertical-then-left-sweep check (KAGE kind 7)
    if is_vertical_then_sweep(pts, max_idx) {
        let p_split = pts[max_idx];
        let p_ctrl = pts[(max_idx + pts.len() - 1) / 2];
        return KageStroke::new(
            StrokeKind::VertCurve,
            head,
            7,
            vec![p_start, p_split, p_ctrl, p_end],
        );
    }

    // 4. Sharp elbow corner -> Bend (3) or Otsu (4) vs smooth Curve (2)
    let corner_angle = corner_sharpness_cos(pts, max_idx);
    if corner_angle < 0.35 && pts.len() >= 6 {
        let elbow = pts[max_idx];
        // Check if corner turns sharply rightward after going down/left (Otsu-like)
        if p_end.x > elbow.x + 15.0 && elbow.y > p_start.y + 15.0 && p_end.y >= elbow.y - 12.0 {
            return KageStroke::new(StrokeKind::Otsu, head, tail, vec![p_start, elbow, p_end]);
        }
        return KageStroke::new(StrokeKind::Bend, head, tail, vec![p_start, elbow, p_end]);
    }

    // 5. Quadratic Bezier fit -> Curve (2)
    let ctrl = fit_quad_control(pts);
    let q_err = quad_fit_rms_error(pts, p_start, ctrl, p_end);
    if q_err <= 4.5 {
        KageStroke::new(StrokeKind::Curve, head, tail, vec![p_start, ctrl, p_end])
    } else {
        let (c1, c2) = fit_cubic_controls(pts);
        KageStroke::new(StrokeKind::Cubic, head, tail, vec![p_start, c1, c2, p_end])
    }
}

fn infer_head_tail(pts: &[Point], widths: &[f32], script_hint: ScriptHint) -> (u32, u32) {
    let n = pts.len();
    let dx = pts[n - 1].x - pts[0].x;
    let dy = pts[n - 1].y - pts[0].y;

    let head = if n >= 4 && widths[0] < widths[n / 3] * 0.58 {
        7
    } else if script_hint == ScriptHint::Kana || script_hint == ScriptHint::Kuzushiji {
        if widths[0] < widths[n / 2] * 0.72 { 7 } else { 8 }
    } else {
        0
    };

    let tail = if n >= 5 && widths[n - 1] < widths[n / 2] * 0.52 {
        // Tapered sweep
        7
    } else if dx > 12.0 && dy > 12.0 && n >= 5 && widths[n * 3 / 4] > widths[n - 1] * 1.3 {
        4
    } else if script_hint == ScriptHint::Kana || script_hint == ScriptHint::Kuzushiji {
        if widths[n - 1] < widths[n / 2] * 0.65 { 7 } else { 8 }
    } else {
        0
    };

    (head, tail)
}

fn max_chord_deviation(pts: &[Point], a: Point, b: Point) -> (f32, usize) {
    let dx = b.x - a.x;
    let dy = b.y - a.y;
    let denom = (dx * dx + dy * dy).sqrt();
    let mut best = 0.0f32;
    let mut best_i = pts.len() / 2;
    for (i, &p) in pts.iter().enumerate() {
        let d = if denom < 1e-3 {
            a.dist(p)
        } else {
            ((dy * p.x - dx * p.y + b.x * a.y - b.y * a.x).abs()) / denom
        };
        if d > best {
            best = d;
            best_i = i;
        }
    }
    (best, best_i)
}

fn count_curvature_sign_changes(pts: &[Point]) -> usize {
    if pts.len() < 9 {
        return 0;
    }
    let step = (pts.len() / 6).max(2);
    let mut signs = Vec::new();
    for i in step..(pts.len() - step) {
        let a = pts[i - step];
        let b = pts[i];
        let c = pts[i + step];
        let cross = (b.x - a.x) * (c.y - b.y) - (b.y - a.y) * (c.x - b.x);
        if cross.abs() > 14.0 {
            signs.push(cross > 0.0);
        }
    }
    signs.windows(2).filter(|w| w[0] != w[1]).count()
}

fn corner_sharpness_cos(pts: &[Point], idx: usize) -> f32 {
    if idx < 2 || idx + 2 >= pts.len() {
        return 1.0;
    }
    let a = pts[idx.saturating_sub(4)];
    let b = pts[idx];
    let c = pts[(idx + 4).min(pts.len() - 1)];
    let v1x = b.x - a.x;
    let v1y = b.y - a.y;
    let v2x = c.x - b.x;
    let v2y = c.y - b.y;
    let l1 = (v1x * v1x + v1y * v1y).sqrt().max(1e-4);
    let l2 = (v2x * v2x + v2y * v2y).sqrt().max(1e-4);
    (v1x * v2x + v1y * v2y) / (l1 * l2)
}

fn is_vertical_then_sweep(pts: &[Point], max_idx: usize) -> bool {
    if pts.len() < 8 || max_idx < 3 || max_idx + 3 >= pts.len() {
        return false;
    }
    let p0 = pts[0];
    let pm = pts[max_idx];
    let p1 = *pts.last().unwrap();
    let dx1 = (pm.x - p0.x).abs();
    let dy1 = pm.y - p0.y;
    dy1 > 18.0 && dx1 < 8.0 && p1.x < pm.x - 10.0 && p1.y >= pm.y
}

/// Least-squares quadratic Bezier midpoint control point with fixed endpoints p0 and p2.
fn fit_quad_control(pts: &[Point]) -> Point {
    let p0 = pts[0];
    let p2 = *pts.last().unwrap();
    let n = pts.len();
    let mut num_x = 0.0f32;
    let mut num_y = 0.0f32;
    let mut den = 0.0f32;

    for (i, &p) in pts.iter().enumerate() {
        let t = i as f32 / (n - 1).max(1) as f32;
        let omt = 1.0 - t;
        let w = 2.0 * omt * t;
        let rx = p.x - omt * omt * p0.x - t * t * p2.x;
        let ry = p.y - omt * omt * p0.y - t * t * p2.y;
        num_x += w * rx;
        num_y += w * ry;
        den += w * w;
    }

    if den < 1e-4 {
        p0.lerp(p2, 0.5)
    } else {
        Point::new((num_x / den).clamp(0.0, 200.0), (num_y / den).clamp(0.0, 200.0))
    }
}

/// Least-squares cubic Bezier control points c1, c2 with fixed endpoints p0 and p3.
fn fit_cubic_controls(pts: &[Point]) -> (Point, Point) {
    let p0 = pts[0];
    let p3 = *pts.last().unwrap();
    let n = pts.len();

    let mut a11 = 0.0f64;
    let mut a12 = 0.0f64;
    let mut a22 = 0.0f64;
    let mut bx1 = 0.0f64;
    let mut by1 = 0.0f64;
    let mut bx2 = 0.0f64;
    let mut by2 = 0.0f64;

    for (i, &p) in pts.iter().enumerate() {
        let t = i as f64 / (n - 1).max(1) as f64;
        let omt = 1.0 - t;
        let b0 = omt * omt * omt;
        let b1 = 3.0 * omt * omt * t;
        let b2 = 3.0 * omt * t * t;
        let b3 = t * t * t;
        let rx = p.x as f64 - b0 * p0.x as f64 - b3 * p3.x as f64;
        let ry = p.y as f64 - b0 * p0.y as f64 - b3 * p3.y as f64;
        a11 += b1 * b1;
        a12 += b1 * b2;
        a22 += b2 * b2;
        bx1 += b1 * rx;
        by1 += b1 * ry;
        bx2 += b2 * rx;
        by2 += b2 * ry;
    }

    let det = a11 * a22 - a12 * a12;
    if det.abs() < 1e-6 {
        return (p0.lerp(p3, 0.33), p0.lerp(p3, 0.67));
    }
    let c1x = ((a22 * bx1 - a12 * bx2) / det).clamp(0.0, 200.0) as f32;
    let c1y = ((a22 * by1 - a12 * by2) / det).clamp(0.0, 200.0) as f32;
    let c2x = ((a11 * bx2 - a12 * bx1) / det).clamp(0.0, 200.0) as f32;
    let c2y = ((a11 * by2 - a12 * by1) / det).clamp(0.0, 200.0) as f32;
    (Point::new(c1x, c1y), Point::new(c2x, c2y))
}

fn quad_fit_rms_error(pts: &[Point], p0: Point, c: Point, p2: Point) -> f32 {
    let q = QuadBez::new(
        KPoint::new(p0.x as f64, p0.y as f64),
        KPoint::new(c.x as f64, c.y as f64),
        KPoint::new(p2.x as f64, p2.y as f64),
    );
    let n = pts.len().max(2);
    let mut sum = 0.0f32;
    for (i, &p) in pts.iter().enumerate() {
        let t = i as f64 / (n - 1) as f64;
        let qp = q.eval(t);
        let dx = p.x - qp.x as f32;
        let dy = p.y - qp.y as f32;
        sum += dx * dx + dy * dy;
    }
    (sum / n as f32).sqrt()
}

#[allow(dead_code)]
fn _keep_cubic_in_scope(_c: CubicBez) {}
#[allow(dead_code)]
fn _keep_vecdeque_in_scope(_q: VecDeque<usize>) {}
