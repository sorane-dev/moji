//! Locate and open unwanted stroke contacts in a single KAGE instance.
//! Use glyph IDs only for the reference font. The separate --oracle benchmark can also render the held-out KAGE.
use super::*;
use moji_glyph_io::connected_components;
use moji_kage_engine::{rasterize_path_f32, rasterize_rendered, render_doc_glyph};
use moji_kage_eval::{RefFont, rasterize_kage_path};
use moji_kage_format::{
    GlyphStore,
    doc::{KageStroke, resolve_glyph},
};
use std::{collections::BTreeSet, path::Path};

#[derive(Deserialize)]
struct Case {
    pair: Option<pair::Request>,
    oracle: Option<oracle::Request>,
    #[serde(default)]
    seeds: Vec<missing::rank::Seed>,
    seen: Option<[Vec<usize>; 2]>,
    residual: Option<[missing::rank::residual::Plan; 2]>,
    layouts: Option<Vec<missing::rank::place::Layout>>,
    #[serde(default)]
    replay: bool,
    locked: Option<usize>,
    id: String,
    gid: u32,
    src: usize,
    kage: String,
    deps: BTreeMap<String, String>,
}

#[derive(Clone, Copy)]
pub(super) enum Mode {
    Adjust,
    Pair,
    Oracle,
    Missing,
    Rank,
}

pub(super) fn run(mode: Mode) -> io::Result<()> {
    let mut args = std::env::args().skip(2);
    let catalog = if matches!(mode, Mode::Rank | Mode::Missing) {
        Some((
            mode,
            missing::load(
                &args
                    .next()
                    .ok_or_else(|| io::Error::other("expected catalog"))?,
            )?,
        ))
    } else {
        None
    };
    let fonts: Vec<_> = args
        .map(|s| RefFont::load(Path::new(&s), "reference").map_err(io::Error::other))
        .collect::<io::Result<_>>()?;
    if fonts.len() != 2 {
        return Err(io::Error::other("expected IPAmj and GJ fonts"));
    }
    let mut lines = io::stdin().lock().lines();
    loop {
        let jobs = lines
            .by_ref()
            .take(32)
            .map(|s| Ok(serde_json::from_str::<Case>(&s?)?))
            .collect::<io::Result<Vec<_>>>()?;
        if jobs.is_empty() {
            return Ok(());
        }
        let results: Vec<_> = jobs
            .par_iter()
            .map(|job| process(job, &fonts, catalog.as_ref(), mode))
            .collect();
        for result in results {
            println!("{}", result?);
        }
    }
}

const N: usize = 128;
type Pair = (u32, u32);
fn pair(a: u32, b: u32) -> Pair {
    (a.min(b), a.max(b))
}
fn png(ink: &[f32]) -> String {
    encode_ink_to_png_data_url(ink, 128, [26, 35, 32])
}

