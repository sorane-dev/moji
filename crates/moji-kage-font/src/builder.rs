use std::collections::{BTreeMap, HashMap, HashSet};

use kurbo::BezPath;
use serde::{Deserialize, Serialize};
use write_fonts::FontBuilder;
use write_fonts::tables::cmap::{
    Cmap, Cmap14, CmapSubtable, DefaultUvs, EncodingRecord, NonDefaultUvs, PlatformId,
    UnicodeRange, UvsMapping, VariationSelector,
};
use write_fonts::tables::glyf::{Bbox, GlyfLocaBuilder, Glyph};
use write_fonts::tables::gpos::Gpos;
use write_fonts::tables::gsub::Gsub;
use write_fonts::tables::head::{Flags, Head, MacStyle};
use write_fonts::tables::hhea::Hhea;
use write_fonts::tables::hmtx::{Hmtx, LongMetric};
use write_fonts::tables::maxp::Maxp;
use write_fonts::tables::name::{Name, NameRecord};
use write_fonts::tables::os2::{Os2, SelectionFlags};
use write_fonts::tables::post::Post;
use write_fonts::tables::vhea::Vhea;
use write_fonts::tables::vmtx::Vmtx;
use write_fonts::types::{
    FWord, Fixed, GlyphId, GlyphId16, LongDateTime, NameId, Tag, Uint24, Version16Dot16,
};

use crate::FontBuildError;
use crate::cff::{
    CffFdSpec, CffGlyphData, CffKeying, bezpath_to_cff_glyph_configured, build_cff_table_configured,
};
use crate::cff_hint::{CffFdKind, CffHinting, CffPrivateHintParams, classify_glyph_fd};
use crate::gpos::{GposSpec, build_gpos_table};
use crate::metrics::FontMetrics;
use crate::outline::bezpath_to_simple_glyph;
use crate::tt_hint::{TrueTypeHinting, apply_stem_grid_hinting};
use crate::vertical::{VerticalSubstitution, build_gsub_table, build_vorg_table};

/// Output SFNT outline container format.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum FontFormat {
    /// TrueType quadratic outlines (`glyf` + `loca`, `0x00010000` header).
    #[default]
    Ttf,
    /// OpenType/CFF cubic outlines (`CFF ` table, `OTTO` header).
    Otf,
}

/// A single glyph to include in a generated font.
#[derive(Debug, Clone)]
pub struct GlyphEntry {
    pub name: String,
    pub path: BezPath,
    pub codepoints: Vec<char>,
    pub advance_width: Option<u16>,
    pub advance_height: Option<u16>,
    pub has_overlaps: Option<bool>,
}

/// An Ideographic Variation Sequence mapping (`base` + `selector` -> `glyph_name`).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct IvsMapping {
    pub base: char,
    pub selector: char,
    pub glyph_name: String,
}

/// Metadata and build options for generating a `.ttf` or `.otf` font.
#[derive(Debug, Clone)]
pub struct FontBuildOptions {
    pub family_name: String,
    pub style_name: String,
    pub family_name_ja: Option<String>,
    pub style_name_ja: Option<String>,
    pub manufacturer: Option<String>,
    pub designer: Option<String>,
    pub license_url: Option<String>,
    pub version_str: String,
    pub copyright: String,
    pub license_description: String,
    pub metrics: FontMetrics,
    pub weight_class: u16,
    pub panose: [u8; 10],
    pub font_revision: f64,
    pub quad_tolerance_em: f64,
    pub has_overlaps: bool,
    pub tt_hinting: TrueTypeHinting,
    pub cff_hinting: CffHinting,
    pub cff_keying: CffKeying,
    pub cff_simplify: bool,
    pub cff_subroutinize: bool,
    pub emit_vorg: bool,
    pub vert_origin_y_overrides: BTreeMap<String, i16>,
    pub vertical_substitutions: Vec<VerticalSubstitution>,
    pub jp90_substitutions: Vec<VerticalSubstitution>,
    pub gpos: GposSpec,
}

impl Default for FontBuildOptions {
    fn default() -> Self {
        Self {
            family_name: "Moji KAGE Mincho".to_string(),
            style_name: "Regular".to_string(),
            family_name_ja: None,
            style_name_ja: None,
            manufacturer: Some("moji project (sorane-dev/moji)".to_string()),
            designer: Some("moji-kage-engine (clean-room Rust)".to_string()),
            license_url: Some("https://openfontlicense.org".to_string()),
            version_str: "Version 0.1.0".to_string(),
            copyright: "Copyright (c) 2026 moji contributors. Glyph data: Copyright 2009 GlyphWiki Project."
                .to_string(),
            license_description: "This Font Software is licensed under the SIL Open Font License, Version 1.1 (no Reserved Font Name). Engine/patches: MIT OR Apache-2.0; GlyphWiki KAGE: GlyphWiki License."
                .to_string(),
            metrics: FontMetrics::default(),
            weight_class: 400,
            panose: [2, 2, 5, 0, 0, 0, 0, 0, 0, 0],
            font_revision: 0.5,
            quad_tolerance_em: 0.5,
            has_overlaps: true,
            tt_hinting: TrueTypeHinting::None,
            cff_hinting: CffHinting::Auto,
            cff_keying: CffKeying::Cid,
            cff_simplify: true,
            cff_subroutinize: true,
            emit_vorg: true,
            vert_origin_y_overrides: BTreeMap::new(),
            vertical_substitutions: Vec::new(),
            jp90_substitutions: Vec::new(),
            gpos: GposSpec::default(),
        }
    }
}

