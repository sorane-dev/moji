use std::collections::{HashMap, HashSet};

use read_fonts::types::{NameId, Version16Dot16};
use read_fonts::{FontRef, TableProvider};
use serde::Serialize;
use skrifa::MetadataProvider;
use skrifa::charmap::MapVariant;
use skrifa::instance::{LocationRef, Size};
use skrifa::outline::{
    DrawSettings, Engine, HintingInstance, HintingOptions, OutlinePen, SmoothMode,
};

use crate::FontBuildError;
use crate::builder::IvsMapping;

/// CFF hinting diagnostics parsed from `CFF ` Private DICT and Type 2 CharStrings.
#[derive(Debug, Clone, Serialize)]
pub struct CffHintingReport {
    pub language_group: Option<i32>,
    pub blue_values: Vec<i32>,
    pub std_hw: Option<i32>,
    pub std_vw: Option<i32>,
    pub stem_snap_h: Vec<i32>,
    pub stem_snap_v: Vec<i32>,
    pub hinted_glyphs: usize,
    pub total_h_stems: usize,
    pub total_v_stems: usize,
    pub hintmask_glyphs: usize,
    pub cntrmask_glyphs: usize,
}

/// Structural, table, outline, and mapping verification report for a built TTF or OTF font.
#[derive(Debug, Clone, Serialize)]
pub struct FontVerificationReport {
    pub outline_format: String,
    pub num_glyphs: u16,
    pub non_empty_glyphs: usize,
    pub empty_glyphs: usize,
    pub cmap_mappings: usize,
    pub ivs_mappings: usize,
    pub checked_cmap_ok: usize,
    pub checked_cmap_failed: usize,
    pub checked_ivs_ok: usize,
    pub checked_ivs_failed: usize,
    pub outline_draw_errors: usize,
    pub non_finite_coords: usize,
    pub max_points: u16,
    pub max_contours: u16,
    pub max_size_of_instructions: u16,
    pub hinted_draw_errors: usize,
    pub total_contours: usize,
    pub total_commands: usize,
    pub total_cubic_commands: usize,
    pub total_quad_commands: usize,
    pub halfwidth_glyphs: usize,
    pub fullwidth_glyphs: usize,
    pub other_width_glyphs: usize,
    pub units_per_em: u16,
    pub os2_unicode_ranges: [u32; 4],
    pub family_names: Vec<String>,
    pub file_bytes: usize,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub cff_hinting: Option<CffHintingReport>,
}

#[derive(Default)]
struct StatsPen {
    contours: usize,
    commands: usize,
    cubics: usize,
    quads: usize,
    non_finite: usize,
}

impl StatsPen {
    #[inline]
    fn check(&mut self, x: f32, y: f32) {
        if !x.is_finite() || !y.is_finite() {
            self.non_finite += 1;
        }
    }
}

impl OutlinePen for StatsPen {
    fn move_to(&mut self, x: f32, y: f32) {
        self.check(x, y);
        self.contours += 1;
        self.commands += 1;
    }

    fn line_to(&mut self, x: f32, y: f32) {
        self.check(x, y);
        self.commands += 1;
    }

    fn quad_to(&mut self, cx0: f32, cy0: f32, x: f32, y: f32) {
        self.check(cx0, cy0);
        self.check(x, y);
        self.quads += 1;
        self.commands += 1;
    }

    fn curve_to(&mut self, cx0: f32, cy0: f32, cx1: f32, cy1: f32, x: f32, y: f32) {
        self.check(cx0, cy0);
        self.check(cx1, cy1);
        self.check(x, y);
        self.cubics += 1;
        self.commands += 1;
    }

    fn close(&mut self) {
        self.commands += 1;
    }
}

struct GlyphInspectStats {
    non_empty: bool,
    contours: usize,
    commands: usize,
    cubics: usize,
    quads: usize,
    draw_err: bool,
    hinted_draw_err: bool,
    non_finite: usize,
}

