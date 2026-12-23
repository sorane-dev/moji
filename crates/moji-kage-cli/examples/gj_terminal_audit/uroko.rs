use super::{Reference, alternatives, nearest_ink_distance_squared, preserves_shape, render};
use moji_kage_engine::{FontStyle, StyleParams};
use moji_kage_eval::metrics::compute_ious;
use moji_kage_eval::raster::rasterize_kage_path;
use moji_kage_format::{
    MemoryGlyphStore,
    doc::{KageEntry, KageGlyph},
};
use rayon::prelude::*;
use serde::Deserialize;
use serde_json::{Value, json};
use std::{fs, fs::File, io::BufWriter, path::Path};

pub(super) fn features(
    glyph: &KageGlyph,
    store: &MemoryGlyphStore,
    params: StyleParams,
    reference: &kurbo::BezPath,
    index: usize,
) -> Value {
    let mut open = glyph.clone();
    let KageEntry::Stroke(stroke) = &mut open.entries[index] else {
        unreachable!("the control selects a direct horizontal stroke");
    };
    stroke.tail -= stroke.tail_shape();
    let start = stroke.points[0];
    let end = *stroke.points.last().unwrap();
    let mut connected = open.clone();
    let KageEntry::Stroke(stroke) = &mut connected.entries[index] else {
        unreachable!();
    };
    stroke.tail += 2;

    let mut others = open.clone();
    others.entries.remove(index);
    let reference_ink = rasterize_kage_path(reference, 128);
    let open_ink = render(&open, store, params, 128);
    let connected_ink = render(&connected, store, params, 128);
    let other_ink = render(&others, store, params, 128);

    let geometry = geometry(start, end, &other_ink);
    let x = (end.x * 0.64).floor() as i32;
    let y = (end.y * 0.64).floor() as i32;

    let mut visual = Vec::new();
    for mask in [&reference_ink, &open_ink, &connected_ink] {
        visual.extend(patch(mask, x, y));
    }
    let differences = open_ink.iter().zip(&connected_ink).zip(&reference_ink);
    let (movement, gain) = differences.fold((0u32, 0i32), |(movement, gain), ((a, b), r)| {
        (
            movement + u32::from(a.abs_diff(*b)),
            gain + i32::from(a.abs_diff(*r)) - i32::from(b.abs_diff(*r)),
        )
    });
    visual.push(movement as f32 / 255.);
    visual.push(gain as f32 / movement.max(1) as f32);

    let target = Reference::Font(reference);
    let distance = nearest_ink_distance_squared(&other_ink, end.x, end.y);
    json!({
        "definition": open.to_kage_string(),
        "original_definition": glyph.to_kage_string(),
        "geometry": geometry,
        "visual": visual,
        "context_0_to_2": distance <= 1.,
        "context_2_to_0": distance >= 16.,
        "structure_0_to_2": preserves_shape(&open, &connected, store, params, target).is_ok(),
        "structure_2_to_0": preserves_shape(&connected, &open, store, params, target).is_ok(),
    })
}

fn geometry(
    start: moji_kage_format::doc::Point,
    end: moji_kage_format::doc::Point,
    other_ink: &[u8],
) -> Vec<f32> {
    let mut result = vec![
        start.x / 200.,
        start.y / 200.,
        end.x / 200.,
        end.y / 200.,
        (end.x - start.x) / 200.,
        (end.y - start.y) / (end.x - start.x),
    ];
    result.extend(patch(
        other_ink,
        (end.x * 0.64).floor() as i32,
        (end.y * 0.64).floor() as i32,
    ));
    result
}

// Each 3×3 cell summarizes local ink around the same KAGE endpoint.
fn patch(mask: &[u8], x: i32, y: i32) -> Vec<f32> {
    let mut pooled = Vec::with_capacity(36);
    for row in -3..3 {
        for column in -3..3 {
            let mut sum = 0u32;
            for dy in 0..3 {
                for dx in 0..3 {
                    let px = x + column * 3 + dx;
                    let py = y + row * 3 + dy;
                    if (0..128).contains(&px) && (0..128).contains(&py) {
                        sum += u32::from(mask[(py * 128 + px) as usize]);
                    }
                }
            }
            pooled.push(sum as f32 / (9. * 255.));
        }
    }
    pooled
}