fn process(
    job: &Case,
    fonts: &[RefFont],
    catalog: Option<&(Mode, Vec<missing::Donor>)>,
    mode: Mode,
) -> io::Result<Value> {
    let font = fonts
        .get(job.src)
        .ok_or_else(|| io::Error::other("invalid font"))?;
    let path = font
        .extract_kage_outline(skrifa::GlyphId::new(job.gid))
        .map_err(io::Error::other)?;
    // Fit-Gap mincho-v5 stores the source tiles at 16 gray levels.
    let small = rasterize_kage_path(&path, 128)
        .into_iter()
        .map(|a| f32::from((u16::from(a) + 8) / 17 * 17) / 255.)
        .collect();
    let target = build_target_glyph(&job.id, small, ScriptHint::Kanji, 0.4, 1, false);
    let reference = &target.features_128.ink;
    let root = parse_kage_doc(&job.kage).map_err(io::Error::other)?;
    let mut store = MemoryGlyphStore::new();
    store.ignore_version = false;
    for (k, v) in &job.deps {
        store.insert(k, v);
    }
    let ex = expand_doc_glyph(&root, &store, 16);
    let style = StyleParams::for_style(FontStyle::Mincho);
    let rendered = render_doc_glyph(&root, &store, style);
    if ex.truncated_depth
        || !ex.missing_refs.is_empty()
        || ex.strokes.len() != rendered.strokes.len()
    {
        return Err(io::Error::other(format!("{} invalid expansion", job.id)));
    }
    if matches!(mode, Mode::Pair) != job.pair.is_some() {
        return Err(io::Error::other("pair request requires --pair"));
    }
    if matches!(mode, Mode::Oracle) {
        let request = job
            .oracle
            .as_ref()
            .ok_or_else(|| io::Error::other("missing evaluation request"))?;
        let result = oracle::measure(request, &root, &store, &target, &path)
            .ok_or_else(|| io::Error::other(format!("{} invalid evaluation", job.id)))?;
        return Ok(json!({"id":job.id,"reference":png(reference),"result":result}));
    }
    if job.oracle.is_some() {
        return Err(io::Error::other("evaluation request outside --oracle"));
    }
    if let Some(request) = &job.pair {
        let result = pair::measure(request, &root, &store, &target, &path)
            .ok_or_else(|| io::Error::other(format!("{} invalid pair", job.id)))?;
        return Ok(json!({"id":job.id,"reference":png(reference),"result":result}));
    }
    let prior = rasterize_rendered(&rendered, 128);
    let before = moji_kage_ai::evaluate_rendered_128(
        &target,
        &prior,
        root.stroke_count(),
        root.component_count(),
    );
    let regions = spacing::labels(reference);
    let labels = spacing::labels(&prior);
    let links = spacing::conflicts(&regions, &labels);
    let mut result =
        json!({"id":job.id,"original":png(&prior),"reference":png(reference),"before":before});
    if job.replay {
        result["image256"] = json!(encode_ink_to_png_data_url(
            &rasterize_rendered(&rendered, 256),
            256,
            [26, 35, 32]
        ));
        return Ok(result);
    }
    if let Some((mode, entries)) = catalog {
        result["search"] = if matches!(mode, Mode::Rank) {
            missing::rank::search(
                &target,
                &path,
                &root,
                &store,
                &before,
                &prior,
                missing::rank::Pool {
                    catalog: entries,
                    seeds: &job.seeds,
                    seen: job.seen.as_ref(),
                    residual_plan: job.residual.as_ref(),
                    layouts: job.layouts.as_deref(),
                },
            )
        } else {
            missing::search(&target, &path, &root, &store, &before, &prior, entries)
        };
        return Ok(result);
    }
    let masks: Vec<_> = rendered
        .strokes
        .iter()
        .map(|s| rasterize_path_f32(&s.outline, 128))
        .collect();
    let candidates = contacts(&masks, &regions, &links);
    result["contacts"] = json!(candidates);
    let mut routes = Vec::new();
    let complete = paths(&root, &store, &mut vec![], &mut routes).is_some()
        && routes.len() == ex.strokes.len();
    result["paths"] = json!(routes);
    if candidates.is_empty() || !complete {
        result["status"] = json!(if !complete {
            "unresolved"
        } else {
            "no_contact"
        });
        return Ok(result);
    }
    let resolved = resolve_glyph(&root, &store, 16);
    let hi_ref = rasterize_path_f32(&path, 256);
    let hi_regions = regions_at(&hi_ref, 256);
    let hi_prior = rasterize_rendered(&rendered, 256);
    let hi_labels = regions_at(&hi_prior, 256);
    let hi_iou = moji_kage_engine::iou_masks(&hi_ref, &hi_prior, 0.4);
    let hi_links = spacing::conflicts_at(&hi_regions, &hi_labels, 48);
    let mut best = None;
    let mut rank = (usize::MAX, 0.);
    let mut tried = 0;
    let mut stage = 0;
    let mut seen = BTreeSet::new();
    for (index, c) in candidates.iter().enumerate() {
        let wanted = pair(c.regions[0], c.regions[1]);
        let Some(hi_wanted) = high_ids(&regions, &hi_regions, c) else {
            continue;
        };
        stage = stage.max(1);
        for (side, &i) in c.strokes.iter().enumerate() {
            if job.locked == Some(i) {
                continue;
            }
            let route = &routes[i];
            for (mode, delta) in variants(&resolved[i].stroke, c, side) {
                let mut extras = BTreeMap::new();
                let Some(raw) = rewrite(&root, &store, route, &delta, &mut extras) else {
                    continue;
                };
                if !seen.insert((raw.clone(), extras.clone())) {
                    continue;
                }
                tried += 1;
                let mut local = store.clone();
                for (name, d) in &extras {
                    local.insert(name, d);
                }
                let saved = parse_kage_doc(&raw).map_err(io::Error::other)?;
                let test = expand_doc_glyph(&saved, &local, 16);
                if test.truncated_depth
                    || !test.missing_refs.is_empty()
                    || test.strokes.len() != ex.strokes.len()
                    || test
                        .strokes
                        .iter()
                        .zip(&ex.strokes)
                        .enumerate()
                        .any(|(j, (u, v))| {
                            if j == i {
                                u.all_points()
                                    .iter()
                                    .zip(v.all_points())
                                    .any(|(p, q)| (p.x - q.x).hypot(p.y - q.y) > 10.2)
                            } else {
                                u != v
                            }
                        })
                {
                    continue;
                }
                let view = render_doc_glyph(&saved, &local, style);
                let ink = rasterize_rendered(&view, 128);
                if moji_kage_engine::iou_masks(reference, &ink, 0.4) <= before.iou
                    || !local_space(&prior, &ink, reference, c)
                {
                    continue;
                }
                stage = stage.max(2);
                let now = spacing::labels(&ink);
                if !split_matches(&labels, &now, &regions, wanted, 1)
                    || !spacing::conflicts(&regions, &now).is_subset(&links)
                    || !only_contact_removed(&masks, &view, i, c.strokes[1 - side])
                {
                    continue;
                }
                stage = stage.max(3);
                let q = moji_kage_ai::evaluate_rendered_128(
                    &target,
                    &ink,
                    saved.stroke_count(),
                    saved.component_count(),
                );
                if q.connectivity.joins >= before.connectivity.joins
                    || q.connectivity.breaks > before.connectivity.breaks
                    || q.topology.missing_marks > before.topology.missing_marks
                    || q.topology.opened_counters > before.topology.opened_counters
                    || q.topology.new_counters > before.topology.new_counters
                {
                    continue;
                }
                stage = stage.max(4);
                let hi_ink = rasterize_rendered(&view, 256);
                let next_iou = moji_kage_engine::iou_masks(&hi_ref, &hi_ink, 0.4);
                let next = regions_at(&hi_ink, 256);
                if next_iou <= hi_iou
                    || !split_matches(&hi_labels, &next, &hi_regions, hi_wanted, 2)
                    || !spacing::conflicts_at(&hi_regions, &next, 48).is_subset(&hi_links)
                {
                    continue;
                }
                let score = (errors(&q), q.iou + next_iou);
                if score.0 < rank.0 || score.0 == rank.0 && score.1 > rank.1 {
                    rank = score;
                    best = Some(
                        json!({"kage":raw,"extra":extras,"quality":q,"mode":mode,"contact":index,"stroke":i,
                        "path":route,"image":png(&ink),"iou256":[hi_iou,next_iou],"before_stroke":resolved[i].stroke,
                        "image256":encode_ink_to_png_data_url(&hi_ink,256,[26,35,32]),
                        "after_stroke":KageStroke::from_expanded_stroke(&test.strokes[i])}),
                    );
                }
            }
        }
    }
    result["tried"] = json!(tried);
    result["status"] = json!(if best.is_some() {
        "improved"
    } else {
        [
            "reference_256",
            "local_space",
            "split",
            "structure",
            "check_256",
        ][stage]
    });
    result["fit"] = json!(best);
    Ok(result)
}

