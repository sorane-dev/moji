//! Compact binary glyph outline shard format (`MJGS`) and on-the-fly WOFF2 subset builder.
//!
//! Splits a full Pan-CJK font collection (e.g. `BunsenMincho-PanCJK.otc`) into 1,024-codepoint
//! shards keyed by `base_cp >> 10`, allowing Cloudflare Workers to fetch only the tiny shards
//! covering the requested glyphs and emit a spec-compliant WOFF2 subset without loading a 50 MB
//! font file into Worker memory.

use std::collections::{BTreeMap, BTreeSet};

use kurbo::{BezPath, Point};

use crate::FontBuildError;
use crate::builder::{FontBuildOptions, GlyphEntry, IvsMapping, build_otf};
use crate::cff::CffKeying;
use crate::cff_hint::CffHinting;
use crate::gpos::GposSpec;
use crate::metrics::FontMetrics;
use crate::tt_hint::TrueTypeHinting;
use crate::woff2::pack_woff2_uncompressed;

pub const SHARD_MAGIC: &[u8; 4] = b"MJGS";
pub const SHARD_VERSION: u16 = 1;
pub const SHARD_SHIFT: u32 = 10;

const HEADER_LEN: usize = 16;
const DIR_ENTRY_LEN: usize = 20;

const CMD_MOVE_TO: u8 = 0x01;
const CMD_LINE_TO: u8 = 0x02;
const CMD_QUAD_TO: u8 = 0x03;
const CMD_CURVE_TO: u8 = 0x04;
const CMD_CLOSE_PATH: u8 = 0x05;

/// Computes the shard ID for a Unicode scalar codepoint (`base_cp >> 10`).
#[inline]
pub const fn shard_id(base_cp: u32) -> u32 {
    base_cp >> SHARD_SHIFT
}

/// Compact EM-space (y-up, `i16`) outline command.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum OutlineCmd {
    MoveTo(i16, i16),
    LineTo(i16, i16),
    QuadTo(i16, i16, i16, i16),
    CurveTo(i16, i16, i16, i16, i16, i16),
    ClosePath,
}

/// A single encoded glyph entry inside a shard.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ShardGlyph {
    pub base_cp: u32,
    /// Variation selector codepoint (`0` for plain scalar; `0xFE00..=0xFE0F` or `0xE0100..=0xE01EF` for SVS/IVS).
    pub vs_cp: u32,
    pub advance_width: u16,
    pub commands: Vec<OutlineCmd>,
}

fn push_i16(out: &mut Vec<u8>, v: i16) {
    out.extend_from_slice(&v.to_le_bytes());
}

fn read_u16(data: &[u8], off: usize) -> Result<u16, FontBuildError> {
    let bytes: [u8; 2] = data
        .get(off..off + 2)
        .and_then(|s| s.try_into().ok())
        .ok_or_else(|| FontBuildError::Build("truncated MJGS shard (u16)".into()))?;
    Ok(u16::from_le_bytes(bytes))
}

fn read_i16(data: &[u8], off: usize) -> Result<i16, FontBuildError> {
    Ok(read_u16(data, off)? as i16)
}

fn read_u32(data: &[u8], off: usize) -> Result<u32, FontBuildError> {
    let bytes: [u8; 4] = data
        .get(off..off + 4)
        .and_then(|s| s.try_into().ok())
        .ok_or_else(|| FontBuildError::Build("truncated MJGS shard (u32)".into()))?;
    Ok(u32::from_le_bytes(bytes))
}

fn encode_commands(cmds: &[OutlineCmd], out: &mut Vec<u8>) {
    for &cmd in cmds {
        match cmd {
            OutlineCmd::MoveTo(x, y) => {
                out.push(CMD_MOVE_TO);
                push_i16(out, x);
                push_i16(out, y);
            }
            OutlineCmd::LineTo(x, y) => {
                out.push(CMD_LINE_TO);
                push_i16(out, x);
                push_i16(out, y);
            }
            OutlineCmd::QuadTo(x1, y1, x, y) => {
                out.push(CMD_QUAD_TO);
                push_i16(out, x1);
                push_i16(out, y1);
                push_i16(out, x);
                push_i16(out, y);
            }
            OutlineCmd::CurveTo(x1, y1, x2, y2, x, y) => {
                out.push(CMD_CURVE_TO);
                push_i16(out, x1);
                push_i16(out, y1);
                push_i16(out, x2);
                push_i16(out, y2);
                push_i16(out, x);
                push_i16(out, y);
            }
            OutlineCmd::ClosePath => {
                out.push(CMD_CLOSE_PATH);
            }
        }
    }
}

