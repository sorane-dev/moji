//! A version-pinned comparison, independent of the training data.
//! Retain grouping rather than inferring which shape belongs to which stroke.
use moji_kage_engine::{
    DensityConfig, GothicParams, GothicRenderOptions, MinchoParams, RenderOptions,
    analyze_strokes_with_density, render_gothic_strokes_per_stroke, render_strokes_per_stroke,
    stroke_centerline, to_svg_path,
};
use moji_kage_format::{expand_glyph, load_dump_file};
use serde_json::{Value, json};
use std::io::Write;
use std::{env, fs, path::Path};
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = env::args().collect();
    let store = load_dump_file(Path::new(&args[1]))?;
    let read = |i: usize| -> Result<Value, Box<dyn std::error::Error>> {
        Ok(serde_json::from_slice(&fs::read(&args[i])?)?)
    };
    let mp: MinchoParams = serde_json::from_value(read(2)?["params"].clone())?;
    let gp: GothicParams = serde_json::from_value(read(3)?["params"].clone())?;
    let mincho = RenderOptions {
        params: mp,
        ..Default::default()
    };
    let gothic = GothicRenderOptions {
        params: gp,
        ..Default::default()
    };
    let mut out = std::io::BufWriter::new(std::io::stdout().lock());
    for c in fs::read_to_string(&args[4])?.trim().chars() {
        let key = format!("u{:x}", c as u32);
        let e = expand_glyph(&store, &key, 12);
        if !e.missing_refs.is_empty() || e.truncated_depth || e.strokes.is_empty() {
            continue;
        }
        let pieces = render_strokes_per_stroke(&e.strokes, &mincho)?;
        let sans = render_gothic_strokes_per_stroke(&e.strokes, &gothic)?;
        let a = analyze_strokes_with_density(&e.strokes, &DensityConfig::from_mincho(&mp));
        let strokes: Vec<_> = e
            .strokes
            .iter()
            .enumerate()
            .map(|(i, s)| {
                json!([
                    format!("{:?}", s.kind()),
                    s.head().raw,
                    s.tail().raw,
                    to_svg_path(&stroke_centerline(s)),
                    to_svg_path(&pieces[i]),
                    to_svg_path(&sans[i]),
                    a[i].uroko_scale
                ])
            })
            .collect();
        serde_json::to_writer(&mut out, &json!([c, strokes]))?;
        out.write_all(b"\n")?;
    }
    Ok(())
}
