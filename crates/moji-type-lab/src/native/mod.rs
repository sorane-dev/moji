mod draw;
mod edits;
mod links;
mod pairs;
mod rhythm;
mod score;

use clap::{Parser, Subcommand};
use moji_kage_format::{GlyphStore, Stroke, load_dump_with_history, parse_kage};
use moji_type_lab::{Dictionary, profile::Profile, store};
use rayon::prelude::*;
use std::{
    fs,
    io::Write,
    path::{Path, PathBuf},
};
use ttf_parser::Face;

fn font<'a>(bytes: &'a [u8], index: u32) -> Result<Face<'a>, String> {
    Face::parse(bytes, index).map_err(|e| format!("invalid font: {e:?}"))
}

#[derive(Parser)]
struct Args {
    #[command(subcommand)]
    cmd: Command,
}

#[derive(Subcommand)]
enum Command {
    /// Get weak connected-mark labels for stroke pairs from training fonts.
    Links {
        #[arg(long)]
        dict: PathBuf,
        #[arg(long)]
        chars: PathBuf,
        #[arg(long)]
        out: PathBuf,
        #[arg(required = true)]
        fonts: Vec<PathBuf>,
    },
    /// Extract two-part layout examples from Japanese KAGE definitions.
    Pairs {
        #[arg(long)]
        dict: PathBuf,
        #[arg(long)]
        out: PathBuf,
    },
    /// Evaluate input IDS before and after ink clearance and KAGE rounding.
    CheckLayout(pairs::Audit),
    /// Measure generated proofs against unseen glyphs (no target-conditioned fitting).
    Score(score::Score),
    /// Measure real and draft glyphs against neighbours of the same split.
    Rhythm(rhythm::Rhythm),
    /// Generate SVG, editable JSON, and a verified TTF specimen.
    Draw(draw::Draw),
    /// Make one JSONL file of scalar measurements per face, for offline training.
    Measure {
        #[arg(long)]
        dict: PathBuf,
        #[arg(long)]
        chars: PathBuf,
        #[arg(long)]
        out: PathBuf,
        #[arg(required = true)]
        fonts: Vec<PathBuf>,
    },
    /// Measure sixteen glyphs of a local TTF/OTF/TTC.
    Sample {
        #[arg(long)]
        dict: PathBuf,
        #[arg(long)]
        font: PathBuf,
        #[arg(long, default_value_t = 0)]
        index: u32,
        #[arg(long, default_value = "presets/type-lab/optics.safetensors")]
        model: PathBuf,
        #[arg(long)]
        mincho: bool,
    },
    /// Prune a full GlyphWiki dump to the recursive closure needed by the lab.
    Pack {
        #[arg(long)]
        dump: PathBuf,
        #[arg(long)]
        chars: PathBuf,
        #[arg(long)]
        out: PathBuf,
    },
}

fn pack(dump: &Path, chars: &Path, out: &Path) -> Result<(), Box<dyn std::error::Error>> {
    let mut db = load_dump_with_history(dump)?;
    db.ignore_version = false;
    let mut todo = vec![];
    for ch in fs::read_to_string(chars)?
        .chars()
        .filter(|c| !c.is_whitespace())
    {
        for suffix in ["", "-j", "-01", "-02", "-03", "-04"] {
            todo.push(format!("u{:04x}{suffix}", ch as u32));
        }
    }
    let mut dict = Dictionary::new();
    while let Some(key) = todo.pop() {
        if dict.contains_key(&key) {
            continue;
        }
        if let Some(raw) = db.get(&key) {
            for item in parse_kage(raw) {
                if let Stroke::ComponentRef { name, .. } = item {
                    todo.push(name);
                }
            }
            dict.insert(key, raw.to_owned());
        }
    }
    eprintln!("{} definitions from {} entries", dict.len(), db.len());
    let mut f = std::io::BufWriter::new(fs::File::create(out)?);
    serde_json::to_writer(&mut f, &dict)?;
    f.flush()?;
    Ok(())
}

