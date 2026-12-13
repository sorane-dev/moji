//! Rerun just the selected Mincho trial, keeping the original stroke types,
//! terminal codes, widths, and density context. All coordinates in a Hit are
//! pixel indices in the 256px comparison, not KAGE units.
mod spacing;
use super::*;
use std::io::{BufWriter, Write};

#[derive(clap::Args)]
pub(crate) struct Args {
    #[arg(long)]
    input: PathBuf,
    #[arg(long)]
    ipamj: PathBuf,
    #[arg(long)]
    acgjm: PathBuf,
    #[arg(long)]
    out_dir: PathBuf,
    /// Search for incorrectly touching strokes after reconnecting each junction.
    #[arg(long)]
    spacing: bool,
}
#[derive(Deserialize)]
struct Case {
    #[serde(flatten)]
    input: Input,
    index: usize,
    src: String,
    route: String,
    slot: String,
    hits: Vec<Hit>,
}
#[derive(Deserialize)]
struct Hit {
    horizontal: bool,
    cross: i32,
    stem: i32,
    bar: i32,
}
impl Hit {
    fn valid(&self) -> bool {
        (15..=240).contains(&self.cross)
            && (20..=235).contains(&self.stem)
            && (20..=235).contains(&self.bar)
            && (2..=8).contains(&self.stem.abs_diff(self.bar))
    }
    // The renderer may re-tessellate curves when an endpoint moves. Choose
    // the smallest remote perturbation before comparing local ink loss.
    fn cost(&self, prior: &[u8], candidate: &[u8], reference: &[u8]) -> (u8, u32, i32) {
        let mut peak = 0;
        let mut distant = 0;
        let mut error = 0i32;
        for (i, (&a, &b)) in prior.iter().zip(candidate).enumerate() {
            if a == b {
                continue;
            }
            let (x, y) = ((i % 256) as i32, (i / 256) as i32);
            let (along, across) = if self.horizontal { (x, y) } else { (y, x) };
            if (across - self.cross).abs() > 15
                || along < self.stem.min(self.bar) - 15
                || along > self.stem.max(self.bar) + 15
            {
                peak = peak.max(a.abs_diff(b));
                distant += u32::from((a >= 128) != (b >= 128));
            }
            // Only the changed pixels contribute to the difference in loss.
            error += i32::from(b.abs_diff(reference[i])) - i32::from(a.abs_diff(reference[i]));
        }
        (peak, distant, error)
    }
    fn offset(&self, along: i32, across: i32) -> usize {
        if self.horizontal {
            (across * 256 + along) as usize
        } else {
            (along * 256 + across) as usize
        }
    }
    fn covered(&self, ink: &[u8]) -> bool {
        (self.stem.min(self.bar)..=self.stem.max(self.bar))
            .all(|y| (-1..=1).all(|dx| ink[self.offset(y, self.cross + dx)] >= 128))
    }
    // Only extend the tangent at the endpoint that owns the stem. Moving
    // the entire stroke would risk losing its junction at the opposite end.
    fn extend(&self, t: &Trial, params: &MinchoParams, pixels: f64) -> Option<Trial> {
        let mut next = t.clone();
        let points = t.stroke.all_points();
        let dir = (self.bar - self.stem).signum() as f64;
        let frame = |q: P| {
            let x = ((q.x - 100.) * params.scale_x + 100. + params.offset_x) * 1.28;
            let y = ((q.y - 100.) * params.scale_y + 100. + params.offset_y) * 1.28;
            if self.horizontal { (x, y) } else { (y, x) }
        };
        let n = points.len();
        for (i, j) in [(0, 1), (n - 1, n - 2)] {
            let (y, x) = frame(points[i]);
            let (inner, s) = frame(points[j]);
            if (y - self.stem as f64).abs() > 12.
                || (x - self.cross as f64).abs() > 11.
                || (y - inner) * dir < 6.
                || (x - s).abs() > (y - inner).abs() * 0.28
            {
                continue;
            }
            let fraction = pixels / (y - inner).abs();
            let dx = (points[i].x - points[j].x) * fraction;
            let dy = (points[i].y - points[j].y) * fraction;
            let mut k = 0;
            next.stroke.map_points(|q| {
                let end = k == i;
                k += 1;
                if end { P::new(q.x + dx, q.y + dy) } else { q }
            });
            return Some(next);
        }
        None
    }
}