fn decode_commands(payload: &[u8]) -> Result<Vec<OutlineCmd>, FontBuildError> {
    let mut cmds = Vec::new();
    let mut pos = 0usize;
    while pos < payload.len() {
        let op = payload[pos];
        pos += 1;
        match op {
            CMD_MOVE_TO => {
                let x = read_i16(payload, pos)?;
                let y = read_i16(payload, pos + 2)?;
                pos += 4;
                cmds.push(OutlineCmd::MoveTo(x, y));
            }
            CMD_LINE_TO => {
                let x = read_i16(payload, pos)?;
                let y = read_i16(payload, pos + 2)?;
                pos += 4;
                cmds.push(OutlineCmd::LineTo(x, y));
            }
            CMD_QUAD_TO => {
                let x1 = read_i16(payload, pos)?;
                let y1 = read_i16(payload, pos + 2)?;
                let x = read_i16(payload, pos + 4)?;
                let y = read_i16(payload, pos + 6)?;
                pos += 8;
                cmds.push(OutlineCmd::QuadTo(x1, y1, x, y));
            }
            CMD_CURVE_TO => {
                let x1 = read_i16(payload, pos)?;
                let y1 = read_i16(payload, pos + 2)?;
                let x2 = read_i16(payload, pos + 4)?;
                let y2 = read_i16(payload, pos + 6)?;
                let x = read_i16(payload, pos + 8)?;
                let y = read_i16(payload, pos + 10)?;
                pos += 12;
                cmds.push(OutlineCmd::CurveTo(x1, y1, x2, y2, x, y));
            }
            CMD_CLOSE_PATH => {
                cmds.push(OutlineCmd::ClosePath);
            }
            other => {
                return Err(FontBuildError::Build(format!(
                    "unknown MJGS outline command: 0x{other:02x}"
                )));
            }
        }
    }
    Ok(cmds)
}

/// Encodes glyph entries into a binary `MJGS` shard, sorted and deduplicated by `(base_cp, vs_cp)`.
pub fn encode_shard(upem: u16, ascender: i16, descender: i16, entries: &mut [ShardGlyph]) -> Vec<u8> {
    entries.sort_by_key(|g| (g.base_cp, g.vs_cp));
    let mut unique: Vec<&ShardGlyph> = Vec::with_capacity(entries.len());
    for g in entries.iter() {
        if let Some(last) = unique.last()
            && last.base_cp == g.base_cp
            && last.vs_cp == g.vs_cp
        {
            continue;
        }
        unique.push(g);
    }

    let dir_bytes = unique.len() * DIR_ENTRY_LEN;
    let payload_base = HEADER_LEN + dir_bytes;
    let mut payload = Vec::new();
    let mut out = Vec::with_capacity(payload_base + unique.len() * 64);

    out.extend_from_slice(SHARD_MAGIC);
    out.extend_from_slice(&SHARD_VERSION.to_le_bytes());
    out.extend_from_slice(&upem.to_le_bytes());
    out.extend_from_slice(&ascender.to_le_bytes());
    out.extend_from_slice(&descender.to_le_bytes());
    out.extend_from_slice(&(unique.len() as u32).to_le_bytes());

    for g in &unique {
        let start = payload.len();
        encode_commands(&g.commands, &mut payload);
        let len = payload.len() - start;
        out.extend_from_slice(&g.base_cp.to_le_bytes());
        out.extend_from_slice(&g.vs_cp.to_le_bytes());
        out.extend_from_slice(&g.advance_width.to_le_bytes());
        out.extend_from_slice(&0u16.to_le_bytes()); // flags
        out.extend_from_slice(&((payload_base + start) as u32).to_le_bytes());
        out.extend_from_slice(&(len as u32).to_le_bytes());
    }
    out.extend_from_slice(&payload);
    out
}

