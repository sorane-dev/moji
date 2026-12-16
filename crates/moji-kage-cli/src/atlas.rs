//! A local component library for testing decompositions of printed forms.
//! Do not ship the masks. Full definitions and training pairs stay local.
use moji_kage_engine::{
    MinchoParams,
    optical::{self, Pressure, Treatment},
    raster::rasterize_layers,
};
use moji_kage_format::{GlyphStore, Stroke, expand_glyph, load_dump_with_history, parse_kage};
use rayon::prelude::*;
use serde_json::json;
use std::{
    collections::BTreeSet,
    fs::{self, File},
    io::{BufWriter, Write},
    path::PathBuf,
};

#[derive(clap::Args)]
pub struct Request {
    #[arg(long)]
    dump: PathBuf,
    #[arg(long)]
    params: PathBuf,
    /// Unique root names, one per line. Include only the intended source library.
    #[arg(long)]
    names: PathBuf,
    /// New directory for the catalog, 8-bit masks and successful split masks.
    #[arg(long)]
    out: PathBuf,
    #[arg(long, default_value_t = 96)]
    side: u32,
}

struct View {
    mask: Vec<u8>,
    pair: Option<([String; 2], Vec<u8>)>,
    strokes: usize,
}

/// Descend through exact identity wrappers only, without inferring a
/// component from a textual substring or from a shared character code.
fn resolve(store: &impl GlyphStore, name: &str) -> Option<(String, Option<[String; 2]>)> {
    let mut root = name.to_owned();
    for _ in 0..8 {
        match parse_kage(store.get(&root)?).as_slice() {
            [
                Stroke::ComponentRef {
                    sx,
                    sy,
                    x1,
                    y1,
                    x2,
                    y2,
                    name,
                    sx2,
                    sy2,
                    opt,
                },
            ] if [*sx, *sy, *x1, *y1, *x2, *y2, *sx2, *sy2, *opt]
                == [0., 0., 0., 0., 200., 200., 0., 0., 0.]
                && *name != root =>
            {
                root = name.to_owned();
            }
            [
                Stroke::ComponentRef { name: a, .. },
                Stroke::ComponentRef { name: b, .. },
            ] => return Some((root, Some([a.clone(), b.clone()]))),
            _ => return Some((root, None)),
        }
    }
    None
}

fn render<S: GlyphStore>(store: &S, p: &MinchoParams, key: &str, side: u32) -> Option<View> {
    let (root, names) = resolve(store, key)?;
    let e = expand_glyph(store, &root, 12);
    if e.strokes.is_empty()
        || !e.missing_refs.is_empty()
        || !e.cycle_refs.is_empty()
        || e.truncated_depth
    {
        return None;
    }
    let items = optical::analyze(&e.strokes, p);
    let layers = Pressure::Regular.layers(&items, p, Treatment::Balanced);
    let mask = rasterize_layers(layers.iter(), side);
    if !mask.iter().any(|v| *v > 96) {
        return None;
    }
    let pair = names.and_then(|names| {
        let first = layers
            .iter()
            .zip(&e.source_entry_indices)
            .filter_map(|(path, i)| (*i == 0).then_some(path))
            .collect::<Vec<_>>();
        if first.is_empty() || first.len() == layers.len() {
            return None;
        }
        let first = rasterize_layers(first.into_iter(), side);
        Some((names, first))
    });
    Some(View {
        mask,
        pair,
        strokes: layers.len(),
    })
}

pub fn run(req: Request) -> Result<(), Box<dyn std::error::Error>> {
    if !(32..=256).contains(&req.side) || req.out.exists() {
        return Err("expected a new directory and a mask size of 32 to 256".into());
    }
    let params = crate::load_params(Some(&req.params))?;
    let names = fs::read_to_string(&req.names)?;
    let names = names.lines().collect::<Vec<_>>();
    if names.is_empty()
        || names.iter().any(|k| k.trim() != *k || k.is_empty())
        || names.iter().collect::<BTreeSet<_>>().len() != names.len()
    {
        return Err("empty or ambiguous root list".into());
    }
    let store = load_dump_with_history(&req.dump)?;
    fs::create_dir_all(&req.out)?;
    let output = |name: &str| File::create_new(req.out.join(name)).map(BufWriter::new);
    let mut file = output("index.jsonl")?;
    let mut pixels = output("masks.bin")?;
    let mut pairs = output("parts.bin")?;
    let mut skip = output("missing.txt")?;
    let mut count = 0;
    let mut split = 0;
    for batch in names.chunks(256) {
        let views = batch
            .par_iter()
            .map(|name| render(&store, &params, name, req.side))
            .collect::<Vec<_>>();
        for (name, entry) in batch.iter().zip(views) {
            let Some(v) = entry else {
                writeln!(skip, "{name}")?;
                continue;
            };
            pixels.write_all(&v.mask)?;
            let parts = if let Some((names, mask)) = v.pair {
                pairs.write_all(&mask)?;
                let record = json!([split, names]);
                split += 1;
                record
            } else {
                json!(null)
            };
            serde_json::to_writer(&mut file, &json!([name, v.strokes, parts]))?;
            writeln!(file)?;
            count += 1;
        }
    }
    for mut f in [file, pixels, pairs, skip] {
        f.flush()?
    }
    let summary =
        json!({"version":1,"side":req.side,"asked":names.len(),"count":count,"pairs":split});
    writeln!(File::create_new(req.out.join("summary.json"))?, "{summary}")?;
    eprintln!("{summary}");
    Ok(())
}
