//! Extract just the public skeletons and their exact dependencies.
//! Keep the AI catalogue's frozen dependency graph separate.
#[allow(dead_code)]
#[path = "ai_catalog.rs"]
mod ai_catalog;
use moji_kage_format::{
    GlyphStore, MemoryGlyphStore, Stroke, expand_glyph, load_dump_file, parse_kage,
};
use serde_json::{Value, json};
use std::{
    collections::BTreeMap,
    env,
    fs::{File, read},
    io::BufWriter,
    path::PathBuf,
};

fn keep(
    id: &str,
    src: &MemoryGlyphStore,
    items: &mut BTreeMap<String, Value>,
) -> Result<(), String> {
    let (key, data) = src.get_resolved(id).ok_or_else(|| id.to_string())?;
    if items.contains_key(key) {
        return Ok(());
    }
    let mut refs = vec![];
    for row in parse_kage(data) {
        if let Stroke::ComponentRef { name, .. } = row {
            let official = src.get_resolved(&name).ok_or_else(|| name.clone())?.0;
            refs.push(official.to_owned());
        }
    }
    items.insert(key.to_owned(), json!([data, refs]));
    for sub in refs {
        keep(&sub, src, items)?
    }
    Ok(())
}
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<PathBuf> = env::args_os().skip(1).map(Into::into).collect();
    let [dir, dump] = args.as_slice() else {
        return Err("bank DIR DUMP".into());
    };
    let v: Value =
        serde_json::from_slice(&read(dir.parent().unwrap().join("response/letters.json"))?)?;
    let mut store = load_dump_file(dump)?;
    let mut standard = BTreeMap::new();
    let mut title = BTreeMap::new();
    for c in v["text"].as_str().unwrap().chars() {
        let name = format!("u{:x}", c as u32);
        let e = expand_glyph(&store, &name, 12);
        if !e.missing_refs.is_empty() || e.truncated_depth || e.strokes.is_empty() {
            continue;
        }
        keep(&name, &store, &mut standard)?;
        title.insert(c.to_string(), name);
    }
    let mut gj = BTreeMap::new();
    let mut roots = BTreeMap::new();
    let file = env::var_os("INKLAB_GJ")
        .map(PathBuf::from)
        .unwrap_or_else(|| {
            PathBuf::from("work/inklab-kage/crates/moji-kage-editor/public/gj-catalog.json")
        });
    let overlay = ai_catalog::overlay_ai_catalog(&mut store, &file)?;
    for name in overlay.ai_match_kinds.keys() {
        let id = name.replace("jgj-", "GJ");
        keep(name, &overlay.frozen, &mut gj)?;
        roots.insert(id, name);
    }
    println!(
        "public {} / {} and {} / {}",
        title.len(),
        standard.len(),
        roots.len(),
        gj.len()
    );
    assert_eq!((title.len(), roots.len()), (10049, 2706));
    serde_json::to_writer(
        BufWriter::new(File::create(dir.join("bank.json"))?),
        &json!({"kanji":title,"forms":standard,"catalog":roots,"frozen":gj,"version":overlay.phase}),
    )?;
    Ok(())
}
