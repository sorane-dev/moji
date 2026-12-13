//! Emit fixed measurement windows for the frozen definitions, before fitting.
use moji_kage_format::{ExpandedStroke, MemoryGlyphStore, TailShape, expand_glyph};
use serde::Deserialize;
use serde_json::json;
use std::{collections::BTreeMap, fs, path::PathBuf};
#[derive(Deserialize)]
struct Row {
    kage: String,
    raw: String,
    deps: BTreeMap<String, String>,
}
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let root = PathBuf::from(std::env::args_os().nth(1).ok_or("expected run directory")?);
    let dir = root.join("anchors");
    fs::create_dir_all(&dir)?;
    for i in 0..275 {
        let file = format!("{i:03}.json");
        let rows: Vec<Row> = serde_json::from_slice(&fs::read(root.join("chunks").join(&file))?)?;
        let mut items = Vec::new();
        for r in rows {
            let mut store = MemoryGlyphStore::new();
            for (k, v) in &r.deps {
                store.insert(k, v);
            }
            store.insert(&r.kage, &r.raw);
            let ex = expand_glyph(&store, &r.kage, 12);
            assert!(ex.missing_refs.is_empty() && !ex.truncated_depth);
            let mut marks = Vec::new();
            for stroke in ex.strokes {
                let a = stroke.start_point();
                let b = stroke.end_point();
                let dx = b.x - a.x;
                let dy = b.y - a.y;
                let straight = matches!(stroke, ExpandedStroke::Straight { .. });
                let horizontal = straight && dx > 25. && dy.abs() < 1.;
                let vertical = straight && dy > 25. && dx.abs() < 1.;
                let tag = match stroke.tail().tail_shape() {
                    TailShape::Open if horizontal => "serif",
                    TailShape::HookLeft | TailShape::HookUpRight => "hook",
                    TailShape::SweepSharp => "sweep",
                    _ => "",
                };
                if !tag.is_empty() {
                    marks.push(json!([tag, b.x, b.y]));
                }
                if horizontal || vertical {
                    marks.push(json!([
                        if horizontal { "h" } else { "v" },
                        (a.x + b.x) * 0.5,
                        (a.y + b.y) * 0.5
                    ]));
                }
            }
            items.push(json!([r.kage, marks]));
        }
        fs::write(dir.join(file), serde_json::to_vec(&items)?)?;
    }
    Ok(())
}
