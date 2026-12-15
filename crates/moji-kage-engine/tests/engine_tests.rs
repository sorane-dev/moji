use kurbo::Shape;
use moji_kage_engine::{
    RenderOptions, inspect_outline, render_glyph, to_svg_document, to_svg_path,
};
use moji_kage_format::MemoryGlyphStore;

fn sample_store() -> MemoryGlyphStore {
    let mut store = MemoryGlyphStore::new();
    store.insert("u4e00-j", "1:0:0:14:101:186:101");
    store.insert(
        "u53e3-j",
        "1:12:13:42:46:42:154$1:2:2:42:46:158:46$1:22:23:158:46:158:154$1:2:2:42:154:158:154",
    );
    store.insert(
        "u65e5-j",
        "1:12:13:46:32:46:168$1:2:2:46:32:154:32$1:22:23:154:32:154:168$1:2:2:46:98:154:98$1:2:2:46:168:154:168",
    );
    store.insert(
        "u6728-j",
        "1:0:0:18:62:182:62$1:0:0:100:15:100:186$2:32:7:96:62:70:132:14:164$2:7:0:105:62:132:128:179:155",
    );
    store.insert(
        "u6c34-j",
        "1:0:4:100:15:100:182$1:0:2:18:70:73:70$2:22:7:73:70:64:137:13:168$2:0:7:172:56:154:74:120:97$2:7:0:105:26:112:130:181:163",
    );
    store.insert(
        "u5fc3-j",
        "2:7:8:38:80:37:131:15:146$3:0:5:68:63:68:173:148:173$2:7:8:74:19:105:32:118:60$2:7:8:149:79:176:101:182:134",
    );
    store.insert("u4e59-j", "1:0:2:32:33:143:33$4:22:5:143:33:12:167:174:167");
    store.insert(
        "u529b-j",
        "1:0:2:22:60:169:60$2:22:4:169:60:169:150:153:175$6:0:7:97:15:97:132:71:163:13:185",
    );
    store.insert(
        "u8fb6-j",
        "2:7:8:27:21:46:30:58:46$2:7:8:16:57:35:65:49:81$1:0:2:14:107:50:107$1:22:0:50:107:50:158$2:0:7:16:179:35:168:55:154$6:7:0:53:152:68:172:84:181:179:177",
    );
    store.insert(
        "u56d7-j",
        "1:12:13:26:20:26:182$1:2:2:26:20:174:20$1:22:23:174:20:174:182$1:2:2:26:174:174:174",
    );
    store.insert("u7389-j", "1:0:0:52:40:148:40$1:0:0:100:40:100:160$1:0:0:56:98:144:98$1:0:0:40:160:160:160$2:7:8:125:115:136:128:142:143");
    store.insert(
        "u56fd-j",
        "99:0:0:0:0:200:200:u56d7-j$99:0:0:35:30:165:170:u7389-j",
    );
    store
}

#[test]
fn renders_classic_kanji_cleanly_with_and_without_overlap_removal() {
    let store = sample_store();
    let names = [
        "u4e00-j", "u53e3-j", "u65e5-j", "u6728-j", "u6c34-j", "u5fc3-j", "u4e59-j", "u529b-j",
        "u8fb6-j", "u56fd-j",
    ];

    for overlap in [false, true] {
        let opts = RenderOptions {
            remove_overlaps: overlap,
            ..Default::default()
        };
        for name in names {
            let path = render_glyph(&store, name, &opts).unwrap();
            let stats = inspect_outline(&path);
            assert_eq!(stats.non_finite_coords, 0, "non-finite coords in {name}");
            assert!(stats.contour_count > 0, "no contours in {name}");
            let area = path.area();
            assert!(
                area > 100.0,
                "expected positive area for {name}, got {area}"
            );

            if overlap && name == "u53e3-j" {
                assert_eq!(stats.outer_contours, 1, "u53e3-j should have 1 outer");
                assert_eq!(stats.hole_contours, 1, "u53e3-j should have 1 hole");
            }
            if overlap && name == "u65e5-j" {
                assert_eq!(stats.outer_contours, 1, "u65e5-j should have 1 outer");
                assert_eq!(stats.hole_contours, 2, "u65e5-j should have 2 holes");
            }
        }
    }

    let svg = to_svg_document(
        &render_glyph(&store, "u6c34-j", &RenderOptions::default()).unwrap(),
        200.0,
    );
    assert!(svg.contains("<svg"));
    assert!(
        !to_svg_path(&render_glyph(&store, "u4e00-j", &RenderOptions::default()).unwrap())
            .is_empty()
    );
}

#[test]
fn styled_renderer_and_mincho_v2_equivalence() {
    use kurbo::BezPath;
    use moji_kage_engine::{FontStyle, StyleParams, render_doc_glyph, rendered_to_svg};
    use moji_kage_format::doc::parse_kage_doc;

    let store = sample_store();

    // 1. Canonical mincho-v2 outline equivalence between render_glyph and render_doc_glyph
    for name in [
        "u4e00-j", "u53e3-j", "u65e5-j", "u6728-j", "u6c34-j", "u5fc3-j", "u4e59-j", "u529b-j",
        "u8fb6-j", "u56fd-j",
    ] {
        let canonical = render_glyph(&store, name, &RenderOptions::default()).unwrap();
        let doc = parse_kage_doc(moji_kage_format::GlyphStore::get(&store, name).unwrap()).unwrap();
        let styled = render_doc_glyph(&doc, &store, StyleParams::mincho());
        let mut combined = BezPath::new();
        for s in &styled.strokes {
            for el in s.outline.elements() {
                combined.push(*el);
            }
        }
        assert_eq!(
            to_svg_path(&canonical),
            to_svg_path(&combined),
            "render_doc_glyph(Mincho) diverged from canonical render_glyph for {name}"
        );
    }

    // 2. All three styles (Mincho / Gothic / Wireframe) render cleanly to SVG
    let u56fd =
        parse_kage_doc(moji_kage_format::GlyphStore::get(&store, "u56fd-j").unwrap()).unwrap();
    for style in [FontStyle::Mincho, FontStyle::Gothic, FontStyle::Wireframe] {
        let rendered = render_doc_glyph(&u56fd, &store, StyleParams::for_style(style));
        assert_eq!(rendered.strokes.len(), 9);
        let svg = rendered_to_svg(&rendered, 200);
        assert!(svg.starts_with("<svg"));
        assert!(svg.contains("<path"));
    }
}

