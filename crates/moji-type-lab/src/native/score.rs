//! Holdout scorer. The reference mask is used for reporting only.
use clap::Args;
use moji_kage_engine::{StyleParams, rasterize_path_u8};
use moji_kage_format::{ExpandResult, GlyphStore};
use moji_type_lab::{
    draft::{Controls, Mode, Proposal, combine},
    expand, jp_name,
    measure::{Metrics, axis, reference, stroke_measures, topology},
    model::Designer,
    profile::{PROBES, Profile, standard},
    store,
};
use rayon::prelude::*;
use serde::Serialize;
use std::{collections::BTreeMap, fs, io::Write, path::PathBuf};

#[derive(Args)]
pub struct Score {
    #[arg(long, default_value = "work/type-lab/dictionary.json")]
    dict: PathBuf,
    #[arg(long, default_value = "presets/type-lab/optics.safetensors")]
    model: PathBuf,
    #[arg(long)]
    chars: PathBuf,
    #[arg(long)]
    out: PathBuf,
    #[arg(long)]
    ablate: bool,
    /// Skip another repertoire's skeletons even if the code points differ.
    #[arg(long)]
    distinct_from: Option<PathBuf>,
    /// Explicit classification for fonts without a genre in the filename.
    #[arg(long, value_parser = ["mincho","gothic"])]
    genre: Option<String>,
    #[arg(required = true)]
    fonts: Vec<PathBuf>,
}

#[derive(Serialize)]
struct ResultRow {
    metrics: Metrics,
    topology: [usize; 2],
    iou: f32,
    gray_mae: f32,
    stem_error: [Option<f32>; 2],
    brush_error: [Option<f32>; 3],
    fit: f32,
}

fn row(
    g: &ExpandResult,
    p: Profile,
    base: Metrics,
    img: &[u8],
    target: &[u8],
    fit: f32,
) -> ResultRow {
    let mut inter = 0usize;
    let mut union = 0usize;
    let mut gray = [0i32; 625];
    for (i, (&a, &b)) in img.iter().zip(target).enumerate() {
        inter += usize::from(a.min(b) >= 128);
        union += usize::from(a.max(b) >= 128);
        gray[i / 1600 * 25 + i % 200 / 8] += a as i32 - b as i32;
    }
    let mut stem = [vec![], vec![]];
    let mut brush = [vec![], vec![], vec![]];
    use moji_type_lab::nib;
    let metrics = Metrics::measure(img);
    let real_frame = nib::frame(p, base, Metrics::measure(target));
    let draft_frame = nib::frame(p, base, metrics);
    for s in &g.strokes {
        if nib::role(s).is_some() {
            let a = nib::widths(target, s, real_frame);
            let b = nib::widths(img, s, draft_frame);
            for k in 0..3 {
                if a[k] >= 1.5 && a[k] <= 1.58 * p.vertical + 0.8 {
                    brush[k].push((a[k] - b[k]).abs());
                }
            }
        }
        if let Some(k) = axis(s) {
            let real = stroke_measures(target, s)[0];
            let w = stroke_measures(img, s)[0];
            let size = [p.horizontal, p.vertical][k];
            if (0.46..1.48).contains(&(real / size)) {
                stem[k].push((real - w).abs());
            }
        }
    }
    ResultRow {
        metrics,
        brush_error: brush.map(|v| (!v.is_empty()).then(|| v.iter().sum::<f32>() / v.len() as f32)),
        topology: topology(img),
        iou: inter as f32 / union.max(1) as f32,
        gray_mae: gray.iter().map(|x| x.abs()).sum::<i32>() as f32 / (255. * 400.),
        stem_error: stem.map(|v| (!v.is_empty()).then(|| v.iter().sum::<f32>() / v.len() as f32)),
        fit,
    }
}

