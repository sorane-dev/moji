use std::collections::{BTreeMap, HashSet};
use std::fs;
use std::path::Path;

use moji_kage_font::glyph_shard::{SHARD_VERSION, ShardGlyph, OutlineCmd, encode_shard, shard_id};
use read_fonts::tables::cmap::CmapSubtable;
use read_fonts::{FileRef, TableProvider};
use serde::Serialize;
use skrifa::instance::{LocationRef, Size};
use skrifa::outline::{DrawSettings, OutlinePen};
use skrifa::{GlyphId, MetadataProvider};

#[derive(Default)]
struct ShardPen(Vec<OutlineCmd>);

fn clamp_i16(v: f32) -> i16 {
    let r = v.round();
    if !r.is_finite() {
        return 0;
    }
    r.clamp(f32::from(i16::MIN), f32::from(i16::MAX)) as i16
}

impl OutlinePen for ShardPen {
    fn move_to(&mut self, x: f32, y: f32) {
        self.0.push(OutlineCmd::MoveTo(clamp_i16(x), clamp_i16(y)));
    }
    fn line_to(&mut self, x: f32, y: f32) {
        self.0.push(OutlineCmd::LineTo(clamp_i16(x), clamp_i16(y)));
    }
    fn quad_to(&mut self, cx0: f32, cy0: f32, x: f32, y: f32) {
        self.0.push(OutlineCmd::QuadTo(
            clamp_i16(cx0),
            clamp_i16(cy0),
            clamp_i16(x),
            clamp_i16(y),
        ));
    }
    fn curve_to(&mut self, cx0: f32, cy0: f32, cx1: f32, cy1: f32, x: f32, y: f32) {
        self.0.push(OutlineCmd::CurveTo(
            clamp_i16(cx0),
            clamp_i16(cy0),
            clamp_i16(cx1),
            clamp_i16(cy1),
            clamp_i16(x),
            clamp_i16(y),
        ));
    }
    fn close(&mut self) {
        self.0.push(OutlineCmd::ClosePath);
    }
}

#[derive(Serialize)]
struct ShardManifest {
    version: u16,
    upem: u16,
    ascender: i16,
    descender: i16,
    total_glyphs: usize,
    shard_count: usize,
    total_bytes: u64,
}

pub fn run_build_glyph_shards(
    otc_path: &Path,
    out_dir: &Path,
) -> Result<(), Box<dyn std::error::Error>> {
    let bytes = fs::read(otc_path)?;
    let file_ref = FileRef::new(&bytes)?;
    let face_count = match &file_ref {
        FileRef::Font(_) => 1u32,
        FileRef::Collection(col) => col.len(),
    };

    let mut seen: HashSet<(u32, u32)> = HashSet::new();
    let mut shards: BTreeMap<u32, Vec<ShardGlyph>> = BTreeMap::new();
    let mut shard_metrics: Option<(u16, i16, i16)> = None;

    for face_idx in 0..face_count {
        let font = match &file_ref {
            FileRef::Font(f) => f.clone(),
            FileRef::Collection(col) => col.get(face_idx)?,
        };
        let upem = font.head()?.units_per_em();
        let hhea = font.hhea()?;
        let ascender = hhea.ascender().to_i16();
        let descender = hhea.descender().to_i16();
        if let Some((prev_upem, _, _)) = shard_metrics {
            if prev_upem != upem {
                return Err(format!(
                    "face {face_idx} units_per_em {upem} does not match expected {prev_upem}"
                )
                .into());
            }
        } else {
            shard_metrics = Some((upem, ascender, descender));
        }

        let charmap = font.charmap();
        let outlines = font.outline_glyphs();
        let metrics = font.glyph_metrics(Size::unscaled(), LocationRef::default());

        let mut push_glyph = |base_cp: u32, vs_cp: u32, gid: GlyphId| {
            if !seen.insert((base_cp, vs_cp)) {
                return;
            }
            let mut pen = ShardPen::default();
            if let Some(outline) = outlines.get(gid) {
                let _ = outline.draw(
                    DrawSettings::unhinted(Size::unscaled(), LocationRef::default()),
                    &mut pen,
                );
            }
            let advance_width = metrics
                .advance_width(gid)
                .unwrap_or(f32::from(upem))
                .round()
                .clamp(0.0, f32::from(u16::MAX)) as u16;
            shards.entry(shard_id(base_cp)).or_default().push(ShardGlyph {
                base_cp,
                vs_cp,
                advance_width,
                commands: pen.0,
            });
        };

        for (cp, gid) in charmap.mappings() {
            push_glyph(cp, 0, gid);
        }

        if let Ok(cmap) = font.cmap() {
            let cmap_data = cmap.offset_data();
            for rec in cmap.encoding_records() {
                let Ok(CmapSubtable::Format14(f14)) = rec.subtable(cmap_data) else {
                    continue;
                };
                for vs_rec in f14.var_selector() {
                    let vs_cp = vs_rec.var_selector().to_u32();
                    if let Some(Ok(default_uvs)) = vs_rec.default_uvs(f14.offset_data()) {
                        for range in default_uvs.ranges() {
                            let start = range.start_unicode_value().to_u32();
                            let count = u32::from(range.additional_count()) + 1;
                            for offset in 0..count {
                                let base_cp = start + offset;
                                if let Some(ch) = char::from_u32(base_cp)
                                    && let Some(gid) = charmap.map(ch)
                                {
                                    push_glyph(base_cp, vs_cp, gid);
                                }
                            }
                        }
                    }
                    if let Some(Ok(non_default_uvs)) = vs_rec.non_default_uvs(f14.offset_data()) {
                        for mapping in non_default_uvs.uvs_mapping() {
                            let base_cp = mapping.unicode_value().to_u32();
                            let gid = GlyphId::new(u32::from(mapping.glyph_id()));
                            push_glyph(base_cp, vs_cp, gid);
                        }
                    }
                }
                break;
            }
        }
    }

    let (upem, ascender, descender) =
        shard_metrics.ok_or("OTC/OTF contains no font faces")?;
    fs::create_dir_all(out_dir)?;

    let mut total_glyphs = 0usize;
    let mut total_bytes = 0u64;
    let shard_count = shards.len();
    for (id, mut entries) in shards {
        total_glyphs += entries.len();
        let encoded = encode_shard(upem, ascender, descender, &mut entries);
        total_bytes += encoded.len() as u64;
        fs::write(out_dir.join(format!("{id:04x}.bin")), &encoded)?;
    }

    let manifest = ShardManifest {
        version: SHARD_VERSION,
        upem,
        ascender,
        descender,
        total_glyphs,
        shard_count,
        total_bytes,
    };
    fs::write(
        out_dir.join("manifest.json"),
        serde_json::to_vec_pretty(&manifest)?,
    )?;

    println!(
        "Wrote {shard_count} glyph shards ({total_glyphs} glyphs, {total_bytes} bytes) to {}",
        out_dir.display()
    );
    Ok(())
}