#[cfg(feature = "raster")]
#[test]
fn stroke_raster_cache_matches_full_rasterization() {
    use moji_kage_engine::StyleParams;
    use moji_kage_engine::raster::{StrokeRasterCache, iou_masks, rasterize_doc_glyph};
    use moji_kage_format::doc::{KageEntry, parse_kage_doc};

    let store = sample_store();
    let glyph = parse_kage_doc(
        "1:0:0:30:90:170:90$1:0:0:100:25:100:175$6:7:8:40:120:90:160:150:110:170:150",
    )
    .unwrap();
    let params = StyleParams::mincho();
    let full = rasterize_doc_glyph(&glyph, &store, params, 64);
    assert!(full.iter().any(|&v| v > 0.5));
    assert!((iou_masks(&full, &full, 0.4) - 1.0).abs() < 1e-5);

    let mut cache = StrokeRasterCache::build(&glyph, &store, params, 64);
    let cached = cache.composite();
    let iou = iou_masks(&full, &cached, 0.4);
    assert!(iou > 0.999, "cache IoU={iou}");

    let mut modified = glyph.clone();
    if let KageEntry::Stroke(s) = &mut modified.entries[0] {
        s.points[0].y = 50.0;
        s.points[1].y = 50.0;
    }
    cache.update_entry(0, &modified, &store);
    let full2 = rasterize_doc_glyph(&modified, &store, params, 64);
    let cached2 = cache.composite();
    let iou2 = iou_masks(&full2, &cached2, 0.4);
    assert!(iou2 > 0.999, "updated cache IoU={iou2}");
}

#[cfg(feature = "raster")]
#[test]
fn stroke_raster_cache_candidate_matches_dense_mincho_v2_mask() {
    use moji_kage_engine::StyleParams;
    use moji_kage_engine::raster::{StrokeRasterCache, iou_masks, rasterize_doc_glyph};
    use moji_kage_format::doc::{KageEntry, parse_kage_doc};

    let store = sample_store();
    // Dense horizontal + vertical stack triggering both global_thin (>18 strokes) and local crowding
    let mut parts = Vec::new();
    for i in 0..14 {
        let y = 22 + i * 11;
        parts.push(format!("1:0:0:28:{y}:172:{y}"));
    }
    for i in 0..8 {
        let x = 32 + i * 18;
        parts.push(format!("1:0:0:{x}:20:{x}:180"));
    }
    let glyph = parse_kage_doc(&parts.join("$")).unwrap();
    let params = StyleParams::mincho();
    let cache = StrokeRasterCache::build(&glyph, &store, params, 64);

    let mut cand = glyph.entries[4].clone();
    if let KageEntry::Stroke(ref mut s) = cand {
        s.points[0].y += 2.0;
        s.points[1].y += 2.0;
    }
    let mut modified = glyph.clone();
    modified.entries[4] = cand.clone();

    let full_after = rasterize_doc_glyph(&modified, &store, params, 64);
    let cand_mask = cache.rasterize_candidate_entry(4, &cand, &store);
    let comp_after = cache.composite_with_candidate(4, &cand_mask);
    let iou = iou_masks(&full_after, &comp_after, 0.4);
    assert!(iou > 0.98, "dense mincho-v2 candidate composite IoU={iou}");

    // Also verify exact parity with update_entry mask and restore_entry_mask rollback
    let mut cache2 = cache.clone();
    let orig_mask = cache2.entry_mask(4).unwrap().to_vec();
    cache2.update_entry(4, &modified, &store);
    let upd_mask = cache2.entry_mask(4).unwrap();
    let cand_entry_iou = iou_masks(&cand_mask, upd_mask, 0.4);
    assert!(
        cand_entry_iou > 0.995,
        "candidate entry vs update_entry mask IoU={cand_entry_iou}"
    );
    cache2.restore_entry_mask(4, orig_mask);
    let restored = cache2.composite();
    let full_orig = rasterize_doc_glyph(&glyph, &store, params, 64);
    assert!(iou_masks(&full_orig, &restored, 0.4) > 0.985);
}

#[test]
fn extended_head_codes_preserve_readable_symbol_weight() {
    let mut store = MemoryGlyphStore::new();
    store.insert("pipe_base", "1:32:32:100:12:100:188");
    store.insert("pipe_7032", "1:7032:32:100:12:100:188");
    store.insert("plus_horiz_7032", "2:7032:0:40:100:100:100:160:100");

    let opts = RenderOptions::default();
    let pipe_base = render_glyph(&store, "pipe_base", &opts).unwrap();
    let pipe_7032 = render_glyph(&store, "pipe_7032", &opts).unwrap();
    let plus_h_7032 = render_glyph(&store, "plus_horiz_7032", &opts).unwrap();

    for (label, path) in [
        ("pipe_base", &pipe_base),
        ("pipe_7032", &pipe_7032),
        ("plus_h_7032", &plus_h_7032),
    ] {
        let stats = inspect_outline(path);
        assert_eq!(stats.non_finite_coords, 0, "non-finite in {label}");
        assert!(stats.contour_count > 0, "no contours in {label}");
    }

    let area_base = pipe_base.area();
    let area_7032 = pipe_7032.area();
    let area_h = plus_h_7032.area();
    assert!(
        area_7032 > 1100.0 && area_7032 < area_base,
        "expected gentle vertical thinning for 7032: base={area_base}, pipe_7032={area_7032}"
    );
    assert!(
        area_h > 450.0,
        "expected horizontal 7032 bar not to collapse: area_h={area_h}"
    );
}

