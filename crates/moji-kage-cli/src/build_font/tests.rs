use moji_kage_font::{GlyphEntry, IvsMapping, build_font, verify_collection, verify_font};
use moji_kage_format::GlyphStore;

use super::latin::*;
use super::static_volume::*;
use super::targets::*;
use super::*;


    fn box_path(x0: f64, y0: f64, x1: f64, y1: f64) -> BezPath {
        let mut p = BezPath::new();
        p.move_to((x0, y0));
        p.line_to((x1, y0));
        p.line_to((x1, y1));
        p.line_to((x0, y1));
        p.close_path();
        p
    }

    #[test]
    fn determine_advance_width_handles_halfwidth_combining_and_wide_symbols() {
        let ascii = GlyphTarget {
            post_name: "a".into(),
            kage_name: "u0041".into(),
            provenance: "ucp_fallback".into(),
            base_cps: vec!['A'],
            ivs_pairs: vec![],
            ref_advance_width: 1200,
        };
        assert_eq!(
            determine_advance_width(&ascii, &box_path(15.0, 20.0, 88.0, 175.0), 2048),
            1024
        );
        assert_eq!(
            determine_advance_width(&ascii, &box_path(15.0, 20.0, 88.0, 175.0), 1000),
            500
        );

        let hw_kata = GlyphTarget {
            post_name: "aj100".into(),
            kage_name: "uff71".into(),
            provenance: "ucp_fallback".into(),
            base_cps: vec!['ｱ'],
            ivs_pairs: vec![],
            ref_advance_width: 1024,
        };
        assert_eq!(
            determine_advance_width(&hw_kata, &box_path(12.0, 25.0, 96.0, 170.0), 2048),
            1024
        );
        assert_eq!(
            determine_advance_width(&hw_kata, &box_path(12.0, 25.0, 96.0, 170.0), 1000),
            500
        );

        let wide_sym = GlyphTarget {
            post_name: "aj15459".into(),
            kage_name: "u221e".into(),
            provenance: "ucp_fallback".into(),
            base_cps: vec!['∞'],
            ivs_pairs: vec![],
            ref_advance_width: 1386,
        };
        assert_eq!(
            determine_advance_width(&wide_sym, &box_path(25.0, 60.0, 173.4, 140.0), 2048),
            2048
        );
        assert_eq!(
            determine_advance_width(&wide_sym, &box_path(25.0, 60.0, 173.4, 140.0), 1000),
            1000
        );

        let comb = GlyphTarget {
            post_name: "acutecomb".into(),
            kage_name: "u0301".into(),
            provenance: "ucp_fallback".into(),
            base_cps: vec!['\u{0301}'],
            ivs_pairs: vec![],
            ref_advance_width: 0,
        };
        assert_eq!(
            determine_advance_width(&comb, &box_path(40.0, 10.0, 70.0, 40.0), 2048),
            0
        );
        assert_eq!(
            determine_advance_width(&comb, &box_path(40.0, 10.0, 70.0, 40.0), 1000),
            0
        );

        let space = GlyphTarget {
            post_name: "space".into(),
            kage_name: "u0020".into(),
            provenance: "ucp_fallback".into(),
            base_cps: vec![' '],
            ivs_pairs: vec![],
            ref_advance_width: 594,
        };
        assert_eq!(determine_advance_width(&space, &BezPath::new(), 2048), 1024);
        assert_eq!(determine_advance_width(&space, &BezPath::new(), 1000), 500);

        let kanji = GlyphTarget {
            post_name: "mj000001".into(),
            kage_name: "jmj-000001".into(),
            provenance: "post_jmj".into(),
            base_cps: vec!['一'],
            ivs_pairs: vec![],
            ref_advance_width: 2048,
        };
        assert_eq!(
            determine_advance_width(&kanji, &box_path(14.0, 95.0, 186.0, 108.0), 2048),
            2048
        );
        assert_eq!(
            determine_advance_width(&kanji, &box_path(14.0, 95.0, 186.0, 108.0), 1000),
            1000
        );
    }

    #[test]
    fn overlay_and_chunk_splitting_preserve_mappings_and_ivs_colocation() {
        let tmp = std::env::temp_dir().join(format!("moji-ov-test-{}.txt", std::process::id()));
        fs::write(&tmp, "# comment\norg-0001\t1:0:0:20:20:180:180\tU+E010\n").unwrap();
        let mut store = MemoryGlyphStore::new();
        let ov = load_kage_overlay(&mut store, &tmp).unwrap().entries;
        let _ = fs::remove_file(&tmp);
        assert_eq!(ov.len(), 1);
        assert!(store.get("org-0001").is_some());

        let mut targets = vec![GlyphTarget {
            post_name: "old-e010".into(),
            kage_name: "ue010".into(),
            provenance: "ucp_fallback".into(),
            base_cps: vec!['\u{E010}'],
            ivs_pairs: vec![],
            ref_advance_width: 2048,
        }];
        apply_overlay_to_targets(&mut targets, &ov);
        assert!(targets[0].base_cps.is_empty());
        assert_eq!(targets[1].provenance, "overlay");
        assert_eq!(targets[1].base_cps, vec!['\u{E010}']);

        let chunks = split_targets_into_chunks(targets);
        assert_eq!(chunks.len(), 1);
    }

    #[test]
    fn build_single_volume_applies_parts_profile_and_records_impact() {
        let mut store = MemoryGlyphStore::new();
        store.insert("part_a", "1:0:0:20:40:180:40");
        store.insert("part_a@2", "1:0:0:20:40:180:40");
        store.insert("part_a@3", "1:0:0:20:60:180:60");
        store.insert("parent_hit", "99:0:0:0:0:200:200:part_a@2");
        store.insert("parent_keep", "99:0:0:0:0:200:200:part_a@3");

        let cfg: moji_kage_format::PartSubstitutionConfig = serde_json::from_str(
            r#"{
                "schema_version": 1,
                "default_profile": "test",
                "profiles": {
                    "test": {
                        "rules": [
                            {
                                "source": "part_a",
                                "selector": { "kind": "exact", "version": 2 },
                                "target": "part_custom"
                            }
                        ],
                        "custom_parts": {
                            "part_custom": "1:0:0:20:100:180:100$1:0:0:100:20:100:180"
                        }
                    }
                }
            }"#,
        )
        .unwrap();
        let profile = cfg.resolve_profile(Some("test")).unwrap();
        let validation = moji_kage_format::validate_profile(&store, &profile);
        assert!(validation.is_valid);

        let out_dir =
            std::env::temp_dir().join(format!("moji-build-parts-test-{}", std::process::id()));
        fs::create_dir_all(&out_dir).unwrap();
        let out_ttf = out_dir.join("test.ttf");

        let targets = vec![
            GlyphTarget {
                post_name: "p_hit".into(),
                kage_name: "parent_hit".into(),
                provenance: "glyph_list".into(),
                base_cps: vec!['一'],
                ivs_pairs: vec![],
                ref_advance_width: 2048,
            },
            GlyphTarget {
                post_name: "p_keep".into(),
                kage_name: "parent_keep".into(),
                provenance: "glyph_list".into(),
                base_cps: vec!['丁'],
                ivs_pairs: vec![],
                ref_advance_width: 2048,
            },
        ];
        let render_cfg = StyleRenderConfig::Mincho(
            RenderOptions::default(),
            crate::weight::Config::new(crate::weight::Weight::Regular, false).unwrap(),
        );
        let (manifest, _bytes) = build_single_volume(
            &store,
            None,
            Some(&profile),
            &validation.diagnostics,
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Ttf,
            CliTrueTypeHinting::None,
            CliCffHinting::None,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::Auto,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "TestVol",
            Some(&out_ttf),
            targets,
            0,
            "Test Family".into(),
            None,
            "Version 0.1.0".into(),
            false,
            true,
        )
        .unwrap();
        let _ = fs::remove_dir_all(&out_dir);

        assert_eq!(manifest.substituted_glyph_count, Some(1));
        let summary = manifest.substitution_summary.as_ref().unwrap();
        assert_eq!(summary.affected_glyph_count, 1);
        assert_eq!(summary.total_substitution_hits, 1);
        assert_eq!(summary.rule_hits.len(), 1);
        assert_eq!(
            summary.rule_hits[0].sample_parent_glyphs,
            vec!["parent_hit".to_string()]
        );
        assert_eq!(
            summary.rule_hits[0].resolved_pairs[0]
                .target_resolved_key
                .as_deref(),
            Some("part_custom")
        );
        assert_eq!(
            manifest.verification.as_ref().unwrap().outline_draw_errors,
            0
        );
        assert!(manifest.raster_parity.as_ref().unwrap().min_iou >= 0.90);
    }

    #[test]
    fn build_single_volume_emits_verified_otf_with_cubics() {
        let mut store = MemoryGlyphStore::new();
        store.insert("u0041".to_string(), "1:0:0:40:20:40:180");
        store.insert("u6c38".to_string(), "2:7:0:100:20:70:100:30:180");

        let out_dir =
            std::env::temp_dir().join(format!("moji-build-otf-test-{}", std::process::id()));
        fs::create_dir_all(&out_dir).unwrap();
        let out_otf = out_dir.join("test.otf");

        let targets = vec![
            GlyphTarget {
                post_name: "A".into(),
                kage_name: "u0041".into(),
                provenance: "ucp_fallback".into(),
                base_cps: vec!['A'],
                ivs_pairs: vec![],
                ref_advance_width: 1024,
            },
            GlyphTarget {
                post_name: "u6c38".into(),
                kage_name: "u6c38".into(),
                provenance: "ucp_fallback".into(),
                base_cps: vec!['永'],
                ivs_pairs: vec![('永', '\u{E0100}')],
                ref_advance_width: 2048,
            },
        ];
        let render_cfg = StyleRenderConfig::Mincho(
            RenderOptions::default(),
            crate::weight::Config::new(crate::weight::Weight::Regular, false).unwrap(),
        );
        let (manifest, _otf_bytes) = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::Auto,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::Auto,
            CliGposMode::Auto,
            CliLatinMetrics::Halfwidth,
            "custom",
            "TestOtf",
            Some(&out_otf),
            targets,
            0,
            "Test OTF Family".into(),
            Some("テスト明朝".into()),
            "Version 0.6.0".into(),
            false,
            true,
        )
        .unwrap();
        let bytes = fs::read(&out_otf).unwrap();
        let _ = fs::remove_dir_all(&out_dir);

        assert!(bytes.starts_with(b"OTTO"));
        assert_eq!(manifest.format, "otf");
        assert_eq!(manifest.cff_hinting, "auto");
        assert_eq!(manifest.cff_keying, "cid");
        assert_eq!(manifest.units_per_em, 1000);
        assert_eq!(manifest.halfwidth_glyphs, 1);
        assert_eq!(manifest.fullwidth_glyphs, 1);

        let rep = manifest.verification.as_ref().unwrap();
        assert_eq!(rep.outline_format, "cff");
        assert_eq!(rep.units_per_em, 1000);
        assert_eq!(rep.outline_draw_errors, 0);
        assert_eq!(rep.hinted_draw_errors, 0);
        assert_eq!(rep.non_finite_coords, 0);
        assert!(rep.total_cubic_commands > 0);
        assert_eq!(rep.total_quad_commands, 0);
        assert_eq!(rep.halfwidth_glyphs, 1);
        assert_eq!(rep.fullwidth_glyphs, 1);
        assert!(manifest.raster_parity.as_ref().unwrap().min_iou >= 0.90);
    }

    #[test]
    fn build_single_volume_emits_verified_hinted_ttf() {
        let mut store = MemoryGlyphStore::new();
        store.insert(
            "u4e09".to_string(),
            "1:0:0:35:40:165:40$1:0:0:45:100:155:100$1:0:0:20:160:180:160",
        );
        store.insert(
            "u53e3".to_string(),
            "1:0:0:35:35:35:165$1:0:2:35:35:165:35$1:0:0:165:35:165:165$1:0:0:35:165:165:165",
        );

        let out_dir =
            std::env::temp_dir().join(format!("moji-build-hint-test-{}", std::process::id()));
        fs::create_dir_all(&out_dir).unwrap();
        let out_ttf = out_dir.join("hinted.ttf");

        let targets = vec![
            GlyphTarget {
                post_name: "u4e09".into(),
                kage_name: "u4e09".into(),
                provenance: "ucp_fallback".into(),
                base_cps: vec!['三'],
                ivs_pairs: vec![],
                ref_advance_width: 2048,
            },
            GlyphTarget {
                post_name: "u53e3".into(),
                kage_name: "u53e3".into(),
                provenance: "ucp_fallback".into(),
                base_cps: vec!['口'],
                ivs_pairs: vec![],
                ref_advance_width: 2048,
            },
        ];
        let render_cfg = StyleRenderConfig::Mincho(
            RenderOptions::default(),
            crate::weight::Config::new(crate::weight::Weight::Regular, false).unwrap(),
        );
        let (manifest, _ttf_bytes) = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Ttf,
            CliTrueTypeHinting::StemGrid,
            CliCffHinting::None,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::Auto,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "TestHint",
            Some(&out_ttf),
            targets,
            0,
            "Test Hinted Family".into(),
            None,
            "Version 0.6.0".into(),
            false,
            true,
        )
        .unwrap();
        let _ = fs::remove_dir_all(&out_dir);

        assert_eq!(manifest.format, "ttf");
        assert_eq!(manifest.tt_hinting, "stem-grid");
        assert_eq!(manifest.units_per_em, 2048);

        let rep = manifest.verification.as_ref().unwrap();
        assert_eq!(rep.outline_format, "glyf");
        assert!(rep.max_size_of_instructions > 0);
        assert_eq!(rep.outline_draw_errors, 0);
        assert_eq!(rep.hinted_draw_errors, 0);
        assert_eq!(rep.non_finite_coords, 0);
        assert!(manifest.raster_parity.as_ref().unwrap().min_iou >= 0.90);
    }

    #[test]
    fn build_single_volume_emits_verified_hinted_otf() {
        let mut store = MemoryGlyphStore::new();
        store.insert(
            "u4e09".to_string(),
            "1:0:0:35:40:165:40$1:0:0:45:100:155:100$1:0:0:20:160:180:160",
        );
        store.insert(
            "u660e".to_string(),
            "1:0:0:20:40:80:40$1:0:0:20:95:80:95$1:0:0:20:150:80:150$1:0:2:20:40:20:150$1:0:2:80:40:80:150$1:0:0:110:42:180:42$1:0:0:110:97:180:97$1:0:0:110:152:180:152$1:0:2:110:42:110:152$1:0:2:180:42:180:152",
        );

        let out_dir =
            std::env::temp_dir().join(format!("moji-build-cff-hint-test-{}", std::process::id()));
        fs::create_dir_all(&out_dir).unwrap();

        let mk_targets = || {
            vec![
                GlyphTarget {
                    post_name: "u4e09".into(),
                    kage_name: "u4e09".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['三'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u660e".into(),
                    kage_name: "u660e".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['明'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
            ]
        };
        let render_cfg = StyleRenderConfig::Mincho(
            RenderOptions::default(),
            crate::weight::Config::new(crate::weight::Weight::Regular, false).unwrap(),
        );

        let (m_auto, _) = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::Auto,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::Auto,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "TestCffAuto",
            Some(&out_dir.join("auto.otf")),
            mk_targets(),
            0,
            "Test CFF Auto".into(),
            None,
            "Version 0.6.0".into(),
            false,
            true,
        )
        .unwrap();

        let (m_none, _) = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::None,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::Auto,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "TestCffNone",
            Some(&out_dir.join("none.otf")),
            mk_targets(),
            0,
            "Test CFF None".into(),
            None,
            "Version 0.6.0".into(),
            false,
            true,
        )
        .unwrap();
        let _ = fs::remove_dir_all(&out_dir);

        assert_eq!(m_auto.cff_hinting, "auto");
        assert_eq!(m_none.cff_hinting, "none");

        let r_auto = m_auto.verification.as_ref().unwrap();
        let c_auto = r_auto.cff_hinting.as_ref().unwrap();
        assert_eq!(r_auto.outline_draw_errors, 0);
        assert_eq!(r_auto.hinted_draw_errors, 0);
        assert_eq!(c_auto.language_group, Some(1));
        assert!(c_auto.std_hw.is_some());
        assert!(c_auto.hinted_glyphs >= 2);
        assert!(c_auto.hintmask_glyphs >= 1);
        assert!(c_auto.cntrmask_glyphs >= 1);

        let r_none = m_none.verification.as_ref().unwrap();
        let c_none = r_none.cff_hinting.as_ref().unwrap();
        assert_eq!(r_none.hinted_draw_errors, 0);
        assert_eq!(c_none.hinted_glyphs, 0);
        assert_eq!(c_none.std_hw, None);
    }

    #[test]
    fn build_single_volume_auto_vertical_emits_vorg_and_gsub_vert() {
        let mut store = MemoryGlyphStore::new();
        // Source A: GlyphWiki uXXXX-vert for Tu/Tr ('、', '「', 'ぁ') + JIS R exception ('―')
        store.insert("u3001", "1:0:0:35:155:60:180");
        store.insert("u3001-vert", "1:0:0:140:25:165:50");
        store.insert("u300c", "1:7032:32:130:26:130:132$2:7032:0:128:26:154:26:180:26");
        store.insert("u300c-vert", "1:0:0:70:175:180:175$1:0:0:180:130:180:175");
        store.insert("u3041", "1:0:0:50:80:140:80$1:0:0:95:40:95:160");
        store.insert("u3041-vert", "1:0:0:65:60:160:60$1:0:0:115:25:115:145");
        store.insert("u2015", "1:0:0:20:100:180:100");
        store.insert("u2015-vert", "1:0:0:100:20:100:180");
        // Shared-GID deduplication: '〜' and '～' share one GID and both have -vert defs
        store.insert("u301c", "2:7:8:15:110:50:60:101:101$2:7:8:185:90:150:140:99:99");
        store.insert("u301c-vert", "2:7:8:110:15:60:50:101:101$2:7:8:90:185:140:150:99:99");
        store.insert("uff5e-vert", "2:7:8:120:24:68:39:102:103$2:7:8:80:174:132:159:98:95");
        // UAX #50 vo=R exclusions + ASCII shared-GID guard (must NOT be substituted)
        store.insert("u2190", "1:0:0:30:100:170:100");
        store.insert("u2191", "1:0:0:100:30:100:170");
        store.insert("uff0d", "1:0:0:40:100:160:100");
        store.insert("u002d", "1:0:0:50:100:150:100");
        store.insert("u2010-vert", "1:0:0:100:50:100:150");
        // Source B: synthesized 90 deg CW fullwidth Tr semicolon '；' (no uff1b-vert)
        store.insert("uff1b", "1:0:0:95:60:95:85$1:0:0:95:125:80:155");

        let mk_targets = || {
            vec![
                GlyphTarget {
                    post_name: "u3001".into(),
                    kage_name: "u3001".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['、'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u300c".into(),
                    kage_name: "u300c".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['「'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u3041".into(),
                    kage_name: "u3041".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['ぁ'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u2015".into(),
                    kage_name: "u2015".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['―'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u301c".into(),
                    kage_name: "u301c".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['〜', '～'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u2190".into(),
                    kage_name: "u2190".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['←'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u2191".into(),
                    kage_name: "u2191".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['↑'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "uff0d".into(),
                    kage_name: "uff0d".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['－'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u002d".into(),
                    kage_name: "u002d".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['-', '‐'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "uff1b".into(),
                    kage_name: "uff1b".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['；'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
            ]
        };

        let render_cfg = StyleRenderConfig::Mincho(
            RenderOptions::default(),
            crate::weight::Config::new(crate::weight::Weight::Regular, false).unwrap(),
        );
        let (m_otf, _) = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::Auto,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::Auto,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "VertAutoOtf",
            None,
            mk_targets(),
            0,
            "Vert Auto OTF".into(),
            None,
            "Version 0.7.0".into(),
            false,
            true,
        )
        .unwrap();

        assert_eq!(m_otf.vertical_mode, "auto");
        assert_eq!(m_otf.vertical_glyphs_added, 6); // 5 GW (incl. 1 deduped shared GID) + 1 rot90
        assert_eq!(m_otf.vertical_subst_count, 6);
        assert_eq!(m_otf.provenance_counts.get("vertical_kage"), Some(&5));
        assert_eq!(m_otf.provenance_counts.get("vertical_rot90"), Some(&1));
        assert_eq!(m_otf.glyph_count, 17); // .notdef + 10 base + 6 vert
        let v_otf = m_otf.verification.as_ref().unwrap().vertical.as_ref().unwrap();
        assert!(v_otf.has_vorg);
        assert_eq!(v_otf.vorg_default_y, Some(880));
        assert!(v_otf.vorg_sorted_ok);
        assert!(v_otf.has_gsub);
        assert_eq!(v_otf.gsub_vert_count, 6);
        assert_eq!(v_otf.gsub_invalid_target_gids, 0);

        let (m_ttf, _) = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Ttf,
            CliTrueTypeHinting::None,
            CliCffHinting::None,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::Auto,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "VertAutoTtf",
            None,
            mk_targets(),
            0,
            "Vert Auto TTF".into(),
            None,
            "Version 0.7.0".into(),
            false,
            true,
        )
        .unwrap();
        let v_ttf = m_ttf.verification.as_ref().unwrap().vertical.as_ref().unwrap();
        assert!(!v_ttf.has_vorg);
        assert!(v_ttf.has_gsub);
        assert_eq!(v_ttf.gsub_vert_count, 6);

        let (m_none, _) = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::Auto,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::None,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "VertNoneOtf",
            None,
            mk_targets(),
            0,
            "Vert None OTF".into(),
            None,
            "Version 0.7.0".into(),
            false,
            true,
        )
        .unwrap();
        assert_eq!(m_none.vertical_mode, "none");
        assert_eq!(m_none.vertical_glyphs_added, 0);
        assert_eq!(m_none.vertical_subst_count, 0);
        let v_none = m_none.verification.as_ref().unwrap().vertical.as_ref().unwrap();
        assert!(v_none.has_vorg);
        assert!(!v_none.has_gsub);
        assert_eq!(v_none.gsub_vert_count, 0);
    }

    #[test]
    fn run_build_font_otc_packs_and_verifies_collection() {
        let out_dir =
            std::env::temp_dir().join(format!("moji-cli-otc-test-{}", std::process::id()));
        fs::create_dir_all(&out_dir).unwrap();
        let dump_path = out_dir.join("dump.txt");
        let glyphs_path = out_dir.join("glyphs.txt");
        let otc_path = out_dir.join("test.otc");
        let manifest_path = out_dir.join("manifest.json");
        let verify_json = out_dir.join("verify.json");

        fs::write(
            &dump_path,
            "u4e00\tu4e00\t1:0:0:20:100:180:100\n\
             u4e09\tu4e09\t1:0:0:35:40:165:40$1:0:0:45:100:155:100$1:0:0:20:160:180:160\n",
        )
        .unwrap();
        fs::write(&glyphs_path, "u4e00\nu4e09\n").unwrap();

        run_build_font(
            BuildFontArgs {
                weight: crate::weight::Weight::Regular,
                finish: crate::weight::FinishMode::None,
                finish_feet: false,
                finish_crossbar: false,
                dump: dump_path,
                out: otc_path.clone(),
                glyphs: Some(glyphs_path),
                ipamj: None,
                acgjm: None,
                unicode_data: None,
                ivd: None,
                svs: None,
                ai_catalog: None,
                overlay_kage: None,
                jisx0213_overrides: None,
                backward_compat_pup: None,
                parts_config: None,
                parts_profile: None,
                params: None,
                style: CliStyle::Mincho,
                format: CliFontFormat::Otc,
                tt_hinting: CliTrueTypeHinting::None,
                cff_hinting: CliCffHinting::Auto,
                cff_keying: CliCffKeying::Cid,
                cff_simplify: true,
                cff_subroutinize: true,
                vertical: CliVerticalMode::Auto,
                gpos: CliGposMode::Auto,
                latin_metrics: CliLatinMetrics::Proportional,
                variable: false,
                pack_otc: false,
                woff2: false,
                woff2_quality: 9,
                set: CliFontSet::Sample,
                face: CliPanCjkFace::All,
                limit: None,
                family: Some("TestOTC".into()),
                family_ja: None,
                version_str: Some("Version 0.7.0".into()),
                remove_overlaps: false,
                manifest: Some(manifest_path.clone()),
                verify: true,
            },
            Some(MinchoParams::default()),
            None,
        )
        .unwrap();

        let bytes = fs::read(&otc_path).unwrap();
        assert!(bytes.starts_with(b"ttcf"));
        let mf_txt = fs::read_to_string(&manifest_path).unwrap();
        assert!(mf_txt.contains("test.otc"));

        run_verify_font(&otc_path, Some(&verify_json)).unwrap();
        let vj = fs::read_to_string(&verify_json).unwrap();
        assert!(vj.contains("\"num_faces\": 1"));

        let _ = fs::remove_dir_all(&out_dir);
    }

    #[test]
    fn build_single_volume_proportional_latin_and_gpos() {
        use skrifa::raw::TableProvider;
        use skrifa::{FontRef, MetadataProvider};

        struct BoundsPen {
            min_x: f32,
            max_x: f32,
        }
        impl skrifa::outline::OutlinePen for BoundsPen {
            fn move_to(&mut self, x: f32, _y: f32) {
                self.min_x = self.min_x.min(x);
                self.max_x = self.max_x.max(x);
            }
            fn line_to(&mut self, x: f32, _y: f32) {
                self.min_x = self.min_x.min(x);
                self.max_x = self.max_x.max(x);
            }
            fn quad_to(&mut self, cx: f32, _cy: f32, x: f32, _y: f32) {
                self.min_x = self.min_x.min(cx).min(x);
                self.max_x = self.max_x.max(cx).max(x);
            }
            fn curve_to(
                &mut self,
                c0x: f32,
                _c0y: f32,
                c1x: f32,
                _c1y: f32,
                x: f32,
                _y: f32,
            ) {
                self.min_x = self.min_x.min(c0x).min(c1x).min(x);
                self.max_x = self.max_x.max(c0x).max(c1x).max(x);
            }
            fn close(&mut self) {}
        }

        let mut store = MemoryGlyphStore::new();
        store.insert("u0020", "");
        // Off-center tabular digit (~460 EM wide, x1 > 500 EM) to exercise centering in [0, 500]
        store.insert(
            "u0030",
            "1:0:0:22:40:22:150$1:0:0:94:40:94:150$1:0:0:18:40:98:40$1:0:0:18:150:98:150",
        );
        store.insert("u0049", "1:0:0:50:35:50:155");
        // Overflowing slanted 'A' (-2..95 in KAGE => xMin < 0 EM) and inverted 'V'
        store.insert(
            "u0041",
            "1:0:0:48:35:6:155$1:0:0:48:35:90:155$1:0:0:22:110:74:110",
        );
        store.insert("u0056", "1:0:0:4:35:48:155$1:0:0:92:35:48:155");
        store.insert(
            "u004d",
            "1:0:0:10:35:10:155$1:0:0:10:35:60:145$1:0:0:110:35:60:145$1:0:0:110:35:110:155",
        );
        store.insert("u300c", "1:0:0:130:35:130:175$1:0:0:130:35:185:35");
        store.insert("u300c-vert", "1:0:0:70:175:180:175$1:0:0:180:130:180:175");
        store.insert("u300d", "1:0:0:70:25:70:165$1:0:0:15:165:70:165");
        store.insert("u300d-vert", "1:0:0:20:25:130:25$1:0:0:20:25:20:70");
        store.insert("u3002", "1:0:0:35:145:65:145$1:0:0:65:145:65:175");
        store.insert("u3002-vert", "1:0:0:145:25:175:25$1:0:0:145:25:145:55");
        store.insert("u3041", "1:0:0:50:70:140:70$1:0:0:95:40:95:160");
        store.insert("u3041-vert", "1:0:0:60:60:150:60$1:0:0:105:30:105:145");

        let mk_targets = || {
            vec![
                GlyphTarget {
                    post_name: "u0020".into(),
                    kage_name: "u0020".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec![' '],
                    ivs_pairs: vec![],
                    ref_advance_width: 500,
                },
                GlyphTarget {
                    post_name: "u0030".into(),
                    kage_name: "u0030".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['0'],
                    ivs_pairs: vec![],
                    ref_advance_width: 500,
                },
                GlyphTarget {
                    post_name: "u0049".into(),
                    kage_name: "u0049".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['I'],
                    ivs_pairs: vec![],
                    ref_advance_width: 500,
                },
                GlyphTarget {
                    post_name: "u0041".into(),
                    kage_name: "u0041".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['A'],
                    ivs_pairs: vec![],
                    ref_advance_width: 500,
                },
                GlyphTarget {
                    post_name: "u0056".into(),
                    kage_name: "u0056".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['V'],
                    ivs_pairs: vec![],
                    ref_advance_width: 500,
                },
                GlyphTarget {
                    post_name: "u004d".into(),
                    kage_name: "u004d".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['M'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u300c".into(),
                    kage_name: "u300c".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['「'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u300d".into(),
                    kage_name: "u300d".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['」'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u3002".into(),
                    kage_name: "u3002".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['。'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
                GlyphTarget {
                    post_name: "u3041".into(),
                    kage_name: "u3041".into(),
                    provenance: "ucp_fallback".into(),
                    base_cps: vec!['ぁ'],
                    ivs_pairs: vec![],
                    ref_advance_width: 1000,
                },
            ]
        };

        let render_cfg = StyleRenderConfig::Mincho(
            RenderOptions::default(),
            crate::weight::Config::new(crate::weight::Weight::Regular, false).unwrap(),
        );
        let (m_auto, otf_auto) = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::Auto,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::Auto,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "PropAuto",
            None,
            mk_targets(),
            0,
            "Prop Auto OTF".into(),
            None,
            "Version 0.9.0".into(),
            false,
            true,
        )
        .unwrap();

        assert_eq!(m_auto.gpos_mode, "auto");
        assert_eq!(m_auto.latin_metrics, "proportional");
        let g = m_auto.verification.as_ref().unwrap().gpos.as_ref().unwrap();
        assert!(g.present);
        assert_eq!(g.invalid_gids, 0);
        assert!(g.scripts_sorted);
        assert!(g.features_sorted);
        assert!(g.os2_max_context_valid);
        assert!(g.os2_max_context >= 2);
        for feat in ["chws", "halt", "kern", "palt", "vchw", "vhal", "vpal"] {
            assert!(
                g.features.iter().any(|f| f == feat),
                "missing GPOS feature {feat} in {:?}",
                g.features
            );
        }

        let font = FontRef::new(&otf_auto).unwrap();
        let charmap = font.charmap();
        let hmtx = font.hmtx().unwrap();
        let outlines = font.outline_glyphs();
        let adv_of = |ch: char| -> u16 {
            let gid = charmap.map(ch).unwrap();
            hmtx.advance(gid).unwrap()
        };
        assert_eq!(adv_of(' '), 280);
        assert_eq!(adv_of('0'), 500);
        assert!(adv_of('I') < adv_of('A'));
        assert!(adv_of('A') < adv_of('M'));

        for ch in ['0', 'I', 'A', 'V', 'M'] {
            let gid = charmap.map(ch).unwrap();
            let adv = hmtx.advance(gid).unwrap() as f32;
            let mut pen = BoundsPen {
                min_x: f32::INFINITY,
                max_x: f32::NEG_INFINITY,
            };
            outlines
                .get(gid)
                .unwrap()
                .draw(
                    skrifa::outline::DrawSettings::unhinted(
                        skrifa::instance::Size::unscaled(),
                        skrifa::instance::LocationRef::default(),
                    ),
                    &mut pen,
                )
                .unwrap();
            assert!(
                pen.min_x >= 0.0 && pen.max_x <= adv,
                "glyph '{ch}' bounds [{}, {}] clip advance [0, {adv}]",
                pen.min_x,
                pen.max_x
            );
        }

        let (m_none, _) = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::Auto,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::Auto,
            CliGposMode::None,
            CliLatinMetrics::Halfwidth,
            "custom",
            "PropNone",
            None,
            mk_targets(),
            0,
            "Prop None OTF".into(),
            None,
            "Version 0.9.0".into(),
            false,
            true,
        )
        .unwrap();
        assert_eq!(m_none.gpos_mode, "none");
        assert_eq!(m_none.latin_metrics, "halfwidth");
        assert!(!m_none.verification.as_ref().unwrap().gpos.as_ref().unwrap().present);
    }

    #[test]
    fn run_build_font_variable_ttf_otf_and_otc_with_verify() {
        use skrifa::MetadataProvider;
        use skrifa::raw::{FontRef, TableProvider};

        let out_dir =
            std::env::temp_dir().join(format!("moji-cli-vf-test-{}", std::process::id()));
        let _ = fs::remove_dir_all(&out_dir);
        fs::create_dir_all(&out_dir).unwrap();
        let dump_path = out_dir.join("dump.txt");
        let glyphs_path = out_dir.join("glyphs.txt");

        fs::write(
            &dump_path,
            "u4e00 | 一 | 1:0:0:20:100:180:100\n\
             u6c38 | 永 | 1:0:0:85:16:108:38$1:21:0:35:68:95:68$1:0:4:95:68:95:180$2:32:7:95:180:82:176:65:165$2:0:0:22:105:48:98:68:90$2:7:0:68:90:48:135:20:162$2:22:0:160:62:135:85:110:104$2:0:8:95:95:130:136:175:165\n\
             u300c | 「 | 1:0:2:105:22:178:22$1:0:0:105:22:105:178\n\
             u300c-vert | u300c-vert | 1:0:2:22:105:22:178$1:0:0:22:105:178:105\n",
        )
        .unwrap();
        fs::write(&glyphs_path, "u4e00\nu6c38\n").unwrap();

        let mk_args = |out: PathBuf,
                       manifest: PathBuf,
                       style: CliStyle,
                       format: CliFontFormat,
                       variable: bool,
                       weight: crate::weight::Weight,
                       remove_overlaps: bool| BuildFontArgs {
            weight,
            finish: crate::weight::FinishMode::None,
            finish_feet: false,
            finish_crossbar: false,
            dump: dump_path.clone(),
            out,
            glyphs: Some(glyphs_path.clone()),
            ipamj: None,
            acgjm: None,
            unicode_data: None,
            ivd: None,
            svs: None,
            ai_catalog: None,
            overlay_kage: None,
            jisx0213_overrides: None,
            backward_compat_pup: None,
            parts_config: None,
            parts_profile: None,
            params: None,
            style,
            format,
            tt_hinting: CliTrueTypeHinting::None,
            cff_hinting: CliCffHinting::Auto,
            cff_keying: CliCffKeying::Cid,
            cff_simplify: false,
            cff_subroutinize: false,
            vertical: CliVerticalMode::Auto,
            gpos: CliGposMode::Auto,
            latin_metrics: CliLatinMetrics::Proportional,
            variable,
            pack_otc: false,
            woff2: false,
            woff2_quality: 9,
            set: CliFontSet::Sample,
            face: CliPanCjkFace::All,
            limit: None,
            family: Some("Bunsen VF Test".into()),
            family_ja: None,
            version_str: Some("Version 0.9.0".into()),
            remove_overlaps,
            manifest: Some(manifest),
            verify: true,
        };

        // 1. Variable TrueType (glyf + gvar) for Mincho
        let ttf_out = out_dir.join("mincho-vf.ttf");
        let ttf_mf = out_dir.join("mincho-vf-ttf.manifest.json");
        let ttf_vjson = out_dir.join("mincho-vf-ttf.verify.json");
        run_build_font(
            mk_args(
                ttf_out.clone(),
                ttf_mf.clone(),
                CliStyle::Mincho,
                CliFontFormat::Ttf,
                true,
                crate::weight::Weight::Regular,
                false,
            ),
            Some(MinchoParams::default()),
            None,
        )
        .unwrap();
        run_verify_font(&ttf_out, Some(&ttf_vjson)).unwrap();
        let ttf_mf_v: serde_json::Value =
            serde_json::from_str(&fs::read_to_string(&ttf_mf).unwrap()).unwrap();
        assert_eq!(ttf_mf_v["variable"], true);
        assert_eq!(ttf_mf_v["volumes"][0]["variable"], true);
        assert_eq!(ttf_mf_v["volumes"][0]["variable_incompatible_parts"], 0);
        let ttf_v_v: serde_json::Value =
            serde_json::from_str(&fs::read_to_string(&ttf_vjson).unwrap()).unwrap();
        assert_eq!(ttf_v_v["outline_format"], "glyf");
        assert_eq!(ttf_v_v["empty_glyphs"], 0);
        assert_eq!(ttf_v_v["variable"]["has_gvar"], true);
        assert_eq!(ttf_v_v["variable"]["has_vvar"], true);
        assert_eq!(ttf_v_v["variable"]["sampled_draw_errors"], 0);

        // 2. Variable CFF2 OTF for Gothic
        let otf_out = out_dir.join("gothic-vf.otf");
        let otf_mf = out_dir.join("gothic-vf-otf.manifest.json");
        let otf_vjson = out_dir.join("gothic-vf-otf.verify.json");
        run_build_font(
            mk_args(
                otf_out.clone(),
                otf_mf.clone(),
                CliStyle::Gothic,
                CliFontFormat::Otf,
                true,
                crate::weight::Weight::Regular,
                false,
            ),
            None,
            Some(GothicParams::default()),
        )
        .unwrap();
        run_verify_font(&otf_out, Some(&otf_vjson)).unwrap();
        let otf_v_v: serde_json::Value =
            serde_json::from_str(&fs::read_to_string(&otf_vjson).unwrap()).unwrap();
        assert_eq!(otf_v_v["outline_format"], "cff2");
        assert_eq!(otf_v_v["empty_glyphs"], 0);
        assert_eq!(otf_v_v["variable"]["has_cff2"], true);
        assert_eq!(otf_v_v["variable"]["has_vvar"], true);
        assert_eq!(otf_v_v["variable"]["sampled_draw_errors"], 0);
        let otf_bytes = fs::read(&otf_out).unwrap();
        let font = FontRef::new(&otf_bytes).unwrap();
        assert!(
            font.fvar().is_ok()
                && font.avar().is_ok()
                && font.stat().is_ok()
                && font.hvar().is_ok()
                && font.vvar().is_ok()
        );
        assert_eq!(font.axes().len(), 1);

        // 3. Variable CFF2 OTC for Mincho
        let otc_out = out_dir.join("mincho-vf.otc");
        let otc_mf = out_dir.join("mincho-vf-otc.manifest.json");
        let otc_vjson = out_dir.join("mincho-vf-otc.verify.json");
        run_build_font(
            mk_args(
                otc_out.clone(),
                otc_mf.clone(),
                CliStyle::Mincho,
                CliFontFormat::Otc,
                true,
                crate::weight::Weight::Regular,
                false,
            ),
            Some(MinchoParams::default()),
            None,
        )
        .unwrap();
        run_verify_font(&otc_out, Some(&otc_vjson)).unwrap();
        let otc_v_v: serde_json::Value =
            serde_json::from_str(&fs::read_to_string(&otc_vjson).unwrap()).unwrap();
        assert_eq!(otc_v_v["faces"][0]["outline_format"], "cff2");
        assert_eq!(otc_v_v["faces"][0]["empty_glyphs"], 0);
        assert_eq!(otc_v_v["faces"][0]["variable"]["has_cff2"], true);

        // 4. Reject --variable + --remove-overlaps and --variable + --weight bold
        assert!(
            run_build_font(
                mk_args(
                    out_dir.join("bad1.otf"),
                    out_dir.join("bad1.json"),
                    CliStyle::Mincho,
                    CliFontFormat::Otf,
                    true,
                    crate::weight::Weight::Regular,
                    true,
                ),
                Some(MinchoParams::default()),
                None,
            )
            .is_err()
        );
        assert!(
            run_build_font(
                mk_args(
                    out_dir.join("bad2.otf"),
                    out_dir.join("bad2.json"),
                    CliStyle::Mincho,
                    CliFontFormat::Otf,
                    true,
                    crate::weight::Weight::Bold,
                    false,
                ),
                Some(MinchoParams::default()),
                None,
            )
            .is_err()
        );

        let _ = fs::remove_dir_all(&out_dir);
    }

    #[test]
    fn run_build_font_static_mincho_bold_and_gothic_weights() {
        use kurbo::Affine;
        use moji_kage_engine::raster::rasterize_path_u8;
        use skrifa::raw::{FontRef, TableProvider};

        let out_dir =
            std::env::temp_dir().join(format!("moji-cli-weights-test-{}", std::process::id()));
        let _ = fs::remove_dir_all(&out_dir);
        fs::create_dir_all(&out_dir).unwrap();
        let dump_path = out_dir.join("dump.txt");
        let glyphs_path = out_dir.join("glyphs.txt");

        fs::write(
            &dump_path,
            "u4e00 | 一 | 1:0:0:20:100:180:100\n\
             u56fd | 国 | 1:0:0:28:22:28:182$1:0:2:28:22:172:22$1:0:2:172:22:172:182$1:0:0:28:175:172:175$1:0:0:52:60:148:60$1:0:0:100:60:100:140\n",
        )
        .unwrap();
        fs::write(&glyphs_path, "u4e00\nu56fd\n").unwrap();

        let build_static = |name: &str, style: CliStyle, weight: crate::weight::Weight| {
            let out_otf = out_dir.join(format!("{name}.otf"));
            let mf = out_dir.join(format!("{name}.manifest.json"));
            run_build_font(
                BuildFontArgs {
                    weight,
                    finish: crate::weight::FinishMode::None,
                    finish_feet: false,
                    finish_crossbar: false,
                    dump: dump_path.clone(),
                    out: out_otf.clone(),
                    glyphs: Some(glyphs_path.clone()),
                    ipamj: None,
                    acgjm: None,
                    unicode_data: None,
                    ivd: None,
                    svs: None,
                    ai_catalog: None,
                    overlay_kage: None,
                    jisx0213_overrides: None,
                    backward_compat_pup: None,
                    parts_config: None,
                    parts_profile: None,
                    params: None,
                    style,
                    format: CliFontFormat::Otf,
                    tt_hinting: CliTrueTypeHinting::None,
                    cff_hinting: CliCffHinting::Auto,
                    cff_keying: CliCffKeying::Cid,
                    cff_simplify: true,
                    cff_subroutinize: true,
                    vertical: CliVerticalMode::Auto,
                    gpos: CliGposMode::Auto,
                    latin_metrics: CliLatinMetrics::Proportional,
                    variable: false,
                    pack_otc: false,
                    woff2: false,
                    woff2_quality: 9,
                    set: CliFontSet::Sample,
                    face: CliPanCjkFace::All,
                    limit: None,
                    family: Some("Bunsen Static Weight Test".into()),
                    family_ja: None,
                    version_str: Some("Version 0.9.0".into()),
                    remove_overlaps: false,
                    manifest: Some(mf.clone()),
                    verify: true,
                },
                (style == CliStyle::Mincho).then(MinchoParams::default),
                (style == CliStyle::Gothic).then(GothicParams::default),
            )
            .unwrap();
            let mf_v: serde_json::Value =
                serde_json::from_str(&fs::read_to_string(&mf).unwrap()).unwrap();
            (mf_v, fs::read(&out_otf).unwrap())
        };

        let (m_reg_mf, m_reg_bytes) =
            build_static("mincho-reg", CliStyle::Mincho, crate::weight::Weight::Regular);
        let (m_bold_mf, m_bold_bytes) =
            build_static("mincho-bold", CliStyle::Mincho, crate::weight::Weight::Bold);
        assert_eq!(m_reg_mf["weight_class"], 400);
        assert_eq!(m_bold_mf["weight_class"], 700);
        assert_eq!(m_bold_mf["variable"], false);
        assert_eq!(
            FontRef::new(&m_bold_bytes)
                .unwrap()
                .os2()
                .unwrap()
                .us_weight_class(),
            700
        );

        let (g_light_mf, g_light_bytes) =
            build_static("gothic-light", CliStyle::Gothic, crate::weight::Weight::Light);
        let (g_reg_mf, g_reg_bytes) =
            build_static("gothic-reg", CliStyle::Gothic, crate::weight::Weight::Regular);
        let (g_bold_mf, g_bold_bytes) =
            build_static("gothic-bold", CliStyle::Gothic, crate::weight::Weight::Bold);
        assert_eq!(g_light_mf["weight_class"], 300);
        assert_eq!(g_reg_mf["weight_class"], 400);
        assert_eq!(g_bold_mf["weight_class"], 700);

        let raster_ink = |bytes: &[u8]| -> u64 {
            let f = FontRef::new(bytes).unwrap();
            let upem = f64::from(f.head().unwrap().units_per_em());
            let asc = f64::from(f.hhea().unwrap().ascender().to_i16());
            let og = skrifa::MetadataProvider::outline_glyphs(&f)
                .get(skrifa::GlyphId::new(2))
                .unwrap();
            struct BezPen(BezPath);
            impl skrifa::outline::OutlinePen for BezPen {
                fn move_to(&mut self, x: f32, y: f32) {
                    self.0.move_to((f64::from(x), f64::from(y)));
                }
                fn line_to(&mut self, x: f32, y: f32) {
                    self.0.line_to((f64::from(x), f64::from(y)));
                }
                fn quad_to(&mut self, cx: f32, cy: f32, x: f32, y: f32) {
                    self.0.quad_to(
                        (f64::from(cx), f64::from(cy)),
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
            let mut pen = BezPen(BezPath::new());
            og.draw(
                skrifa::outline::DrawSettings::unhinted(
                    skrifa::instance::Size::unscaled(),
                    skrifa::instance::LocationRef::default(),
                ),
                &mut pen,
            )
            .unwrap();
            assert!(!pen.0.elements().is_empty(), "drawn glyph 2 is empty");
            let kage_scale = 200.0 / upem;
            pen.0.apply_affine(
                Affine::scale_non_uniform(kage_scale, -kage_scale)
                    * Affine::translate((0.0, -asc)),
            );
            rasterize_path_u8(&pen.0, 160)
                .iter()
                .map(|&v| u64::from(v))
                .sum()
        };
        assert!(raster_ink(&m_reg_bytes) < raster_ink(&m_bold_bytes));
        assert!(raster_ink(&g_light_bytes) < raster_ink(&g_reg_bytes));
        assert!(raster_ink(&g_reg_bytes) < raster_ink(&g_bold_bytes));

        let _ = fs::remove_dir_all(&out_dir);
    }

    #[test]
    fn stage22_build_font_with_contextual_finish_and_manifest() {
        let out_dir = std::env::temp_dir().join(format!(
            "moji_stage22_finish_build_{}_{:?}",
            std::process::id(),
            std::thread::current().id()
        ));
        let _ = fs::remove_dir_all(&out_dir);
        fs::create_dir_all(&out_dir).unwrap();
        let dump_path = out_dir.join("dump.txt");
        let glyphs_path = out_dir.join("glyphs.txt");
        let out_otf = out_dir.join("finish-test.otf");
        let mf_path = out_dir.join("finish-test.manifest.json");

        fs::write(
            &dump_path,
            "u4e00 | 一 | 1:0:0:20:100:180:100\n\
             u65e5 | 日 | 1:12:13:46:32:46:168$1:2:2:46:32:154:32$1:22:23:154:32:154:168$1:2:0:46:98:150:98$1:2:2:46:168:154:168\n",
        )
        .unwrap();
        fs::write(&glyphs_path, "u4e00\nu65e5\n").unwrap();

        run_build_font(
            BuildFontArgs {
                weight: crate::weight::Weight::Regular,
                finish: crate::weight::FinishMode::Book,
                finish_feet: true,
                finish_crossbar: true,
                dump: dump_path,
                out: out_otf.clone(),
                glyphs: Some(glyphs_path),
                ipamj: None,
                acgjm: None,
                unicode_data: None,
                ivd: None,
                svs: None,
                ai_catalog: None,
                overlay_kage: None,
                jisx0213_overrides: None,
                backward_compat_pup: None,
                parts_config: None,
                parts_profile: None,
                params: None,
                style: CliStyle::Mincho,
                format: CliFontFormat::Otf,
                tt_hinting: CliTrueTypeHinting::None,
                cff_hinting: CliCffHinting::Auto,
                cff_keying: CliCffKeying::Cid,
                cff_simplify: true,
                cff_subroutinize: true,
                vertical: CliVerticalMode::Auto,
                gpos: CliGposMode::Auto,
                latin_metrics: CliLatinMetrics::Proportional,
                variable: false,
                pack_otc: false,
                woff2: false,
                woff2_quality: 9,
                set: CliFontSet::Sample,
                face: CliPanCjkFace::All,
                limit: None,
                family: Some("Bunsen Finish Test".into()),
                family_ja: None,
                version_str: Some("Version 0.9.0".into()),
                remove_overlaps: false,
                manifest: Some(mf_path.clone()),
                verify: true,
            },
            Some(MinchoParams::default()),
            None,
        )
        .unwrap();

        assert!(out_otf.exists());
        let mf_v: serde_json::Value =
            serde_json::from_str(&fs::read_to_string(&mf_path).unwrap()).unwrap();
        assert_eq!(mf_v["finish_mode"], "book");
        assert_eq!(mf_v["finish_feet"], true);
        assert_eq!(mf_v["finish_crossbar"], true);
        assert_eq!(mf_v["volumes"][0]["finish_mode"], "book");
        assert_eq!(mf_v["volumes"][0]["finish_crossbar_changed"], 1);
        let _ = fs::remove_dir_all(&out_dir);
    }

    #[test]
    fn axis1_bold_and_variable_contextual_finish_verify_and_manifest() {
        let out_dir = std::env::temp_dir().join(format!(
            "moji_axis1_finish_build_{}_{:?}",
            std::process::id(),
            std::thread::current().id()
        ));
        let _ = fs::remove_dir_all(&out_dir);
        fs::create_dir_all(&out_dir).unwrap();
        let dump_path = out_dir.join("dump.txt");
        let glyphs_path = out_dir.join("glyphs.txt");

        fs::write(
            &dump_path,
            "u4e00 | 一 | 1:0:0:20:100:180:100\n\
             u65e5 | 日 | 1:12:13:46:32:46:168$1:2:2:46:32:154:32$1:22:23:154:32:154:168$1:2:0:46:98:150:98$1:2:2:46:168:154:168\n\
             u6c38 | 永 | 1:12:8:95:16:112:38$1:22:0:72:56:155:56$1:0:5:96:42:96:182$2:22:7:36:85:78:85:32:150$2:7:0:158:64:132:96:110:112$2:7:0:110:104:146:142:182:168\n",
        )
        .unwrap();
        fs::write(&glyphs_path, "u4e00\nu65e5\nu6c38\n").unwrap();

        let make_args = |weight: crate::weight::Weight,
                         finish: crate::weight::FinishMode,
                         variable: bool,
                         out: PathBuf,
                         mf: PathBuf| BuildFontArgs {
            weight,
            finish,
            finish_feet: true,
            finish_crossbar: true,
            dump: dump_path.clone(),
            out,
            glyphs: Some(glyphs_path.clone()),
            ipamj: None,
            acgjm: None,
            unicode_data: None,
            ivd: None,
            svs: None,
            ai_catalog: None,
            overlay_kage: None,
            jisx0213_overrides: None,
            backward_compat_pup: None,
            parts_config: None,
            parts_profile: None,
            params: None,
            style: CliStyle::Mincho,
            format: CliFontFormat::Otf,
            tt_hinting: CliTrueTypeHinting::None,
            cff_hinting: CliCffHinting::Auto,
            cff_keying: CliCffKeying::Cid,
            cff_simplify: true,
            cff_subroutinize: true,
            vertical: CliVerticalMode::Auto,
            gpos: CliGposMode::Auto,
            latin_metrics: CliLatinMetrics::Proportional,
            variable,
            pack_otc: false,
            woff2: false,
            woff2_quality: 9,
            set: CliFontSet::Sample,
            face: CliPanCjkFace::All,
            limit: None,
            family: Some("Bunsen Axis1 Test".into()),
            family_ja: None,
            version_str: Some("Version 0.2.0".into()),
            remove_overlaps: false,
            manifest: Some(mf),
            verify: true,
        };

        // 1. Static Mincho Bold (700) + Book + Feet + Crossbar
        let bold_otf = out_dir.join("bold-book.otf");
        let bold_mf = out_dir.join("bold-book.json");
        run_build_font(
            make_args(
                crate::weight::Weight::Bold,
                crate::weight::FinishMode::Book,
                false,
                bold_otf.clone(),
                bold_mf.clone(),
            ),
            Some(MinchoParams::default()),
            None,
        )
        .unwrap();
        let bold_v: serde_json::Value =
            serde_json::from_str(&fs::read_to_string(&bold_mf).unwrap()).unwrap();
        assert_eq!(bold_v["weight_class"], 700);
        assert_eq!(bold_v["finish_mode"], "book");
        assert_eq!(bold_v["finish_feet"], true);
        assert_eq!(bold_v["finish_crossbar"], true);
        assert!(bold_v["volumes"][0]["finish_crossbar_changed"].as_u64().unwrap() >= 1);

        // 2. Variable Mincho CFF2 + Book / Wide + Feet + Crossbar
        for (tag, mode, expected_str) in [
            ("vf-book", crate::weight::FinishMode::Book, "book"),
            ("vf-wide", crate::weight::FinishMode::Wide, "wide"),
        ] {
            let vf_otf = out_dir.join(format!("{tag}.otf"));
            let vf_mf = out_dir.join(format!("{tag}.json"));
            run_build_font(
                make_args(
                    crate::weight::Weight::Regular,
                    mode,
                    true,
                    vf_otf.clone(),
                    vf_mf.clone(),
                ),
                Some(MinchoParams::default()),
                None,
            )
            .unwrap();
            let vf_bytes = fs::read(&vf_otf).unwrap();
            let rep = verify_font(&vf_bytes, &[], &[]).unwrap();
            let vr = rep.variable.unwrap();
            assert_eq!(vr.sampled_draw_errors, 0);
            assert_eq!(vr.sampled_non_finite_coords, 0);

            let vf_v: serde_json::Value =
                serde_json::from_str(&fs::read_to_string(&vf_mf).unwrap()).unwrap();
            assert_eq!(vf_v["finish_mode"], expected_str);
            assert_eq!(vf_v["finish_feet"], true);
            assert_eq!(vf_v["finish_crossbar"], true);
            assert_eq!(vf_v["volumes"][0]["finish_mode"], expected_str);
            assert_eq!(vf_v["volumes"][0]["variable_incompatible_parts"], 0);
            assert!(vf_v["volumes"][0]["finish_crossbar_changed"].as_u64().unwrap() >= 1);
            assert!(vf_v["volumes"][0]["finish_feet_changed"].as_u64().unwrap() >= 1);
        }

        let _ = fs::remove_dir_all(&out_dir);
    }

    #[test]
    fn stage23_variable_woff2_and_to_woff2_cli_roundtrip() {
        let out_dir = std::env::temp_dir().join(format!(
            "moji_stage23_woff2_cli_{}_{:?}",
            std::process::id(),
            std::thread::current().id()
        ));
        let _ = fs::remove_dir_all(&out_dir);
        fs::create_dir_all(&out_dir).unwrap();
        let dump_path = out_dir.join("dump.txt");
        let glyphs_path = out_dir.join("glyphs.txt");

        let shared_curve = "2:0:7:60:40:30:95:20:155$2:22:0:140:50:115:90:85:115";
        let ideo_radical =
            "1:0:2:105:35:165:35$1:0:0:105:35:105:165$1:0:0:165:35:165:165$1:0:0:105:165:165:165";
        fs::write(
            &dump_path,
            format!(
                "u4e00 | 一 | 1:0:0:20:100:180:100\n\
                 u4e01 | 丁 | {shared_curve}${ideo_radical}$1:0:0:25:180:175:180\n\
                 u4e03 | 七 | {shared_curve}${ideo_radical}$1:0:0:25:25:175:25\n\
                 u3042 | あ | {shared_curve}$1:0:0:145:40:145:160\n"
            ),
        )
        .unwrap();
        fs::write(&glyphs_path, "u4e00\nu4e01\nu4e03\nu3042\n").unwrap();

        let otf_out = out_dir.join("bunsen-vf.otf");
        let woff2_expected = out_dir.join("bunsen-vf.woff2");
        let mf_path = out_dir.join("bunsen-vf.manifest.json");
        run_build_font(
            BuildFontArgs {
                weight: crate::weight::Weight::Regular,
                finish: crate::weight::FinishMode::None,
                finish_feet: false,
                finish_crossbar: false,
                dump: dump_path.clone(),
                out: otf_out.clone(),
                glyphs: Some(glyphs_path.clone()),
                ipamj: None,
                acgjm: None,
                unicode_data: None,
                ivd: None,
                svs: None,
                ai_catalog: None,
                overlay_kage: None,
                jisx0213_overrides: None,
                backward_compat_pup: None,
                parts_config: None,
                parts_profile: None,
                params: None,
                style: CliStyle::Mincho,
                format: CliFontFormat::Otf,
                tt_hinting: CliTrueTypeHinting::None,
                cff_hinting: CliCffHinting::Auto,
                cff_keying: CliCffKeying::Cid,
                cff_simplify: true,
                cff_subroutinize: true,
                vertical: CliVerticalMode::Auto,
                gpos: CliGposMode::Auto,
                latin_metrics: CliLatinMetrics::Proportional,
                variable: true,
                pack_otc: false,
                woff2: true,
                woff2_quality: 4,
                set: CliFontSet::Sample,
                face: CliPanCjkFace::All,
                limit: None,
                family: Some("Bunsen WOFF2 Test".into()),
                family_ja: None,
                version_str: Some("Version 0.9.0".into()),
                remove_overlaps: false,
                manifest: Some(mf_path.clone()),
                verify: true,
            },
            Some(MinchoParams::default()),
            None,
        )
        .unwrap();

        assert!(otf_out.exists());
        assert!(woff2_expected.exists());
        let w2_bytes = fs::read(&woff2_expected).unwrap();
        assert!(w2_bytes.starts_with(b"wOF2"));
        assert_eq!(w2_bytes.len() % 4, 0);

        let mf_v: serde_json::Value =
            serde_json::from_str(&fs::read_to_string(&mf_path).unwrap()).unwrap();
        assert_eq!(mf_v["volumes"][0]["cff_simplify"], true);
        assert_eq!(mf_v["volumes"][0]["cff_subroutinize"], true);
        assert_eq!(mf_v["volumes"][0]["woff2_bytes"], w2_bytes.len());

        // verify-font must inspect .woff2 directly as well as unpacked CFF2 subrs.
        let vjson_w2 = out_dir.join("verify-w2.json");
        run_verify_font(&woff2_expected, Some(&vjson_w2)).unwrap();
        let vj: serde_json::Value =
            serde_json::from_str(&fs::read_to_string(&vjson_w2).unwrap()).unwrap();
        assert_eq!(vj["outline_format"], "cff2");
        let total_subrs = vj["variable"]["cff2_global_subrs"].as_u64().unwrap()
            + vj["variable"]["cff2_local_subrs_total"].as_u64().unwrap();
        assert!(
            total_subrs > 0,
            "expected global or local subrs via CFF2 VF pipeline"
        );

        // Build a TTF and test standalone `run_to_woff2`.
        let ttf_out = out_dir.join("bunsen.ttf");
        let ttf_mf = out_dir.join("bunsen-ttf.manifest.json");
        run_build_font(
            BuildFontArgs {
                weight: crate::weight::Weight::Regular,
                finish: crate::weight::FinishMode::None,
                finish_feet: false,
                finish_crossbar: false,
                dump: dump_path.clone(),
                out: ttf_out.clone(),
                glyphs: Some(glyphs_path.clone()),
                ipamj: None,
                acgjm: None,
                unicode_data: None,
                ivd: None,
                svs: None,
                ai_catalog: None,
                overlay_kage: None,
                jisx0213_overrides: None,
                backward_compat_pup: None,
                parts_config: None,
                parts_profile: None,
                params: None,
                style: CliStyle::Gothic,
                format: CliFontFormat::Ttf,
                tt_hinting: CliTrueTypeHinting::None,
                cff_hinting: CliCffHinting::Auto,
                cff_keying: CliCffKeying::Cid,
                cff_simplify: true,
                cff_subroutinize: true,
                vertical: CliVerticalMode::Auto,
                gpos: CliGposMode::Auto,
                latin_metrics: CliLatinMetrics::Proportional,
                variable: false,
                pack_otc: false,
                woff2: false,
                woff2_quality: 9,
                set: CliFontSet::Sample,
                face: CliPanCjkFace::All,
                limit: None,
                family: Some("Bunsen TTF Test".into()),
                family_ja: None,
                version_str: Some("Version 0.9.0".into()),
                remove_overlaps: false,
                manifest: Some(ttf_mf),
                verify: true,
            },
            None,
            Some(GothicParams::default()),
        )
        .unwrap();
        let ttf_w2 = out_dir.join("bunsen.woff2");
        run_to_woff2(&ttf_out, Some(&ttf_w2), 6, true).unwrap();
        assert!(ttf_w2.exists());
        run_verify_font(&ttf_w2, None).unwrap();

        // Reject --format otc --woff2 cleanly.
        assert!(
            run_build_font(
                BuildFontArgs {
                    weight: crate::weight::Weight::Regular,
                    finish: crate::weight::FinishMode::None,
                    finish_feet: false,
                    finish_crossbar: false,
                    dump: dump_path,
                    out: out_dir.join("bad.otc"),
                    glyphs: Some(glyphs_path),
                    ipamj: None,
                    acgjm: None,
                    unicode_data: None,
                    ivd: None,
                    svs: None,
                    ai_catalog: None,
                    overlay_kage: None,
                    jisx0213_overrides: None,
                    backward_compat_pup: None,
                    parts_config: None,
                    parts_profile: None,
                    params: None,
                    style: CliStyle::Mincho,
                    format: CliFontFormat::Otc,
                    tt_hinting: CliTrueTypeHinting::None,
                    cff_hinting: CliCffHinting::Auto,
                    cff_keying: CliCffKeying::Cid,
                    cff_simplify: true,
                    cff_subroutinize: true,
                    vertical: CliVerticalMode::Auto,
                    gpos: CliGposMode::Auto,
                    latin_metrics: CliLatinMetrics::Proportional,
                    variable: true,
                    pack_otc: false,
                    woff2: true,
                    woff2_quality: 9,
                    set: CliFontSet::Sample,
                    face: CliPanCjkFace::All,
                    limit: None,
                    family: None,
                    family_ja: None,
                    version_str: None,
                    remove_overlaps: false,
                    manifest: None,
                    verify: true,
                },
                Some(MinchoParams::default()),
                None,
            )
            .is_err()
        );

        let _ = fs::remove_dir_all(&out_dir);
    }

    #[test]
    fn stage24_pancjk_three_face_otc_ivd_svs_pup_and_woff2() {
        use skrifa::FontRef;
        use skrifa::MetadataProvider;
        use skrifa::charmap::MapVariant;
        use skrifa::raw::TableProvider;

        let root_dir =
            std::env::temp_dir().join(format!("moji-cli-stage24-pancjk-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root_dir);
        let all_dir = root_dir.join("all");
        let split_dir = root_dir.join("split");
        fs::create_dir_all(&all_dir).unwrap();
        fs::create_dir_all(&split_dir).unwrap();

        let dump_path = root_dir.join("dump.txt");
        let ipamj_path = root_dir.join("ipamj-mini.ttf");
        let acgjm_path = root_dir.join("acgjm-mini.ttf");
        let ucd_path = root_dir.join("UnicodeData.txt");
        let svs_path = root_dir.join("StandardizedVariants.txt");
        let ivd_path = root_dir.join("IVD_Sequences.txt");

        let sq = box_path(20.0, 40.0, 180.0, 160.0);
        let ref_opts = FontBuildOptions::default();
        let ipamj_bytes = build_font(
            &[
                GlyphEntry {
                    name: "mj000001".into(),
                    path: sq.clone(),
                    codepoints: vec!['\u{4E00}'],
                    advance_width: Some(2048),
                    advance_height: None,
                    has_overlaps: Some(false),
                },
                GlyphEntry {
                    name: "mj000002".into(),
                    path: box_path(30.0, 30.0, 170.0, 170.0),
                    codepoints: Vec::new(),
                    advance_width: Some(2048),
                    advance_height: None,
                    has_overlaps: Some(false),
                },
            ],
            &[IvsMapping {
                base: '\u{4E00}',
                selector: '\u{E0100}',
                glyph_name: "mj000002".into(),
            }],
            &ref_opts,
            FontFormat::Ttf,
        )
        .unwrap();
        fs::write(&ipamj_path, &ipamj_bytes).unwrap();

        let acgjm_bytes = build_font(
            &[GlyphEntry {
                name: "gj000001".into(),
                path: sq,
                codepoints: vec!['\u{100000}'],
                advance_width: Some(2048),
                advance_height: None,
                has_overlaps: Some(false),
            }],
            &[],
            &ref_opts,
            FontFormat::Ttf,
        )
        .unwrap();
        fs::write(&acgjm_path, &acgjm_bytes).unwrap();

        fs::write(
            &dump_path,
            "\
jmj-000001 | jmj-000001 | 1:0:0:20:100:180:100
jmj-000002 | jmj-000002 | 1:0:2:60:20:60:180$1:0:0:40:100:160:100
jgj-000001 | jgj-000001 | 1:0:0:20:80:180:80$1:0:0:20:120:180:120
u4e00-ue0101 | u4e00-ue0101 | 99:0:0:0:0:200:200:jmj-000001
u4e00-ue0102 | u4e00-ue0102 | 1:0:0:20:90:180:90$1:0:2:100:20:100:180
aj1-00001 | aj1-00001 | 1:0:2:50:20:50:180$1:0:0:30:100:170:100
hdic-hd001 | hdic-hd001 | 1:0:2:70:20:70:180$1:0:0:30:120:170:120
u4e00-ue0105 | u4e00-ue0105 | 1:0:2:80:20:80:180$1:0:0:30:140:170:140
u4e00-ue0106 | u4e00-ue0106 | 1:0:2:90:20:90:180$1:0:0:30:160:170:160
u4e00-ue0107 | u4e00-ue0107 | 1:0:2:110:20:110:180$1:0:0:30:60:170:60
uf900 | uf900 | 1:0:0:20:100:180:100
u3400 | u3400 | 1:0:0:25:50:175:50$1:0:2:100:50:100:170
u20000 | u20000 | 1:0:0:25:70:175:70$1:0:2:100:70:100:170
u323b0-j | u323b0-j | 1:0:0:25:90:175:90$1:0:2:100:90:100:170
u323b0-ue0100 | u323b0-ue0100 | 1:0:2:130:20:130:180$1:0:0:30:50:170:50
u31c0 | u31c0 | 1:0:0:30:100:170:100
u1b001 | u1b001 | 1:0:2:100:30:100:170$1:0:0:40:150:160:150
",
        )
        .unwrap();

        fs::write(
            &ucd_path,
            "\
31C0;CJK STROKE T;So;0;ON;;;;;N;;;;;
3400;<CJK Ideograph Extension A, First>;Lo;0;L;;;;;N;;;;;
3400;<CJK Ideograph Extension A, Last>;Lo;0;L;;;;;N;;;;;
4E00;<CJK Ideograph, First>;Lo;0;L;;;;;N;;;;;
4E00;<CJK Ideograph, Last>;Lo;0;L;;;;;N;;;;;
F900;CJK COMPATIBILITY IDEOGRAPH-F900;Lo;0;L;8C48;;;;N;;;;;
1B001;HIRAGANA LETTER ARCHAIC YE;Lo;0;L;;;;;N;;;;;
20000;<CJK Ideograph Extension B, First>;Lo;0;L;;;;;N;;;;;
20000;<CJK Ideograph Extension B, Last>;Lo;0;L;;;;;N;;;;;
323B0;<CJK Ideograph Extension J, First>;Lo;0;L;;;;;N;;;;;
323B0;<CJK Ideograph Extension J, Last>;Lo;0;L;;;;;N;;;;;
",
        )
        .unwrap();

        fs::write(
            &svs_path,
            "4E00 FE00; CJK COMPATIBILITY IDEOGRAPH-F900; #\n",
        )
        .unwrap();

        fs::write(
            &ivd_path,
            "\
4E00 E0100; Moji_Joho; MJ000002
4E00 E0101; Adobe-Japan1; CID+1
4E00 E0102; Hanyo-Denshi; KS0001
4E00 E0103; Adobe-Japan1; CID+1
4E00 E0104; Hanyo-Denshi; HD001
4E00 E0105; CAAPH; C0001
4E00 E0106; MSARG; M0001
4E00 E0107; KRName; K0001
323B0 E0100; CAAPH; C0002
",
        )
        .unwrap();

        let mk_pancjk_args = |out: PathBuf, face: CliPanCjkFace, pack_otc: bool| BuildFontArgs {
            weight: crate::weight::Weight::Regular,
            finish: crate::weight::FinishMode::None,
            finish_feet: false,
            finish_crossbar: false,
            dump: dump_path.clone(),
            out,
            glyphs: None,
            ipamj: Some(ipamj_path.clone()),
            acgjm: Some(acgjm_path.clone()),
            unicode_data: Some(ucd_path.clone()),
            ivd: Some(ivd_path.clone()),
            svs: Some(svs_path.clone()),
            ai_catalog: None,
            overlay_kage: None,
            jisx0213_overrides: None,
            backward_compat_pup: None,
            parts_config: None,
            parts_profile: None,
            params: None,
            style: CliStyle::Mincho,
            format: CliFontFormat::Otf,
            tt_hinting: CliTrueTypeHinting::None,
            cff_hinting: CliCffHinting::Auto,
            cff_keying: CliCffKeying::Cid,
            cff_simplify: true,
            cff_subroutinize: true,
            vertical: CliVerticalMode::Auto,
            gpos: CliGposMode::Auto,
            latin_metrics: CliLatinMetrics::Proportional,
            variable: false,
            pack_otc,
            woff2: true,
            woff2_quality: 4,
            set: CliFontSet::Pancjk,
            face,
            limit: None,
            family: None,
            family_ja: None,
            version_str: Some("Version 0.9.0".into()),
            remove_overlaps: false,
            manifest: None,
            verify: true,
        };

        run_build_font(
            mk_pancjk_args(all_dir.clone(), CliPanCjkFace::All, true),
            Some(MinchoParams::default()),
            None,
        )
        .unwrap();

        let otc_path = all_dir.join("BunsenMincho-PanCJK.otc");
        assert!(otc_path.exists());
        let otc_bytes = fs::read(&otc_path).unwrap();
        let col_rep = verify_collection(&otc_bytes).unwrap();
        assert_eq!(col_rep.num_faces, 3);

        // Verify Face 0 (MJ), Face 1 (GJ), Face 2 (EX) cmap + IVS/SVS + OS/2 bits
        let resolve_uvs = |f: &FontRef, b: char, vs: char| {
            let cm = f.charmap();
            match cm.map_variant(b, vs) {
                Some(MapVariant::UseDefault) => cm.map(b),
                Some(MapVariant::Variant(g)) => Some(g),
                None => None,
            }
        };

        let f_mj = FontRef::from_index(&otc_bytes, 0).unwrap();
        let g_4e00 = f_mj.charmap().map('\u{4E00}').unwrap();
        assert_eq!(resolve_uvs(&f_mj, '\u{4E00}', '\u{E0101}'), Some(g_4e00));
        assert_eq!(resolve_uvs(&f_mj, '\u{4E00}', '\u{FE00}'), Some(g_4e00));
        for vs in [
            '\u{E0100}',
            '\u{E0102}',
            '\u{E0103}',
            '\u{E0104}',
            '\u{E0105}',
            '\u{E0106}',
            '\u{E0107}',
        ] {
            let gv = resolve_uvs(&f_mj, '\u{4E00}', vs).unwrap();
            assert_ne!(gv, g_4e00, "expected distinct GID for U+4E00 + {vs:?}");
        }
        assert!(f_mj.charmap().map('\u{100000}').is_none());
        assert!(f_mj.charmap().map('\u{323B0}').is_none());

        let f_gj = FontRef::from_index(&otc_bytes, 1).unwrap();
        assert!(f_gj.charmap().map('\u{100000}').is_some());

        let f_ex = FontRef::from_index(&otc_bytes, 2).unwrap();
        for ch in [
            '\u{3400}',
            '\u{F900}',
            '\u{20000}',
            '\u{323B0}',
            '\u{31C0}',
            '\u{1B001}',
        ] {
            assert!(
                f_ex.charmap().map(ch).is_some(),
                "EX face missing U+{:04X}",
                ch as u32
            );
        }
        let g_323b0 = f_ex.charmap().map('\u{323B0}').unwrap();
        let g_323b0_ivs = resolve_uvs(&f_ex, '\u{323B0}', '\u{E0100}').unwrap();
        assert_ne!(g_323b0_ivs, g_323b0);
        let os2_ex = f_ex.os2().unwrap();
        // Bit 49 = bit 17 of ulUnicodeRange2; Bit 57 = bit 25; Bit 59 = bit 27
        assert_ne!(os2_ex.ul_unicode_range_2() & (1 << 17), 0);
        assert_ne!(os2_ex.ul_unicode_range_2() & (1 << 25), 0);
        assert_ne!(os2_ex.ul_unicode_range_2() & (1 << 27), 0);

        for face_name in ["BunsenMincho-MJ", "BunsenMincho-GJ", "BunsenMincho-EX"] {
            let w2 = all_dir.join(format!("{face_name}.woff2"));
            assert!(w2.exists(), "missing {}", w2.display());
            run_verify_font(&w2, None).unwrap();
        }

        let mf_path = all_dir.join("manifest-pancjk.json");
        let mf_v: serde_json::Value =
            serde_json::from_str(&fs::read_to_string(&mf_path).unwrap()).unwrap();
        let cov = &mf_v["pancjk_coverage"];
        assert_eq!(cov["unicode_cjk_ideographs_covered"], 5);
        assert_eq!(cov["unicode_aux_covered"], 2);
        assert_eq!(cov["svs_covered"], 1);
        assert_eq!(cov["ivd_covered"], 9);
        assert_eq!(cov["mj_uvs_zero_gid_reused"], 2);
        assert_eq!(cov["ex_uvs_new_glyphs"], 1);

        // Verify split --face mj/gj/ex + run_pack_otc matches identically
        for face in [CliPanCjkFace::Mj, CliPanCjkFace::Gj, CliPanCjkFace::Ex] {
            run_build_font(
                mk_pancjk_args(split_dir.clone(), face, false),
                Some(MinchoParams::default()),
                None,
            )
            .unwrap();
        }
        assert!(split_dir.join("manifest-pancjk-mj.json").exists());
        assert!(split_dir.join("manifest-pancjk-gj.json").exists());
        assert!(split_dir.join("manifest-pancjk-ex.json").exists());
        let packed_otc = split_dir.join("BunsenMincho-PanCJK-split.otc");
        run_pack_otc(
            &[
                split_dir.join("BunsenMincho-MJ.otf"),
                split_dir.join("BunsenMincho-GJ.otf"),
                split_dir.join("BunsenMincho-EX.otf"),
            ],
            &packed_otc,
            true,
        )
        .unwrap();
        let packed_rep = verify_collection(&fs::read(&packed_otc).unwrap()).unwrap();
        assert_eq!(packed_rep.num_faces, 3);
        assert_eq!(packed_rep.total_glyphs, col_rep.total_glyphs);

        let _ = fs::remove_dir_all(&root_dir);
    }

    #[test]
    fn parse_font_revision_from_version_str_handles_release_and_branch_tags() {
        assert!((parse_font_revision_from_version_str("Version 0.2.0").unwrap() - 0.2).abs() < 1e-6);
        assert!(
            (parse_font_revision_from_version_str("Version 0.2.1 (mincho-v6)").unwrap() - 0.201)
                .abs()
                < 1e-6
        );
        assert!((parse_font_revision_from_version_str("bunsen-v0.2.0").unwrap() - 0.2).abs() < 1e-6);
        assert!((parse_font_revision_from_version_str("Version 1.0.0").unwrap() - 1.0).abs() < 1e-6);
        for (label, revision) in [
            ("Version 0.9.0", 0.900),
            ("bunsen-v0.10.0", 0.910),
            ("Version 0.10.1", 0.911),
            ("Version 0.11.0", 0.920),
            ("Version 0.100.0", 0.999),
        ] {
            assert!((parse_font_revision_from_version_str(label).unwrap() - revision).abs() < 1e-6);
        }
        assert_eq!(parse_font_revision_from_version_str("invalid"), None);
    }

    #[test]
    fn build_single_volume_with_explicit_version_records_name_id5_and_head_font_revision() {
        use read_fonts::{FontRef, TableProvider, types::NameId};
        use std::time::{SystemTime, UNIX_EPOCH};
        let mut store = MemoryGlyphStore::new();
        store.insert("u4e00", "1:0:0:20:100:180:100");
        let tick = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let out_dir =
            std::env::temp_dir().join(format!("moji-version-test-{}-{tick}", std::process::id()));
        fs::create_dir_all(&out_dir).unwrap();
        let out_otf = out_dir.join("versioned.otf");

        let targets = vec![GlyphTarget {
            post_name: "u4e00".into(),
            kage_name: "u4e00".into(),
            provenance: "glyph_list".into(),
            base_cps: vec!['一'],
            ivs_pairs: vec![],
            ref_advance_width: 2048,
        }];
        let render_cfg = StyleRenderConfig::Mincho(
            RenderOptions::default(),
            crate::weight::Config::new(crate::weight::Weight::Regular, false).unwrap(),
        );
        let rev = resolve_font_revision(CliStyle::Mincho, "Version 0.2.0", true);
        let (_manifest, blob) = build_single_volume_with_revision(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::Auto,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::Auto,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "TestVer",
            Some(&out_otf),
            targets,
            0,
            "Bunsen Version Test".into(),
            None,
            "Version 0.2.0".into(),
            false,
            true,
            Some(rev),
        )
        .unwrap();
        let _ = fs::remove_dir_all(&out_dir);

        let font = FontRef::new(&blob).unwrap();
        let head = font.head().unwrap();
        let parsed_rev = f64::from(head.font_revision().to_f32());
        assert!(
            (parsed_rev - 0.2).abs() < 0.001,
            "expected head.fontRevision ~= 0.2, got {parsed_rev}"
        );
        let name_tbl = font.name().unwrap();
        let str_data = name_tbl.string_data();
        let ver_names: Vec<String> = name_tbl
            .name_record()
            .iter()
            .filter(|r| r.name_id() == NameId::VERSION_STRING)
            .filter_map(|r| r.string(str_data).ok())
            .map(|ns| ns.chars().collect())
            .collect();
        assert!(
            ver_names.iter().any(|s| s == "Version 0.2.0"),
            "missing Version 0.2.0 in name table: {ver_names:?}"
        );
    }

    #[test]
    fn proportional_latin_baseline_normalization_static_and_variable() {
        use skrifa::MetadataProvider;
        use skrifa::{FontRef, Tag};

        struct YBoundsPen(kurbo::BezPath);
        impl skrifa::outline::OutlinePen for YBoundsPen {
            fn move_to(&mut self, x: f32, y: f32) {
                self.0.move_to((f64::from(x), f64::from(y)));
            }
            fn line_to(&mut self, x: f32, y: f32) {
                self.0.line_to((f64::from(x), f64::from(y)));
            }
            fn quad_to(&mut self, cx: f32, cy: f32, x: f32, y: f32) {
                self.0
                    .quad_to((f64::from(cx), f64::from(cy)), (f64::from(x), f64::from(y)));
            }
            fn curve_to(&mut self, c0x: f32, c0y: f32, c1x: f32, c1y: f32, x: f32, y: f32) {
                self.0.curve_to(
                    (f64::from(c0x), f64::from(c0y)),
                    (f64::from(c1x), f64::from(c1y)),
                    (f64::from(x), f64::from(y)),
                );
            }
            fn close(&mut self) {
                self.0.close_path();
            }
        }

        let mut store = MemoryGlyphStore::new();
        // Realistic GlyphWiki-like jittered baselines (y1=165..173) plus descender 'p' (y1=198)
        store.insert(
            "u0041",
            "1:7032:32:46:31:14:168$1:7032:32:46:31:78:168$1:2:2:24:120:71:120$1:2:2:2:168:27:168$1:2:2:62:168:98:168",
        );
        store.insert(
            "u0048",
            "1:0:0:14:33:14:170$1:0:0:82:33:82:170$1:2:2:14:98:82:98$1:2:2:2:170:26:170$1:2:2:70:170:94:170",
        );
        store.insert(
            "u004f",
            "6:32:7:12:100:10:56:30:30:53:30$6:32:7:12:100:10:144:30:170:53:170$6:32:7:88:100:90:144:70:168:47:170$6:32:7:88:100:90:56:70:30:47:30",
        );
        store.insert(
            "u0043",
            "6:32:7:86:55:76:30:54:28:32:30$6:32:7:32:30:12:55:12:100:12:145$6:32:7:12:145:16:170:46:171:84:166",
        );
        store.insert(
            "u0030",
            "6:32:7:16:100:16:58:32:34:50:34$6:32:7:16:100:16:142:32:168:50:168$6:32:7:82:100:82:142:66:168:50:168$6:32:7:82:100:82:58:66:34:50:34",
        );
        store.insert(
            "u0034",
            "1:0:0:64:31:64:168$1:0:0:64:31:16:124$1:2:2:16:124:84:124$1:2:2:48:168:80:168",
        );
        store.insert(
            "u0061",
            "2:7:8:41:83:17:96:26:109$6:7:8:27:90:52:78:71:86:71:112$1:32:32:71:112:71:151$6:32:7:71:151:71:173:86:170:92:152$6:32:7:19:157:14:137:27:122:71:120$6:32:7:18:155:23:173:57:171:66:141",
        );
        store.insert(
            "u006e",
            "1:0:0:20:78:20:168$1:0:0:78:86:78:168$2:2:0:20:88:48:74:78:86$1:2:2:6:168:32:168$1:2:2:64:168:90:168",
        );
        store.insert(
            "u0070",
            "1:32:32:22:86:22:198$6:32:7:81:111:77:87:45:70:24:105$6:32:7:81:109:96:164:39:187:26:148$1:2:2:2:198:42:198",
        );
        store.insert("u002e", "1:0:0:36:154:36:165$1:0:0:36:159:60:159");

        let mk_targets = || {
            vec![
                ('A', "u0041", 500),
                ('H', "u0048", 500),
                ('O', "u004f", 500),
                ('C', "u0043", 500),
                ('0', "u0030", 500),
                ('4', "u0034", 500),
                ('a', "u0061", 500),
                ('n', "u006e", 500),
                ('p', "u0070", 500),
                ('.', "u002e", 500),
            ]
            .into_iter()
            .map(|(ch, kage_name, aw)| GlyphTarget {
                post_name: kage_name.into(),
                kage_name: kage_name.into(),
                provenance: "ucp_fallback".into(),
                base_cps: vec![ch],
                ivs_pairs: vec![],
                ref_advance_width: aw,
            })
            .collect::<Vec<_>>()
        };

        let y_bounds = |blob: &[u8], ch: char, loc: skrifa::instance::LocationRef<'_>| -> (f32, f32) {
            let font = FontRef::new(blob).unwrap();
            let gid = font.charmap().map(ch).unwrap();
            let mut pen = YBoundsPen(kurbo::BezPath::new());
            font.outline_glyphs()
                .get(gid)
                .unwrap()
                .draw(
                    skrifa::outline::DrawSettings::unhinted(skrifa::instance::Size::unscaled(), loc),
                    &mut pen,
                )
                .unwrap();
            let bb = kurbo::Shape::bounding_box(&pen.0);
            (bb.y0 as f32, bb.y1 as f32)
        };

        // 1. Static OTF proportional Latin baseline normalization
        let render_cfg = StyleRenderConfig::Mincho(
            RenderOptions::default(),
            crate::weight::Config::new(crate::weight::Weight::Regular, false).unwrap(),
        );
        let (_m_static, otf_static) = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::Auto,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::None,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "LatinBaselineStatic",
            None,
            mk_targets(),
            0,
            "Latin Baseline Static".into(),
            None,
            "Version 0.2.0".into(),
            false,
            true,
        )
        .unwrap();
        for ch in ['A', 'H', '4', 'n', '.'] {
            let (min_y, _) = y_bounds(&otf_static, ch, skrifa::instance::LocationRef::default());
            assert!(
                min_y.abs() <= 2.0,
                "static flat Latin '{ch}' baseline should be ~0 EM, got min_y={min_y}"
            );
        }
        for ch in ['O', 'C', '0', 'a'] {
            let (min_y, _) = y_bounds(&otf_static, ch, skrifa::instance::LocationRef::default());
            assert!(
                (-11.0..=-3.0).contains(&min_y),
                "static round Latin '{ch}' overshoot should be ~-7 EM, got min_y={min_y}"
            );
        }
        let (p_min_y, _) = y_bounds(&otf_static, 'p', skrifa::instance::LocationRef::default());
        assert!(
            p_min_y < -100.0,
            "static descender 'p' should stay below -100 EM, got {p_min_y}"
        );

        // 2. Variable OTF proportional Latin baseline normalization across 300..700
        let var_cfg = VariableRenderConfig::Mincho(Box::new(
            moji_kage_engine::variable::MinchoMasterRenderer::new(MinchoParams::default()),
        ));
        let ctx = VolumeBuildContext {
            store: &store,
            ai_frozen: None,
            active_profile: None,
            validation_diagnostics: &[],
            style: CliStyle::Mincho,
            format: CliFontFormat::Otf,
            tt_hinting: CliTrueTypeHinting::None,
            cff_hinting: CliCffHinting::Auto,
            cff_keying: CliCffKeying::Cid,
            cff_simplify: true,
            cff_subroutinize: true,
            woff2: false,
            woff2_quality: 9,
            vertical: CliVerticalMode::None,
            gpos_mode: CliGposMode::Auto,
            latin_metrics: CliLatinMetrics::Proportional,
            remove_overlaps: false,
            verify: true,
            font_revision_override: None,
        };
        let req = VolumeBuildRequest {
            set_kind: "custom",
            volume_name: "LatinBaselineVF",
            out_path: None,
            targets: mk_targets(),
            jp90_substitutions: Vec::new(),
            unmatched_count: 0,
            family_en: "Latin Baseline VF".into(),
            family_ja: None,
            version_str: "Version 0.2.0".into(),
        };
        let (m_vf, otf_vf) = build_variable_volume(&ctx, &var_cfg, req).unwrap();
        assert_eq!(m_vf.variable_incompatible_parts, 0);

        let vf_font = FontRef::new(&otf_vf).unwrap();
        for weight in [300.0_f32, 400.0_f32, 700.0_f32] {
            let loc = vf_font.axes().location([(Tag::new(b"wght"), weight)]);
            let loc_ref = skrifa::instance::LocationRef::from(&loc);
            for ch in ['A', 'H', '4', 'n', '.'] {
                let (min_y, _) = y_bounds(&otf_vf, ch, loc_ref);
                assert!(
                    min_y.abs() <= 3.0,
                    "VF weight={weight} flat Latin '{ch}' min_y={min_y} expected near 0 EM"
                );
            }
            let (o_min_y, _) = y_bounds(&otf_vf, 'O', loc_ref);
            assert!(
                (-12.0..=-2.0).contains(&o_min_y),
                "VF weight={weight} round Latin 'O' min_y={o_min_y} expected ~-7 EM"
            );
            let (vp_min_y, _) = y_bounds(&otf_vf, 'p', loc_ref);
            assert!(
                vp_min_y < -100.0,
                "VF weight={weight} descender 'p' should stay below -100 EM, got {vp_min_y}"
            );
        }
    }

    #[test]
    fn greek_and_cyrillic_receive_proportional_advances_static_and_variable() {
        use skrifa::raw::TableProvider;
        use skrifa::{FontRef, MetadataProvider};

        let mut store = MemoryGlyphStore::new();
        // Halfwidth KAGE glyphs (x inside 0..100), even when reference advance is fullwidth (2048).
        store.insert("u0391", "1:7032:32:46:31:14:168$1:7032:32:46:31:78:168$1:2:2:24:120:71:120");
        store.insert("u03b1", "2:32:7:15:129:16:170:49:168$2:32:7:15:131:16:84:49:82$1:32:32:74:84:74:168");
        store.insert("u0410", "1:7032:32:46:31:14:168$1:7032:32:46:31:78:168$1:2:2:24:120:71:120");
        store.insert("u0430", "6:7:8:27:90:52:78:71:86:71:112$1:32:32:71:112:71:168$2:32:7:22:140:24:170:71:165");

        let mk_targets = || {
            [
                ('\u{0391}', "u0391", 2048),
                ('\u{03b1}', "u03b1", 2048),
                ('\u{0410}', "u0410", 2048),
                ('\u{0430}', "u0430", 2048),
            ]
            .into_iter()
            .map(|(ch, kage_name, aw)| GlyphTarget {
                post_name: kage_name.into(),
                kage_name: kage_name.into(),
                provenance: "ucp_fallback".into(),
                base_cps: vec![ch],
                ivs_pairs: vec![],
                ref_advance_width: aw,
            })
            .collect::<Vec<_>>()
        };

        let adv_of = |blob: &[u8], ch: char| -> u16 {
            let font = FontRef::new(blob).unwrap();
            let gid = font.charmap().map(ch).unwrap();
            font.hmtx().unwrap().advance(gid).unwrap()
        };

        let render_cfg = StyleRenderConfig::Mincho(
            RenderOptions::default(),
            crate::weight::Config::new(crate::weight::Weight::Regular, false).unwrap(),
        );
        let (_m_static, otf_static) = build_single_volume(
            &store,
            None,
            None,
            &[],
            &render_cfg,
            CliStyle::Mincho,
            CliFontFormat::Otf,
            CliTrueTypeHinting::None,
            CliCffHinting::Auto,
            CliCffKeying::Cid,
            true,
            true,
            false,
            9,
            CliVerticalMode::None,
            CliGposMode::Auto,
            CliLatinMetrics::Proportional,
            "custom",
            "GreekCyrStatic",
            None,
            mk_targets(),
            0,
            "Greek Cyr Static".into(),
            None,
            "Version 0.9.0".into(),
            false,
            true,
        )
        .unwrap();
        let upem = FontRef::new(&otf_static).unwrap().head().unwrap().units_per_em();
        for ch in ['\u{0391}', '\u{03b1}', '\u{0410}', '\u{0430}'] {
            let aw = adv_of(&otf_static, ch);
            assert!(
                aw < upem,
                "static Greek/Cyrillic U+{:04X} should be proportional (< {upem}), got {aw}",
                ch as u32
            );
        }

        let var_cfg = VariableRenderConfig::Mincho(Box::new(
            moji_kage_engine::variable::MinchoMasterRenderer::new(MinchoParams::default()),
        ));
        let ctx = VolumeBuildContext {
            store: &store,
            ai_frozen: None,
            active_profile: None,
            validation_diagnostics: &[],
            style: CliStyle::Mincho,
            format: CliFontFormat::Otf,
            tt_hinting: CliTrueTypeHinting::None,
            cff_hinting: CliCffHinting::Auto,
            cff_keying: CliCffKeying::Cid,
            cff_simplify: true,
            cff_subroutinize: true,
            woff2: false,
            woff2_quality: 9,
            vertical: CliVerticalMode::None,
            gpos_mode: CliGposMode::Auto,
            latin_metrics: CliLatinMetrics::Proportional,
            remove_overlaps: false,
            verify: true,
            font_revision_override: None,
        };
        let req = VolumeBuildRequest {
            set_kind: "custom",
            volume_name: "GreekCyrVF",
            out_path: None,
            targets: mk_targets(),
            jp90_substitutions: Vec::new(),
            unmatched_count: 0,
            family_en: "Greek Cyr VF".into(),
            family_ja: None,
            version_str: "Version 0.9.0".into(),
        };
        let (_m_vf, otf_vf) = build_variable_volume(&ctx, &var_cfg, req).unwrap();
        for ch in ['\u{0391}', '\u{03b1}', '\u{0410}', '\u{0430}'] {
            let aw = adv_of(&otf_vf, ch);
            assert!(
                aw < upem,
                "VF Greek/Cyrillic U+{:04X} should be proportional (< {upem}), got {aw}",
                ch as u32
            );
        }
    }

    #[test]
    fn fill_shape_and_cutout_fonts_build_and_verify_static_and_variable() {
        let mut store = MemoryGlyphStore::new();
        // Box drawing light horizontal (0:96:0 touching edges)
        store.insert("u2500", "0:96:0:0:95.5:200:104.5");
        // Solid triangle (0:96:2 polygon)
        store.insert("u25b2", "0:96:2:100:20:182:175:18:175");
        // Hollow white bullet (0:96:1 inner + 0:94:1 outer cutout)
        store.insert("u25e6", "0:96:1:75:75:125:125$0:94:1:66:66:134:134");
        // Negative circled sans-serif 10 (u1d7e3 + u1d7e2 + 0:94:1 cutout)
        store.insert(
            "u1d7e3",
            "2:32:8:16:48:30:48:50:39$1:32:13:50:172:50:27",
        );
        store.insert(
            "u1d7e2",
            "6:32:0:15:100:16:57:32:35:50:35$6:32:0:15:100:16:143:32:165:50:165$6:32:0:85:100:84:143:68:165:50:165$6:32:0:85:100:84:57:68:35:50:35",
        );
        store.insert(
            "u2793",
            "99:0:0:41:36:175:164:u1d7e3$99:0:0:91:36:225:164:u1d7e2$0:94:1:12:12:188:188",
        );

        let mk_targets = || {
            [
                ('\u{2500}', "u2500"),
                ('\u{25b2}', "u25b2"),
                ('\u{25e6}', "u25e6"),
                ('\u{2793}', "u2793"),
            ]
            .into_iter()
            .map(|(ch, kage_name)| GlyphTarget {
                post_name: kage_name.into(),
                kage_name: kage_name.into(),
                provenance: "ucp_fallback".into(),
                base_cps: vec![ch],
                ivs_pairs: vec![],
                ref_advance_width: 2048,
            })
            .collect::<Vec<_>>()
        };

        let render_cfg = StyleRenderConfig::Mincho(
            RenderOptions::default(),
            crate::weight::Config::new(crate::weight::Weight::Regular, false).unwrap(),
        );
        for (format, name) in [
            (CliFontFormat::Otf, "PillarAStaticOtf"),
            (CliFontFormat::Ttf, "PillarAStaticTtf"),
        ] {
            let (_manifest, bytes) = build_single_volume(
                &store,
                None,
                None,
                &[],
                &render_cfg,
                CliStyle::Mincho,
                format,
                CliTrueTypeHinting::None,
                CliCffHinting::Auto,
                CliCffKeying::Cid,
                true,
                true,
                false,
                9,
                CliVerticalMode::None,
                CliGposMode::Auto,
                CliLatinMetrics::Proportional,
                "custom",
                name,
                None,
                mk_targets(),
                0,
                name.into(),
                None,
                "Version 0.9.0".into(),
                true,
                true,
            )
            .unwrap_or_else(|e| panic!("{name} failed: {e}"));
            let rep = verify_font(&bytes, &[], &[]).unwrap_or_else(|e| panic!("{name} verify failed: {e}"));
            assert!(rep.num_glyphs >= 5, "{name} num_glyphs={}", rep.num_glyphs);
        }

        let var_cfg = VariableRenderConfig::Mincho(Box::new(
            moji_kage_engine::variable::MinchoMasterRenderer::new(MinchoParams::default()),
        ));
        for (format, name) in [
            (CliFontFormat::Otf, "PillarAVfOtf"),
            (CliFontFormat::Ttf, "PillarAVfTtf"),
        ] {
            let ctx = VolumeBuildContext {
                store: &store,
                ai_frozen: None,
                active_profile: None,
                validation_diagnostics: &[],
                style: CliStyle::Mincho,
                format,
                tt_hinting: CliTrueTypeHinting::None,
                cff_hinting: CliCffHinting::Auto,
                cff_keying: CliCffKeying::Cid,
                cff_simplify: true,
                cff_subroutinize: true,
                woff2: false,
                woff2_quality: 9,
                vertical: CliVerticalMode::None,
                gpos_mode: CliGposMode::Auto,
                latin_metrics: CliLatinMetrics::Proportional,
                remove_overlaps: true,
                verify: true,
                font_revision_override: None,
            };
            let req = VolumeBuildRequest {
                set_kind: "custom",
                volume_name: name,
                out_path: None,
                targets: mk_targets(),
                jp90_substitutions: Vec::new(),
                unmatched_count: 0,
                family_en: name.into(),
                family_ja: None,
                version_str: "Version 0.9.0".into(),
            };
            let (_manifest, bytes) =
                build_variable_volume(&ctx, &var_cfg, req).unwrap_or_else(|e| panic!("{name} failed: {e}"));
            let rep = verify_font(&bytes, &[], &[]).unwrap_or_else(|e| panic!("{name} verify failed: {e}"));
            assert!(rep.num_glyphs >= 5, "{name} num_glyphs={}", rep.num_glyphs);
        }
    }

    #[test]
    fn jisx0213_overrides_jp90_and_backward_compat_pup_end_to_end() {
        use skrifa::FontRef;
        use skrifa::MetadataProvider;
        use skrifa::charmap::MapVariant;
        use skrifa::raw::TableProvider;

        let mut store = MemoryGlyphStore::new();
        // Simulated JIS90 vs JIS04 pair (鯖: mj029193=JIS90, mj029194=JIS04)
        store.insert("jmj-029193", "1:0:0:20:40:180:40$1:0:0:20:160:180:160");
        store.insert("jmj-029194", "1:0:0:20:60:180:60$1:0:0:100:20:100:180");
        // Simulated non-mj target (凞: mj007414 -> aj20300 resolved by IVS)
        store.insert("jmj-007414", "1:0:0:30:30:170:30");
        store.insert("aj1-20300", "1:0:0:30:170:170:170");
        // Combining PUP glyph on GJ
        store.insert("u0061-u0300", "1:0:0:40:120:160:120$1:0:0:80:40:120:80");

        let mut mj_targets = vec![
            GlyphTarget {
                post_name: "mj029193".into(),
                kage_name: "jmj-029193".into(),
                provenance: "post_jmj".into(),
                base_cps: vec!['鯖'],
                ivs_pairs: vec![('鯖', '\u{E0100}')],
                ref_advance_width: 2048,
            },
            GlyphTarget {
                post_name: "mj029194".into(),
                kage_name: "jmj-029194".into(),
                provenance: "ivs_post_jmj".into(),
                base_cps: Vec::new(),
                ivs_pairs: vec![('鯖', '\u{E0101}')],
                ref_advance_width: 2048,
            },
            GlyphTarget {
                post_name: "mj007414".into(),
                kage_name: "jmj-007414".into(),
                provenance: "post_jmj".into(),
                base_cps: vec!['凞'],
                ivs_pairs: vec![('凞', '\u{E0107}')],
                ref_advance_width: 2048,
            },
            GlyphTarget {
                post_name: "gid9999".into(), // mismatching post_name forces IVS fallback
                kage_name: "aj1-20300".into(),
                provenance: "ivs_u_fallback".into(),
                base_cps: Vec::new(),
                ivs_pairs: vec![('凞', '\u{E0105}')],
                ref_advance_width: 2048,
            },
        ];

        let overrides: jis_pup::JisX0213Overrides = serde_json::from_str(
            r#"{
                "default_overrides": [
                    {
                        "codepoint": "U+9BD6",
                        "from_post_name": "mj029193",
                        "from_ivs": "U+9BD6 U+E0100",
                        "to_post_name": "mj029194",
                        "to_ivs": "U+9BD6 U+E0101"
                    },
                    {
                        "codepoint": "U+51DE",
                        "from_post_name": "mj007414",
                        "from_ivs": "U+51DE U+E0107",
                        "to_post_name": "aj20300",
                        "to_ivs": "U+51DE U+E0105"
                    }
                ],
                "jp90_substitutions": [
                    {
                        "from_post_name": "mj029194",
                        "from_ivs": "U+9BD6 U+E0101",
                        "to_post_name": "mj029193",
                        "to_ivs": "U+9BD6 U+E0100"
                    }
                ]
            }"#,
        )
        .unwrap();

        let pup: jis_pup::BackwardCompatPup = serde_json::from_str(
            r#"{
                "mj_pup": [
                    { "mj": "mj029193", "pup": "U+101000", "ivs": "U+9BD6 U+E0100" },
                    { "mj": "mj029194", "pup": "U+101001", "ivs": "U+9BD6 U+E0101" }
                ],
                "combining_pup": [
                    { "pup": "U+10022A", "kage_name": "u0061-u0300", "ipamj_advance_2048": 1100 }
                ]
            }"#,
        )
        .unwrap();

        let before_mj_len = mj_targets.len();
        let (applied_ov, jp90_subs) =
            jis_pup::apply_jisx0213_overrides_to_mj_targets(&mut mj_targets, &overrides);
        assert_eq!(applied_ov, 2);
        assert_eq!(jp90_subs.len(), 1);
        assert_eq!(jp90_subs[0].from_glyph, "mj029194");
        assert_eq!(jp90_subs[0].to_glyph, "mj029193");

        let applied_pup = jis_pup::apply_mj_backward_compat_pup(&mut mj_targets, &pup).unwrap();
        assert_eq!(applied_pup, 2);
        assert_eq!(mj_targets.len(), before_mj_len, "mj_pup must add 0 glyphs");

        let var_cfg = VariableRenderConfig::Mincho(Box::new(
            moji_kage_engine::variable::MinchoMasterRenderer::new(MinchoParams::default()),
        ));
        let ctx = VolumeBuildContext {
            store: &store,
            ai_frozen: None,
            active_profile: None,
            validation_diagnostics: &[],
            style: CliStyle::Mincho,
            format: CliFontFormat::Otf,
            tt_hinting: CliTrueTypeHinting::None,
            cff_hinting: CliCffHinting::Auto,
            cff_keying: CliCffKeying::Cid,
            cff_simplify: false,
            cff_subroutinize: false,
            woff2: false,
            woff2_quality: 9,
            vertical: CliVerticalMode::None,
            gpos_mode: CliGposMode::None,
            latin_metrics: CliLatinMetrics::Proportional,
            remove_overlaps: false,
            verify: true,
            font_revision_override: None,
        };
        let (mj_manifest, mj_bytes) = build_variable_volume(
            &ctx,
            &var_cfg,
            VolumeBuildRequest {
                set_kind: "mj",
                volume_name: "MJTest",
                out_path: None,
                targets: mj_targets,
                jp90_substitutions: jp90_subs,
                unmatched_count: 0,
                family_en: "MJ PUP Test".into(),
                family_ja: None,
                version_str: "Version 0.14.0".into(),
            },
        )
        .unwrap();

        let rep = mj_manifest.verification.as_ref().unwrap();
        let vt = rep.vertical.as_ref().unwrap();
        assert!(vt.has_gsub);
        assert_eq!(vt.gsub_jp90_count, 1);
        assert_eq!(vt.gsub_vert_count, 0);
        assert_eq!(vt.gsub_invalid_target_gids, 0);

        let f_mj = FontRef::new(&mj_bytes).unwrap();
        let cm = f_mj.charmap();
        let gid_saba_default = cm.map('鯖').unwrap();
        let gid_saba_pup90 = cm.map('\u{101000}').unwrap();
        let gid_saba_pup04 = cm.map('\u{101001}').unwrap();
        assert_eq!(gid_saba_default, gid_saba_pup04);
        assert_ne!(gid_saba_default, gid_saba_pup90);
        assert_eq!(cm.map_variant('鯖', '\u{E0101}'), Some(MapVariant::UseDefault));
        assert_eq!(
            cm.map_variant('鯖', '\u{E0100}'),
            Some(MapVariant::Variant(gid_saba_pup90))
        );
        let gid_hi_default = cm.map('凞').unwrap();
        assert_eq!(cm.map_variant('凞', '\u{E0105}'), Some(MapVariant::UseDefault));
        assert!(matches!(
            cm.map_variant('凞', '\u{E0107}'),
            Some(MapVariant::Variant(g)) if g != gid_hi_default
        ));
        assert_ne!(f_mj.os2().unwrap().ul_unicode_range_3() & (1 << 26), 0);

        // GJ combining PUP
        let mut gj_targets = Vec::new();
        let (added, missing) =
            jis_pup::append_combining_pup_to_gj_targets(&store, &mut gj_targets, &pup).unwrap();
        assert_eq!((added, missing), (1, 0));
        let (_gj_manifest, gj_bytes) = build_variable_volume(
            &ctx,
            &var_cfg,
            VolumeBuildRequest {
                set_kind: "gj",
                volume_name: "GJTest",
                out_path: None,
                targets: gj_targets,
                jp90_substitutions: Vec::new(),
                unmatched_count: 0,
                family_en: "GJ PUP Test".into(),
                family_ja: None,
                version_str: "Version 0.14.0".into(),
            },
        )
        .unwrap();
        let f_gj = FontRef::new(&gj_bytes).unwrap();
        assert!(f_gj.charmap().map('\u{10022A}').is_some());
        assert_ne!(f_gj.os2().unwrap().ul_unicode_range_3() & (1 << 26), 0);
    }

