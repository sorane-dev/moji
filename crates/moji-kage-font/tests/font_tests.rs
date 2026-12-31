use kurbo::{BezPath, PathEl};
use moji_kage_engine::{RenderOptions, render_glyph};
use moji_kage_font::{FontBuildOptions, GlyphEntry, IvsMapping, build_ttf};
use moji_kage_format::MemoryGlyphStore;
use read_fonts::{FontRef, TableProvider};
use skrifa::MetadataProvider;
use skrifa::charmap::MapVariant;
use skrifa::instance::{LocationRef, Size};
use skrifa::outline::{DrawSettings, OutlinePen};
use tiny_skia::{FillRule, Paint, PathBuilder, Pixmap, Transform};

struct SkiaPen(PathBuilder);

impl OutlinePen for SkiaPen {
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

fn rasterize_kage_path(path: &BezPath, size: u32) -> Vec<u8> {
    let mut pixmap = Pixmap::new(size, size).unwrap();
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
    let skia_path = pb.finish().unwrap();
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

#[test]
fn builds_and_roundtrips_ttf_with_ivs_and_plane16() {
    let mut store = MemoryGlyphStore::new();
    store.insert("u4e00-j", "1:0:0:14:101:186:101");
    store.insert("u8fba-j", "1:0:2:32:33:143:33$4:22:5:143:33:12:167:174:167");
    store.insert(
        "u8fba-var",
        "1:0:2:38:38:150:38$4:22:5:150:38:20:170:178:170",
    );
    store.insert(
        "jgj-000001",
        "1:12:13:42:46:42:154$1:2:2:42:46:158:46$1:22:23:158:46:158:154$1:2:2:42:154:158:154",
    );

    let opts = RenderOptions::default();
    let p_one = render_glyph(&store, "u4e00-j", &opts).unwrap();
    let p_hen = render_glyph(&store, "u8fba-j", &opts).unwrap();
    let p_hen_v = render_glyph(&store, "u8fba-var", &opts).unwrap();
    let p_gj = render_glyph(&store, "jgj-000001", &opts).unwrap();

    let entries = vec![
        GlyphEntry {
            name: "mj000001".into(),
            path: p_one,
            codepoints: vec!['\u{4E00}'],
            advance_width: None,
            advance_height: None,
            has_overlaps: None,
        },
        GlyphEntry {
            name: "mj000002".into(),
            path: p_hen.clone(),
            codepoints: vec!['\u{8FBA}'],
            advance_width: None,
            advance_height: None,
            has_overlaps: None,
        },
        GlyphEntry {
            name: "mj000003".into(),
            path: p_hen_v,
            codepoints: vec![],
            advance_width: None,
            advance_height: None,
            has_overlaps: None,
        },
        GlyphEntry {
            name: "gj000001".into(),
            path: p_gj,
            codepoints: vec!['\u{100000}'],
            advance_width: None,
            advance_height: None,
            has_overlaps: None,
        },
    ];
    let ivs = vec![
        IvsMapping {
            base: '\u{8FBA}',
            selector: '\u{E0100}',
            glyph_name: "mj000002".into(),
        },
        IvsMapping {
            base: '\u{8FBA}',
            selector: '\u{E0101}',
            glyph_name: "mj000003".into(),
        },
    ];

    let bytes = build_ttf(&entries, &ivs, &FontBuildOptions::default()).unwrap();
    let font = FontRef::new(&bytes).unwrap();

    // Verify cmap lookups including BMP, Plane 16, and IVS
    let charmap = font.charmap();
    assert_eq!(charmap.map('\u{4E00}').unwrap().to_u32(), 1);
    assert_eq!(charmap.map('\u{8FBA}').unwrap().to_u32(), 2);
    assert_eq!(charmap.map('\u{100000}').unwrap().to_u32(), 4);
    assert_eq!(
        charmap.map_variant('\u{8FBA}', '\u{E0100}'),
        Some(MapVariant::UseDefault)
    );
    assert_eq!(
        charmap
            .map_variant('\u{8FBA}', '\u{E0101}')
            .map(|v| match v {
                MapVariant::Variant(g) => g.to_u32(),
                MapVariant::UseDefault => 0,
            }),
        Some(3)
    );

    // Verify post v2 glyph names
    let post = font.post().unwrap();
    assert_eq!(
        post.glyph_name(read_fonts::types::GlyphId16::new(4)),
        Some("gj000001")
    );

    // Verify rasterized TTF outline matches direct BezPath rasterization closely (IoU > 0.97)
    let size = 128u32;
    let direct_pix = rasterize_kage_path(&p_hen, size);

    let outlines = font.outline_glyphs();
    let glyph = outlines.get(skrifa::GlyphId::new(2)).unwrap();
    let mut pen = SkiaPen(PathBuilder::new());
    glyph
        .draw(
            DrawSettings::unhinted(Size::new(size as f32), LocationRef::default()),
            &mut pen,
        )
        .unwrap();
    let skia_path = pen.0.finish().unwrap();
    let mut pix = Pixmap::new(size, size).unwrap();
    let mut paint = Paint::default();
    paint.set_color_rgba8(255, 255, 255, 255);
    paint.anti_alias = true;
    let asc = 1802.0 / 2048.0 * size as f32;
    pix.fill_path(
        &skia_path,
        &paint,
        FillRule::Winding,
        Transform::from_scale(1.0, -1.0).post_translate(0.0, asc),
        None,
    );
    let font_pix: Vec<u8> = pix.data().iter().skip(3).step_by(4).copied().collect();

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
    let iou = inter as f64 / union as f64;
    assert!(iou > 0.97, "TTF roundtrip IoU too low: {iou:.4}");
}

#[test]
fn compute_unicode_ranges_sets_expected_bits() {
    let (r0, r1, r2, r3) =
        moji_kage_font::compute_unicode_ranges(['A', 'あ', 'ア', '漢', '\u{100000}', '\u{FF71}']);
    assert_ne!(r0 & (1 << 0), 0, "Basic Latin bit 0 missing");
    assert_ne!(r1 & (1 << (49 - 32)), 0, "Hiragana bit 49 missing");
    assert_ne!(r1 & (1 << (50 - 32)), 0, "Katakana bit 50 missing");
    assert_ne!(r1 & (1 << (57 - 32)), 0, "Non-Plane 0 bit 57 missing");
    assert_ne!(r1 & (1 << (59 - 32)), 0, "CJK Unified bit 59 missing");
    assert_ne!(r2 & (1 << (68 - 64)), 0, "Half/Fullwidth bit 68 missing");
    assert_ne!(r2 & (1 << (90 - 64)), 0, "Supp PUA bit 90 missing");
    assert_eq!(r3, 0);

    let (_, ex_r1, _, _) =
        moji_kage_font::compute_unicode_ranges(['\u{31C0}', '\u{1B001}', '\u{323B0}']);
    assert_ne!(ex_r1 & (1 << (49 - 32)), 0, "Kana Supp bit 49 missing");
    assert_ne!(ex_r1 & (1 << (57 - 32)), 0, "Ext J/Kana Non-Plane 0 bit 57 missing");
    assert_ne!(ex_r1 & (1 << (59 - 32)), 0, "CJK Strokes/Ext J bit 59 missing");
}

#[test]
fn emits_japanese_name_halfwidth_hmtx_and_per_glyph_overlaps() {
    let mut store = MemoryGlyphStore::new();
    store.insert(
        "u0041",
        "1:0:0:25:30:25:170$1:0:0:25:30:75:30$1:0:0:75:30:75:170$1:0:0:25:100:75:100",
    );
    store.insert("u4e00-j", "1:0:0:14:101:186:101");

    let opts = RenderOptions::default();
    let p_a = render_glyph(&store, "u0041", &opts).unwrap();
    let p_one = render_glyph(&store, "u4e00-j", &opts).unwrap();

    let entries = vec![
        GlyphEntry {
            name: "u0041".into(),
            path: p_a,
            codepoints: vec!['A'],
            advance_width: Some(1024),
            advance_height: None,
            has_overlaps: Some(false),
        },
        GlyphEntry {
            name: "u4e00-j".into(),
            path: p_one,
            codepoints: vec!['一'],
            advance_width: Some(2048),
            advance_height: None,
            has_overlaps: Some(true),
        },
    ];

    let build_opts = FontBuildOptions {
        family_name: "Bunsen Mincho Test".into(),
        family_name_ja: Some("文選明朝テスト".into()),
        has_overlaps: true,
        panose: [2, 2, 5, 0, 0, 0, 0, 0, 0, 0],
        ..Default::default()
    };
    let bytes = build_ttf(&entries, &[], &build_opts).unwrap();
    let font = FontRef::new(&bytes).unwrap();

    // Check Japanese (0x0411) and English (0x0409) family name records
    let name_tbl = font.name().unwrap();
    let str_data = name_tbl.string_data();
    let mut has_en = false;
    let mut has_ja = false;
    for rec in name_tbl.name_record() {
        if rec.name_id() == read_fonts::types::NameId::FAMILY_NAME {
            let s: String = rec.string(str_data).unwrap().chars().collect();
            if rec.language_id() == 0x0409 && s == "Bunsen Mincho Test" {
                has_en = true;
            }
            if rec.language_id() == 0x0411 && s == "文選明朝テスト" {
                has_ja = true;
            }
        }
    }
    assert!(has_en && has_ja, "missing expected EN/JA family names");

    // Check hmtx halfwidth (1024) and fullwidth (2048)
    let hmtx = font.hmtx().unwrap();
    assert_eq!(hmtx.advance(skrifa::GlyphId::new(1)), Some(1024));
    assert_eq!(hmtx.advance(skrifa::GlyphId::new(2)), Some(2048));

    // Check per-glyph overlap bit on GID 1 (false) and GID 2 (true)
    let glyf = font.glyf().unwrap();
    let loca = font.loca(None).unwrap();
    let g1 = loca.get_glyf(skrifa::GlyphId::new(1), &glyf).unwrap();
    let g2 = loca.get_glyf(skrifa::GlyphId::new(2), &glyf).unwrap();
    match g1 {
        Some(read_fonts::tables::glyf::Glyph::Simple(sg)) => {
            assert!(!sg.has_overlapping_contours())
        }
        _ => panic!("unexpected non-simple g1"),
    }
    match g2 {
        Some(read_fonts::tables::glyf::Glyph::Simple(sg)) => {
            assert!(sg.has_overlapping_contours())
        }
        _ => panic!("unexpected non-simple g2"),
    }

    // Check TooManyGlyphs guard at 65535 user entries (+1 .notdef = 65536 > u16::MAX)
    let empty_entries: Vec<GlyphEntry> = (0..65535)
        .map(|i| GlyphEntry {
            name: format!("g{i}"),
            path: BezPath::new(),
            codepoints: vec![],
            advance_width: None,
            advance_height: None,
            has_overlaps: None,
        })
        .collect();
    assert!(matches!(
        build_ttf(&empty_entries, &[], &build_opts),
        Err(moji_kage_font::FontBuildError::TooManyGlyphs { count: 65536 })
    ));
}

#[cfg(all(feature = "verify", feature = "verify-raster"))]
#[test]
fn verify_ttf_and_raster_parity_succeed_on_mincho_and_gothic() {
    let mut store = MemoryGlyphStore::new();
    store.insert("u4e00-j", "1:0:0:14:101:186:101");
    store.insert("u8fba-j", "1:0:2:32:33:143:33$4:22:5:143:33:12:167:174:167");
    store.insert(
        "u8fba-var",
        "1:0:2:38:38:150:38$4:22:5:150:38:20:170:178:170",
    );

    let opts = RenderOptions::default();
    let p_one = render_glyph(&store, "u4e00-j", &opts).unwrap();
    let p_hen = render_glyph(&store, "u8fba-j", &opts).unwrap();
    let p_hen_v = render_glyph(&store, "u8fba-var", &opts).unwrap();

    let entries = vec![
        GlyphEntry {
            name: "mj000001".into(),
            path: p_one.clone(),
            codepoints: vec!['\u{4E00}'],
            advance_width: Some(2048),
            advance_height: None,
            has_overlaps: Some(false),
        },
        GlyphEntry {
            name: "mj000002".into(),
            path: p_hen.clone(),
            codepoints: vec!['\u{8FBA}'],
            advance_width: Some(2048),
            advance_height: None,
            has_overlaps: None,
        },
        GlyphEntry {
            name: "mj000003".into(),
            path: p_hen_v.clone(),
            codepoints: vec![],
            advance_width: Some(2048),
            advance_height: None,
            has_overlaps: None,
        },
    ];
    let ivs = vec![
        IvsMapping {
            base: '\u{8FBA}',
            selector: '\u{E0100}',
            glyph_name: "mj000002".into(),
        },
        IvsMapping {
            base: '\u{8FBA}',
            selector: '\u{E0101}',
            glyph_name: "mj000003".into(),
        },
    ];
    let build_opts = FontBuildOptions {
        family_name: "Bunsen Mincho Verify".into(),
        family_name_ja: Some("文選明朝検証".into()),
        ..Default::default()
    };
    let ttf = build_ttf(&entries, &ivs, &build_opts).unwrap();

    let expected_cmap = vec![('\u{4E00}', "mj000001"), ('\u{8FBA}', "mj000002")];
    let report = moji_kage_font::verify_ttf(&ttf, &expected_cmap, &ivs).unwrap();
    assert_eq!(report.num_glyphs, 4);
    assert_eq!(report.checked_cmap_ok, 2);
    assert_eq!(report.checked_cmap_failed, 0);
    assert_eq!(report.checked_ivs_ok, 2);
    assert_eq!(report.checked_ivs_failed, 0);
    assert_eq!(report.outline_draw_errors, 0);
    assert_eq!(report.non_finite_coords, 0);
    assert_eq!(report.fullwidth_glyphs, 3);
    assert!(report.family_names.contains(&"文選明朝検証".to_string()));

    let samples = vec![
        ("mj000001", &p_one),
        ("mj000002", &p_hen),
        ("mj000003", &p_hen_v),
    ];
    let parity = moji_kage_font::verify_ttf_raster_parity(&ttf, &samples, 128).unwrap();
    assert_eq!(parity.sample_count, 3);
    assert!(
        parity.mean_iou > 0.98,
        "unexpected raster parity mean_iou={}",
        parity.mean_iou
    );
}

#[cfg(all(feature = "verify", feature = "verify-raster"))]
#[test]
fn builds_and_roundtrips_otf_with_cubics_ivs_and_plane16() {
    use kurbo::Shape;
    use moji_kage_engine::{GothicRenderOptions, render_gothic_glyph};
    use moji_kage_font::{FontMetrics, build_otf, verify_font, verify_font_raster_parity};

    let mut store = MemoryGlyphStore::new();
    store.insert("u4e00-j", "1:0:0:14:101:186:101");
    store.insert("u8fba-j", "1:0:2:32:33:143:33$4:22:5:143:33:12:167:174:167");
    store.insert(
        "u8fba-var",
        "1:0:2:38:38:150:38$4:22:5:150:38:20:170:178:170",
    );
    store.insert(
        "u3042",
        "1:0:2:42:44:152:40$2:0:7:98:20:92:96:94:166$4:0:7:134:68:144:140:58:162",
    );
    store.insert(
        "jgj-000001",
        "1:12:13:42:46:42:154$1:2:2:42:46:158:46$1:22:23:158:46:158:154$1:2:2:42:154:158:154",
    );
    store.insert(
        "u0041",
        "1:0:0:25:30:25:170$1:0:0:25:30:75:30$1:0:0:75:30:75:170$1:0:0:25:100:75:100",
    );

    let m_opts = RenderOptions::default();
    let g_opts = GothicRenderOptions::default();
    let p_one = render_glyph(&store, "u4e00-j", &m_opts).unwrap();
    let p_hen = render_glyph(&store, "u8fba-j", &m_opts).unwrap();
    let p_hen_v = render_glyph(&store, "u8fba-var", &m_opts).unwrap();
    let p_a_kana = render_glyph(&store, "u3042", &m_opts).unwrap();
    let p_gj = render_gothic_glyph(&store, "jgj-000001", &g_opts).unwrap();
    let p_a = render_glyph(&store, "u0041", &m_opts).unwrap();

    // Ensure test input actually contains 3rd-order CurveTo segments.
    assert!(
        p_hen
            .elements()
            .iter()
            .any(|e| matches!(e, PathEl::CurveTo(..)))
            || p_a_kana
                .elements()
                .iter()
                .any(|e| matches!(e, PathEl::CurveTo(..))),
        "expected cubic curves in test fixtures"
    );

    let make_entries = |upem: u16| {
        vec![
            GlyphEntry {
                name: "mj000001".into(),
                path: p_one.clone(),
                codepoints: vec!['\u{4E00}'],
                advance_width: Some(upem),
                advance_height: Some(upem),
                has_overlaps: None,
            },
            GlyphEntry {
                name: "mj000002".into(),
                path: p_hen.clone(),
                codepoints: vec!['\u{8FBA}'],
                advance_width: Some(upem),
                advance_height: Some(upem),
                has_overlaps: None,
            },
            GlyphEntry {
                name: "mj000003".into(),
                path: p_hen_v.clone(),
                codepoints: vec![],
                advance_width: Some(upem),
                advance_height: Some(upem),
                has_overlaps: None,
            },
            GlyphEntry {
                name: "u3042".into(),
                path: p_a_kana.clone(),
                codepoints: vec!['あ'],
                advance_width: Some(upem),
                advance_height: Some(upem),
                has_overlaps: None,
            },
            GlyphEntry {
                name: "gj000001".into(),
                path: p_gj.clone(),
                codepoints: vec!['\u{100000}'],
                advance_width: Some(upem),
                advance_height: Some(upem),
                has_overlaps: None,
            },
            GlyphEntry {
                name: "A".into(),
                path: p_a.clone(),
                codepoints: vec!['A'],
                advance_width: Some(upem / 2),
                advance_height: Some(upem),
                has_overlaps: None,
            },
        ]
    };

    let ivs = vec![
        IvsMapping {
            base: '\u{8FBA}',
            selector: '\u{E0100}',
            glyph_name: "mj000002".into(),
        },
        IvsMapping {
            base: '\u{8FBA}',
            selector: '\u{E0101}',
            glyph_name: "mj000003".into(),
        },
    ];
    let expected_cmap = vec![
        ('\u{4E00}', "mj000001"),
        ('\u{8FBA}', "mj000002"),
        ('あ', "u3042"),
        ('\u{100000}', "gj000001"),
        ('A', "A"),
    ];

    use moji_kage_font::{
        CffKeying, verify_font_raster_parity_by_gid, verify_font_with_gids,
    };

    for keying in [CffKeying::Cid, CffKeying::Name] {
        for (metrics, label) in [
            (FontMetrics::cff_default(), "1000-upem"),
            (FontMetrics::default(), "2048-upem"),
        ] {
            let upem = metrics.units_per_em;
            let opts = FontBuildOptions {
                family_name: "Bunsen Mincho OTF Test".into(),
                family_name_ja: Some("文選明朝OTFテスト".into()),
                metrics: metrics.clone(),
                cff_keying: keying,
                ..Default::default()
            };
            let entries = make_entries(upem);
            let otf = build_otf(&entries, &ivs, &opts).unwrap();
            assert_eq!(&otf[..4], b"OTTO", "{keying:?}/{label}: expected OTTO header");

            let fref = FontRef::new(&otf).unwrap();
            assert!(fref.cff().is_ok(), "{keying:?}/{label}: missing CFF table");
            assert!(fref.glyf().is_err(), "{keying:?}/{label}: unexpected glyf table");
            assert!(fref.loca(None).is_err(), "{keying:?}/{label}: unexpected loca table");

            let expected_cmap_gids = vec![
                ('\u{4E00}', 1u16),
                ('\u{8FBA}', 2u16),
                ('あ', 4u16),
                ('\u{100000}', 5u16),
                ('A', 6u16),
            ];
            let expected_ivs_gids = vec![
                ('\u{8FBA}', '\u{E0100}', 2u16),
                ('\u{8FBA}', '\u{E0101}', 3u16),
            ];

            let rep = if keying == CffKeying::Cid {
                verify_font_with_gids(&otf, &expected_cmap_gids, &expected_ivs_gids).unwrap()
            } else {
                verify_font(&otf, &expected_cmap, &ivs).unwrap()
            };
            assert_eq!(rep.outline_format, "cff", "{keying:?}/{label}");
            assert_eq!(rep.units_per_em, upem, "{keying:?}/{label}");
            assert_eq!(rep.num_glyphs, 7, "{keying:?}/{label}");
            assert_eq!(rep.checked_cmap_ok, 5, "{keying:?}/{label}");
            assert_eq!(rep.checked_cmap_failed, 0, "{keying:?}/{label}");
            assert_eq!(rep.checked_ivs_ok, 2, "{keying:?}/{label}");
            assert_eq!(rep.checked_ivs_failed, 0, "{keying:?}/{label}");
            assert_eq!(rep.outline_draw_errors, 0, "{keying:?}/{label}");
            assert_eq!(rep.hinted_draw_errors, 0, "{keying:?}/{label}");
            assert_eq!(rep.non_finite_coords, 0, "{keying:?}/{label}");
            assert_eq!(rep.halfwidth_glyphs, 1, "{keying:?}/{label}");
            assert_eq!(rep.fullwidth_glyphs, 5, "{keying:?}/{label}");
            assert!(
                rep.total_cubic_commands > 0,
                "{keying:?}/{label}: expected native cubics"
            );
            assert_eq!(
                rep.total_quad_commands, 0,
                "{keying:?}/{label}: OTF must not emit quadratic curves"
            );
            let ch = rep.cff_hinting.as_ref().unwrap();
            if keying == CffKeying::Cid {
                assert!(ch.is_cid);
                assert_eq!(ch.fd_count, 3);
                assert_eq!(ch.fd_private_dicts[0].language_group, Some(1));
                assert_eq!(ch.fd_private_dicts[1].language_group, Some(1));
                assert_eq!(ch.fd_private_dicts[2].language_group, Some(0));
            } else {
                assert!(!ch.is_cid);
                assert_eq!(ch.fd_count, 1);
            }

            let samples_name = vec![
                ("mj000001", &p_one),
                ("mj000002", &p_hen),
                ("mj000003", &p_hen_v),
                ("u3042", &p_a_kana),
                ("gj000001", &p_gj),
                ("A", &p_a),
            ];
            let samples_gid = vec![
                (1u16, "mj000001", &p_one),
                (2u16, "mj000002", &p_hen),
                (3u16, "mj000003", &p_hen_v),
                (4u16, "u3042", &p_a_kana),
                (5u16, "gj000001", &p_gj),
                (6u16, "A", &p_a),
            ];
            let parity = if keying == CffKeying::Cid {
                verify_font_raster_parity_by_gid(&otf, &samples_gid, 128).unwrap()
            } else {
                verify_font_raster_parity(&otf, &samples_name, 128).unwrap()
            };
            assert_eq!(parity.sample_count, 6, "{keying:?}/{label}");
            assert!(
                parity.mean_iou > 0.98 && parity.min_iou > 0.96,
                "{keying:?}/{label}: low CFF raster parity mean={:.4} min={:.4} worst={:?}",
                parity.mean_iou,
                parity.min_iou,
                parity.worst_glyph
            );

            // Only check winding on the default pass to keep the closure clean below.
            let _ = metrics;
        }
    }

    for (metrics, label) in [
        (FontMetrics::cff_default(), "1000-upem"),
        (FontMetrics::default(), "2048-upem"),
    ] {
        let upem = metrics.units_per_em;
        let opts = FontBuildOptions {
            family_name: "Bunsen Mincho OTF Test".into(),
            family_name_ja: Some("文選明朝OTFテスト".into()),
            metrics,
            ..Default::default()
        };
        let entries = make_entries(upem);
        let otf = build_otf(&entries, &ivs, &opts).unwrap();
        let fref = FontRef::new(&otf).unwrap();

        // Verify PostScript CCW outer (>0) / CW hole (<0) winding on .notdef (GID 0)
        struct ContourCollector {
            subs: Vec<BezPath>,
            cur: Option<BezPath>,
        }
        impl OutlinePen for ContourCollector {
            fn move_to(&mut self, x: f32, y: f32) {
                if let Some(prev) = self.cur.take() {
                    self.subs.push(prev);
                }
                let mut p = BezPath::new();
                p.move_to((f64::from(x), f64::from(y)));
                self.cur = Some(p);
            }
            fn line_to(&mut self, x: f32, y: f32) {
                if let Some(ref mut p) = self.cur {
                    p.line_to((f64::from(x), f64::from(y)));
                }
            }
            fn quad_to(&mut self, cx: f32, cy: f32, x: f32, y: f32) {
                if let Some(ref mut p) = self.cur {
                    p.quad_to((f64::from(cx), f64::from(cy)), (f64::from(x), f64::from(y)));
                }
            }
            fn curve_to(&mut self, c1x: f32, c1y: f32, c2x: f32, c2y: f32, x: f32, y: f32) {
                if let Some(ref mut p) = self.cur {
                    p.curve_to(
                        (f64::from(c1x), f64::from(c1y)),
                        (f64::from(c2x), f64::from(c2y)),
                        (f64::from(x), f64::from(y)),
                    );
                }
            }
            fn close(&mut self) {
                if let Some(ref mut p) = self.cur {
                    p.close_path();
                }
            }
        }

        let mut col = ContourCollector {
            subs: Vec::new(),
            cur: None,
        };
        fref.outline_glyphs()
            .get(skrifa::GlyphId::new(0))
            .unwrap()
            .draw(
                DrawSettings::unhinted(Size::unscaled(), LocationRef::default()),
                &mut col,
            )
            .unwrap();
        if let Some(last) = col.cur.take() {
            col.subs.push(last);
        }
        assert_eq!(
            col.subs.len(),
            2,
            "{label}: .notdef has outer + inner contours"
        );
        assert!(
            col.subs[0].area() > 0.0 && col.subs[1].area() < 0.0,
            "{label}: expected PostScript CCW outer (>0) & CW hole (<0), got {}, {}",
            col.subs[0].area(),
            col.subs[1].area()
        );
    }

    // Compare TTF vs OTF metrics consistency (normalized by UPEM)
    let ttf = build_ttf(&make_entries(2048), &ivs, &FontBuildOptions::default()).unwrap();
    let otf = build_otf(
        &make_entries(1000),
        &ivs,
        &FontBuildOptions {
            metrics: FontMetrics::cff_default(),
            ..Default::default()
        },
    )
    .unwrap();
    let ttf_rep = verify_font(&ttf, &expected_cmap, &ivs).unwrap();
    let otf_rep = verify_font(&otf, &expected_cmap, &ivs).unwrap();
    assert_eq!(ttf_rep.cmap_mappings, otf_rep.cmap_mappings);
    assert_eq!(ttf_rep.ivs_mappings, otf_rep.ivs_mappings);
    assert_eq!(ttf_rep.halfwidth_glyphs, otf_rep.halfwidth_glyphs);
    assert_eq!(ttf_rep.fullwidth_glyphs, otf_rep.fullwidth_glyphs);
}

#[cfg(feature = "verify")]
#[test]
fn cff_handles_empty_glyph_widths_and_notdef_only_font() {
    use moji_kage_font::{FontMetrics, build_otf, verify_font};

    let opts = FontBuildOptions {
        metrics: FontMetrics::cff_default(),
        ..Default::default()
    };

    // Single .notdef-only OTF (uses default ISOAdobe charset offset 0)
    let min_otf = build_otf(&[], &[], &opts).unwrap();
    let min_rep = verify_font(&min_otf, &[], &[]).unwrap();
    assert_eq!(min_rep.outline_format, "cff");
    assert_eq!(min_rep.num_glyphs, 1);
    assert_eq!(min_rep.outline_draw_errors, 0);

    // Empty glyphs with 0, halfwidth (500), and fullwidth (1000) advances
    let entries = vec![
        GlyphEntry {
            name: "space".into(),
            path: BezPath::new(),
            codepoints: vec![' '],
            advance_width: Some(500),
            advance_height: Some(1000),
            has_overlaps: None,
        },
        GlyphEntry {
            name: "comb0301".into(),
            path: BezPath::new(),
            codepoints: vec!['\u{0301}'],
            advance_width: Some(0),
            advance_height: Some(1000),
            has_overlaps: None,
        },
        GlyphEntry {
            name: "u3000".into(),
            path: BezPath::new(),
            codepoints: vec!['\u{3000}'],
            advance_width: Some(1000),
            advance_height: Some(1000),
            has_overlaps: None,
        },
    ];
    let otf = build_otf(&entries, &[], &opts).unwrap();
    let expected_cmap = vec![
        (' ', "space"),
        ('\u{0301}', "comb0301"),
        ('\u{3000}', "u3000"),
    ];
    let rep = verify_font(&otf, &expected_cmap, &[]).unwrap();
    assert_eq!(rep.checked_cmap_ok, 3);
    assert_eq!(rep.empty_glyphs, 3);
    assert_eq!(rep.halfwidth_glyphs, 1);
    assert_eq!(rep.fullwidth_glyphs, 1);
    assert_eq!(rep.other_width_glyphs, 1);
    assert_eq!(rep.outline_draw_errors, 0);

    let rep_gids = moji_kage_font::verify_font_with_gids(
        &otf,
        &[(' ', 1), ('\u{0301}', 2), ('\u{3000}', 3)],
        &[],
    )
    .unwrap();
    assert_eq!(rep_gids.checked_cmap_ok, 3);
    assert_eq!(rep_gids.checked_cmap_failed, 0);

    let mut name_opts = opts;
    name_opts.cff_keying = moji_kage_font::CffKeying::Name;
    let otf_named = build_otf(&entries, &[], &name_opts).unwrap();
    let rep_named = verify_font(&otf_named, &expected_cmap, &[]).unwrap();
    assert_eq!(rep_named.checked_cmap_ok, 3);
    assert_eq!(rep_named.checked_cmap_failed, 0);
}

#[cfg(feature = "verify-raster")]
#[test]
fn truetype_stem_grid_hinting_emits_valid_tables_and_executes_cleanly() {
    use moji_kage_engine::{
        GothicParams, GothicRenderOptions, MinchoParams, RenderOptions, render_glyph,
        render_gothic_glyph,
    };
    use moji_kage_font::{TrueTypeHinting, verify_font, verify_font_raster_parity};
    use moji_kage_format::MemoryGlyphStore;
    use read_fonts::{FontRef, TableProvider, types::Tag};
    use skrifa::instance::{LocationRef, Size};
    use skrifa::outline::{
        DrawSettings, Engine, HintingInstance, HintingOptions, OutlinePen, SmoothMode, Target,
    };

    let mut store = MemoryGlyphStore::new();
    // '一', '三', '口', '永' (with curved stroke and dot)
    store.insert("u4e00", "1:0:0:18:100:182:100");
    store.insert(
        "u4e09",
        "1:0:0:35:40:165:40$1:0:0:45:100:155:100$1:0:0:20:160:180:160",
    );
    store.insert(
        "u53e3",
        "1:0:0:35:35:35:165$1:0:2:35:35:165:35$1:0:0:165:35:165:165$1:0:0:35:165:165:165",
    );
    store.insert(
        "u6c38",
        "1:0:22:100:35:100:175$1:0:2:55:75:100:75$2:7:0:100:75:65:125:25:160$4:0:0:115:80:145:125:175:160",
    );

    let m_opts = RenderOptions {
        params: MinchoParams::default(),
        max_depth: 12,
        remove_overlaps: false,
    };
    let g_opts = GothicRenderOptions {
        params: GothicParams::default(),
        max_depth: 12,
        remove_overlaps: false,
    };

    let entries = vec![
        GlyphEntry {
            name: "u4e00".into(),
            path: render_glyph(&store, "u4e00", &m_opts).unwrap(),
            codepoints: vec!['一'],
            advance_width: Some(2048),
            advance_height: Some(2048),
            has_overlaps: None,
        },
        GlyphEntry {
            name: "u4e09".into(),
            path: render_glyph(&store, "u4e09", &m_opts).unwrap(),
            codepoints: vec!['三'],
            advance_width: Some(2048),
            advance_height: Some(2048),
            has_overlaps: None,
        },
        GlyphEntry {
            name: "u53e3".into(),
            path: render_gothic_glyph(&store, "u53e3", &g_opts).unwrap(),
            codepoints: vec!['口'],
            advance_width: Some(2048),
            advance_height: Some(2048),
            has_overlaps: None,
        },
        GlyphEntry {
            name: "u6c38".into(),
            path: render_glyph(&store, "u6c38", &m_opts).unwrap(),
            codepoints: vec!['永'],
            advance_width: Some(2048),
            advance_height: Some(2048),
            has_overlaps: None,
        },
    ];

    let unhinted = build_ttf(
        &entries,
        &[],
        &FontBuildOptions {
            tt_hinting: TrueTypeHinting::None,
            ..Default::default()
        },
    )
    .unwrap();
    let hinted = build_ttf(
        &entries,
        &[],
        &FontBuildOptions {
            tt_hinting: TrueTypeHinting::StemGrid,
            ..Default::default()
        },
    )
    .unwrap();

    let u_rep = verify_font(&unhinted, &[], &[]).unwrap();
    let h_rep = verify_font(&hinted, &[], &[]).unwrap();
    assert_eq!(u_rep.max_size_of_instructions, 0);
    assert_eq!(u_rep.hinted_draw_errors, 0);
    assert!(h_rep.max_size_of_instructions > 0);
    assert_eq!(h_rep.hinted_draw_errors, 0);
    assert_eq!(h_rep.outline_draw_errors, 0);
    assert_eq!(h_rep.non_finite_coords, 0);
    assert_eq!(u_rep.total_contours, h_rep.total_contours);
    assert_eq!(u_rep.total_commands, h_rep.total_commands);
    assert_eq!(u_rep.max_points, h_rep.max_points);

    let f_unhinted = FontRef::new(&unhinted).unwrap();
    for tag in [b"fpgm", b"prep", b"cvt ", b"gasp"] {
        assert!(f_unhinted.data_for_tag(Tag::new(tag)).is_none());
    }

    let f_hinted = FontRef::new(&hinted).unwrap();
    for tag in [b"fpgm", b"prep", b"cvt ", b"gasp"] {
        assert!(f_hinted.data_for_tag(Tag::new(tag)).is_some());
    }
    let maxp_h = f_hinted.maxp().unwrap();
    assert_eq!(maxp_h.max_function_defs(), Some(1));
    assert!(maxp_h.max_size_of_instructions().unwrap_or(0) > 0);
    assert!(f_hinted.gasp().is_ok());

    // Execute bytecode pedantically across 9, 12, 14, 16, 18, 64 ppem in Smooth & Mono modes
    struct NoopPen;
    impl OutlinePen for NoopPen {
        fn move_to(&mut self, _: f32, _: f32) {}
        fn line_to(&mut self, _: f32, _: f32) {}
        fn quad_to(&mut self, _: f32, _: f32, _: f32, _: f32) {}
        fn curve_to(&mut self, _: f32, _: f32, _: f32, _: f32, _: f32, _: f32) {}
        fn close(&mut self) {}
    }
    let outlines = f_hinted.outline_glyphs();
    for target in [Target::from(SmoothMode::Normal), Target::Mono] {
        for ppem in [9.0f32, 12.0, 14.0, 16.0, 18.0, 64.0] {
            let hinter = HintingInstance::new(
                &outlines,
                Size::new(ppem),
                LocationRef::default(),
                HintingOptions {
                    engine: Engine::Interpreter,
                    target,
                },
            )
            .unwrap();
            for gid in 0..h_rep.num_glyphs {
                let og = outlines.get(skrifa::GlyphId::new(gid)).unwrap();
                let mut pen = NoopPen;
                og.draw(DrawSettings::hinted(&hinter, true), &mut pen)
                    .unwrap();
            }
        }
    }

    let samples: Vec<(&str, &kurbo::BezPath)> =
        entries.iter().map(|e| (e.name.as_str(), &e.path)).collect();
    let parity = verify_font_raster_parity(&hinted, &samples, 128).unwrap();
    assert!(parity.min_iou >= 0.95, "min_iou={}", parity.min_iou);
}

#[cfg(feature = "verify-raster")]
#[test]
fn cff_hinting_emits_valid_private_dict_stems_masks_and_hints_cleanly() {
    use moji_kage_engine::{
        GothicParams, GothicRenderOptions, MinchoParams, RenderOptions, remove_overlaps_checked,
        render_glyph, render_gothic_glyph,
    };
    use moji_kage_font::{
        CffHinting, FontMetrics, build_otf, verify_font, verify_font_raster_parity_by_gid,
    };
    use moji_kage_format::MemoryGlyphStore;
    use read_fonts::FontRef;
    use skrifa::MetadataProvider;
    use skrifa::instance::{LocationRef, Size};
    use skrifa::outline::{
        DrawSettings, Engine, HintingInstance, HintingOptions, OutlinePen, SmoothMode, Target,
    };

    let mut store = MemoryGlyphStore::new();
    // Horizontal, 3-bar counter, box, compound '明'-like overlapping bars, '永'-like stroke, curved ring, and 'H'
    store.insert("u4e00", "1:0:0:18:100:182:100");
    store.insert(
        "u4e09",
        "1:0:0:35:40:165:40$1:0:0:45:100:155:100$1:0:0:20:160:180:160",
    );
    store.insert(
        "u53e3",
        "1:0:0:35:35:35:165$1:0:2:35:35:165:35$1:0:0:165:35:165:165$1:0:0:35:165:165:165",
    );
    store.insert(
        "u660e",
        "1:0:0:20:40:80:40$1:0:0:20:95:80:95$1:0:0:20:150:80:150$1:0:2:20:40:20:150$1:0:2:80:40:80:150$1:0:0:110:42:180:42$1:0:0:110:97:180:97$1:0:0:110:152:180:152$1:0:2:110:42:110:152$1:0:2:180:42:180:152",
    );
    store.insert(
        "u6c38",
        "1:0:22:100:35:100:175$1:0:2:55:75:100:75$2:7:0:100:75:65:125:25:160$4:0:0:115:80:145:125:175:160",
    );
    store.insert(
        "u3042",
        "1:0:0:35:55:155:55$2:7:0:95:25:90:100:105:170$2:0:7:135:75:125:155:45:145",
    );
    store.insert(
        "u0048",
        "1:0:0:35:30:35:170$1:0:0:145:30:145:170$1:0:0:35:100:145:100",
    );

    let m_opts = RenderOptions {
        params: MinchoParams::default(),
        max_depth: 12,
        remove_overlaps: false,
    };
    let g_opts = GothicRenderOptions {
        params: GothicParams::default(),
        max_depth: 12,
        remove_overlaps: false,
    };

    for (style_label, clean) in [
        ("mincho-std", false),
        ("mincho-clean", true),
        ("gothic-std", false),
        ("gothic-clean", true),
    ] {
        let mut entries = Vec::new();
        for (name, ch, aw) in [
            ("u4e00", '一', 1000u16),
            ("u4e09", '三', 1000u16),
            ("u53e3", '口', 1000u16),
            ("u660e", '明', 1000u16),
            ("u6c38", '永', 1000u16),
            ("u3042", 'あ', 1000u16),
            ("u0048", 'H', 500u16),
        ] {
            let raw = if style_label.starts_with("mincho") {
                render_glyph(&store, name, &m_opts).unwrap()
            } else {
                render_gothic_glyph(&store, name, &g_opts).unwrap()
            };
            let path = if clean {
                remove_overlaps_checked(&raw).0
            } else {
                raw
            };
            entries.push(GlyphEntry {
                name: name.into(),
                path,
                codepoints: vec![ch],
                advance_width: Some(aw),
                advance_height: Some(1000),
                has_overlaps: Some(!clean),
            });
        }

        let unhinted = build_otf(
            &entries,
            &[],
            &FontBuildOptions {
                metrics: FontMetrics::cff_default(),
                cff_hinting: CffHinting::None,
                ..Default::default()
            },
        )
        .unwrap();
        let hinted = build_otf(
            &entries,
            &[],
            &FontBuildOptions {
                metrics: FontMetrics::cff_default(),
                cff_hinting: CffHinting::Auto,
                ..Default::default()
            },
        )
        .unwrap();

        let u_rep = verify_font(&unhinted, &[], &[]).unwrap();
        let h_rep = verify_font(&hinted, &[], &[]).unwrap();

        let u_ch = u_rep.cff_hinting.as_ref().unwrap();
        assert_eq!(u_ch.hinted_glyphs, 0, "{style_label}");
        assert_eq!(u_ch.std_hw, None, "{style_label}");

        let h_ch = h_rep.cff_hinting.as_ref().unwrap();
        assert!(h_ch.is_cid, "{style_label}");
        assert_eq!(h_ch.fd_count, 3, "{style_label}");
        assert_eq!(h_ch.language_group, Some(1), "{style_label}");
        assert_eq!(
            h_ch.blue_values,
            vec![-250, -250, 1100, 1100],
            "{style_label}"
        );
        assert!(h_ch.std_hw.is_some(), "{style_label}");
        assert!(h_ch.std_vw.is_some(), "{style_label}");
        assert!(h_ch.hinted_glyphs > 0, "{style_label}");
        assert!(h_ch.hintmask_glyphs > 0, "{style_label}");
        assert!(h_ch.cntrmask_glyphs > 0, "{style_label}");

        assert_eq!(h_rep.outline_draw_errors, 0, "{style_label}");
        assert_eq!(h_rep.hinted_draw_errors, 0, "{style_label}");
        assert_eq!(h_rep.non_finite_coords, 0, "{style_label}");
        assert_eq!(u_rep.total_contours, h_rep.total_contours, "{style_label}");
        assert_eq!(u_rep.total_commands, h_rep.total_commands, "{style_label}");

        let samples: Vec<(u16, &str, &kurbo::BezPath)> = entries
            .iter()
            .enumerate()
            .map(|(i, e)| ((i + 1) as u16, e.name.as_str(), &e.path))
            .collect();
        let u_parity = verify_font_raster_parity_by_gid(&unhinted, &samples, 128).unwrap();
        let h_parity = verify_font_raster_parity_by_gid(&hinted, &samples, 128).unwrap();
        assert!(
            h_parity.min_iou >= 0.96,
            "{style_label}: min_iou={}",
            h_parity.min_iou
        );
        assert!(
            (u_parity.mean_iou - h_parity.mean_iou).abs() < 1e-4,
            "{style_label}: unscaled outlines must be identical"
        );

        #[derive(Default)]
        struct CollectY(Vec<f32>);
        impl OutlinePen for CollectY {
            fn move_to(&mut self, _: f32, y: f32) {
                self.0.push(y);
            }
            fn line_to(&mut self, _: f32, y: f32) {
                self.0.push(y);
            }
            fn quad_to(&mut self, _: f32, cy: f32, _: f32, y: f32) {
                self.0.push(cy);
                self.0.push(y);
            }
            fn curve_to(&mut self, _: f32, cy1: f32, _: f32, cy2: f32, _: f32, y: f32) {
                self.0.push(cy1);
                self.0.push(cy2);
                self.0.push(y);
            }
            fn close(&mut self) {}
        }

        let f_unhinted = FontRef::new(&unhinted).unwrap();
        let f_hinted = FontRef::new(&hinted).unwrap();
        let u_outlines = f_unhinted.outline_glyphs();
        let h_outlines = f_hinted.outline_glyphs();

        for target in [Target::from(SmoothMode::Normal), Target::Mono] {
            for ppem in [9.0f32, 10.0, 12.0, 14.0, 16.0, 18.0, 64.0] {
                let hinter = HintingInstance::new(
                    &h_outlines,
                    Size::new(ppem),
                    LocationRef::default(),
                    HintingOptions {
                        engine: Engine::Interpreter,
                        target,
                    },
                )
                .unwrap();
                for gid in 0..h_rep.num_glyphs {
                    let og = h_outlines
                        .get(skrifa::GlyphId::new(gid))
                        .unwrap();
                    let mut p = CollectY::default();
                    og.draw(DrawSettings::hinted(&hinter, false), &mut p)
                        .unwrap();
                }
            }
        }

        // Verify active Y grid-fitting at 12 ppem: hinted Y differs from unscaled*12/1000
        let h12 = HintingInstance::new(
            &h_outlines,
            Size::new(12.0),
            LocationRef::default(),
            HintingOptions {
                engine: Engine::Interpreter,
                target: SmoothMode::Normal.into(),
            },
        )
        .unwrap();
        let gid_san = f_hinted.charmap().map('三').unwrap();
        let mut hy = CollectY::default();
        h_outlines
            .get(gid_san)
            .unwrap()
            .draw(DrawSettings::hinted(&h12, false), &mut hy)
            .unwrap();
        let mut uy = CollectY::default();
        u_outlines
            .get(gid_san)
            .unwrap()
            .draw(
                DrawSettings::unhinted(Size::new(12.0), LocationRef::default()),
                &mut uy,
            )
            .unwrap();
        assert_eq!(hy.0.len(), uy.0.len());
        let max_y_shift =
            hy.0.iter()
                .zip(uy.0.iter())
                .map(|(a, b)| (a - b).abs())
                .fold(0.0f32, f32::max);
        assert!(
            max_y_shift > 0.05,
            "{style_label}: expected active CFF Y grid-fitting shift at 12 ppem, got {max_y_shift}"
        );
    }
}

#[cfg(feature = "verify-raster")]
#[test]
fn cff_subroutinization_preserves_exact_unhinted_and_hinted_skrifa_outlines() {
    use moji_kage_engine::{RenderOptions, render_glyph};
    use moji_kage_font::{CffHinting, CffKeying, FontMetrics, build_otf, verify_font_with_gids};
    use moji_kage_format::MemoryGlyphStore;
    use read_fonts::FontRef;
    use skrifa::MetadataProvider;
    use skrifa::instance::{LocationRef, Size};
    use skrifa::outline::{DrawSettings, Engine, HintingInstance, HintingOptions, OutlinePen, SmoothMode};

    #[derive(Default, PartialEq, Debug)]
    struct CmdLog(Vec<(u8, Vec<i32>)>);

    impl OutlinePen for CmdLog {
        fn move_to(&mut self, x: f32, y: f32) {
            self.0
                .push((0, vec![(x * 1000.0).round() as i32, (y * 1000.0).round() as i32]));
        }
        fn line_to(&mut self, x: f32, y: f32) {
            self.0
                .push((1, vec![(x * 1000.0).round() as i32, (y * 1000.0).round() as i32]));
        }
        fn quad_to(&mut self, cx0: f32, cy0: f32, x: f32, y: f32) {
            self.0.push((
                2,
                vec![
                    (cx0 * 1000.0).round() as i32,
                    (cy0 * 1000.0).round() as i32,
                    (x * 1000.0).round() as i32,
                    (y * 1000.0).round() as i32,
                ],
            ));
        }
        fn curve_to(&mut self, cx0: f32, cy0: f32, cx1: f32, cy1: f32, x: f32, y: f32) {
            self.0.push((
                3,
                vec![
                    (cx0 * 1000.0).round() as i32,
                    (cy0 * 1000.0).round() as i32,
                    (cx1 * 1000.0).round() as i32,
                    (cy1 * 1000.0).round() as i32,
                    (x * 1000.0).round() as i32,
                    (y * 1000.0).round() as i32,
                ],
            ));
        }
        fn close(&mut self) {
            self.0.push((4, Vec::new()));
        }
    }

    // Build glyphs sharing repeated parts (so subroutinizer gets both cross-FD and single-FD subrs)
    let mut store = MemoryGlyphStore::new();
    store.insert("part_tri", "1:0:0:20:30:180:30$1:0:0:20:90:180:90$2:0:0:100:25:100:175");
    store.insert("part_cross", "1:0:0:15:100:185:100$2:0:0:100:15:100:185$3:0:0:95:30:70:90:30:150");
    store.insert("u4e00_a", "99:0:0:0:0:200:200:part_tri");
    store.insert("u4e00_b", "99:0:0:0:0:200:200:part_tri$1:0:0:30:160:170:160");
    store.insert("u4e00_c", "99:0:0:0:0:200:200:part_cross");
    store.insert("u4e00_d", "99:0:0:0:0:200:200:part_cross$1:0:0:40:180:160:180");
    store.insert("u4e00_e", "99:0:0:0:0:200:200:part_tri$99:0:0:0:0:200:200:part_cross");
    // Kana and Halfwidth also referencing part_tri so GlobalSubrs triggers alongside LocalSubrs
    store.insert("u3042_k", "99:0:0:0:0:200:200:part_tri$6:0:0:60:40:120:90:90:160");
    store.insert("hw_a", "99:0:0:0:0:200:200:part_tri");

    let cases: &[(&str, char, u16)] = &[
        ("u4e00_a", '一', 1000),
        ("u4e00_b", '丁', 1000),
        ("u4e00_c", '七', 1000),
        ("u4e00_d", '万', 1000),
        ("u4e00_e", '丈', 1000),
        ("u3042_k", 'あ', 1000),
        ("hw_a", 'A', 500),
    ];

    let render_opts = RenderOptions::default();
    let entries: Vec<GlyphEntry> = cases
        .iter()
        .map(|&(name, ch, aw)| {
            let path = render_glyph(&store, name, &render_opts).unwrap();
            GlyphEntry {
                name: name.to_string(),
                path,
                codepoints: vec![ch],
                advance_width: Some(aw),
                advance_height: Some(1000),
                has_overlaps: None,
            }
        })
        .collect();
    let expected_gids: Vec<(char, u16)> = cases
        .iter()
        .enumerate()
        .map(|(i, &(_, ch, _))| (ch, (i + 1) as u16))
        .collect();

    for keying in [CffKeying::Cid, CffKeying::Name] {
        let unsubr_opts = FontBuildOptions {
            metrics: FontMetrics::cff_default(),
            cff_keying: keying,
            cff_simplify: true,
            cff_subroutinize: false,
            cff_hinting: CffHinting::Auto,
            ..Default::default()
        };

        let mut subr_opts = unsubr_opts.clone();
        subr_opts.cff_subroutinize = true;

        let otf_plain = build_otf(&entries, &[], &unsubr_opts).unwrap();
        let otf_subr = build_otf(&entries, &[], &subr_opts).unwrap();

        assert!(
            otf_subr.len() < otf_plain.len(),
            "{keying:?}: subroutinized OTF ({}) should be smaller than unsubroutinized ({})",
            otf_subr.len(),
            otf_plain.len()
        );

        let v = verify_font_with_gids(&otf_subr, &expected_gids, &[]).unwrap();
        assert_eq!(v.checked_cmap_ok, cases.len());
        assert_eq!(v.outline_draw_errors, 0);

        let hint_rep = v.cff_hinting.expect("expected CFF hinting/subr report");
        assert!(
            hint_rep.global_subrs + hint_rep.local_subrs_total > 0,
            "{keying:?}: expected emitted global or local subrs"
        );
        if keying == CffKeying::Cid {
            assert!(hint_rep.global_subrs > 0, "expected cross-FD GlobalSubrs");
            assert!(hint_rep.local_subrs_total > 0, "expected FD-specific LocalSubrs");
        }

        let f_plain = FontRef::new(&otf_plain).unwrap();
        let f_subr = FontRef::new(&otf_subr).unwrap();
        let o_plain = f_plain.outline_glyphs();
        let o_subr = f_subr.outline_glyphs();

        let h_plain = HintingInstance::new(
            &o_plain,
            Size::new(14.0),
            LocationRef::default(),
            HintingOptions {
                engine: Engine::Interpreter,
                target: SmoothMode::Normal.into(),
            },
        )
        .unwrap();
        let h_subr = HintingInstance::new(
            &o_subr,
            Size::new(14.0),
            LocationRef::default(),
            HintingOptions {
                engine: Engine::Interpreter,
                target: SmoothMode::Normal.into(),
            },
        )
        .unwrap();

        for gid in 0..=cases.len() as u16 {
            let gid = skrifa::GlyphId::from(gid);
            let mut log_u_plain = CmdLog::default();
            let mut log_u_subr = CmdLog::default();
            o_plain
                .get(gid)
                .unwrap()
                .draw(
                    DrawSettings::unhinted(Size::unscaled(), LocationRef::default()),
                    &mut log_u_plain,
                )
                .unwrap();
            o_subr
                .get(gid)
                .unwrap()
                .draw(
                    DrawSettings::unhinted(Size::unscaled(), LocationRef::default()),
                    &mut log_u_subr,
                )
                .unwrap();
            assert_eq!(
                log_u_plain, log_u_subr,
                "{keying:?}: unhinted outline mismatch at {gid:?}"
            );

            let mut log_h_plain = CmdLog::default();
            let mut log_h_subr = CmdLog::default();
            o_plain
                .get(gid)
                .unwrap()
                .draw(DrawSettings::hinted(&h_plain, false), &mut log_h_plain)
                .unwrap();
            o_subr
                .get(gid)
                .unwrap()
                .draw(DrawSettings::hinted(&h_subr, false), &mut log_h_subr)
                .unwrap();
            assert_eq!(
                log_h_plain, log_h_subr,
                "{keying:?}: hinted 14ppem outline mismatch at {gid:?}"
            );
        }
    }
}

#[cfg(feature = "verify-raster")]
#[test]
fn packs_cid_subroutinized_otc_and_ttc_collections_preserving_face_outlines() {
    use moji_kage_engine::{RenderOptions, render_glyph};
    use moji_kage_font::{
        CffHinting, CffKeying, FontMetrics, TrueTypeHinting, build_otf, build_sfnt_collection,
        build_ttf, verify_collection,
    };
    use moji_kage_format::MemoryGlyphStore;
    use read_fonts::{CollectionRef, FontRef};
    use skrifa::MetadataProvider;
    use skrifa::instance::{LocationRef, Size};
    use skrifa::outline::{DrawSettings, OutlinePen};

    #[derive(Default, PartialEq, Debug)]
    struct PathLog(Vec<(u8, Vec<i32>)>);

    impl OutlinePen for PathLog {
        fn move_to(&mut self, x: f32, y: f32) {
            self.0
                .push((0, vec![(x * 100.0).round() as i32, (y * 100.0).round() as i32]));
        }
        fn line_to(&mut self, x: f32, y: f32) {
            self.0
                .push((1, vec![(x * 100.0).round() as i32, (y * 100.0).round() as i32]));
        }
        fn quad_to(&mut self, cx0: f32, cy0: f32, x: f32, y: f32) {
            self.0.push((
                2,
                vec![
                    (cx0 * 100.0).round() as i32,
                    (cy0 * 100.0).round() as i32,
                    (x * 100.0).round() as i32,
                    (y * 100.0).round() as i32,
                ],
            ));
        }
        fn curve_to(&mut self, cx0: f32, cy0: f32, cx1: f32, cy1: f32, x: f32, y: f32) {
            self.0.push((
                3,
                vec![
                    (cx0 * 100.0).round() as i32,
                    (cy0 * 100.0).round() as i32,
                    (cx1 * 100.0).round() as i32,
                    (cy1 * 100.0).round() as i32,
                    (x * 100.0).round() as i32,
                    (y * 100.0).round() as i32,
                ],
            ));
        }
        fn close(&mut self) {
            self.0.push((4, Vec::new()));
        }
    }

    let mut store = MemoryGlyphStore::new();
    store.insert("part_tri", "1:0:0:20:30:180:30$1:0:0:20:90:180:90$2:0:0:100:25:100:175");
    store.insert("g_a", "99:0:0:0:0:200:200:part_tri");
    store.insert("g_b", "99:0:0:0:0:200:200:part_tri$6:0:0:50:120:100:160:150:180");

    let render_opts = RenderOptions::default();
    let p_a = render_glyph(&store, "g_a", &render_opts).unwrap();
    let p_b = render_glyph(&store, "g_b", &render_opts).unwrap();

    let mj_entries = vec![
        GlyphEntry {
            name: "u4e00".into(),
            path: p_a.clone(),
            codepoints: vec!['一'],
            advance_width: Some(1000),
            advance_height: Some(1000),
            has_overlaps: None,
        },
        GlyphEntry {
            name: "u3042".into(),
            path: p_b.clone(),
            codepoints: vec!['あ'],
            advance_width: Some(1000),
            advance_height: Some(1000),
            has_overlaps: None,
        },
        GlyphEntry {
            name: "A".into(),
            path: p_a.clone(),
            codepoints: vec!['A'],
            advance_width: Some(500),
            advance_height: Some(1000),
            has_overlaps: None,
        },
    ];
    let gj_entries = vec![
        GlyphEntry {
            name: "gj00001".into(),
            path: p_b.clone(),
            codepoints: vec!['\u{100001}'],
            advance_width: Some(1000),
            advance_height: Some(1000),
            has_overlaps: None,
        },
        GlyphEntry {
            name: "gj00002".into(),
            path: p_a.clone(),
            codepoints: vec!['\u{100002}'],
            advance_width: Some(1000),
            advance_height: Some(1000),
            has_overlaps: None,
        },
    ];

    let otf_mj_opts = FontBuildOptions {
        family_name: "Bunsen Mincho MJ".into(),
        metrics: FontMetrics::cff_default(),
        cff_keying: CffKeying::Cid,
        cff_simplify: true,
        cff_subroutinize: true,
        cff_hinting: CffHinting::Auto,
        ..Default::default()
    };
    let mut otf_gj_opts = otf_mj_opts.clone();
    otf_gj_opts.family_name = "Bunsen Mincho GJ".into();

    let otf_mj = build_otf(&mj_entries, &[], &otf_mj_opts).unwrap();
    let otf_gj = build_otf(&gj_entries, &[], &otf_gj_opts).unwrap();
    let otc = build_sfnt_collection(&[otf_mj.as_slice(), otf_gj.as_slice()]).unwrap();

    assert!(otc.starts_with(b"ttcf"));
    assert!(otc.len() < otf_mj.len() + otf_gj.len());

    let col_rep = verify_collection(&otc).unwrap();
    assert_eq!(col_rep.num_faces, 2);
    assert_eq!(col_rep.total_glyphs, 7);
    assert_eq!(col_rep.faces[0].outline_format, "cff");
    assert_eq!(col_rep.faces[1].outline_format, "cff");
    assert!(col_rep.faces[0].cff_hinting.as_ref().unwrap().is_cid);
    assert_eq!(col_rep.faces[0].outline_draw_errors, 0);
    assert_eq!(col_rep.faces[1].outline_draw_errors, 0);

    let col = CollectionRef::new(&otc).unwrap();
    for (face_idx, (standalone_bytes, cp)) in [(&otf_mj, 'あ'), (&otf_gj, '\u{100001}')]
        .into_iter()
        .enumerate()
    {
        let f_col = col.get(face_idx as u32).unwrap();
        let f_std = FontRef::new(standalone_bytes).unwrap();
        let gid_col = f_col.charmap().map(cp).unwrap();
        let gid_std = f_std.charmap().map(cp).unwrap();
        let mut log_col = PathLog::default();
        let mut log_std = PathLog::default();
        f_col
            .outline_glyphs()
            .get(gid_col)
            .unwrap()
            .draw(DrawSettings::unhinted(Size::new(64.0), LocationRef::default()), &mut log_col)
            .unwrap();
        f_std
            .outline_glyphs()
            .get(gid_std)
            .unwrap()
            .draw(DrawSettings::unhinted(Size::new(64.0), LocationRef::default()), &mut log_std)
            .unwrap();
        assert_eq!(log_col, log_std, "OTC face {face_idx} outline mismatch for {cp:?}");
    }

    // Also verify 2-face .ttc collection
    let ttf_mj_opts = FontBuildOptions {
        family_name: "Bunsen Mincho MJ".into(),
        tt_hinting: TrueTypeHinting::StemGrid,
        ..Default::default()
    };
    let mut ttf_gj_opts = ttf_mj_opts.clone();
    ttf_gj_opts.family_name = "Bunsen Mincho GJ".into();
    let ttf_mj = build_ttf(&mj_entries, &[], &ttf_mj_opts).unwrap();
    let ttf_gj = build_ttf(&gj_entries, &[], &ttf_gj_opts).unwrap();
    let ttc = build_sfnt_collection(&[ttf_mj.as_slice(), ttf_gj.as_slice()]).unwrap();
    let ttc_rep = verify_collection(&ttc).unwrap();
    assert_eq!(ttc_rep.num_faces, 2);
    assert_eq!(ttc_rep.faces[0].outline_format, "glyf");
    assert_eq!(ttc_rep.faces[1].outline_format, "glyf");
    assert_eq!(ttc_rep.faces[0].outline_draw_errors, 0);
    assert_eq!(ttc_rep.faces[1].outline_draw_errors, 0);
}

#[test]
fn cff_subroutinized_otfs_avoid_negative_three_byte_t2_subr_calls() {
    use moji_kage_engine::{RenderOptions, render_glyph};
    use moji_kage_font::{CffHinting, CffKeying, FontMetrics, build_otf};
    use moji_kage_format::MemoryGlyphStore;
    use read_fonts::{FontRef, TableProvider, tables::cff::Cff};

    fn parse_cff_index_ranges(cff: &[u8], pos: usize) -> (Vec<&[u8]>, usize) {
        let count = u16::from_be_bytes([cff[pos], cff[pos + 1]]) as usize;
        if count == 0 {
            return (Vec::new(), pos + 2);
        }
        let off_size = usize::from(cff[pos + 2]);
        let offsets_start = pos + 3;
        let read_off = |idx: usize| -> usize {
            let s = offsets_start + idx * off_size;
            let mut v = 0usize;
            for &b in &cff[s..s + off_size] {
                v = (v << 8) | usize::from(b);
            }
            v
        };
        let data_base = offsets_start + (count + 1) * off_size - 1;
        let items = (0..count)
            .map(|i| &cff[data_base + read_off(i)..data_base + read_off(i + 1)])
            .collect();
        (items, data_base + read_off(count))
    }

    fn parse_cff_dict_ops(dict: &[u8]) -> Vec<(Vec<u8>, i32)> {
        let mut stack: Vec<i32> = Vec::new();
        let mut out = Vec::new();
        let mut i = 0usize;
        while i < dict.len() {
            match dict[i] {
                28 => {
                    stack.push(i32::from(i16::from_be_bytes([dict[i + 1], dict[i + 2]])));
                    i += 3;
                }
                29 => {
                    stack.push(i32::from_be_bytes([
                        dict[i + 1],
                        dict[i + 2],
                        dict[i + 3],
                        dict[i + 4],
                    ]));
                    i += 5;
                }
                30 => {
                    i += 1;
                    while i < dict.len() {
                        let b = dict[i];
                        i += 1;
                        if (b & 0x0F) == 0x0F || (b >> 4) == 0x0F {
                            break;
                        }
                    }
                    stack.push(0);
                }
                b @ 32..=246 => {
                    stack.push(i32::from(b) - 139);
                    i += 1;
                }
                b @ 247..=250 => {
                    stack.push((i32::from(b) - 247) * 256 + i32::from(dict[i + 1]) + 108);
                    i += 2;
                }
                b @ 251..=254 => {
                    stack.push(-(i32::from(b) - 251) * 256 - i32::from(dict[i + 1]) - 108);
                    i += 2;
                }
                12 => {
                    let op2 = dict[i + 1];
                    for &v in &stack {
                        out.push((vec![12, op2], v));
                    }
                    stack.clear();
                    i += 2;
                }
                op => {
                    for &v in &stack {
                        out.push((vec![op], v));
                    }
                    stack.clear();
                    i += 1;
                }
            }
        }
        out
    }

    fn verify_charstring_subr_calls(cs: &[u8]) {
        let mut i = 0usize;
        let mut stack: Vec<(i32, bool)> = Vec::new();
        let mut hints = 0usize;
        while i < cs.len() {
            match cs[i] {
                b @ 32..=246 => {
                    stack.push((i32::from(b) - 139, false));
                    i += 1;
                }
                b @ 247..=250 => {
                    stack.push((
                        (i32::from(b) - 247) * 256 + i32::from(cs[i + 1]) + 108,
                        false,
                    ));
                    i += 2;
                }
                b @ 251..=254 => {
                    stack.push((
                        -(i32::from(b) - 251) * 256 - i32::from(cs[i + 1]) - 108,
                        false,
                    ));
                    i += 2;
                }
                28 => {
                    let val = i32::from(i16::from_be_bytes([cs[i + 1], cs[i + 2]]));
                    let neg_msb = (cs[i + 1] & 0x80) != 0;
                    stack.push((val, neg_msb));
                    i += 3;
                }
                255 => {
                    stack.push((0, false));
                    i += 5;
                }
                10 | 29 => {
                    let (operand, neg_msb) = stack.pop().expect("subr call must have index");
                    assert!(
                        (-1131..=32_767).contains(&operand),
                        "biased subr operand {operand} out of OTS-safe range"
                    );
                    assert!(
                        !neg_msb,
                        "subr operand {operand} must not use negative 0x1c encoding"
                    );
                    i += 1;
                }
                19 | 20 => {
                    hints += stack.len() / 2;
                    stack.clear();
                    i += 1 + hints.div_ceil(8);
                }
                1 | 3 | 18 | 23 => {
                    hints += stack.len() / 2;
                    stack.clear();
                    i += 1;
                }
                12 => {
                    stack.clear();
                    i += 2;
                }
                _ => {
                    stack.clear();
                    i += 1;
                }
            }
        }
    }

    let mut store = MemoryGlyphStore::new();
    store.insert("p1", "1:0:0:20:40:180:40$1:0:0:20:100:180:100$2:0:0:100:25:100:175");
    store.insert(
        "g_shared",
        "99:0:0:0:0:200:200:p1$6:0:0:40:130:100:160:160:180",
    );
    let render_opts = RenderOptions::default();
    let shared_path = render_glyph(&store, "g_shared", &render_opts).unwrap();

    let entries = vec![
        GlyphEntry {
            name: "u4e00".into(),
            path: shared_path.clone(),
            codepoints: vec!['一'],
            advance_width: Some(1000),
            advance_height: Some(1000),
            has_overlaps: None,
        },
        GlyphEntry {
            name: "u3042".into(),
            path: shared_path.clone(),
            codepoints: vec!['あ'],
            advance_width: Some(1000),
            advance_height: Some(1000),
            has_overlaps: None,
        },
        GlyphEntry {
            name: "A".into(),
            path: shared_path,
            codepoints: vec!['A'],
            advance_width: Some(500),
            advance_height: Some(1000),
            has_overlaps: None,
        },
    ];

    let opts = FontBuildOptions {
        family_name: "Bunsen OTS Subr Check".into(),
        metrics: FontMetrics::cff_default(),
        cff_keying: CffKeying::Cid,
        cff_simplify: true,
        cff_subroutinize: true,
        cff_hinting: CffHinting::Auto,
        ..Default::default()
    };
    let otf = build_otf(&entries, &[], &opts).unwrap();
    let font = FontRef::new(&otf).unwrap();
    let cff: Cff<'_> = font.cff().unwrap();
    let cff_bytes = cff.offset_data().as_bytes();

    let hdr_size = usize::from(cff_bytes[2]);
    let (_, p) = parse_cff_index_ranges(cff_bytes, hdr_size);
    let (top_dicts, p) = parse_cff_index_ranges(cff_bytes, p);
    let (_, p) = parse_cff_index_ranges(cff_bytes, p);
    let (gsubrs, _) = parse_cff_index_ranges(cff_bytes, p);
    assert!(gsubrs.len() <= 33_899);

    let td_ops = parse_cff_dict_ops(top_dicts[0]);
    let cs_off = td_ops
        .iter()
        .find(|(op, _)| op.as_slice() == [17])
        .map(|(_, v)| *v as usize)
        .unwrap();
    let (charstrings, _) = parse_cff_index_ranges(cff_bytes, cs_off);
    for cs in &charstrings {
        verify_charstring_subr_calls(cs);
    }
    for subr in &gsubrs {
        verify_charstring_subr_calls(subr);
    }

    let fda_off = td_ops
        .iter()
        .find(|(op, _)| op.as_slice() == [12, 36])
        .map(|(_, v)| *v as usize)
        .unwrap();
    let (fd_array, _) = parse_cff_index_ranges(cff_bytes, fda_off);
    for fd in &fd_array {
        let fd_ops = parse_cff_dict_ops(fd);
        let priv_vals: Vec<i32> = fd_ops
            .iter()
            .filter(|(op, _)| op.as_slice() == [18])
            .map(|(_, v)| *v)
            .collect();
        let priv_size = priv_vals[0] as usize;
        let priv_off = priv_vals[1] as usize;
        let p_ops = parse_cff_dict_ops(&cff_bytes[priv_off..priv_off + priv_size]);
        if let Some((_, rel_subr)) = p_ops.iter().find(|(op, _)| op.as_slice() == [19]) {
            let (lsubrs, _) = parse_cff_index_ranges(cff_bytes, priv_off + (*rel_subr as usize));
            assert!(lsubrs.len() <= 33_899);
            for subr in &lsubrs {
                verify_charstring_subr_calls(subr);
            }
        }
    }
}

fn rect_kage_path(x0: f64, y0: f64, x1: f64, y1: f64) -> BezPath {
    let mut p = BezPath::new();
    p.move_to((x0, y0));
    p.line_to((x1, y0));
    p.line_to((x1, y1));
    p.line_to((x0, y1));
    p.close_path();
    p
}

fn resolve_gsub_vert_pairs(font: &FontRef<'_>) -> std::collections::BTreeMap<u16, u16> {
    use read_fonts::tables::gsub::{SingleSubst, SubstitutionSubtables};
    use read_fonts::types::Tag;

    let gsub = font.gsub().expect("font must have GSUB table");
    let fl = gsub.feature_list().unwrap();
    let fdata = fl.offset_data();
    let ll = gsub.lookup_list().unwrap();
    let mut pairs = std::collections::BTreeMap::new();

    for rec in fl.feature_records() {
        if rec.feature_tag() != Tag::new(b"vert") {
            continue;
        }
        let feat = rec.feature(fdata).unwrap();
        for li in feat.lookup_list_indices() {
            let lookup = ll.lookups().get(usize::from(li.get())).unwrap();
            if let SubstitutionSubtables::Single(subs) = lookup.subtables().unwrap() {
                for sub_res in subs.iter() {
                    match sub_res.unwrap() {
                        SingleSubst::Format1(f1) => {
                            let cov = f1.coverage().unwrap();
                            let delta = i32::from(f1.delta_glyph_id());
                            for src in cov.iter() {
                                let sg = src.to_u32() as u16;
                                let dg = (i32::from(sg) + delta) as u16;
                                pairs.insert(sg, dg);
                            }
                        }
                        SingleSubst::Format2(f2) => {
                            let cov = f2.coverage().unwrap();
                            let subs_ids = f2.substitute_glyph_ids();
                            for (idx, src) in cov.iter().enumerate() {
                                let sg = src.to_u32() as u16;
                                let dg = subs_ids[idx].get().to_u16();
                                pairs.insert(sg, dg);
                            }
                        }
                        other => panic!("unexpected SingleSubst format: {}", other.subst_format()),
                    }
                }
            }
        }
    }
    pairs
}

#[test]
fn vorg_emitted_for_otf_with_vmtx_consistency_and_omitted_for_ttf() {
    use moji_kage_font::{FontMetrics, build_otf, verify_font};

    let mut vert_origin_y_overrides = std::collections::BTreeMap::new();
    vert_origin_y_overrides.insert("over".to_string(), 820);

    let entries = vec![
        GlyphEntry {
            name: "std".into(),
            path: rect_kage_path(20.0, 20.0, 180.0, 180.0),
            codepoints: vec!['一'],
            advance_width: Some(1000),
            advance_height: Some(1000),
            has_overlaps: None,
        },
        GlyphEntry {
            name: "over".into(),
            path: rect_kage_path(40.0, 40.0, 160.0, 160.0),
            codepoints: vec!['二'],
            advance_width: Some(1000),
            advance_height: Some(1000),
            has_overlaps: None,
        },
    ];

    let otf_opts = FontBuildOptions {
        family_name: "VORG OTF Test".into(),
        metrics: FontMetrics::cff_default(),
        vert_origin_y_overrides: vert_origin_y_overrides.clone(),
        ..Default::default()
    };
    let otf_bytes = build_otf(&entries, &[], &otf_opts).unwrap();
    let otf_font = FontRef::new(&otf_bytes).unwrap();
    let vorg = otf_font.vorg().expect("OTF must contain VORG table");
    assert_eq!(vorg.default_vert_origin_y(), 880);
    assert_eq!(vorg.num_vert_origin_y_metrics(), 1);
    assert_eq!(vorg.vertical_origin_y(skrifa::GlyphId::new(1)), 880);
    assert_eq!(vorg.vertical_origin_y(skrifa::GlyphId::new(2)), 820);

    // Confirm VORG <-> vmtx consistency: topSideBearing == vertOriginY - yMax.
    let gm = otf_font.glyph_metrics(Size::unscaled(), LocationRef::default());
    let gid_over = skrifa::GlyphId::new(2);
    let bounds_over = gm.bounds(gid_over).expect("over glyph has bounds");
    let vmtx = otf_font.vmtx().unwrap();
    let tsb_over = vmtx.side_bearing(gid_over).unwrap();
    assert_eq!(i32::from(tsb_over), 820 - bounds_over.y_max.round() as i32);

    let otf_rep = verify_font(&otf_bytes, &[('一', "std"), ('二', "over")], &[]).unwrap();
    let otf_vert = otf_rep.vertical.expect("vertical report present");
    assert!(otf_vert.has_vhea);
    assert!(otf_vert.has_vmtx);
    assert!(otf_vert.has_vorg);
    assert_eq!(otf_vert.vorg_default_y, Some(880));
    assert_eq!(otf_vert.vorg_override_count, 1);
    assert!(otf_vert.vorg_sorted_ok);
    assert!(!otf_vert.has_gsub);

    let ttf_opts = FontBuildOptions {
        family_name: "VORG TTF Test".into(),
        metrics: FontMetrics::default(),
        vert_origin_y_overrides,
        ..Default::default()
    };
    let ttf_bytes = build_ttf(&entries, &[], &ttf_opts).unwrap();
    let ttf_font = FontRef::new(&ttf_bytes).unwrap();
    assert!(ttf_font.vorg().is_err(), "TTF must never emit VORG");

    let ttf_rep = verify_font(&ttf_bytes, &[('一', "std"), ('二', "over")], &[]).unwrap();
    let ttf_vert = ttf_rep.vertical.expect("vertical report present");
    assert!(ttf_vert.has_vhea);
    assert!(ttf_vert.has_vmtx);
    assert!(!ttf_vert.has_vorg);
}

#[test]
fn gsub_vert_emitted_for_otf_ttf_and_otc_with_kana_fd_inheritance() {
    use moji_kage_font::{
        CffHinting, CffKeying, FontFormat, FontMetrics, VerticalSubstitution, build_font,
        build_sfnt_collection, verify_collection, verify_font,
    };

    let entries = vec![
        GlyphEntry {
            name: "u4e00".into(),
            path: rect_kage_path(20.0, 90.0, 180.0, 110.0),
            codepoints: vec!['一'],
            advance_width: Some(1000),
            advance_height: Some(1000),
            has_overlaps: None,
        },
        GlyphEntry {
            name: "u3041".into(),
            path: rect_kage_path(45.0, 45.0, 155.0, 155.0),
            codepoints: vec!['ぁ'],
            advance_width: Some(1000),
            advance_height: Some(1000),
            has_overlaps: None,
        },
        GlyphEntry {
            name: "u3001".into(),
            path: rect_kage_path(20.0, 130.0, 65.0, 180.0),
            codepoints: vec!['、'],
            advance_width: Some(1000),
            advance_height: Some(1000),
            has_overlaps: None,
        },
        GlyphEntry {
            name: "u2190".into(),
            path: rect_kage_path(20.0, 90.0, 180.0, 110.0),
            codepoints: vec!['←'],
            advance_width: Some(1000),
            advance_height: Some(1000),
            has_overlaps: None,
        },
        GlyphEntry {
            name: "u2191".into(),
            path: rect_kage_path(90.0, 20.0, 110.0, 180.0),
            codepoints: vec!['↑'],
            advance_width: Some(1000),
            advance_height: Some(1000),
            has_overlaps: None,
        },
        // Unencoded vertical alternates (added in arbitrary order -> Format 2 when paired with u2190->u2191)
        GlyphEntry {
            name: "u3041.vert".into(),
            path: rect_kage_path(55.0, 35.0, 180.0, 150.0),
            codepoints: vec![],
            advance_width: Some(1000),
            advance_height: Some(1000),
            has_overlaps: None,
        },
        GlyphEntry {
            name: "u3001.vert".into(),
            path: rect_kage_path(130.0, 20.0, 180.0, 70.0),
            codepoints: vec![],
            advance_width: Some(1000),
            advance_height: Some(1000),
            has_overlaps: None,
        },
    ];

    // Constant delta case -> SingleSubst Format 1 check
    let format1_opts = FontBuildOptions {
        family_name: "Vert Format1 Test".into(),
        metrics: FontMetrics::cff_default(),
        vertical_substitutions: vec![VerticalSubstitution {
            from_glyph: "u3041".into(),
            to_glyph: "u3041.vert".into(),
        }],
        ..Default::default()
    };
    let otf_f1 = build_font(&entries, &[], &format1_opts, FontFormat::Otf).unwrap();
    let f1_ref = FontRef::new(&otf_f1).unwrap();
    let gsub_f1 = f1_ref.gsub().unwrap();
    if let read_fonts::tables::gsub::SubstitutionSubtables::Single(subs) =
        gsub_f1.lookup_list().unwrap().lookups().get(0).unwrap().subtables().unwrap()
    {
        assert!(matches!(
            subs.get(0).unwrap(),
            read_fonts::tables::gsub::SingleSubst::Format1(_)
        ));
    } else {
        panic!("expected SingleSubst lookup");
    }

    // Mixed delta case (Format 2): u3041->u3041.vert, u3001->u3001.vert, plus arrow u2190->u2191
    let mixed_subs = vec![
        VerticalSubstitution {
            from_glyph: "u3041".into(),
            to_glyph: "u3041.vert".into(),
        },
        VerticalSubstitution {
            from_glyph: "u3001".into(),
            to_glyph: "u3001.vert".into(),
        },
        VerticalSubstitution {
            from_glyph: "u2190".into(),
            to_glyph: "u2191".into(),
        },
    ];

    let otf_opts = FontBuildOptions {
        family_name: "Vert OTF Test".into(),
        metrics: FontMetrics::cff_default(),
        cff_hinting: CffHinting::Auto,
        cff_keying: CffKeying::Cid,
        vertical_substitutions: mixed_subs.clone(),
        ..Default::default()
    };
    let otf_bytes = build_font(&entries, &[], &otf_opts, FontFormat::Otf).unwrap();
    let otf_ref = FontRef::new(&otf_bytes).unwrap();
    let otf_pairs = resolve_gsub_vert_pairs(&otf_ref);
    assert_eq!(otf_pairs.get(&2), Some(&6)); // u3041 -> u3041.vert
    assert_eq!(otf_pairs.get(&3), Some(&7)); // u3001 -> u3001.vert
    assert_eq!(otf_pairs.get(&4), Some(&5)); // u2190 -> u2191
    assert_eq!(otf_pairs.len(), 3);

    // Check unencoded u3041.vert (GID 6) inherits Kana FD index from u3041 (GID 2)
    let cff = otf_ref.cff().unwrap();
    let cff_ref =
        read_fonts::ps::cff::CffFontRef::new_cff(cff.offset_data().as_bytes(), 0, Some(1000))
            .unwrap();
    let fd_ideograph = cff_ref.subfont_index(skrifa::GlyphId::new(1));
    let fd_kana = cff_ref.subfont_index(skrifa::GlyphId::new(2));
    let fd_kana_vert = cff_ref.subfont_index(skrifa::GlyphId::new(6));
    let fd_punct_vert = cff_ref.subfont_index(skrifa::GlyphId::new(7));
    assert_ne!(fd_kana, fd_ideograph);
    assert_eq!(fd_kana_vert, fd_kana);
    assert_eq!(fd_punct_vert, fd_ideograph);

    let otf_rep = verify_font(&otf_bytes, &[], &[]).unwrap();
    let otf_vert = otf_rep.vertical.as_ref().unwrap();
    assert!(otf_vert.has_vorg);
    assert!(otf_vert.has_gsub);
    assert_eq!(otf_vert.gsub_vert_count, 3);
    assert_eq!(otf_vert.gsub_invalid_target_gids, 0);
    assert_eq!(
        otf_vert.gsub_scripts,
        vec!["DFLT", "cyrl", "grek", "hani", "kana", "latn"]
    );
    assert_eq!(otf_rep.outline_draw_errors, 0);
    assert_eq!(otf_rep.hinted_draw_errors, 0);

    // Verify TTF has same GSUB vert and NO VORG
    let ttf_opts = FontBuildOptions {
        family_name: "Vert TTF Test".into(),
        metrics: FontMetrics::default(),
        vertical_substitutions: mixed_subs,
        ..Default::default()
    };
    let ttf_bytes = build_font(&entries, &[], &ttf_opts, FontFormat::Ttf).unwrap();
    let ttf_ref = FontRef::new(&ttf_bytes).unwrap();
    assert!(ttf_ref.vorg().is_err());
    let ttf_pairs = resolve_gsub_vert_pairs(&ttf_ref);
    assert_eq!(ttf_pairs, otf_pairs);
    let ttf_rep = verify_font(&ttf_bytes, &[], &[]).unwrap();
    let ttf_vert = ttf_rep.vertical.as_ref().unwrap();
    assert!(!ttf_vert.has_vorg);
    assert!(ttf_vert.has_gsub);
    assert_eq!(ttf_vert.gsub_vert_count, 3);
    assert_eq!(ttf_vert.gsub_invalid_target_gids, 0);

    // Pack OTF faces into OTC and verify both VORG and GSUB survive collection packing
    let otc_bytes = build_sfnt_collection(&[otf_bytes.as_slice(), otf_f1.as_slice()]).unwrap();
    let col_rep = verify_collection(&otc_bytes).unwrap();
    assert_eq!(col_rep.num_faces, 2);
    assert_eq!(
        col_rep.faces[0].vertical.as_ref().unwrap().gsub_vert_count,
        3
    );
    assert!(col_rep.faces[0].vertical.as_ref().unwrap().has_vorg);
    assert_eq!(
        col_rep.faces[1].vertical.as_ref().unwrap().gsub_vert_count,
        1
    );
    assert!(col_rep.faces[1].vertical.as_ref().unwrap().has_vorg);
}

#[test]
fn verify_font_rejects_vorg_in_truetype_font() {
    use moji_kage_font::{FontMetrics, verify_font, vertical::build_vorg_table};
    use write_fonts::FontBuilder;
    use write_fonts::types::Tag;

    let entries = vec![GlyphEntry {
        name: "u4e00".into(),
        path: rect_kage_path(20.0, 90.0, 180.0, 110.0),
        codepoints: vec!['一'],
        advance_width: None,
        advance_height: None,
        has_overlaps: None,
    }];
    let ttf_bytes = build_ttf(
        &entries,
        &[],
        &FontBuildOptions {
            metrics: FontMetrics::default(),
            ..Default::default()
        },
    )
    .unwrap();
    let font = FontRef::new(&ttf_bytes).unwrap();
    let mut fb = FontBuilder::new();
    for rec in font.table_directory.table_records() {
        let tag = rec.tag();
        if let Some(data) = font.data_for_tag(tag) {
            fb.add_raw(tag, data.as_bytes());
        }
    }
    fb.add_raw(Tag::new(b"VORG"), build_vorg_table(1802, &[]));
    let bogus_ttf = fb.build();

    let err = verify_font(&bogus_ttf, &[], &[])
        .expect_err("TTF containing VORG must fail verification");
    assert!(
        err.to_string().contains("VORG"),
        "unexpected error message: {err}"
    );
}


#[cfg(feature = "verify")]
#[test]
fn gpos_emitted_and_verified_for_otf_ttf_and_otc() {
    use kurbo::BezPath;
    use moji_kage_font::{
        ClassPairPosRule, ClassPairPosTable, FontBuildOptions, FontFormat, GlyphEntry, GposSpec,
        GposValue, PairPosAdjustment, SinglePosAdjustment, VerticalSubstitution, build_font,
        build_sfnt_collection, verify_collection, verify_font,
    };

    let make_rect = |x0: f64, y0: f64, x1: f64, y1: f64| -> BezPath {
        let mut p = BezPath::new();
        p.move_to((x0, y0));
        p.line_to((x1, y0));
        p.line_to((x1, y1));
        p.line_to((x0, y1));
        p.close_path();
        p
    };

    let entries = vec![
        GlyphEntry {
            name: "A".to_string(),
            path: make_rect(10.0, 20.0, 120.0, 160.0),
            codepoints: vec!['A'],
            advance_width: Some(680),
            advance_height: None,
            has_overlaps: Some(false),
        },
        GlyphEntry {
            name: "V".to_string(),
            path: make_rect(10.0, 20.0, 120.0, 160.0),
            codepoints: vec!['V'],
            advance_width: Some(680),
            advance_height: None,
            has_overlaps: Some(false),
        },
        GlyphEntry {
            name: "u300c".to_string(),
            path: make_rect(100.0, 15.0, 180.0, 180.0),
            codepoints: vec!['「'],
            advance_width: None,
            advance_height: None,
            has_overlaps: Some(false),
        },
        GlyphEntry {
            name: "u300d".to_string(),
            path: make_rect(20.0, 15.0, 100.0, 180.0),
            codepoints: vec!['」'],
            advance_width: None,
            advance_height: None,
            has_overlaps: Some(false),
        },
        GlyphEntry {
            name: "u3002".to_string(),
            path: make_rect(20.0, 140.0, 60.0, 180.0),
            codepoints: vec!['。'],
            advance_width: None,
            advance_height: None,
            has_overlaps: Some(false),
        },
        GlyphEntry {
            name: "u300c.vert".to_string(),
            path: make_rect(20.0, 100.0, 180.0, 180.0),
            codepoints: vec![],
            advance_width: None,
            advance_height: None,
            has_overlaps: Some(false),
        },
        GlyphEntry {
            name: "u300d.vert".to_string(),
            path: make_rect(20.0, 20.0, 180.0, 100.0),
            codepoints: vec![],
            advance_width: None,
            advance_height: None,
            has_overlaps: Some(false),
        },
    ];

    let empty_opts = FontBuildOptions::default();
    let plain_otf = build_font(&entries, &[], &empty_opts, FontFormat::Otf).unwrap();
    let plain_rep = verify_font(&plain_otf, &[], &[]).unwrap();
    assert!(!plain_rep.gpos.as_ref().unwrap().present);

    let gpos_spec = GposSpec {
        halt: vec![
            SinglePosAdjustment::new("u300c", GposValue::new(-500, 0, -500, 0)),
            SinglePosAdjustment::new("u300d", GposValue::x_advance(-500)),
            SinglePosAdjustment::new("u3002", GposValue::x_advance(-500)),
        ],
        vhal: vec![
            SinglePosAdjustment::new("u300c.vert", GposValue::new(0, 500, 0, -500)),
            SinglePosAdjustment::new("u300d.vert", GposValue::y_advance(-500)),
        ],
        palt: vec![SinglePosAdjustment::new("u3002", GposValue::x_advance(-550))],
        vpal: vec![SinglePosAdjustment::new("u300d.vert", GposValue::y_advance(-480))],
        kern_pairs: vec![
            PairPosAdjustment::first_only("A", "V", GposValue::x_advance(-70)),
            PairPosAdjustment::first_only("V", "A", GposValue::x_advance(-65)),
        ],
        chws_classes: Some(ClassPairPosTable {
            class1_glyphs: vec![
                ("u300c".to_string(), 1),
                ("u300d".to_string(), 2),
                ("u3002".to_string(), 2),
            ],
            class2_glyphs: vec![
                ("u300c".to_string(), 1),
                ("u300d".to_string(), 2),
                ("u3002".to_string(), 2),
            ],
            rules: vec![
                ClassPairPosRule::first_only(1, 1, GposValue::x_advance(-500)),
                ClassPairPosRule::first_only(2, 1, GposValue::x_advance(-500)),
                ClassPairPosRule::first_only(2, 2, GposValue::x_advance(-500)),
            ],
        }),
        vchw_classes: Some(ClassPairPosTable {
            class1_glyphs: vec![
                ("u300c.vert".to_string(), 1),
                ("u300d.vert".to_string(), 2),
            ],
            class2_glyphs: vec![
                ("u300c.vert".to_string(), 1),
                ("u300d.vert".to_string(), 2),
            ],
            rules: vec![
                ClassPairPosRule::first_only(1, 1, GposValue::y_advance(-500)),
                ClassPairPosRule::first_only(2, 1, GposValue::y_advance(-500)),
                ClassPairPosRule::first_only(2, 2, GposValue::y_advance(-500)),
            ],
        }),
        ..GposSpec::default()
    };

    let mut opts = FontBuildOptions {
        vertical_substitutions: vec![
            VerticalSubstitution {
                from_glyph: "u300c".to_string(),
                to_glyph: "u300c.vert".to_string(),
            },
            VerticalSubstitution {
                from_glyph: "u300d".to_string(),
                to_glyph: "u300d.vert".to_string(),
            },
        ],
        gpos: gpos_spec,
        ..FontBuildOptions::default()
    };
    opts.family_name = "Moji GPOS Test".to_string();

    let otf_bytes = build_font(&entries, &[], &opts, FontFormat::Otf).unwrap();
    let ttf_bytes = build_font(&entries, &[], &opts, FontFormat::Ttf).unwrap();
    let mut gothic_opts = opts.clone();
    gothic_opts.family_name = "Moji GPOS Gothic Test".to_string();
    let otf2_bytes = build_font(&entries, &[], &gothic_opts, FontFormat::Otf).unwrap();
    let otc_bytes = build_sfnt_collection(&[&otf_bytes, &otf2_bytes]).unwrap();

    for bytes in [&otf_bytes, &ttf_bytes] {
        let rep = verify_font(bytes, &[('A', "A"), ('「', "u300c")], &[]).unwrap();
        assert_eq!(rep.outline_draw_errors, 0);
        assert_eq!(rep.hinted_draw_errors, 0);
        assert_eq!(rep.non_finite_coords, 0);
        let g = rep.gpos.expect("GPOS report");
        assert!(g.present);
        assert!(g.scripts_sorted);
        assert!(g.features_sorted);
        assert_eq!(g.invalid_gids, 0);
        assert!(g.os2_max_context >= 2);
        assert!(g.os2_max_context_valid);
        assert_eq!(
            g.scripts,
            vec!["DFLT", "cyrl", "grek", "hani", "kana", "latn"]
        );
        assert_eq!(
            g.features,
            vec!["chws", "halt", "kern", "palt", "vchw", "vhal", "vpal"]
        );
        assert_eq!(g.single_pos_subtables, 4);
        assert_eq!(g.pair_pos_format1_subtables, 1);
        assert_eq!(g.pair_pos_format2_subtables, 2);
    }

    let col_rep = verify_collection(&otc_bytes).unwrap();
    assert_eq!(col_rep.num_faces, 2);
    for face in col_rep.faces {
        let g = face.gpos.expect("OTC face GPOS");
        assert!(g.present);
        assert_eq!(g.invalid_gids, 0);
        assert!(g.scripts_sorted && g.features_sorted && g.os2_max_context_valid);
    }
}

#[test]
fn variable_font_mincho_and_gothic_emit_valid_gvar_cff2_and_otc() {
    use kurbo::Shape;
    use moji_kage_engine::variable::{GothicMasterRenderer, MinchoMasterRenderer};
    use moji_kage_engine::{GothicParams, MinchoParams};
    use moji_kage_font::{
        CffHinting, ClassPairPosRule, ClassPairPosTable, FontFormat, FontMetrics, GposSpec,
        GposValue, PairPosAdjustment, VariableFontSpec, VariableGlyphEntry, VerticalSubstitution,
        build_sfnt_collection, build_variable_font, verify_collection, verify_font,
        verify_font_with_gids,
    };
    use moji_kage_format::expand_glyph;
    use read_fonts::types::{NameId, Tag};

    let mut store = MemoryGlyphStore::new();
    let specs: [(&str, Option<char>, &str, bool); 9] = [
        ("u4e00", Some('一'), "1:0:0:15:100:185:100", false),
        (
            "u6c38",
            Some('永'),
            "1:0:0:85:16:108:38$1:21:0:35:68:95:68$1:0:4:95:68:95:180$2:32:7:95:180:82:176:65:165$2:0:0:22:105:48:98:68:90$2:7:0:68:90:48:135:20:162$2:22:0:160:62:135:85:110:104$2:0:8:95:95:130:136:175:165",
            false,
        ),
        (
            "u56fd",
            Some('国'),
            "1:0:0:28:22:28:182$1:0:2:28:22:172:22$1:0:2:172:22:172:182$1:0:0:28:175:172:175$1:0:0:52:60:148:60$1:0:0:56:98:144:98$1:0:0:48:140:152:140$1:0:0:100:60:100:140$3:0:0:122:110:136:128:142:135",
            false,
        ),
        ("A", Some('A'), "2:0:0:100:25:70:100:40:175$2:0:0:100:25:130:100:160:175$1:0:0:58:125:142:125", true),
        ("V", Some('V'), "2:0:0:40:25:70:100:100:175$2:0:0:160:25:130:100:100:175", true),
        ("five", Some('5'), "1:0:0:55:25:145:25$1:0:0:55:25:50:92$6:0:5:50:92:135:85:145:170:50:168", false),
        ("u300c", Some('「'), "1:0:2:105:22:178:22$1:0:0:105:22:105:178", false),
        ("u300c.vert", None, "1:0:2:22:105:22:178$1:0:0:22:105:178:105", false),
        ("u3002", Some('。'), "1:0:0:30:150:60:150$1:0:0:60:150:60:180$1:0:0:30:180:60:180$1:0:0:30:150:30:180", false),
    ];
    for &(name, _, kage, _) in &specs {
        store.insert(name, kage);
    }

    let mincho_renderer = MinchoMasterRenderer::new(MinchoParams::default());
    let gothic_renderer = GothicMasterRenderer::new(GothicParams::default());

    let build_entries = |is_gothic: bool, upem: u16| -> Vec<VariableGlyphEntry> {
        specs
            .iter()
            .map(|&(name, ch, _, is_prop)| {
                let strokes = expand_glyph(&store, name, 12).strokes;
                assert!(!strokes.is_empty(), "no strokes parsed for {name}");
                let mm = if is_gothic {
                    gothic_renderer.render_masters(&strokes)
                } else {
                    mincho_renderer.render_masters(&strokes)
                };
                assert_eq!(mm.fallback_parts, 0, "fallback on {name}");
                assert!(
                    mm.paths.iter().all(|p| !p.elements().is_empty()),
                    "empty path generated for {name}"
                );
                let master_advances: Vec<u16> = if ch == Some('5') {
                    vec![upem / 2; mm.paths.len()]
                } else if is_prop {
                    let scale = f64::from(upem) / 200.0;
                    mm.paths
                        .iter()
                        .map(|p| {
                            let bb = p.bounding_box();
                            ((bb.x1 - bb.x0) * scale + 0.08 * f64::from(upem))
                                .round()
                                .clamp(100.0, f64::from(upem)) as u16
                        })
                        .collect()
                } else {
                    vec![upem; mm.paths.len()]
                };
                let def_idx = mm.default_index;
                VariableGlyphEntry {
                    default_entry: GlyphEntry {
                        name: name.to_string(),
                        path: mm.paths[def_idx].clone(),
                        codepoints: ch.into_iter().collect(),
                        advance_width: Some(master_advances[def_idx]),
                        advance_height: Some(upem),
                        has_overlaps: Some(true),
                    },
                    master_paths: mm.paths,
                    master_advances,
                }
            })
            .collect()
    };

    let make_opts = |family: &str, metrics: FontMetrics| FontBuildOptions {
        family_name: family.to_string(),
        metrics,
        cff_hinting: CffHinting::Auto,
        vertical_substitutions: vec![VerticalSubstitution {
            from_glyph: "u300c".to_string(),
            to_glyph: "u300c.vert".to_string(),
        }],
        gpos: GposSpec {
            kern_pairs: vec![PairPosAdjustment::first_only("A", "V", GposValue::x_advance(-60))],
            chws_classes: Some(ClassPairPosTable {
                class1_glyphs: vec![("u3002".to_string(), 1), ("u300c".to_string(), 2)],
                class2_glyphs: vec![("u300c".to_string(), 1), ("u3002".to_string(), 2)],
                rules: vec![ClassPairPosRule::first_only(1, 1, GposValue::x_advance(-500))],
            }),
            ..GposSpec::default()
        },
        ..FontBuildOptions::default()
    };

    let vf_spec = VariableFontSpec::default_wght_300_700();
    let expected_cmap: Vec<(char, &str)> = vec![
        ('一', "u4e00"),
        ('永', "u6c38"),
        ('国', "u56fd"),
        ('A', "A"),
        ('V', "V"),
        ('5', "five"),
        ('「', "u300c"),
        ('。', "u3002"),
    ];
    let expected_gids: Vec<(char, u16)> = specs
        .iter()
        .enumerate()
        .filter_map(|(i, &(_, ch, _, _))| ch.map(|c| (c, (i + 1) as u16)))
        .collect();

    let ink_at_weight = |label: &str, font: &FontRef<'_>, gid: skrifa::GlyphId, weight: f32| -> u32 {
        let loc = font.axes().location([(Tag::new(b"wght"), weight)]);
        let loc_ref = LocationRef::from(&loc);
        let upem = f32::from(font.head().unwrap().units_per_em());
        let og = font.outline_glyphs().get(gid).unwrap();
        let mut pen = SkiaPen(PathBuilder::new());
        struct CountPen<'a>(&'a mut SkiaPen, usize);
        impl OutlinePen for CountPen<'_> {
            fn move_to(&mut self, x: f32, y: f32) { self.1 += 1; self.0.move_to(x, y); }
            fn line_to(&mut self, x: f32, y: f32) { self.1 += 1; self.0.line_to(x, y); }
            fn quad_to(&mut self, cx0: f32, cy0: f32, x: f32, y: f32) { self.1 += 1; self.0.quad_to(cx0, cy0, x, y); }
            fn curve_to(&mut self, cx0: f32, cy0: f32, cx1: f32, cy1: f32, x: f32, y: f32) { self.1 += 1; self.0.curve_to(cx0, cy0, cx1, cy1, x, y); }
            fn close(&mut self) { self.1 += 1; self.0.close(); }
        }
        let mut cpen = CountPen(&mut pen, 0);
        og.draw(DrawSettings::unhinted(Size::unscaled(), loc_ref), &mut cpen)
            .unwrap();
        let draw_cmds = cpen.1;
        let path = pen.0.finish().unwrap_or_else(|| {
            panic!("{label} empty outline path for gid={gid:?} at w={weight} (coords={:?}, draw_cmds={draw_cmds}, gvar={:?})", loc.coords(), font.gvar().is_ok())
        });
        let mut pixmap = Pixmap::new(128, 128).unwrap();
        let mut paint = Paint::default();
        paint.set_color_rgba8(255, 255, 255, 255);
        paint.anti_alias = true;
        let asc = f32::from(font.hhea().unwrap().ascender().to_i16());
        let s = 128.0 / upem;
        pixmap.fill_path(
            &path,
            &paint,
            FillRule::Winding,
            Transform::from_scale(s, -s).post_translate(0.0, asc * s),
            None,
        );
        pixmap
            .data()
            .iter()
            .skip(3)
            .step_by(4)
            .map(|&a| u32::from(a))
            .sum()
    };

    let mincho_ttf = build_variable_font(
        &build_entries(false, 2048),
        &[],
        &make_opts("Bunsen Mincho", FontMetrics::default()),
        &vf_spec,
        FontFormat::Ttf,
    )
    .unwrap();
    let gothic_ttf = build_variable_font(
        &build_entries(true, 2048),
        &[],
        &make_opts("Bunsen Gothic", FontMetrics::default()),
        &vf_spec,
        FontFormat::Ttf,
    )
    .unwrap();
    let mincho_otf = build_variable_font(
        &build_entries(false, 1000),
        &[],
        &make_opts("Bunsen Mincho", FontMetrics::cff_default()),
        &vf_spec,
        FontFormat::Otf,
    )
    .unwrap();
    let gothic_otf = build_variable_font(
        &build_entries(true, 1000),
        &[],
        &make_opts("Bunsen Gothic", FontMetrics::cff_default()),
        &vf_spec,
        FontFormat::Otf,
    )
    .unwrap();
    let otc = build_sfnt_collection(&[&mincho_otf, &gothic_otf]).unwrap();

    for (label, bytes, is_ttf) in [
        ("mincho_ttf", mincho_ttf.as_slice(), true),
        ("gothic_ttf", gothic_ttf.as_slice(), true),
        ("mincho_otf", mincho_otf.as_slice(), false),
        ("gothic_otf", gothic_otf.as_slice(), false),
    ] {
        let rep = verify_font(bytes, &expected_cmap, &[]).unwrap();
        let rep_gid = verify_font_with_gids(bytes, &expected_gids, &[]).unwrap();
        assert_eq!(rep.checked_cmap_failed, 0, "{label} cmap");
        assert_eq!(rep_gid.checked_cmap_failed, 0, "{label} gid cmap");
        assert_eq!(rep.empty_glyphs, 0, "{label} empty_glyphs");
        assert_eq!(rep.outline_draw_errors, 0, "{label} draw_err");
        assert_eq!(rep.hinted_draw_errors, 0, "{label} hinted_err");
        assert_eq!(rep.non_finite_coords, 0, "{label} non_finite");
        assert_eq!(
            rep.outline_format,
            if is_ttf { "glyf" } else { "cff2" },
            "{label} format"
        );
        let vr = rep.variable.as_ref().expect("variable report");
        assert_eq!(vr.axes, vec!["wght".to_string()], "{label} axes");
        assert_eq!(vr.instance_count, 5, "{label} instances");
        assert!(vr.has_avar && vr.has_stat && vr.has_hvar && vr.has_vvar, "{label} var tables");
        assert_eq!(vr.has_gvar, is_ttf, "{label} has_gvar");
        assert_eq!(vr.has_cff2, !is_ttf, "{label} has_cff2");
        assert_eq!(vr.sampled_draw_errors, 0, "{label} sampled_draw_errors");
        assert_eq!(vr.sampled_non_finite_coords, 0, "{label} sampled_non_finite");

        let vert = rep.vertical.as_ref().expect("vertical report");
        assert!(vert.has_gsub && vert.gsub_vert_count >= 1 && vert.gsub_invalid_target_gids == 0);
        assert_eq!(vert.has_vorg, !is_ttf);
        let gpos = rep.gpos.as_ref().expect("gpos report");
        assert!(gpos.present && gpos.invalid_gids == 0 && gpos.scripts_sorted && gpos.features_sorted);

        let font = FontRef::new(bytes).unwrap();
        // Verify avar maps weight 500 -> ~0.40625 (13/32)
        let norm_500 = font
            .axes()
            .location([(Tag::new(b"wght"), 500.0)])
            .coords()[0]
            .to_f32();
        assert!(
            (norm_500 - 0.40625).abs() < 0.01,
            "{label} expected avar(500)~0.40625, got {norm_500}"
        );

        // Verify nameID 25 exists and does not end with "Regular"
        let name_tbl = font.name().unwrap();
        let str_data = name_tbl.string_data();
        let prefix: String = name_tbl
            .name_record()
            .iter()
            .find(|r| r.name_id() == NameId::VARIATIONS_POSTSCRIPT_NAME_PREFIX)
            .and_then(|r| r.string(str_data).ok())
            .map(|s| s.chars().collect())
            .expect("missing nameID 25");
        assert!(!prefix.ends_with("Regular"), "{label} prefix={prefix}");

        // Monotonic ink across 300..400..500..600..700 for '永' and 'A'
        let charmap = font.charmap();
        let gid_ei = charmap.map('永').unwrap();
        let gid_a = charmap.map('A').unwrap();
        let gid_5 = charmap.map('5').unwrap();
        let inks_ei: Vec<u32> = [300.0, 400.0, 500.0, 600.0, 700.0]
            .into_iter()
            .map(|w| ink_at_weight(label, &font, gid_ei, w))
            .collect();
        for win in inks_ei.windows(2) {
            assert!(win[0] < win[1], "{label} '永' ink not monotonic: {inks_ei:?}");
        }
        let inks_a: Vec<u32> = [300.0, 400.0, 500.0, 600.0, 700.0]
            .into_iter()
            .map(|w| ink_at_weight(label, &font, gid_a, w))
            .collect();
        for win in inks_a.windows(2) {
            assert!(win[0] < win[1], "{label} 'A' ink not monotonic: {inks_a:?}");
        }

        // HVAR advance check: CJK '永' and digit '5' stay constant; proportional 'A' grows
        let upem_f = f32::from(font.head().unwrap().units_per_em());
        let aw = |gid: skrifa::GlyphId, w: f32| -> f32 {
            let loc = font.axes().location([(Tag::new(b"wght"), w)]);
            font.glyph_metrics(skrifa::instance::Size::unscaled(), LocationRef::from(&loc))
                .advance_width(gid)
                .unwrap()
        };
        for w in [300.0, 400.0, 500.0, 600.0, 700.0] {
            assert!((aw(gid_ei, w) - upem_f).abs() <= 1.0, "{label} CJK aw changed at {w}");
            assert!((aw(gid_5, w) - upem_f * 0.5).abs() <= 1.0, "{label} digit aw changed at {w}");
        }
        assert!(
            aw(gid_a, 300.0) < aw(gid_a, 400.0)
                && aw(gid_a, 400.0) < aw(gid_a, 500.0)
                && aw(gid_a, 500.0) < aw(gid_a, 700.0),
            "{label} proportional 'A' advance should increase via HVAR: {:?}",
            [300.0, 400.0, 500.0, 700.0]
                .map(|w| aw(gid_a, w))
        );
    }

    let col_rep = verify_collection(&otc).unwrap();
    assert_eq!(col_rep.num_faces, 2);
    for (idx, face) in col_rep.faces.iter().enumerate() {
        assert_eq!(face.outline_format, "cff2", "otc face {idx}");
        assert_eq!(face.outline_draw_errors, 0);
        assert_eq!(face.hinted_draw_errors, 0);
        let vr = face.variable.as_ref().expect("otc variable report");
        assert!(vr.has_cff2 && vr.has_avar && vr.has_stat && vr.has_hvar && vr.has_vvar);
        assert_eq!(vr.sampled_draw_errors, 0);
    }
}