#[test]
fn long_kana_dotstop_curves_preserve_directional_contrast() {
    let mut store = MemoryGlyphStore::new();
    // Chained Kana 2:7:8 -> 2:32:8 horizontal vs vertical pair
    store.insert(
        "kana_horiz",
        "2:7:8:20:100:45:92:70:100$2:32:8:70:100:115:96:160:100",
    );
    store.insert(
        "kana_vert",
        "2:7:8:100:20:92:45:100:70$2:32:8:100:70:96:115:100:160",
    );
    // Cubic 6:7:8 horizontal vs vertical arc
    store.insert("cubic_horiz", "6:7:8:20:100:65:88:115:92:165:100");
    store.insert("cubic_vert", "6:7:8:100:20:88:65:92:115:100:165");
    // Long Kanji oblique teardrop dot vs identical-coordinate 2:32:8 continuation stroke
    store.insert("kanji_teardrop", "2:7:8:55:34:100:65:145:75");
    store.insert("cont_32_8", "2:32:8:55:34:100:65:145:75");
    store.insert("short_dot", "2:7:8:100:40:112:52:122:65");

    let opts = RenderOptions::default();
    let kana_h = render_glyph(&store, "kana_horiz", &opts).unwrap();
    let kana_v = render_glyph(&store, "kana_vert", &opts).unwrap();
    let cubic_h = render_glyph(&store, "cubic_horiz", &opts).unwrap();
    let cubic_v = render_glyph(&store, "cubic_vert", &opts).unwrap();
    let kanji_dot = render_glyph(&store, "kanji_teardrop", &opts).unwrap();
    let cont_32_8 = render_glyph(&store, "cont_32_8", &opts).unwrap();
    let short_dot = render_glyph(&store, "short_dot", &opts).unwrap();

    for path in [
        &kana_h, &kana_v, &cubic_h, &cubic_v, &kanji_dot, &cont_32_8, &short_dot,
    ] {
        let stats = inspect_outline(path);
        assert_eq!(stats.non_finite_coords, 0);
        assert!(stats.contour_count > 0);
    }

    let area_kh = kana_h.area().abs();
    let area_kv = kana_v.area().abs();
    let area_ch = cubic_h.area().abs();
    let area_cv = cubic_v.area().abs();
    let area_kd = kanji_dot.area().abs();
    let area_c32 = cont_32_8.area().abs();
    let area_dot = short_dot.area().abs();

    assert!(
        area_kh < area_kv,
        "expected chained horizontal kana curve thinner than vertical: horiz={area_kh}, vert={area_kv}"
    );
    assert!(
        area_ch < area_cv,
        "expected cubic 6:7:8 horizontal arc thinner than vertical: horiz={area_ch}, vert={area_cv}"
    );
    assert!(
        area_kd > area_c32,
        "expected long kanji teardrop dot to retain fuller weight than 2:32:8 continuation: teardrop={area_kd}, cont={area_c32}"
    );
    assert!(
        area_dot > 0.0,
        "expected short kanji dot to render positive area: dot={area_dot}"
    );
}

#[test]
fn dense_stroke_global_thinning_saturates_smoothly() {
    let store = MemoryGlyphStore::new();
    let params = moji_kage_engine::MinchoParams::default();

    let make_non_overlapping = |count: usize| -> Vec<moji_kage_format::ExpandedStroke> {
        let mut kage = String::new();
        for i in 0..count {
            let x = 20 + (i % 7) * 24;
            let y = 20 + (i / 7) * 35;
            if !kage.is_empty() {
                kage.push('$');
            }
            kage.push_str(&format!("1:0:0:{x}:{y}:{x}:{}", y + 10));
        }
        moji_kage_format::expand_kage(&store, &kage, 1).strokes
    };

    let sparse = make_non_overlapping(5);
    let dense = make_non_overlapping(35);

    let a_sparse = moji_kage_engine::analyze_strokes(&sparse, &params);
    let a_dense = moji_kage_engine::analyze_strokes(&dense, &params);

    assert_eq!(a_sparse.len(), 5);
    assert_eq!(a_dense.len(), 35);
    assert!(
        (a_sparse[0].scale_v - 1.0).abs() < 1e-9,
        "expected 5-stroke glyph unthinned: scale_v={}",
        a_sparse[0].scale_v
    );
    let linear_thin = 1.0 - params.density_strength * 0.015 * (35.0 - params.density_global_thresh);
    assert!(
        a_dense[0].scale_v > linear_thin + 0.03 && a_dense[0].scale_v < 1.0,
        "expected 35-stroke global thinning to saturate above linear ({linear_thin:.4}): scale_v={:.4}",
        a_dense[0].scale_v
    );
}

