//! Replay a bounded set of single-endpoint edits in the engine and compiler.
//! Source catalog, overlay, dump and review status are never edited.
//! Candidates share private test volumes, one volume per hand, one GID per
//! edit. The first GID is always an unchanged negative control.
use moji_glyph_io::{
    FontAlignMode, ScriptHint, TargetGlyph, build_target_glyph, extract_acgjm_ttf_from_zip,
    rasterize_font_glyph_by_codepoint,
};
use moji_kage_ai::{CrossStyleEval, accepts_cross_style_edit, evaluate_cross_style};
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
use moji_kage_font::{FontBuildOptions, GlyphEntry, build_ttf, cff_proof::companion};
use moji_kage_format::{
    ExpandedStroke, GlyphStore, MemoryGlyphStore, doc::parse_kage_doc, expand_glyph,
};
use rayon::prelude::*;
use serde::Deserialize;
use serde_json::{Value, json};
use skrifa::GlyphId;
use std::{
    collections::BTreeMap,
    env,
    error::Error,
    fs::{File, read, write},
    io::{BufWriter, Write},
    path::{Path, PathBuf},
};

type Result<T> = std::result::Result<T, Box<dyn Error + Send + Sync>>;

#[derive(Deserialize)]
struct Catalog {
    dependencies: BTreeMap<String, String>,
    items: Vec<Entry>,
}
#[derive(Deserialize)]
struct Entry {
    glyphwiki_name: String,
    figure_name: String,
    kage: String,
    provisional_codepoint_hex: String,
}
#[derive(Deserialize)]
struct Trial {
    gj: String,
    name: String,
    cp: u32,
    edits: Vec<Edit>,
}
#[derive(Deserialize)]
struct Edit {
    entry: usize,
    point: usize,
    after: String,
    shift: [f64; 2],
}

fn apply(kage: &str, edit: &Edit) -> Result<String> {
    let mut commands = kage.split('$').collect::<Vec<_>>();
    let before = commands
        .get(edit.entry)
        .ok_or("no such entry")?
        .split(':')
        .collect::<Vec<_>>();
    let after = edit.after.split(':').collect::<Vec<_>>();
    let start = 3 + edit.point * 2;
    if before.len() != after.len()
        || start + 2 > before.len()
        || !(start == 3 || start + 2 == before.len())
        || !matches!(before[0].parse::<u32>()? % 100, 1 | 2 | 3 | 4 | 6 | 7)
        || before[..start] != after[..start]
        || before[start + 2..] != after[start + 2..]
    {
        return Err("not a single endpoint edit".into());
    }
    let mut distance = 0.;
    for j in 0..2 {
        let a = before[start + j].parse::<f64>()?;
        let b = after[start + j].parse::<f64>()?;
        if !(0.0..=200.0).contains(&b) || (b - a - edit.shift[j]).abs() > 1e-6 {
            return Err("coordinate mismatch".into());
        }
        distance += (b - a) * (b - a);
    }
    if !(0.0..=2.25001).contains(&distance) || distance == 0. {
        return Err("edit radius".into());
    }
    commands[edit.entry] = &edit.after;
    Ok(commands.join("$"))
}

struct Settings {
    mincho: Vec<MinchoParams>,
    gothic: GothicParams,
    refs: RefFont,
    font: Vec<u8>,
    parts: MemoryGlyphStore,
}

struct Candidate<'a> {
    strokes: Vec<ExpandedStroke>,
    raw: &'a str,
}
struct Layer<'a> {
    name: &'a str,
    def: &'a str,
    parts: &'a MemoryGlyphStore,
}
impl GlyphStore for Layer<'_> {
    fn get(&self, name: &str) -> Option<&str> {
        if name == self.name {
            Some(self.def)
        } else {
            self.parts.get(name)
        }
    }
}

fn values(mask: &[u8], ref_mask: &[u8], strokes: &[ExpandedStroke]) -> [f64; 10] {
    let res = compute_topology_summary(ref_mask, mask);
    let (a, b, _) = detect_t_junction_gaps(strokes, mask, ref_mask);
    let (x, y) = compute_ious(mask, ref_mask);
    let ink = mask.iter().map(|v| *v as u32).sum::<u32>() as f64 / (255. * 16384.);
    [
        res.missing_marks as f64,
        res.opened_counters as f64,
        res.new_counters as f64,
        res.cc_diff as f64,
        a as f64,
        b as f64,
        ink,
        x,
        y,
        count_enclosed_counters(mask, 128).0 as f64,
    ]
}
type Metric = [f64; 10];

