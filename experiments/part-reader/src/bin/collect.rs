//! Export the resolved dependency closure of the selected components.
use moji_kage_format::{GlyphStore, Stroke, load_dump_with_history, parse_kage};
use std::{
    collections::BTreeMap,
    env,
    fs::{self, File},
    io::{BufWriter, Write},
    path::PathBuf,
};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args = env::args_os()
        .skip(1)
        .map(PathBuf::from)
        .collect::<Vec<_>>();
    let [dump, list, out] = args.as_slice() else {
        return Err("expected dump names.txt dependencies.json".into());
    };
    let store = load_dump_with_history(dump)?;
    let mut todo = fs::read_to_string(list)?
        .lines()
        .map(str::to_owned)
        .collect::<Vec<_>>();
    if todo.is_empty() {
        return Err("empty library".into());
    }
    let mut defs = BTreeMap::new();
    let mut fallbacks = 0;
    while let Some(key) = todo.pop() {
        let (resolved, text) = store
            .get_resolved(&key)
            .ok_or_else(|| format!("missing {key}"))?;
        if resolved != key {
            fallbacks += 1
        }
        if defs.insert(resolved.to_owned(), text).is_some() {
            continue;
        }
        for entry in parse_kage(text) {
            if let Stroke::ComponentRef { name, .. } = entry {
                todo.push(name)
            }
        }
    }
    let mut f = BufWriter::new(File::create_new(out)?);
    serde_json::to_writer(&mut f, &defs)?;
    f.flush()?;
    println!(
        "{} exact definitions, {fallbacks} latest resolutions",
        defs.len()
    );
    Ok(())
}
