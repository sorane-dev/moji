//! Return brush measurements to Mincho strokes, preserving stroke order,
//! endpoints' codes and the renderer's own terminals. No Noto data enters here.
pub(crate) mod junction;
use super::*;
use moji_kage_engine::{
    AnalyzedStroke, MinchoParams, analyze_strokes, mincho::render_analyzed_stroke, to_svg_path,
};
use moji_kage_format::{ExpandedStroke as Stroke, Point2 as P};
use std::path::PathBuf;

#[derive(clap::Args)]
pub(crate) struct Args {
    #[arg(long)]
    input: PathBuf,
    #[arg(long)]
    ipamj: PathBuf,
    #[arg(long)]
    out_dir: PathBuf,
}
#[derive(Clone)]
struct Trial {
    stroke: Stroke,
    weight: f64,
}
impl Trial {
    fn path(&self, ctx: &AnalyzedStroke<'_>, params: &MinchoParams) -> kurbo::BezPath {
        let state = AnalyzedStroke {
            stroke: &self.stroke,
            modifier_scale: ctx.modifier_scale * self.weight,
            ..ctx.clone()
        };
        render_analyzed_stroke(&state, params)
    }
    // Ease displacement and weight together in parameter space. Rebuild
    // terminals from the Mincho model at every strength.
    fn tempered(&self, base: &Stroke, strength: f64) -> Self {
        if strength == 1. {
            return self.clone();
        }
        let mut points = base.all_points().into_iter();
        let mut t = self.clone();
        t.stroke.map_points(|q| {
            let p = points.next().expect("same primitive");
            P::new(p.x + (q.x - p.x) * strength, p.y + (q.y - p.y) * strength)
        });
        t.weight = 1. + (self.weight - 1.) * strength;
        t
    }
    fn moved(&self, x: f64, y: f64, controls: bool) -> Self {
        let mut t = self.clone();
        let mut i = 0;
        let n = match t.stroke {
            Stroke::QuadCurve { .. } => 3,
            Stroke::CubicCurve { .. } => 4,
            _ => 0,
        };
        t.stroke.map_points(|p| {
            i += 1;
            if !controls || (i > 1 && i < n) {
                P::new(p.x + x, p.y + y)
            } else {
                p
            }
        });
        t
    }
}

// Project the fitted centerline back onto the source primitive. Move straight
// stems rigidly and move bends by their corner. Only curves get new controls.
fn project(ctx: &AnalyzedStroke<'_>, brush: &BrushPath, p: &MinchoParams) -> Trial {
    let inv = |q: moji_kage_format::doc::Point| {
        P::new(
            (q.x as f64 - 100. - p.offset_x) / p.scale_x + 100.,
            (q.y as f64 - 100. - p.offset_y) / p.scale_y + 100.,
        )
    };
    let c = &brush.curves[0];
    let mid = inv(c.sample(brush.start, brush.radius, 0.5).0);
    let mut stroke = ctx.stroke.clone();
    let a = stroke.start_point();
    let b = stroke.end_point();
    let bounded = |old: P, new: P| {
        P::new(
            old.x + (new.x - old.x).clamp(-6., 6.),
            old.y + (new.y - old.y).clamp(-6., 6.),
        )
    };
    let move_by = |q: &mut P, src: P, dst: P| {
        q.x += (dst.x - src.x).clamp(-5., 5.);
        q.y += (dst.y - src.y).clamp(-5., 5.);
    };
    let quad =
        |u: P, m: P, v: P| P::new(2. * m.x - (u.x + v.x) * 0.5, 2. * m.y - (u.y + v.y) * 0.5);
    match &mut stroke {
        Stroke::Straight { .. } => {
            let center = P::new((a.x + b.x) / 2., (a.y + b.y) / 2.);
            stroke.map_points(|mut q| {
                move_by(&mut q, center, mid);
                q
            });
        }
        Stroke::Bend { p2, .. } | Stroke::OtsuCurve { p2, .. } => {
            let corner = *p2;
            stroke.map_points(|mut q| {
                move_by(&mut q, corner, inv(c.end));
                q
            });
        }
        Stroke::QuadCurve { p1, p2, p3, .. } => {
            *p1 = bounded(*p1, inv(brush.start));
            *p3 = bounded(*p3, inv(c.end));
            *p2 = bounded(*p2, quad(*p1, mid, *p3));
        }
        Stroke::CubicCurve { p1, p2, p3, p4, .. } => {
            *p1 = bounded(*p1, inv(brush.start));
            *p2 = bounded(*p2, inv(c.c1));
            *p3 = bounded(*p3, inv(c.c2));
            *p4 = bounded(*p4, inv(c.end));
        }
        Stroke::VertSweep { p1, p2, p3, p4, .. } => {
            let end = &brush.curves[1];
            let corner = *p2;
            move_by(p1, corner, inv(c.end));
            move_by(p2, corner, inv(c.end));
            *p4 = bounded(*p4, inv(end.end));
            *p3 = bounded(
                *p3,
                quad(*p2, inv(end.sample(c.end, c.end_radius, 0.5).0), *p4),
            );
        }
        Stroke::FillShape { .. } => {}
    }
    let nominal = if (a.x - b.x).abs() > 3. * (a.y - b.y).abs() {
        p.horiz_half_w * ctx.scale_h
    } else {
        p.vert_half_w * ctx.scale_v
    };
    let weight = (c.mid_radius as f64 / (nominal * ctx.modifier_scale)).clamp(0.84, 1.16);
    Trial { stroke, weight }
}