fn inspect_glyph(
    outlines: &skrifa::outline::OutlineGlyphCollection<'_>,
    hinter: Option<&HintingInstance>,
    gid_u16: u16,
) -> GlyphInspectStats {
    let gid = skrifa::GlyphId::new(u32::from(gid_u16));
    let Some(og) = outlines.get(gid) else {
        return GlyphInspectStats {
            non_empty: false,
            contours: 0,
            commands: 0,
            cubics: 0,
            quads: 0,
            draw_err: false,
            hinted_draw_err: false,
            non_finite: 0,
        };
    };
    let mut pen = StatsPen::default();
    let draw_err = og
        .draw(
            DrawSettings::unhinted(Size::unscaled(), LocationRef::default()),
            &mut pen,
        )
        .is_err();
    let mut non_finite = pen.non_finite;
    let hinted_draw_err = if let Some(h) = hinter {
        let mut hpen = StatsPen::default();
        let herr = og.draw(DrawSettings::hinted(h, false), &mut hpen).is_err();
        non_finite += hpen.non_finite;
        herr
    } else {
        false
    };
    GlyphInspectStats {
        non_empty: pen.contours > 0,
        contours: pen.contours,
        commands: pen.commands,
        cubics: pen.cubics,
        quads: pen.quads,
        draw_err,
        hinted_draw_err,
        non_finite,
    }
}

