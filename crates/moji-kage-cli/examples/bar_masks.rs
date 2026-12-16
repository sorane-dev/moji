//! Read back real glyph ids after external cmap+UVS verification, or
//! rasterize an in-memory trial on exactly the quality-audit grid.
//! Accept a single local font as the first argument. Reference samples
//! stay local. The output is only an intermediate for the matching test.
use kurbo::BezPath;
use moji_kage_eval::{RefFont, metrics::enclosed_counter_boxes, rasterize_kage_path};
use serde::Deserialize;
use serde_json::json;
use std::{
    env,
    io::{self, BufRead, Write},
    path::PathBuf,
};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    key: String,
    gid: Option<u32>,
    path: Option<String>,
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = env::args_os().skip(1).map(PathBuf::from).collect();
    let [font] = args.as_slice() else {
        return Err("usage: bar_masks FONT < INPUT.jsonl > OUT.jsonl".into());
    };
    let src = RefFont::load(font, "proof")?;
    let mut writer = io::BufWriter::new(io::stdout().lock());
    for line in io::stdin().lock().lines() {
        let t: Request = serde_json::from_str(&line?)?;
        let shape = match (t.gid, t.path) {
            (Some(g), None) if g > 0 => src.extract_kage_outline(skrifa::GlyphId::new(g))?,
            (None, Some(d)) => BezPath::from_svg(&d)?,
            _ => return Err("need a positive glyph id or a trial path".into()),
        };
        if !shape.is_finite() || shape.is_empty() {
            return Err("empty or invalid path".into());
        }
        let mut row = json!({"key":t.key});
        for side in [24, 128] {
            let mask = rasterize_kage_path(&shape, side);
            row[side.to_string()] =
                json!({"boxes":enclosed_counter_boxes(&mask,side as usize),"alpha":mask});
        }
        serde_json::to_writer(&mut writer, &row)?;
        writeln!(writer)?;
    }
    writer.flush()?;
    Ok(())
}