#[test]
fn gothic_renders_kanji_and_kana_cleanly_with_density_and_contrast() {
    use kurbo::{BezPath, Shape};
    use moji_kage_engine::{
        GothicParams, GothicRenderOptions, StyleParams, render_doc_glyph, render_gothic_glyph,
        render_gothic_kage,
    };
    use moji_kage_format::doc::parse_kage_doc;

    let store = sample_store();
    let opts = GothicRenderOptions::default();

    // 1. Classic Kanji (straight, corner, bend, sweep, hook, otsu, component) render cleanly
    for name in [
        "u4e00-j", "u53e3-j", "u65e5-j", "u6728-j", "u6c34-j", "u5fc3-j", "u4e59-j", "u529b-j",
        "u8fb6-j", "u56fd-j",
    ] {
        let path = render_gothic_glyph(&store, name, &opts).unwrap();
        let stats = inspect_outline(&path);
        assert_eq!(stats.non_finite_coords, 0, "non-finite in {name}");
        assert!(stats.contour_count > 0, "no contours in {name}");

        let doc = parse_kage_doc(moji_kage_format::GlyphStore::get(&store, name).unwrap()).unwrap();
        let styled = render_doc_glyph(&doc, &store, StyleParams::gothic());
        let mut combined = BezPath::new();
        for s in &styled.strokes {
            for el in s.outline.elements() {
                combined.push(*el);
            }
        }
        assert_eq!(
            to_svg_path(&path),
            to_svg_path(&combined),
            "render_doc_glyph(Gothic) diverged from render_gothic_glyph for {name}"
        );
    }

    // 2. Overlap removal produces clean non-empty outline
    let mouth = render_gothic_glyph(
        &store,
        "u53e3-j",
        &GothicRenderOptions {
            remove_overlaps: true,
            ..Default::default()
        },
    )
    .unwrap();
    let mouth_stats = inspect_outline(&mouth);
    assert_eq!(mouth_stats.non_finite_coords, 0);
    assert!(mouth_stats.hole_contours >= 1);

    // 3. Optical contrast: vertical stroke thicker than equal-length horizontal stroke
    let h = render_gothic_kage(&store, "1:0:0:20:100:180:100", &opts).unwrap();
    let v = render_gothic_kage(&store, "1:0:0:100:20:100:180", &opts).unwrap();
    assert!(
        v.area().abs() > h.area().abs(),
        "expected vertical stem wider than horizontal bar in Gothic: v={}, h={}",
        v.area().abs(),
        h.area().abs()
    );

    // 4. Chained Kana DotStop and dense >= 25 stroke kanji render cleanly without collapsing
    let kana = render_gothic_kage(
        &store,
        "2:7:8:40:40:45:90:80:115$2:32:8:80:115:130:105:165:70",
        &opts,
    )
    .unwrap();
    assert!(inspect_outline(&kana).contour_count > 0);

    let mut dense_parts = Vec::new();
    for i in 0..16 {
        let y = 20 + i * 10;
        dense_parts.push(format!("1:0:0:25:{y}:175:{y}"));
    }
    for i in 0..10 {
        let x = 30 + i * 15;
        dense_parts.push(format!("1:0:0:{x}:18:{x}:182"));
    }
    let dense = render_gothic_kage(&store, &dense_parts.join("$"), &opts).unwrap();
    let mut no_thin = opts.clone();
    no_thin.params = GothicParams {
        density_strength: 0.0,
        ..GothicParams::default()
    };
    let dense_unthinned = render_gothic_kage(&store, &dense_parts.join("$"), &no_thin).unwrap();
    assert!(
        dense.area().abs() < dense_unthinned.area().abs(),
        "expected dense Gothic kanji to thin under density saturation"
    );
}

#[cfg(feature = "raster")]
#[test]
fn stroke_raster_cache_supports_gothic_mode() {
    use moji_kage_engine::StyleParams;
    use moji_kage_engine::raster::{StrokeRasterCache, iou_masks, rasterize_doc_glyph};
    use moji_kage_format::doc::{KageEntry, parse_kage_doc};

    let store = sample_store();
    let glyph = parse_kage_doc(
        "1:0:0:30:90:170:90$1:0:0:100:25:100:175$6:7:8:40:120:90:160:150:110:170:150",
    )
    .unwrap();
    let params = StyleParams::gothic();
    let full = rasterize_doc_glyph(&glyph, &store, params, 64);
    let mut cache = StrokeRasterCache::build(&glyph, &store, params, 64);
    let iou1 = iou_masks(&full, &cache.composite(), 0.4);
    assert!(iou1 > 0.999, "gothic initial cache IoU={iou1}");

    let mut cand = glyph.entries[0].clone();
    if let KageEntry::Stroke(ref mut s) = cand {
        s.points[0].y = 55.0;
        s.points[1].y = 55.0;
    }
    let mut modified = glyph.clone();
    modified.entries[0] = cand.clone();
    let full2 = rasterize_doc_glyph(&modified, &store, params, 64);
    let cand_mask = cache.rasterize_candidate_entry(0, &cand, &store);
    let iou_cand = iou_masks(&full2, &cache.composite_with_candidate(0, &cand_mask), 0.4);
    assert!(iou_cand > 0.985, "gothic candidate cache IoU={iou_cand}");
    cache.update_entry(0, &modified, &store);
    let iou2 = iou_masks(&full2, &cache.composite(), 0.4);
    assert!(iou2 > 0.999, "gothic updated cache IoU={iou2}");
}