#[derive(serde::Serialize)]
struct Contact {
    strokes: [usize; 2],
    regions: [u32; 2],
    // Pixel coordinates in the 128px preview.
    x: f32,
    y: f32,
    normal: [f32; 2],
}

fn nearby(i: usize, r: usize) -> impl Iterator<Item = usize> {
    let (x, y) = (i % N, i / N);
    (y.saturating_sub(r)..=(y + r).min(N - 1))
        .flat_map(move |v| (x.saturating_sub(r)..=(x + r).min(N - 1)).map(move |u| v * N + u))
}

// Match each full-context stroke outline to the reference region that
// receives at least 75% of its overlapping ink. Work in the same 8-connected
// pixel grid and at the same threshold as the original evaluation.
fn contacts(masks: &[Vec<f32>], regions: &[u32], links: &BTreeSet<Pair>) -> Vec<Contact> {
    let mut owners = vec![Vec::<usize>::new(); N * N];
    let mut assignment = vec![0; masks.len()];
    let mut hits = BTreeMap::<(usize, usize), Vec<usize>>::new();
    for (i, mask) in masks.iter().enumerate() {
        let mut counts = BTreeMap::new();
        let mut total = 0;
        for (&ink, &r) in mask.iter().zip(regions) {
            if ink >= 0.4 && r != 0 {
                *counts.entry(r).or_insert(0) += 1;
                total += 1;
            }
        }
        let Some((r, c)) = counts.into_iter().max_by_key(|x| x.1) else {
            continue;
        };
        if c < 6 || c * 4 < total * 3 {
            continue;
        }
        assignment[i] = r;
        for (k, &v) in mask.iter().enumerate() {
            if v < 0.4 {
                continue;
            }
            for p in nearby(k, 1) {
                for &j in &owners[p] {
                    if j != i && links.contains(&pair(r, assignment[j])) {
                        hits.entry((i, j)).or_default().push(k);
                    }
                }
            }
            owners[k].push(i);
        }
    }
    let mut contacts = Vec::new();
    for ((a, b), pixels) in hits {
        let x = pixels.iter().map(|k| k % N).sum::<usize>() as f32 / pixels.len() as f32;
        let y = pixels.iter().map(|k| k / N).sum::<usize>() as f32 / pixels.len() as f32;
        let delta = |k: usize| ((k % N) as f32 - x, (k / N) as f32 - y);
        if pixels.iter().any(|&k| {
            let (u, v) = delta(k);
            u.hypot(v) > 9.
        }) {
            continue;
        }
        // Infer the separating direction from the local reference ink.
        let center = |id| {
            let (mut sx, mut sy, mut weight) = (0., 0., 0.);
            for k in nearby(y.round() as usize * N + x.round() as usize, 10) {
                if regions[k] != id {
                    continue;
                }
                let (u, v) = delta(k);
                let w = 1. / (1. + u * u + v * v);
                sx += u * w;
                sy += v * w;
                weight += w;
            }
            (weight > 0.).then(|| (sx / weight, sy / weight))
        };
        let (Some((ax, ay)), Some((bx, by))) = (center(assignment[a]), center(assignment[b]))
        else {
            continue;
        };
        let len = (ax - bx).hypot(ay - by);
        if len >= 1. {
            contacts.push(Contact {
                strokes: [a, b],
                regions: [assignment[a], assignment[b]],
                x: x + 0.5,
                y: y + 0.5,
                normal: [(ax - bx) / len, (ay - by) / len],
            });
        }
    }
    contacts
}