fn image(trials: &[Trial], ctx: &[AnalyzedStroke<'_>], params: &MinchoParams) -> kurbo::BezPath {
    let mut path = kurbo::BezPath::new();
    for (t, c) in trials.iter().zip(ctx) {
        path.extend(t.path(c, params).elements().iter().copied());
    }
    path
}

fn repair(
    case: &Case,
    font: &RefFont,
    spacing_dir: Option<&Path>,
) -> Result<(Vec<u8>, Vec<u8>, Value), String> {
    let r = &case.input;
    let (cp, vs) = milestone::parse_sequence(&r.cp)?;
    let (gid, path) = milestone::outline(font, cp, vs)?.ok_or("no reference")?;
    if gid.to_string() != r.gid || case.hits.is_empty() || !case.hits.iter().all(Hit::valid) {
        return Err("invalid reference or junction".into());
    }
    let mut store = MemoryGlyphStore::new();
    for (name, val) in &r.deps {
        store.insert(name, val);
    }
    store.insert(&r.kage, &r.raw);
    let ex = expand_glyph(&store, &r.kage, 12);
    if !ex.missing_refs.is_empty() || ex.truncated_depth || !(1..=256).contains(&ex.strokes.len()) {
        return Err("invalid expansion".into());
    }
    let reference = rasterize_kage_path(&path, 128);
    let p = MinchoParams::default();
    let ctx = analyze_strokes(&ex.strokes, &p);
    let strength = match case.slot.as_str() {
        "control" | "guided" => 1.,
        "g75" => 0.75,
        "g50" => 0.5,
        "g25" => 0.25,
        _ => return Err("unsupported trial".into()),
    };
    let guide = (case.slot != "control").then(|| guidance(r, &ex.strokes, &reference, &ctx, &p));
    let mut trials: Vec<_> = optimize(&ctx, &p, &reference, guide.as_deref())
        .iter()
        .zip(&ctx)
        .map(|(t, a)| t.tempered(a.stroke, strength))
        .collect();
    let before = rasterize_kage_path(&image(&trials, &ctx, &p), 256);
    let target = rasterize_kage_path(&path, 256);
    let mut ink = before.clone();
    let mut edits = Vec::new();
    for (h, hit) in case.hits.iter().enumerate() {
        if hit.covered(&ink) {
            continue;
        }
        let distance = hit.stem.abs_diff(hit.bar);
        let mut best = None;
        let mut lowest = (u8::MAX, u32::MAX, i32::MAX);
        for (i, t) in trials.iter().enumerate() {
            if hit.extend(t, &p, 1.).is_none() {
                continue;
            }
            let old = rasterize_kage_path(&t.path(&ctx[i], &p), 256);
            if old[hit.offset(hit.stem, hit.cross)] < 128 {
                continue;
            }
            for quarter in -2..=9 {
                let px = f64::from(distance) + f64::from(quarter) * 0.25;
                let Some(next) = hit.extend(t, &p, px) else {
                    continue;
                };
                let single = rasterize_kage_path(&next.path(&ctx[i], &p), 256);
                if !hit.covered(&single) {
                    continue;
                }
                let mut candidate = trials.clone();
                candidate[i] = next.clone();
                let draw = rasterize_kage_path(&image(&candidate, &ctx, &p), 256);
                let cost = hit.cost(&ink, &draw, &target);
                if cost < lowest && hit.covered(&draw) {
                    lowest = cost;
                    best = Some((i, next, px, draw));
                }
            }
        }
        if let Some((i, t, px, draw)) = best {
            trials[i] = t;
            ink = draw;
            edits.push(json!({"hit":h,"stroke":i,"extension_px":px}));
        }
    }
    if let Some(dir) = spacing_dir {
        spacing::search(dir, case, &trials, &ctx, &p, &target, &before, &ink)?;
    }
    // The sidecar is consumed independently of the optimizer. Verify the
    // serialized outline itself before passing the mask to selection.
    let svg = image(&trials, &ctx, &p).to_svg();
    let replay = kurbo::BezPath::from_svg(&svg).map_err(|e| e.to_string())?;
    if rasterize_kage_path(&replay, 256) != ink {
        return Err("SVG replay changed the mask".into());
    }
    Ok((
        before,
        ink,
        json!({"index":case.index,"kage":r.kage,"edits":edits,"svg":svg}),
    ))
}

pub(crate) fn run(args: Args) -> Result<(), String> {
    let ipa = RefFont::load(&args.ipamj, "IPAmj").map_err(|e| e.to_string())?;
    let gj = RefFont::load(&args.acgjm, "GJ").map_err(|e| e.to_string())?;
    let cases: Vec<Case> =
        serde_json::from_slice(&fs::read(&args.input).map_err(|e| e.to_string())?)
            .map_err(|e| e.to_string())?;
    fs::create_dir_all(&args.out_dir).map_err(|e| e.to_string())?;
    let spacing_dir = args.spacing.then(|| args.out_dir.join("spacing"));
    if let Some(directory) = &spacing_dir {
        fs::create_dir_all(directory).map_err(|e| e.to_string())?;
        let mut ids = std::collections::HashSet::new();
        if cases.iter().any(|c| !ids.insert(c.index)) {
            return Err("duplicate case index".into());
        }
    }
    for (n, chunk) in cases.chunks(128).enumerate() {
        let results = chunk
            .par_iter()
            .map(|c| {
                let font = match (c.src.as_str(), c.route.as_str()) {
                    ("0", "jis" | "han" | "ivs") => &ipa,
                    ("1", "gj") => &gj,
                    _ => return Err("unsupported route".into()),
                };
                repair(c, font, spacing_dir.as_deref())
                    .map_err(|e| format!("{}: {e}", c.input.kage))
            })
            .collect::<Result<Vec<_>, String>>()?;
        let file = fs::File::create(args.out_dir.join(format!("{n:03}.bin")))
            .map_err(|e| e.to_string())?;
        let mut w = BufWriter::new(file);
        for (a, b, _) in &results {
            w.write_all(a)
                .and_then(|_| w.write_all(b))
                .map_err(|e| e.to_string())?;
        }
        w.flush().map_err(|e| e.to_string())?;
        let meta: Vec<_> = results.iter().map(|(_, _, m)| m).collect();
        fs::write(
            args.out_dir.join(format!("{n:03}.json")),
            serde_json::to_vec(&meta).map_err(|e| e.to_string())?,
        )
        .map_err(|e| e.to_string())?;
        eprintln!("{n:03} {}", chunk.len());
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_format::expand_kage;

    #[test]
    fn only_the_contact_end_moves() {
        let ex = expand_kage(&MemoryGlyphStore::new(), "1:22:4:100:30:100:100", 12);
        let t = Trial {
            stroke: ex.strokes[0].clone(),
            weight: 0.92,
        };
        let params = MinchoParams::default();
        let hit = Hit {
            horizontal: false,
            cross: 128,
            stem: 128,
            bar: 132,
        };
        let r = hit.extend(&t, &params, 4.).unwrap();
        let mut expected = t.stroke.clone();
        if let Stroke::Straight { p2, .. } = &mut expected {
            p2.y += 4. / (1.28 * params.scale_y);
        }
        assert_eq!(r.stroke, expected);
        assert_eq!(r.weight, t.weight);
        assert!(
            Hit {
                horizontal: true,
                ..hit
            }
            .extend(&t, &params, 4.)
            .is_none()
        );
        assert!(Hit { cross: 25, ..hit }.extend(&t, &params, 4.).is_none());
        assert!(Hit { bar: 120, ..hit }.extend(&t, &params, 4.).is_none());
    }

    #[test]
    fn coverage_requires_a_continuous_connection_in_either_direction() {
        for horizontal in [true, false] {
            let h = Hit {
                horizontal,
                cross: 52,
                stem: 101,
                bar: 96,
            };
            let mut image = vec![0; 65536];
            for y in 96..=101 {
                for x in 51..=53 {
                    image[h.offset(y, x)] = 255;
                }
            }
            assert!(h.valid() && h.covered(&image));
            image[h.offset(99, 52)] = 0;
            assert!(!h.covered(&image));
            assert!(!Hit { bar: 0, ..h }.valid());
            assert!(!Hit { stem: 96, ..h }.valid());
        }
    }
}
