//! Run the catalog comparison with both style presets from the same revision.
//! Use the branch's detector and both of its own style presets on frozen inputs.
use moji_glyph_io::{ScriptHint, build_target_glyph};
use moji_kage_ai::evaluate_cross_style;
use moji_kage_eval::{RefFont, rasterize_kage_path};
use moji_kage_format::{MemoryGlyphStore, doc::parse_kage_doc};
use rayon::prelude::*;
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    collections::BTreeMap,
    io::{self, BufRead},
    path::Path,
};

#[derive(Deserialize)]
struct Case {
    id: String,
    gid: u32,
    src: usize,
    kage: String,
    deps: BTreeMap<String, String>,
}

fn evaluate(job: &Case, fonts: &[RefFont]) -> io::Result<Value> {
    let path = fonts
        .get(job.src)
        .ok_or_else(|| io::Error::other("unknown font"))?
        .extract_kage_outline(skrifa::GlyphId::new(job.gid))
        .map_err(io::Error::other)?;
    let reference = rasterize_kage_path(&path, 128);
    let ink = reference.iter().map(|&a| f32::from(a) / 255.).collect();
    let target = build_target_glyph(&job.id, ink, ScriptHint::Kanji, 0.4, 1, false);
    let root = parse_kage_doc(&job.kage).map_err(io::Error::other)?;
    let mut store = MemoryGlyphStore::new();
    store.ignore_version = false;
    for (k, v) in &job.deps {
        store.insert(k, v);
    }
    let x = evaluate_cross_style(&target, Some(&reference), &root, &store);
    if !x.is_complete || !x.gothic_valid_path {
        return Err(io::Error::other(format!("{} incomplete rendering", job.id)));
    }
    Ok(
        json!({"id":job.id, "mincho_gaps":x.mincho_decl_tgaps+x.mincho_prox_tgaps,
        "gothic_gaps":x.gothic_decl_tgaps+x.gothic_prox_tgaps,
        "mincho_zero":x.mincho_zero_ctr(), "gothic_zero":x.gothic_zero_ctr(),
        "gothic_loss":x.gothic_ctr_loss(),"mincho_loss":x.ref_counters_128.saturating_sub(x.mincho_counters_128)}),
    )
}

fn main() -> io::Result<()> {
    let fonts: Vec<_> = std::env::args()
        .skip(1)
        .map(|s| RefFont::load(Path::new(&s), "reference").map_err(io::Error::other))
        .collect::<io::Result<_>>()?;
    let jobs = io::stdin()
        .lock()
        .lines()
        .map(|s| Ok(serde_json::from_str::<Case>(&s?)?))
        .collect::<io::Result<Vec<_>>>()?;
    let rows: Vec<_> = jobs.par_iter().map(|j| evaluate(j, &fonts)).collect();
    for row in rows {
        println!("{}", row?);
    }
    Ok(())
}