/// Validate SFNT tables (either `glyf` TTF or `CFF ` OTF), every glyph outline via `skrifa`,
/// and expected `cmap`/IVS mappings.
pub fn verify_font(
    font_bytes: &[u8],
    expected_cmap: &[(char, &str)],
    expected_ivs: &[IvsMapping],
) -> Result<FontVerificationReport, FontBuildError> {
    let font =
        FontRef::new(font_bytes).map_err(|e| FontBuildError::Build(format!("FontRef: {e}")))?;
    let head = font
        .head()
        .map_err(|e| FontBuildError::Build(format!("head table: {e}")))?;
    let _hhea = font
        .hhea()
        .map_err(|e| FontBuildError::Build(format!("hhea table: {e}")))?;
    let maxp = font
        .maxp()
        .map_err(|e| FontBuildError::Build(format!("maxp table: {e}")))?;
    let os2 = font
        .os2()
        .map_err(|e| FontBuildError::Build(format!("OS/2 table: {e}")))?;
    let _hmtx = font
        .hmtx()
        .map_err(|e| FontBuildError::Build(format!("hmtx table: {e}")))?;
    let _vhea = font
        .vhea()
        .map_err(|e| FontBuildError::Build(format!("vhea table: {e}")))?;
    let _vmtx = font
        .vmtx()
        .map_err(|e| FontBuildError::Build(format!("vmtx table: {e}")))?;
    let post = font
        .post()
        .map_err(|e| FontBuildError::Build(format!("post table: {e}")))?;
    let name_tbl = font
        .name()
        .map_err(|e| FontBuildError::Build(format!("name table: {e}")))?;

    let is_cff = font.cff().is_ok();
    let outline_format = if is_cff {
        if post.version() != Version16Dot16::VERSION_3_0 {
            return Err(FontBuildError::Build(format!(
                "CFF font expects post version 3.0, found {:?}",
                post.version()
            )));
        }
        if maxp.version() != Version16Dot16::VERSION_0_5 {
            return Err(FontBuildError::Build(format!(
                "CFF font expects maxp version 0.5, found {:?}",
                maxp.version()
            )));
        }
        "cff".to_string()
    } else {
        let _glyf = font
            .glyf()
            .map_err(|e| FontBuildError::Build(format!("glyf table: {e}")))?;
        let _loca = font
            .loca(None)
            .map_err(|e| FontBuildError::Build(format!("loca table: {e}")))?;
        "glyf".to_string()
    };

    let num_glyphs = maxp.num_glyphs();
    let units_per_em = head.units_per_em();
    let os2_unicode_ranges = [
        os2.ul_unicode_range_1(),
        os2.ul_unicode_range_2(),
        os2.ul_unicode_range_3(),
        os2.ul_unicode_range_4(),
    ];

    let str_data = name_tbl.string_data();
    let mut seen_families = HashSet::new();
    let mut family_names = Vec::new();
    for rec in name_tbl.name_record() {
        if rec.name_id() == NameId::FAMILY_NAME
            && let Ok(ns) = rec.string(str_data)
        {
            let s: String = ns.chars().collect();
            if !s.is_empty() && seen_families.insert(s.clone()) {
                family_names.push(s);
            }
        }
    }

    let charmap = font.charmap();
    let cmap_mappings = charmap.mappings().count();
    let ivs_mappings = charmap.variant_mappings().count();
    let glyph_names = font.glyph_names();

    let mut checked_cmap_ok = 0usize;
    let mut checked_cmap_failed = 0usize;
    for &(ch, expected_name) in expected_cmap {
        if let Some(gid) = charmap.map(ch)
            && glyph_names
                .get(gid)
                .is_some_and(|nm| nm.as_str() == expected_name)
        {
            checked_cmap_ok += 1;
        } else {
            checked_cmap_failed += 1;
        }
    }

    let mut checked_ivs_ok = 0usize;
    let mut checked_ivs_failed = 0usize;
    for ivs in expected_ivs {
        let resolved = match charmap.map_variant(ivs.base, ivs.selector) {
            Some(MapVariant::UseDefault) => charmap.map(ivs.base),
            Some(MapVariant::Variant(g)) => Some(g),
            None => None,
        };
        if let Some(gid) = resolved
            && glyph_names
                .get(gid)
                .is_some_and(|nm| nm.as_str() == ivs.glyph_name)
        {
            checked_ivs_ok += 1;
        } else {
            checked_ivs_failed += 1;
        }
    }

    let glyph_metrics = font.glyph_metrics(Size::unscaled(), LocationRef::default());
    let mut halfwidth_glyphs = 0usize;
    let mut fullwidth_glyphs = 0usize;
    let mut other_width_glyphs = 0usize;
    let hw_cap = f32::from(units_per_em / 2);
    let fw_target = f32::from(units_per_em);
    for gid_u16 in 1..num_glyphs {
        let adv = glyph_metrics
            .advance_width(skrifa::GlyphId::new(u32::from(gid_u16)))
            .unwrap_or(fw_target);
        if adv > 0.0 && (adv - hw_cap).abs() <= 1.0 {
            halfwidth_glyphs += 1;
        } else if (adv - fw_target).abs() <= 1.0 {
            fullwidth_glyphs += 1;
        } else {
            other_width_glyphs += 1;
        }
    }

    let max_size_of_instructions = maxp.max_size_of_instructions().unwrap_or(0);
    let outlines = font.outline_glyphs();
    let hinter = if is_cff || max_size_of_instructions > 0 || outlines.prefer_interpreter() {
        Some(
            HintingInstance::new(
                &outlines,
                Size::new(14.0),
                LocationRef::default(),
                HintingOptions {
                    engine: Engine::Interpreter,
                    target: SmoothMode::Normal.into(),
                },
            )
            .map_err(|e| FontBuildError::Build(format!("HintingInstance: {e}")))?,
        )
    } else {
        None
    };

    #[cfg(feature = "parallel")]
    let per_glyph: Vec<GlyphInspectStats> = {
        use rayon::prelude::*;
        (0..num_glyphs)
            .into_par_iter()
            .map(|gid| inspect_glyph(&outlines, hinter.as_ref(), gid))
            .collect()
    };
    #[cfg(not(feature = "parallel"))]
    let per_glyph: Vec<GlyphInspectStats> = (0..num_glyphs)
        .map(|gid| inspect_glyph(&outlines, hinter.as_ref(), gid))
        .collect();

    let mut non_empty_glyphs = 0usize;
    let mut empty_glyphs = 0usize;
    let mut outline_draw_errors = 0usize;
    let mut hinted_draw_errors = 0usize;
    let mut non_finite_coords = 0usize;
    let mut total_contours = 0usize;
    let mut total_commands = 0usize;
    let mut total_cubic_commands = 0usize;
    let mut total_quad_commands = 0usize;
    for st in &per_glyph {
        if st.non_empty {
            non_empty_glyphs += 1;
        } else {
            empty_glyphs += 1;
        }
        if st.draw_err {
            outline_draw_errors += 1;
        }
        if st.hinted_draw_err {
            hinted_draw_errors += 1;
        }
        non_finite_coords += st.non_finite;
        total_contours += st.contours;
        total_commands += st.commands;
        total_cubic_commands += st.cubics;
        total_quad_commands += st.quads;
    }

    let cff_hinting = if is_cff {
        Some(inspect_cff_hinting(&font, num_glyphs, units_per_em)?)
    } else {
        None
    };

    Ok(FontVerificationReport {
        outline_format,
        num_glyphs,
        non_empty_glyphs,
        empty_glyphs,
        cmap_mappings,
        ivs_mappings,
        checked_cmap_ok,
        checked_cmap_failed,
        checked_ivs_ok,
        checked_ivs_failed,
        outline_draw_errors,
        non_finite_coords,
        max_points: maxp.max_points().unwrap_or(0),
        max_contours: maxp.max_contours().unwrap_or(0),
        max_size_of_instructions,
        hinted_draw_errors,
        total_contours,
        total_commands,
        total_cubic_commands,
        total_quad_commands,
        halfwidth_glyphs,
        fullwidth_glyphs,
        other_width_glyphs,
        units_per_em,
        os2_unicode_ranges,
        family_names,
        file_bytes: font_bytes.len(),
        cff_hinting,
    })
}

