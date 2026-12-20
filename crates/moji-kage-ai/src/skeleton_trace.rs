use std::collections::{HashMap, HashSet, VecDeque};

use kurbo::{CubicBez, ParamCurve, Point as KPoint, QuadBez};
use moji_glyph_io::{GlyphFeatures, ScriptHint, TargetGlyph, connected_components};
use moji_kage_engine::{FontStyle, StyleParams, raster::rasterize_doc_glyph as rasterize_glyph};
use moji_kage_format::GlyphStore as ComponentStore;
use moji_kage_format::doc::{KageEntry, KageGlyph, KageStroke, Point, StrokeKind};

use crate::eval::{QualityReport, evaluate_kage};
use crate::optimizer::{OptimizeConfig, optimize_kage};

pub fn effective_script_hint(target: &TargetGlyph) -> ScriptHint {
    if target.script_hint == ScriptHint::Kana
        || (target.script_hint != ScriptHint::Kuzushiji
            && target.curve_ratio >= 0.86
            && target.features_64.ink_ratio <= 0.24)
    {
        ScriptHint::Kana
    } else {
        target.script_hint
    }
}

pub fn trace_target_with_hint(target: &TargetGlyph, hint: ScriptHint) -> KageGlyph {
    let f = &target.features_128;
    let strokes = extract_strokes_from_features(f, hint, 4);
    KageGlyph {
        entries: strokes.into_iter().map(KageEntry::Stroke).collect(),
    }
}

pub fn trace_target_to_kage(target: &TargetGlyph) -> KageGlyph {
    trace_target_with_hint(target, target.script_hint)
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
    extract_strokes_from_grid(
        &feat.skeleton,
        &feat.sdf,
        feat.size as usize,
        script_hint,
        min_chain_px,
    )
}