#[test]
fn gothic_density_and_dot_chaining_preserve_mincho_parity() {
    use moji_kage_engine::{
        DensityConfig, GothicParams, MinchoParams, analyze_strokes, analyze_strokes_with_density,
    };
    use moji_kage_format::expand::expand_glyph;

    let mut store = sample_store();
    // Katakana-like chain: 2:7:8 -> 2:32:7 (ConnectVert + SweepSharp after DotStop)
    store.insert(
        "gothic_chain",
        "2:7:8:40:40:45:90:80:115$2:32:7:80:115:130:105:165:70",
    );
    let chain_strokes = expand_glyph(&store, "gothic_chain", 4).strokes;

    let mincho_p = MinchoParams::default();
    let mincho_analyzed = analyze_strokes(&chain_strokes, &mincho_p);
    let mincho_via_cfg =
        analyze_strokes_with_density(&chain_strokes, &DensityConfig::from_mincho(&mincho_p));
    assert_eq!(mincho_analyzed.len(), mincho_via_cfg.len());
    assert!(!mincho_analyzed[0].dot_tail_chained);
    assert!((mincho_analyzed[0].scale_h - mincho_via_cfg[0].scale_h).abs() < 1e-12);

    let gothic_p = GothicParams::default();
    let gothic_analyzed =
        analyze_strokes_with_density(&chain_strokes, &DensityConfig::from_gothic(&gothic_p));
    assert!(
        gothic_analyzed[0].dot_tail_chained,
        "expected Gothic chain_all_connect_starts to suppress intermediate DotStop before 2:32:7"
    );

    // Dense 16-stroke straight glyph should thin more cleanly under Gothic (slope=0.030, tau=20.0),
    // while 50-stroke glyph clamps cleanly above density_min_scale without collapsing.
    let mut g16_parts = Vec::new();
    for i in 0..8 {
        let y = 25 + i * 20;
        let x = 25 + i * 20;
        g16_parts.push(format!("1:0:0:25:{y}:175:{y}"));
        g16_parts.push(format!("1:0:0:{x}:20:{x}:180"));
    }
    store.insert("dense16", g16_parts.join("$"));
    let s16 = expand_glyph(&store, "dense16", 4).strokes;
    let m16 = analyze_strokes_with_density(
        &s16,
        &DensityConfig::from_mincho(&MinchoParams {
            density_global_thresh: 8.0,
            density_strength: 0.76,
            ..MinchoParams::default()
        }),
    );
    let g16 = analyze_strokes_with_density(
        &s16,
        &DensityConfig::from_gothic(&GothicParams {
            density_global_thresh: 8.0,
            density_strength: 0.76,
            ..GothicParams::default()
        }),
    );
    assert!(
        g16[0].scale_h < m16[0].scale_h,
        "Gothic should compensate 16-stroke density more decisively: gothic={} mincho={}",
        g16[0].scale_h,
        m16[0].scale_h
    );

    let mut g50_parts = Vec::new();
    for i in 0..25 {
        let y = 20 + i * 6;
        let x = 20 + i * 6;
        g50_parts.push(format!("1:0:0:25:{y}:175:{y}"));
        g50_parts.push(format!("1:0:0:{x}:20:{x}:180"));
    }
    store.insert("dense50", g50_parts.join("$"));
    let s50 = expand_glyph(&store, "dense50", 4).strokes;
    let g50 = analyze_strokes_with_density(&s50, &DensityConfig::from_gothic(&gothic_p));
    assert!(
        g50[0].scale_h >= gothic_p.density_min_scale - 1e-12,
        "50-stroke glyph must clamp cleanly at density_min_scale: scale_h={}",
        g50[0].scale_h
    );
}

#[cfg(feature = "raster")]
#[test]
fn speculative_cache_matches_fresh_build_for_neighbours_and_rollback() {
    use moji_kage_engine::{StrokeRasterCache, StyleParams};
    use moji_kage_format::doc::parse_kage_doc;

    let store = sample_store();
    let original = parse_kage_doc("1:0:0:20:40:170:40$1:0:0:20:90:170:90").unwrap();
    let changed = parse_kage_doc("1:0:0:20:81:170:81$1:0:0:20:90:170:90").unwrap();
    for params in [StyleParams::mincho(), StyleParams::gothic()] {
        let cache = StrokeRasterCache::build(&original, &store, params, 64);
        let trial = cache.updated(&changed, &store);
        let rebuilt = StrokeRasterCache::build(&changed, &store, params, 64);
        assert_eq!(trial.entry_mask(1), rebuilt.entry_mask(1));
        assert_eq!(trial.composite(), rebuilt.composite());
        assert_eq!(
            cache.composite(),
            StrokeRasterCache::build(&original, &store, params, 64).composite()
        );
    }
}

#[test]
fn ribbon_collapses_collinear_runs_and_trims_tight_inner_cusps() {
    use kurbo::{PathEl, Point, Shape, Vec2};
    use moji_kage_engine::inspect_outline;
    use moji_kage_engine::ribbon::{RibbonCap, RibbonSample, build_ribbon};

    // 1. 10-sample straight uniform vertical bar should collapse to LineTo (0 CurveTo) with exact area.
    let straight_samples: Vec<RibbonSample> = (0..10)
        .map(|i| RibbonSample {
            pos: Point::new(100.0, 20.0 + (i as f64) * 16.0),
            tangent: Vec2::new(0.0, 1.0),
            top_w: 6.0,
            bot_w: 6.0,
        })
        .collect();
    let straight_path = build_ribbon(&straight_samples, RibbonCap::Flat, RibbonCap::Flat);
    let curve_count = straight_path
        .elements()
        .iter()
        .filter(|el| matches!(el, PathEl::CurveTo(..)))
        .count();
    assert_eq!(curve_count, 0, "uniform straight ribbon should use LineTo");
    assert!(
        (straight_path.area() - 12.0 * 144.0).abs() < 1e-6,
        "straight ribbon area={}",
        straight_path.area()
    );

    // 2. Tight 90-degree bend with corner radius (2.0) smaller than half-width (9.0):
    // must remain finite, positive winding, and free of backward inner-edge folds.
    let mut bend_samples = Vec::new();
    for i in 0..5 {
        let y = 20.0 + (i as f64) / 4.0 * 78.0;
        bend_samples.push(RibbonSample {
            pos: Point::new(40.0, y),
            tangent: Vec2::new(0.0, 1.0),
            top_w: 9.0,
            bot_w: 9.0,
        });
    }
    for i in 0..=6 {
        let u = i as f64 / 6.0;
        let mt = 1.0 - u;
        let p0 = Point::new(40.0, 98.0);
        let p1 = Point::new(40.0, 100.0);
        let p2 = Point::new(42.0, 100.0);
        let pos = Point::new(
            mt * mt * p0.x + 2.0 * mt * u * p1.x + u * u * p2.x,
            mt * mt * p0.y + 2.0 * mt * u * p1.y + u * u * p2.y,
        );
        let tan = Vec2::new(u, 1.0 - u).normalize();
        bend_samples.push(RibbonSample {
            pos,
            tangent: tan,
            top_w: 9.0,
            bot_w: 9.0,
        });
    }
    for i in 1..=5 {
        let x = 42.0 + (i as f64) / 5.0 * 118.0;
        bend_samples.push(RibbonSample {
            pos: Point::new(x, 100.0),
            tangent: Vec2::new(1.0, 0.0),
            top_w: 9.0,
            bot_w: 9.0,
        });
    }
    let bend_path = build_ribbon(&bend_samples, RibbonCap::Flat, RibbonCap::Flat);
    assert_eq!(inspect_outline(&bend_path).non_finite_coords, 0);
    assert!(bend_path.area() > 0.0);
    // Ensure inner corner edge remains monotonic without folding below y=91 or left of x=49.
    let expected_approx = (80.0 + 120.0 - 18.0) * 18.0;
    assert!(
        (bend_path.area() - expected_approx).abs() < 400.0,
        "tight bend area={} expected~{}",
        bend_path.area(),
        expected_approx
    );
}

