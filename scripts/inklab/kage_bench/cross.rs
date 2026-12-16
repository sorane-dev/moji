//! Compare the review-mask and whole-outline paths with the same KAGE data.
//! Reference masks stay under work/. Do not include them in a generated font.
use kurbo::BezPath;
use moji_kage_engine::{
    GothicParams, GothicRenderOptions, MinchoParams, RenderOptions, render_gothic_strokes,
    render_strokes,
};
use moji_kage_eval::{
    RefFont,
    audit::{catalog_gothic_mask, catalog_mask},
    metrics::{compute_ious, count_enclosed_counters},
    quality::{compute_topology_summary, detect_t_junction_gaps},
    rasterize_kage_path,
};
use moji_kage_format::{MemoryGlyphStore, expand_glyph};
use rayon::prelude::*;
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    env,
    error::Error,
    fs::{File, create_dir_all, read, read_to_string},
    io::{BufWriter, Write},
    path::PathBuf,
};

type Result<T> = std::result::Result<T, Box<dyn Error + Send + Sync>>;
#[derive(Deserialize)]
struct Entry {
    glyphwiki_name: String,
    figure_name: String,
    kage: String,
    provisional_codepoint_hex: String,
}
#[derive(Deserialize)]
struct Catalog {
    items: Vec<Entry>,
    dependencies: BTreeMap<String, String>,
}
impl Catalog {
    fn store(&self) -> MemoryGlyphStore {
        let mut s = MemoryGlyphStore::new();
        for (key, part) in &self.dependencies {
            s.insert(key, part);
        }
        for entry in &self.items {
            s.insert(&entry.glyphwiki_name, &entry.kage);
        }
        s
    }
}

struct Probe {
    weights: Vec<MinchoParams>,
    gothic: GothicParams,
}
fn mask_metrics(
    ink: &[u8],
    reference: &[u8],
    strokes: &[moji_kage_format::ExpandedStroke],
) -> Value {
    let topology = compute_topology_summary(reference, ink);
    let (a, b, gap) = detect_t_junction_gaps(strokes, ink, reference);
    let (binary, soft) = compute_ious(ink, reference);
    let (counters, area) = count_enclosed_counters(ink, 128);
    let dark = ink.iter().map(|v| *v as u32).sum::<u32>() as f64 / (128. * 128. * 255.);
    json!({"topology":topology,"declared":a,"proximity":b,"length":gap,"iou":binary,
         "soft":soft,"ink":dark,"counters":counters,"paper":area})
}

fn read_points(p: &BezPath) -> Vec<[f64; 2]> {
    use kurbo::PathEl::*;
    // Parse in command order. Coordinates may also have negative values.
    let mut path = Vec::new();
    for cmd in p {
        match cmd {
            MoveTo(a) => path.extend([[-1., 0.], [a.x, a.y]]),
            LineTo(a) => path.extend([[-1., 1.], [a.x, a.y]]),
            QuadTo(a, b) => path.extend([[-1., 2.], [a.x, a.y], [b.x, b.y]]),
            CurveTo(a, b, c) => path.extend([[-1., 3.], [a.x, a.y], [b.x, b.y], [c.x, c.y]]),
            ClosePath => path.push([-1., 4.]),
        }
    }
    path
}

impl Probe {
    fn measure(
        &self,
        s: &MemoryGlyphStore,
        entry: &Entry,
        source: &[u8],
    ) -> Result<(Value, Vec<u8>, Value)> {
        let name = &entry.glyphwiki_name;
        let exp = expand_glyph(s, name, 12);
        if !exp.missing_refs.is_empty() || exp.truncated_depth || exp.strokes.is_empty() {
            return Err(format!("{name} incomplete expansion {:?}", exp.missing_refs).into());
        }
        let mut profiles = Vec::new();
        let mut binary = vec![];
        let mut outputs = Vec::new();
        for j in 0..4 {
            let (audit, ink) = if j < 3 {
                let m = self.weights[j];
                (
                    catalog_mask(s, name, m, 128),
                    render_strokes(
                        &exp.strokes,
                        &RenderOptions {
                            params: m,
                            ..Default::default()
                        },
                    )?,
                )
            } else {
                (
                    catalog_gothic_mask(s, name, self.gothic, 128),
                    render_gothic_strokes(
                        &exp.strokes,
                        &GothicRenderOptions {
                            params: self.gothic,
                            ..Default::default()
                        },
                    )?,
                )
            };
            let preview = audit.ok_or_else(|| format!("{name} has no review mask"))?;
            let printed = rasterize_kage_path(&ink, 128);
            let a = mask_metrics(&preview, source, &exp.strokes);
            let b = mask_metrics(&printed, source, &exp.strokes);
            let comparison = compute_ious(&preview, &printed);
            profiles.push(json!({"review":a,"outline":b,"overlap":comparison}));
            binary.extend(preview);
            binary.extend(printed);
            outputs.push(json!(read_points(&ink)));
        }
        let axes: Vec<Value> = exp
            .strokes
            .iter()
            .zip(&exp.source_entry_indices)
            .map(|(t, i)| {
                json!([
                    i,
                    format!("{:?}", t.kind()),
                    t.head().raw,
                    t.tail().raw,
                    t.all_points()
                        .iter()
                        .map(|p| [p.x, p.y])
                        .collect::<Vec<_>>()
                ])
            })
            .collect();
        Ok((
            json!({"profiles":profiles,"axes":axes}),
            binary,
            json!(outputs),
        ))
    }
}

