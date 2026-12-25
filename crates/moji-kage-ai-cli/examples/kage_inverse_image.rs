//! Decode a glyph image with one of the offline MJ inverse experiment checkpoints.
#[path = "mj_inverse/ink.rs"]
mod ink;

use clap::{Parser, ValueEnum};
use image::{
    GrayImage, ImageReader, Luma,
    imageops::{FilterType, overlay, resize},
};
use ink::{SIZE, normalize_ink};
use moji_glyph_io::extract_features_from_ink;
use moji_kage_ai::neural::{
    KageStrokeNet, MAX_STROKE_STEPS, load_module_bpk, resolve_burn_device,
    spatial_strokes::SpatialStrokeNet,
};
use moji_kage_format::doc::parse_kage_doc;
use serde::Deserialize;
use std::{collections::BTreeMap, fs::File, path::PathBuf};

#[derive(ValueEnum, Clone, Copy)]
enum Mode {
    Greedy,
    Queries,
    Spatial,
    Program,
}

#[derive(Parser)]
struct Args {
    /// Anti-aliased black glyph on a white or transparent background.
    #[arg(long)]
    image: PathBuf,
    #[arg(long)]
    checkpoint: PathBuf,
    #[arg(long, value_enum, default_value = "spatial")]
    mode: Mode,
    /// Component vocabulary and dependency JSON from program training.
    #[arg(long)]
    vocabulary: Option<PathBuf>,
    #[arg(long, default_value = "flex")]
    device: String,
}

#[derive(Default, Deserialize)]
struct Vocabulary {
    components: Vec<String>,
    dependencies: BTreeMap<String, String>,
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args = Args::parse();
    let device = resolve_burn_device(&args.device);
    let image = ImageReader::open(&args.image)?
        .with_guessed_format()?
        .decode()?
        .to_rgba8();
    let (w, h) = image.dimensions();
    let alpha = GrayImage::from_fn(w, h, |x, y| {
        let [r, g, b, a] = image.get_pixel(x, y).0.map(u32::from);
        let gray = (54 * r + 183 * g + 19 * b) / 256;
        Luma([((255 - gray) * a / 255) as u8])
    });
    let scale = f64::from(SIZE) / f64::from(w.max(h));
    let size = |n: u32| ((f64::from(n) * scale).round() as u32).clamp(1, SIZE);
    let resized = resize(&alpha, size(w), size(h), FilterType::Triangle);
    let mut square = GrayImage::new(SIZE, SIZE);
    overlay(
        &mut square,
        &resized,
        i64::from((SIZE - size(w)) / 2),
        i64::from((SIZE - size(h)) / 2),
    );
    let ink = normalize_ink(square.as_raw()).ok_or("image has no visible glyph")?;
    let floats: Vec<_> = ink.iter().map(|&pixel| f32::from(pixel) / 255.).collect();
    let features = extract_features_from_ink(&floats, SIZE);
    let inputs = [&features];
    let mut vocabulary = Vocabulary::default();
    let decoded = match args.mode {
        Mode::Greedy | Mode::Queries => {
            let mut model = KageStrokeNet::new(&device);
            load_module_bpk(&mut model, &args.checkpoint)?;
            if matches!(args.mode, Mode::Greedy) {
                model.decode_kage_batch(&inputs, MAX_STROKE_STEPS - 1, &device)
            } else {
                model.decode_kage_queries(&inputs, &device)
            }
        }
        Mode::Spatial | Mode::Program => {
            if matches!(args.mode, Mode::Program) {
                let path = args.vocabulary.ok_or("program mode needs --vocabulary")?;
                vocabulary = serde_json::from_reader(File::open(path)?)?;
                if vocabulary.components.is_empty() {
                    return Err("program vocabulary contains no component classes".into());
                }
            }
            let mut model = SpatialStrokeNet::with_components(&device, vocabulary.components.len());
            load_module_bpk(&mut model, &args.checkpoint)?;
            model.decode_program(&inputs, &vocabulary.components, &device)
        }
    };
    let glyph = &decoded[0];
    if glyph.entries.is_empty() {
        return Err("the model did not decode any valid entries".into());
    }
    let kage = glyph.to_kage_string();
    parse_kage_doc(&kage)?;
    if matches!(args.mode, Mode::Program) {
        println!(
            "{}",
            serde_json::json!({"kage":kage,"dependencies":vocabulary.dependencies})
        );
    } else {
        println!("{kage}");
    }
    Ok(())
}
