//! Local analysis of the actual font roots. Never embed the reference font
//! in the renderer. Unrounded stamps must match the volume audit before a
//! sample is used in comparisons. Rounded SVG paths are for measurement only.
use crate::{
    command::Finish,
    option::{Method, OpticalArgs, Weight},
    plan::Input,
};
use moji_kage_engine::{
    MinchoParams,
    finish::{
        BOOK, Decision, Mode, Pen, WIDE,
        cues::Neighbors,
        cut::{Cut, role},
    },
    optical::{self, Pressure, Treatment},
    to_svg_path,
};
use moji_kage_format::{ExpandedStroke, expand_glyph, load_dump_with_history};
use rayon::prelude::*;
use serde_json::{Value, json};
use std::{
    collections::BTreeMap,
    fs::{File, read},
    io::{BufWriter, Write},
    path::PathBuf,
};

#[derive(clap::Args)]
pub struct Request {
    #[arg(long)]
    dump: PathBuf,
    /// MJ source labels to actual root names, as a JSON object.
    #[arg(long)]
    roots: PathBuf,
    #[arg(long)]
    params: Option<PathBuf>,
    #[arg(long)]
    overlay_kage: Option<PathBuf>,
    #[arg(long)]
    ai_catalog: Option<PathBuf>,
    /// Read back all four standard-weight experimental pens without exporting ink.
    #[arg(long,conflicts_with_all=["geometry","enclosures"])]
    check_controls: bool,
    /// Export center lines and the two unaltered hands instead of the terminal trials.
    #[arg(long)]
    geometry: bool,
    /// Paired lower corners and their adjacent bars for the three weights.
    #[arg(long, conflicts_with = "geometry")]
    enclosures: bool,
    /// Include the two measured contours before and after local clipping.
    #[arg(long, requires = "enclosures")]
    compare_feet: bool,
    #[arg(long, requires = "geometry")]
    gothic_params: Option<PathBuf>,
    /// New JSONL file. This can be large and contains original glyph outlines.
    #[arg(long)]
    out: PathBuf,
}

struct Trials {
    params: MinchoParams,
    weights: optical::Pen,
    book: Pen,
    wide: Pen,
}

impl Trials {
    fn check_controls(&self, name: &str, strokes: &[ExpandedStroke]) -> Result<Value, String> {
        use moji_kage_engine::finish::feet::{Feet, Hand};
        let a = optical::analyze(strokes, &self.params);
        let original = Pressure::Regular.layers(&a, &self.params, Treatment::Balanced);
        let mut prints = BTreeMap::new();
        for (key, finish) in [
            ("book", Finish::Book),
            ("book-fixed", Finish::BookFixed),
            ("book-frame", Finish::BookFrame),
            ("wide-frame", Finish::WideFrame),
        ] {
            let args = OpticalArgs {
                weight: Weight::Regular,
                finish,
                response: Method::Balanced,
            };
            let input = Input::before(name, strokes, &self.params, args, &original);
            let mut layers = original.clone();
            match finish {
                Finish::Book | Finish::BookFixed => {
                    let mode = if finish == Finish::Book {
                        Mode::Context
                    } else {
                        Mode::Fixed
                    };
                    self.book.apply_for_print(&a, &mut layers, 0, mode)?;
                }
                Finish::BookFrame | Finish::WideFrame => {
                    let hand = if finish == Finish::BookFrame {
                        Hand::Book
                    } else {
                        Hand::Wide
                    };
                    Feet::bundled().apply(&a, &mut layers, hand, 0, Mode::Context)?;
                }
                _ => unreachable!(),
            }
            prints.insert(key, input.after(finish, &layers));
        }
        Ok(json!(prints))
    }