#[cfg(feature = "verify-raster")]
#[test]
fn cff2_simplify_and_subroutinize_preserve_outlines_across_all_weights() {
    use moji_kage_engine::MinchoParams;
    use moji_kage_engine::variable::MinchoMasterRenderer;
    use moji_kage_font::{
        CffHinting, FontFormat, FontMetrics, VariableFontSpec, VariableGlyphEntry,
        build_variable_font, verify_font_with_gids,
    };
    use moji_kage_format::expand_glyph;
    use read_fonts::types::Tag;
    use skrifa::MetadataProvider;
    use skrifa::instance::{LocationRef, Size};
    use skrifa::outline::{DrawSettings, OutlinePen};
    use tiny_skia::{FillRule, Paint, PathBuilder, Pixmap, Transform};

    #[derive(Default)]
    struct CmdRecorder(Vec<(u8, [i32; 6])>);
    impl OutlinePen for CmdRecorder {
        fn move_to(&mut self, x: f32, y: f32) {
            self.0.push((0, [x.to_bits() as i32, y.to_bits() as i32, 0, 0, 0, 0]));
        }
        fn line_to(&mut self, x: f32, y: f32) {
            self.0.push((1, [x.to_bits() as i32, y.to_bits() as i32, 0, 0, 0, 0]));
        }
        fn quad_to(&mut self, cx0: f32, cy0: f32, x: f32, y: f32) {
            self.0.push((
                2,
                [
                    cx0.to_bits() as i32,
                    cy0.to_bits() as i32,
                    x.to_bits() as i32,
                    y.to_bits() as i32,
                    0,
                    0,
                ],
            ));
        }
        fn curve_to(&mut self, cx0: f32, cy0: f32, cx1: f32, cy1: f32, x: f32, y: f32) {
            self.0.push((
                3,
                [
                    cx0.to_bits() as i32,
                    cy0.to_bits() as i32,
                    cx1.to_bits() as i32,
                    cy1.to_bits() as i32,
                    x.to_bits() as i32,
                    y.to_bits() as i32,
                ],
            ));
        }
        fn close(&mut self) {
            self.0.push((4, [0; 6]));
        }
    }

    let mut store = MemoryGlyphStore::new();
    // Shared curved stroke component in exact coordinates across Ideographs (FD 0) and Kana (FD 1),
    // plus an Ideograph-only shared stroke component so both GlobalSubrs and LocalSubrs fire cleanly.
    let shared_curve = "2:0:7:60:40:30:95:20:155$2:22:0:140:50:115:90:85:115";
    let ideo_radical = "1:0:2:105:35:165:35$1:0:0:105:35:105:165$1:0:0:165:35:165:165$1:0:0:105:165:165:165";
    let specs: [(&str, char, String, u16); 6] = [
        ("u4e01", '丁', format!("{shared_curve}${ideo_radical}"), 1000),
        (
            "u4e03",
            '七',
            format!("{shared_curve}${ideo_radical}$1:0:0:25:180:175:180"),
            1000,
        ),
        (
            "u4e07",
            '万',
            format!("{shared_curve}${ideo_radical}$1:0:0:25:25:175:25"),
            1000,
        ),
        ("u3042", 'あ', format!("{shared_curve}$1:0:0:25:175:175:175"), 1000),
        ("u3044", 'い', format!("{shared_curve}$1:0:0:145:40:145:160"), 1000),
        ("A", 'A', "1:0:0:35:30:35:170$1:0:0:145:30:145:170".to_string(), 600),
    ];
    for (name, _, kage, _) in &specs {
        store.insert(*name, kage);
    }

    let renderer = MinchoMasterRenderer::new(MinchoParams::default());
    let upem = 1000u16;
    let entries: Vec<VariableGlyphEntry> = specs
        .iter()
        .map(|(name, ch, _, aw)| {
            let strokes = expand_glyph(&store, name, 12).strokes;
            let mm = renderer.render_masters(&strokes);
            let def_idx = mm.default_index;
            let n_m = mm.paths.len();
            VariableGlyphEntry {
                default_entry: GlyphEntry {
                    name: (*name).to_string(),
                    path: mm.paths[def_idx].clone(),
                    codepoints: vec![*ch],
                    advance_width: Some(*aw),
                    advance_height: Some(upem),
                    has_overlaps: Some(true),
                },
                master_paths: mm.paths,
                master_advances: vec![*aw; n_m],
            }
        })
        .collect();
    let expected_gids: Vec<(char, u16)> = specs
        .iter()
        .enumerate()
        .map(|(i, &(_, ch, _, _))| (ch, (i + 1) as u16))
        .collect();

    let vf_spec = VariableFontSpec::default_wght_300_700();
    let build_variant = |simplify: bool, subr: bool| {
        let opts = FontBuildOptions {
            family_name: "Bunsen CFF2 Subr Test".to_string(),
            metrics: FontMetrics::cff_default(),
            cff_hinting: CffHinting::Auto,
            cff_simplify: simplify,
            cff_subroutinize: subr,
            ..FontBuildOptions::default()
        };
        build_variable_font(&entries, &[], &opts, &vf_spec, FontFormat::Otf).unwrap()
    };

    let raw = build_variant(false, false);
    let sim = build_variant(true, false);
    let subr = build_variant(true, true);

    assert!(
        sim.len() < raw.len(),
        "expected synced simplification ({}) < raw ({})",
        sim.len(),
        raw.len()
    );
    assert!(
        subr.len() < sim.len(),
        "expected CFF2 subroutinization ({}) < simplified ({})",
        subr.len(),
        sim.len()
    );

    let rep_subr = verify_font_with_gids(&subr, &expected_gids, &[]).unwrap();
    assert_eq!(rep_subr.outline_draw_errors, 0);
    assert_eq!(rep_subr.checked_cmap_failed, 0);
    let vr = rep_subr.variable.as_ref().expect("variable report");
    assert!(
        vr.cff2_global_subrs > 0,
        "expected CFF2 GlobalSubrs > 0, got {}",
        vr.cff2_global_subrs
    );
    assert!(
        vr.cff2_local_subrs_total > 0,
        "expected CFF2 LocalSubrs > 0, got {}",
        vr.cff2_local_subrs_total
    );

    let f_raw = FontRef::new(&raw).unwrap();
    let f_sim = FontRef::new(&sim).unwrap();
    let f_subr = FontRef::new(&subr).unwrap();

    let draw_cmds = |font: &FontRef<'_>, gid: skrifa::GlyphId, w: f32| -> Vec<(u8, [i32; 6])> {
        let loc = font.axes().location([(Tag::new(b"wght"), w)]);
        let og = font.outline_glyphs().get(gid).unwrap();
        let mut pen = CmdRecorder::default();
        og.draw(DrawSettings::unhinted(Size::unscaled(), LocationRef::from(&loc)), &mut pen)
            .unwrap();
        pen.0
    };
    let raster = |font: &FontRef<'_>, gid: skrifa::GlyphId, w: f32| -> Vec<u8> {
        let loc = font.axes().location([(Tag::new(b"wght"), w)]);
        let og = font.outline_glyphs().get(gid).unwrap();
        let mut pen = SkiaPen(PathBuilder::new());
        og.draw(DrawSettings::unhinted(Size::unscaled(), LocationRef::from(&loc)), &mut pen)
            .unwrap();
        let path = pen.0.finish().unwrap();
        let mut pix = Pixmap::new(128, 128).unwrap();
        let mut paint = Paint::default();
        paint.set_color_rgba8(255, 255, 255, 255);
        paint.anti_alias = true;
        let asc = f32::from(font.hhea().unwrap().ascender().to_i16());
        let s = 128.0 / 1000.0;
        pix.fill_path(
            &path,
            &paint,
            FillRule::Winding,
            Transform::from_scale(s, -s).post_translate(0.0, asc * s),
            None,
        );
        pix.data().iter().skip(3).step_by(4).copied().collect()
    };

    for &w in &[300.0f32, 350.0, 400.0, 500.0, 600.0, 700.0] {
        let mut sum_iou = 0.0f64;
        for gid_u16 in 1..=(entries.len() as u16) {
            let gid = skrifa::GlyphId::new(u32::from(gid_u16));
            // Subroutinization must be 100% bit-exact relative to non-subroutinized simplified font.
            assert_eq!(
                draw_cmds(&f_sim, gid, w),
                draw_cmds(&f_subr, gid, w),
                "outline mismatch between sim and subr for gid={gid_u16} at wght={w}"
            );
            let p_raw = raster(&f_raw, gid, w);
            let p_subr = raster(&f_subr, gid, w);
            let (mut inter, mut uni) = (0u64, 0u64);
            for (a, b) in p_raw.iter().zip(p_subr.iter()) {
                let aa = u64::from(*a);
                let bb = u64::from(*b);
                inter += aa.min(bb);
                uni += aa.max(bb);
            }
            let iou = inter as f64 / uni.max(1) as f64;
            sum_iou += iou;
            assert!(
                iou >= 0.980,
                "multi-weight parity min IoU too low for gid={gid_u16} at wght={w}: {iou:.4}"
            );
        }
        let mean_iou = sum_iou / entries.len() as f64;
        assert!(
            mean_iou >= 0.985,
            "multi-weight parity mean IoU too low at wght={w}: {mean_iou:.4}"
        );
    }
}