/// Compute OpenType `OS/2.ulUnicodeRange1..4` bitmasks from covered Unicode scalar values.
pub fn compute_unicode_ranges(chars: impl IntoIterator<Item = char>) -> (u32, u32, u32, u32) {
    let mut r = [0u32; 4];
    let mut set_bit = |bit: usize| {
        r[bit / 32] |= 1u32 << (bit % 32);
    };
    for ch in chars {
        let cp = ch as u32;
        if cp > 0xFFFF {
            set_bit(57); // Non-Plane 0
        }
        match cp {
            0x0000..=0x007F => set_bit(0),                   // Basic Latin
            0x0080..=0x00FF => set_bit(1),                   // Latin-1 Supplement
            0x0100..=0x017F => set_bit(2),                   // Latin Extended-A
            0x0180..=0x024F => set_bit(3),                   // Latin Extended-B
            0x0250..=0x02AF | 0x1D00..=0x1DBF => set_bit(4), // IPA Extensions
            0x02B0..=0x02FF | 0xA700..=0xA71F => set_bit(5), // Spacing Modifier Letters
            0x0300..=0x036F | 0x1DC0..=0x1DFF => set_bit(6), // Combining Diacritical Marks
            0x0370..=0x03FF => set_bit(7),                   // Greek and Coptic
            0x0400..=0x052F => set_bit(9),                   // Cyrillic
            0x2000..=0x206F => set_bit(31),                  // General Punctuation
            0x20A0..=0x20CF => set_bit(33),                  // Currency Symbols
            0x2100..=0x214F => set_bit(35),                  // Letterlike Symbols
            0x2150..=0x218F => set_bit(36),                  // Number Forms
            0x2190..=0x21FF | 0x27F0..=0x27FF | 0x2900..=0x297F => set_bit(37), // Arrows
            0x2200..=0x22FF | 0x2A00..=0x2AFF | 0x27C0..=0x27EF | 0x2980..=0x29FF => {
                set_bit(38); // Mathematical Operators
            }
            0x2300..=0x23FF => set_bit(39), // Miscellaneous Technical
            0x2460..=0x24FF => set_bit(42), // Enclosed Alphanumerics
            0x2500..=0x257F => set_bit(43), // Box Drawing
            0x2580..=0x259F => set_bit(44), // Block Elements
            0x25A0..=0x25FF => set_bit(45), // Geometric Shapes
            0x2600..=0x26FF => set_bit(46), // Miscellaneous Symbols
            0x3000..=0x303F => set_bit(48), // CJK Symbols And Punctuation
            0x3040..=0x309F | 0x1B000..=0x1B16F => set_bit(49), // Hiragana & Kana Supplement / Ext
            0x30A0..=0x30FF | 0x31F0..=0x31FF => set_bit(50), // Katakana
            0x3200..=0x32FF => set_bit(54), // Enclosed CJK Letters And Months
            0x3300..=0x33FF => set_bit(55), // CJK Compatibility
            0x4E00..=0x9FFF
            | 0x3400..=0x4DBF
            | 0x2E80..=0x2EFF
            | 0x2F00..=0x2FDF
            | 0x2FF0..=0x2FFF
            | 0x3190..=0x319F
            | 0x31C0..=0x31EF
            | 0x20000..=0x2F7FF
            | 0x2FA20..=0x3FFFF => set_bit(59), // CJK Unified Ideographs / Ext / Strokes
            0xE000..=0xF8FF => set_bit(60), // Private Use Area (BMP)
            0xF900..=0xFAFF | 0x2F800..=0x2FA1F => set_bit(61), // CJK Compatibility Ideographs
            0xFE10..=0xFE1F | 0xFE30..=0xFE4F => set_bit(65), // CJK Compatibility Forms
            0xFF00..=0xFFEF => set_bit(68), // Halfwidth And Fullwidth Forms
            0xF0000..=0x10FFFF => set_bit(90), // Supplementary PUA-A / B
            _ => {}
        }
    }
    (r[0], r[1], r[2], r[3])
}

pub(crate) fn notdef_kage_path() -> BezPath {
    let mut p = BezPath::new();
    p.move_to((24.0, 20.0));
    p.line_to((176.0, 20.0));
    p.line_to((176.0, 180.0));
    p.line_to((24.0, 180.0));
    p.close_path();
    p.move_to((36.0, 32.0));
    p.line_to((36.0, 168.0));
    p.line_to((164.0, 168.0));
    p.line_to((164.0, 32.0));
    p.close_path();
    p
}

pub(crate) struct SharedFontTables {
    pub(crate) head: Head,
    pub(crate) hhea: Hhea,
    pub(crate) vhea: Vhea,
    pub(crate) hmtx: Hmtx,
    pub(crate) vmtx: Vmtx,
    pub(crate) os2: Os2,
    pub(crate) name: Name,
    pub(crate) cmap: Cmap,
    pub(crate) glyph_order: Vec<String>,
    pub(crate) font_bbox: Bbox,
    pub(crate) ps_name: String,
    pub(crate) full_name: String,
    pub(crate) vorg_overrides: Vec<(u16, i16)>,
    pub(crate) gsub: Option<Gsub>,
    pub(crate) gpos: Option<Gpos>,
}

