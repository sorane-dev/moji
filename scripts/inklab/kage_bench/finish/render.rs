//! Render real stroke paths and collect decisions for the blind comparison.
#[allow(dead_code)]
#[path = "optical.rs"]
mod optical;
#[allow(dead_code)]
#[path = "preserve.rs"]
mod preserve;
use moji_kage_engine::{
    MinchoParams,
    finish::{
        Mode, Pen,
        cues::Neighbors,
        cut::{Cut, role},
    },
    to_svg_path,
};
use moji_kage_format::{expand_glyph, load_dump_file};
use rayon::prelude::*;
use serde_json::{Value, json};
use std::{
    env,
    fs::{File, read},
    io::{BufWriter, Write},
    path::PathBuf,
};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<PathBuf> = env::args_os().skip(1).map(Into::into).collect();
    let [dir, dump] = args.as_slice() else {
        return Err("render DIR DUMP".into());
    };
    let lab = dir.parent().unwrap();
    let store = load_dump_file(dump)?;
    let base = optical::Pen::parse(&read(lab.join("response/model.json"))?)?;
    let p: MinchoParams = serde_json::from_slice(&read(lab.join("regular.json"))?)?;
    let book = Pen::parse(&read(dir.join("book.json"))?)?;
    let wide = Pen::parse(&read(dir.join("wide.json"))?)?;
    let full = env::var("INKLAB_ENDS").ok();
    let file = dir.join("specimen.jsonl");
    let mut log = BufWriter::new(File::create(file)?);
    let text: Vec<char> = if let Some(txt) = &full {
        if txt == "all" {
            let v: Value = serde_json::from_slice(&read(lab.join("response/letters.json"))?)?;
            v["text"].as_str().unwrap().chars().collect()
        } else {
            txt.chars().collect()
        }
    } else {
        "一二三八十大小木人森氷水永原字力刀丁寸事河本来東国漢文京海雲月日春右青風丕光機林秋道近武令和賢愛露印刷歌朝書寡清養爪".chars().collect()
    };
    for (j, chunk) in text.chunks(140).enumerate() {
        let output: Vec<_> = chunk
            .par_iter()
            .filter_map(|c| {
                let e = expand_glyph(&store, &format!("u{:x}", *c as u32), 12);
                if !e.missing_refs.is_empty() || e.truncated_depth || e.strokes.is_empty() {
                    return None;
                }
                let a = optical::analyze(&e.strokes, &p);
                let context = Neighbors::new(&a);
                let prediction = base.predict(&a, optical::Response::Stroke);
                let mut lines = vec![];
                for w in [0i32, -1, 1] {
                    let layers: Vec<_> = if w == 0 {
                        a.iter().map(|x| optical::draw(x, &p, [0.; 5])).collect()
                    } else {
                        preserve::balanced(&a, &p, &prediction, usize::from(w == 1)).0
                    };
                    let mut trials = vec![];
                    for pen in [&book, &wide] {
                        if pen.style() == "wide" && w != 0 {
                            continue;
                        }
                        for mode in [Mode::Fixed, Mode::Context] {
                            let mut changed = layers.clone();
                            let marks = pen
                                .apply_for_print(&a, &mut changed, w as i8, mode)
                                .unwrap();
                            trials.push((changed, marks));
                        }
                    }
                    let mut cuts = vec![];
                    for (i, item) in a.iter().enumerate() {
                        let Some(k) = role(item.stroke) else { continue };
                        let Some(cut) = Cut::new(k, &layers[i]) else {
                            continue;
                        };
                        let feat = context.cues(item, i, &cut, w as f64);
                        let mut designs = vec![];
                        for pen in [&book, &wide] {
                            if pen.style() == "wide" && w != 0 {
                                continue;
                            }
                            for mode in [Mode::Fixed, Mode::Context] {
                                let cap = pen.path(&cut, &feat, mode);
                                let result = cap.as_ref().and_then(|q| cut.finish(q));
                                let (adapted, marks) = &trials[designs.len()];
                                let info = marks.iter().find(|m| m.index == i).unwrap();
                                let mark = info.decision;
                                if matches!(mark, moji_kage_engine::finish::Decision::Changed) {
                                    if info.retries == 0 {
                                        assert_eq!(result.as_ref().unwrap(), &adapted[i]);
                                    }
                                } else {
                                    assert_eq!(adapted[i], layers[i]);
                                }
                                designs.push(json!([
                                    info.retries,
                                    if matches!(mark, moji_kage_engine::finish::Decision::Changed) {
                                        Some(to_svg_path(&adapted[i]))
                                    } else {
                                        None
                                    },
                                    mark,
                                    result.as_ref().map(to_svg_path)
                                ]));
                            }
                        }
                        cuts.push(json!([i, k, feat, designs]));
                    }
                    lines.push(json!([
                        w,
                        layers.iter().map(to_svg_path).collect::<Vec<_>>(),
                        cuts
                    ]));
                }
                Some(json!([c, lines]))
            })
            .collect();
        for row in output {
            serde_json::to_writer(&mut log, &row)?;
            log.write_all(b"\n")?;
        }
        if j % 5 == 0 {
            println!("{}", j * 140 + chunk.len())
        }
    }
    log.flush()?;
    Ok(())
}