// A path points to an occurrence, not a glyph name: the same reference may
// appear more than once. Never mutate the dictionary or its pinned entries.
fn paths(
    g: &KageGlyph,
    store: &MemoryGlyphStore,
    path: &mut Vec<usize>,
    out: &mut Vec<Vec<usize>>,
) -> Option<()> {
    if path.len() > 16 {
        return None;
    }
    for (i, e) in g.entries.iter().enumerate() {
        path.push(i);
        match e {
            KageEntry::Component(c) => {
                let sub = parse_kage_doc(store.get(&c.name)?).ok()?;
                paths(&sub, store, path, out)?;
            }
            KageEntry::Stroke(_) => out.push(path.clone()),
            KageEntry::Transform(t) if t.is_marker_only => (),
            KageEntry::Transform(_) => return None,
        }
        path.pop();
    }
    Some(())
}

type Shift = Vec<[f32; 2]>;
type Extras = BTreeMap<String, String>;

// Copy only the selected chain into a private namespace. Compensate for
// component scaling. Nonlinear stretches are checked by re-expansion below.
fn rewrite(
    g: &KageGlyph,
    store: &MemoryGlyphStore,
    path: &[usize],
    delta: &Shift,
    extras: &mut Extras,
) -> Option<String> {
    let mut next = g.clone();
    let (&i, rest) = path.split_first()?;
    match next.entries.get_mut(i)? {
        KageEntry::Component(c) => {
            let local = delta
                .iter()
                .map(|[x, y]| [x * 200. / (c.x2 - c.x1), y * 200. / (c.y2 - c.y1)])
                .collect();
            let child = parse_kage_doc(store.get(&c.name)?).ok()?;
            let saved = rewrite(&child, store, rest, &local, extras)?;
            let name = (1..)
                .map(|k| format!("local-stroke-{k}-{}", path.len()))
                .find(|n| store.get(n).is_none())?;
            extras.insert(name.clone(), saved);
            c.name = name;
        }
        KageEntry::Stroke(s) if rest.is_empty() && s.points.len() == delta.len() => {
            for (p, [dx, dy]) in s.points.iter_mut().zip(delta) {
                if !dx.is_finite() || !dy.is_finite() || dx.hypot(*dy) > 32. {
                    return None;
                }
                p.x += dx;
                p.y += dy;
            }
        }
        _ => return None,
    }
    Some(next.to_kage_string())
}