pub(crate) fn build_shared_tables(
    entries: &[GlyphEntry],
    ivs_mappings: &[IvsMapping],
    options: &FontBuildOptions,
    notdef_bbox: Option<Bbox>,
    glyph_bboxes: &[Option<Bbox>],
    index_to_loc_format: i16,
) -> Result<SharedFontTables, FontBuildError> {
    let total_glyphs = 1 + entries.len();
    let num_glyphs = total_glyphs as u16;
    let m = &options.metrics;

    let mut glyph_order: Vec<String> = Vec::with_capacity(total_glyphs);
    glyph_order.push(".notdef".to_string());
    let mut used_post_names: HashSet<String> = HashSet::with_capacity(total_glyphs);
    used_post_names.insert(".notdef".to_string());

    let mut name_to_gid: HashMap<String, u16> = HashMap::with_capacity(total_glyphs);
    name_to_gid.insert(".notdef".to_string(), 0);

    let mut h_metrics: Vec<LongMetric> = Vec::with_capacity(total_glyphs);
    let mut v_metrics: Vec<LongMetric> = Vec::with_capacity(total_glyphs);
    let mut vorg_overrides: Vec<(u16, i16)> = Vec::new();

    let notdef_bb = notdef_bbox.unwrap_or(Bbox {
        x_min: 0,
        y_min: 0,
        x_max: 0,
        y_max: 0,
    });
    h_metrics.push(LongMetric::new(m.default_advance_width, notdef_bb.x_min));
    v_metrics.push(LongMetric::new(
        m.default_advance_height,
        m.ascender.saturating_sub(notdef_bb.y_max),
    ));

    let mut font_bbox = notdef_bb;
    let mut min_lsb = notdef_bb.x_min;
    let mut min_rsb: i16 = (i32::from(m.default_advance_width) - i32::from(notdef_bb.x_max))
        .clamp(i32::from(i16::MIN), i32::from(i16::MAX)) as i16;
    let mut x_max_extent = notdef_bb.x_max;
    let mut max_aw = m.default_advance_width;

    let mut min_tsb = m.ascender.saturating_sub(notdef_bb.y_max);
    let mut min_bsb: i16 = (i32::from(m.ascender) - i32::from(m.default_advance_height)
        + i32::from(notdef_bb.y_min))
    .clamp(i32::from(i16::MIN), i32::from(i16::MAX)) as i16;
    let mut y_max_extent: i16 = (i32::from(m.ascender) - i32::from(notdef_bb.y_min))
        .clamp(i32::from(i16::MIN), i32::from(i16::MAX)) as i16;
    let mut max_ah = m.default_advance_height;

    let mut char_mappings: Vec<(char, GlyphId)> = Vec::new();
    let mut char_to_gid_u16: HashMap<char, u16> = HashMap::new();

    for (idx, (entry, maybe_bb)) in entries.iter().zip(glyph_bboxes.iter()).enumerate() {
        let gid = (idx + 1) as u16;

        let post_name = if used_post_names.insert(entry.name.clone()) {
            entry.name.clone()
        } else {
            let mut candidate = format!("{}.{gid}", entry.name);
            let mut n = 1usize;
            while !used_post_names.insert(candidate.clone()) {
                n += 1;
                candidate = format!("{}.{gid}_{n}", entry.name);
            }
            candidate
        };
        glyph_order.push(post_name.clone());
        name_to_gid.entry(entry.name.clone()).or_insert(gid);
        name_to_gid.entry(post_name).or_insert(gid);

        let aw = entry.advance_width.unwrap_or(m.default_advance_width);
        let ah = entry.advance_height.unwrap_or(m.default_advance_height);
        max_aw = max_aw.max(aw);
        max_ah = max_ah.max(ah);

        let voy = options
            .vert_origin_y_overrides
            .get(&entry.name)
            .copied()
            .unwrap_or(m.ascender);
        if voy != m.ascender {
            vorg_overrides.push((gid, voy));
        }

        if let Some(bb) = *maybe_bb {
            font_bbox = font_bbox.union(bb);
            min_lsb = min_lsb.min(bb.x_min);
            let rsb = (i32::from(aw) - i32::from(bb.x_max))
                .clamp(i32::from(i16::MIN), i32::from(i16::MAX)) as i16;
            min_rsb = min_rsb.min(rsb);
            x_max_extent = x_max_extent.max(bb.x_max);

            let tsb = voy.saturating_sub(bb.y_max);
            min_tsb = min_tsb.min(tsb);
            let bsb = (i32::from(bb.y_min) - (i32::from(voy) - i32::from(ah)))
                .clamp(i32::from(i16::MIN), i32::from(i16::MAX)) as i16;
            min_bsb = min_bsb.min(bsb);
            let yext = (i32::from(tsb) + (i32::from(bb.y_max) - i32::from(bb.y_min)))
                .clamp(i32::from(i16::MIN), i32::from(i16::MAX)) as i16;
            y_max_extent = y_max_extent.max(yext);

            h_metrics.push(LongMetric::new(aw, bb.x_min));
            v_metrics.push(LongMetric::new(ah, tsb));
        } else {
            h_metrics.push(LongMetric::new(aw, 0));
            v_metrics.push(LongMetric::new(ah, 0));
        }

        for &ch in &entry.codepoints {
            if let std::collections::hash_map::Entry::Vacant(slot) = char_to_gid_u16.entry(ch) {
                slot.insert(gid);
                char_mappings.push((ch, GlyphId::new(u32::from(gid))));
            }
        }
    }

    let head = Head {
        font_revision: Fixed::from_f64(options.font_revision),
        flags: Flags::BASELINE_AT_Y_0 | Flags::LSB_AT_X_0,
        units_per_em: m.units_per_em,
        created: LongDateTime::new(0),
        modified: LongDateTime::new(0),
        x_min: font_bbox.x_min,
        y_min: font_bbox.y_min,
        x_max: font_bbox.x_max,
        y_max: font_bbox.y_max,
        mac_style: if options.weight_class >= 700 {
            MacStyle::BOLD
        } else {
            MacStyle::empty()
        },
        lowest_rec_ppem: 8,
        font_direction_hint: 2,
        index_to_loc_format,
        ..Default::default()
    };

    let hhea = Hhea::new(
        FWord::new(m.ascender),
        FWord::new(m.descender),
        FWord::new(m.line_gap),
        max_aw.into(),
        FWord::new(min_lsb),
        FWord::new(min_rsb),
        FWord::new(x_max_extent),
        1,
        0,
        0,
        num_glyphs,
    );

    let vhea = Vhea::new(
        FWord::new(i16::try_from(m.default_advance_width / 2).unwrap_or(1024)),
        FWord::new(-i16::try_from(m.default_advance_width / 2).unwrap_or(1024)),
        FWord::new(0),
        max_ah.into(),
        FWord::new(min_tsb),
        FWord::new(min_bsb),
        FWord::new(y_max_extent),
        0,
        1,
        0,
        num_glyphs,
    );

    let mut non_zero_aw_sum = 0u64;
    let mut non_zero_aw_count = 0u64;
    for hm in &h_metrics {
        if hm.advance > 0 {
            non_zero_aw_sum += u64::from(hm.advance);
            non_zero_aw_count += 1;
        }
    }
    let avg_char_width = non_zero_aw_sum.checked_div(non_zero_aw_count).map_or_else(
        || i16::try_from(m.default_advance_width).unwrap_or(2048),
        |avg| avg.min(i16::MAX as u64) as i16,
    );

    let hmtx = Hmtx::new(h_metrics, Vec::new());
    let vmtx = Vmtx::new(v_metrics, Vec::new());

    let first_cp = char_mappings
        .iter()
        .map(|(c, _)| *c as u32)
        .min()
        .unwrap_or(0x0020)
        .min(0xFFFF) as u16;
    let last_cp = char_mappings
        .iter()
        .map(|(c, _)| *c as u32)
        .max()
        .unwrap_or(0x0020)
        .min(0xFFFF) as u16;

    let (ur1, ur2, ur3, ur4) = compute_unicode_ranges(char_mappings.iter().map(|(c, _)| *c));
    let max_win = i32::from(m.units_per_em) * 2;
    let win_ascent = i32::from(m.ascender)
        .max(i32::from(font_bbox.y_max))
        .clamp(0, max_win) as u16;
    let win_descent = (-i32::from(m.descender))
        .max(-i32::from(font_bbox.y_min))
        .clamp(0, max_win) as u16;

    let fs_selection = SelectionFlags::USE_TYPO_METRICS
        | if options.weight_class >= 700 {
            SelectionFlags::BOLD
        } else {
            SelectionFlags::REGULAR
        };

    let mut os2 = Os2 {
        x_avg_char_width: avg_char_width,
        us_weight_class: options.weight_class,
        us_width_class: 5,
        panose_10: options.panose,
        ach_vend_id: Tag::new(b"MOJI"),
        fs_selection,
        us_first_char_index: first_cp,
        us_last_char_index: last_cp,
        s_typo_ascender: m.ascender,
        s_typo_descender: m.descender,
        s_typo_line_gap: m.line_gap,
        us_win_ascent: win_ascent,
        us_win_descent: win_descent,
        ul_unicode_range_1: ur1,
        ul_unicode_range_2: ur2,
        ul_unicode_range_3: ur3,
        ul_unicode_range_4: ur4,
        ul_code_page_range_1: Some((1 << 0) | (1 << 17)), // Latin-1 + JIS/Japan
        ul_code_page_range_2: Some(0),
        sx_height: Some((f64::from(m.units_per_em) * 0.5) as i16),
        s_cap_height: Some((f64::from(m.units_per_em) * 0.72) as i16),
        us_default_char: Some(0),
        us_break_char: Some(0x0020),
        us_max_context: Some(0),
        ..Default::default()
    };

    let full_name = format!("{} {}", options.family_name, options.style_name);
    let ps_name: String = full_name
        .chars()
        .filter(|c| c.is_ascii_alphanumeric() || *c == '-' || *c == '_')
        .collect();
    let unique_id = format!("MOJI:{full_name}:{}", options.version_str);

    let mut name_records = vec![
        NameRecord::new(
            3,
            1,
            0x0409,
            NameId::COPYRIGHT_NOTICE,
            options.copyright.clone().into(),
        ),
        NameRecord::new(3, 1, 0x0409, NameId::UNIQUE_ID, unique_id.into()),
        NameRecord::new(3, 1, 0x0409, NameId::FULL_NAME, full_name.clone().into()),
        NameRecord::new(
            3,
            1,
            0x0409,
            NameId::VERSION_STRING,
            options.version_str.clone().into(),
        ),
        NameRecord::new(
            3,
            1,
            0x0409,
            NameId::POSTSCRIPT_NAME,
            ps_name.clone().into(),
        ),
        NameRecord::new(
            3,
            1,
            0x0409,
            NameId::LICENSE_DESCRIPTION,
            options.license_description.clone().into(),
        ),
    ];
    if let Some(ref manufacturer) = options.manufacturer {
        name_records.push(NameRecord::new(
            3,
            1,
            0x0409,
            NameId::MANUFACTURER,
            manufacturer.clone().into(),
        ));
    }
    if let Some(ref designer) = options.designer {
        name_records.push(NameRecord::new(
            3,
            1,
            0x0409,
            NameId::DESIGNER,
            designer.clone().into(),
        ));
    }
    if let Some(ref license_url) = options.license_url {
        name_records.push(NameRecord::new(
            3,
            1,
            0x0409,
            NameId::LICENSE_URL,
            license_url.clone().into(),
        ));
    }
    // IDs 1 and 2 are style-linking names for legacy four-face menus.
    // Light and Medium are separate style-link groups, but share one
    // typographic family (IDs 16 and 17) in capable applications.
    // Preserve existing Regular and other user-defined name records.
    let extended = matches!(
        (options.weight_class, options.style_name.as_str()),
        (300, "Light") | (500, "Medium")
    );
    let mut names = |language, family: &str, style: &str| {
        let mut add = |id, text: &str| {
            name_records.push(NameRecord::new(3, 1, language, id, text.to_owned().into()))
        };
        if extended {
            add(NameId::FAMILY_NAME, &format!("{family} {style}"));
            add(NameId::SUBFAMILY_NAME, "Regular");
            add(NameId::TYPOGRAPHIC_FAMILY_NAME, family);
            add(NameId::TYPOGRAPHIC_SUBFAMILY_NAME, style);
        } else {
            add(NameId::FAMILY_NAME, family);
            add(NameId::SUBFAMILY_NAME, style);
        }
    };
    names(0x0409, &options.family_name, &options.style_name);
    if let Some(ref fam_ja) = options.family_name_ja {
        let sub_ja = options
            .style_name_ja
            .as_deref()
            .unwrap_or(&options.style_name);
        names(0x0411, fam_ja, sub_ja);
        name_records.push(NameRecord::new(
            3,
            1,
            0x0411,
            NameId::FULL_NAME,
            format!("{fam_ja} {sub_ja}").into(),
        ));
    }
    name_records.sort();
    let name = Name::new(name_records);

    let mut cmap = Cmap::from_mappings(char_mappings)
        .map_err(|e| FontBuildError::CmapConflict(e.to_string()))?;

    if let Some(cmap14) = build_cmap14(ivs_mappings, &name_to_gid, &char_to_gid_u16) {
        cmap.encoding_records.push(EncodingRecord::new(
            PlatformId::Unicode,
            5,
            CmapSubtable::Format14(cmap14),
        ));
        cmap.encoding_records
            .sort_by_key(|r| (r.platform_id, r.encoding_id));
    }

    let mut vert_pairs: BTreeMap<GlyphId16, GlyphId16> = BTreeMap::new();
    for sub in &options.vertical_substitutions {
        if let (Some(&src_gid), Some(&dst_gid)) = (
            name_to_gid.get(sub.from_glyph.as_str()),
            name_to_gid.get(sub.to_glyph.as_str()),
        ) && src_gid != 0
            && dst_gid != 0
            && src_gid != dst_gid
        {
            vert_pairs.insert(GlyphId16::new(src_gid), GlyphId16::new(dst_gid));
        }
    }
    let mut jp90_pairs: BTreeMap<GlyphId16, GlyphId16> = BTreeMap::new();
    for sub in &options.jp90_substitutions {
        if let (Some(&src_gid), Some(&dst_gid)) = (
            name_to_gid.get(sub.from_glyph.as_str()),
            name_to_gid.get(sub.to_glyph.as_str()),
        ) && src_gid != 0
            && dst_gid != 0
            && src_gid != dst_gid
        {
            jp90_pairs.insert(GlyphId16::new(src_gid), GlyphId16::new(dst_gid));
        }
    }
    let gsub = build_gsub_table(&vert_pairs, &jp90_pairs);
    let (gpos, gpos_ctx) = if options.gpos.is_empty() {
        (None, 0)
    } else {
        let gpos_name_to_gid: BTreeMap<String, u16> = name_to_gid
            .iter()
            .map(|(k, &v)| (k.clone(), v))
            .collect();
        match build_gpos_table(&options.gpos, &gpos_name_to_gid) {
            Some((table, ctx)) => (Some(table), ctx),
            None => (None, 0),
        }
    };
    let gsub_ctx = if gsub.is_some() { 1 } else { 0 };
    os2.us_max_context = Some(gsub_ctx.max(gpos_ctx));

    Ok(SharedFontTables {
        head,
        hhea,
        vhea,
        hmtx,
        vmtx,
        os2,
        name,
        cmap,
        glyph_order,
        font_bbox,
        ps_name,
        full_name,
        vorg_overrides,
        gsub,
        gpos,
    })
}

