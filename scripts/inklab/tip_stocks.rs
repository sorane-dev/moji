//! Render a finite list of full, per-layer **drafts**. No terminal
//! model, probe selector, learned weights or references live here.
use moji_kage_engine::{
    GothicRenderOptions, RenderOptions, render_gothic_strokes_per_stroke,
    render_strokes_per_stroke, to_svg_path,
};
use moji_kage_format::{expand_glyph, load_dump_file};
use serde_json::Value;
use std::io::Write;
use std::{env, fs, path::Path};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = env::args().collect();
    let store = load_dump_file(Path::new(&args[1]))?;
    let values: Value = serde_json::from_slice(&fs::read(&args[2])?)?;
    let mut samples = Vec::new();
    for sample in values["styles"].as_array().unwrap() {
        if sample["sans"] == true {
            samples.push(Err(GothicRenderOptions {
                params: serde_json::from_value(sample["params"].clone())?,
                ..Default::default()
            }));
        } else {
            samples.push(Ok(RenderOptions {
                params: serde_json::from_value(sample["params"].clone())?,
                ..Default::default()
            }));
        }
    }
    let mut out = std::io::BufWriter::new(std::io::stdout().lock());
    for c in values["text"].as_str().unwrap().chars() {
        let key = format!("u{:x}", c as u32);
        let e = expand_glyph(&store, &key, 12);
        if !e.missing_refs.is_empty() || e.truncated_depth || e.strokes.is_empty() {
            continue;
        }
        let mut paths = Vec::new();
        for (j, sample) in samples.iter().enumerate() {
            if let Some(local) = values["changes"][c.to_string()][j].as_array() {
                assert_eq!(local.len(), e.strokes.len());
                let mut row = vec![];
                for (i, widths) in local.iter().enumerate() {
                    let v = widths[0].as_f64().unwrap();
                    let h = widths[1].as_f64().unwrap();
                    let parts = match sample {
                        Ok(p) => {
                            let mut p = p.clone();
                            let q = &mut p.params;
                            q.vert_half_w *= v;
                            q.horiz_half_w *= h;
                            q.curve_half_w *= v;
                            q.dot_start_w *= v;
                            q.dot_end_w *= v;
                            q.right_sweep_start_w *= v;
                            q.right_sweep_max_w *= v;
                            render_strokes_per_stroke(&e.strokes, &p)?
                        }
                        Err(p) => {
                            let mut p = p.clone();
                            p.params.vert_half_w *= v;
                            p.params.horiz_half_w *= h;
                            p.params.curve_half_w *= v;
                            render_gothic_strokes_per_stroke(&e.strokes, &p)?
                        }
                    };
                    row.push(to_svg_path(&parts[i]));
                }
                paths.push(row);
                continue;
            }
            let pieces = match sample {
                Ok(p) => render_strokes_per_stroke(&e.strokes, p)?,
                Err(p) => render_gothic_strokes_per_stroke(&e.strokes, p)?,
            };
            paths.push(pieces.iter().map(|p| to_svg_path(p)).collect::<Vec<_>>());
        }
        serde_json::to_writer(&mut out, &(c, paths))?;
        out.write_all(b"\n")?;
    }
    Ok(())
}