fn variants(s: &KageStroke, c: &Contact, side: usize) -> Vec<(&'static str, Shift)> {
    let p = StyleParams::for_style(FontStyle::Mincho).mincho;
    let projected: Vec<_> = s
        .points
        .iter()
        .map(|q| {
            [
                ((q.x - 100.) * p.scale_x as f32 + 100. + p.offset_x as f32) * 0.64 - c.x,
                ((q.y - 100.) * p.scale_y as f32 + 100. + p.offset_y as f32) * 0.64 - c.y,
            ]
        })
        .collect();
    let n = projected.len();
    let mut edits = Vec::new();
    let sign = if side == 0 { 1. } else { -1. };
    let [x, y] = c.normal.map(|v| v * sign);
    let axis = usize::from(y.abs() > x.abs());
    for step in [1.5, 3., 4.5, 6., 8., 10.] {
        // Keep the original tangent and at least two thirds of the segment.
        for (a, b) in [(0, 1), (n - 1, n - 2)] {
            let [u, v] = projected[a];
            let da = s.points[b].x - s.points[a].x;
            let db = s.points[b].y - s.points[a].y;
            let len = da.hypot(db);
            if u.hypot(v) > 12. || len < step * 3. || da * x + db * y <= 0. {
                continue;
            }
            let mut delta = vec![[0., 0.]; n];
            delta[a] = [da * step / len, db * step / len];
            edits.push(("shorten", delta));
        }
        if step > 8. {
            continue;
        }
        if projected.iter().all(|[u, v]| u.hypot(*v) <= 26.) {
            edits.push(("shift", vec![[x * step, y * step]; n]));
            let mut d = [0., 0.];
            d[axis] = [x, y][axis].signum() * step;
            edits.push(("shift", vec![d; n]));
        }
        // A one-dimensional local compression preserves shared x/y values
        // within the stroke and leaves more distant control points in place.
        let mut delta = vec![[0., 0.]; n];
        for (d, q) in delta.iter_mut().zip(&projected) {
            d[axis] = [x, y][axis].signum() * step * (1. - q[axis].abs() / 19.).max(0.);
        }
        if delta.iter().any(|d| d[axis] != 0.) {
            edits.push(("compress", delta));
        }
    }
    edits
}

fn regions_at(ink: &[f32], n: usize) -> Vec<u32> {
    connected_components(&ink.iter().map(|v| *v >= 0.4).collect::<Vec<_>>(), n, n).0
}

fn touches(a: &[f32], b: &[f32]) -> bool {
    a.iter()
        .enumerate()
        .any(|(k, &v)| v >= 0.4 && nearby(k, 1).any(|i| b[i] >= 0.4))
}