#[test]
fn gothic_katakana_horiz_bars_and_cubic_decoupling() {
    use kurbo::Shape;
    use moji_kage_engine::{GothicParams, GothicRenderOptions, render_gothic_kage};

    let store = sample_store();
    let opts = GothicRenderOptions::default();

    // Katakana horizontal bar encoded as 2:32:7 (as in u30a2 / u30ab) must preserve
    // Kana horizontal thickness across its span rather than needle-tapering to sweep_tip_w.
    let bar = render_gothic_kage(&store, "2:32:7:40:52:53:50:144:43", &opts).unwrap();
    let min_expected_area = 100.0 * (opts.params.horiz_half_w * opts.params.kana_curve_ratio) * 1.5;
    assert!(
        bar.area() > min_expected_area,
        "Katakana 2:32:7 bar area={:.1} collapsed below {:.1}",
        bar.area(),
        min_expected_area
    );

    // Nearly-horizontal 2:7:8 arc even when pn.y > p0.y must avoid teardrop tapering.
    let horiz_arc = render_gothic_kage(&store, "2:7:8:92:50:156:52:165:53", &opts).unwrap();
    let min_arc_area = 65.0 * (opts.params.horiz_half_w * opts.params.kana_curve_ratio) * 1.3;
    assert!(
        horiz_arc.area() > min_arc_area,
        "Nearly-horizontal 2:7:8 arc area={:.1} collapsed below {:.1}",
        horiz_arc.area(),
        min_arc_area
    );

    // cubic_width_ratio must scale 6:... cubics without changing 2:... quads.
    let thin_opts = GothicRenderOptions {
        params: GothicParams {
            cubic_width_ratio: 0.72,
            ..opts.params
        },
        ..opts
    };
    let thick_opts = GothicRenderOptions {
        params: GothicParams {
            cubic_width_ratio: 1.22,
            ..opts.params
        },
        ..opts
    };
    let cubic_kage = "6:32:7:104:77:108:120:79:155:30:178";
    let cubic_thin = render_gothic_kage(&store, cubic_kage, &thin_opts).unwrap();
    let cubic_thick = render_gothic_kage(&store, cubic_kage, &thick_opts).unwrap();
    let bar_thick = render_gothic_kage(&store, "2:32:7:40:52:53:50:144:43", &thick_opts).unwrap();
    assert!(
        cubic_thick.area() > cubic_thin.area() * 1.45,
        "expected cubic_width_ratio to scale cubic area: thin={:.1}, thick={:.1}",
        cubic_thin.area(),
        cubic_thick.area()
    );
    assert!(
        (bar_thick.area() - bar.area()).abs() < 1e-6,
        "cubic_width_ratio must not affect QuadCurve 2:32:7"
    );
}

#[cfg(feature = "boolean-ops")]
#[test]
fn remove_overlaps_checked_handles_cross_and_invalid_paths() {
    use kurbo::{BezPath, Shape};
    use moji_kage_engine::{inspect_outline, remove_overlaps_checked};

    let mut store = sample_store();
    store.insert("cross", "1:0:0:20:100:180:100$1:0:0:100:20:100:180");
    let opts = RenderOptions::default();
    let raw = render_glyph(&store, "cross", &opts).unwrap();
    let (cleaned, ok) = remove_overlaps_checked(&raw);
    assert!(ok, "expected valid cross overlap removal to succeed");
    let clean_stats = inspect_outline(&cleaned);
    assert_eq!(clean_stats.non_finite_coords, 0);
    assert!(
        cleaned.area() < raw.area() - 10.0,
        "expected overlap removal to reduce sum area: raw={} cleaned={}",
        raw.area(),
        cleaned.area()
    );
    assert!(cleaned.area() > raw.area() * 0.75);
    assert!((cleaned.bounding_box().width() - raw.bounding_box().width()).abs() < 1.0);
    assert!((cleaned.bounding_box().height() - raw.bounding_box().height()).abs() < 1.0);

    let box_raw = render_glyph(&store, "u53e3-j", &opts).unwrap();
    let (box_clean, box_ok) = remove_overlaps_checked(&box_raw);
    assert!(box_ok, "expected u53e3-j overlap removal to succeed");
    let box_stats = inspect_outline(&box_clean);
    assert_eq!(box_stats.outer_contours, 1);
    assert_eq!(box_stats.hole_contours, 1);

    let mut bad = BezPath::new();
    bad.move_to((f64::NAN, 0.0));
    bad.line_to((10.0, 10.0));
    bad.close_path();
    let (fallback, ok_bad) = remove_overlaps_checked(&bad);
    assert!(!ok_bad, "expected non-finite path to fall back safely");
    assert_eq!(fallback.elements().len(), bad.elements().len());
}