#[cfg(feature = "verify-raster")]
#[test]
fn axis2_hygiene_and_nested_subrs_preserve_outlines_and_shrink_cff1() {
    use kurbo::BezPath;
    use moji_kage_font::{
        CffHinting, CffKeying, FontMetrics, build_otf, verify_font_raster_parity_by_gid,
        verify_font_with_gids,
    };
    use read_fonts::FontRef;
    use skrifa::MetadataProvider;
    use skrifa::instance::{LocationRef, Size};
    use skrifa::outline::{
        DrawSettings, Engine, HintingInstance, HintingOptions, OutlinePen, SmoothMode,
    };

    #[derive(Default, PartialEq, Debug)]
    struct CmdLog(Vec<(u8, Vec<i32>)>);

    impl OutlinePen for CmdLog {
        fn move_to(&mut self, x: f32, y: f32) {
            self.0
                .push((0, vec![(x * 1000.0).round() as i32, (y * 1000.0).round() as i32]));
        }
        fn line_to(&mut self, x: f32, y: f32) {
            self.0
                .push((1, vec![(x * 1000.0).round() as i32, (y * 1000.0).round() as i32]));
        }
        fn quad_to(&mut self, cx0: f32, cy0: f32, x: f32, y: f32) {
            self.0.push((
                2,
                vec![
                    (cx0 * 1000.0).round() as i32,
                    (cy0 * 1000.0).round() as i32,
                    (x * 1000.0).round() as i32,
                    (y * 1000.0).round() as i32,
                ],
            ));
        }
        fn curve_to(&mut self, cx0: f32, cy0: f32, cx1: f32, cy1: f32, x: f32, y: f32) {
            self.0.push((
                3,
                vec![
                    (cx0 * 1000.0).round() as i32,
                    (cy0 * 1000.0).round() as i32,
                    (cx1 * 1000.0).round() as i32,
                    (cy1 * 1000.0).round() as i32,
                    (x * 1000.0).round() as i32,
                    (y * 1000.0).round() as i32,
                ],
            ));
        }
        fn close(&mut self) {
            self.0.push((4, Vec::new()));
        }
    }

    // Translated & phase-rotated KAGE-space curves/boxes sharing repeating contours across FDs.
    let push_box = |p: &mut BezPath, dx: f64, dy: f64, rot: usize| {
        let mut pts = [
            (25.0 + dx, 30.0 + dy),
            (65.0 + dx, 30.0 + dy),
            (65.0 + dx, 95.0 + dy),
            (25.0 + dx, 95.0 + dy),
        ];
        pts.rotate_left(rot % 4);
        p.move_to(pts[0]);
        for pt in &pts[1..] {
            p.line_to(*pt);
        }
        p.close_path();
    };
    let push_curved_wing = |p: &mut BezPath, dx: f64, dy: f64| {
        p.move_to((100.0 + dx, 40.0 + dy));
        // Near-axis control handle on outgoing leg -> exercises snap_quant_handles
        p.curve_to(
            (116.0 + dx, 40.15 + dy),
            (132.0 + dx, 65.0 + dy),
            (132.0 + dx, 100.0 + dy),
        );
        p.curve_to(
            (132.0 + dx, 130.0 + dy),
            (115.0 + dx, 155.0 + dy),
            (100.0 + dx, 160.0 + dy),
        );
        p.line_to((86.0 + dx, 154.0 + dy));
        p.curve_to(
            (102.0 + dx, 135.0 + dy),
            (110.0 + dx, 110.0 + dy),
            (110.0 + dx, 80.0 + dy),
        );
        p.line_to((86.0 + dx, 46.0 + dy));
        p.close_path();
    };

    let glyph_specs: &[(&str, char, u16, f64, f64, usize, bool)] = &[
        ("c1", '一', 1000, 0.0, 0.0, 0, false),
        ("c2", '丁', 1000, 12.0, 8.0, 2, false),
        ("c3", '七', 1000, 24.0, -4.0, 1, true),
        ("c4", '万', 1000, -6.0, 10.0, 3, true),
        ("k1", 'あ', 1000, 6.0, 4.0, 2, false),
        ("h1", 'A', 500, 0.0, 0.0, 1, false),
    ];

    let entries: Vec<GlyphEntry> = glyph_specs
        .iter()
        .enumerate()
        .map(|(i, &(nm, ch, aw, dx, dy, rot, flip_order))| {
            let mut p = BezPath::new();
            if flip_order {
                push_curved_wing(&mut p, dx, dy);
                push_box(&mut p, dx, dy, rot);
            } else {
                push_box(&mut p, dx, dy, rot);
                push_curved_wing(&mut p, dx, dy);
            }
            if i % 2 == 1 {
                push_box(&mut p, dx + 20.0, dy + 65.0, (rot + 1) % 4);
            }
            GlyphEntry {
                name: nm.to_string(),
                path: p,
                codepoints: vec![ch],
                advance_width: Some(aw),
                advance_height: Some(1000),
                has_overlaps: Some(false),
            }
        })
        .collect();

    let plain_opts = FontBuildOptions {
        metrics: FontMetrics::cff_default(),
        cff_keying: CffKeying::Cid,
        cff_hinting: CffHinting::Auto,
        cff_simplify: true,
        cff_subroutinize: false,
        ..Default::default()
    };
    let mut subr_opts = plain_opts.clone();
    subr_opts.cff_subroutinize = true;

    let otf_plain = build_otf(&entries, &[], &plain_opts).unwrap();
    let otf_subr = build_otf(&entries, &[], &subr_opts).unwrap();
    assert!(
        otf_subr.len() < otf_plain.len(),
        "expected nested subr OTF ({} B) < plain OTF ({} B)",
        otf_subr.len(),
        otf_plain.len()
    );

    let gids: Vec<(char, u16)> = glyph_specs
        .iter()
        .enumerate()
        .map(|(i, &(_, ch, ..))| (ch, (i + 1) as u16))
        .collect();
    let v = verify_font_with_gids(&otf_subr, &gids, &[]).unwrap();
    assert_eq!(v.checked_cmap_ok, glyph_specs.len());
    assert_eq!(v.outline_draw_errors, 0);
    assert_eq!(v.hinted_draw_errors, 0);
    let ch = v.cff_hinting.expect("expected CFF hinting report");
    assert!(ch.global_subrs + ch.local_subrs_total > 0);

    let f_plain = FontRef::new(&otf_plain).unwrap();
    let f_subr = FontRef::new(&otf_subr).unwrap();
    let o_plain = f_plain.outline_glyphs();
    let o_subr = f_subr.outline_glyphs();
    let h_plain = HintingInstance::new(
        &o_plain,
        Size::new(14.0),
        LocationRef::default(),
        HintingOptions {
            engine: Engine::Interpreter,
            target: SmoothMode::Normal.into(),
        },
    )
    .unwrap();
    let h_subr = HintingInstance::new(
        &o_subr,
        Size::new(14.0),
        LocationRef::default(),
        HintingOptions {
            engine: Engine::Interpreter,
            target: SmoothMode::Normal.into(),
        },
    )
    .unwrap();

    for gid_u16 in 0..=entries.len() as u16 {
        let gid = skrifa::GlyphId::from(gid_u16);
        let (mut u_a, mut u_b) = (CmdLog::default(), CmdLog::default());
        o_plain
            .get(gid)
            .unwrap()
            .draw(DrawSettings::unhinted(Size::unscaled(), LocationRef::default()), &mut u_a)
            .unwrap();
        o_subr
            .get(gid)
            .unwrap()
            .draw(DrawSettings::unhinted(Size::unscaled(), LocationRef::default()), &mut u_b)
            .unwrap();
        assert_eq!(u_a, u_b, "unhinted outline mismatch at gid={gid_u16}");

        let (mut h_a, mut h_b) = (CmdLog::default(), CmdLog::default());
        o_plain
            .get(gid)
            .unwrap()
            .draw(DrawSettings::hinted(&h_plain, false), &mut h_a)
            .unwrap();
        o_subr
            .get(gid)
            .unwrap()
            .draw(DrawSettings::hinted(&h_subr, false), &mut h_b)
            .unwrap();
        assert_eq!(h_a, h_b, "hinted 14ppem outline mismatch at gid={gid_u16}");
    }

    let samples: Vec<(u16, &str, &BezPath)> = entries
        .iter()
        .enumerate()
        .map(|(i, e)| ((i + 1) as u16, e.name.as_str(), &e.path))
        .collect();
    let parity = verify_font_raster_parity_by_gid(&otf_subr, &samples, 128).unwrap();
    assert!(
        parity.min_iou >= 0.96,
        "raster parity min_iou too low after Axis 2 hygiene/subr: {:.4}",
        parity.min_iou
    );
}