#[derive(Default)]
struct CffHintStatsSink {
    h_stems: usize,
    v_stems: usize,
    has_hintmask: bool,
    has_cntrmask: bool,
}

impl read_fonts::ps::charstring::CommandSink for CffHintStatsSink {
    fn move_to(&mut self, _: read_fonts::types::Fixed, _: read_fonts::types::Fixed) {}
    fn line_to(&mut self, _: read_fonts::types::Fixed, _: read_fonts::types::Fixed) {}
    fn curve_to(
        &mut self,
        _: read_fonts::types::Fixed,
        _: read_fonts::types::Fixed,
        _: read_fonts::types::Fixed,
        _: read_fonts::types::Fixed,
        _: read_fonts::types::Fixed,
        _: read_fonts::types::Fixed,
    ) {
    }
    fn close(&mut self) {}
    fn hstem(&mut self, _: read_fonts::types::Fixed, _: read_fonts::types::Fixed) {
        self.h_stems += 1;
    }
    fn vstem(&mut self, _: read_fonts::types::Fixed, _: read_fonts::types::Fixed) {
        self.v_stems += 1;
    }
    fn hint_mask(&mut self, _: &[u8]) {
        self.has_hintmask = true;
    }
    fn counter_mask(&mut self, _: &[u8]) {
        self.has_cntrmask = true;
    }
}

