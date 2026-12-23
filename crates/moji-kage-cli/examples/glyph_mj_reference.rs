//! Render MJ identifiers, Unicode scalars or IVS identifiers from GlyphWiki in one pass.
//! Each input produces one fixed-size tile, including invalid definitions.
//! The status records on stdout must be checked before using the pixels.
#[allow(dead_code)]
#[path = "../src/kage_overlay.rs"]
mod kage_overlay;
#[allow(dead_code)]
#[path = "../src/parts_profile.rs"]
mod parts_profile;
#[allow(dead_code)]
#[path = "../src/weight.rs"]
mod weight;

use clap::Parser;
use moji_kage_engine::RenderOptions;
use moji_kage_eval::raster::rasterize_kage_path;
use moji_kage_format::{GlyphStore, ProfiledGlyphStore, expand_glyph, load_dump_with_history};
use rayon::prelude::*;
use serde_json::{Value, json};
use std::{
    fs::{self, File},
    io::{self, BufWriter, Write},
    path::PathBuf,
};

#[derive(Parser)]
struct Args {
    #[arg(long)]
    dump: PathBuf,
    #[arg(long)]
    overlay: Option<PathBuf>,
    /// Use the static v0.9.0 Mincho Regular finish settings.
    #[arg(long)]
    book: bool,
    #[arg(long,default_value_t=256,value_parser=clap::value_parser!(u32).range(24..=2048))]
    size: u32,
    #[arg(long)]
    out: PathBuf,
    #[arg(long, default_value = "presets/mincho-v10-bunsen.json")]
    params: PathBuf,
    #[arg(long, default_value = "data/part-substitution-profiles.json")]
    parts: PathBuf,
}

fn is_mj(key: &str) -> bool {
    key.strip_prefix("jmj-")
        .is_some_and(|n| n.len() == 6 && n.bytes().all(|b| b.is_ascii_digit()))
}

fn scalar(name: &str) -> Option<char> {
    let digits = name.strip_prefix('u')?;
    let c = char::from_u32(u32::from_str_radix(digits, 16).ok()?)?;
    (format!("u{:04x}", c as u32) == name).then_some(c)
}

fn is_root(name: &str) -> bool {
    if is_mj(name) || scalar(name).is_some() {
        return true;
    }
    // A registered IVS request must resolve the exact GlyphWiki key. Never
    // drop the selector or fall back to the base character.
    name.split_once('-').is_some_and(|(base, vs)| {
        scalar(base).is_some() && matches!(scalar(vs), Some('\u{e0100}'..='\u{e01ef}'))
    })
}

fn config(book: bool) -> Result<weight::Config, String> {
    let finish = if book {
        weight::FinishOptions {
            mode: weight::FinishMode::Book,
            feet: true,
            crossbar: true,
        }
    } else {
        weight::FinishOptions::default()
    };
    weight::Config::new_with_finish(weight::Weight::Regular, false, finish)
}

