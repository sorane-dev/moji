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
        assert_eq!(&otf[..4], b"OTTO", "{label}: expected OTTO SFNT header");

        let fref = FontRef::new(&otf).unwrap();
        assert!(fref.cff().is_ok(), "{label}: missing CFF table");
        assert!(fref.glyf().is_err(), "{label}: unexpected glyf table");
        assert!(fref.loca(None).is_err(), "{label}: unexpected loca table");

        let rep = verify_font(&otf, &expected_cmap, &ivs).unwrap();
        assert_eq!(rep.outline_format, "cff", "{label}");
        assert_eq!(rep.units_per_em, upem, "{label}");
        assert_eq!(rep.num_glyphs, 7, "{label}");
        assert_eq!(rep.checked_cmap_ok, 5, "{label}");
        assert_eq!(rep.checked_cmap_failed, 0, "{label}");
        assert_eq!(rep.checked_ivs_ok, 2, "{label}");
        assert_eq!(rep.checked_ivs_failed, 0, "{label}");
        assert_eq!(rep.outline_draw_errors, 0, "{label}");
        assert_eq!(rep.non_finite_coords, 0, "{label}");
        assert_eq!(rep.halfwidth_glyphs, 1, "{label}");
        assert_eq!(rep.fullwidth_glyphs, 5, "{label}");
        assert!(
            rep.total_cubic_commands > 0,
            "{label}: expected native cubics"
        );
        assert_eq!(
            rep.total_quad_commands, 0,
            "{label}: OTF must not emit quadratic curves"
        );

        let samples = vec![
            ("mj000001", &p_one),
            ("mj000002", &p_hen),
            ("mj000003", &p_hen_v),
            ("u3042", &p_a_kana),
            ("gj000001", &p_gj),
            ("A", &p_a),
        ];
        let parity = verify_font_raster_parity(&otf, &samples, 128).unwrap();
        assert_eq!(parity.sample_count, 6, "{label}");
        assert!(
            parity.mean_iou > 0.98 && parity.min_iou > 0.96,
            "{label}: low CFF raster parity mean={:.4} min={:.4} worst={:?}",
            parity.mean_iou,
            parity.min_iou,
            parity.worst_glyph
        );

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
}

#[test]
fn static_mincho_weights_share_a_typographic_family_but_have_unique_legacy_names() {
    use moji_kage_font::build_otf;
    use read_fonts::types::NameId;
    let mut store = MemoryGlyphStore::new();
    store.insert("u4e00-j", "1:0:0:14:101:186:101");
    let entry = GlyphEntry {
        name: "u4e00-j".into(),
        path: render_glyph(&store, "u4e00-j", &RenderOptions::default()).unwrap(),
        codepoints: vec!['一'],
        advance_width: None,
        advance_height: None,
        has_overlaps: None,
    };
    for (style, weight) in [("Light", 300), ("Regular", 400), ("Medium", 500)] {
        let opts = FontBuildOptions {
            family_name: "Bunsen".into(),
            family_name_ja: Some("文選".into()),
            style_name: style.into(),
            weight_class: weight,
            ..Default::default()
        };
        for build in [build_ttf, build_otf] {
            let data = build(std::slice::from_ref(&entry), &[], &opts).unwrap();
            let f = FontRef::new(&data).unwrap();
            assert_eq!(f.os2().unwrap().us_weight_class(), weight);
            let records = f.name().unwrap();
            for (lang, family) in [(0x0409, "Bunsen"), (0x0411, "文選")] {
                let get = |id| {
                    records
                        .name_record()
                        .iter()
                        .find(|r| r.language_id() == lang && r.name_id() == id)
                        .map(|r| {
                            r.string(records.string_data())
                                .unwrap()
                                .chars()
                                .collect::<String>()
                        })
                };
                let full = format!("{family} {style}");
                assert_eq!(get(NameId::FULL_NAME), Some(full.clone()));
                assert_eq!(get(NameId::SUBFAMILY_NAME).as_deref(), Some("Regular"));
                if weight == 400 {
                    assert_eq!(get(NameId::FAMILY_NAME).as_deref(), Some(family));
                    assert!(get(NameId::TYPOGRAPHIC_FAMILY_NAME).is_none());
                    assert!(get(NameId::TYPOGRAPHIC_SUBFAMILY_NAME).is_none());
                } else {
                    assert_eq!(get(NameId::FAMILY_NAME), Some(full));
                    assert_eq!(
                        get(NameId::TYPOGRAPHIC_FAMILY_NAME).as_deref(),
                        Some(family)
                    );
                    assert_eq!(
                        get(NameId::TYPOGRAPHIC_SUBFAMILY_NAME).as_deref(),
                        Some(style)
                    );
                }
            }
        }
    }
}