/// Build an OpenType `.ttf` or `.otf` font from `GlyphEntry` items and optional IVS mappings.
pub fn build_font(
    entries: &[GlyphEntry],
    ivs_mappings: &[IvsMapping],
    options: &FontBuildOptions,
    format: FontFormat,
) -> Result<Vec<u8>, FontBuildError> {
    match format {
        FontFormat::Ttf => build_ttf(entries, ivs_mappings, options),
        FontFormat::Otf => build_otf(entries, ivs_mappings, options),
    }
}

/// Build a variable `.ttf` (`glyf`+`gvar`) or `.otf` (`CFF2`) font from synchronized [`VariableGlyphEntry`] items.
pub fn build_variable_font(
    entries: &[crate::variable::VariableGlyphEntry],
    ivs_mappings: &[IvsMapping],
    options: &FontBuildOptions,
    spec: &crate::variable::VariableFontSpec,
    format: FontFormat,
) -> Result<Vec<u8>, FontBuildError> {
    match format {
        FontFormat::Ttf => {
            crate::gvar_builder::build_variable_ttf(entries, ivs_mappings, options, spec)
        }
        FontFormat::Otf => crate::cff2::build_variable_otf(entries, ivs_mappings, options, spec),
    }
}

/// Build an OpenType/TrueType `.ttf` byte buffer from a list of `GlyphEntry` items and optional IVS mappings.
pub fn build_ttf(
    entries: &[GlyphEntry],
    ivs_mappings: &[IvsMapping],
    options: &FontBuildOptions,
) -> Result<Vec<u8>, FontBuildError> {
    let total_glyphs = 1 + entries.len();
    if total_glyphs > u16::MAX as usize {
        return Err(FontBuildError::TooManyGlyphs {
            count: total_glyphs,
        });
    }

    let m = &options.metrics;
    let notdef_glyph = bezpath_to_simple_glyph(
        ".notdef",
        &notdef_kage_path(),
        m,
        options.quad_tolerance_em,
        false,
    )?;

    #[cfg(feature = "parallel")]
    let mut built_glyphs: Vec<Glyph> = {
        use rayon::prelude::*;
        entries
            .par_iter()
            .map(|entry| {
                let has_overlaps = entry.has_overlaps.unwrap_or(options.has_overlaps);
                bezpath_to_simple_glyph(
                    &entry.name,
                    &entry.path,
                    m,
                    options.quad_tolerance_em,
                    has_overlaps,
                )
            })
            .collect::<Result<Vec<_>, _>>()?
    };

    #[cfg(not(feature = "parallel"))]
    let mut built_glyphs: Vec<Glyph> = entries
        .iter()
        .map(|entry| {
            let has_overlaps = entry.has_overlaps.unwrap_or(options.has_overlaps);
            bezpath_to_simple_glyph(
                &entry.name,
                &entry.path,
                m,
                options.quad_tolerance_em,
                has_overlaps,
            )
        })
        .collect::<Result<Vec<_>, _>>()?;

    let hint_tables = match options.tt_hinting {
        TrueTypeHinting::None => None,
        TrueTypeHinting::StemGrid => Some(apply_stem_grid_hinting(&mut built_glyphs, m)),
    };

    let mut glyf_builder = GlyfLocaBuilder::new();
    glyf_builder
        .add_glyph(&notdef_glyph)
        .map_err(|e| FontBuildError::Build(format!("adding .notdef: {e}")))?;

    let mut max_points: u16 = 8;
    let mut max_contours: u16 = 2;
    let mut glyph_bboxes: Vec<Option<Bbox>> = Vec::with_capacity(entries.len());

    for (entry, glyph) in entries.iter().zip(built_glyphs.iter()) {
        if let Glyph::Simple(sg) = glyph {
            let pts: usize = sg.contours.iter().map(|c| c.iter().count()).sum();
            max_points = max_points.max(pts.min(usize::from(u16::MAX)) as u16);
            max_contours = max_contours.max(sg.contours.len().min(usize::from(u16::MAX)) as u16);
        }
        glyf_builder
            .add_glyph(glyph)
            .map_err(|e| FontBuildError::Build(format!("adding '{}': {e}", entry.name)))?;
        glyph_bboxes.push(glyph.bbox());
    }

    let (glyf, loca, loca_format) = glyf_builder.build();
    let num_glyphs = total_glyphs as u16;
    let mut shared = build_shared_tables(
        entries,
        ivs_mappings,
        options,
        notdef_glyph.bbox(),
        &glyph_bboxes,
        loca_format as i16,
    )?;

    if hint_tables.is_some() {
        shared.head.flags |=
            Flags::INSTRUCTIONS_MAY_DEPEND_ON_POINT_SIZE | Flags::FORCE_INTEGER_PPEM;
    }

    let mut maxp = Maxp::new(num_glyphs);
    maxp.max_points = Some(max_points);
    maxp.max_contours = Some(max_contours);
    maxp.max_composite_points = Some(0);
    maxp.max_composite_contours = Some(0);
    if let Some(ref ht) = hint_tables {
        maxp.max_zones = Some(ht.max_zones);
        maxp.max_twilight_points = Some(ht.max_twilight_points);
        maxp.max_storage = Some(ht.max_storage);
        maxp.max_function_defs = Some(ht.max_function_defs);
        maxp.max_instruction_defs = Some(ht.max_instruction_defs);
        maxp.max_stack_elements = Some(ht.max_stack_elements);
        maxp.max_size_of_instructions = Some(ht.max_size_of_instructions);
    } else {
        maxp.max_zones = Some(2);
        maxp.max_twilight_points = Some(0);
        maxp.max_storage = Some(0);
        maxp.max_function_defs = Some(0);
        maxp.max_instruction_defs = Some(0);
        maxp.max_stack_elements = Some(0);
        maxp.max_size_of_instructions = Some(0);
    }
    maxp.max_component_elements = Some(0);
    maxp.max_component_depth = Some(0);

    let post_refs: Vec<&str> = shared.glyph_order.iter().map(String::as_str).collect();
    let post = Post::new_v2(post_refs);

    let mut builder = FontBuilder::new();
    builder
        .add_table(&shared.head)
        .map_err(|e| FontBuildError::Build(format!("head: {e}")))?
        .add_table(&shared.hhea)
        .map_err(|e| FontBuildError::Build(format!("hhea: {e}")))?
        .add_table(&maxp)
        .map_err(|e| FontBuildError::Build(format!("maxp: {e}")))?
        .add_table(&shared.os2)
        .map_err(|e| FontBuildError::Build(format!("OS/2: {e}")))?
        .add_table(&shared.hmtx)
        .map_err(|e| FontBuildError::Build(format!("hmtx: {e}")))?
        .add_table(&shared.vhea)
        .map_err(|e| FontBuildError::Build(format!("vhea: {e}")))?
        .add_table(&shared.vmtx)
        .map_err(|e| FontBuildError::Build(format!("vmtx: {e}")))?
        .add_table(&shared.cmap)
        .map_err(|e| FontBuildError::Build(format!("cmap: {e}")))?
        .add_table(&loca)
        .map_err(|e| FontBuildError::Build(format!("loca: {e}")))?
        .add_table(&glyf)
        .map_err(|e| FontBuildError::Build(format!("glyf: {e}")))?
        .add_table(&shared.name)
        .map_err(|e| FontBuildError::Build(format!("name: {e}")))?
        .add_table(&post)
        .map_err(|e| FontBuildError::Build(format!("post: {e}")))?;

    if let Some(ref ht) = hint_tables {
        if !ht.fpgm.is_empty() {
            builder.add_raw(Tag::new(b"fpgm"), ht.fpgm.clone());
        }
        if !ht.prep.is_empty() {
            builder.add_raw(Tag::new(b"prep"), ht.prep.clone());
        }
        if !ht.cvt.is_empty() {
            builder.add_raw(Tag::new(b"cvt "), ht.cvt.clone());
        }
        builder
            .add_table(&ht.gasp)
            .map_err(|e| FontBuildError::Build(format!("gasp: {e}")))?;
    }

    if let Some(ref gsub) = shared.gsub {
        builder
            .add_table(gsub)
            .map_err(|e| FontBuildError::Build(format!("GSUB: {e}")))?;
    }
    if let Some(ref gpos) = shared.gpos {
        builder
            .add_table(gpos)
            .map_err(|e| FontBuildError::Build(format!("GPOS: {e}")))?;
    }

    Ok(builder.build())
}

