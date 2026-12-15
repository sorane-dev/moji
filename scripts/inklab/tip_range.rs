//! A finite search in official parameter ranges on fixed stroke data.
use moji_kage_engine::{
    GothicParams, GothicRenderOptions, MinchoParams, ParamSpec, RenderOptions,
    render_gothic_strokes_per_stroke, render_strokes_per_stroke, to_svg_path,
};
use moji_kage_format::{expand_glyph, load_dump_file};
use serde_json::Value;
use std::io::Write;
use std::{env, fs, path::Path};
fn varied<P: Copy + 'static>(
    base: P,
    specs: &[ParamSpec<P>],
    names: &[&str],
    probes: &[Vec<f64>],
) -> Vec<P> {
    let mut rows = vec![base];
    for row in probes {
        let mut p = base;
        for (name, &v) in names.iter().zip(row) {
            let spec = specs.iter().find(|s| s.name == *name).unwrap();
            let weight = matches!(
                *name,
                "vert_half_w"
                    | "horiz_half_w"
                    | "curve_half_w"
                    | "diag_contrast"
                    | "cubic_width_ratio"
            );
            if v >= 0.0 && !(weight && row.last().unwrap() < &0.0) {
                (spec.set)(&mut p, spec.min + v * (spec.max - spec.min));
            }
        }
        rows.push(p);
    }
    rows
}
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = env::args().collect();
    let store = load_dump_file(Path::new(&args[1]))?;
    let read = |i: usize| -> Result<Value, Box<dyn std::error::Error>> {
        Ok(serde_json::from_slice(&fs::read(&args[i])?)?)
    };
    let mp: MinchoParams = serde_json::from_value(read(2)?["params"].clone())?;
    let gp: GothicParams = serde_json::from_value(read(3)?["params"].clone())?;
    let config = read(4)?;
    let probes: Vec<Vec<f64>> = serde_json::from_value(config["samples"].clone())?;
    let batch: Vec<(char, Vec<usize>)> = serde_json::from_value(config["strokes"].clone())?;
    let m = varied(
        mp,
        MinchoParams::tunable_specs(),
        &serde_json::from_value::<Vec<String>>(config["mincho"].clone())?
            .iter()
            .map(String::as_str)
            .collect::<Vec<_>>(),
        &probes,
    );
    let g = varied(
        gp,
        GothicParams::tunable_specs(),
        &serde_json::from_value::<Vec<String>>(config["gothic"].clone())?
            .iter()
            .map(String::as_str)
            .collect::<Vec<_>>(),
        &probes,
    );
    let mut out = std::io::BufWriter::new(std::io::stdout().lock());
    for (c, indices) in batch {
        let key = format!("u{:x}", c as u32);
        let e = expand_glyph(&store, &key, 12);
        let mut data = Vec::new();
        for (&params, &sans) in m.iter().zip(&g) {
            let r = render_strokes_per_stroke(
                &e.strokes,
                &RenderOptions {
                    params,
                    ..Default::default()
                },
            )?;
            let b = render_gothic_strokes_per_stroke(
                &e.strokes,
                &GothicRenderOptions {
                    params: sans,
                    ..Default::default()
                },
            )?;
            let v: Vec<_> = indices
                .iter()
                .map(|&j| [to_svg_path(&r[j]), to_svg_path(&b[j])])
                .collect();
            data.push(v);
        }
        serde_json::to_writer(&mut out, &(c, indices, data))?;
        out.write_all(b"\n")?;
    }
    Ok(())
}