#[derive(Deserialize)]
struct ModelReport {
    phase: String,
    geometry_model: GeometryModel,
}

#[derive(Deserialize)]
struct GeometryModel {
    weights: Vec<f64>,
    intercept: f64,
    threshold_0_to_2: f64,
    threshold_2_to_0: f64,
}

impl GeometryModel {
    fn probability_connected(&self, geometry: &[f32]) -> f64 {
        let score = self.intercept
            + self
                .weights
                .iter()
                .zip(geometry)
                .map(|(weight, value)| weight * f64::from(*value))
                .sum::<f64>();
        1. / (1. + (-score).exp())
    }
}

pub(super) fn review(
    inputs: &[(String, KageGlyph, kurbo::BezPath, &String)],
    store: &MemoryGlyphStore,
    params: StyleParams,
    model: &Path,
    output: &Path,
    phase: &str,
) -> Result<(), Box<dyn std::error::Error>> {
    let report: ModelReport = serde_json::from_reader(File::open(model)?)?;
    let model = report.geometry_model;
    if phase != report.phase
        || model.weights.len() != 42
        || !model.weights.iter().all(|weight| weight.is_finite())
        || !model.intercept.is_finite()
        || ![model.threshold_0_to_2, model.threshold_2_to_0]
            .iter()
            .all(|value| (0.5..=1.).contains(value))
    {
        return Err("invalid or mismatched uroko model".into());
    }
    let images = output.join("images");
    fs::create_dir_all(&images)?;
    let rows: Result<Vec<_>, String> = inputs
        .par_iter()
        .map(|(id, glyph, reference, strategy)| {
            let mut candidates = Vec::new();
            let mut below_threshold = Vec::new();
            let mut eligible = 0;
            for (index, entry) in glyph.entries.iter().enumerate() {
                let KageEntry::Stroke(stroke) = entry else {
                    continue;
                };
                if !alternatives(stroke).is_some_and(|(kind, codes)| {
                    kind == "uroko" && codes.contains(&stroke.tail_shape())
                }) {
                    continue;
                }
                eligible += 1;
                let old = stroke.tail_shape();
                let new = if old == 0 { 2 } else { 0 };
                let start = stroke.points[0];
                let end = *stroke.points.last().unwrap();
                let mut others = glyph.clone();
                others.entries.remove(index);
                let ink = render(&others, store, params, 128);
                let connected = model.probability_connected(&geometry(start, end, &ink));
                let (probability, threshold) = if new == 2 {
                    (connected, model.threshold_0_to_2)
                } else {
                    (1. - connected, model.threshold_2_to_0)
                };
                if probability >= threshold {
                    candidates.push((index, old, new, probability, end));
                } else {
                    below_threshold.push((index, old, new, probability, end));
                }
            }
            let predicted = candidates.len();
            // Sample missed edits from glyphs for which the model recommended
            // no change at all. A rejected recommendation is a separate case.
            if predicted == 0 {
                candidates = below_threshold;
            }
            candidates.sort_by(|a, b| b.3.total_cmp(&a.3));
            let mut rejected = 0;
            for (index, old, new, probability, end) in candidates {
                let mut proposal = glyph.clone();
                let KageEntry::Stroke(stroke) = &mut proposal.entries[index] else {
                    unreachable!();
                };
                stroke.tail = stroke.tail - old + new;
                if preserves_shape(glyph, &proposal, store, params, Reference::Font(reference))
                    .is_err()
                {
                    rejected += 1;
                    continue;
                }
                let original = rasterize_kage_path(reference, 256);
                let before = render(glyph, store, params, 256);
                let after = render(&proposal, store, params, 256);
                if before == after {
                    rejected += 1;
                    continue;
                }
                let mut gothic = params;
                gothic.style = FontStyle::Gothic;
                let gothic_before = render(glyph, store, gothic, 256);
                let gothic_after = render(&proposal, store, gothic, 256);
                for (key, mask) in [
                    ("ref", &original),
                    ("before", &before),
                    ("after", &after),
                    ("gothic-before", &gothic_before),
                    ("gothic-after", &gothic_after),
                ] {
                    let path = images.join(format!("{id}-{key}.png"));
                    write_png(&path, mask).map_err(|err| format!("{}: {err}", path.display()))?;
                }
                let patch_loss = |mask: &[u8]| {
                    mask.iter()
                        .zip(&original)
                        .enumerate()
                        .filter(|(i, _)| {
                            let x = (*i % 256) as f32 + 0.5 - end.x * 1.28;
                            let y = (*i / 256) as f32 + 0.5 - end.y * 1.28;
                            x.abs() <= 16. && y.abs() <= 16.
                        })
                        .map(|(_, (a, b))| u32::from(a.abs_diff(*b)))
                        .sum::<u32>()
                };
                let candidate = json!({
                    "id": id, "strategy": strategy, "stroke": index + 1,
                    "proposed": predicted > 0,
                    "from": old, "to": new, "confidence": probability, "x": end.x, "y": end.y,
                    "before": compute_ious(&before, &original).1,
                    "after": compute_ious(&after, &original).1,
                    "local_delta": f64::from(patch_loss(&before)) / 255.
                        - f64::from(patch_loss(&after)) / 255.,
                });
                return Ok((eligible, predicted, rejected, Some(candidate)));
            }
            Ok((eligible, predicted, rejected, None))
        })
        .collect();
    let rows = rows?;
    let manifest = json!({
        "phase": phase,
        "glyphs": rows.len(),
        "eligible_glyphs": rows.iter().filter(|row| row.0 > 0).count(),
        "predicted_glyphs": rows.iter().filter(|row| row.1 > 0).count(),
        "rejected_before_selection": rows.iter().filter(|row| row.1 > 0).map(|row| row.2).sum::<usize>(),
        "rows": rows.iter().filter(|row| row.1 > 0).filter_map(|row| row.3.as_ref()).collect::<Vec<_>>(),
        "controls": rows.iter().filter(|row| row.1 == 0).filter_map(|row| row.3.as_ref()).collect::<Vec<_>>(),
    });
    serde_json::to_writer(
        BufWriter::new(File::create(output.join("review.json"))?),
        &manifest,
    )?;
    Ok(())
}