#[cfg(feature = "verify")]
#[test]
fn gsub_jp90_and_vert_are_ascii_sorted_and_verified() {
    use moji_kage_font::{FontFormat, FontMetrics, VerticalSubstitution, build_font, verify_font};
    use read_fonts::TableProvider;

    let rect_path = |x0: f64, y0: f64, x1: f64, y1: f64| {
        let mut p = BezPath::new();
        p.move_to((x0, y0));
        p.line_to((x1, y0));
        p.line_to((x1, y1));
        p.line_to((x0, y1));
        p.close_path();
        p
    };
    let sq = rect_path(20.0, 20.0, 180.0, 180.0);
    let entries = vec![
        GlyphEntry {
            name: "mj029194".into(),
            path: sq.clone(),
            codepoints: vec!['鯖'],
            advance_width: Some(1000),
            advance_height: Some(1000),
            has_overlaps: Some(false),
        },
        GlyphEntry {
            name: "mj029193".into(),
            path: rect_path(30.0, 30.0, 170.0, 170.0),
            codepoints: vec![],
            advance_width: Some(1000),
            advance_height: Some(1000),
            has_overlaps: Some(false),
        },
        GlyphEntry {
            name: "punct".into(),
            path: sq.clone(),
            codepoints: vec!['「'],
            advance_width: Some(1000),
            advance_height: Some(1000),
            has_overlaps: Some(false),
        },
        GlyphEntry {
            name: "punct.vert".into(),
            path: sq,
            codepoints: vec![],
            advance_width: Some(1000),
            advance_height: Some(1000),
            has_overlaps: Some(false),
        },
    ];
    let opts = FontBuildOptions {
        metrics: FontMetrics::cff_default(),
        vertical_substitutions: vec![VerticalSubstitution {
            from_glyph: "punct".into(),
            to_glyph: "punct.vert".into(),
        }],
        jp90_substitutions: vec![VerticalSubstitution {
            from_glyph: "mj029194".into(),
            to_glyph: "mj029193".into(),
        }],
        ..Default::default()
    };
    let bytes = build_font(&entries, &[], &opts, FontFormat::Otf).unwrap();
    let rep = verify_font(&bytes, &[], &[]).unwrap();
    let vt = rep.vertical.as_ref().unwrap();
    assert!(vt.has_gsub);
    assert_eq!(vt.gsub_jp90_count, 1);
    assert_eq!(vt.gsub_vert_count, 1);
    assert_eq!(vt.gsub_invalid_target_gids, 0);

    let font = read_fonts::FontRef::new(&bytes).unwrap();
    let fl = font.gsub().unwrap().feature_list().unwrap();
    let tags: Vec<String> = fl
        .feature_records()
        .iter()
        .map(|r| r.feature_tag().to_string())
        .collect();
    assert_eq!(tags, vec!["jp90".to_string(), "vert".to_string()]);
}