struct Policy {
    target: TargetGlyph,
    full: Vec<u8>,
    baseline: CrossStyleEval,
}
impl Policy {
    fn new(t: &Trial, orig: &str, s: &Settings) -> Result<Self> {
        // Same two reference precisions as kage_output.rs (native CLI).
        let mut f = rasterize_font_glyph_by_codepoint(&s.font, t.cp, FontAlignMode::EmBox, 128)?;
        let full: Vec<_> = f
            .iter()
            .map(|x| (x.clamp(0., 1.) * 255.).round() as u8)
            .collect();
        for x in &mut f {
            *x = (*x * 15.).round() / 15.
        }
        let target = build_target_glyph(&t.gj, f, ScriptHint::Kanji, 0.4, 1, false);
        let glyph = parse_kage_doc(orig)?;
        let baseline = evaluate_cross_style(&target, Some(&full), &glyph, &s.parts);
        Ok(Self {
            target,
            full,
            baseline,
        })
    }
    fn compare(&self, def: &str, s: &Settings) -> Result<Value> {
        let glyph = parse_kage_doc(def)?;
        let e = evaluate_cross_style(&self.target, Some(&self.full), &glyph, &s.parts);
        let base = &self.baseline;
        Ok(
            json!({"available":base.needs_repair(),"accept":accepts_cross_style_edit(base,base,&e),
      "complete":e.is_complete&&e.gothic_valid_path,"score":e.mincho.composite_score,
      "status":e.mincho.status.as_str(),"iou":e.mincho.iou,"chamfer":e.mincho.chamfer_kage,
      "missing":e.mincho.max_missing_blob,"added":e.mincho.max_extra_blob,
      "counter_loss":e.gothic_ctr_loss(),"gaps":e.total_tgaps(),"declared":e.total_decl_tgaps(),
      "topology":e.mincho.topology,"ink":e.gothic_ink}),
        )
    }
}

impl Settings {
    fn layer<'a>(&'a self, t: &'a Trial, raw: &'a str) -> Layer<'a> {
        Layer {
            name: &t.name,
            def: raw,
            parts: &self.parts,
        }
    }
    fn qualify(&self, t: &Trial, dir: &Path) -> Result<Value> {
        let orig = self.parts.get(&t.name).ok_or("missing name")?;
        let gid = self
            .refs
            .glyph_id_by_post_name(&t.gj)
            .ok_or("unknown reference")?;
        assert_eq!(
            self.refs.glyph_id_by_char(char::from_u32(t.cp).unwrap()),
            Some(gid)
        );
        let reference = rasterize_kage_path(&self.refs.extract_kage_outline(gid)?, 128);
        let mut versions = vec![orig.to_owned()];
        for edit in &t.edits {
            versions.push(apply(orig, edit)?)
        }
        let group: Vec<_> = versions
            .iter()
            .map(|raw| {
                let exp = expand_glyph(&self.layer(t, raw), &t.name, 12);
                if !exp.missing_refs.is_empty() || exp.truncated_depth || exp.strokes.is_empty() {
                    return Err("unresolved dependency".into());
                }
                Ok(Candidate {
                    strokes: exp.strokes,
                    raw,
                })
            })
            .collect::<Result<_>>()?;
        let mut data: Vec<Vec<[Metric; 4]>> = vec![vec![]; group.len()];
        for hand in 0..4 {
            let mut entries = Vec::new();
            let mut masks = Vec::new();
            for (index, row) in group.iter().enumerate() {
                let store = self.layer(t, row.raw);
                let (mask, path) = if hand < 3 {
                    let params = self.mincho[hand];
                    (
                        catalog_mask(&store, &t.name, params, 128),
                        render_strokes(
                            &row.strokes,
                            &RenderOptions {
                                params,
                                ..Default::default()
                            },
                        )?,
                    )
                } else {
                    let params = self.gothic;
                    (
                        catalog_gothic_mask(&store, &t.name, params, 128),
                        render_gothic_strokes(
                            &row.strokes,
                            &GothicRenderOptions {
                                params,
                                ..Default::default()
                            },
                        )?,
                    )
                };
                let card = mask.ok_or("failed review draw")?;
                let whole = rasterize_kage_path(&path, 128);
                masks.push([
                    values(&card, &reference, &row.strokes),
                    values(&whole, &reference, &row.strokes),
                ]);
                let cp = char::from_u32(0xE000 + index as u32).unwrap();
                entries.push(GlyphEntry {
                    name: format!("example{index}"),
                    codepoints: vec![cp],
                    path,
                    advance_width: None,
                    advance_height: None,
                    has_overlaps: Some(true),
                });
            }
            let font_options = FontBuildOptions {
                family_name: "InkLab Internal Check".into(),
                has_overlaps: true,
                ..Default::default()
            };
            let bytes = build_ttf(&entries, &[], &font_options)?;
            let cff = companion(&bytes, &entries, &font_options, false)?;
            let open = |bytes: &[u8], ext: &str| -> Result<RefFont> {
                let tmp = dir.join(format!(
                    "worker-{}.{}",
                    rayon::current_thread_index().unwrap_or(0),
                    ext
                ));
                write(&tmp, bytes)?;
                let font = RefFont::load(&tmp, ext)?;
                std::fs::remove_file(&tmp)?;
                Ok(font)
            };
            let a = open(&bytes, "ttf")?;
            let b = open(&cff, "otf")?;
            for (index, row) in group.iter().enumerate() {
                let pull = |font: &RefFont| -> Result<Metric> {
                    let shape = font.extract_kage_outline(GlyphId::new(index as u32 + 1))?;
                    let mask = rasterize_kage_path(&shape, 128);
                    Ok(values(&mask, &reference, &row.strokes))
                };
                let [r, p] = masks[index];
                data[index].push([r, p, pull(&a)?, pull(&b)?]);
            }
        }
        let policy = Policy::new(t, orig, self)?;
        let mut selected = vec![];
        for (index, metrics) in data.iter().enumerate() {
            // Avoid expensive AI scoring only for candidates which fail this
            // necessary condition. All count arrays remain available locally.
            let mut improved = false;
            let mut regressed = false;
            for h in 0..4 {
                for m in 0..4 {
                    for a in 0..3 {
                        let before = data[0][h][m][a];
                        let after = metrics[h][m][a];
                        improved |= h < 3 && after < before;
                        regressed |= after > before;
                    }
                }
            }
            if index == 0 || (improved && !regressed) {
                selected.push((index, policy.compare(&versions[index], self)?));
            }
        }
        Ok(json!({"gj":t.gj,"values":data,"judge":selected}))
    }
}

