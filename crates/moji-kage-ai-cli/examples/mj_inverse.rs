//! Train image-to-KAGE on matched KAGE, IPAmj and Japanese Noto glyphs.
use clap::{Parser, ValueEnum};
#[path = "mj_inverse/ink.rs"]
mod ink;
#[path = "mj_inverse/program.rs"]
mod program;
use ink::{SIZE, normalize_ink};
use moji_glyph_io::{FontAlignMode, extract_features_from_ink, rasterize_font_glyph_by_codepoint};
use moji_kage_ai::neural::{
    KageStrokeNet, MAX_STROKE_STEPS, StrokeTrainingOptions, TrainConfig,
    dataset::{
        StrokeTrainingSample, canonicalize_stroke_order, collate_stroke_batch,
        shuffle_deterministic,
    },
    load_module_bpk, resolve_burn_device,
    spatial_strokes::{
        RENDER_LOSS_SIZE, SpatialStrokeNet, SpatialSupervision, SpatialToken,
        train_spatial_program_net, train_spatial_stroke_net,
    },
    stroke_net::{HEAD_VOCAB, TAIL_VOCAB},
    train_stroke_samples, train_stroke_samples_with_options,
};
use moji_kage_engine::{StyleParams, rasterize_doc_glyph};
use moji_kage_eval::{metrics::compute_ious, raster::rasterize_kage_path, ref_font::RefFont};
use moji_kage_format::{
    GlyphStore, MemoryGlyphStore, analyze_kage_doc,
    doc::{KageEntry, KageGlyph, KageStroke, expand_doc_glyph, parse_kage_doc},
    load_dump_file,
};
use rayon::prelude::*;
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    path::{Path, PathBuf},
    sync::atomic::{AtomicUsize, Ordering},
    time::Instant,
};

const VIEWS: [&str; 4] = ["kage_mincho", "kage_gothic", "ipamj", "noto_serif"];

#[derive(Clone, Copy, Debug, ValueEnum)]
enum SplitMode {
    Radical,
    Parent,
}

#[derive(Parser)]
struct Args {
    #[arg(long)]
    dump: PathBuf,
    #[arg(long)]
    ipamj: PathBuf,
    #[arg(long, required_unless_present = "outline_pairs")]
    noto: Option<PathBuf>,
    /// Hex codepoint and primary Unihan radical, tab-separated.
    #[arg(long)]
    radicals: PathBuf,
    /// Parent split tests reuse on new parents that can contain seen components.
    #[arg(long, value_enum, default_value = "radical")]
    split: SplitMode,
    #[arg(long)]
    out: PathBuf,
    #[arg(long, default_value = "wgpu")]
    device: String,
    #[arg(long, default_value_t = 1600)]
    training_glyphs: usize,
    #[arg(long, default_value_t = 96)]
    evaluation_glyphs: usize,
    #[arg(long, default_value_t = 16)]
    batch_size: usize,
    #[arg(long, default_value_t = 6)]
    warmup_epochs: usize,
    #[arg(long, default_value_t = 6)]
    continuation_epochs: usize,
    /// Reuse a completed warmup checkpoint when comparing continuations.
    #[arg(long)]
    initial: Option<PathBuf>,
    /// Run only the mixed continuation with noise in teacher-forced history.
    #[arg(long, requires = "initial")]
    history_jitter: Option<f64>,
    /// Run only the mixed continuation with cross-font embedding alignment.
    #[arg(long, requires = "initial", conflicts_with = "history_jitter")]
    pair_weight: Option<f32>,
    /// Run only the mixed continuation with learned parallel stroke queries.
    #[arg(long, requires = "initial", conflicts_with_all = ["history_jitter", "pair_weight"])]
    parallel_queries: bool,
    /// Compare teacher-forced and free decoding on train and validation glyphs.
    #[arg(long, requires = "initial", conflicts_with_all = ["parallel_queries", "history_jitter", "pair_weight"])]
    diagnose: bool,
    /// Train the independent image-to-grid stroke detector for the same update budget.
    #[arg(long, conflicts_with_all = ["initial", "parallel_queries", "history_jitter", "pair_weight", "diagnose"])]
    spatial: bool,
    /// Resume the spatial network on the same split for continuation-epochs.
    #[arg(long, requires = "spatial")]
    spatial_initial: Option<PathBuf>,
    /// During spatial continuation sample only real-font inputs.
    #[arg(long, requires = "spatial_initial")]
    spatial_real_only: bool,
    /// Continue with a differentiable rendering proxy supervised by KAGE Engine.
    #[arg(
        long,
        requires = "spatial_initial",
        conflicts_with = "spatial_real_only"
    )]
    spatial_render_weight: Option<f32>,
    /// Supervise relative positions at joins present in the teacher KAGE.
    #[arg(long, requires = "spatial_render_weight")]
    spatial_joint_weight: Option<f32>,
    /// Learn mixed programs with reusable component IDs and affine boxes.
    #[arg(long, conflicts_with_all = ["initial", "spatial", "parallel_queries", "history_jitter", "pair_weight", "diagnose"])]
    program: bool,
    /// Report dataset coverage without training.
    #[arg(long)]
    data_only: bool,
    /// Export clean expanded definitions for paired raster experiments. Noto
    /// availability, inter-font overlap and decoder vocabulary are irrelevant.
    #[arg(long, requires = "data_only")]
    outline_pairs: bool,
}