/// Parses the 16-byte `MJGS` shard header, returning `(upem, ascender, descender, entry_count)`.
pub fn parse_shard_header(data: &[u8]) -> Result<(u16, i16, i16, u32), FontBuildError> {
    if data.len() < HEADER_LEN {
        return Err(FontBuildError::Build("MJGS shard shorter than header".into()));
    }
    if &data[0..4] != SHARD_MAGIC {
        return Err(FontBuildError::Build("invalid MJGS shard magic".into()));
    }
    let version = read_u16(data, 4)?;
    if version != SHARD_VERSION {
        return Err(FontBuildError::Build(format!(
            "unsupported MJGS shard version: {version}"
        )));
    }
    let upem = read_u16(data, 6)?;
    let ascender = read_i16(data, 8)?;
    let descender = read_i16(data, 10)?;
    let count = read_u32(data, 12)?;
    let expected_min = HEADER_LEN
        .checked_add((count as usize).checked_mul(DIR_ENTRY_LEN).ok_or_else(|| {
            FontBuildError::Build("MJGS directory size overflow".into())
        })?)
        .ok_or_else(|| FontBuildError::Build("MJGS header+directory overflow".into()))?;
    if data.len() < expected_min {
        return Err(FontBuildError::Build("MJGS shard truncated directory".into()));
    }
    Ok((upem, ascender, descender, count))
}

/// Looks up `(base_cp, vs_cp)` in an `MJGS` shard via binary search, decoding only the matched glyph.
pub fn lookup_shard(
    data: &[u8],
    base_cp: u32,
    vs_cp: u32,
) -> Result<Option<ShardGlyph>, FontBuildError> {
    let (_, _, _, count) = parse_shard_header(data)?;
    let mut lo = 0usize;
    let mut hi = count as usize;
    while lo < hi {
        let mid = lo + (hi - lo) / 2;
        let off = HEADER_LEN + mid * DIR_ENTRY_LEN;
        let entry_base = read_u32(data, off)?;
        let entry_vs = read_u32(data, off + 4)?;
        match (entry_base, entry_vs).cmp(&(base_cp, vs_cp)) {
            std::cmp::Ordering::Less => lo = mid + 1,
            std::cmp::Ordering::Greater => hi = mid,
            std::cmp::Ordering::Equal => {
                let advance_width = read_u16(data, off + 8)?;
                let payload_off = read_u32(data, off + 12)? as usize;
                let payload_len = read_u32(data, off + 16)? as usize;
                let end = payload_off
                    .checked_add(payload_len)
                    .ok_or_else(|| FontBuildError::Build("MJGS payload offset overflow".into()))?;
                let payload = data
                    .get(payload_off..end)
                    .ok_or_else(|| FontBuildError::Build("MJGS payload out of bounds".into()))?;
                let commands = decode_commands(payload)?;
                return Ok(Some(ShardGlyph {
                    base_cp,
                    vs_cp,
                    advance_width,
                    commands,
                }));
            }
        }
    }
    Ok(None)
}

/// Converts EM-space (y-up) glyph commands back into KAGE-space (y-down `[0, 200]`) `BezPath`.
///
/// Reverses subpath winding so that `cff::quantize_em_contours` (which flips Y and reverses
/// winding back) reproduces the original PostScript CCW outer / CW hole contour orientation.
pub fn shard_glyph_to_kage_bezpath(glyph: &ShardGlyph, upem: u16, ascender: i16) -> BezPath {
    let upem_f = f64::from(upem.max(1));
    let asc_f = f64::from(ascender);
    let to_kage = |x: i16, y: i16| {
        Point::new(
            f64::from(x) * 200.0 / upem_f,
            (asc_f - f64::from(y)) * 200.0 / upem_f,
        )
    };
    let mut path = BezPath::new();
    for &cmd in &glyph.commands {
        match cmd {
            OutlineCmd::MoveTo(x, y) => path.move_to(to_kage(x, y)),
            OutlineCmd::LineTo(x, y) => path.line_to(to_kage(x, y)),
            OutlineCmd::QuadTo(x1, y1, x, y) => path.quad_to(to_kage(x1, y1), to_kage(x, y)),
            OutlineCmd::CurveTo(x1, y1, x2, y2, x, y) => {
                path.curve_to(to_kage(x1, y1), to_kage(x2, y2), to_kage(x, y));
            }
            OutlineCmd::ClosePath => path.close_path(),
        }
    }
    path.reverse_subpaths()
}