fn measure(
    dict: &Path,
    chars: &Path,
    fonts: &[PathBuf],
    out: &Path,
) -> Result<(), Box<dyn std::error::Error>> {
    use moji_type_lab::{
        expand, jp_name,
        measure::{Metrics, reference, stroke_measures},
        profile::standard,
    };
    let db = store(&serde_json::from_slice(&fs::read(dict)?)?);
    let mut glyphs = vec![];
    for ch in fs::read_to_string(chars)?
        .chars()
        .filter(|c| !c.is_whitespace())
    {
        let key = jp_name(&db, ch).ok_or_else(|| format!("unknown {ch}"))?;
        let glyph = expand(&db, db.get(&key).unwrap()).map_err(|e| format!("{ch}: {e}"))?;
        glyphs.push((ch, glyph));
    }
    fs::create_dir_all(out)?;
    use moji_type_lab::features::{Structure, TARGET_SCALE};
    let structures: Vec<_> = glyphs.iter().map(|(_, g)| Structure::new(g)).collect();
    let mut content = std::io::BufWriter::new(fs::File::create(out.join("structure.jsonl"))?);
    writeln!(content, "{}", serde_json::to_string(&TARGET_SCALE)?)?;
    for ((ch, g), s) in glyphs.iter().zip(&structures) {
        serde_json::to_writer(&mut content, &(ch, s, &g.strokes))?;
        writeln!(content)?;
    }
    content.flush()?;
    for path in fonts {
        let label = path
            .file_stem()
            .unwrap()
            .to_str()
            .ok_or("expected UTF-8 filename")?;
        let mincho = label.contains("Serif") || label.contains("Mincho");
        let bytes = fs::read(path)?;
        let face = font(&bytes, 0)?;
        let p = Profile::sample(&db, &face, mincho)?;
        let rows: Vec<_> = glyphs
            .par_iter()
            .zip(&structures)
            .filter_map(|((ch, g), structure)| {
                let target = reference(&face, *ch)?;
                let real = Metrics::measure(&target);
                let image = moji_kage_engine::rasterize_path_u8(&standard(g, p.params()), 200);
                let prior = Metrics::measure(&image);
                let pressure = moji_type_lab::nib::observations(g, p, prior, real, &image, &target);
                let local: Vec<_> = g
                    .strokes
                    .iter()
                    .map(|s| stroke_measures(&target, s))
                    .collect();
                Some((
                    *ch,
                    structure.condition(p, prior).to_vec(),
                    prior.array(),
                    real.array(),
                    local,
                    pressure,
                ))
            })
            .collect();
        let mut w = std::io::BufWriter::new(fs::File::create(out.join(format!("{label}.jsonl")))?);
        writeln!(w, "{}", serde_json::to_string(&p)?)?;
        for row in &rows {
            serde_json::to_writer(&mut w, row)?;
            writeln!(w)?;
        }
        w.flush()?;
        eprintln!("{label} {}", rows.len());
    }
    Ok(())
}

pub fn run() -> Result<(), Box<dyn std::error::Error>> {
    match Args::parse().cmd {
        Command::Links {
            dict,
            chars,
            out,
            fonts,
        } => links::run(&dict, &chars, &fonts, &out),
        Command::CheckLayout(args) => pairs::verify(args),
        Command::Pairs { dict, out } => pairs::collect(&dict, &out),
        Command::Score(a) => score::run(a),
        Command::Rhythm(a) => rhythm::run(a),
        Command::Draw(a) => draw::run(a),
        Command::Measure {
            dict,
            chars,
            out,
            fonts,
        } => measure(&dict, &chars, &fonts, &out),
        Command::Sample {
            dict,
            font: path,
            index,
            model,
            mincho,
        } => {
            let db = store(&serde_json::from_slice(&fs::read(dict)?)?);
            let bytes = fs::read(path)?;
            let net = moji_type_lab::model::Designer::load(&fs::read(model)?)?;
            let p = Profile::for_drafting(&db, &font(&bytes, index)?, mincho, &net)?;
            println!("{}", serde_json::to_string(&p)?);
            Ok(())
        }
        Command::Pack { dump, chars, out } => pack(&dump, &chars, &out),
    }
}