// Even a split which improves the whole-glyph score can sever a needed
// junction on the other end of the edited stroke.
fn only_contact_removed(
    masks: &[Vec<f32>],
    view: &moji_kage_engine::RenderedGlyph,
    edited: usize,
    other: usize,
) -> bool {
    if view.strokes.len() != masks.len() {
        return false;
    }
    let moved = rasterize_path_f32(&view.strokes[edited].outline, 128);
    masks.iter().enumerate().all(|(j, mask)| {
        if j == edited {
            return true;
        }
        let after = rasterize_path_f32(&view.strokes[j].outline, 128);
        if j == other {
            !touches(&after, &moved)
        } else {
            touches(mask, &masks[edited]) == touches(&after, &moved)
        }
    })
}

// Every new ink region must overlap exactly one old region. One old region
// may split in two, with both children supported by different source regions.
fn split_matches(old: &[u32], new: &[u32], reference: &[u32], wanted: Pair, scale: usize) -> bool {
    let a = *old.iter().max().unwrap() as usize;
    let b = *new.iter().max().unwrap() as usize;
    if b < a || b > a + 1 || scale == 1 && b == a {
        return false;
    }
    let mut parents = vec![0; b + 1];
    let mut children = vec![0; a + 1];
    let mut hits = vec![[0usize; 2]; b + 1];
    for ((&u, &v), &r) in old.iter().zip(new).zip(reference) {
        if v == 0 {
            continue;
        }
        if u != 0 {
            let entry = &mut parents[v as usize];
            if *entry == 0 {
                *entry = u;
                children[u as usize] += 1
            }
            if *entry != u {
                return false;
            }
        }
        if r == wanted.0 || r == wanted.1 {
            hits[v as usize][usize::from(r == wanted.1)] += 1;
        }
    }
    if parents[1..].contains(&0) || children[1..].contains(&0) {
        return false;
    }
    let enough = 12 * scale * scale;
    // Don't split a third reference region between the two children.
    let mut overlaps = BTreeMap::new();
    let mut assigned = BTreeSet::new();
    for (&r, &v) in reference.iter().zip(new) {
        if r == 0 || v == 0 || children[parents[v as usize] as usize] == 1 {
            continue;
        }
        let count = overlaps.entry((r, v)).or_insert(0);
        *count += 1;
        if *count == enough && !assigned.insert(r) {
            return false;
        }
    }
    let mut separate = [Vec::new(), Vec::new()];
    for (v, [x, y]) in hits.into_iter().enumerate() {
        if x >= enough && y >= enough {
            return false;
        }
        if x >= enough {
            separate[0].push(v)
        }
        if y >= enough {
            separate[1].push(v)
        }
    }
    separate[0].iter().any(|&u| {
        separate[1]
            .iter()
            .any(|&v| b == a || parents[u] == parents[v])
    })
}

// The white space must be visible in the source, close to the proposed
// contact. Reject unrelated changes elsewhere, including style side effects.
fn local_space(old: &[f32], new: &[f32], reference: &[f32], c: &Contact) -> bool {
    let (mut removed, mut white) = (0, 0);
    for (k, (&a, &b)) in old.iter().zip(new).enumerate() {
        if (a >= 0.4) == (b >= 0.4) {
            continue;
        }
        let d = (k % N) as f32 + 0.5 - c.x;
        let e = (k / N) as f32 + 0.5 - c.y;
        let d2 = d * d + e * e;
        if d2 > 32. * 32. {
            return false;
        }
        if a >= 0.4 && d2 <= 9. * 9. {
            removed += 1;
            white += usize::from(reference[k] < 0.4);
        }
    }
    white >= 2 && white * 2 >= removed
}

