//! Local measurement of the three approved roof-component seams. The
//! expected changed element and bridge are checked on *every occurrence*.
//! This is a fixture test. Do not assume i+2 for unfamiliar components.
use kurbo::{BezPath, PathEl, flatten};
use moji_kage_engine::{
    GothicParams, GothicRenderOptions, MinchoParams, RenderOptions,
    render_gothic_strokes_per_stroke, render_strokes_per_stroke,
};
use moji_kage_format::ExpandedStroke;
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    collections::BTreeMap,
    env,
    error::Error,
    fs::{File, read},
    io::{BufWriter, Write},
    path::PathBuf,
};

#[derive(Deserialize)]
struct Input {
    parents: BTreeMap<String, Record>,
}
#[derive(Deserialize)]
struct Record {
    old_strokes: Vec<ExpandedStroke>,
    new_strokes: Vec<ExpandedStroke>,
    matches: Vec<Value>,
}

fn rings(p: &BezPath) -> Vec<Vec<[i32; 2]>> {
    let mut out = Vec::new();
    let mut ring = Vec::new();
    flatten(p.iter(), 0.0005, |el| {
        if matches!(el, PathEl::MoveTo(_) | PathEl::ClosePath) {
            if ring.len() >= 3 {
                out.push(std::mem::take(&mut ring))
            }
            ring.clear();
        }
        match el {
            PathEl::MoveTo(pt) | PathEl::LineTo(pt) => {
                assert!(pt.is_finite());
                let coord = [
                    (pt.x * 100000.).round() as i32,
                    (pt.y * 100000.).round() as i32,
                ];
                if ring.last() != Some(&coord) {
                    ring.push(coord)
                }
            }
            PathEl::ClosePath => (),
            _ => unreachable!(),
        }
    });
    if ring.len() >= 3 {
        out.push(ring)
    }
    out
}

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<PathBuf> = env::args_os().skip(1).map(PathBuf::from).collect();
    let [lab, profile, manifest, out]: &[_; 4] = args
        .as_slice()
        .try_into()
        .map_err(|_| "seams LAB GOTHIC TRACE OUT")?;
    let data: Input = serde_json::from_slice(&read(manifest)?)?;
    let source: Value = serde_json::from_slice(&read(profile)?)?;
    let sans: GothicParams = serde_json::from_value(source["params"].clone())?;
    let mut m = vec![];
    for k in ["light", "regular", "medium"] {
        let p: MinchoParams = serde_json::from_slice(&read(lab.join(format!("{k}.json")))?)?;
        m.push(RenderOptions {
            params: p,
            ..Default::default()
        });
    }
    let g = GothicRenderOptions {
        params: sans,
        ..Default::default()
    };
    let mut output = BufWriter::new(File::create(out)?);
    for (post, item) in data.parents {
        let a = &item.new_strokes; // selected profile, before public corrections
        let b = &item.old_strokes; // current official
        assert_eq!(a.len(), b.len());
        let changed: Vec<usize> = (0..a.len()).filter(|&i| a[i] != b[i]).collect();
        assert_eq!(changed.len(), item.matches.len());
        let mut events = vec![];
        for (&i, hit) in changed.iter().zip(item.matches.iter()) {
            let ExpandedStroke::Straight { p2: x, tail, .. } = a[i] else {
                panic!()
            };
            let ExpandedStroke::Straight { p2: y, .. } = b[i] else {
                panic!()
            };
            let ExpandedStroke::Straight { p1: l, p2: r, .. } = b[i + 2] else {
                panic!()
            };
            assert!(
                tail.raw == 32
                    && x.x == y.x
                    && l.x < x.x
                    && x.x < r.x
                    && l.y == r.y
                    && x.y < l.y
                    && y.y > l.y
            );
            events.push(json!({"source":hit["resolved"],"stroke":i,"short":l.y-x.y,"long":y.y-l.y}))
        }
        for hand in 0..4 {
            let mut examples = vec![];
            for s in [a, b] {
                let ink = if hand == 3 {
                    render_gothic_strokes_per_stroke(s, &g)?
                } else {
                    render_strokes_per_stroke(s, &m[hand])?
                };
                examples.push(
                    changed
                        .iter()
                        .map(|&i| [rings(&ink[i]), rings(&ink[i + 2])])
                        .collect::<Vec<_>>(),
                );
            }
            writeln!(
                output,
                "{}",
                json!({"id":post,"profile":hand,"parts":events,"ink":examples})
            )?;
        }
    }
    output.flush()?;
    Ok(())
}