/// Build an OpenType/CFF (`.otf`) byte buffer preserving native 3rd-order cubic Bezier curves.
pub fn build_otf(
    entries: &[GlyphEntry],
    ivs_mappings: &[IvsMapping],
    options: &FontBuildOptions,
) -> Result<Vec<u8>, FontBuildError> {
    build_otf_impl(entries, ivs_mappings, options, false)
}

/// As in [`build_otf`], with short collinear retraces trimmed after
/// quantization and before hint selection. Useful for adjusted strokes.
/// Does not alter the standard export path or require flattening curves.
pub fn build_otf_with_retrace_trim(
    entries: &[GlyphEntry],
    ivs_mappings: &[IvsMapping],
    options: &FontBuildOptions,
) -> Result<Vec<u8>, FontBuildError> {
    build_otf_impl(entries, ivs_mappings, options, true)
}

fn build_otf_impl(
    entries: &[GlyphEntry],
    ivs_mappings: &[IvsMapping],
    options: &FontBuildOptions,
    trim_retraces: bool,
) -> Result<Vec<u8>, FontBuildError> {
    let total_glyphs = 1 + entries.len();
    if total_glyphs > u16::MAX as usize {
        return Err(FontBuildError::TooManyGlyphs {
            count: total_glyphs,
        });
    }

    let m = &options.metrics;
    let cff_hint = options.cff_hinting;
    let simplify = options.cff_simplify;
    let multi_fd = options.cff_keying == CffKeying::Cid;

    let mut entry_kinds: Vec<CffFdKind> = if multi_fd {
        entries
            .iter()
            .map(|e| classify_glyph_fd(&e.codepoints, e.advance_width, m.units_per_em))
            .collect()
    } else {
        vec![CffFdKind::Ideograph; entries.len()]
    };

    if multi_fd && !options.vertical_substitutions.is_empty() {
        let mut name_to_idx: HashMap<&str, usize> = HashMap::with_capacity(entries.len());
        for (i, e) in entries.iter().enumerate() {
            name_to_idx.entry(e.name.as_str()).or_insert(i);
        }
        for sub in &options.vertical_substitutions {
            if let (Some(&src_idx), Some(&dst_idx)) = (
                name_to_idx.get(sub.from_glyph.as_str()),
                name_to_idx.get(sub.to_glyph.as_str()),
            ) && entries[dst_idx].codepoints.is_empty()
                && entry_kinds[src_idx] == CffFdKind::Kana
            {
                entry_kinds[dst_idx] = CffFdKind::Kana;
            }
        }
    }

    let mut active_kinds = vec![CffFdKind::Ideograph];
    if multi_fd {
        for candidate in [CffFdKind::Kana, CffFdKind::Halfwidth] {
            if entry_kinds.contains(&candidate) {
                active_kinds.push(candidate);
            }
        }
    }

    let kind_to_fd_idx = |kind: CffFdKind| -> u8 {
        active_kinds
            .iter()
            .position(|&k| k == kind)
            .unwrap_or(0) as u8
    };

    let (notdef_def_w, notdef_nom_w) = CffFdKind::Ideograph.default_nominal_widths(m);
    let notdef_glyph = bezpath_to_cff_glyph_configured(
        ".notdef",
        &notdef_kage_path(),
        m,
        None,
        notdef_def_w,
        notdef_nom_w,
        cff_hint,
        simplify,
        0,
    )?;

    #[cfg(feature = "parallel")]
    let built_entries: Vec<CffGlyphData> = {
        use rayon::prelude::*;
        entries
            .par_iter()
            .zip(entry_kinds.par_iter())
            .map(|(entry, &kind)| {
                let fd_idx = kind_to_fd_idx(kind);
                let (def_w, nom_w) = kind.default_nominal_widths(m);
                crate::cff::bezpath_to_cff_glyph_with_trim(
                    &entry.name,
                    &entry.path,
                    m,
                    entry.advance_width,
                    def_w,
                    nom_w,
                    cff_hint,
                    simplify,
                    fd_idx,
                    trim_retraces,
                )
            })
            .collect::<Result<Vec<_>, _>>()?
    };

    #[cfg(not(feature = "parallel"))]
    let built_entries: Vec<CffGlyphData> = entries
        .iter()
        .zip(entry_kinds.iter())
        .map(|(entry, &kind)| {
            let fd_idx = kind_to_fd_idx(kind);
            let (def_w, nom_w) = kind.default_nominal_widths(m);
            crate::cff::bezpath_to_cff_glyph_with_trim(
                &entry.name,
                &entry.path,
                m,
                entry.advance_width,
                def_w,
                nom_w,
                cff_hint,
                simplify,
                fd_idx,
                trim_retraces,
            )
        })
        .collect::<Result<Vec<_>, _>>()?;

    let glyph_bboxes: Vec<Option<Bbox>> = built_entries.iter().map(|g| g.bbox).collect();
    let shared = build_shared_tables(
        entries,
        ivs_mappings,
        options,
        notdef_glyph.bbox,
        &glyph_bboxes,
        0,
    )?;

    let mut cff_glyphs = Vec::with_capacity(total_glyphs);
    cff_glyphs.push(notdef_glyph);
    cff_glyphs.extend(built_entries);

    let glyph_fds: Vec<u8> = cff_glyphs.iter().map(|g| g.fd_index).collect();
    let mut fd_specs: Vec<CffFdSpec> = Vec::with_capacity(active_kinds.len());
    let force_bold = options.weight_class >= 700;

    for (fd_idx, &kind) in active_kinds.iter().enumerate() {
        let (def_w, nom_w) = kind.default_nominal_widths(m);
        let private_hints = match cff_hint {
            CffHinting::None => None,
            CffHinting::Auto => {
                let fd_glyph_refs: Vec<&CffGlyphData> = cff_glyphs
                    .iter()
                    .filter(|g| usize::from(g.fd_index) == fd_idx)
                    .collect();
                Some(CffPrivateHintParams::from_glyphs_for_fd(
                    &fd_glyph_refs,
                    &cff_glyphs,
                    m,
                    force_bold,
                    kind,
                ))
            }
        };
        fd_specs.push(CffFdSpec {
            name_suffix: kind.name_suffix().to_string(),
            default_width_x: def_w,
            nominal_width_x: nom_w,
            private_hints,
            local_subrs: Vec::new(),
        });
    }

    let global_subrs = if options.cff_subroutinize {
        let glyph_items: Vec<Vec<_>> = cff_glyphs
            .iter_mut()
            .map(|g| std::mem::take(&mut g.items))
            .collect();
        let mut subr_res =
            crate::cff_subr::subroutinize_charstrings(&glyph_items, &glyph_fds, fd_specs.len());
        for (g, cs) in cff_glyphs.iter_mut().zip(subr_res.charstrings) {
            g.charstring = cs;
        }
        for (fd_spec, local) in fd_specs.iter_mut().zip(subr_res.local_subrs.drain(..)) {
            fd_spec.local_subrs = local;
        }
        subr_res.global_subrs
    } else {
        Vec::new()
    };

    let cff_bytes = build_cff_table_configured(
        &shared.ps_name,
        &shared.glyph_order,
        &cff_glyphs,
        m,
        shared.font_bbox,
        &options.version_str,
        &options.family_name,
        &shared.full_name,
        &options.copyright,
        &fd_specs,
        &glyph_fds,
        &global_subrs,
        options.cff_keying,
    )?;

    let num_glyphs = total_glyphs as u16;
    let maxp = Maxp::new(num_glyphs);
    let post = Post {
        version: Version16Dot16::VERSION_3_0,
        ..Default::default()
    };

    let mut builder = FontBuilder::new();
    builder
        .add_table(&shared.head)
        .map_err(|e| FontBuildError::Build(format!("head: {e}")))?
        .add_table(&shared.hhea)
        .map_err(|e| FontBuildError::Build(format!("hhea: {e}")))?
        .add_table(&maxp)
        .map_err(|e| FontBuildError::Build(format!("maxp: {e}")))?
        .add_table(&shared.os2)
        .map_err(|e| FontBuildError::Build(format!("OS/2: {e}")))?
        .add_table(&shared.hmtx)
        .map_err(|e| FontBuildError::Build(format!("hmtx: {e}")))?
        .add_table(&shared.vhea)
        .map_err(|e| FontBuildError::Build(format!("vhea: {e}")))?
        .add_table(&shared.vmtx)
        .map_err(|e| FontBuildError::Build(format!("vmtx: {e}")))?
        .add_table(&shared.cmap)
        .map_err(|e| FontBuildError::Build(format!("cmap: {e}")))?
        .add_table(&shared.name)
        .map_err(|e| FontBuildError::Build(format!("name: {e}")))?
        .add_table(&post)
        .map_err(|e| FontBuildError::Build(format!("post: {e}")))?
        .add_raw(Tag::new(b"CFF "), cff_bytes);

    if options.emit_vorg {
        let vorg_bytes = build_vorg_table(m.ascender, &shared.vorg_overrides);
        builder.add_raw(Tag::new(b"VORG"), vorg_bytes);
    }
    if let Some(ref gsub) = shared.gsub {
        builder
            .add_table(gsub)
            .map_err(|e| FontBuildError::Build(format!("GSUB: {e}")))?;
    }
    if let Some(ref gpos) = shared.gpos {
        builder
            .add_table(gpos)
            .map_err(|e| FontBuildError::Build(format!("GPOS: {e}")))?;
    }

    Ok(builder.build())
}

