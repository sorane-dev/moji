//! Render a matched series of left sweeps in the actual engine, including
//! all rejections. The list of characters fixes the cohort in advance.
use moji_kage_engine::{
    MinchoParams,
    finish::{
        self, Mode, Pen,
        cues::Neighbors,
        cut::{Cut, role},
    },
    optical::{self, Pressure, Treatment},
    to_svg_path,
};
use moji_kage_format::{expand_glyph, load_dump_file};
use rayon::prelude::*;
use serde::Deserialize;
use serde_json::json;
use std::{
    env,
    fs::{File, read, read_to_string},
    io::{BufWriter, Write},
    path::PathBuf,
};

#[derive(Deserialize)]
struct Preset {
    params: MinchoParams,
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = env::args_os().skip(1).map(PathBuf::from).collect();
    let [dump, model, chars, out] = args.as_slice() else {
        return Err("usage: release_proof DUMP RELEASE.json CHARS.txt OUTPUT.jsonl".into());
    };
    let base = Pen::parse(finish::BOOK)?;
    let current = Pen::parse(finish::BOOK)?.with_release(&read(model)?)?;
    let weight = optical::Pen::parse(optical::WEIGHTS)?;
    let p: MinchoParams =
        serde_json::from_slice::<Preset>(include_bytes!("../../../presets/mincho-v6.json"))?.params;
    let set = read_to_string(chars)?
        .chars()
        .filter(|c| !c.is_whitespace())
        .collect::<Vec<_>>();
    let library = load_dump_file(dump)?;
    let mut file = BufWriter::new(File::create_new(out)?);
    let draw = |c: char| -> Result<String, String> {
        let src = expand_glyph(&library, &format!("u{:x}", c as u32), 12);
        if src.truncated_depth
            || !src.missing_refs.is_empty()
            || !src.cycle_refs.is_empty()
            || src.strokes.is_empty()
        {
            return Ok(json!({"c":c,"missing":true}).to_string());
        }
        let a = optical::analyze(&src.strokes, &p);
        let around = Neighbors::new(&a);
        let mut series = Vec::new();
        for w in [
            Pressure::Regular,
            Pressure::Light(&weight),
            Pressure::Medium(&weight),
        ] {
            let num = w.coordinate();
            let layers = w.layers(&a, &p, Treatment::Balanced);
            let mut cuts = Vec::new();
            for (i, s) in a.iter().enumerate() {
                if role(s.stroke) != Some(1) {
                    continue;
                }
                let Some(cut) = Cut::new(1, &layers[i]) else {
                    continue;
                };
                let features = around.cues(s, i, &cut, f64::from(num));
                cuts.push((i, features));
            }
            if cuts.is_empty() {
                continue;
            }
            let mut proofs = Vec::new();
            for (pen, mode) in [
                (&base, Mode::Fixed),
                (&base, Mode::Context),
                (&current, Mode::Context),
            ] {
                let mut result = layers.clone();
                let marks = pen.apply_for_print(&a, &mut result, num, mode)?;
                let swaps: Vec<_> = result
                    .iter()
                    .zip(&layers)
                    .enumerate()
                    .filter(|(_, (b, a))| a != b)
                    .map(|(i, (b, _))| (i, to_svg_path(b)))
                    .collect();
                proofs.push(json!({"marks":marks,"updates":swaps}));
            }
            let original = layers.iter().map(to_svg_path).collect::<Vec<_>>();
            series.push(json!({
                "weight": num,
                "source": original,
                "cuts": cuts,
                "proofs": proofs
            }));
        }
        Ok(json!({"c":c,"series":series}).to_string())
    };
    for chunk in set.chunks(128) {
        let lines = chunk
            .par_iter()
            .copied()
            .map(draw)
            .collect::<Result<Vec<_>, _>>()?;
        for line in lines {
            writeln!(file, "{line}")?;
        }
    }
    file.flush()?;
    Ok(())
}