fn inspect_cff_hinting(
    font: &FontRef<'_>,
    num_glyphs: u16,
    units_per_em: u16,
) -> Result<CffHintingReport, FontBuildError> {
    let cff_table = font
        .cff()
        .map_err(|e| FontBuildError::Build(format!("CFF table: {e}")))?;
    let cff_bytes = cff_table.offset_data().as_bytes();
    let top_dict_data = cff_table
        .top_dicts()
        .get(0)
        .ok_or_else(|| FontBuildError::Build("missing CFF Top DICT".into()))?;

    let mut private_range = None;
    let mut fd_array_off = None;
    for entry in read_fonts::ps::cff::dict::entries(top_dict_data, None) {
        match entry.map_err(|e| FontBuildError::Build(format!("CFF Top DICT: {e}")))? {
            read_fonts::ps::cff::dict::Entry::PrivateDictRange(r) => private_range = Some(r),
            read_fonts::ps::cff::dict::Entry::FdArrayOffset(off) => fd_array_off = Some(off),
            _ => {}
        }
    }
    if private_range.is_none()
        && let Some(off) = fd_array_off
    {
        let fd_bytes = cff_bytes
            .get(off..)
            .ok_or_else(|| FontBuildError::Build("CFF FDArray out of bounds".into()))?;
        let fd_idx = read_fonts::ps::cff::index::Index::new(fd_bytes, false)
            .map_err(|e| FontBuildError::Build(format!("CFF FDArray: {e}")))?;
        if let Some(fd0) = fd_idx.get(0) {
            for entry in read_fonts::ps::cff::dict::entries(fd0, None) {
                if let Ok(read_fonts::ps::cff::dict::Entry::PrivateDictRange(r)) = entry {
                    private_range = Some(r);
                }
            }
        }
    }

    let mut language_group: Option<i32> = None;
    let mut blue_values: Vec<i32> = Vec::new();
    let mut std_hw: Option<i32> = None;
    let mut std_vw: Option<i32> = None;
    let mut stem_snap_h: Vec<i32> = Vec::new();
    let mut stem_snap_v: Vec<i32> = Vec::new();
    if let Some(range) = private_range
        && let Some(pdict_bytes) = cff_bytes.get(range)
    {
        for entry in read_fonts::ps::cff::dict::entries(pdict_bytes, None) {
            use read_fonts::ps::cff::dict::Entry::*;
            match entry.map_err(|e| FontBuildError::Build(format!("CFF Private DICT: {e}")))? {
                BlueValues(vals) => {
                    for &(lo, hi) in vals.values() {
                        blue_values.push(lo.to_i32());
                        blue_values.push(hi.to_i32());
                    }
                }
                StdHw(v) => std_hw = Some(v.to_i32()),
                StdVw(v) => std_vw = Some(v.to_i32()),
                StemSnapH(vals) => {
                    stem_snap_h = vals.values().iter().map(|v| v.to_i32()).collect();
                }
                StemSnapV(vals) => {
                    stem_snap_v = vals.values().iter().map(|v| v.to_i32()).collect();
                }
                LanguageGroup(lg) => language_group = Some(lg),
                _ => {}
            }
        }
    }

    let cff_ref =
        read_fonts::ps::cff::CffFontRef::new_cff(cff_bytes, 0, Some(i32::from(units_per_em)))
            .map_err(|e| FontBuildError::Build(format!("CffFontRef: {e}")))?;
    let num_subfonts = cff_ref.num_subfonts().max(1);
    let subfonts = (0..num_subfonts)
        .map(|idx| cff_ref.subfont(idx, &[]))
        .collect::<Result<Vec<_>, _>>()
        .map_err(|e| FontBuildError::Build(format!("CFF subfont: {e}")))?;

    let scan_gid = |gid_u16: u16| -> CffHintStatsSink {
        let gid = read_fonts::types::GlyphId::new(u32::from(gid_u16));
        let sf_idx = usize::from(cff_ref.subfont_index(gid).unwrap_or(0));
        let sf = &subfonts[sf_idx.min(subfonts.len() - 1)];
        let mut sink = CffHintStatsSink::default();
        let _ = cff_ref.evaluate_charstring(sf, gid, &[], &mut sink);
        sink
    };

    #[cfg(feature = "parallel")]
    let per_glyph: Vec<CffHintStatsSink> = {
        use rayon::prelude::*;
        (0..num_glyphs).into_par_iter().map(scan_gid).collect()
    };
    #[cfg(not(feature = "parallel"))]
    let per_glyph: Vec<CffHintStatsSink> = (0..num_glyphs).map(scan_gid).collect();

    let mut hinted_glyphs = 0usize;
    let mut total_h_stems = 0usize;
    let mut total_v_stems = 0usize;
    let mut hintmask_glyphs = 0usize;
    let mut cntrmask_glyphs = 0usize;
    for st in per_glyph {
        if st.h_stems > 0 || st.v_stems > 0 {
            hinted_glyphs += 1;
        }
        total_h_stems += st.h_stems;
        total_v_stems += st.v_stems;
        if st.has_hintmask {
            hintmask_glyphs += 1;
        }
        if st.has_cntrmask {
            cntrmask_glyphs += 1;
        }
    }

    Ok(CffHintingReport {
        language_group,
        blue_values,
        std_hw,
        std_vw,
        stem_snap_h,
        stem_snap_v,
        hinted_glyphs,
        total_h_stems,
        total_v_stems,
        hintmask_glyphs,
        cntrmask_glyphs,
    })
}