fn overlay(base: &mut [u8], stroke: &[u8]) {
    for (x, y) in base.iter_mut().zip(stroke) {
        *x = (*x).max(*y)
    }
}
fn loss(rest: &[u8], stroke: &[u8], reference: &[u8]) -> u32 {
    rest.iter()
        .zip(stroke)
        .zip(reference)
        .map(|((&a, &b), &r)| u32::from(a.max(b).abs_diff(r)))
        .sum()
}

fn optimize(
    ctx: &[AnalyzedStroke<'_>],
    params: &MinchoParams,
    reference: &[u8],
    guide: Option<&[Trial]>,
) -> Vec<Trial> {
    let raster = |t: &Trial, i: usize| rasterize_kage_path(&t.path(&ctx[i], params), 128);
    // A prefix/suffix composite keeps unrelated strokes fixed during a trial.
    let mut mask = vec![0; 128 * 128];
    let mut suffix = Vec::with_capacity(ctx.len());
    let base: Vec<_> = ctx
        .iter()
        .map(|a| Trial {
            stroke: a.stroke.clone(),
            weight: 1.,
        })
        .collect();
    for (i, t) in base.iter().enumerate().rev() {
        suffix.push(mask.clone());
        overlay(&mut mask, &raster(t, i));
    }
    mask.fill(0);
    let mut choices = Vec::with_capacity(ctx.len());
    for (i, t) in base.into_iter().enumerate() {
        let mut rest = suffix.pop().unwrap();
        overlay(&mut rest, &mask);
        let mut best = t;
        let mut ink = raster(&best, i);
        let mut err = loss(&rest, &ink, reference);
        let mut consider = |candidate: Trial, best: &mut Trial| {
            let next = raster(&candidate, i);
            let cost = loss(&rest, &next, reference);
            if cost < err {
                *best = candidate;
                err = cost;
                ink = next;
            }
        };
        if let Some(g) = guide {
            consider(g[i].clone(), &mut best)
        }
        let curve = matches!(
            best.stroke,
            Stroke::QuadCurve { .. } | Stroke::CubicCurve { .. }
        );
        for step in [2.5, 1.25, 0.55] {
            for axis in 0..if curve { 5 } else { 3 } {
                let start = best.clone();
                for sign in [-1., 1.] {
                    let d = sign * step;
                    let cand = match axis {
                        0 => start.moved(d, 0., false),
                        1 => start.moved(0., d, false),
                        2 => Trial {
                            weight: (start.weight + d * 0.06).clamp(0.8, 1.2),
                            ..start.clone()
                        },
                        3 => start.moved(d, 0., true),
                        _ => start.moved(0., d, true),
                    };
                    consider(cand, &mut best);
                }
            }
        }
        overlay(&mut mask, &ink);
        choices.push(best);
    }
    choices
}

fn fit(r: &Input, font: &RefFont) -> Result<([Vec<u8>; 5], Value), String> {
    let (cp, vs) = milestone::parse_sequence(&r.cp)?;
    let (gid, path) = milestone::outline(font, cp, vs)?.ok_or("no reference")?;
    if gid.to_string() != r.gid {
        return Err("GID mismatch".into());
    }
    let mut store = MemoryGlyphStore::new();
    for (name, val) in &r.deps {
        store.insert(name, val);
    }
    store.insert(&r.kage, &r.raw);
    let ex = expand_glyph(&store, &r.kage, 12);
    if !ex.missing_refs.is_empty() || ex.truncated_depth {
        return Err("unresolved expansion".into());
    }
    fit_expanded(r, &path, &ex.strokes)
}

fn guidance(
    r: &Input,
    strokes: &[Stroke],
    reference: &[u8],
    ctx: &[AnalyzedStroke<'_>],
    p: &MinchoParams,
) -> Vec<Trial> {
    let glyph = KageGlyph {
        entries: strokes
            .iter()
            .map(|s| KageEntry::Stroke(KageStroke::from_expanded_stroke(s)))
            .collect(),
    };
    let target = build_target_glyph(
        &r.kage,
        floats(reference),
        ScriptHint::Unknown,
        0.95,
        1,
        false,
    );
    // No path joining, trimming, terminal additions or reordering.
    let mut brush = pen::infer(&target, &glyph, reference, false);
    pen::fit(&mut brush, reference);
    ctx.iter()
        .zip(brush.iter())
        .map(|(a, b)| project(a, b, p))
        .collect()
}

pub(super) fn fit_expanded(
    r: &Input,
    reference_path: &kurbo::BezPath,
    strokes: &[Stroke],
) -> Result<([Vec<u8>; 5], Value), String> {
    // 256 accommodates the longest frozen expansion (225), and bounds the
    // per-worker prefix/suffix cache used by the coordinate search.
    if strokes.is_empty() || strokes.len() > 256 {
        return Err("unsupported expansion".into());
    }
    let reference = rasterize_kage_path(reference_path, 128);
    let p = MinchoParams::default();
    let ctx = analyze_strokes(strokes, &p);
    let guide = guidance(r, strokes, &reference, &ctx, &p);
    let control = optimize(&ctx, &p, &reference, None);
    let guided = optimize(&ctx, &p, &reference, Some(&guide));
    let mut data = json!({"kage":r.kage,"cp":r.cp});
    let masks = [
        ("control", &control, 1.),
        ("guided", &guided, 1.),
        ("g75", &guided, 0.75),
        ("g50", &guided, 0.50),
        ("g25", &guided, 0.25),
    ]
    .map(|(key, trials, amount)| {
        let mut path = kurbo::BezPath::new();
        for (a, t) in ctx.iter().zip(trials) {
            let outline = t.tempered(a.stroke, amount).path(a, &p);
            path.extend(outline.elements().iter().copied());
        }
        data[key] = json!(to_svg_path(&path));
        rasterize_kage_path(&path, 256)
    });
    Ok((masks, data))
}
pub(crate) fn run(args: Args) -> Result<(), String> {
    let font = RefFont::load(&args.ipamj, "IPAmj").map_err(|e| e.to_string())?;
    let input: Vec<Input> =
        serde_json::from_slice(&fs::read(args.input).map_err(|e| e.to_string())?)
            .map_err(|e| e.to_string())?;
    fs::create_dir_all(&args.out_dir).map_err(|e| e.to_string())?;
    let start = std::time::Instant::now();
    for (i, rows) in input.chunks(128).enumerate() {
        let results = rows
            .par_iter()
            .map(|r| fit(r, &font).map_err(|e| format!("{}: {e}", r.kage)))
            .collect::<Result<Vec<_>, _>>()?;
        let bytes: Vec<u8> = results
            .iter()
            .flat_map(|(pair, _)| pair.iter().flatten().copied())
            .collect();
        fs::write(args.out_dir.join(format!("{i:03}.bin")), bytes).map_err(|e| e.to_string())?;
        let meta: Vec<_> = results.iter().map(|(_, m)| m).collect();
        fs::write(
            args.out_dir.join(format!("{i:03}.json")),
            serde_json::to_vec(&meta).map_err(|e| e.to_string())?,
        )
        .map_err(|e| e.to_string())?;
        eprintln!("{i:03} {} {:.2}", rows.len(), start.elapsed().as_secs_f32());
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_format::{doc::Point, expand_kage};

    #[test]
    fn neutral_trials_reproduce_the_whole_glyph() {
        let store = MemoryGlyphStore::new();
        let ex = expand_kage(
            &store,
            "1:0:2:20:45:160:45$1:22:4:140:45:140:170$2:7:8:30:25:25:130:70:140",
            12,
        );
        assert_eq!(ex.strokes.len(), 3);
        let opts = RenderOptions::default();
        let mut path = kurbo::BezPath::new();
        for a in analyze_strokes(&ex.strokes, &opts.params) {
            let trial = Trial {
                stroke: a.stroke.clone(),
                weight: 1.,
            };
            path.extend(trial.path(&a, &opts.params).elements().iter().copied());
        }
        assert_eq!(path, render_strokes(&ex.strokes, &opts).unwrap());
    }

    #[test]
    fn brush_guidance_cannot_bend_a_stem_or_replace_its_terminals() {
        let ex = expand_kage(&MemoryGlyphStore::new(), "1:22:4:120:40:120:170", 12);
        let p = MinchoParams::default();
        let ctx = analyze_strokes(&ex.strokes, &p);
        let s = ctx[0].stroke;
        let brush = BrushPath {
            start: Point::new(102., 38.),
            radius: 1.,
            curves: vec![BrushCurve {
                c1: Point::new(90., 60.),
                c2: Point::new(120., 140.),
                end: Point::new(120., 180.),
                mid_radius: 0.1,
                end_radius: 0.1,
            }],
        };
        let t = project(&ctx[0], &brush, &p);
        assert_eq!(t.tempered(s, 0.).stroke, *s);
        for amount in [0.25, 0.5, 0.75, 1.] {
            let trial = t.tempered(s, amount);
            assert_eq!(trial.stroke.head(), s.head());
            assert_eq!(trial.stroke.tail(), s.tail());
            assert_eq!(trial.stroke.start_point().x, trial.stroke.end_point().x);
            assert_eq!(
                trial.stroke.end_point().y - trial.stroke.start_point().y,
                130.
            );
            assert!((0.8..=1.2).contains(&trial.weight));
        }
    }
}
