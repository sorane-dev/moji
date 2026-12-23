use super::{Args, Case, DecodeMode, evaluate, write_json};
use moji_kage_ai::neural::{
    TrainConfig,
    spatial_strokes::{SpatialToken, train_spatial_program_net},
};
use moji_kage_format::{
    GlyphStore, MemoryGlyphStore,
    doc::{ComponentRef, KageEntry, KageStroke, Point, expand_doc_glyph, parse_kage_doc},
    load_dump_file,
};
use serde_json::json;
use std::{
    collections::{BTreeMap, BTreeSet},
    time::Instant,
};

struct Group {
    strokes: Vec<KageStroke>,
    component: Option<(ComponentRef, Point)>,
}

pub(super) struct ProgramView<'a> {
    pub store: &'a MemoryGlyphStore,
    pub parts: &'a [String],
    pub expected: &'a BTreeMap<String, Vec<ComponentRef>>,
}

fn group_parts(case: &Case, store: &MemoryGlyphStore) -> Vec<Group> {
    let fallback = || {
        vec![Group {
            strokes: case.samples[0].strokes.clone(),
            component: None,
        }]
    };
    let mut name = case.source.clone();
    for _ in 0..12 {
        let Some(raw) = store.get(&name) else {
            return fallback();
        };
        let Ok(doc) = parse_kage_doc(raw) else {
            return fallback();
        };
        if let [KageEntry::Component(part)] = doc.entries.as_slice()
            && affine(part)
            && [part.x1, part.y1, part.x2, part.y2] == [0., 0., 200., 200.]
        {
            name = part.name.clone();
            continue;
        }
        if doc
            .entries
            .iter()
            .any(|entry| matches!(entry, KageEntry::Transform(_)))
        {
            return fallback();
        }
        let expanded = expand_doc_glyph(&doc, store, 12);
        if expanded.truncated_depth
            || !expanded.missing_refs.is_empty()
            || !expanded.cycle_refs.is_empty()
        {
            return fallback();
        }
        let mut groups: Vec<_> = doc
            .entries
            .iter()
            .map(|_| Group {
                strokes: Vec::new(),
                component: None,
            })
            .collect();
        for (stroke, &index) in expanded.strokes.iter().zip(&expanded.source_entry_indices) {
            let Some(stroke) = KageStroke::try_from_expanded_stroke(stroke) else {
                return fallback();
            };
            groups[index].strokes.push(stroke);
        }
        for (entry, group) in doc.entries.iter().zip(&mut groups) {
            if let KageEntry::Component(part) = entry
                && affine(part)
                && group.strokes.len() >= 2
            {
                let [x0, y0, x1, y1] = group.strokes.iter().flat_map(|stroke| &stroke.points).fold(
                    [
                        f32::INFINITY,
                        f32::INFINITY,
                        f32::NEG_INFINITY,
                        f32::NEG_INFINITY,
                    ],
                    |[x0, y0, x1, y1], point| {
                        [
                            x0.min(point.x),
                            y0.min(point.y),
                            x1.max(point.x),
                            y1.max(point.y),
                        ]
                    },
                );
                group.component =
                    Some((part.clone(), Point::new((x0 + x1) * 0.5, (y0 + y1) * 0.5)));
            }
        }
        return groups;
    }
    fallback()
}

fn affine(part: &ComponentRef) -> bool {
    part.a1 == 0
        && part.a2 == 0
        && part.stretch.is_none()
        && 0. <= part.x1
        && part.x1 + 1. <= part.x2
        && part.x2 <= 200.
        && 0. <= part.y1
        && part.y1 + 1. <= part.y2
        && part.y2 <= 200.
}

fn dependencies(parts: &[String], store: &MemoryGlyphStore) -> BTreeMap<String, String> {
    let mut pending = parts.to_vec();
    let mut found = BTreeMap::new();
    while let Some(name) = pending.pop() {
        if found.contains_key(&name) {
            continue;
        }
        let Some(raw) = store.get(&name) else {
            continue;
        };
        if let Ok(doc) = parse_kage_doc(raw) {
            pending.extend(doc.entries.into_iter().filter_map(|entry| match entry {
                KageEntry::Component(part) => Some(part.name),
                _ => None,
            }));
        }
        found.insert(name, raw.to_owned());
    }
    found
}