/// Backward-compatible alias for [`verify_font`].
pub fn verify_ttf(
    ttf_bytes: &[u8],
    expected_cmap: &[(char, &str)],
    expected_ivs: &[IvsMapping],
) -> Result<FontVerificationReport, FontBuildError> {
    verify_font(ttf_bytes, expected_cmap, expected_ivs)
}

/// Raster parity report comparing direct `BezPath` fills against `skrifa`-drawn TTF/OTF outlines.
#[cfg(feature = "verify-raster")]
#[derive(Debug, Clone, Serialize)]
pub struct RasterParityReport {
    pub sample_count: usize,
    pub mean_iou: f64,
    pub min_iou: f64,
    pub worst_glyph: Option<String>,
}

#[cfg(feature = "verify-raster")]
struct SkiaBuilderPen(tiny_skia::PathBuilder);

#[cfg(feature = "verify-raster")]
impl OutlinePen for SkiaBuilderPen {
    fn move_to(&mut self, x: f32, y: f32) {
        self.0.move_to(x, y);
    }

    fn line_to(&mut self, x: f32, y: f32) {
        self.0.line_to(x, y);
    }

    fn quad_to(&mut self, cx0: f32, cy0: f32, x: f32, y: f32) {
        self.0.quad_to(cx0, cy0, x, y);
    }

    fn curve_to(&mut self, cx0: f32, cy0: f32, cx1: f32, cy1: f32, x: f32, y: f32) {
        self.0.cubic_to(cx0, cy0, cx1, cy1, x, y);
    }

    fn close(&mut self) {
        self.0.close();
    }
}

#[cfg(feature = "verify-raster")]
fn rasterize_bezpath_u8(path: &kurbo::BezPath, size: u32) -> Vec<u8> {
    use kurbo::PathEl;
    use tiny_skia::{FillRule, Paint, PathBuilder, Pixmap, Transform};

    let len = (size as usize) * (size as usize);
    if path.elements().is_empty() || size == 0 {
        return vec![0; len];
    }
    let mut pb = PathBuilder::new();
    for el in path.elements() {
        match *el {
            PathEl::MoveTo(p) => pb.move_to(p.x as f32, p.y as f32),
            PathEl::LineTo(p) => pb.line_to(p.x as f32, p.y as f32),
            PathEl::QuadTo(p1, p2) => {
                pb.quad_to(p1.x as f32, p1.y as f32, p2.x as f32, p2.y as f32)
            }
            PathEl::CurveTo(p1, p2, p3) => pb.cubic_to(
                p1.x as f32,
                p1.y as f32,
                p2.x as f32,
                p2.y as f32,
                p3.x as f32,
                p3.y as f32,
            ),
            PathEl::ClosePath => pb.close(),
        }
    }
    let Some(skia_path) = pb.finish() else {
        return vec![0; len];
    };
    let Some(mut pixmap) = Pixmap::new(size, size) else {
        return vec![0; len];
    };
    let mut paint = Paint::default();
    paint.set_color_rgba8(255, 255, 255, 255);
    paint.anti_alias = true;
    let s = size as f32 / 200.0;
    pixmap.fill_path(
        &skia_path,
        &paint,
        FillRule::Winding,
        Transform::from_scale(s, s),
        None,
    );
    pixmap.data().iter().skip(3).step_by(4).copied().collect()
}