    fn enclosures(&self, strokes: &[ExpandedStroke], compare: bool) -> Value {
        let a = optical::analyze(strokes, &self.params);
        let frames = moji_kage_engine::finish::enclosure::frames(&a);
        let mut samples = vec![];
        if !frames.is_empty() {
            for w in [
                Pressure::Light(&self.weights),
                Pressure::Regular,
                Pressure::Medium(&self.weights),
            ] {
                let original = w.layers(&a, &self.params, Treatment::Balanced);
                let chosen = frames
                    .iter()
                    .map(|f| [f.stems[0], f.stems[1], f.bar].map(|i| to_svg_path(&original[i])))
                    .collect::<Vec<_>>();
                if !compare {
                    samples.push(json!([w.coordinate(), chosen]));
                    continue;
                }
                use moji_kage_engine::finish::feet::{Feet, Hand};
                let model = Feet::bundled();
                for (hand, label) in [(Hand::Book, "book"), (Hand::Wide, "wide")] {
                    if hand == Hand::Wide && w.coordinate() != 0 {
                        continue;
                    }
                    let mut trials = vec![];
                    for mode in [Mode::Fixed, Mode::Context] {
                        let mut layers = original.clone();
                        let marks = model
                            .apply(&a, &mut layers, hand, w.coordinate(), mode)
                            .expect("valid typed hand");
                        let paths = frames
                            .iter()
                            .map(|f| f.stems.map(|i| to_svg_path(&layers[i])))
                            .collect::<Vec<_>>();
                        let heights = frames
                            .iter()
                            .map(|f| model.heights(f, hand, w.coordinate(), mode))
                            .collect::<Vec<_>>();
                        trials.push(json!({"marks":marks,"paths":paths,"pred":heights}));
                    }
                    samples.push(json!([w.coordinate(), label, chosen, trials]));
                }
            }
        }
        json!([frames, samples])
    }

    fn geometry(
        &self,
        strokes: &[ExpandedStroke],
        gothic: &moji_kage_engine::GothicRenderOptions,
    ) -> Result<Value, String> {
        let analysed = optical::analyze(strokes, &self.params);
        let mincho =
            optical::Pressure::Regular.layers(&analysed, &self.params, Treatment::Balanced);
        let sans = moji_kage_engine::render_gothic_strokes_per_stroke(strokes, gothic)
            .map_err(|e| e.to_string())?;
        if analysed.len() != strokes.len()
            || sans.len() != strokes.len()
            || mincho.len() != strokes.len()
        {
            return Err("unstable stroke correspondence".into());
        }
        Ok(Value::Array(
            analysed
                .iter()
                .enumerate()
                .map(|(index, a)| {
                    let s = a.stroke;
                    let points = s
                        .all_points()
                        .into_iter()
                        .map(|p| [p.x, p.y])
                        .collect::<Vec<_>>();
                    json!([
                        s.kind(),
                        s.head().raw,
                        s.tail().raw,
                        points,
                        [a.scale_h, a.scale_v, a.modifier_scale],
                        to_svg_path(&mincho[index]),
                        to_svg_path(&sans[index])
                    ])
                })
                .collect(),
        ))
    }