fn render(
    ink: &weight::Config,
    store: &impl GlyphStore,
    name: &str,
    opts: &RenderOptions,
    size: u32,
) -> Result<Vec<u8>, String> {
    if !is_root(name) || store.get_exact(name).is_none() {
        return Err(format!("missing MJ root {name}"));
    }
    let exp = expand_glyph(store, name, opts.max_depth);
    if exp.truncated_depth
        || exp.strokes.is_empty()
        || !exp.missing_refs.is_empty()
        || !exp.cycle_refs.is_empty()
    {
        return Err(format!(
            "incomplete expansion: {:?} {:?}",
            exp.missing_refs, exp.cycle_refs
        ));
    }
    let (path, _) = ink
        .outline_with_telemetry(&exp.strokes, opts)
        .map_err(|e| e.to_string())?;
    let tile = rasterize_kage_path(&path, size);
    if !tile.iter().any(|&v| v >= 128) {
        return Err("empty raster".into());
    }
    Ok(tile)
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args = Args::parse();
    let input: Vec<String> = serde_json::from_reader(io::stdin().lock())?;
    if input.is_empty() || !input.iter().all(|name| is_root(name)) {
        return Err("expected jmj-NNNNNN, canonical scalar or IVS keys".into());
    }
    let params: Value = serde_json::from_slice(&fs::read(&args.params)?)?;
    let opts = RenderOptions {
        params: serde_json::from_value(params["params"].clone())?,
        max_depth: 12,
        remove_overlaps: false,
    };
    let ink = config(args.book)?;
    let mut store = load_dump_with_history(&args.dump)?;
    if let Some(path) = &args.overlay {
        let status = kage_overlay::load_kage_overlay(&mut store, path)?;
        eprintln!(
            "applied {}, skipped {}",
            status.applied, status.skipped_upstream_changed
        );
    }
    let prepared = parts_profile::prepare_active_profile(
        &mut store,
        &args.dump,
        Some(&args.parts),
        Some("bunsen-aesthetic"),
        false,
    )?
    .ok_or("missing part profile")?;
    let current = ProfiledGlyphStore::new(&store, Some(&prepared.profile));
    let mut stream = BufWriter::new(File::create_new(args.out)?);
    let blank = vec![0u8; (args.size * args.size) as usize];
    let mut errors = Vec::new();
    for chunk in input.chunks(32) {
        let batch: Vec<_> = chunk
            .par_iter()
            .map(|name| render(&ink, &current, name, &opts, args.size))
            .collect();
        for (name, result) in chunk.iter().zip(batch) {
            match result {
                Ok(tile) => stream.write_all(&tile)?,
                Err(message) => {
                    errors.push(json!({"name":name,"error":message}));
                    stream.write_all(&blank)?;
                }
            }
        }
    }
    stream.flush()?;
    println!(
        "{}",
        json!({"count":input.len(),"size":args.size,"book":args.book,"errors":errors})
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_format::MemoryGlyphStore;

    #[test]
    fn ivs_lookup_requires_the_selector() {
        assert!(is_root("u8517-ue0100"));
        assert!(is_root("u2b9e4-ue01ef"));
        let mut store = MemoryGlyphStore::new();
        store.insert("u8517", "1:0:0:30:50:170:50");
        let cfg = config(true).unwrap();
        let opts = RenderOptions {
            params: Default::default(),
            max_depth: 12,
            remove_overlaps: false,
        };
        assert!(render(&cfg, &store, "u8517-ue0102", &opts, 64).is_err());
        store.insert("u8517-ue0102", "99:0:0:0:0:200:200:u8517");
        assert!(render(&cfg, &store, "u8517-ue0102", &opts, 64).is_ok());
    }

    #[test]
    fn canonical_immutable_ids() {
        assert!(is_mj("jmj-059401"));
        assert!(is_root("u233db"));
        for name in [
            "uD800",
            "ud800",
            "u11ffff",
            "u233DB",
            "u0233db",
            "u1234-j",
            "u8517-ue00ff",
            "u8517-ue01f0",
            "u8517-ufe00",
            "u8517-uE0102",
            "u8517-ue0102@3",
            "u8517-ue0102-ue0103",
        ] {
            assert!(!is_root(name));
        }
        for label in [
            "jmj-59401",
            "jmj-12345a",
            "u2b9e4-ue0103",
            "jmj-000123@4",
            "jmj-1234567",
        ] {
            assert!(!is_mj(label));
        }
    }
    #[test]
    fn rejects_incomplete_tiles() {
        let mut store = MemoryGlyphStore::new();
        let options = RenderOptions {
            params: Default::default(),
            max_depth: 12,
            remove_overlaps: false,
        };
        assert!(render(&config(false).unwrap(), &store, "jmj-059400", &options, 128).is_err());
        store.insert(
            "jmj-059400",
            "1:0:2:130:20:130:180$99:0:0:0:0:200:200:missing",
        );
        assert!(render(&config(false).unwrap(), &store, "jmj-059400", &options, 128).is_err());
        store.insert("missing", "1:0:0:30:50:170:50");
        assert_eq!(
            render(&config(false).unwrap(), &store, "jmj-059400", &options, 128)
                .unwrap()
                .len(),
            128 * 128
        );
    }
}