#[cfg(feature = "boolean-ops")]
#[test]
fn remove_overlaps_checked_handles_gothic_u2171_without_hanging() {
    use kurbo::Shape;
    use moji_kage_engine::{
        GothicParams, GothicRenderOptions, inspect_outline, remove_overlaps_checked,
        render_gothic_glyph,
    };
    use moji_kage_format::MemoryGlyphStore;

    let mut store = MemoryGlyphStore::new();
    store.insert(
        "u002e",
        "6:32:0:50:155:44:155:44:164:50:164$6:32:0:50:155:56:155:56:164:50:164$1:32:32:50:154:50:165",
    );
    store.insert(
        "u0131",
        "1:32:32:50:85:50:168$1:2:2:30:87:56:82$1:2:2:30:168:70:168",
    );
    store.insert("u02d9", "99:0:0:0:-107:200:93:u002e");
    store.insert("u0069", "99:0:0:0:0:200:200:u0131$99:0:0:0:0:200:200:u02d9");
    store.insert(
        "u2171",
        "99:0:0:15:0:235:200:u0069@12$99:0:0:75:0:295:200:u0069@12",
    );

    let preset_json: serde_json::Value =
        serde_json::from_str(include_str!("../../../presets/gothic-v3.json"))
            .expect("valid gothic-v3.json");
    let params: GothicParams =
        serde_json::from_value(preset_json["params"].clone()).expect("valid gothic-v3 params");
    let opts = GothicRenderOptions {
        params,
        ..GothicRenderOptions::default()
    };

    let raw = render_gothic_glyph(&store, "u2171", &opts).unwrap();
    let t0 = std::time::Instant::now();
    let (cleaned, ok) = remove_overlaps_checked(&raw);
    let elapsed_ms = t0.elapsed().as_secs_f64() * 1000.0;
    assert!(
        ok,
        "expected Gothic u2171 overlap removal to succeed without hanging"
    );
    assert!(
        elapsed_ms < 200.0,
        "expected Gothic u2171 overlap removal < 200ms, got {elapsed_ms:.2}ms"
    );
    assert!(!cleaned.elements().is_empty());
    let stats = inspect_outline(&cleaned);
    assert_eq!(stats.non_finite_coords, 0);
    assert!(stats.outer_contours >= 2);
    assert!((cleaned.bounding_box().width() - raw.bounding_box().width()).abs() < 1.0);
    assert!((cleaned.bounding_box().height() - raw.bounding_box().height()).abs() < 1.0);

    #[cfg(feature = "raster")]
    {
        let raw_mask = moji_kage_engine::rasterize_path_f32(&raw, 128);
        let clean_mask = moji_kage_engine::rasterize_path_f32(&cleaned, 128);
        let iou = moji_kage_engine::iou_masks(&raw_mask, &clean_mask, 0.5);
        assert!(
            iou >= 0.95,
            "expected high raster IoU for cleaned u2171, got {iou:.4}"
        );
    }
}

#[cfg(feature = "boolean-ops")]
#[test]
fn remove_overlaps_checked_handles_gothic_u0145_and_u0156_fast_without_spike() {
    use std::time::Instant;

    use kurbo::Shape;
    use moji_kage_engine::{
        GothicParams, GothicRenderOptions, inspect_outline, remove_overlaps_checked,
        render_gothic_glyph,
    };
    use moji_kage_format::MemoryGlyphStore;

    let mut store = MemoryGlyphStore::new();
    store.insert(
        "u004e",
        "1:7032:32:20:33:20:168$1:7032:32:20:31:80:170$1:7032:32:24:31:80:160$1:7032:32:28:31:80:152$1:7032:32:80:33:80:168$1:0:2:6:33:22:33$1:0:2:6:168:34:168$1:0:2:66:33:94:33",
    );
    store.insert(
        "u0052",
        "1:32:32:29:33:29:168$1:0:2:9:33:52:33$2:32:7:84:66:83:33:43:32$1:2:2:28:101:50:101$2:32:7:84:64:83:99:46:101$1:32:32:49:101:80:170$1:0:2:9:168:49:168$1:0:2:74:168:97:168",
    );
    let u002e_def = "6:32:0:50:155:44:155:44:164:50:164$6:32:0:50:155:56:155:56:164:50:164$1:32:32:50:154:50:165";
    store.insert("u002e", u002e_def);
    store.insert("u002e@4", u002e_def);
    store.insert(
        "u002c",
        "99:0:0:0:0:200:200:u002e$2:32:7:55:159:61:179:36:192",
    );
    store.insert(
        "u002c@5",
        "99:0:0:0:0:200:200:u002e@4$2:32:7:55:159:61:179:36:192",
    );
    store.insert("u0326", "99:0:0:0:55:200:220:u002c");
    store.insert("u0326@2", "99:0:0:0:55:200:220:u002c@5");
    store.insert(
        "u0145",
        "99:0:0:0:0:200:200:u004e$99:0:0:0:0:200:200:u0326@2",
    );
    store.insert("u0156", "99:0:0:0:0:200:200:u0052$99:0:0:0:0:200:200:u0326");

    let preset_json: serde_json::Value =
        serde_json::from_str(include_str!("../../../presets/gothic-v3.json"))
            .expect("valid gothic-v3.json");
    let params: GothicParams =
        serde_json::from_value(preset_json["params"].clone()).expect("valid gothic-v3 params");
    let opts = GothicRenderOptions {
        params,
        ..GothicRenderOptions::default()
    };

    for glyph in ["u0145", "u0156"] {
        let raw = render_gothic_glyph(&store, glyph, &opts).unwrap();
        let t0 = Instant::now();
        let (cleaned, ok) = remove_overlaps_checked(&raw);
        let elapsed_ms = t0.elapsed().as_secs_f64() * 1000.0;
        assert!(ok, "expected Gothic {glyph} overlap removal to succeed");
        assert!(
            elapsed_ms < 200.0,
            "expected {glyph} overlap removal < 200ms, got {elapsed_ms:.2}ms"
        );
        let stats = inspect_outline(&cleaned);
        assert_eq!(stats.non_finite_coords, 0);
        assert!(stats.outer_contours >= 1);
        assert!((cleaned.bounding_box().width() - raw.bounding_box().width()).abs() < 1.0);
        assert!((cleaned.bounding_box().height() - raw.bounding_box().height()).abs() < 1.0);

        #[cfg(feature = "raster")]
        {
            let raw_mask = moji_kage_engine::rasterize_path_f32(&raw, 128);
            let clean_mask = moji_kage_engine::rasterize_path_f32(&cleaned, 128);
            let iou = moji_kage_engine::iou_masks(&raw_mask, &clean_mask, 0.5);
            assert!(
                iou >= 0.95,
                "expected high raster IoU for cleaned {glyph}, got {iou:.4}"
            );
        }
    }
}