struct Case {
    mj: String,
    code: u32,
    radical: u16,
    source: String,
    kage: String,
    masks: [Vec<u8>; 4],
    samples: Vec<StrokeTrainingSample>,
    agreement: [f64; 3],
}

fn write_json(path: &Path, value: &Value) -> Result<(), Box<dyn std::error::Error>> {
    let temporary = path.with_extension("json.tmp");
    serde_json::to_writer(
        std::io::BufWriter::new(fs::File::create(&temporary)?),
        value,
    )?;
    fs::rename(temporary, path)?;
    Ok(())
}

fn render(glyph: &KageGlyph, store: &MemoryGlyphStore, style: StyleParams) -> Vec<u8> {
    rasterize_doc_glyph(glyph, store, style, SIZE)
        .into_iter()
        .map(|alpha| (alpha * 255.).round() as u8)
        .collect()
}

// Only use full-canvas MJ aliases with a Unicode Japanese parent. Noto's
// default cmap is unsuitable for an arbitrary MJ IVS or private variant.
fn source_code(source: &str) -> Option<u32> {
    let (hex, variant) = source
        .strip_prefix('u')?
        .split_once('-')
        .unwrap_or((source.strip_prefix('u')?, ""));
    if !matches!(variant, "" | "j" | "jr") {
        return None;
    }
    u32::from_str_radix(hex, 16).ok()
}