#[cfg(feature = "verify")]
#[test]
fn verify_font_accepts_off5_uppercase_tables() {
    use moji_kage_engine::MinchoParams;
    use moji_kage_engine::variable::MinchoMasterRenderer;
    use moji_kage_font::{
        FontFormat, FontMetrics, VariableFontSpec, VariableGlyphEntry, build_variable_font,
        verify_font,
    };
    use moji_kage_format::expand_kage;

    let store = MemoryGlyphStore::new();
    let renderer = MinchoMasterRenderer::new(MinchoParams::default());
    let mut entries = Vec::new();
    for (name, ch, kage) in [
        ("u4e00", '一', "1:0:0:15:100:185:100"),
        (
            "u53e3",
            '口',
            "1:0:0:40:40:40:160$1:0:2:40:40:160:40$1:0:2:160:40:160:160$1:0:0:40:160:160:160",
        ),
    ] {
        let strokes = expand_kage(&store, kage, 12).strokes;
        let mm = renderer.render_masters(&strokes);
        let def_idx = mm.default_index;
        entries.push(VariableGlyphEntry {
            default_entry: GlyphEntry {
                name: name.to_string(),
                path: mm.paths[def_idx].clone(),
                codepoints: vec![ch],
                advance_width: Some(2048),
                advance_height: Some(2048),
                has_overlaps: Some(true),
            },
            master_paths: mm.paths,
            master_advances: vec![2048; 4],
        });
    }
    let opts = FontBuildOptions {
        metrics: FontMetrics::default(),
        ..Default::default()
    };
    let spec = VariableFontSpec::default_wght_300_700();
    let base = build_variable_font(&entries, &[], &opts, &spec, FontFormat::Ttf).unwrap();

    // Repack SFNT tables with ISO/IEC 14496-22:2026 uppercase companion tables.
    let num_tables = u16::from_be_bytes([base[4], base[5]]) as usize;
    let mut tables: Vec<([u8; 4], Vec<u8>)> = Vec::with_capacity(num_tables);
    for i in 0..num_tables {
        let rec = 12 + i * 16;
        let tag: [u8; 4] = base[rec..rec + 4].try_into().unwrap();
        let off = u32::from_be_bytes(base[rec + 8..rec + 12].try_into().unwrap()) as usize;
        let len = u32::from_be_bytes(base[rec + 12..rec + 16].try_into().unwrap()) as usize;
        let data = &base[off..off + len];
        let (new_tag, new_data) = match &tag {
            b"glyf" => (*b"GLYF", data.to_vec()),
            b"loca" => (*b"LOCA", data.to_vec()),
            b"hmtx" => (*b"HMTX", data.to_vec()),
            b"vmtx" => (*b"VMTX", data.to_vec()),
            b"maxp" => {
                let ng = u16::from_be_bytes([data[4], data[5]]) as u32;
                let mut out = Vec::with_capacity(data.len() + 1);
                out.extend_from_slice(&data[0..4]);
                out.extend_from_slice(&ng.to_be_bytes()[1..4]);
                out.extend_from_slice(&data[6..]);
                (*b"MAXP", out)
            }
            b"hhea" => {
                let n = u16::from_be_bytes([data[34], data[35]]) as u32;
                let mut out = Vec::with_capacity(38);
                out.extend_from_slice(&data[0..34]);
                out.extend_from_slice(&n.to_be_bytes());
                (*b"HHEA", out)
            }
            b"vhea" => {
                let n = u16::from_be_bytes([data[34], data[35]]) as u32;
                let mut out = Vec::with_capacity(38);
                out.extend_from_slice(&data[0..34]);
                out.extend_from_slice(&n.to_be_bytes());
                (*b"VHEA", out)
            }
            b"gvar" => {
                let shared_off = u32::from_be_bytes(data[8..12].try_into().unwrap());
                let gc = u16::from_be_bytes([data[12], data[13]]) as u32;
                let arr_off = u32::from_be_bytes(data[16..20].try_into().unwrap());
                let mut out = Vec::with_capacity(data.len() + 1);
                out.extend_from_slice(&data[0..8]);
                out.extend_from_slice(&(shared_off + 1).to_be_bytes());
                out.extend_from_slice(&gc.to_be_bytes()[1..4]);
                out.extend_from_slice(&data[14..16]);
                out.extend_from_slice(&(arr_off + 1).to_be_bytes());
                out.extend_from_slice(&data[20..]);
                (*b"GVAR", out)
            }
            _ => (tag, data.to_vec()),
        };
        tables.push((new_tag, new_data));
    }
    tables.sort_by_key(|(t, _)| *t);

    let nt = tables.len() as u16;
    let entry_selector = nt.ilog2() as u16;
    let search_range = (1u16 << entry_selector) * 16;
    let range_shift = nt * 16 - search_range;

    let mut off5 = Vec::new();
    off5.extend_from_slice(&base[0..4]); // sfntVersion
    off5.extend_from_slice(&nt.to_be_bytes());
    off5.extend_from_slice(&search_range.to_be_bytes());
    off5.extend_from_slice(&entry_selector.to_be_bytes());
    off5.extend_from_slice(&range_shift.to_be_bytes());

    let mut cursor = 12 + tables.len() * 16;
    let mut dir = Vec::with_capacity(tables.len() * 16);
    let mut body = Vec::new();
    for (tag, data) in &tables {
        dir.extend_from_slice(tag);
        dir.extend_from_slice(&0u32.to_be_bytes()); // checksum unused by verify_font
        dir.extend_from_slice(&(cursor as u32).to_be_bytes());
        dir.extend_from_slice(&(data.len() as u32).to_be_bytes());
        body.extend_from_slice(data);
        while !body.len().is_multiple_of(4) {
            body.push(0);
        }
        cursor = 12 + tables.len() * 16 + body.len();
    }
    off5.extend_from_slice(&dir);
    off5.extend_from_slice(&body);

    let rep = verify_font(&off5, &[('一', "u4e00"), ('口', "u53e3")], &[]).unwrap();
    assert_eq!(rep.outline_format, "GLYF");
    assert_eq!(rep.num_glyphs, 3);
    assert_eq!(rep.outline_draw_errors, 0);
    assert_eq!(rep.non_finite_coords, 0);
    let vr = rep.variable.as_ref().unwrap();
    assert!(vr.has_gvar);
    assert!(!vr.has_varc);
    assert_eq!(vr.sampled_draw_errors, 0);
}