pub fn run(a: Score) -> Result<(), Box<dyn std::error::Error>> {
    let db = store(&serde_json::from_slice(&fs::read(a.dict)?)?);
    let net = Designer::load(&fs::read(a.model)?)?;
    let mut exclude = std::collections::HashSet::new();
    if let Some(other) = a.distinct_from {
        for ch in fs::read_to_string(other)?
            .chars()
            .filter(|c| !c.is_whitespace())
        {
            let key = jp_name(&db, ch).ok_or_else(|| format!("missing {ch}"))?;
            let g = expand(&db, db.get(&key).unwrap())?;
            exclude.insert(serde_json::to_vec(&g.strokes)?);
        }
    }
    let mut glyphs = vec![];
    for ch in fs::read_to_string(a.chars)?
        .chars()
        .filter(|ch| !ch.is_whitespace())
    {
        if PROBES.contains(ch) {
            return Err(format!("probe in score set {ch}").into());
        }
        let key = jp_name(&db, ch).ok_or_else(|| format!("missing {ch}"))?;
        let g = expand(&db, db.get(&key).unwrap()).map_err(|e| format!("{ch}: {e}"))?;
        if !exclude.is_empty() && exclude.contains(&serde_json::to_vec(&g.strokes)?) {
            continue;
        }
        glyphs.push((ch, g));
    }
    fs::create_dir_all(&a.out)?;
    for path in a.fonts {
        let name = path
            .file_stem()
            .unwrap()
            .to_str()
            .ok_or("expected UTF-8 filename")?;
        let mincho = a.genre.as_ref().map_or_else(
            || name.contains("Serif") || name.contains("Mincho"),
            |v| v == "mincho",
        );
        let bytes = fs::read(&path)?;
        let face = super::font(&bytes, 0)?;
        let p = Profile::for_drafting(&db, &face, mincho, &net)?;
        let base = if mincho {
            StyleParams::mincho()
        } else {
            StyleParams::gothic()
        };
        let rows = glyphs
            .par_iter()
            .map(|(ch, g)| {
                let Some(target) = reference(&face, *ch) else {
                    return Ok(None);
                };
                let mut result = BTreeMap::new();
                let design = Proposal::new(g, p, &net, 0);
                let baseline = standard(g, base);
                for (label, path) in [("standard", &baseline), ("probes", &design.prior)] {
                    result.insert(
                        label,
                        row(
                            g,
                            p,
                            design.base,
                            &rasterize_path_u8(path, 200),
                            &target,
                            1.,
                        ),
                    );
                }
                for (label, mode) in [
                    ("flow", Mode::Flow),
                    ("sampled", Mode::Sampled),
                    ("unprotected", Mode::Flow),
                    ("local", Mode::Local),
                    ("global", Mode::Global),
                    ("mean", Mode::Mean),
                    ("heuristic", Mode::Heuristic),
                    ("no_brush", Mode::NoBrush),
                    ("uncalibrated", Mode::Uncalibrated),
                ] {
                    if !a.ablate && !matches!(label, "flow" | "sampled") {
                        continue;
                    }
                    let draft = design
                        .draft(
                            mode,
                            &Controls {
                                protect: label != "unprotected",
                                ..Default::default()
                            },
                        )
                        .map_err(|e| format!("{ch}: {e}"))?;
                    let img = rasterize_path_u8(&combine(&draft.paths), 200);
                    result.insert(label, row(g, p, design.base, &img, &target, draft.plan.fit));
                }
                Ok::<_, String>(Some((
                    *ch,
                    g.strokes.len(),
                    Metrics::measure(&target),
                    topology(&target),
                    result,
                )))
            })
            .collect::<Result<Vec<_>, _>>()?;
        let mut out =
            std::io::BufWriter::new(fs::File::create(a.out.join(format!("{name}.jsonl")))?);
        eprintln!("{name} {}/{}", rows.iter().flatten().count(), glyphs.len());
        for item in rows.into_iter().flatten() {
            serde_json::to_writer(&mut out, &item)?;
            writeln!(out)?;
        }
        out.flush()?;
    }
    Ok(())
}