fn write_png(path: &Path, ink: &[u8]) -> Result<(), png::EncodingError> {
    let mut png = png::Encoder::new(BufWriter::new(File::create(path)?), 256, 256);
    png.set_color(png::ColorType::Grayscale);
    png.set_depth(png::BitDepth::Eight);
    let grayscale: Vec<_> = ink.iter().map(|&value| 255 - value).collect();
    png.write_header()?.write_image_data(&grayscale)
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_format::doc::parse_kage_doc;

    #[test]
    fn changing_the_input_label_does_not_change_the_model_features() {
        let open = parse_kage_doc("1:0:0:30:50:150:50$1:0:0:150:30:150:110").unwrap();
        let connected = parse_kage_doc("1:0:2:30:50:150:50$1:0:0:150:30:150:110").unwrap();
        let mut reference = kurbo::BezPath::new();
        reference.move_to((30., 47.));
        reference.line_to((150., 47.));
        reference.line_to((150., 53.));
        reference.line_to((30., 53.));
        reference.close_path();
        let store = MemoryGlyphStore::new();
        let params = StyleParams::mincho();
        let open_features = features(&open, &store, params, &reference, 0);
        let connected_features = features(&connected, &store, params, &reference, 0);
        for key in [
            "definition",
            "geometry",
            "visual",
            "structure_0_to_2",
            "structure_2_to_0",
        ] {
            assert_eq!(open_features[key], connected_features[key], "{key}");
        }
        assert_ne!(
            open_features["original_definition"],
            connected_features["original_definition"]
        );
    }
}