fn is_truly_isolated_chain(skel: &[bool], size: usize, chain: &[(usize, usize)]) -> bool {
    let set: HashSet<(usize, usize)> = chain.iter().copied().collect();
    for &(cx, cy) in chain {
        for (nx, ny) in neighbors8(skel, size, cx, cy) {
            if !set.contains(&(nx, ny)) {
                return false;
            }
        }
    }
    true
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

    // Prune noisy 1..4px spurs attached to junctions across 2 passes.
    prune_short_spurs(&mut skel, size, 4);

    let chains = trace_continuous_chains(&skel, sdf, size, script_hint);
    let scale = 200.0 / size as f32;
    let sdf_px_scale = (size as f32) / 4.0;

    let mut strokes = Vec::new();
    for chain in chains {
        if chain.len() < min_chain_px {
            // Only emit a short dot stroke if the fragment is truly disconnected from other strokes
            if chain.len() >= 2 && is_truly_isolated_chain(&skel, size, &chain) {
                let p0 = to_kage_pt(chain[0], scale);
                let p1 = to_kage_pt(*chain.last().unwrap(), scale);
                if p0.dist(p1) >= 4.0 {
                    let mid = p0.lerp(p1, 0.5);
                    let p_ctrl = Point::new(mid.x + 2.0, mid.y + 1.0);
                    strokes.push(KageStroke::new(
                        StrokeKind::Curve,
                        7,
                        8,
                        vec![p0, p_ctrl, p1],
                    ));
                }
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

        if script_hint == ScriptHint::Kanji && pts_kage.len() >= 10 {
            let p0 = pts_kage[0];
            let p1 = pts_kage[pts_kage.len() - 1];
            let dx = p1.x - p0.x;
            let dy = p1.y - p0.y;
            let chord = (dx * dx + dy * dy).sqrt();
            let arc_len: f32 = pts_kage
                .windows(2)
                .map(|w| ((w[1].x - w[0].x).powi(2) + (w[1].y - w[0].y).powi(2)).sqrt())
                .sum();
            if chord < arc_len * 0.45 {
                let mut max_idx = 0usize;
                let mut max_d = -1.0f32;
                let seg_len_sq = dx * dx + dy * dy;
                for (i, &p) in pts_kage.iter().enumerate() {
                    let d = if chord < 8.0 || seg_len_sq <= 1e-4 {
                        ((p.x - p0.x).powi(2) + (p.y - p0.y).powi(2)).sqrt()
                    } else {
                        let t =
                            (((p.x - p0.x) * dx + (p.y - p0.y) * dy) / seg_len_sq).clamp(0.0, 1.0);
                        let px = p0.x + t * dx;
                        let py = p0.y + t * dy;
                        ((p.x - px).powi(2) + (p.y - py).powi(2)).sqrt()
                    };
                    if d > max_d {
                        max_d = d;
                        max_idx = i;
                    }
                }
                if max_idx >= 3 && max_idx + 3 < pts_kage.len() {
                    strokes.push(fit_kage_stroke(
                        &pts_kage[..=max_idx],
                        &widths_kage[..=max_idx],
                        script_hint,
                    ));
                    strokes.push(fit_kage_stroke(
                        &pts_kage[max_idx..],
                        &widths_kage[max_idx..],
                        script_hint,
                    ));
                    continue;
                }
            }
        }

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

    let mut out = dedup_tiny_overlapping_strokes(strokes);
    if matches!(script_hint, ScriptHint::Kanji | ScriptHint::Unknown) {
        refine_connected_endpoints(&mut out);
    }
    out
}

fn pt_to_seg_dist_t(p: Point, a: Point, b: Point) -> (f32, f32) {
    let abx = b.x - a.x;
    let aby = b.y - a.y;
    let len2 = abx * abx + aby * aby;
    if len2 <= 1e-4 {
        return (p.dist(a), 0.0);
    }
    let t = (((p.x - a.x) * abx + (p.y - a.y) * aby) / len2).clamp(0.0, 1.0);
    let proj = Point::new(a.x + t * abx, a.y + t * aby);
    (p.dist(proj), t)
}

fn pt_to_stroke_dist_t(p: Point, other: &KageStroke) -> (f32, f32) {
    let seg_cnt = other.points.len().saturating_sub(1);
    if seg_cnt == 0 {
        return (f32::INFINITY, 0.0);
    }
    let mut best_d = f32::INFINITY;
    let mut best_t = 0.0f32;
    for (seg_idx, win) in other.points.windows(2).enumerate() {
        let (d, t) = pt_to_seg_dist_t(p, win[0], win[1]);
        if d < best_d {
            best_d = d;
            best_t = (seg_idx as f32 + t) / seg_cnt as f32;
        }
    }
    (best_d, best_t)
}

fn stroke_bounds(s: &KageStroke) -> (f32, f32, f32, f32) {
    let mut min_x = f32::INFINITY;
    let mut max_x = f32::NEG_INFINITY;
    let mut min_y = f32::INFINITY;
    let mut max_y = f32::NEG_INFINITY;
    for p in &s.points {
        min_x = min_x.min(p.x);
        max_x = max_x.max(p.x);
        min_y = min_y.min(p.y);
        max_y = max_y.max(p.y);
    }
    (min_x, max_x, min_y, max_y)
}

/// Convert open `head=0`/`tail=0` endpoint codes at box corners and T-junctions
/// into KAGE connection codes (`2`, `12`, `22`, `13`, `23`) so `mincho-v2` does not
/// emit oversized interior uroko triangles or protruding vertical slants inside junctions.
pub fn refine_connected_endpoints(strokes: &mut [KageStroke]) {
    if strokes.len() <= 1 {
        return;
    }
    let snapshot: Vec<KageStroke> = strokes.to_vec();
    let bounds: Vec<(f32, f32, f32, f32)> = snapshot.iter().map(stroke_bounds).collect();

    for (i, s) in strokes.iter_mut().enumerate() {
        if s.points.len() < 2 {
            continue;
        }
        match s.kind {
            StrokeKind::Straight => {
                let p0 = s.points[0];
                let p1 = s.points[1];
                let dx = p1.x - p0.x;
                let dy = p1.y - p0.y;
                if dy.abs() <= 8.0 && dx.abs() >= 12.0 {
                    for (is_head, ep) in [(true, p0), (false, p1)] {
                        let code = if is_head { s.head } else { s.tail };
                        if code != 0 {
                            continue;
                        }
                        for (j, other) in snapshot.iter().enumerate() {
                            if i == j || other.points.len() < 2 {
                                continue;
                            }
                            let (omin_x, omax_x, omin_y, omax_y) = bounds[j];
                            if (omax_y - omin_y) < 12.0 && (omax_x - omin_x) >= 12.0 {
                                continue;
                            }
                            let (dist, _) = pt_to_stroke_dist_t(ep, other);
                            if dist <= 7.5 {
                                if is_head {
                                    s.head = 2;
                                } else {
                                    s.tail = 2;
                                }
                                break;
                            }
                        }
                    }
                    // Strict naturalness parity: enclosed box interior uroko & split-bar uroko.
                    let (left_pt, right_pt, right_is_tail) = if p0.x <= p1.x {
                        (p0, p1, true)
                    } else {
                        (p1, p0, false)
                    };
                    let right_code = if right_is_tail { s.tail } else { s.head };
                    if right_code == 0 && (right_pt.x - left_pt.x) >= 10.0 && dy.abs() <= 6.0 {
                        let mut clear_uroko = false;
                        for (j, other) in snapshot.iter().enumerate() {
                            if i == j || other.points.len() < 2 {
                                continue;
                            }
                            // Interior uroko against a vertical-ish wall segment.
                            for seg in other.points.windows(2) {
                                let (a, b) = (seg[0], seg[1]);
                                if (b.y - a.y).abs() < 16.0 || (b.x - a.x).abs() > 10.0 {
                                    continue;
                                }
                                let (ymin, ymax) = (a.y.min(b.y), a.y.max(b.y));
                                if !(ymin + 3.0 <= right_pt.y && right_pt.y <= ymax - 3.0) {
                                    continue;
                                }
                                let t = (right_pt.y - a.y) / (b.y - a.y);
                                let wx = a.x + t * (b.x - a.x);
                                let gap = wx - right_pt.x;
                                if (-3.5..=8.5).contains(&gap) {
                                    if gap.abs() <= 4.0 {
                                        clear_uroko = true;
                                        break;
                                    }
                                    // Enclosed box bar (e.g. GJ008108 #6 inside 自).
                                    'left_wall: for (m, ms) in snapshot.iter().enumerate() {
                                        if m == i || m == j || ms.points.len() < 2 {
                                            continue;
                                        }
                                        for mseg in ms.points.windows(2) {
                                            let (ma, mb) = (mseg[0], mseg[1]);
                                            if (mb.y - ma.y).abs() < 14.0
                                                || (mb.x - ma.x).abs() > 10.0
                                            {
                                                continue;
                                            }
                                            let (mymin, mymax) = (ma.y.min(mb.y), ma.y.max(mb.y));
                                            if mymin - 4.0 <= left_pt.y
                                                && left_pt.y <= mymax + 4.0
                                            {
                                                let mt = ((left_pt.y - ma.y) / (mb.y - ma.y))
                                                    .clamp(0.0, 1.0);
                                                let mwx = ma.x + mt * (mb.x - ma.x);
                                                if (mwx - left_pt.x).abs() <= 6.0 {
                                                    clear_uroko = true;
                                                    break 'left_wall;
                                                }
                                            }
                                        }
                                    }
                                    if clear_uroko {
                                        break;
                                    }
                                }
                            }
                            if clear_uroko {
                                break;
                            }
                            // Split-bar uroko: collinear overlapping or head=2 continuation.
                            if other.kind == StrokeKind::Straight && other.points.len() >= 2 {
                                let (op0, op1) = (other.points[0], other.points[1]);
                                let odx = op1.x - op0.x;
                                let ody = op1.y - op0.y;
                                if odx >= 10.0
                                    && ody.abs() <= 6.0
                                    && (op0.y - right_pt.y).abs() <= 2.0
                                {
                                    let x_gap = op0.x - right_pt.x;
                                    let overlaps = (-6.0..=-0.5).contains(&x_gap);
                                    let connected = (-6.0..=8.0).contains(&x_gap)
                                        && other.head % 100 == 2;
                                    if overlaps || connected {
                                        clear_uroko = true;
                                        break;
                                    }
                                }
                            }
                        }
                        if clear_uroko {
                            if right_is_tail {
                                s.tail = 2;
                            } else {
                                s.head = 2;
                            }
                        }
                    }
                } else if dx.abs() <= 8.0 && dy.abs() >= 12.0 {
                    let top_is_head = p0.y <= p1.y;
                    let (top_pt, bot_pt) = if top_is_head { (p0, p1) } else { (p1, p0) };
                    let mut top_code = if top_is_head { s.head } else { s.tail };
                    let mut bot_code = if top_is_head { s.tail } else { s.head };

                    for (j, other) in snapshot.iter().enumerate() {
                        if i == j || other.points.len() < 2 {
                            continue;
                        }
                        let (omin_x, omax_x, _, _) = bounds[j];
                        if (omax_x - omin_x) < 12.0 {
                            continue;
                        }
                        if top_code == 0 {
                            let (dist, t) = pt_to_stroke_dist_t(top_pt, other);
                            if dist <= 7.5 {
                                if (0.08..=0.92).contains(&t) {
                                    top_code = 2;
                                } else if (top_pt.x - omin_x).abs() <= 8.5
                                    && omax_x > top_pt.x + 10.0
                                {
                                    top_code = 12;
                                } else if (top_pt.x - omax_x).abs() <= 8.5
                                    && omin_x < top_pt.x - 10.0
                                {
                                    top_code = 22;
                                }
                            }
                        }
                        if bot_code == 0 {
                            let (dist, t) = pt_to_stroke_dist_t(bot_pt, other);
                            if dist <= 7.5 {
                                if (0.08..=0.92).contains(&t) {
                                    bot_code = 2;
                                } else if (bot_pt.x - omin_x).abs() <= 8.5
                                    && omax_x > bot_pt.x + 10.0
                                {
                                    bot_code = 13;
                                } else if (bot_pt.x - omax_x).abs() <= 8.5
                                    && omin_x < bot_pt.x - 10.0
                                {
                                    bot_code = 23;
                                }
                            }
                        }
                    }

                    if top_is_head {
                        s.head = top_code;
                        s.tail = bot_code;
                    } else {
                        s.tail = top_code;
                        s.head = bot_code;
                    }
                }
            }
            StrokeKind::Curve | StrokeKind::Bend if s.head == 0 => {
                let ep = s.points[0];
                for (j, other) in snapshot.iter().enumerate() {
                    if i == j || other.points.len() < 2 {
                        continue;
                    }
                    let (dist, t) = pt_to_stroke_dist_t(ep, other);
                    if dist <= 6.5 && (0.10..=0.90).contains(&t) {
                        s.head = 2;
                        break;
                    }
                }
            }
            _ => {}
        }
    }
}

fn stroke_chord(s: &KageStroke) -> f32 {
    if s.points.len() >= 2 {
        s.points[0].dist(*s.points.last().unwrap())
    } else {
        0.0
    }
}

fn near_longer_stroke(mid: Point, other: &KageStroke, radius: f32) -> bool {
    if other.points.len() < 2 {
        return false;
    }
    let overall_mid = other.points[0].lerp(*other.points.last().unwrap(), 0.5);
    if mid.dist(overall_mid) <= radius {
        return true;
    }
    for win in other.points.windows(2) {
        let a = win[0];
        let b = win[1];
        for step in 0..=6 {
            let t = step as f32 / 6.0;
            if mid.dist(a.lerp(b, t)) <= radius {
                return true;
            }
        }
    }
    false
}

fn dedup_tiny_overlapping_strokes(strokes: Vec<KageStroke>) -> Vec<KageStroke> {
    if strokes.len() <= 1 {
        return strokes;
    }
    let chords: Vec<f32> = strokes.iter().map(stroke_chord).collect();
    let mut keep = vec![true; strokes.len()];
    for i in 0..strokes.len() {
        if chords[i] >= 9.5 || strokes[i].points.len() < 2 {
            continue;
        }
        let mid_i = strokes[i].points[0].lerp(*strokes[i].points.last().unwrap(), 0.5);
        for j in 0..strokes.len() {
            if i == j || !keep[j] {
                continue;
            }
            if (chords[j] >= 9.5 || chords[j] > chords[i] + 1.5)
                && near_longer_stroke(mid_i, &strokes[j], 4.2)
            {
                keep[i] = false;
                break;
            }
        }
    }
    strokes
        .into_iter()
        .zip(keep)
        .filter_map(|(s, k)| if k { Some(s) } else { None })
        .collect()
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
    script_hint: ScriptHint,
) -> Vec<Vec<(usize, usize)>> {
    // Build symmetric 8-connected graph while pruning redundant diagonal triangle shortcuts
    let mut adj: HashMap<(usize, usize), Vec<(usize, usize)>> = HashMap::new();
    for y in 0..size {
        for x in 0..size {
            if skel[y * size + x] {
                let nbs = neighbors8(skel, size, x, y)
                    .into_iter()
                    .filter(|&(nx, ny)| {
                        if nx != x && ny != y {
                            !(skel[y * size + nx] || skel[ny * size + x])
                        } else {
                            true
                        }
                    })
                    .collect();
                adj.insert((x, y), nbs);
            }
        }
    }

    type EdgeKey = ((usize, usize), (usize, usize));
    let mut visited_edge: HashMap<EdgeKey, bool> = HashMap::new();
    let edge_key = |a: (usize, usize), b: (usize, usize)| -> EdgeKey {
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
            let mut sharp_turns = 0usize;
            let mut steps_since_turn = 0usize;

            loop {
                let cur_nbs = &adj[&cur];
                let candidates: Vec<(usize, usize)> = cur_nbs
                    .iter()
                    .copied()
                    .filter(|&nxt| {
                        nxt != prev && !*visited_edge.get(&edge_key(cur, nxt)).unwrap_or(&false)
                    })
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
                let mut best_angle_cost = f32::INFINITY;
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
                        best_angle_cost = angle_cost;
                        best_nxt = cand;
                    }
                }

                match script_hint {
                    ScriptHint::Kanji | ScriptHint::Unknown => {
                        if cur_nbs.len() >= 3 && best_angle_cost > 0.55 {
                            break;
                        }
                        if cur_nbs.len() == 2 && best_angle_cost > 0.72 {
                            if sharp_turns >= 1 && steps_since_turn >= 3 {
                                break;
                            }
                            sharp_turns += 1;
                            steps_since_turn = 0;
                        } else {
                            steps_since_turn += 1;
                        }
                    }
                    ScriptHint::Kana | ScriptHint::Kuzushiji => {
                        if cur_nbs.len() >= 3 && best_angle_cost > 0.80 {
                            break;
                        }
                    }
                }

                if best_cost > 1.45 {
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

    merge_collinear_fragments(chains, sdf, size)
}

fn chain_join_params(
    a: &[(usize, usize)],
    rev_a: bool,
    b: &[(usize, usize)],
    rev_b: bool,
    sdf: &[f32],
    size: usize,
) -> Option<f32> {
    if a.len() < 3 || b.len() < 3 {
        return None;
    }
    let ka = 2.min(a.len() - 1);
    let kb = 2.min(b.len() - 1);

    let (p_a, dir_a) = if !rev_a {
        let end = a[a.len() - 1];
        let prev = a[a.len() - 1 - ka];
        (end, normalize_pt_diff(prev, end))
    } else {
        let end = a[0];
        let prev = a[ka];
        (end, normalize_pt_diff(prev, end))
    };

    let (p_b, dir_b) = if !rev_b {
        let start = b[0];
        let next = b[kb];
        (start, normalize_pt_diff(start, next))
    } else {
        let start = b[b.len() - 1];
        let next = b[b.len() - 1 - kb];
        (start, normalize_pt_diff(start, next))
    };

    let dx = p_b.0 as f32 - p_a.0 as f32;
    let dy = p_b.1 as f32 - p_a.1 as f32;
    let dist2 = dx * dx + dy * dy;
    if dist2 > 36.0 {
        return None;
    }

    let dot = dir_a.0 * dir_b.0 + dir_a.1 * dir_b.1;
    if dot <= 0.78 {
        return None;
    }

    let dist = dist2.sqrt();
    if dist > 1.5 {
        let ux = dx / dist;
        let uy = dy / dist;
        let dot_ba = dir_a.0 * ux + dir_a.1 * uy;
        let dot_bb = dir_b.0 * ux + dir_b.1 * uy;
        if dot_ba <= 0.68 || dot_bb <= 0.68 {
            return None;
        }
        for step in 1..=3 {
            let t = step as f32 / 4.0;
            let sx = (p_a.0 as f32 + dx * t)
                .round()
                .clamp(0.0, (size - 1) as f32) as usize;
            let sy = (p_a.1 as f32 + dy * t)
                .round()
                .clamp(0.0, (size - 1) as f32) as usize;
            if sdf[sy * size + sx] > 0.05 {
                return None;
            }
        }
    }

    Some(dist2 - dot * 2.0)
}

fn merge_collinear_fragments(
    mut chains: Vec<Vec<(usize, usize)>>,
    sdf: &[f32],
    size: usize,
) -> Vec<Vec<(usize, usize)>> {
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
                let mut best: Option<(bool, bool, f32)> = None;
                for (rev_a, rev_b) in [(false, false), (false, true), (true, false), (true, true)] {
                    if let Some(cost) =
                        chain_join_params(&chains[i], rev_a, &chains[j], rev_b, sdf, size)
                        && best.is_none_or(|b| cost < b.2)
                    {
                        best = Some((rev_a, rev_b, cost));
                    }
                }
                if let Some((rev_a, rev_b, _)) = best {
                    let mut tail = chains.remove(j);
                    if rev_a {
                        chains[i].reverse();
                    }
                    if rev_b {
                        tail.reverse();
                    }
                    chains[i].extend(tail);
                    merged = true;
                    break 'outer;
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

    // 1. Nearly straight line -> Straight (1)
    if max_dev <= 3.6 && chord >= arc_len * 0.85 {
        return KageStroke::new(StrokeKind::Straight, head, tail, vec![p_start, p_end]);
    }

    // 2. Vertical-then-left-sweep check (KAGE kind 7)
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

    // 3. Sharp elbow corner -> Bend (3) or Otsu (4) vs smooth Curve (2)
    let corner_angle = corner_sharpness_cos(pts, max_idx);
    if matches!(script_hint, ScriptHint::Kanji | ScriptHint::Unknown)
        && corner_angle < 0.35
        && pts.len() >= 6
        && chord >= arc_len * 0.55
    {
        let elbow = pts[max_idx];
        // Check if corner turns sharply rightward after going down/left (Otsu-like)
        if p_end.x > elbow.x + 15.0 && elbow.y > p_start.y + 15.0 && p_end.y >= elbow.y - 12.0 {
            return KageStroke::new(StrokeKind::Otsu, head, tail, vec![p_start, elbow, p_end]);
        }
        return KageStroke::new(StrokeKind::Bend, head, tail, vec![p_start, elbow, p_end]);
    }

    // 4. Closed loop (non-Kanji) or genuine inflection or strong Kana/Kuzushiji curve -> Cubic Bezier (6)
    let inflections = count_curvature_sign_changes(pts);
    if (script_hint != ScriptHint::Kanji && chord < arc_len * 0.45)
        || (inflections >= 1 && max_dev > 5.5)
        || (script_hint != ScriptHint::Kanji && max_dev > 7.0)
    {
        let (c1, c2) = fit_cubic_controls(pts);
        return KageStroke::new(StrokeKind::Cubic, head, tail, vec![p_start, c1, c2, p_end]);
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
        if widths[0] < widths[n / 2] * 0.72 {
            7
        } else {
            0
        }
    } else {
        0
    };

    let tail = if n >= 5 && widths[n - 1] < widths[n / 2] * 0.52 {
        // Tapered sweep
        7
    } else if dx > 12.0 && dy > 12.0 && n >= 5 && widths[n * 3 / 4] > widths[n - 1] * 1.3 {
        4
    } else if script_hint == ScriptHint::Kana || script_hint == ScriptHint::Kuzushiji {
        if widths[n - 1] < widths[n / 2] * 0.65 {
            7
        } else {
            8
        }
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
        Point::new(
            (num_x / den).clamp(0.0, 200.0),
            (num_y / den).clamp(0.0, 200.0),
        )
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

    let def1 = p0.lerp(p3, 1.0 / 3.0);
    let def2 = p0.lerp(p3, 2.0 / 3.0);
    let reg = 0.05f64;
    a11 += reg;
    a22 += reg;
    bx1 += reg * def1.x as f64;
    by1 += reg * def1.y as f64;
    bx2 += reg * def2.x as f64;
    by2 += reg * def2.y as f64;

    let det = a11 * a22 - a12 * a12;
    if det.abs() < 1e-6 {
        return (def1, def2);
    }
    let margin = (p0.dist(p3) * 0.65).max(24.0);
    let x_lo = (p0.x.min(p3.x) - margin).max(0.0);
    let x_hi = (p0.x.max(p3.x) + margin).min(200.0);
    let y_lo = (p0.y.min(p3.y) - margin).max(0.0);
    let y_hi = (p0.y.max(p3.y) + margin).min(200.0);

    let c1x = (((a22 * bx1 - a12 * bx2) / det) as f32).clamp(x_lo, x_hi);
    let c1y = (((a22 * by1 - a12 * by2) / det) as f32).clamp(y_lo, y_hi);
    let c2x = (((a11 * bx2 - a12 * bx1) / det) as f32).clamp(x_lo, x_hi);
    let c2y = (((a11 * by2 - a12 * by1) / det) as f32).clamp(y_lo, y_hi);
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

pub fn fill_residual_holes(
    target: &TargetGlyph,
    glyph: &KageGlyph,
    rep: &QualityReport,
    store: &dyn ComponentStore,
    style: FontStyle,
) -> Option<(KageGlyph, QualityReport)> {
    let params = StyleParams::for_style(style);
    let t128 = &target.features_128.ink;
    let mut cur_glyph = glyph.clone();
    let mut cur_rep = rep.clone();
    let mut improved_any = false;

    let dense_kanji = target.features_128.ink_ratio >= 0.22;
    for pass in 0..2usize {
        let max_strokes = match (dense_kanji, pass) {
            (true, 0) => 40,
            (true, _) => 38,
            (false, 0) => 36,
            (false, _) => 34,
        };
        if cur_rep.max_missing_blob < 22 || cur_rep.stroke_count > max_strokes {
            break;
        }
        let cur_mask = rasterize_glyph(&cur_glyph, store, params, 128);
        let mut missing_128 = vec![0.0f32; 128 * 128];
        for i in 0..(128 * 128) {
            if t128[i] >= 0.4 && cur_mask[i] < 0.3 {
                missing_128[i] = t128[i];
            }
        }
        let extracted = extract_strokes_from_mask(
            &missing_128,
            &target.features_128.sdf,
            target.script_hint,
            3,
        );
        let existing_expanded = moji_kage_format::doc::expand_doc_glyph(&cur_glyph, store, 12);
        let existing_polys: Vec<Vec<Point>> = existing_expanded
            .strokes
            .iter()
            .map(|es| match *es {
                moji_kage_format::ExpandedStroke::Straight { p1, p2, .. } => {
                    vec![Point::new(p1.x as f32, p1.y as f32), Point::new(p2.x as f32, p2.y as f32)]
                }
                moji_kage_format::ExpandedStroke::QuadCurve { p1, p2, p3, .. }
                | moji_kage_format::ExpandedStroke::Bend { p1, p2, p3, .. }
                | moji_kage_format::ExpandedStroke::OtsuCurve { p1, p2, p3, .. } => vec![
                    Point::new(p1.x as f32, p1.y as f32),
                    Point::new(p2.x as f32, p2.y as f32),
                    Point::new(p3.x as f32, p3.y as f32),
                ],
                moji_kage_format::ExpandedStroke::CubicCurve { p1, p2, p3, p4, .. }
                | moji_kage_format::ExpandedStroke::VertSweep { p1, p2, p3, p4, .. } => vec![
                    Point::new(p1.x as f32, p1.y as f32),
                    Point::new(p2.x as f32, p2.y as f32),
                    Point::new(p3.x as f32, p3.y as f32),
                    Point::new(p4.x as f32, p4.y as f32),
                ],
                moji_kage_format::ExpandedStroke::FillShape { ref points, .. } => points
                    .iter()
                    .map(|p| Point::new(p.x as f32, p.y as f32))
                    .collect(),
            })
            .collect();
        let min_dist_to_existing = |p: Point| -> f32 {
            let mut best = f32::INFINITY;
            for poly in &existing_polys {
                for w in poly.windows(2) {
                    let abx = w[1].x - w[0].x;
                    let aby = w[1].y - w[0].y;
                    let l2 = abx * abx + aby * aby;
                    let d = if l2 <= 1e-4 {
                        p.dist(w[0])
                    } else {
                        let t = (((p.x - w[0].x) * abx + (p.y - w[0].y) * aby) / l2)
                            .clamp(0.0, 1.0);
                        p.dist(Point::new(w[0].x + t * abx, w[0].y + t * aby))
                    };
                    if d < best {
                        best = d;
                    }
                }
            }
            best
        };
        let mut cands: Vec<_> = extracted
            .into_iter()
            .filter_map(|mut s| {
                if s.points.len() < 2 {
                    return None;
                }
                let p0 = s.points[0];
                let p_last = *s.points.last().unwrap();
                let dx = p_last.x - p0.x;
                let dy = p_last.y - p0.y;
                if s.kind == StrokeKind::Straight
                    && ((dx < -8.0 && dy.abs() < dx.abs() * 0.7)
                        || (dx.abs() <= 6.0 && dy < -8.0))
                {
                    s.points.reverse();
                    std::mem::swap(&mut s.head, &mut s.tail);
                }
                let p0 = s.points[0];
                let p_last = *s.points.last().unwrap();
                let chord = p0.dist(p_last);
                let plen: f32 = s.points.windows(2).map(|w| w[0].dist(w[1])).sum();
                if s.kind == StrokeKind::Straight {
                    if chord < 9.0 {
                        return None;
                    }
                    if chord < 14.0 && min_dist_to_existing(p0.lerp(p_last, 0.5)) <= 8.0 {
                        return None;
                    }
                }
                if s.kind == StrokeKind::Bend && plen < 20.0 {
                    return None;
                }
                if s.kind == StrokeKind::Curve && plen < 16.0 && s.tail % 100 == 0 {
                    return None;
                }
                if matches!(
                    s.kind,
                    StrokeKind::Curve | StrokeKind::Bend | StrokeKind::Cubic
                ) && plen >= 8.0
                    && chord / plen < 0.35
                {
                    return None;
                }
                // Reject buried patch candidates whose samples all fall within 5.5u of existing ink.
                if !existing_polys.is_empty() {
                    let all_buried = (0..=5).all(|k| {
                        let t = k as f32 / 5.0;
                        let sp = if s.points.len() == 2 {
                            s.points[0].lerp(s.points[1], t)
                        } else {
                            let idx_f = t * (s.points.len() - 1) as f32;
                            let lo = idx_f.floor() as usize;
                            let hi = (lo + 1).min(s.points.len() - 1);
                            s.points[lo].lerp(s.points[hi], idx_f - lo as f32)
                        };
                        min_dist_to_existing(sp) <= 5.5
                    });
                    if all_buried {
                        return None;
                    }
                }
                Some(s)
            })
            .collect();
        if cands.is_empty() {
            break;
        }
        cands.sort_by(|a, b| {
            let ca = a.points[0].dist(*a.points.last().unwrap());
            let cb = b.points[0].dist(*b.points.last().unwrap());
            cb.partial_cmp(&ca).unwrap_or(std::cmp::Ordering::Equal)
        });

        let mut cand_glyph = cur_glyph.clone();
        for s in cands.into_iter().take(2) {
            cand_glyph.entries.push(KageEntry::Stroke(s));
        }
        let opt_cfg = OptimizeConfig {
            style,
            max_rounds: 1,
            global_align: false,
            optimize_components: cur_glyph.component_count() > 0,
            optimize_strokes: true,
            optimize_ornaments: false,
            prune_redundant_strokes: true,
        };
        let (filled_opt, _) = optimize_kage(target, &cand_glyph, store, &opt_cfg);
        let (filled, filled_rep) =
            crate::canonicalize_if_acceptable(target, &filled_opt, store, style);
        if filled_rep.topology.errors() > cur_rep.topology.errors()
            || filled_rep.naturalness.p0_count > cur_rep.naturalness.p0_count
        {
            break;
        }
        let reduces_missing_blob = filled_rep.max_missing_blob + 3 <= cur_rep.max_missing_blob
            && filled_rep.max_extra_blob <= cur_rep.max_extra_blob + 2
            && filled_rep.iou >= cur_rep.iou - 0.001
            && filled_rep.composite_score >= cur_rep.composite_score - 0.001;
        let promoted = filled_rep.status == crate::eval::TriageStatus::HighConfidence
            && cur_rep.status != crate::eval::TriageStatus::HighConfidence;
        if promoted
            || filled_rep.composite_score > cur_rep.composite_score + 0.002
            || (filled_rep.iou > cur_rep.iou + 0.008
                && filled_rep.composite_score >= cur_rep.composite_score)
            || reduces_missing_blob
        {
            cur_glyph = filled;
            cur_rep = filled_rep;
            improved_any = true;
        } else {
            break;
        }
    }

    if improved_any {
        Some((cur_glyph, cur_rep))
    } else {
        None
    }
}

/// Shared Native + WASM skeleton tracing derivation returning `(source_reference, kage, QualityReport)` sorted best-first.
pub fn derive_skeleton_candidates(
    target: &TargetGlyph,
    store: &dyn ComponentStore,
    style: FontStyle,
) -> Vec<(String, String, QualityReport)> {
    let opt_cfg = OptimizeConfig {
        style,
        max_rounds: 2,
        global_align: true,
        optimize_components: false,
        optimize_strokes: true,
        optimize_ornaments: true,
        prune_redundant_strokes: true,
    };

    let mut out = Vec::new();
    let traced = trace_target_with_hint(target, target.script_hint);
    if !traced.entries.is_empty() {
        let (opt_glyph_raw, _) = optimize_kage(target, &traced, store, &opt_cfg);
        let (opt_glyph, opt_rep) =
            crate::canonicalize_if_acceptable(target, &opt_glyph_raw, store, style);
        let raw_rep = evaluate_kage(target, &traced, store, style);

        if let Some((fg, fq)) = fill_residual_holes(target, &opt_glyph, &opt_rep, store, style) {
            out.push((
                "medial_axis+optimize+fill".to_string(),
                fg.to_kage_string(),
                fq,
            ));
        }
        let opt_composite = opt_rep.composite_score;
        let opt_p0 = opt_rep.naturalness.p0_count;
        out.push((
            "medial_axis+optimize".to_string(),
            opt_glyph.to_kage_string(),
            opt_rep,
        ));
        if raw_rep.naturalness.p0_count < opt_p0
            || (raw_rep.naturalness.p0_count == opt_p0 && raw_rep.composite_score > opt_composite)
        {
            out.push((
                "medial_axis_raw".to_string(),
                traced.to_kage_string(),
                raw_rep,
            ));
        }
    }

    if target.script_hint == ScriptHint::Kanji && effective_script_hint(target) == ScriptHint::Kana
    {
        let kana_traced = trace_target_with_hint(target, ScriptHint::Kana);
        if !kana_traced.entries.is_empty() {
            let (kopt_raw, _) = optimize_kage(target, &kana_traced, store, &opt_cfg);
            let (kopt, krep) =
                crate::canonicalize_if_acceptable(target, &kopt_raw, store, style);
            if let Some((kfg, kfq)) = fill_residual_holes(target, &kopt, &krep, store, style) {
                out.push((
                    "medial_axis_kana+optimize+fill".to_string(),
                    kfg.to_kage_string(),
                    kfq,
                ));
            }
            out.push((
                "medial_axis_kana+optimize".to_string(),
                kopt.to_kage_string(),
                krep,
            ));
        }
    }

    out.sort_by(|a, b| {
        a.2.naturalness
            .p0_count
            .cmp(&b.2.naturalness.p0_count)
            .then_with(|| {
                b.2.composite_score
                    .partial_cmp(&a.2.composite_score)
                    .unwrap_or(std::cmp::Ordering::Equal)
            })
    });
    let mut deduped: Vec<(String, String, QualityReport)> = Vec::new();
    for item in out {
        if !item.1.trim().is_empty() && !deduped.iter().any(|(_, k, _)| k == &item.1) {
            deduped.push(item);
        }
    }
    deduped
}
