//! Export expanded GlyphWiki programs for an independent ACGJM control group.
//! No inference, editing or catalogue publication is performed here.
use clap::Parser;
use moji_kage_format::{
    MemoryGlyphStore, analyze_kage_doc,
    doc::{KageEntry, KageGlyph, KageStroke, parse_kage_doc},
    expand_glyph, load_dump_file,
};
use serde::Deserialize;
use serde_json::json;
use std::{collections::HashSet, fs, io, path::PathBuf};

#[derive(Parser)]
struct Args {
    #[arg(long)]
    dump: PathBuf,
    #[arg(long)]
    catalogue: PathBuf,
}

#[derive(Deserialize)]
struct Catalogue {
    items: Vec<Item>,
}
#[derive(Deserialize)]
struct Item {
    figure_name: String,
}

fn extract(
    excluded: &HashSet<String>,
    store: &impl moji_kage_format::GlyphStore,
) -> Vec<serde_json::Value> {
    let empty = MemoryGlyphStore::new();
    let mut cases = vec![];
    for i in 1..=9420 {
        let id = format!("gj{i:06}");
        if excluded.contains(&id) {
            continue;
        }
        let key = format!("jgj-{i:06}");
        let source = expand_glyph(store, &key, 12);
        if source.strokes.is_empty()
            || source.truncated_depth
            || !source.missing_refs.is_empty()
            || !source.cycle_refs.is_empty()
        {
            continue;
        }
        let Some(entries) = source
            .strokes
            .iter()
            .map(|s| KageStroke::try_from_expanded_stroke(s).map(KageEntry::Stroke))
            .collect::<Option<_>>()
        else {
            continue;
        };
        let program = KageGlyph { entries }.to_kage_string();
        let Ok(clean) = parse_kage_doc(&program) else {
            continue;
        };
        if clean.stroke_count() != source.strokes.len() || clean.component_count() > 0 {
            continue;
        }
        let quality = analyze_kage_doc(&clean, &empty).summary;
        cases.push(json!({
            "id":id,"source":key,"kage":program,
            "p0":quality.p0_count, "p1":quality.p1_count,
        }));
    }
    cases
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args = Args::parse();
    let catalogue: Catalogue = serde_json::from_slice(&fs::read(&args.catalogue)?)?;
    let ids: HashSet<_> = catalogue
        .items
        .iter()
        .map(|r| r.figure_name.to_lowercase())
        .collect();
    if ids.len() != catalogue.items.len() || ids.is_empty() {
        return Err("need distinct candidate identifiers".into());
    }
    let dump = load_dump_file(&args.dump)?;
    let controls = extract(&ids, &dump);
    if controls.is_empty() {
        return Err("no control programs in this dump".into());
    }
    serde_json::to_writer(io::stdout().lock(), &controls)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn excludes_current_candidates_and_unresolved_sources() {
        let mut store = MemoryGlyphStore::new();
        store.insert("jgj-000001", "1:0:0:10:20:90:20");
        store.insert("jgj-000002", "1:0:2:30:10:80:10");
        store.insert("jgj-000003", "99:0:0:0:0:200:200:missing");
        store.insert("jgj-000004", "99:0:0:0:0:200:200:jgj-000002");
        let ids = HashSet::from(["gj000002".to_string()]);
        let out = extract(&ids, &store);
        assert_eq!(out.len(), 2);
        assert_eq!(out[0]["id"], "gj000001");
        assert_eq!(out[1]["id"], "gj000004");
        assert_eq!(out[1]["kage"], "1:0:2:30:10:80:10");
    }
}
