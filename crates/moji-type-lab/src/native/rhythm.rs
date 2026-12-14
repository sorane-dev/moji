//! Train on adjacent real glyphs in the same split. Only the character
//! whose side is being predicted is replaced by a draft.
use clap::Args;
use kurbo::BezPath;
use moji_kage_engine::rasterize_path_u8;
use moji_type_lab::{
    draft::{Controls, Mode, Proposal, combine},
    expand,
    features::{GLOBAL, Structure},
    measure::{Metrics, reference},
    model::Designer,
    profile::{PROBES, Profile},
    proof::resolve,
    rhythm::{Edges, Rhythm as Fitter, edges, features, gap},
    store,
};
use rayon::prelude::*;
use std::{
    fs,
    io::{BufWriter, Write},
    path::PathBuf,
};

#[derive(Args)]
pub struct Rhythm {
    #[arg(long, default_value = "work/type-lab/dictionary.json")]
    dict: PathBuf,
    #[arg(long, default_value = "presets/type-lab/optics.safetensors")]
    model: PathBuf,
    /// Shuffled within one split, shared between faces.
    #[arg(long)]
    chars: PathBuf,
    #[arg(long)]
    out: PathBuf,
    #[arg(long,default_value_t=1,value_parser=clap::value_parser!(u8).range(1..=8))]
    copies: u8,
    /// Apply a frozen fitting model and remeasure instead of emitting training examples.
    #[arg(long)]
    evaluate: Option<PathBuf>,
    /// Also export the central characters before and after fitting in both axes.
    #[arg(long, requires = "evaluate")]
    specimens: bool,
    #[arg(required = true)]
    fonts: Vec<PathBuf>,
}
struct Glyph {
    ch: char,
    paths: Vec<BezPath>,
    goal: Metrics,
    condition: [f32; GLOBAL],
    real: Edges,
    draft: Edges,
}