/// Compare direct KAGE `BezPath` rasterizations against `skrifa`-decoded TTF/OTF outlines on sample glyphs.
#[cfg(feature = "verify-raster")]
pub fn verify_font_raster_parity(
    font_bytes: &[u8],
    samples: &[(&str, &kurbo::BezPath)],
    size: u32,
) -> Result<RasterParityReport, FontBuildError> {
    use tiny_skia::{FillRule, Paint, PathBuilder, Pixmap, Transform};

    let font =
        FontRef::new(font_bytes).map_err(|e| FontBuildError::Build(format!("FontRef: {e}")))?;
    let head = font
        .head()
        .map_err(|e| FontBuildError::Build(format!("head table: {e}")))?;
    let hhea = font
        .hhea()
        .map_err(|e| FontBuildError::Build(format!("hhea table: {e}")))?;
    let maxp = font
        .maxp()
        .map_err(|e| FontBuildError::Build(format!("maxp table: {e}")))?;

    let upem = f32::from(head.units_per_em());
    let ascender = f32::from(
        font.os2()
            .map(|o| o.s_typo_ascender())
            .unwrap_or_else(|_| hhea.ascender().to_i16()),
    );
    let asc_px = ascender / upem * size as f32;

    let glyph_names = font.glyph_names();
    let mut post_to_gid: HashMap<String, skrifa::GlyphId> =
        HashMap::with_capacity(usize::from(maxp.num_glyphs()));
    for (gid, nm) in glyph_names.iter() {
        post_to_gid.insert(nm.as_str().to_string(), gid);
    }

    let outlines = font.outline_glyphs();
    let mut paint = Paint::default();
    paint.set_color_rgba8(255, 255, 255, 255);
    paint.anti_alias = true;

    let mut sum_iou = 0.0f64;
    let mut min_iou = 1.0f64;
    let mut worst_glyph: Option<String> = None;
    let mut count = 0usize;

    for &(name, direct_path) in samples {
        let Some(&gid) = post_to_gid.get(name) else {
            return Err(FontBuildError::InvalidGlyph {
                name: name.to_string(),
                reason: "glyph name missing from post/CFF table".into(),
            });
        };
        let direct_pix = rasterize_bezpath_u8(direct_path, size);
        let mut pen = SkiaBuilderPen(PathBuilder::new());
        if let Some(og) = outlines.get(gid) {
            og.draw(
                DrawSettings::unhinted(Size::new(size as f32), LocationRef::default()),
                &mut pen,
            )
            .map_err(|e| FontBuildError::InvalidGlyph {
                name: name.to_string(),
                reason: format!("skrifa draw failed: {e}"),
            })?;
        }
        let len = (size as usize) * (size as usize);
        let font_pix: Vec<u8> = if let Some(skia_path) = pen.0.finish() {
            let mut pix = Pixmap::new(size, size)
                .ok_or_else(|| FontBuildError::Build("failed to allocate Pixmap".into()))?;
            pix.fill_path(
                &skia_path,
                &paint,
                FillRule::Winding,
                Transform::from_scale(1.0, -1.0).post_translate(0.0, asc_px),
                None,
            );
            pix.data().iter().skip(3).step_by(4).copied().collect()
        } else {
            vec![0; len]
        };

        let mut inter = 0u64;
        let mut union = 0u64;
        for (&a, &b) in direct_pix.iter().zip(font_pix.iter()) {
            let ba = a >= 128;
            let bb = b >= 128;
            if ba && bb {
                inter += 1;
            }
            if ba || bb {
                union += 1;
            }
        }
        let iou = if union == 0 {
            1.0
        } else {
            inter as f64 / union as f64
        };
        sum_iou += iou;
        if count == 0 || iou < min_iou {
            min_iou = iou;
            worst_glyph = Some(name.to_string());
        }
        count += 1;
    }

    Ok(RasterParityReport {
        sample_count: count,
        mean_iou: if count == 0 {
            1.0
        } else {
            sum_iou / count as f64
        },
        min_iou: if count == 0 { 1.0 } else { min_iou },
        worst_glyph,
    })
}

/// Backward-compatible alias for [`verify_font_raster_parity`].
#[cfg(feature = "verify-raster")]
pub fn verify_ttf_raster_parity(
    ttf_bytes: &[u8],
    samples: &[(&str, &kurbo::BezPath)],
    size: u32,
) -> Result<RasterParityReport, FontBuildError> {
    verify_font_raster_parity(ttf_bytes, samples, size)
}