    fn inspect(&self, name: &str, strokes: &[ExpandedStroke]) -> Result<Value, String> {
        let a = optical::analyze(strokes, &self.params);
        let context = Neighbors::new(&a);
        let mut proofs = BTreeMap::new();
        let mut rows = vec![];
        for (pressure, weight, label) in [
            (Pressure::Regular, Weight::Regular, "book"),
            (Pressure::Light(&self.weights), Weight::Light, "book-light"),
            (
                Pressure::Medium(&self.weights),
                Weight::Medium,
                "book-medium",
            ),
        ] {
            let w = pressure.coordinate();
            let original = pressure.layers(&a, &self.params, Treatment::Balanced);
            let mut trials = vec![];
            for (pen, finish, key) in [
                (&self.book, Finish::Book, label),
                (&self.wide, Finish::Wide, "wide"),
            ] {
                if finish == Finish::Wide && w != 0 {
                    continue;
                }
                for mode in [Mode::Fixed, Mode::Context] {
                    let mut layers = original.clone();
                    let marks = pen.apply_for_print(&a, &mut layers, w, mode)?;
                    if matches!(mode, Mode::Context) {
                        let args = OpticalArgs {
                            finish,
                            weight,
                            response: Method::Balanced,
                        };
                        let input = Input::before(name, strokes, &self.params, args, &original);
                        proofs.insert(key, input.after(finish, &layers));
                    }
                    trials.push((layers, marks));
                }
            }
            let mut cuts = vec![];
            for (i, item) in a.iter().enumerate() {
                let Some(kind) = role(item.stroke) else {
                    continue;
                };
                let Some(cut) = Cut::new(kind, &original[i]) else {
                    continue;
                };
                let features = context.cues(item, i, &cut, f64::from(w));
                let mut designs = vec![];
                for (layers, marks) in &trials {
                    let m = marks
                        .iter()
                        .find(|m| m.index == i)
                        .ok_or("missing terminal decision")?;
                    let path = (m.decision == Decision::Changed).then(|| to_svg_path(&layers[i]));
                    designs.push(json!([m.retries, path, m.decision]));
                }
                cuts.push(json!([i, kind, features, designs]));
            }
            let base = original.iter().map(to_svg_path).collect::<Vec<_>>();
            rows.push(json!([w, base, cuts]));
        }
        Ok(json!({"samples":rows,"stamps":proofs}))
    }
}

pub fn run(req: Request) -> Result<(), Box<dyn std::error::Error>> {
    let roots: BTreeMap<String, String> = serde_json::from_slice(&read(&req.roots)?)?;
    if roots.is_empty() || req.out.exists() {
        return Err("need roots and a new output file".into());
    }
    let mut store = load_dump_with_history(&req.dump)?;
    // build-font and quality-audit resolve catalog roots in their frozen
    // closure even when the same versioned key exists in the live dump.
    let catalog = req
        .ai_catalog
        .as_deref()
        .map(|path| crate::ai_catalog::overlay_ai_catalog(&mut store, path))
        .transpose()?;
    if let Some(overlay) = req.overlay_kage.as_deref() {
        crate::kage_overlay::load_kage_overlay(&mut store, overlay)?;
    }
    let gothic = moji_kage_engine::GothicRenderOptions {
        params: crate::load_gothic_params(req.gothic_params.as_ref())?,
        ..Default::default()
    };
    let study = Trials {
        params: crate::load_params(req.params.as_ref())?,
        weights: optical::Pen::parse(optical::WEIGHTS)?,
        book: Pen::parse(BOOK)?,
        wide: Pen::parse(WIDE)?,
    };
    let mut out = BufWriter::new(File::create_new(req.out)?);
    let rows = roots.into_iter().collect::<Vec<_>>();
    for batch in rows.chunks(64) {
        let data: Result<Vec<_>, String> = batch
            .par_iter()
            .map(|(label, name)| {
                let selected = catalog
                    .as_ref()
                    .filter(|c| c.ai_match_kinds.contains_key(name))
                    .map_or(&store, |c| &c.frozen);
                let e = expand_glyph(selected, name, 12);
                if e.strokes.is_empty()
                    || !e.missing_refs.is_empty()
                    || !e.cycle_refs.is_empty()
                    || e.truncated_depth
                {
                    return Err(format!("incomplete KAGE root {name}"));
                }
                let trial = if req.check_controls {
                    study.check_controls(name, &e.strokes)?
                } else if req.enclosures {
                    study.enclosures(&e.strokes, req.compare_feet)
                } else if req.geometry {
                    study.geometry(&e.strokes, &gothic)?
                } else {
                    study.inspect(name, &e.strokes)?
                };
                Ok(json!([label, name, trial]))
            })
            .collect();
        for record in data? {
            serde_json::to_writer(&mut out, &record)?;
            writeln!(out)?;
        }
    }
    out.flush()?;
    Ok(())
}
