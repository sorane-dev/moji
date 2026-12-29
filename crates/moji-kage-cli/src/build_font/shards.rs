use std::collections::{BTreeMap, HashSet};
use std::fs;
use std::path::Path;

use kurbo::{Affine, BezPath, PathEl};
use moji_kage_font::glyph_shard::{OutlineCmd, SHARD_VERSION, ShardGlyph, encode_shard, shard_id};
use read_fonts::tables::cmap::CmapSubtable;
use read_fonts::{FileRef, TableProvider};
use serde::Serialize;
use skrifa::instance::{LocationRef, Size};
use skrifa::outline::{DrawSettings, OutlinePen};
use skrifa::{GlyphId, MetadataProvider};

#[derive(Default)]
struct BezPathPen(BezPath);

impl OutlinePen for BezPathPen {
    fn move_to(&mut self, x: f32, y: f32) {
        self.0.move_to((f64::from(x), f64::from(y)));
    }
    fn line_to(&mut self, x: f32, y: f32) {
        self.0.line_to((f64::from(x), f64::from(y)));
    }
    fn quad_to(&mut self, cx0: f32, cy0: f32, x: f32, y: f32) {
        self.0.quad_to(
            (f64::from(cx0), f64::from(cy0)),
            (f64::from(x), f64::from(y)),
        );
    }
    fn curve_to(&mut self, cx0: f32, cy0: f32, cx1: f32, cy1: f32, x: f32, y: f32) {
        self.0.curve_to(
            (f64::from(cx0), f64::from(cy0)),
            (f64::from(cx1), f64::from(cy1)),
            (f64::from(x), f64::from(y)),
        );
    }
    fn close(&mut self) {
        self.0.close_path();
    }
}

fn clamp_i16(v: f64) -> i16 {
    let r = v.round();
    if !r.is_finite() {
        return 0;
    }
    r.clamp(f64::from(i16::MIN), f64::from(i16::MAX)) as i16
}

fn bezpath_to_shard_commands(path: &BezPath, scale: f64, reverse_winding: bool) -> Vec<OutlineCmd> {
    let mut normalized = path.clone();
    if (scale - 1.0).abs() > f64::EPSILON {
        normalized.apply_affine(Affine::scale(scale));
    }
    if reverse_winding {
        // TrueType `glyf` uses CW outer / CCW hole; MJGS follows PostScript/CFF CCW outer / CW hole.
        normalized = normalized.reverse_subpaths();
    }
    let mut cmds = Vec::with_capacity(normalized.elements().len());
    for el in normalized.elements() {
        match *el {
            PathEl::MoveTo(p) => cmds.push(OutlineCmd::MoveTo(clamp_i16(p.x), clamp_i16(p.y))),
            PathEl::LineTo(p) => cmds.push(OutlineCmd::LineTo(clamp_i16(p.x), clamp_i16(p.y))),
            PathEl::QuadTo(c, p) => cmds.push(OutlineCmd::QuadTo(
                clamp_i16(c.x),
                clamp_i16(c.y),
                clamp_i16(p.x),
                clamp_i16(p.y),
            )),
            PathEl::CurveTo(c1, c2, p) => cmds.push(OutlineCmd::CurveTo(
                clamp_i16(c1.x),
                clamp_i16(c1.y),
                clamp_i16(c2.x),
                clamp_i16(c2.y),
                clamp_i16(p.x),
                clamp_i16(p.y),
            )),
            PathEl::ClosePath => cmds.push(OutlineCmd::ClosePath),
        }
    }
    cmds
}

