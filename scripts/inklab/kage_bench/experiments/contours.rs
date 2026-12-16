//! Offline vector reference for the endpoint test. Read only. No outlines
//! from the reference, approval data, or family names go into a font here.
use kurbo::{BezPath, PathEl, Point, flatten};
use moji_kage_engine::{
    GothicParams, GothicRenderOptions, MinchoParams, RenderOptions, render_gothic_strokes,
    render_gothic_strokes_per_stroke, render_strokes, render_strokes_per_stroke,
};
use moji_kage_eval::RefFont;
use moji_kage_format::{MemoryGlyphStore, expand_kage};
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
struct Sample {
    gj: String,
    versions: Vec<String>,
}
#[derive(Deserialize)]
struct Source {
    dependencies: BTreeMap<String, String>,
    items: Vec<Entry>,
}
#[derive(Deserialize)]
struct Entry {
    glyphwiki_name: String,
    kage: String,
}
type Grid = Vec<Vec<[i32; 2]>>;
const MULT: f64 = 100_000.;
fn rings(path: &BezPath, error: f64) -> Grid {
    let snap = |p: Point| {
        assert!(p.is_finite() && p.x.abs().max(p.y.abs()) < 2000.);
        [(p.x * MULT).round() as i32, (p.y * MULT).round() as i32]
    };
    let mut contours = Vec::new();
    let mut points = Vec::new();
    let finish = |points: &mut Vec<_>, contours: &mut Grid| {
        if points.first() == points.last() {
            points.pop();
        }
        if points.len() >= 3 {
            contours.push(std::mem::take(points));
        }
        points.clear();
    };
    flatten(path.iter(), error, |el| match el {
        PathEl::MoveTo(p) => {
            finish(&mut points, &mut contours);
            points.push(snap(p));
        }
        PathEl::LineTo(p) => {
            let pt = snap(p);
            if points.last() != Some(&pt) {
                points.push(pt);
            }
        }
        PathEl::ClosePath => finish(&mut points, &mut contours),
        _ => unreachable!(),
    });
    finish(&mut points, &mut contours);
    contours
}

fn main() -> Result<(), Box<dyn Error>> {
    let argv: Vec<PathBuf> = env::args_os().skip(1).map(PathBuf::from).collect();
    let [lab, catalog, gothic, reference, tests, out, epsilon]: &[_; 7] = argv
        .as_slice()
        .try_into()
        .map_err(|_| "contours LAB CATALOG GOTHIC AC_GJ IN OUT EPSILON")?;
    let tolerance: f64 = epsilon.to_str().ok_or("epsilon")?.parse()?;
    assert!((0.00001..=0.1).contains(&tolerance));
    let src: Source = serde_json::from_slice(&read(catalog)?)?;
    let mut parts = MemoryGlyphStore::new();
    for (k, v) in src.dependencies {
        parts.insert(k, v)
    }
    for row in src.items {
        parts.insert(row.glyphwiki_name, row.kage)
    }
    let opt: Value = serde_json::from_slice(&read(gothic)?)?;
    let sans: GothicParams = serde_json::from_value(opt["params"].clone())?;
    let mut hands = Vec::<MinchoParams>::new();
    for label in ["light", "regular", "medium"] {
        hands.push(serde_json::from_slice(&read(
            lab.join(format!("{label}.json")),
        )?)?)
    }
    let target = RefFont::load(reference, "acgjm")?;
    let jobs: Vec<Sample> = serde_json::from_slice(&read(tests)?)?;
    let mut f = BufWriter::new(File::create(out)?);
    for sample in jobs {
        let gid = target
            .glyph_id_by_post_name(&sample.gj)
            .ok_or("no such reference")?;
        let real = target.extract_kage_outline(gid)?;
        let mut unique = BTreeMap::<String, usize>::new();
        let mut layers = Vec::<Grid>::new();
        let mut mapping: Option<Vec<usize>> = None;
        let mut lookup = Vec::<Vec<Vec<usize>>>::new();
        for def in sample.versions {
            let e = expand_kage(&parts, &def, 12);
            assert!(e.missing_refs.is_empty() && !e.truncated_depth && !e.strokes.is_empty());
            if let Some(original) = mapping.as_ref() {
                assert_eq!(original, &e.source_entry_indices)
            }
            mapping = Some(e.source_entry_indices);
            let mut frame = Vec::<Vec<usize>>::new();
            for h in 0..4 {
                let (paths, complete) = if h == 3 {
                    let opts = GothicRenderOptions {
                        params: sans,
                        ..Default::default()
                    };
                    (
                        render_gothic_strokes_per_stroke(&e.strokes, &opts)?,
                        render_gothic_strokes(&e.strokes, &opts)?,
                    )
                } else {
                    let opts = RenderOptions {
                        params: hands[h],
                        ..Default::default()
                    };
                    (
                        render_strokes_per_stroke(&e.strokes, &opts)?,
                        render_strokes(&e.strokes, &opts)?,
                    )
                };
                assert_eq!(paths.len(), e.strokes.len());
                assert!(
                    paths.iter().flat_map(|p| p.iter()).eq(complete.iter()),
                    "separate strokes differ from native output"
                );
                let mut ids = Vec::new();
                for path in paths {
                    let id = unique.entry(path.to_svg()).or_insert_with(|| {
                        let id = layers.len();
                        layers.push(rings(&path, tolerance));
                        id
                    });
                    ids.push(*id)
                }
                frame.push(ids)
            }
            lookup.push(frame)
        }
        let svg: Vec<_> = {
            let mut paths = vec![String::new(); unique.len()];
            for (s, i) in unique {
                paths[i] = s;
            }
            paths
        };
        writeln!(
            f,
            "{}",
            json!({"gj":sample.gj,"index":mapping,"scale":MULT as i32,"epsilon":tolerance,
            "truth":rings(&real,tolerance),"pool":layers,"profiles":lookup,"paths":svg})
        )?;
    }
    f.flush()?;
    Ok(())
}