pub fn run(args: Rhythm) -> Result<(), Box<dyn std::error::Error>> {
    let db = store(&serde_json::from_slice(&fs::read(args.dict)?)?);
    let net = Designer::load(&fs::read(args.model)?)?;
    let fit = args
        .evaluate
        .as_ref()
        .map(|f| Fitter::load(&fs::read(f).map_err(|e| e.to_string())?))
        .transpose()?;
    let mut glyphs = Vec::new();
    for c in fs::read_to_string(&args.chars)?
        .chars()
        .filter(|c| !c.is_whitespace())
    {
        if PROBES.contains(c) {
            return Err("probes must be held out".into());
        }
        let g = expand(&db, &resolve(&db, c)?.1)?;
        let structure = Structure::new(&g);
        glyphs.push((c, g, structure));
    }
    fs::create_dir_all(&args.out)?;
    for path in args.fonts {
        let name = path.file_stem().unwrap().to_str().ok_or("invalid label")?;
        let mincho = name.contains("Mincho")
            || name.contains("Serif")
            || matches!(name, "KaiseiTokumin-Regular" | "ipaexm");
        let file = fs::read(&path)?;
        let face = super::font(&file, 0)?;
        let p = Profile::for_drafting(&db, &face, mincho, &net)?;
        let rows = glyphs
            .par_iter()
            .map(|(ch, g, s)| {
                let Some(target) = reference(&face, *ch) else {
                    return Ok(None);
                };
                let d = Proposal::new(g, p, &net, 0).draft(Mode::Flow, &Controls::default())?;
                let mask = rasterize_path_u8(&combine(&d.paths), 200);
                Ok::<_, String>(Some(Glyph {
                    ch: *ch,
                    paths: if fit.is_some() { d.paths } else { vec![] },
                    goal: if fit.is_some() {
                        Metrics::measure(&target)
                    } else {
                        Metrics::default()
                    },
                    condition: s.condition(p, Metrics::measure(&mask)),
                    real: edges(&target),
                    draft: edges(&mask),
                }))
            })
            .collect::<Result<Vec<_>, _>>()?;
        let items: Vec<_> = rows.into_iter().flatten().collect();
        let n = items.len();
        if n < 3 {
            return Err(format!("too few glyphs in {name}").into());
        }
        if let Some(net) = &fit {
            let data = items
                .par_iter()
                .enumerate()
                .map(|(i, g)| {
                    let mut out = vec![];
                    let measure = |m: Metrics| {
                        [
                            (m.ink - g.goal.ink).abs(),
                            (m.center[0] - g.goal.center[0]).hypot(m.center[1] - g.goal.center[1]),
                            0.5 * ((m.span[0] - g.goal.span[0]).abs()
                                + (m.span[1] - g.goal.span[1]).abs()),
                        ]
                    };
                    let before = measure(Metrics::of(&combine(&g.paths)));
                    // Real and drafted neighbours are held constant between the two
                    // central glyphs. The model never sees its own target outline.
                    for drafts in [false, true] {
                        for vertical in [false, true] {
                            let side = 2 * usize::from(vertical);
                            let pair = |stride: usize| {
                                let at = |j: usize| {
                                    if drafts {
                                        &items[j].draft
                                    } else {
                                        &items[j].real
                                    }
                                };
                                [
                                    &at((i + n - stride) % n)[side + 1],
                                    &at((i + stride) % n)[side],
                                ]
                            };
                            let neighbors = pair(1);
                            let goals = std::array::from_fn::<_, 2, _>(|k| {
                                gap(&g.real[side + k], neighbors[k])
                            });
                            let error = |v: [f32; 2]| {
                                0.5 * ((goals[0] - v[0]).abs() + (goals[1] - v[1]).abs())
                            };
                            let trial =
                                net.suggest(&g.condition, &g.paths, &g.draft, vertical, neighbors);
                            let shape = |c: moji_type_lab::rhythm::Fitting| {
                                c.transform(&g.paths) * combine(&g.paths)
                            };
                            let after = trial
                                .change
                                .map_or(before, |c| measure(Metrics::of(&shape(c))));
                            let shuffled =
                                net.suggest(&g.condition, &g.paths, &g.draft, vertical, pair(2));
                            let alternative = shuffled.change.map_or(trial.before, |c| {
                                let e = edges(&rasterize_path_u8(&shape(c), 200));
                                std::array::from_fn(|k| gap(&e[side + k], neighbors[k]))
                            });
                            out.push((
                                error(trial.before),
                                error(trial.after),
                                error(alternative),
                                trial.change,
                                after,
                            ));
                        }
                    }
                    (g.ch, before, out)
                })
                .collect::<Vec<_>>();
            if args.specimens {
                use moji_type_lab::proof::{entry, typeface};
                for (axis, kind) in ["horizontal", "vertical", "initial"].iter().enumerate() {
                    let entries = items
                        .iter()
                        .zip(&data)
                        .map(|(glyph, (_, _, values))| {
                            let mut path = combine(&glyph.paths);
                            if axis < 2
                                && let Some(edit) = values[axis].3
                            {
                                path.apply_affine(edit.transform(&glyph.paths));
                            }
                            entry(glyph.ch, path)
                        })
                        .collect::<Vec<_>>();
                    let folder = args.out.join(name).join(kind);
                    fs::create_dir_all(&folder)?;
                    fs::write(
                        folder.join("proof.ttf"),
                        typeface(&entries, p, &Controls::default())?,
                    )?;
                }
            }
            let mut w = BufWriter::new(fs::File::create(args.out.join(format!("{name}.jsonl")))?);
            for record in data {
                serde_json::to_writer(&mut w, &record)?;
                writeln!(w)?;
            }
            w.flush()?;
            eprintln!("{name} {n} placements per axis");
            continue;
        }
        let write_path = args.out.join(format!("{name}.bin"));
        let mut w = BufWriter::new(fs::File::create(write_path.with_extension("tmp"))?);
        // Each block holds a glyph, L R T B. Offsets only apply within the split.
        for copy in 0..args.copies as usize {
            let step = 1 + (copy * 179) % (n - 1);
            for (i, g) in items.iter().enumerate() {
                for side in 0..4 {
                    let j = if side % 2 == 0 {
                        (i + n - step) % n
                    } else {
                        (i + step) % n
                    };
                    let adjacent = &items[j].real[side ^ 1];
                    let x = features(&g.condition, side, &g.draft[side], adjacent);
                    let y = gap(&g.real[side], adjacent) - gap(&g.draft[side], adjacent);
                    for v in x.into_iter().chain([y]) {
                        w.write_all(&v.to_le_bytes())?;
                    }
                }
            }
        }
        w.flush()?;
        fs::rename(write_path.with_extension("tmp"), write_path)?;
        eprintln!("{name} {n} glyphs");
    }
    Ok(())
}