fn collect(args: &Args) -> Result<[Vec<Case>; 3], Box<dyn std::error::Error>> {
    let dump = load_dump_file(&args.dump)?;
    let font = RefFont::load(&args.ipamj, "IPAmj")?;
    let noto = if args.outline_pairs {
        Vec::new()
    } else {
        fs::read(args.noto.as_ref().ok_or("expected --noto")?)?
    };
    let radicals = fs::read_to_string(&args.radicals)?
        .lines()
        .map(|row| {
            let (code, radical) = row.split_once('\t').ok_or("invalid radicals row")?;
            Ok((u32::from_str_radix(code, 16)?, radical.parse::<u16>()?))
        })
        .collect::<Result<BTreeMap<_, _>, Box<dyn std::error::Error>>>()?;

    let mut eligible = BTreeMap::new();
    for (mj, _) in font.post_names() {
        let Some(number) = mj.strip_prefix("mj") else {
            continue;
        };
        let Some(raw) = dump.get(&format!("jmj-{number}")) else {
            continue;
        };
        let Ok(alias) = parse_kage_doc(raw) else {
            continue;
        };
        let [KageEntry::Component(part)] = alias.entries.as_slice() else {
            continue;
        };
        if part.a1 != 0
            || part.a2 != 0
            || part.stretch.is_some()
            || [part.x1, part.y1, part.x2, part.y2] != [0., 0., 200., 200.]
        {
            continue;
        }
        let Some(code) = source_code(&part.name) else {
            continue;
        };
        let Some(&radical) = radicals.get(&code) else {
            continue;
        };
        // Keep one MJ entry per Unicode parent, deterministically.
        let key = (code, mj);
        eligible.insert(key, (part.name.clone(), radical));
    }
    let mut seen = BTreeSet::new();
    let mut eligible: Vec<_> = eligible
        .into_iter()
        .filter(|((code, _), _)| seen.insert(*code))
        .collect();
    eprintln!(
        "{} Unicode parents with MJ and Unihan mappings",
        eligible.len()
    );
    shuffle_deterministic(&mut eligible, 133);
    let caps = [
        args.training_glyphs,
        args.evaluation_glyphs,
        args.evaluation_glyphs,
    ];
    let max_scores: [AtomicUsize; 3] = Default::default();
    let mut partitions: [Vec<Case>; 3] = std::array::from_fn(|_| Vec::new());
    let mut definitions = BTreeSet::new();
    let counts: [AtomicUsize; 8] = Default::default();
    let empty = MemoryGlyphStore::new();
    for chunk in eligible.chunks(512) {
        let cases: Vec<_> = chunk
            .par_iter()
            .filter_map(|((code, mj), (source, radical))| {
                let gid = font.glyph_id_by_post_name(mj)?;
                let label = parse_kage_doc(dump.get(source)?).ok()?;
                let expanded = expand_doc_glyph(&label, &dump, 12);
                counts[0].fetch_add(1, Ordering::Relaxed);
                let n = expanded.strokes.len();
                let max = if args.outline_pairs {
                    65
                } else {
                    MAX_STROKE_STEPS
                };
                if !(3..max).contains(&n)
                    || expanded.truncated_depth
                    || !expanded.missing_refs.is_empty()
                    || !expanded.cycle_refs.is_empty()
                {
                    return None;
                }
                counts[1].fetch_add(1, Ordering::Relaxed);
                let mut strokes: Vec<_> = expanded
                    .strokes
                    .iter()
                    .map(KageStroke::try_from_expanded_stroke)
                    .collect::<Option<_>>()?;
                if strokes.iter().any(|stroke| {
                    stroke.narrow
                        || (!args.outline_pairs
                            && (!HEAD_VOCAB.contains(&stroke.head)
                                || !TAIL_VOCAB.contains(&stroke.tail)))
                        || stroke
                            .points
                            .iter()
                            .any(|p| !(0.0..=200.).contains(&p.x) || !(0.0..=200.).contains(&p.y))
                }) {
                    return None;
                }
                counts[2].fetch_add(1, Ordering::Relaxed);
                canonicalize_stroke_order(&mut strokes);
                let teacher = KageGlyph {
                    entries: strokes.iter().cloned().map(KageEntry::Stroke).collect(),
                };
                let quality = analyze_kage_doc(&teacher, &empty).summary;
                if quality.p0_count > 0 || quality.p1_count > 0 {
                    return None;
                }
                counts[3].fetch_add(1, Ordering::Relaxed);
                let kage = teacher.to_kage_string();
                if args.outline_pairs {
                    return Some(Case {
                        mj: mj.to_string(),
                        code: *code,
                        radical: *radical,
                        source: source.clone(),
                        kage,
                        masks: Default::default(),
                        samples: Vec::new(),
                        agreement: [0.; 3],
                    });
                }
                let teacher = parse_kage_doc(&kage).ok()?;
                let strokes: Vec<_> = teacher
                    .entries
                    .iter()
                    .filter_map(|entry| match entry {
                        KageEntry::Stroke(stroke) => Some(stroke.clone()),
                        _ => None,
                    })
                    .collect();
                let kage_mincho = render(&teacher, &empty, StyleParams::mincho());
                let ipamj = rasterize_kage_path(&font.extract_kage_outline(gid).ok()?, SIZE);
                let noto: Vec<_> =
                    rasterize_font_glyph_by_codepoint(&noto, *code, FontAlignMode::TightInk, SIZE)
                        .ok()?
                        .into_iter()
                        .map(|value| (value * 255.).round() as u8)
                        .collect();
                let normalized_kage = normalize_ink(&kage_mincho)?;
                let ipamj = normalize_ink(&ipamj)?;
                let noto = normalize_ink(&noto)?;
                let agreement = [
                    compute_ious(&normalized_kage, &ipamj).1,
                    compute_ious(&normalized_kage, &noto).1,
                    compute_ious(&ipamj, &noto).1,
                ];
                for (i, score) in agreement.into_iter().enumerate() {
                    max_scores[i].fetch_max((score * 10000.) as usize, Ordering::Relaxed);
                }
                counts[4].fetch_add(1, Ordering::Relaxed);
                for (i, (score, minimum)) in
                    agreement.into_iter().zip([0.58, 0.55, 0.60]).enumerate()
                {
                    if score >= minimum {
                        counts[i + 5].fetch_add(1, Ordering::Relaxed);
                    }
                }
                if agreement[0] < 0.58 || agreement[1] < 0.55 || agreement[2] < 0.60 {
                    return None;
                }
                let masks = [
                    kage_mincho,
                    render(&teacher, &empty, StyleParams::gothic()),
                    ipamj,
                    noto,
                ];
                let samples = (0..4)
                    .map(|view| {
                        let normalized = if view < 2 {
                            normalize_ink(&masks[view]).unwrap_or_else(|| masks[view].clone())
                        } else {
                            masks[view].clone()
                        };
                        let mask: Vec<_> =
                            normalized.iter().map(|&x| f32::from(x) / 255.).collect();
                        StrokeTrainingSample {
                            name: mj.to_string(),
                            features: extract_features_from_ink(&mask, SIZE),
                            strokes: strokes.clone(),
                        }
                    })
                    .collect();
                Some(Case {
                    mj: mj.to_string(),
                    code: *code,
                    radical: *radical,
                    source: source.clone(),
                    kage,
                    masks,
                    samples,
                    agreement,
                })
            })
            .collect();
        for case in cases {
            let bucket = match args.split {
                SplitMode::Radical => u64::from(case.radical) % 10,
                SplitMode::Parent => {
                    (u64::from(case.code).wrapping_mul(0x9e37_79b9_7f4a_7c15) >> 32) % 10
                }
            };
            let split = match bucket {
                0 => 2,
                1 => 1,
                _ => 0,
            };
            if partitions[split].len() < caps[split] && definitions.insert(case.kage.clone()) {
                partitions[split].push(case);
            }
        }
        if partitions
            .iter()
            .zip(caps)
            .all(|(cases, cap)| cases.len() == cap)
        {
            break;
        }
    }
    eprintln!(
        "counts parsed/resolved/vocab/clean/raster/ipamj/noto/pair: {:?}",
        counts.map(|x| x.into_inner())
    );
    eprintln!(
        "max scores ×10000: {:?}",
        max_scores.map(|score| score.into_inner())
    );
    Ok(partitions)
}