pub(super) fn boxed_iou(a: &ComponentRef, b: &ComponentRef) -> f32 {
    let overlap =
        (a.x2.min(b.x2) - a.x1.max(b.x1)).max(0.) * (a.y2.min(b.y2) - a.y1.max(b.y1)).max(0.);
    let area = |r: &ComponentRef| (r.x2 - r.x1) * (r.y2 - r.y1);
    overlap / (area(a) + area(b) - overlap).max(1e-6)
}

pub(super) fn run(
    args: &Args,
    train: &[Case],
    validation: &[Case],
    test: &[Case],
) -> Result<(), Box<dyn std::error::Error>> {
    let store = load_dump_file(&args.dump)?;
    let groups: Vec<_> = train.iter().map(|case| group_parts(case, &store)).collect();
    let mut frequencies: BTreeMap<String, usize> = BTreeMap::new();
    for groups in &groups {
        let unique: BTreeSet<_> = groups
            .iter()
            .filter_map(|group| group.component.as_ref())
            .map(|(part, _)| &part.name)
            .collect();
        for name in unique {
            *frequencies.entry(name.to_owned()).or_default() += 1;
        }
    }
    let mut ranks: Vec<_> = frequencies
        .into_iter()
        .filter(|(_, count)| *count >= 10)
        .collect();
    ranks.sort_by(|a, b| b.1.cmp(&a.1).then_with(|| a.0.cmp(&b.0)));
    let parts: Vec<_> = ranks.into_iter().take(48).map(|(name, _)| name).collect();
    if parts.is_empty() {
        return Err("no frequent named affine components in the training partition".into());
    }
    let by_name: BTreeMap<_, _> = parts
        .iter()
        .enumerate()
        .map(|(id, name)| (name, id))
        .collect();
    let targets: Vec<_> = groups
        .iter()
        .map(|groups| {
            groups
                .iter()
                .flat_map(|group| {
                    if let Some((part, center)) = &group.component
                        && let Some(&class) = by_name.get(&part.name)
                    {
                        return vec![SpatialToken::component(class, part, *center)];
                    }
                    group.strokes.iter().map(SpatialToken::stroke).collect()
                })
                .collect()
        })
        .collect();
    let view_cases: Vec<Vec<_>> = (0..4)
        .map(|i| train.iter().map(|case| &case.samples[i].features).collect())
        .collect();
    write_json(
        &args.out.join("program-vocabulary.json"),
        &json!({"components":parts,"dependencies":dependencies(&parts,&store)}),
    )?;
    eprintln!(
        "Program model with {} learned component classes",
        parts.len()
    );
    let config = TrainConfig {
        epochs: args.warmup_epochs + args.continuation_epochs,
        batch_size: args.batch_size,
        learning_rate: 8e-4,
        max_samples: train.len(),
        device_name: args.device.clone(),
        seed: 133,
        ..Default::default()
    };
    let start = Instant::now();
    let checkpoint = args.out.join("spatial-program.bpk");
    let metrics = train_spatial_program_net(
        &view_cases,
        &targets,
        parts.len(),
        &config,
        None,
        &checkpoint,
        Default::default(),
    )?;
    write_json(
        &checkpoint.with_extension("train.json"),
        &json!({"metrics":metrics,"seconds":start.elapsed().as_secs_f64()}),
    )?;
    for (split, cases) in [("validation", validation), ("test", test)] {
        let expected: BTreeMap<_, _> = cases
            .iter()
            .map(|case| {
                (
                    case.mj.clone(),
                    group_parts(case, &store)
                        .into_iter()
                        .filter_map(|group| group.component.map(|(part, _)| part))
                        .collect(),
                )
            })
            .collect();
        let report = evaluate(
            cases,
            &checkpoint,
            &args.device,
            DecodeMode::Spatial,
            Some(ProgramView {
                store: &store,
                parts: &parts,
                expected: &expected,
            }),
        )?;
        write_json(
            &args.out.join(format!("spatial-program-{split}.json")),
            &report,
        )?;
    }
    Ok(())
}