fn build_cmap14(
    ivs_mappings: &[IvsMapping],
    name_to_gid: &HashMap<String, u16>,
    char_to_gid: &HashMap<char, u16>,
) -> Option<Cmap14> {
    if ivs_mappings.is_empty() {
        return None;
    }

    // Group by selector codepoint -> sorted base codepoint -> gid
    let mut by_selector: BTreeMap<u32, BTreeMap<u32, u16>> = BTreeMap::new();
    for m in ivs_mappings {
        let Some(&gid) = name_to_gid.get(m.glyph_name.as_str()) else {
            continue;
        };
        let vs = m.selector as u32;
        let base = m.base as u32;
        if vs <= 0xFF_FFFF && base <= 0xFF_FFFF {
            by_selector.entry(vs).or_default().insert(base, gid);
        }
    }

    if by_selector.is_empty() {
        return None;
    }

    let mut selectors = Vec::with_capacity(by_selector.len());
    for (vs, entries) in by_selector {
        let mut default_bases: Vec<u32> = Vec::new();
        let mut non_default: Vec<UvsMapping> = Vec::new();

        for (base_u32, gid) in entries {
            let base_ch = char::from_u32(base_u32);
            let default_gid = base_ch.and_then(|c| char_to_gid.get(&c).copied());
            if default_gid == Some(gid) {
                default_bases.push(base_u32);
            } else {
                non_default.push(UvsMapping::new(Uint24::new(base_u32), gid));
            }
        }

        let default_uvs = if default_bases.is_empty() {
            None
        } else {
            let mut ranges: Vec<UnicodeRange> = Vec::new();
            let mut start = default_bases[0];
            let mut count: u8 = 0;
            for &b in default_bases.iter().skip(1) {
                if b == start + u32::from(count) + 1 && count < u8::MAX {
                    count += 1;
                } else {
                    ranges.push(UnicodeRange::new(Uint24::new(start), count));
                    start = b;
                    count = 0;
                }
            }
            ranges.push(UnicodeRange::new(Uint24::new(start), count));
            Some(DefaultUvs::new(ranges.len() as u32, ranges))
        };

        let non_default_uvs = if non_default.is_empty() {
            None
        } else {
            Some(NonDefaultUvs::new(non_default.len() as u32, non_default))
        };

        selectors.push(VariationSelector::new(
            Uint24::new(vs),
            default_uvs,
            non_default_uvs,
        ));
    }

    Some(Cmap14::new(selectors))
}