fn subset_font_options(metrics: FontMetrics) -> FontBuildOptions {
    FontBuildOptions {
        family_name: "Bunsen Mincho Subset".to_owned(),
        style_name: "Regular".to_owned(),
        family_name_ja: Some("文選明朝 Subset".to_owned()),
        style_name_ja: None,
        manufacturer: Some("moji".to_owned()),
        designer: None,
        license_url: Some("https://openfontlicense.org".to_owned()),
        version_str: "Version 0.9.0".to_owned(),
        copyright: "Copyright (c) 2026 moji contributors; GlyphWiki Project".to_owned(),
        license_description: "SIL Open Font License 1.1 (no Reserved Font Name); GlyphWiki License"
            .to_owned(),
        metrics,
        weight_class: 400,
        panose: [2, 2, 5, 0, 0, 0, 0, 0, 0, 0],
        font_revision: 0.9,
        quad_tolerance_em: 1.0,
        has_overlaps: false,
        tt_hinting: TrueTypeHinting::None,
        cff_hinting: CffHinting::None,
        cff_keying: CffKeying::Name,
        cff_simplify: false,
        cff_subroutinize: false,
        vertical_substitutions: Vec::new(),
        jp90_substitutions: Vec::new(),
        emit_vorg: false,
        vert_origin_y_overrides: BTreeMap::new(),
        gpos: GposSpec::default(),
    }
}

/// Builds a minimal WOFF2 subset containing only the requested `(base, optional_vs)` glyphs.
///
/// The `resolve` callback takes `(base_cp, vs_cp)` (`vs_cp == 0` for plain scalars) and returns
/// `Some((upem, ascender, ShardGlyph))` when present. Returns `Ok(None)` if no requested glyph
/// resolved.
pub fn build_subset_woff2<F>(
    requests: &[(char, Option<char>)],
    mut resolve: F,
) -> Result<Option<Vec<u8>>, FontBuildError>
where
    F: FnMut(u32, u32) -> Result<Option<(u16, i16, ShardGlyph)>, FontBuildError>,
{
    let mut bases: BTreeSet<char> = BTreeSet::new();
    let mut uvs_pairs: BTreeSet<(char, char)> = BTreeSet::new();
    for &(base, vs) in requests {
        bases.insert(base);
        if let Some(sel) = vs {
            uvs_pairs.insert((base, sel));
        }
    }

    let mut entries: Vec<GlyphEntry> = Vec::new();
    let mut base_glyph_names: BTreeMap<char, String> = BTreeMap::new();
    let mut ivs_mappings: Vec<IvsMapping> = Vec::new();
    let mut target_metrics: Option<FontMetrics> = None;

    for &base in &bases {
        if let Some((upem, ascender, glyph)) = resolve(base as u32, 0)? {
            let m = target_metrics.get_or_insert_with(|| {
                let mut fm = FontMetrics::cff_default();
                fm.units_per_em = upem;
                fm.ascender = ascender;
                fm.descender = ascender.saturating_sub(upem as i16);
                fm.default_advance_width = upem;
                fm.default_advance_height = upem;
                fm
            });
            let path = shard_glyph_to_kage_bezpath(&glyph, upem, ascender);
            let name = format!("u{:04X}", base as u32);
            let adv = scale_advance(glyph.advance_width, upem, m.units_per_em);
            base_glyph_names.insert(base, name.clone());
            entries.push(GlyphEntry {
                name,
                path,
                codepoints: vec![base],
                advance_width: Some(adv),
                advance_height: None,
                has_overlaps: Some(false),
            });
        }
    }

    for &(base, sel) in &uvs_pairs {
        if !base_glyph_names.contains_key(&base) {
            continue;
        }
        if let Some((upem, ascender, glyph)) = resolve(base as u32, sel as u32)? {
            let m = target_metrics.as_ref().expect("base metrics initialized");
            let path = shard_glyph_to_kage_bezpath(&glyph, upem, ascender);
            let name = format!("u{:04X}_v{:04X}", base as u32, sel as u32);
            let adv = scale_advance(glyph.advance_width, upem, m.units_per_em);
            entries.push(GlyphEntry {
                name: name.clone(),
                path,
                codepoints: Vec::new(),
                advance_width: Some(adv),
                advance_height: None,
                has_overlaps: Some(false),
            });
            ivs_mappings.push(IvsMapping {
                base,
                selector: sel,
                glyph_name: name,
            });
        } else if let Some(base_name) = base_glyph_names.get(&base) {
            ivs_mappings.push(IvsMapping {
                base,
                selector: sel,
                glyph_name: base_name.clone(),
            });
        }
    }

    if entries.is_empty() {
        return Ok(None);
    }
    let metrics = target_metrics.unwrap_or_else(FontMetrics::cff_default);
    let opts = subset_font_options(metrics);
    let otf = build_otf(&entries, &ivs_mappings, &opts)?;
    let woff2 = pack_woff2_uncompressed(&otf)?;
    Ok(Some(woff2))
}