fn scale_advance(raw_advance: f32, fallback_upem: u16, scale: f64) -> u16 {
    let scaled = f64::from(raw_advance) * scale;
    if !scaled.is_finite() {
        return (f64::from(fallback_upem) * scale)
            .round()
            .clamp(0.0, f64::from(u16::MAX)) as u16;
    }
    scaled.round().clamp(0.0, f64::from(u16::MAX)) as u16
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
        let (target_upem, _, _) = *shard_metrics.get_or_insert((upem, ascender, descender));
        let scale = if upem > 0 && upem != target_upem {
            f64::from(target_upem) / f64::from(upem)
        } else {
            1.0
        };
        let is_truetype = font.glyf().is_ok();

        let charmap = font.charmap();
        let outlines = font.outline_glyphs();
        let metrics = font.glyph_metrics(Size::unscaled(), LocationRef::default());

        let mut push_glyph = |base_cp: u32, vs_cp: u32, gid: GlyphId| {
            if !seen.insert((base_cp, vs_cp)) {
                return;
            }
            let mut pen = BezPathPen::default();
            if let Some(outline) = outlines.get(gid) {
                let _ = outline.draw(
                    DrawSettings::unhinted(Size::unscaled(), LocationRef::default()),
                    &mut pen,
                );
            }
            let commands = bezpath_to_shard_commands(&pen.0, scale, is_truetype);
            let raw_adv = metrics.advance_width(gid).unwrap_or(f32::from(upem));
            let advance_width = scale_advance(raw_adv, upem, scale);
            shards.entry(shard_id(base_cp)).or_default().push(ShardGlyph {
                base_cp,
                vs_cp,
                advance_width,
                commands,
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

    let (upem, ascender, descender) = shard_metrics.ok_or("OTC/OTF contains no font faces")?;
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

#[cfg(test)]
mod tests {
    use super::*;
    use kurbo::Shape;

    #[test]
    fn scales_upem_and_advance_consistently() {
        let mut path = BezPath::new();
        path.move_to((400.0, 200.0));
        path.line_to((2000.0, 200.0));
        path.line_to((2000.0, 1800.0));
        path.line_to((400.0, 1800.0));
        path.close_path();

        let cmds = bezpath_to_shard_commands(&path, 0.5, false);
        assert_eq!(
            cmds[0],
            OutlineCmd::MoveTo(200, 100),
            "expected halved start coordinate"
        );
        assert_eq!(
            cmds[2],
            OutlineCmd::LineTo(1000, 900),
            "expected halved opposite coordinate"
        );
        assert_eq!(scale_advance(4096.0, 4096, 0.5), 2048);
    }

    #[test]
    fn reverses_winding_for_truetype_glyf_only() {
        // Positive signed area square in y-up coordinates
        let mut square = BezPath::new();
        square.move_to((0.0, 0.0));
        square.line_to((100.0, 0.0));
        square.line_to((100.0, 100.0));
        square.line_to((0.0, 100.0));
        square.close_path();
        assert!(square.area() > 0.0);

        let to_area = |cmds: &[OutlineCmd]| {
            let mut p = BezPath::new();
            for c in cmds {
                match *c {
                    OutlineCmd::MoveTo(x, y) => p.move_to((f64::from(x), f64::from(y))),
                    OutlineCmd::LineTo(x, y) => p.line_to((f64::from(x), f64::from(y))),
                    OutlineCmd::QuadTo(cx, cy, x, y) => {
                        p.quad_to((f64::from(cx), f64::from(cy)), (f64::from(x), f64::from(y)))
                    }
                    OutlineCmd::CurveTo(c1x, c1y, c2x, c2y, x, y) => p.curve_to(
                        (f64::from(c1x), f64::from(c1y)),
                        (f64::from(c2x), f64::from(c2y)),
                        (f64::from(x), f64::from(y)),
                    ),
                    OutlineCmd::ClosePath => p.close_path(),
                }
            }
            p.area()
        };

        let cff_cmds = bezpath_to_shard_commands(&square, 1.0, false);
        let tt_cmds = bezpath_to_shard_commands(&square, 1.0, true);
        assert!(to_area(&cff_cmds) > 0.0);
        assert!(to_area(&tt_cmds) < 0.0);
    }
}
