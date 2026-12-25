//! Measure compiled glyphs with the Mincho audit's rasterizer. Without a pairing
//! file, require a GJ-only proof and derive its identities from acgjm.
//! The output is a supplement to the immutable static fit/gap archive.
use clap::Parser;
use kurbo::{Affine, Shape};
use moji_kage_eval::{RefFont, audit::compare_mincho_masks, raster::rasterize_kage_path};
use rayon::prelude::*;
use serde::Deserialize;
use serde_json::json;
use skrifa::GlyphId;
use std::{fs, path::PathBuf};

const SIDE: usize = 128;
const COLS: usize = 4;
const PER_SHEET: usize = 32;

#[derive(Parser)]
struct Args {
    #[arg(long, alias = "acgjm")]
    reference: PathBuf,
    /// Single compiled font face.
    #[arg(long)]
    proof: PathBuf,
    #[arg(long)]
    out: PathBuf,
    /// Map reference and proof glyph IDs explicitly, e.g. for UVS alternates.
    #[arg(long)]
    pairs: Option<PathBuf>,
    /// Compute metrics without saving raster images.
    #[arg(long)]
    no_sheets: bool,
}

#[derive(Deserialize)]
struct Pair {
    cp: String,
    id: String,
    gid: u32,
    generated: u32,
}

fn resolve_gj(reference: &RefFont, proof: &RefFont) -> Result<Vec<Pair>, String> {
    let names = reference.reverse_post_names();
    let mut points: Vec<_> = proof.codepoint_mappings().collect();
    points.sort_by_key(|p| p.0);
    if points.is_empty()
        || points
            .iter()
            .any(|&(cp, _)| !(0x100000..=0x10fffd).contains(&(cp as u32)))
    {
        return Err("expected a nonempty Plane-16 GJ proof".into());
    }
    points
        .into_iter()
        .map(|(cp, glyph)| {
            let label = format!("U+{:X}", cp as u32);
            let reference_gid = reference
                .glyph_id_by_char(cp)
                .ok_or_else(|| format!("unmapped {label}"))?;
            let name = names.get(&reference_gid).ok_or("missing reference name")?;
            if !name.starts_with("gj") {
                return Err(format!("not a GJ character {label}"));
            }
            Ok(Pair {
                cp: label,
                id: name.clone(),
                gid: reference_gid.to_u32(),
                generated: glyph.to_u32(),
            })
        })
        .collect()
}

struct Sheet {
    side: usize,
    gray: Vec<u8>,
}

impl Sheet {
    fn new(side: usize) -> Self {
        Self {
            side,
            gray: vec![255; 2 * side * side * PER_SHEET],
        }
    }

    fn pair(&mut self, index: usize, generated: &[u8], reference: &[u8]) {
        let side = self.side;
        let x = 2 * side * (index % COLS);
        let y = side * (index / COLS);
        for (column, mask) in [generated, reference].into_iter().enumerate() {
            for (row, line) in mask.chunks_exact(side).enumerate() {
                let pos = (y + row) * side * COLS * 2 + x + column * side;
                for (dst, &px) in self.gray[pos..pos + side].iter_mut().zip(line) {
                    *dst = 255 - px;
                }
            }
        }
    }