fn scale_advance(adv: u16, src_upem: u16, dst_upem: u16) -> u16 {
    if src_upem == dst_upem || src_upem == 0 {
        return adv;
    }
    ((u32::from(adv) * u32::from(dst_upem)) / u32::from(src_upem)).min(u32::from(u16::MAX)) as u16
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::woff2::unpack_woff2_with_decompressor;
    use kurbo::BezPath;
    use read_fonts::{FileRef, FontRef};
    use skrifa::MetadataProvider;
    use skrifa::instance::{LocationRef, Size};
    use skrifa::outline::{DrawSettings, OutlinePen};

    #[derive(Default)]
    struct TestPen(Vec<OutlineCmd>);

    impl OutlinePen for TestPen {
        fn move_to(&mut self, x: f32, y: f32) {
            self.0.push(OutlineCmd::MoveTo(x.round() as i16, y.round() as i16));
        }
        fn line_to(&mut self, x: f32, y: f32) {
            self.0.push(OutlineCmd::LineTo(x.round() as i16, y.round() as i16));
        }
        fn quad_to(&mut self, cx0: f32, cy0: f32, x: f32, y: f32) {
            self.0.push(OutlineCmd::QuadTo(
                cx0.round() as i16,
                cy0.round() as i16,
                x.round() as i16,
                y.round() as i16,
            ));
        }
        fn curve_to(&mut self, cx0: f32, cy0: f32, cx1: f32, cy1: f32, x: f32, y: f32) {
            self.0.push(OutlineCmd::CurveTo(
                cx0.round() as i16,
                cy0.round() as i16,
                cx1.round() as i16,
                cy1.round() as i16,
                x.round() as i16,
                y.round() as i16,
            ));
        }
        fn close(&mut self) {
            self.0.push(OutlineCmd::ClosePath);
        }
    }

    fn rect_kage(x0: f64, y0: f64, x1: f64, y1: f64) -> BezPath {
        let mut p = BezPath::new();
        p.move_to((x0, y0));
        p.line_to((x1, y0));
        p.line_to((x1, y1));
        p.line_to((x0, y1));
        p.close_path();
        p
    }

    fn extract_shard_glyph(font: &FontRef<'_>, gid: skrifa::GlyphId, base_cp: u32, vs_cp: u32) -> ShardGlyph {
        let mut pen = TestPen::default();
        let outlines = font.outline_glyphs();
        outlines
            .get(gid)
            .unwrap()
            .draw(DrawSettings::unhinted(Size::unscaled(), LocationRef::default()), &mut pen)
            .unwrap();
        let metrics = font.glyph_metrics(Size::unscaled(), LocationRef::default());
        let adv = metrics.advance_width(gid).unwrap_or(1000.0).round() as u16;
        ShardGlyph {
            base_cp,
            vs_cp,
            advance_width: adv,
            commands: pen.0,
        }
    }

    fn decode_uncompressed_brotli(stream: &[u8]) -> Vec<u8> {
        struct BitReader<'a> {
            data: &'a [u8],
            pos: usize,
            bit: u8,
        }
        impl<'a> BitReader<'a> {
            fn read_bits(&mut self, n: u8) -> u32 {
                let mut val = 0u32;
                for i in 0..n {
                    let b = (self.data[self.pos] >> self.bit) & 1;
                    val |= u32::from(b) << i;
                    self.bit += 1;
                    if self.bit == 8 {
                        self.bit = 0;
                        self.pos += 1;
                    }
                }
                val
            }
            fn align_byte(&mut self) {
                if self.bit != 0 {
                    self.bit = 0;
                    self.pos += 1;
                }
            }
        }
        let mut br = BitReader {
            data: stream,
            pos: 0,
            bit: 0,
        };
        assert_eq!(br.read_bits(1), 0);
        let mut out = Vec::new();
        loop {
            if br.read_bits(1) == 1 {
                assert_eq!(br.read_bits(1), 1);
                break;
            }
            assert_eq!(br.read_bits(2), 0);
            let mlen = br.read_bits(16) as usize + 1;
            assert_eq!(br.read_bits(1), 1);
            br.align_byte();
            out.extend_from_slice(&br.data[br.pos..br.pos + mlen]);
            br.pos += mlen;
        }
        out
    }

    #[test]
    fn shard_encode_lookup_roundtrip_and_missing() {
        let mut glyphs = vec![
            ShardGlyph {
                base_cp: 0x100000,
                vs_cp: 0,
                advance_width: 1000,
                commands: vec![
                    OutlineCmd::MoveTo(100, 800),
                    OutlineCmd::LineTo(900, 800),
                    OutlineCmd::LineTo(900, 100),
                    OutlineCmd::ClosePath,
                ],
            },
            ShardGlyph {
                base_cp: 0x658E,
                vs_cp: 0,
                advance_width: 1000,
                commands: vec![OutlineCmd::MoveTo(0, 0), OutlineCmd::ClosePath],
            },
        ];
        let bytes = encode_shard(1000, 880, -120, &mut glyphs);
        assert_eq!(parse_shard_header(&bytes).unwrap(), (1000, 880, -120, 2));
        assert_eq!(
            lookup_shard(&bytes, 0x100000, 0).unwrap().unwrap().advance_width,
            1000
        );
        assert!(lookup_shard(&bytes, 0x658E, 0).unwrap().is_some());
        assert!(lookup_shard(&bytes, 0x4E00, 0).unwrap().is_none());
    }

    #[test]
    fn subset_woff2_roundtrips_bmp_pua_and_ivs_with_exact_winding() {
        let sai = '\u{658E}';
        let gj = '\u{100000}';
        let base_ivs = '\u{36A2}';
        let vs = '\u{E0100}';

        // Build a synthetic source OTF matching BunsenMincho CFF coordinates
        let source_entries = vec![
            GlyphEntry {
                name: "sai".into(),
                path: rect_kage(20.0, 20.0, 180.0, 180.0),
                codepoints: vec![sai],
                advance_width: Some(1000),
                advance_height: None,
                has_overlaps: Some(false),
            },
            GlyphEntry {
                name: "gj".into(),
                path: rect_kage(30.0, 40.0, 170.0, 160.0),
                codepoints: vec![gj],
                advance_width: Some(1000),
                advance_height: None,
                has_overlaps: Some(false),
            },
            GlyphEntry {
                name: "ivs_base".into(),
                path: rect_kage(10.0, 10.0, 190.0, 190.0),
                codepoints: vec![base_ivs],
                advance_width: Some(1000),
                advance_height: None,
                has_overlaps: Some(false),
            },
            GlyphEntry {
                name: "ivs_var".into(),
                path: rect_kage(50.0, 50.0, 150.0, 150.0),
                codepoints: vec![],
                advance_width: Some(1000),
                advance_height: None,
                has_overlaps: Some(false),
            },
        ];
        let ivs = vec![IvsMapping {
            base: base_ivs,
            selector: vs,
            glyph_name: "ivs_var".into(),
        }];
        let src_otf = build_otf(&source_entries, &ivs, &subset_font_options(FontMetrics::cff_default())).unwrap();
        let src_font = match FileRef::new(&src_otf).unwrap() {
            FileRef::Font(f) => f,
            _ => panic!("expected font"),
        };
        let charmap = src_font.charmap();
        let mut by_shard: BTreeMap<u32, Vec<ShardGlyph>> = BTreeMap::new();
        for ch in [sai, gj, base_ivs] {
            let gid = charmap.map(ch).unwrap();
            by_shard
                .entry(shard_id(ch as u32))
                .or_default()
                .push(extract_shard_glyph(&src_font, gid, ch as u32, 0));
        }
        let ivs_gid = match charmap.map_variant(base_ivs, vs).unwrap() {
            skrifa::charmap::MapVariant::UseDefault => charmap.map(base_ivs).unwrap(),
            skrifa::charmap::MapVariant::Variant(g) => g,
        };
        by_shard
            .entry(shard_id(base_ivs as u32))
            .or_default()
            .push(extract_shard_glyph(&src_font, ivs_gid, base_ivs as u32, vs as u32));

        let encoded: BTreeMap<u32, Vec<u8>> = by_shard
            .into_iter()
            .map(|(id, mut gs)| (id, encode_shard(1000, 880, -120, &mut gs)))
            .collect();

        let requests = vec![(sai, None), (gj, None), (base_ivs, Some(vs))];
        let woff2 = build_subset_woff2(&requests, |b, v| {
            let Some(shard) = encoded.get(&shard_id(b)) else {
                return Ok(None);
            };
            let (upem, asc, _, _) = parse_shard_header(shard)?;
            Ok(lookup_shard(shard, b, v)?.map(|g| (upem, asc, g)))
        })
        .unwrap()
        .expect("subset generated");
        assert_eq!(&woff2[0..4], b"wOF2");

        let unpacked = unpack_woff2_with_decompressor(&woff2, |raw, _| {
            Ok(decode_uncompressed_brotli(raw))
        })
        .unwrap();
        let sub_font = match FileRef::new(&unpacked).unwrap() {
            FileRef::Font(f) => f,
            _ => panic!("expected font"),
        };
        let sub_cmap = sub_font.charmap();
        assert!(sub_cmap.map(sai).is_some());
        assert!(sub_cmap.map(gj).is_some());
        assert!(sub_cmap.map(base_ivs).is_some());
        assert!(sub_cmap.map_variant(base_ivs, vs).is_some());

        // Check bbox parity between original and subsetted GJ glyph
        let orig_gid = src_font.charmap().map(gj).unwrap();
        let sub_gid = sub_cmap.map(gj).unwrap();
        let orig_g = extract_shard_glyph(&src_font, orig_gid, gj as u32, 0);
        let sub_g = extract_shard_glyph(&sub_font, sub_gid, gj as u32, 0);
        assert_eq!(orig_g.advance_width, sub_g.advance_width);
        let bbox = |cmds: &[OutlineCmd]| {
            let (mut x0, mut y0, mut x1, mut y1) = (i16::MAX, i16::MAX, i16::MIN, i16::MIN);
            for c in cmds {
                if let OutlineCmd::MoveTo(x, y) | OutlineCmd::LineTo(x, y) = *c {
                    x0 = x0.min(x);
                    y0 = y0.min(y);
                    x1 = x1.max(x);
                    y1 = y1.max(y);
                }
            }
            (x0, y0, x1, y1)
        };
        assert_eq!(bbox(&orig_g.commands), bbox(&sub_g.commands));
    }
}