fn main() -> Result<()> {
    let a: Vec<PathBuf> = env::args_os().skip(1).map(PathBuf::from).collect();
    if a.len() != 7 {
        return Err("cross DIR CURRENT PREVIOUS GOTHIC REF ACTIVE_TSV DEST".into());
    }
    let [dir, current, previous, gothic, acgjm, active, dest]: &[_; 7] =
        a.as_slice().try_into().unwrap();
    let catalogue: Catalog = serde_json::from_slice(&read(current)?)?;
    let earlier: Catalog = serde_json::from_slice(&read(previous)?)?;
    assert_eq!(earlier.dependencies, catalogue.dependencies);
    let before = earlier.store();
    let after = catalogue.store();
    let index: BTreeMap<_, _> = earlier
        .items
        .iter()
        .map(|r| (&r.glyphwiki_name, r))
        .collect();
    let filter: BTreeSet<String> = read_to_string(active)?
        .lines()
        .skip(1)
        .map(|r| r.split('\t').next().unwrap().to_owned())
        .collect();
    let ref_font = RefFont::load(acgjm, "acgjm")?;
    let mut weights = vec![];
    for w in ["light", "regular", "medium"] {
        weights.push(serde_json::from_slice(&read(
            dir.join(format!("{w}.json")),
        )?)?)
    }
    let g: Value = serde_json::from_slice(&read(gothic)?)?;
    let pen = Probe {
        weights,
        gothic: serde_json::from_value(g["params"].clone())?,
    };
    create_dir_all(dest)?;
    let mut log = BufWriter::new(File::create(dest.join("audit.jsonl"))?);
    let mut assets = BufWriter::new(File::create(dest.join("paths.jsonl"))?);
    let mut binary = BufWriter::new(File::create(dest.join("pairs.u8"))?);
    let mut seen = BTreeSet::new();
    let mut changed = 0;
    for block in catalogue.items.chunks(64) {
        let jobs:Vec<_>=block.par_iter().filter(|q|filter.contains(&q.glyphwiki_name)).map(|row|{
      let key=&row.glyphwiki_name;
      let old=index[key];
      assert_eq!(row.provisional_codepoint_hex,old.provisional_codepoint_hex);
      assert_eq!(row.figure_name,old.figure_name);
      let gid=ref_font.glyph_id_by_post_name(&row.figure_name).unwrap();
      let cp=u32::from_str_radix(row.provisional_codepoint_hex.trim_start_matches("U+"),16)?;
      assert_eq!(ref_font.glyph_id_by_char(char::from_u32(cp).unwrap()),Some(gid));
      let source=rasterize_kage_path(&ref_font.extract_kage_outline(gid)?,128);
      let (count,area)=count_enclosed_counters(&source,128);
      let (latest,data,art)=pen.measure(&after,row,&source)?;
      let mut frames=source;
      frames.extend(data);
      let (orig,old_art)=if row.kage!=old.kage{
         let (history,more,paths)=pen.measure(&before,old,&frames[..128*128])?;
         frames.extend(more);
         (Some(history),Some(paths))
      }else{(None,None)};
      let meta=json!({"name":key,"gj":row.figure_name,"cp":cp,"current":latest,"was":orig,"ref_counters":count,"ref_area":area});
      Ok::<_,Box<dyn Error+Send+Sync>>((key,meta,frames,json!([key,art,old_art])))
    }).collect();
        for task in jobs {
            let (key, rec, masks, paths) = task?;
            assert!(seen.insert(key.to_string()));
            if !rec["was"].is_null() {
                changed += 1;
            }
            writeln!(log, "{rec}")?;
            writeln!(assets, "{paths}")?;
            binary.write_all(&masks)?;
        }
        if seen.len() % 256 <= 4 {
            println!("{} glyphs, {} previous definitions", seen.len(), changed)
        }
    }
    assert_eq!(filter, seen);
    log.flush()?;
    assets.flush()?;
    binary.flush()?;
    println!("{} GJ, {} with changes", seen.len(), changed);
    Ok(())
}