    // Preserve the exact mask used to count counters, even at small sizes.
    fn save(&self, path: PathBuf) -> Result<(), String> {
        let mut bytes = Vec::new();
        let mut encoder = png::Encoder::new(
            &mut bytes,
            (self.side * COLS * 2) as u32,
            (self.side * PER_SHEET / COLS) as u32,
        );
        encoder.set_color(png::ColorType::Grayscale);
        encoder.set_depth(png::BitDepth::Eight);
        encoder.set_compression(png::Compression::Fast);
        {
            let mut writer = encoder.write_header().map_err(|e| e.to_string())?;
            writer
                .write_image_data(&self.gray)
                .map_err(|e| e.to_string())?;
            writer.finish().map_err(|e| e.to_string())?;
        }
        fs::write(path, bytes).map_err(|e| e.to_string())
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let a = Args::parse();
    let reference = RefFont::load(&a.reference, "reference")?;
    let proof = RefFont::load(&a.proof, "proof")?;
    let pairs = if let Some(path) = &a.pairs {
        let records: Vec<Pair> = serde_json::from_slice(&fs::read(path)?)?;
        let names = reference.reverse_post_names();
        let mut seen = std::collections::HashSet::new();
        if records.is_empty()
            || records.iter().any(|r| {
                r.gid == 0
                    || r.generated == 0
                    || r.id.is_empty()
                    || !seen.insert((r.gid, r.generated))
                    || names
                        .get(&GlyphId::new(r.gid))
                        .is_some_and(|s| !s.eq_ignore_ascii_case(&r.id))
            })
        {
            return Err("invalid explicit glyph pairs".into());
        }
        records
    } else {
        resolve_gj(&reference, &proof)?
    };
    let out = a.out;
    fs::create_dir_all(&out)?;
    let chunks = pairs
        .par_chunks(PER_SHEET)
        .enumerate()
        .map(|(sheet, entries)| -> Result<_, String> {
            let mut full = Sheet::new(SIDE);
            let mut small = Sheet::new(24);
            let mut rows = Vec::new();
            for (index, pair) in entries.iter().enumerate() {
                let gid = GlyphId::new(pair.generated);
                let id = GlyphId::new(pair.gid);
                let name = &pair.id;
                let gen_path = proof.extract_kage_outline(gid).map_err(|e| e.to_string())?;
                let ref_path = reference
                    .extract_kage_outline(id)
                    .map_err(|e| e.to_string())?;
                // Noto draws voicing marks on the preceding syllable with a
                // zero advance. Some reference fonts encode the same Unicode
                // character as a full-width spacing mark. Show that syllable's
                // cell and flag the different advances for separate reporting.
                let unlike_marks =
                    (proof.advance_width(gid) == 0) != (reference.advance_width(id) == 0);
                let gen_path = if unlike_marks
                    && proof.advance_width(gid) == 0
                    && gen_path.bounding_box().center().x < 0.0
                {
                    Affine::translate((200.0, 0.0)) * gen_path
                } else {
                    gen_path
                };
                // A combining mark can also straddle the preceding em or baseline.
                // Move the camera, using the same origin for both outlines.
                let bounds = ref_path.bounding_box();
                let preceding = reference.advance_width(id) == 0
                    && (bounds.x0 < 0.0
                        || bounds.y0 < 0.0
                        || bounds.x1 > 200.0
                        || bounds.y1 > 200.0);
                let (gen_path, ref_path) = if preceding {
                    // Some tone marks also sit below the previous baseline.
                    // Keep a common, integral origin and the original scale.
                    let center = bounds.center();
                    let offset =
                        Affine::translate(((100.0 - center.x).round(), (100.0 - center.y).round()));
                    (offset * gen_path, offset * ref_path)
                } else {
                    (gen_path, ref_path)
                };
                let ink = rasterize_kage_path(&gen_path, SIDE as u32);
                let actual = rasterize_kage_path(&ref_path, SIDE as u32);
                let g24 = rasterize_kage_path(&gen_path, 24);
                let r24 = rasterize_kage_path(&ref_path, 24);
                if [&ink, &actual, &g24, &r24]
                    .iter()
                    .any(|m| m.iter().all(|x| *x == 0))
                {
                    return Err(format!("empty audit image for {name}"));
                }
                let fit =
                    compare_mincho_masks(&ink, &actual, &g24, &r24).ok_or("malformed mask")?;
                full.pair(index, &ink, &actual);
                small.pair(index, &g24, &r24);
                let mut row = serde_json::to_value(&fit).map_err(|e| e.to_string())?;
                row["gap_cause"] = json!(fit.gap_cause.as_str());
                if unlike_marks {
                    row["mark_advance_diff"] = json!(true);
                }
                if preceding || unlike_marks {
                    row["preceding_em"] = json!(true);
                }
                rows.push(json!({"id":name,"cp":pair.cp,"gid":id.to_u32(),"fit":row}));
            }
            if !a.no_sheets {
                full.save(out.join(format!("s{sheet:04}.png")))?;
                small.save(out.join(format!("s24_{sheet:04}.png")))?;
            }
            Ok(rows)
        })
        .collect::<Result<Vec<_>, _>>()?;
    let rows: Vec<_> = chunks.into_iter().flatten().collect();
    let data = json!({"tile_size":SIDE,"small_tile_size":24,"cols":COLS,"pairs_per_sheet":PER_SHEET,"rows":rows});
    fs::write(out.join("fit.json"), serde_json::to_vec(&data)?)?;
    println!("Measured {} glyphs", rows.len());
    Ok(())
}