fn high_ids(lo: &[u32], hi: &[u32], c: &Contact) -> Option<Pair> {
    let mut ids = [0; 2];
    for (i, &region) in c.regions.iter().enumerate() {
        let mut count = BTreeMap::new();
        let mut n = 0;
        for (k, &v) in hi.iter().enumerate() {
            if v == 0 || lo[k / 512 * N + k % 256 / 2] != region {
                continue;
            }
            *count.entry(v).or_insert(0) += 1;
            n += 1;
        }
        let (id, support) = count.into_iter().max_by_key(|x| x.1)?;
        if support * 4 < n * 3 {
            return None;
        }
        ids[i] = id;
    }
    (ids[0] != ids[1]).then(|| pair(ids[0], ids[1]))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn repeated_pinned_part_changes_one_occurrence_only() {
        let mut store = MemoryGlyphStore::new();
        store.ignore_version = false;
        store.insert("p@3", "1:0:0:10:10:170:10");
        store.insert("p", "1:0:0:30:40:180:90");
        store.insert("local-stroke-1-2", "1:0:0:0:0:3:3");
        let root = parse_kage_doc("99:0:0:0:0:100:200:p@3$99:0:0:100:0:200:200:p@3").unwrap();
        let mut routes = vec![];
        paths(&root, &store, &mut vec![], &mut routes).unwrap();
        assert_eq!(routes, vec![vec![0, 0], vec![1, 0]]);
        let mut extras = BTreeMap::new();
        let next = rewrite(
            &root,
            &store,
            &routes[1],
            &vec![[4., 0.], [0., 0.]],
            &mut extras,
        )
        .unwrap();
        assert_eq!(extras.len(), 1);
        for (k, v) in &extras {
            assert!(store.get(k).is_none());
            store.insert(k, v);
        }
        let new = resolve_glyph(&parse_kage_doc(&next).unwrap(), &store, 16);
        let before = resolve_glyph(&root, &store, 16);
        assert_eq!(new[0], before[0]);
        assert_eq!(new[1].stroke.points[0].x, before[1].stroke.points[0].x + 4.);
        assert_eq!(new[1].stroke.points[1], before[1].stroke.points[1]);
    }

    #[test]
    fn split_needs_both_children_without_losing_or_merging_neighbors() {
        let blocks = |ids: &[u32]| ids.iter().flat_map(|v| [*v; 48]).collect::<Vec<_>>();
        let old = blocks(&[1, 1, 2, 3]);
        let new = blocks(&[1, 2, 3, 4]);
        let refs = blocks(&[1, 2, 3, 4]);
        assert!(split_matches(&old, &new, &refs, (1, 2), 1));
        assert!(!split_matches(&old, &new, &refs, (2, 3), 1));
        assert!(!split_matches(
            &old,
            &blocks(&[1, 2, 3, 3]),
            &refs,
            (1, 2),
            2
        ));
        assert!(!split_matches(
            &old,
            &blocks(&[1, 0, 2, 3]),
            &refs,
            (1, 2),
            2
        ));
        assert!(!split_matches(&new, &new, &refs, (1, 2), 1));
        assert!(split_matches(&new, &new, &refs, (1, 2), 2));
        // Even a wanted split cannot divide an additional reference mark.
        assert!(!split_matches(
            &blocks(&[1, 1, 1, 1]),
            &blocks(&[1, 2, 1, 2]),
            &blocks(&[1, 2, 3, 3]),
            (1, 2),
            1
        ));
    }

    #[test]
    fn a_direct_contact_requires_distinct_supported_regions() {
        let mut source = vec![0; N * N];
        let mut masks = vec![vec![0.; N * N]; 2];
        for i in 42..=61 {
            let k = 64 * N + i;
            masks[usize::from(i >= 52)][k] = 1.;
            if i < 50 {
                source[k] = 1;
            } else if i > 53 {
                source[k] = 2;
            }
        }
        assert!(touches(&masks[0], &masks[1]));
        assert_eq!(
            contacts(&masks, &source, &BTreeSet::from([(1, 2)])).len(),
            1
        );
        assert!(contacts(&masks, &source, &BTreeSet::from([(1, 3)])).is_empty());
        source.fill(1);
        assert!(contacts(&masks, &source, &BTreeSet::from([(1, 2)])).is_empty());
    }

    #[test]
    fn do_not_cut_black_ink_or_change_distant_pixels() {
        let mut prior = vec![0.; N * N];
        let blank = prior.clone();
        let k = 64 * N + 64;
        prior[k..k + 3].fill(1.);
        let c = Contact {
            strokes: [0, 1],
            regions: [1, 2],
            x: 64.,
            y: 64.,
            normal: [0., 1.],
        };
        assert!(local_space(&prior, &blank, &blank, &c));
        assert!(!local_space(&prior, &blank, &prior, &c));
        prior[0] = 1.;
        assert!(!local_space(&prior, &blank, &blank, &c));
    }
}