#[test]
fn ribbon_cubic_fitting_reduces_commands_and_handles_inverted_semicircle() {
    use kurbo::{ParamCurve, PathEl, Point, QuadBez, Shape, Vec2};
    use moji_kage_engine::inspect_outline;
    use moji_kage_engine::ribbon::{RibbonCap, RibbonSample, build_ribbon};

    // 1. 20-sample smooth curved stroke should fit into <= 8 CurveTo commands with accurate area.
    let q = QuadBez::new(
        Point::new(130.0, 30.0),
        Point::new(110.0, 110.0),
        Point::new(40.0, 170.0),
    );
    let curve_samples: Vec<RibbonSample> = (0..20)
        .map(|i| {
            let u = i as f64 / 19.0;
            let pos = q.eval(u);
            let d = (q.p1 - q.p0) * (2.0 * (1.0 - u)) + (q.p2 - q.p1) * (2.0 * u);
            let w = 6.0 * (1.0 - 0.5 * u);
            RibbonSample {
                pos,
                tangent: d.normalize(),
                top_w: w,
                bot_w: w,
            }
        })
        .collect();
    let path = build_ribbon(&curve_samples, RibbonCap::Flat, RibbonCap::Flat);
    let curve_count = path
        .elements()
        .iter()
        .filter(|el| matches!(el, PathEl::CurveTo(..)))
        .count();
    assert!(
        curve_count <= 8,
        "expected fitted cubics <= 8, got {curve_count}"
    );
    assert_eq!(inspect_outline(&path).non_finite_coords, 0);
    assert!(
        path.area() > 1100.0 && path.area() < 1700.0,
        "unexpected fitted ribbon area: {}",
        path.area()
    );

    // 2. Tiny semicircle (radius=3.7) with half_w=5.5 > radius must pinch cleanly without bowtie.
    let n = 15usize;
    let semi_samples: Vec<RibbonSample> = (0..n)
        .map(|i| {
            let u = i as f64 / (n - 1) as f64;
            let theta = std::f64::consts::PI * u;
            let pos = Point::new(50.0 - 3.7 * theta.sin(), 160.0 - 3.7 * theta.cos());
            let tan = Vec2::new(-theta.cos(), theta.sin()).normalize();
            RibbonSample {
                pos,
                tangent: tan,
                top_w: 5.5,
                bot_w: 5.5,
            }
        })
        .collect();
    let semi_path = build_ribbon(&semi_samples, RibbonCap::Flat, RibbonCap::Flat);
    assert_eq!(inspect_outline(&semi_path).non_finite_coords, 0);
    assert!(semi_path.area() > 20.0, "semi area={}", semi_path.area());
    let bb = semi_path.bounding_box();
    assert!(bb.max_x() <= 51.0 && bb.min_x() >= 40.0, "bbox={bb:?}");

    #[cfg(feature = "boolean-ops")]
    {
        let (cleaned, ok) = moji_kage_engine::remove_overlaps_checked(&semi_path);
        assert!(ok);
        assert!(cleaned.area() > 20.0);
    }
}

#[test]
fn svg_serializer_is_compact_and_roundtrips_with_kurbo() {
    use kurbo::{BezPath, PathEl, Point};
    use moji_kage_engine::{to_svg_document, to_svg_path};

    let mut path = BezPath::new();
    path.move_to(Point::new(10.0, -0.001));
    path.line_to(Point::new(25.5, 40.25));
    path.quad_to(Point::new(30.10, 50.00), Point::new(40.0, 60.75));
    path.curve_to(
        Point::new(45.125, 65.0),
        Point::new(50.0, 70.20),
        Point::new(60.0, 80.0),
    );
    path.close_path();

    let d = to_svg_path(&path);
    assert_eq!(
        d,
        "M10,0L25.5,40.25Q30.1,50 40,60.75C45.13,65 50,70.2 60,80Z"
    );

    let parsed = BezPath::from_svg(&d).expect("kurbo should parse compact SVG path");
    assert_eq!(parsed.elements().len(), path.elements().len());
    for (orig, rec) in path.elements().iter().zip(parsed.elements().iter()) {
        match (orig, rec) {
            (PathEl::MoveTo(a), PathEl::MoveTo(b)) | (PathEl::LineTo(a), PathEl::LineTo(b)) => {
                assert!((a.x - b.x).abs() <= 0.01 && (a.y - b.y).abs() <= 0.01);
            }
            (PathEl::QuadTo(a1, a2), PathEl::QuadTo(b1, b2)) => {
                assert!((a1.x - b1.x).abs() <= 0.01 && (a1.y - b1.y).abs() <= 0.01);
                assert!((a2.x - b2.x).abs() <= 0.01 && (a2.y - b2.y).abs() <= 0.01);
            }
            (PathEl::CurveTo(a1, a2, a3), PathEl::CurveTo(b1, b2, b3)) => {
                assert!((a1.x - b1.x).abs() <= 0.01 && (a1.y - b1.y).abs() <= 0.01);
                assert!((a2.x - b2.x).abs() <= 0.01 && (a2.y - b2.y).abs() <= 0.01);
                assert!((a3.x - b3.x).abs() <= 0.01 && (a3.y - b3.y).abs() <= 0.01);
            }
            (PathEl::ClosePath, PathEl::ClosePath) => {}
            other => panic!("mismatched element {other:?}"),
        }
    }

    let mut non_finite = BezPath::new();
    non_finite.move_to(Point::new(f64::NAN, f64::INFINITY));
    non_finite.line_to(Point::new(12.34, -0.004));
    non_finite.close_path();
    assert_eq!(to_svg_path(&non_finite), "M0,0L12.34,0Z");

    let doc = to_svg_document(&path, 200.0);
    assert!(doc.starts_with("<svg "));
    assert!(doc.contains(&format!("d=\"{d}\"")));
    assert!(doc.ends_with("</svg>\n"));
}
