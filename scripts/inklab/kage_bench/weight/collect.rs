//! Central differences of the actual KAGE renderer. Perturb one channel
//! of one stroke at a time. The composite uses the original winding rule.
#[path = "optical.rs"]
mod optical;
use kurbo::BezPath;
use moji_kage_engine::{MinchoParams, RenderOptions, render_strokes};
use moji_kage_eval::rasterize_kage_path;
use moji_kage_format::{ExpandedStroke, expand_glyph, load_dump_file};
use optical::*;
use rayon::prelude::*;
use serde_json::{Value, json};
use std::{
    env,
    fs::{File, read},
    io::{BufWriter, Write},
    path::PathBuf,
};

const RES: usize = 192;
const GRID: usize = 12;
const STEP: f64 = 0.15;
fn cell(path: &BezPath) -> [f32; GRID * GRID] {
    let ink = rasterize_kage_path(path, RES as u32);
    let mut cells = [0_u32; GRID * GRID];
    let span = RES / GRID;
    for (y, row) in ink.chunks_exact(RES).enumerate() {
        for (x, run) in row.chunks_exact(span).enumerate() {
            cells[(y / span) * GRID + x] += run.iter().map(|v| *v as u32).sum::<u32>();
        }
    }
    cells.map(|x| x as f32 / ((span * span * 255) as f32))
}
fn body(strokes: &[ExpandedStroke], params: &MinchoParams) -> Vec<f32> {
    let analyzed = analyze(strokes, params);
    let x = features(&analyzed);
    let mut out = Vec::new();
    assert!(x.iter().all(|r| r.len() == 54));
    for f in &x {
        out.extend(f)
    }
    let mut sizes = vec![];
    let mut base = BezPath::new();
    for a in &analyzed {
        let path = draw(a, params, [0.; CHANNELS]);
        let start = base.elements().len();
        base.extend(path);
        sizes.push(start..base.elements().len());
    }
    let original = render_strokes(
        strokes,
        &RenderOptions {
            params: *params,
            ..Default::default()
        },
    )
    .unwrap();
    assert_eq!(original.elements(), base.elements());
    out.extend(cell(&base));
    let mut temp = BezPath::new();
    for (a, range) in analyzed.iter().zip(sizes) {
        for i in 0..CHANNELS {
            let mut delta = [0.; CHANNELS];
            delta[i] = STEP;
            let left = draw(a, params, delta);
            delta[i] = -STEP;
            let right = draw(a, params, delta);
            if left.elements() == right.elements() {
                out.extend([0.; GRID * GRID]);
                continue;
            }
            let mut view = |change: BezPath| {
                temp.truncate(0);
                temp.extend(base.elements()[..range.start].iter().copied());
                temp.extend(change);
                temp.extend(base.elements()[range.end..].iter().copied());
                cell(&temp)
            };
            let p = view(left);
            let m = view(right);
            out.extend(p.iter().zip(m).map(|(u, v)| (u - v) / ((2. * STEP) as f32)));
        }
    }
    assert!(out.iter().all(|v| v.is_finite()));
    out
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let argv: Vec<PathBuf> = env::args_os().skip(1).map(Into::into).collect();
    let [dir, dump]: &[_; 2] = argv.as_slice().try_into().map_err(|_| "collect DIR DUMP")?;
    let parent = dir.parent().unwrap();
    let info: Value = serde_json::from_slice(&read(dir.join("letters.json"))?)?;
    let params: MinchoParams = serde_json::from_slice(&read(parent.join("regular.json"))?)?;
    let store = load_dump_file(dump)?;
    let mut output = BufWriter::new(File::create(dir.join("influence.f32"))?);
    let text: Vec<_> = info["text"].as_str().unwrap().chars().collect();
    let mut count = vec![];
    for run in text.chunks(128) {
        let work: Vec<_> = run
            .par_iter()
            .map(|c| {
                let label = format!("u{:x}", *c as u32);
                let e = expand_glyph(&store, &label, 12);
                if !e.missing_refs.is_empty() || e.truncated_depth || e.strokes.is_empty() {
                    return (0, vec![]);
                }
                (e.strokes.len(), body(&e.strokes, &params))
            })
            .collect();
        for (n, buf) in work {
            count.push(n);
            let bytes = buf.iter().flat_map(|v| v.to_le_bytes()).collect::<Vec<_>>();
            output.write_all(&bytes)?;
        }
        println!("{} of {}", count.len(), text.len());
    }
    output.flush()?;
    std::fs::write(
        dir.join("influence.json"),
        json!({"counts":count,"em":RES,"grid":GRID,
        "step":STEP,"features":54,"channels":CHANNELS})
        .to_string(),
    )?;
    Ok(())
}