fn main() -> Result<()> {
    let mut a: Vec<PathBuf> = env::args_os().skip(1).map(PathBuf::from).collect();
    let replay = a.last().is_some_and(|p| p == Path::new("--native"));
    if replay {
        a.pop();
    }
    let [lab, catalog, profile, acgjm, dir]: &[_; 5] = a
        .as_slice()
        .try_into()
        .map_err(|_| "suggest LAB CATALOG GOTHIC GJ_ZIP RUN_DIR [--native]")?;
    let src: Catalog = serde_json::from_slice(&read(catalog)?)?;
    let mut parts = MemoryGlyphStore::new();
    for (key, kage) in src.dependencies {
        parts.insert(key, kage)
    }
    let mut lookup = BTreeMap::new();
    for row in src.items {
        parts.insert(&row.glyphwiki_name, &row.kage);
        lookup.insert(row.figure_name.clone(), row);
    }
    let trials: Vec<Trial> = serde_json::from_slice(&read(dir.join("input.json"))?)?;
    let mut mincho = vec![];
    for label in ["light", "regular", "medium"] {
        mincho.push(serde_json::from_slice(&read(
            lab.join(format!("{label}.json")),
        )?)?)
    }
    let g: Value = serde_json::from_slice(&read(profile)?)?;
    let settings = Settings {
        mincho,
        gothic: serde_json::from_value(g["params"].clone())?,
        refs: RefFont::load(acgjm, "acgjm")?,
        font: extract_acgjm_ttf_from_zip(acgjm)?,
        parts,
    };
    if replay {
        // This exercises the actual six-round local repair. It excludes
        // whole-glyph re-synthesis / fallback seeds of the editor CLI.
        let mut out = BufWriter::new(File::create(dir.join("local.jsonl"))?);
        for block in trials.chunks(8) {
            let raw:Vec<Result<_>>=block.par_iter().map(|t|{
              let orig=settings.parts.get(&t.name).ok_or("missing source")?;
              assert_eq!(orig,lookup[&t.gj].kage);
              let judge=Policy::new(t,orig,&settings)?;
              let doc=parse_kage_doc(orig)?;
              let (result,_,stat)=moji_kage_ai::repair_cross_style_junctions_and_counters(
                  &judge.target,Some(&judge.full),&doc,&settings.parts,6);
              let text=result.to_kage_string();
              let found=if text!=doc.to_kage_string(){
                  Some((1..=t.edits.len()).filter_map(|i|{
                     let after=apply(orig,&t.edits[i-1]).ok()?;
                     (parse_kage_doc(&after).ok()?.to_kage_string()==text).then_some(i)
                  }).collect::<Vec<usize>>())
              }else{None};
              let tested=judge.compare(&text,&settings)?;
              Ok(json!({"gj":t.gj,"before":judge.compare(orig,&settings)?,"after":tested,"indices":found,
                "result":text,"rounds":stat.rounds,"tgap":stat.tgap_edits,
                "counters":stat.counter_edits,"combo":stat.combo_edits}))
          }).collect();
            for r in raw {
                writeln!(out, "{}", r?)?;
            }
            out.flush()?;
        }
        return Ok(());
    }
    let mut out = BufWriter::new(File::create(dir.join("runs.jsonl"))?);
    let mut n = 0;
    for group in trials.chunks(8) {
        let rows: Vec<Result<Value>> = group
            .par_iter()
            .map(|t| {
                let source = &lookup[&t.gj];
                assert_eq!(source.glyphwiki_name, t.name);
                assert_eq!(
                    u32::from_str_radix(
                        source.provisional_codepoint_hex.trim_start_matches("U+"),
                        16
                    )?,
                    t.cp
                );
                settings.qualify(t, dir)
            })
            .collect();
        for r in rows {
            let t = r?;
            writeln!(out, "{t}")?;
            n += 1;
            println!(
                "{n} {} {}",
                t["gj"],
                t["judge"].as_array().unwrap().len() - 1
            )
        }
        out.flush()?;
    }
    Ok(())
}