#[derive(Clone, Copy)]
enum DecodeMode {
    Greedy,
    Queries,
    Spatial,
}

impl DecodeMode {
    fn sequence(queries: bool) -> Self {
        if queries { Self::Queries } else { Self::Greedy }
    }
}

enum Decoder {
    Sequence(Box<KageStrokeNet>),
    Spatial(Box<SpatialStrokeNet>),
}

fn evaluate(
    cases: &[Case],
    checkpoint: &Path,
    device_name: &str,
    mode: DecodeMode,
    program: Option<program::ProgramView<'_>>,
) -> Result<Value, Box<dyn std::error::Error>> {
    let device = resolve_burn_device(device_name);
    let decoder = match mode {
        DecodeMode::Spatial => {
            let mut model = SpatialStrokeNet::with_components(
                &device,
                program.as_ref().map_or(0, |p| p.parts.len()),
            );
            load_module_bpk(&mut model, checkpoint)?;
            Decoder::Spatial(Box::new(model))
        }
        _ => {
            let mut model = KageStrokeNet::new(&device);
            load_module_bpk(&mut model, checkpoint)?;
            Decoder::Sequence(Box::new(model))
        }
    };
    let empty = MemoryGlyphStore::new();
    let glyph_store = program.as_ref().map_or(&empty, |p| p.store);
    let mut report = BTreeMap::new();
    for (view, name) in VIEWS.into_iter().enumerate() {
        let mut rows = Vec::new();
        let mut teacher_forced_loss = 0.;
        for chunk in cases.chunks(16) {
            let features: Vec<_> = chunk
                .iter()
                .map(|case| &case.samples[view].features)
                .collect();
            if let (DecodeMode::Greedy, Decoder::Sequence(model)) = (mode, &decoder) {
                let teachers: Vec<_> = chunk.iter().map(|case| &case.samples[view]).collect();
                let loss = model
                    .forward_loss(collate_stroke_batch(&teachers, &device))
                    .into_scalar::<f32>();
                teacher_forced_loss += f64::from(loss) * chunk.len() as f64;
            }
            let predicted = match &decoder {
                Decoder::Spatial(model) => {
                    if let Some(program) = &program {
                        model.decode_program(&features, program.parts, &device)
                    } else {
                        model.decode(&features, &device)
                    }
                }
                Decoder::Sequence(model) if matches!(mode, DecodeMode::Queries) => {
                    model.decode_kage_queries(&features, &device)
                }
                Decoder::Sequence(model) => {
                    model.decode_kage_batch(&features, MAX_STROKE_STEPS - 1, &device)
                }
            };
            for (case, glyph) in chunk.iter().zip(predicted) {
                let kage = glyph.to_kage_string();
                let glyph = if program.is_some() {
                    parse_kage_doc(&kage)?
                } else {
                    glyph
                };
                let expanded = program
                    .as_ref()
                    .map(|_| expand_doc_glyph(&glyph, glyph_store, 12));
                let comparison = expanded.as_ref().map(|expanded| {
                    let mut strokes: Vec<_> = expanded
                        .strokes
                        .iter()
                        .filter_map(KageStroke::try_from_expanded_stroke)
                        .collect();
                    canonicalize_stroke_order(&mut strokes);
                    strokes
                        .into_iter()
                        .map(KageEntry::Stroke)
                        .collect::<Vec<_>>()
                });
                let diagnostic_strokes = comparison.as_deref().unwrap_or(&glyph.entries);
                let count = diagnostic_strokes.len();
                let gold = case.samples[view].strokes.len();
                let matched = diagnostic_strokes.iter().zip(&case.samples[view].strokes)
                    .filter(|(entry, target)| matches!(entry, KageEntry::Stroke(stroke)
                        if stroke.kind == target.kind && stroke.head == target.head && stroke.tail == target.tail
                        && stroke.points.iter().zip(&target.points).all(|(p,q)| p.dist(*q) <= 8.)))
                    .count();
                let style = if view == 1 {
                    StyleParams::gothic()
                } else {
                    StyleParams::mincho()
                };
                let rendered = render(&glyph, glyph_store, style);
                let quality = analyze_kage_doc(&glyph, glyph_store).summary;
                let input_iou = if view < 2 {
                    compute_ious(&rendered, &case.masks[view]).1
                } else {
                    normalize_ink(&rendered)
                        .map_or(0., |ink| compute_ious(&ink, &case.masks[view]).1)
                };
                let mut row = json!({
                    "id":case.mj, "expected_strokes":gold, "predicted_strokes":count, "aligned_strokes":matched,
                    "teacher_iou":compute_ious(&rendered,&case.masks[usize::from(view == 1)]).1,
                    "input_iou":input_iou,
                    "p0":quality.p0_count, "p1":quality.p1_count, "predicted":kage,
                });
                if let Some(program) = &program {
                    let expected = &program.expected[&case.mj];
                    let mut used = BTreeSet::new();
                    let mut predicted_count = 0;
                    for entry in &glyph.entries {
                        let KageEntry::Component(part) = entry else {
                            continue;
                        };
                        predicted_count += 1;
                        let best = expected
                            .iter()
                            .enumerate()
                            .filter(|(i, target)| !used.contains(i) && target.name == part.name)
                            .map(|(i, target)| (i, program::boxed_iou(part, target)))
                            .filter(|(_, overlap)| *overlap >= 0.5)
                            .max_by(|a, b| a.1.total_cmp(&b.1));
                        if let Some((i, _)) = best {
                            used.insert(i);
                        }
                    }
                    row["expected_affine_refs"] = json!(expected.len());
                    row["in_vocabulary_refs"] = json!(
                        expected
                            .iter()
                            .filter(|part| program.parts.contains(&part.name))
                            .count()
                    );
                    row["predicted_refs"] = json!(predicted_count);
                    row["matched_refs"] = json!(used.len());
                    row["incomplete_definition"] =
                        json!(expanded.as_ref().is_some_and(|e| e.truncated_depth
                            || !e.missing_refs.is_empty()
                            || !e.cycle_refs.is_empty()));
                }
                rows.push(row);
            }
        }
        let mean = |metric: &str| {
            rows.iter()
                .map(|row| row[metric].as_f64().unwrap())
                .sum::<f64>()
                / rows.len() as f64
        };
        let mut result = json!({
            "teacher_iou":mean("teacher_iou"), "input_iou":mean("input_iou"),
            "stroke_count_accuracy":rows.iter().filter(|r| r["expected_strokes"]==r["predicted_strokes"]).count() as f64/rows.len() as f64,
            "aligned_strokes":rows.iter().map(|r| r["aligned_strokes"].as_u64().unwrap()).sum::<u64>() as f64
                /rows.iter().map(|r| r["expected_strokes"].as_u64().unwrap()).sum::<u64>() as f64,
            "p0_rate":rows.iter().filter(|r| r["p0"].as_u64().unwrap()>0).count() as f64/rows.len() as f64,
            "teacher_forced_loss":matches!(mode, DecodeMode::Greedy).then_some(teacher_forced_loss / rows.len() as f64),
            "rows":rows,
        });
        if program.is_some() {
            for field in [
                "expected_affine_refs",
                "in_vocabulary_refs",
                "predicted_refs",
                "matched_refs",
            ] {
                result[field] = json!(
                    rows.iter()
                        .map(|row| row[field].as_u64().unwrap())
                        .sum::<u64>()
                );
            }
            result["incomplete_definitions"] = json!(
                rows.iter()
                    .filter(|row| row["incomplete_definition"] == true)
                    .count()
            );
        }
        report.insert(name, result);
    }
    Ok(json!(report))
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args = Args::parse();
    if args.batch_size == 0
        || args.training_glyphs == 0
        || args.evaluation_glyphs == 0
        || args.warmup_epochs == 0
        || args.continuation_epochs == 0
    {
        return Err("positive sample, epoch and batch counts required".into());
    }
    fs::create_dir_all(&args.out)?;
    let start = Instant::now();
    let [train, validation, test] = collect(&args)?;
    eprintln!(
        "train/validation/test: {}/{}/{} ({:.1}s)",
        train.len(),
        validation.len(),
        test.len(),
        start.elapsed().as_secs_f64()
    );
    if train.is_empty() || validation.is_empty() || test.is_empty() {
        return Err("training, validation and test all require matched MJ glyphs".into());
    }
    let manifest: BTreeMap<_, _> = [
        ("train", &train),
        ("validation", &validation),
        ("test", &test),
    ]
    .into_iter()
    .map(|(split, cases)| {
        let rows: Vec<_> = cases
            .iter()
            .map(|case| {
                json!({
                    "id":case.mj, "codepoint":case.code, "radical":case.radical,
                    "source":case.source, "kage":case.kage, "agreement":(!args.outline_pairs).then_some(case.agreement),
                })
            })
            .collect();
        (split, rows)
    })
    .collect();
    write_json(
        &args.out.join("split.json"),
        &json!({"views":VIEWS, "splits":manifest, "split_mode": format!("{:?}", args.split)}),
    )?;
    if args.data_only {
        return Ok(());
    }
    if args.program {
        return program::run(&args, &train, &validation, &test);
    }
    if args.diagnose {
        let checkpoint = args
            .initial
            .as_deref()
            .ok_or("diagnosis requires a checkpoint")?;
        for (name, cases) in [
            ("train", &train[..train.len().min(48)]),
            ("validation", &validation[..validation.len().min(48)]),
        ] {
            let metrics = evaluate(cases, checkpoint, &args.device, DecodeMode::Greedy, None)?;
            write_json(&args.out.join(format!("diagnose-{name}.json")), &metrics)?;
        }
        return Ok(());
    }
    let views: Vec<Vec<_>> = (0..VIEWS.len())
        .map(|i| train.iter().map(|case| &case.samples[i]).collect())
        .collect();
    let config = TrainConfig {
        epochs: args.warmup_epochs,
        batch_size: args.batch_size,
        max_samples: train.len(),
        device_name: args.device.clone(),
        learning_rate: 8e-4,
        seed: 133,
        ..Default::default()
    };
    if args.spatial {
        let (name, views) = if args.spatial_joint_weight.is_some() {
            ("spatial-joints", views.as_slice())
        } else if args.spatial_render_weight.is_some() {
            ("spatial-render", views.as_slice())
        } else if args.spatial_real_only {
            ("spatial-real", &views[2..])
        } else if args.spatial_initial.is_some() {
            ("spatial-long", views.as_slice())
        } else {
            ("spatial", views.as_slice())
        };
        let config = TrainConfig {
            epochs: if args.spatial_initial.is_some() {
                args.continuation_epochs
            } else {
                args.warmup_epochs + args.continuation_epochs
            },
            learning_rate: if args.spatial_initial.is_some() {
                4e-4
            } else {
                config.learning_rate
            },
            ..config
        };
        let checkpoint = args.out.join(format!("{name}.bpk"));
        let started = Instant::now();
        let train_metrics = if let Some(weight) = args.spatial_render_weight {
            let labels: Vec<_> = train
                .iter()
                .map(|case| {
                    case.samples[0]
                        .strokes
                        .iter()
                        .map(SpatialToken::stroke)
                        .collect()
                })
                .collect();
            let features: Vec<Vec<_>> = views
                .iter()
                .map(|view| view.iter().map(|sample| &sample.features).collect())
                .collect();
            let empty = MemoryGlyphStore::new();
            let rasters = train
                .iter()
                .map(|case| {
                    let glyph = parse_kage_doc(&case.kage)?;
                    Ok(rasterize_doc_glyph(
                        &glyph,
                        &empty,
                        StyleParams::mincho(),
                        RENDER_LOSS_SIZE as u32,
                    ))
                })
                .collect::<Result<Vec<_>, Box<dyn std::error::Error>>>()?;
            train_spatial_program_net(
                &features,
                &labels,
                0,
                &config,
                args.spatial_initial.as_deref(),
                &checkpoint,
                SpatialSupervision {
                    raster: Some((&rasters, weight)),
                    joint_weight: args.spatial_joint_weight.unwrap_or(0.),
                },
            )?
        } else {
            train_spatial_stroke_net(views, &config, args.spatial_initial.as_deref(), &checkpoint)?
        };
        write_json(
            &checkpoint.with_extension("train.json"),
            &json!({"metrics":train_metrics,"seconds":started.elapsed().as_secs_f64()}),
        )?;
        for (split, cases) in [("validation", &validation), ("test", &test)] {
            let metrics = evaluate(cases, &checkpoint, &args.device, DecodeMode::Spatial, None)?;
            write_json(&args.out.join(format!("{name}-{split}.json")), &metrics)?;
        }
        return Ok(());
    }
    let warmup = args.out.join("synthetic-warmup.bpk");
    let warmup = if let Some(checkpoint) = args.initial.as_ref() {
        checkpoint
    } else {
        let started = Instant::now();
        let train_metrics = train_stroke_samples(&views[..2], &config, None, &warmup)?;
        write_json(
            &warmup.with_extension("train.json"),
            &json!({"metrics":train_metrics,"seconds":started.elapsed().as_secs_f64()}),
        )?;
        &warmup
    };
    let config = TrainConfig {
        epochs: args.continuation_epochs,
        seed: 134,
        learning_rate: 5e-4,
        ..config
    };
    let ordinary = StrokeTrainingOptions::default();
    let experiments = if let Some(jitter) = args.history_jitter {
        vec![(
            "mixed-jitter",
            views.as_slice(),
            StrokeTrainingOptions {
                history_jitter: jitter,
                ..ordinary
            },
        )]
    } else if let Some(weight) = args.pair_weight {
        vec![(
            "mixed-paired",
            views.as_slice(),
            StrokeTrainingOptions {
                pair_weight: weight,
                ..ordinary
            },
        )]
    } else if args.parallel_queries {
        vec![(
            "mixed-queries",
            views.as_slice(),
            StrokeTrainingOptions {
                parallel_queries: true,
                ..ordinary
            },
        )]
    } else {
        vec![
            ("synthetic", &views[..2], ordinary),
            ("mixed", views.as_slice(), ordinary),
        ]
    };
    for (name, views, options) in experiments.iter().copied() {
        eprintln!("Continuation {name}");
        let checkpoint = args.out.join(format!("{name}.bpk"));
        let started = Instant::now();
        let train_metrics =
            train_stroke_samples_with_options(views, &config, Some(warmup), &checkpoint, options)?;
        write_json(
            &checkpoint.with_extension("train.json"),
            &json!({"metrics":train_metrics,"seconds":started.elapsed().as_secs_f64(),
                "history_jitter":options.history_jitter,"pair_weight":options.pair_weight,
                "parallel_queries":options.parallel_queries}),
        )?;
        let metrics = evaluate(
            &validation,
            &checkpoint,
            &args.device,
            DecodeMode::sequence(options.parallel_queries),
            None,
        )?;
        write_json(&args.out.join(format!("{name}-validation.json")), &metrics)?;
        eprintln!("Completed {name} validation");
    }
    for (name, _, options) in experiments {
        let checkpoint = args.out.join(format!("{name}.bpk"));
        let metrics = evaluate(
            &test,
            &checkpoint,
            &args.device,
            DecodeMode::sequence(options.parallel_queries),
            None,
        )?;
        write_json(&args.out.join(format!("{name}-test.json")), &metrics)?;
        eprintln!("Completed {name} test");
    }
    Ok(())
}
