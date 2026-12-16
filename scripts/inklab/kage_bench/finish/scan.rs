//! Capture only the native visible strokes and the features at each seam.
//! Font counterparts are read later, never from this process.
#[path = "optical.rs"]
mod optical;
#[path = "preserve.rs"]
mod preserve;
use moji_kage_engine::{
    MinchoParams,
    finish::{
        cues::Neighbors,
        cut::{Cut, role},
    },
    to_svg_path,
};
use moji_kage_format::{expand_glyph, load_dump_file};
use optical::*;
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
        return Err("scan DIR DUMP".into());
    };
    let lab = dir.parent().unwrap();
    let v: Value = serde_json::from_slice(&read(lab.join("response/letters.json"))?)?;
    let net = Pen::parse(&read(lab.join("response/model.json"))?)?;
    let p: MinchoParams = serde_json::from_slice(&read(lab.join("regular.json"))?)?;
    let store = load_dump_file(dump)?;
    let text: Vec<_> = v["text"].as_str().unwrap().chars().collect();
    let mut log = BufWriter::new(File::create(dir.join("source.jsonl"))?);
    let mut marks = std::collections::BTreeMap::new();
    for (j, chunk) in text.chunks(120).enumerate() {
        let output: Vec<_> = chunk
            .par_iter()
            .filter_map(|c| {
                let e = expand_glyph(&store, &format!("u{:x}", *c as u32), 12);
                if !e.missing_refs.is_empty() || e.truncated_depth || e.strokes.is_empty() {
                    return None;
                }
                let items = analyze(&e.strokes, &p);
                let context = Neighbors::new(&items);
                let ctrl = net.predict(&items, Response::Stroke);
                let mut hints = vec![];
                for (i, t) in items.iter().enumerate() {
                    let Some(k) = role(t.stroke) else { continue };
                    let v = t.stroke.end_point();
                    let len: f64 = t
                        .stroke
                        .all_points()
                        .windows(2)
                        .map(|p| (p[0].x - p[1].x).hypot(p[0].y - p[1].y))
                        .sum();
                    hints.push(json!([i, k, v.x * 5., v.y * 5., len * 5.]));
                }
                let mut rows = vec![];
                for w in [0i32, -1, 1] {
                    let parts: Vec<_> = if w == 0 {
                        items.iter().map(|a| draw(a, &p, [0.; CHANNELS])).collect()
                    } else {
                        preserve::balanced(&items, &p, &ctrl, usize::from(w == 1)).0
                    };
                    let mut cuts = vec![];
                    for (index, a) in items.iter().enumerate() {
                        let Some(k) = role(a.stroke) else { continue };
                        let Some(site) = Cut::new(k, &parts[index]) else {
                            continue;
                        };
                        let features = context.cues(a, index, &site, w as f64);
                        cuts.push(json!([index, k, features, to_svg_path(&parts[index])]));
                    }
                    rows.push(json!([w, cuts]));
                }
                Some((*c, json!([*c, rows]), json!([items.len(), hints])))
            })
            .collect();
        for (key, row, hints) in output {
            marks.insert(key, hints);
            serde_json::to_writer(&mut log, &row)?;
            log.write_all(b"\n")?;
        }
        if j % 10 == 0 {
            println!("{}", marks.len())
        }
    }
    log.flush()?;
    serde_json::to_writer(
        BufWriter::new(File::create(dir.join("raw_keys.json"))?),
        &marks,
    )?;
    println!("done {}", marks.len());
    Ok(())
}
