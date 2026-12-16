//! Exact native re-rendering. The core accepts one learned optical pen,
//! expanded KAGE geometry and an existing set of MinchoParams. Neither the
//! glyph number nor the printed exemplar is an input to the model.
#[path = "optical.rs"]
mod optical;
#[path = "preserve.rs"]
mod preserve;
use kurbo::BezPath;
use moji_kage_engine::{MinchoParams, RenderOptions, render_strokes};
use moji_kage_eval::rasterize_kage_path;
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

fn coverage(path: &BezPath) -> Vec<f64> {
    let ink = rasterize_kage_path(path, 384);
    let mut area = vec![0u32; 144];
    for (y, row) in ink.chunks_exact(384).enumerate() {
        for (x, run) in row.chunks_exact(32).enumerate() {
            area[(y / 32) * 12 + x] += run.iter().map(|&a| a as u32).sum::<u32>();
        }
    }
    area.iter().map(|&a| a as f64 / (1024. * 255.)).collect()
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let argv: Vec<PathBuf> = env::args_os().skip(1).map(Into::into).collect();
    let [dir, dump]: &[_; 2] = argv.as_slice().try_into().map_err(|_| "proof DIR DUMP")?;
    let parent = dir.parent().unwrap();
    let info: Value = serde_json::from_slice(&read(dir.join("letters.json"))?)?;
    let pen = Pen::parse(&read(dir.join("model.json"))?)?;
    let params: MinchoParams = serde_json::from_slice(&read(parent.join("regular.json"))?)?;
    let trials: Vec<MinchoParams> = ["light", "medium"]
        .iter()
        .map(|l| serde_json::from_slice(&read(parent.join(format!("{l}.json"))).unwrap()).unwrap())
        .collect();
    let store = load_dump_file(dump)?;
    let balanced = std::env::var("INKLAB_GUARDED").as_deref() == Ok("balanced");
    let protect = balanced || std::env::var("INKLAB_GUARDED").as_deref() == Ok("1");
    let mut output = BufWriter::new(File::create(dir.join(if balanced {
        "balanced.jsonl"
    } else if protect {
        "protected.jsonl"
    } else {
        "native.jsonl"
    }))?);
    let text: Vec<_> = info["text"].as_str().unwrap().chars().collect();
    for (k, run) in text.chunks(128).enumerate() {
        let rows:Vec<_>=run.par_iter().map(|c|{
            let label=format!("u{:x}",*c as u32);
            let e=expand_glyph(&store,&label,12);
            if !e.missing_refs.is_empty()||e.truncated_depth||e.strokes.is_empty(){return json!({"ch":c})}
            let a=analyze(&e.strokes,&params);
            let original=|p|render_strokes(&e.strokes,&RenderOptions{params:p,..Default::default()}).unwrap();
            let raw=original(params);
            let mut frames=vec![raw];
            for p in &trials{frames.push(original(*p));}
            let mut results=vec![];
            let mut guard=vec![];
            if protect{frames.clear();}
            for setting in [Response::Global,Response::Stroke]{
                if protect&&setting==Response::Global{continue}
                let shifts=pen.predict(&a,setting);
                for which in 0..2{
                    let parts=apply(&shifts,&a,&params,which);
                    let parts=if protect{
                        let (t,hits)=if balanced{preserve::balanced(&a,&params,&shifts,which)}else{preserve::enforce(&a,&params,parts,which)};
                        guard.push(hits.iter().map(|p|[p.x,p.y]).collect::<Vec<_>>());
                        t
                    }else{parts};
                    frames.push(assembled(&parts));
                }
                results.push(shifts)
            }
            let cells=frames.iter().map(coverage).collect::<Vec<_>>();
            let svg=if "三川木永泳水口心鬱鱗払跳書藤回本寺響国東明朝言識雪驚画警点鷹飛烈書雲嬢落族老機気録簡蔵園麗日門正新".contains(*c){
                frames.iter().map(|p|p.to_svg()).collect::<Vec<_>>()
            }else{vec![]};
            if protect{json!({"ch":c,"guard":guard,"cell":cells,"svg":svg})}
            else{json!({"ch":c,"n":a.len(),"controls":results[1],"cell":cells,"svg":svg})}
        }).collect();
        for row in rows {
            writeln!(output, "{}", row)?;
        }
        if k % 8 == 7 {
            println!("{} of {}", (k + 1) * 128, text.len())
        }
    }
    output.flush()?;
    Ok(())
}
