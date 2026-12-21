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

#[test]
fn gothic_v4_topology_detects_kana_single_bend_dakuten_and_excludes_kanji() {
    use moji_kage_engine::analyze::{DensityConfig, analyze_strokes_with_topology};
    use moji_kage_engine::{GothicParams, classify_glyph_topology};
    use moji_kage_format::expand_kage;

    let mut store = sample_store();
    let hi = "2:7:8:133:59:150:63:152:79$2:32:7:148:75:111:93:59:104$2:7:8:42:35:58:36:65:51$3:32:0:59:43:59:153:66:157$2:32:8:67:158:85:168:159:162";
    let bi = "2:7:8:133:59:150:63:152:79$2:32:7:148:75:111:93:59:104$2:7:8:42:35:58:36:65:51$3:32:0:59:43:59:153:66:157$2:32:8:67:158:85:168:159:162$2:7:8:139:23:155:33:163:53$2:7:8:159:12:176:21:184:39";
    let pi = "2:7:8:133:59:150:63:152:79$2:32:7:148:75:111:93:59:104$2:7:8:42:35:58:36:65:51$3:32:0:59:43:59:153:66:157$2:32:8:67:158:85:168:159:162$6:4032:0:167:21:159:21:152:28:152:36$6:4032:0:152:36:152:44:159:51:167:51$6:4032:0:167:21:175:21:182:28:182:36$6:4032:0:182:36:182:44:175:51:167:51";
    let se = "2:7:8:23:87:24:104:44:107$2:32:7:35:105:59:101:154:75$2:7:8:103:91:151:76:162:81$2:7:8:142:80:160:70:168:85$2:32:7:164:82:149:102:113:132$2:7:8:56:33:69:33:82:47$3:32:0:77:42:77:155:84:159$2:32:8:85:160:103:170:161:164";
    let ze = "2:7:8:23:87:24:104:44:107$2:32:7:35:105:59:101:154:75$2:7:8:103:91:151:76:162:81$2:7:8:142:80:160:70:168:85$2:32:7:164:82:149:102:113:132$2:7:8:56:33:69:33:82:47$3:32:0:77:42:77:155:84:159$2:32:8:85:160:103:170:161:164$2:7:8:137:27:153:37:161:57$2:7:8:157:16:174:25:182:43";
    let sym = "2:4007:8:30:80:50:90:70:100$2:4032:7:65:95:90:120:130:140$6:4032:0:120:30:140:30:160:50:160:70";
    store.insert("sym", sym);

    let cfg = DensityConfig::from_gothic(&GothicParams::default());

    for (label, kage, expect_dak) in [
        ("hi", hi, false),
        ("bi", bi, true),
        ("pi", pi, true),
        ("se", se, false),
        ("ze", ze, true),
    ] {
        let strokes = expand_kage(&store, kage, 4).strokes;
        let topo = classify_glyph_topology(&strokes);
        assert!(
            topo.is_calligraphic_kana,
            "{label} should classify as calligraphic kana"
        );
        assert_eq!(
            topo.has_kana_dakuten, expect_dak,
            "{label} dakuten mismatch"
        );
        let (analyzed, _, _) = analyze_strokes_with_topology(&strokes, &cfg);
        if label == "bi" {
            assert!(analyzed[5].is_kana_dakuten && analyzed[6].is_kana_dakuten);
            assert!(analyzed[..5].iter().all(|a| !a.is_kana_dakuten));
        } else if label == "pi" {
            assert!(analyzed[5..9].iter().all(|a| a.is_kana_dakuten));
            assert!(analyzed[..5].iter().all(|a| !a.is_kana_dakuten));
        } else if label == "ze" {
            assert!(analyzed[8].is_kana_dakuten && analyzed[9].is_kana_dakuten);
            assert!(analyzed[..8].iter().all(|a| !a.is_kana_dakuten));
        } else {
            assert!(analyzed.iter().all(|a| !a.is_kana_dakuten));
        }
    }

    for gid in ["u53e3-j", "u65e5-j", "u6c34-j", "sym"] {
        let expanded = moji_kage_format::expand_glyph(&store, gid, 4);
        let topo = classify_glyph_topology(&expanded.strokes);
        assert!(
            !topo.is_calligraphic_kana,
            "{gid} must NOT classify as calligraphic kana"
        );
        assert!(!topo.has_kana_dakuten, "{gid} must NOT detect dakuten");
    }
}

#[test]
fn gothic_v4_ornament_guard_preserves_corner_bridges_in_no_and_ro() {
    use moji_kage_engine::GothicParams;
    use moji_kage_engine::analyze::{DensityConfig, analyze_strokes_with_topology};
    use moji_kage_format::{MemoryGlyphStore, expand_kage};

    let store = MemoryGlyphStore::new();
    let cfg = DensityConfig::from_gothic(&GothicParams::default());

    let no_kage = "2:7:8:86:41:100:46:101:60$2:32:8:101:54:81:134:52:150$6:32:8:56:148:37:159:24:132:30:99$6:32:7:29:102:35:69:60:43:103:39$6:7:8:82:42:130:34:167:54:171:99$6:32:7:171:96:175:149:136:167:92:171$6:7:8:82:42:130:34:165:56:169:100$6:32:7:168:91:174:144:135:164:92:171";
    let no_strokes = expand_kage(&store, no_kage, 4).strokes;
    let (no_analyzed, no_topo, _) = analyze_strokes_with_topology(&no_strokes, &cfg);
    assert!(no_topo.is_calligraphic_kana && no_topo.has_kana_cubic);
    assert!(
        !no_analyzed[0].is_kana_ornament,
        "corner-bridge [0] in の must remain a primary stroke"
    );

    let ro_kage = "2:7:8:27:49:37:50:48:64$2:32:8:45:62:47:88:51:159$2:7:8:49:58:51:65:65:70$2:32:7:62:69:80:67:149:60$2:7:8:90:69:144:62:153:65$2:7:8:141:62:148:53:160:72$1:32:32:154:68:140:137$2:32:7:53:146:65:145:134:139$2:7:8:87:146:139:140:151:143";
    let ro_strokes = expand_kage(&store, ro_kage, 4).strokes;
    let (ro_analyzed, ro_topo, _) = analyze_strokes_with_topology(&ro_strokes, &cfg);
    assert!(ro_topo.is_calligraphic_kana && !ro_topo.has_kana_cubic);
    assert!(
        !ro_analyzed[2].is_kana_ornament && !ro_analyzed[5].is_kana_ornament,
        "interior corner-bridges [2] and [5] in ロ must remain intact"
    );
}

#[test]
fn gothic_v4_framing_separates_short_angular_cursive_small_and_dakuten_shift() {
    use moji_kage_engine::{
        GothicParams, GothicRenderOptions, render_gothic_kage, render_gothic_strokes_per_stroke,
    };
    use moji_kage_format::{MemoryGlyphStore, expand_kage};

    let store = MemoryGlyphStore::new();
    let e_kage = "2:7:8:45:54:45:66:61:73$2:32:7:55:71:70:70:135:63$2:7:8:83:71:138:64:148:66$2:7:8:128:66:139:56:152:69$2:7:8:85:72:97:73:102:86$1:32:32:100:82:100:138$2:7:8:24:126:23:140:42:147$2:32:7:35:144:62:144:161:137$2:7:8:96:144:159:138:172:142$2:7:8:142:138:164:132:176:145";
    let tsu_kage = "2:7:8:19:66:22:91:41:93$6:32:7:37:92:58:81:83:60:115:60$6:7:8:88:62:138:49:178:69:167:113$6:32:7:168:110:159:144:113:162:64:160$6:7:8:88:62:138:49:174:70:166:112$6:32:7:166:109:156:145:113:158:64:160";
    let small_yu = "2:7:8:59.25:80.86:59.25:92.13:72.94:97.77$2:32:7:67.3:96.16:80.98:94.55:114.8:89.72$2:7:8:89.84:96.16:117.21:90.52:126.06:92.13$2:7:8:117.21:88.1:125.26:84.08:130.89:96.16$1:32:32:127.67:93.74:116.41:150.09$2:7:8:38.32:140.43:37.52:151.7:52.81:157.33$2:32:7:47.17:154.92:68.91:154.92:148.6:149.28$2:7:8:96.28:154.92:147.0:150.09:157.46:153.31$2:7:8:133.31:150.09:151.02:145.26:160.68:155.72";
    let bi_kage = "2:7:8:133:59:150:63:152:79$2:32:7:148:75:111:93:59:104$2:7:8:42:35:58:36:65:51$3:32:0:59:43:59:153:66:157$2:32:8:67:158:85:168:159:162$2:7:8:139:23:155:33:163:53$2:7:8:159:12:176:21:184:39";

    let neutral = GothicRenderOptions {
        params: GothicParams {
            scale_x: 1.0,
            scale_y: 1.0,
            offset_x: 0.0,
            offset_y: 0.0,
            kana_scale_x: 1.0,
            kana_scale_y: 1.0,
            kana_offset_x: 0.0,
            kana_offset_y: 0.0,
            kana_short_y_boost: 0.0,
            kana_voiced_offset_x: 0.0,
            kana_voiced_offset_y: 0.0,
            kana_dakuten_offset_x: 0.0,
            kana_dakuten_offset_y: 0.0,
            kana_ornament_scale: 1.0,
            cursive_kana_scale: 1.0,
            cursive_kana_offset_x: 0.0,
            cursive_kana_offset_y: 0.0,
            cursive_kana_width_ratio: 1.0,
            small_kana_scale: 1.0,
            small_kana_offset_y: 0.0,
            ..GothicParams::default()
        },
        ..GothicRenderOptions::default()
    };

    // 1. short_y_boost expands centered angular kana (エ) without affecting cursive (つ) or small (ュ).
    let mut boosted = neutral.clone();
    boosted.params.kana_short_y_boost = 0.40;
    let e0 = render_gothic_kage(&store, e_kage, &neutral)
        .unwrap()
        .bounding_box();
    let e1 = render_gothic_kage(&store, e_kage, &boosted)
        .unwrap()
        .bounding_box();
    assert!((e1.y1 - e1.y0) > (e0.y1 - e0.y0) + 12.0);

    let tsu0 = render_gothic_kage(&store, tsu_kage, &neutral)
        .unwrap()
        .bounding_box();
    let tsu1 = render_gothic_kage(&store, tsu_kage, &boosted)
        .unwrap()
        .bounding_box();
    assert!(((tsu1.y1 - tsu1.y0) - (tsu0.y1 - tsu0.y0)).abs() < 1e-6);

    let syu0 = render_gothic_kage(&store, small_yu, &neutral)
        .unwrap()
        .bounding_box();
    let syu1 = render_gothic_kage(&store, small_yu, &boosted)
        .unwrap()
        .bounding_box();
    assert!(((syu1.y1 - syu1.y0) - (syu0.y1 - syu0.y0)).abs() < 1e-6);

    // 2. small_kana_offset_y shifts small kana independently without moving normal kana.
    let mut small_shifted = neutral.clone();
    small_shifted.params.small_kana_offset_y = -5.0;
    let syu_shift = render_gothic_kage(&store, small_yu, &small_shifted)
        .unwrap()
        .bounding_box();
    assert!((syu_shift.y0 - syu0.y0 + 5.0).abs() < 1e-4);
    let e_unshifted = render_gothic_kage(&store, e_kage, &small_shifted)
        .unwrap()
        .bounding_box();
    assert!((e_unshifted.y0 - e0.y0).abs() < 1e-6);

    // 3. kana_dakuten_offset_y translates only dakuten strokes downward relative to base strokes.
    let mut dak_shifted = neutral.clone();
    dak_shifted.params.kana_dakuten_offset_y = 8.0;
    let bi_strokes = expand_kage(&store, bi_kage, 4).strokes;
    let per0 = render_gothic_strokes_per_stroke(&bi_strokes, &neutral).unwrap();
    let per1 = render_gothic_strokes_per_stroke(&bi_strokes, &dak_shifted).unwrap();
    for idx in 0..5 {
        let b0 = per0[idx].bounding_box();
        let b1 = per1[idx].bounding_box();
        assert!((b1.y0 - b0.y0).abs() < 1e-6, "base stroke {idx} moved");
    }
    for idx in 5..7 {
        let b0 = per0[idx].bounding_box();
        let b1 = per1[idx].bounding_box();
        assert!(
            (b1.y0 - b0.y0 - 8.0).abs() < 1e-4,
            "dakuten stroke {idx} did not shift by +8.0"
        );
    }
}

#[test]
fn gothic_v3_preset_deserializes_with_neutral_v4_defaults_and_v4_preset_loads_cleanly() {
    use moji_kage_engine::GothicParams;

    let v3_json: serde_json::Value =
        serde_json::from_str(include_str!("../../../presets/gothic-v3.json"))
            .expect("parse gothic-v3.json");
    let v3: GothicParams =
        serde_json::from_value(v3_json["params"].clone()).expect("deserialize gothic-v3 params");
    assert_eq!(v3.kana_scale_x, 1.0);
    assert_eq!(v3.kana_scale_y, 1.0);
    assert_eq!(v3.kana_offset_x, 0.0);
    assert_eq!(v3.kana_offset_y, 0.0);
    assert_eq!(v3.kana_short_y_boost, 0.0);
    assert_eq!(v3.kana_voiced_offset_x, 0.0);
    assert_eq!(v3.kana_voiced_offset_y, 0.0);
    assert_eq!(v3.kana_dakuten_offset_x, 0.0);
    assert_eq!(v3.kana_dakuten_offset_y, 0.0);
    assert_eq!(v3.kana_ornament_scale, 1.0);
    assert_eq!(v3.cursive_kana_scale, 1.0);
    assert_eq!(v3.cursive_kana_offset_x, 0.0);
    assert_eq!(v3.cursive_kana_offset_y, 0.0);
    assert_eq!(v3.cursive_kana_width_ratio, 1.0);
    assert_eq!(v3.small_kana_scale, 1.0);
    assert_eq!(v3.small_kana_offset_y, 0.0);

    let v4_json: serde_json::Value =
        serde_json::from_str(include_str!("../../../presets/gothic-v4.json"))
            .expect("parse gothic-v4.json");
    let v4: GothicParams =
        serde_json::from_value(v4_json["params"].clone()).expect("deserialize gothic-v4 params");
    let def = GothicParams::default();
    assert_eq!(v4.scale_x, v3.scale_x);
    assert_eq!(v4.horiz_half_w, v3.horiz_half_w);
    assert_eq!(v4.vert_half_w, v3.vert_half_w);
    assert_eq!(v4.density_strength, v3.density_strength);
    assert_eq!(v4.kana_scale_x, def.kana_scale_x);
    assert_eq!(v4.kana_dakuten_offset_y, def.kana_dakuten_offset_y);
    assert_eq!(v4.small_kana_offset_y, def.small_kana_offset_y);
    assert!(v4.kana_ornament_scale >= 0.20);
    assert!(v4.kana_dakuten_offset_y > 0.0);
}

#[test]
fn mincho_v6_horiz_density_and_enclosed_ratio_protect_box_bars_without_bloating_curves_or_uroko() {
    use kurbo::Shape;
    use moji_kage_engine::{MinchoParams, RenderOptions, render_strokes_per_stroke};
    use moji_kage_format::{MemoryGlyphStore, expand_kage};

    let store = MemoryGlyphStore::new();
    let mut parts = vec![
        "1:2:2:40:100:160:100".to_string(),
        "1:0:0:40:130:160:130".to_string(),
        "2:0:7:40:155:100:155:155:175".to_string(),
    ];
    for i in 0..12 {
        let x = 25 + i * 13;
        parts.push(format!("1:0:2:{x}:18:{x}:62"));
    }
    let dense_strokes = expand_kage(&store, &parts.join("$"), 4).strokes;

    let base_params = MinchoParams {
        scale_x: 1.0,
        scale_y: 1.0,
        offset_x: 0.0,
        offset_y: 0.0,
        density_strength: 0.65,
        density_min_scale: 0.50,
        density_global_thresh: 4.0,
        density_global_tau: 40.0,
        horiz_density_ratio: 1.0,
        horiz_enclosed_ratio: 1.0,
        ..MinchoParams::default()
    };
    let protected_params = MinchoParams {
        horiz_density_ratio: 0.25,
        ..base_params
    };
    let enclosed_params = MinchoParams {
        horiz_enclosed_ratio: 1.25,
        ..protected_params
    };

    let per_base = render_strokes_per_stroke(
        &dense_strokes,
        &RenderOptions {
            params: base_params,
            ..Default::default()
        },
    )
    .unwrap();
    let per_prot = render_strokes_per_stroke(
        &dense_strokes,
        &RenderOptions {
            params: protected_params,
            ..Default::default()
        },
    )
    .unwrap();
    let per_enc = render_strokes_per_stroke(
        &dense_strokes,
        &RenderOptions {
            params: enclosed_params,
            ..Default::default()
        },
    )
    .unwrap();

    // horiz_density_ratio < 1.0 resists thinning on straight horizontal bars without bloating curves
    assert!(per_prot[0].area().abs() > per_base[0].area().abs() + 20.0);
    assert!(per_prot[1].area().abs() > per_base[1].area().abs() + 20.0);
    assert!(
        (per_prot[2].area().abs() - per_base[2].area().abs()).abs() < 1e-6,
        "curved stroke must ignore horiz_density_ratio"
    );

    // horiz_enclosed_ratio affects enclosed bars (1:2:2) without changing open bars (1:0:0) or curves
    assert!(per_enc[0].area().abs() > per_prot[0].area().abs() + 30.0);
    assert!(
        (per_enc[1].area().abs() - per_prot[1].area().abs()).abs() < 1e-6,
        "open horizontal bar must ignore horiz_enclosed_ratio"
    );
    assert!(
        (per_enc[2].area().abs() - per_prot[2].area().abs()).abs() < 1e-6,
        "curved stroke must ignore horiz_enclosed_ratio"
    );

    // Uroko peak height still shrinks under dense glyphs even when horiz_density_ratio == 0.0
    let sparse_bar = expand_kage(&store, "1:0:0:40:130:160:130", 4).strokes;
    let zero_hdr_opts = RenderOptions {
        params: MinchoParams {
            horiz_density_ratio: 0.0,
            horiz_enclosed_ratio: 1.0,
            ..base_params
        },
        ..Default::default()
    };
    let per_sparse = render_strokes_per_stroke(&sparse_bar, &zero_hdr_opts).unwrap();
    let per_dense_zero_hdr = render_strokes_per_stroke(&dense_strokes, &zero_hdr_opts).unwrap();
    let sparse_bb = per_sparse[0].bounding_box();
    let dense_bb = per_dense_zero_hdr[1].bounding_box();
    assert!(
        dense_bb.y0 > sparse_bb.y0 + 0.5,
        "uroko serif should still thin under density even when horiz_density_ratio=0 (sparse y0={}, dense y0={})",
        sparse_bb.y0,
        dense_bb.y0
    );
}

#[test]
fn mincho_v6_flat_sweep_head_boost_and_cubic_box_ratios_apply_selectively() {
    use kurbo::Shape;
    use moji_kage_engine::{MinchoParams, RenderOptions, render_kage};
    use moji_kage_format::MemoryGlyphStore;

    let store = MemoryGlyphStore::new();
    let base = MinchoParams {
        scale_x: 1.0,
        scale_y: 1.0,
        offset_x: 0.0,
        offset_y: 0.0,
        density_strength: 0.0,
        flat_sweep_head_boost: 0.0,
        cubic_width_ratio: 1.0,
        box_bottom_right_ratio: 1.0,
        ..MinchoParams::default()
    };
    let opts_base = RenderOptions {
        params: base,
        ..Default::default()
    };
    let opts_boost = RenderOptions {
        params: MinchoParams {
            flat_sweep_head_boost: 0.60,
            ..base
        },
        ..Default::default()
    };

    // 1. flat_sweep_head_boost thickens flat 2:0:7 sweeps without changing steep 2:0:7 sweeps or cubics
    let flat_kage = "2:0:7:160:40:100:45:40:80";
    let steep_kage = "2:0:7:100:25:95:95:40:165";
    let cubic_kage = "6:0:7:160:40:120:42:80:55:40:80";
    let flat_0 = render_kage(&store, flat_kage, &opts_base)
        .unwrap()
        .area()
        .abs();
    let flat_1 = render_kage(&store, flat_kage, &opts_boost)
        .unwrap()
        .area()
        .abs();
    assert!(
        flat_1 > flat_0 + 20.0,
        "flat sweep boost did not thicken: {flat_0} -> {flat_1}"
    );

    let steep_0 = render_kage(&store, steep_kage, &opts_base)
        .unwrap()
        .area()
        .abs();
    let steep_1 = render_kage(&store, steep_kage, &opts_boost)
        .unwrap()
        .area()
        .abs();
    assert!(
        (steep_1 - steep_0).abs() < 1e-6,
        "steep sweep changed: {steep_0} -> {steep_1}"
    );

    let cub_s0 = render_kage(&store, cubic_kage, &opts_base)
        .unwrap()
        .area()
        .abs();
    let cub_s1 = render_kage(&store, cubic_kage, &opts_boost)
        .unwrap()
        .area()
        .abs();
    assert!(
        (cub_s1 - cub_s0).abs() < 1e-6,
        "cubic stroke changed: {cub_s0} -> {cub_s1}"
    );

    // 2. cubic_width_ratio scales CubicCurve without affecting QuadCurve
    let opts_cubic = RenderOptions {
        params: MinchoParams {
            cubic_width_ratio: 0.80,
            ..base
        },
        ..Default::default()
    };
    let cubic_arc = "6:0:7:150:40:140:110:90:150:35:175";
    let quad_arc = "2:0:7:150:40:120:120:35:175";
    let ca_1 = render_kage(&store, cubic_arc, &opts_base)
        .unwrap()
        .area()
        .abs();
    let ca_08 = render_kage(&store, cubic_arc, &opts_cubic)
        .unwrap()
        .area()
        .abs();
    assert!(
        ca_08 < ca_1 * 0.90,
        "cubic_width_ratio did not scale cubic: {ca_1} -> {ca_08}"
    );

    let qa_1 = render_kage(&store, quad_arc, &opts_base)
        .unwrap()
        .area()
        .abs();
    let qa_08 = render_kage(&store, quad_arc, &opts_cubic)
        .unwrap()
        .area()
        .abs();
    assert!(
        (qa_08 - qa_1).abs() < 1e-6,
        "cubic_width_ratio affected quad: {qa_1} -> {qa_08}"
    );

    // 3. box_bottom_right_ratio scales CornerBottomRight (t=23) without affecting CornerBottomLeft (t=13)
    let opts_box = RenderOptions {
        params: MinchoParams {
            box_bottom_right_ratio: 0.50,
            ..base
        },
        ..Default::default()
    };
    let br_stem = "1:22:23:160:30:160:150";
    let bl_stem = "1:12:13:40:30:40:150";
    let br_1 = render_kage(&store, br_stem, &opts_base)
        .unwrap()
        .bounding_box();
    let br_05 = render_kage(&store, br_stem, &opts_box)
        .unwrap()
        .bounding_box();
    assert!(
        br_05.y1 < br_1.y1 - 2.0,
        "CornerBottomRight overhang did not shrink: {} -> {}",
        br_1.y1,
        br_05.y1
    );

    let bl_1 = render_kage(&store, bl_stem, &opts_base)
        .unwrap()
        .bounding_box();
    let bl_05 = render_kage(&store, bl_stem, &opts_box)
        .unwrap()
        .bounding_box();
    assert!(
        (bl_05.y1 - bl_1.y1).abs() < 1e-6,
        "box_bottom_right_ratio affected CornerBottomLeft"
    );
}

#[test]
fn mincho_v5_preset_deserializes_with_neutral_v6_defaults_and_v6_preset_loads_cleanly() {
    use moji_kage_engine::MinchoParams;

    let v5_json: serde_json::Value =
        serde_json::from_str(include_str!("../../../presets/mincho-v5.json"))
            .expect("parse mincho-v5.json");
    let v5: MinchoParams =
        serde_json::from_value(v5_json["params"].clone()).expect("deserialize mincho-v5 params");
    assert_eq!(v5.horiz_density_ratio, 1.0);
    assert_eq!(v5.horiz_enclosed_ratio, 1.0);
    assert_eq!(v5.cubic_width_ratio, 0.92);
    assert_eq!(v5.box_bottom_right_ratio, 0.75);
    assert_eq!(v5.flat_sweep_head_boost, 0.0);

    let v6_json: serde_json::Value =
        serde_json::from_str(include_str!("../../../presets/mincho-v6.json"))
            .expect("parse mincho-v6.json");
    let v6: MinchoParams =
        serde_json::from_value(v6_json["params"].clone()).expect("deserialize mincho-v6 params");
    let v6_map = serde_json::to_value(v6)
        .expect("serialize v6")
        .as_object()
        .unwrap()
        .clone();
    let def_map = serde_json::to_value(MinchoParams::default())
        .expect("serialize default")
        .as_object()
        .unwrap()
        .clone();
    assert_eq!(v6_map.len(), def_map.len());
    for (k, dv) in &def_map {
        let vv = v6_map
            .get(k)
            .unwrap_or_else(|| panic!("missing field {k} in v6"));
        let diff = (vv.as_f64().unwrap() - dv.as_f64().unwrap()).abs();
        assert!(
            diff < 1e-12,
            "field {k} mismatch: preset={vv}, default={dv}"
        );
    }
    assert!(v6.horiz_half_w > v5.horiz_half_w);
    assert!(v6.cubic_width_ratio < 0.92);
    assert!(v6.flat_sweep_head_boost > 0.0);
    assert!(v6.box_bottom_right_ratio > 0.75);
}

#[test]
fn gothic_curved_dotstop_extends_long_and_chained_but_not_short_dots() {
    use moji_kage_engine::{GothicParams, GothicRenderOptions, render_gothic_kage};

    let store = MemoryGlyphStore::new();
    let base = GothicParams::default();
    let opts_def = GothicRenderOptions {
        params: base,
        ..Default::default()
    };
    let opts_zero = GothicRenderOptions {
        params: GothicParams {
            open_end_ext: 0.0,
            ..base
        },
        ..Default::default()
    };

    // Long curved DotStop (len > 62) extends tail when open_end_ext > 0
    let long_dotstop = "2:7:8:60:40:60:100:60:160";
    let lb_def = render_gothic_kage(&store, long_dotstop, &opts_def)
        .unwrap()
        .bounding_box();
    let lb_zero = render_gothic_kage(&store, long_dotstop, &opts_zero)
        .unwrap()
        .bounding_box();
    assert!(
        lb_def.y1 > lb_zero.y1 + 0.5,
        "expected long curved DotStop to extend tail under open_end_ext: def={} zero={}",
        lb_def.y1,
        lb_zero.y1
    );

    // Free-standing short DotStop (len <= 62, unchained) stays unchanged
    let short_dotstop = "2:7:8:60:40:70:50:80:60";
    let sb_def = render_gothic_kage(&store, short_dotstop, &opts_def)
        .unwrap()
        .bounding_box();
    let sb_zero = render_gothic_kage(&store, short_dotstop, &opts_zero)
        .unwrap()
        .bounding_box();
    assert!(
        (sb_def.x0 - sb_zero.x0).abs() < 1e-6
            && (sb_def.y0 - sb_zero.y0).abs() < 1e-6
            && (sb_def.x1 - sb_zero.x1).abs() < 1e-6
            && (sb_def.y1 - sb_zero.y1).abs() < 1e-6,
        "expected short unchained DotStop not to extend under open_end_ext: def={sb_def:?} zero={sb_zero:?}"
    );
}

#[test]
fn gothic_curved_open_endpoints_match_straight_open_end_ext_parity() {
    use moji_kage_engine::{GothicParams, GothicRenderOptions, render_gothic_kage};

    let store = MemoryGlyphStore::new();
    let base = GothicParams::default();
    let opts_def = GothicRenderOptions {
        params: base,
        ..Default::default()
    };
    let opts_zero = GothicRenderOptions {
        params: GothicParams {
            open_end_ext: 0.0,
            ..base
        },
        ..Default::default()
    };

    let curve_kage = "2:0:0:60:40:60:100:60:160";
    let straight_kage = "1:0:0:60:40:60:160";

    let cb_def = render_gothic_kage(&store, curve_kage, &opts_def)
        .unwrap()
        .bounding_box();
    let cb_zero = render_gothic_kage(&store, curve_kage, &opts_zero)
        .unwrap()
        .bounding_box();
    let sb_def = render_gothic_kage(&store, straight_kage, &opts_def)
        .unwrap()
        .bounding_box();

    assert!(
        cb_def.y0 < cb_zero.y0 - 0.5 && cb_def.y1 > cb_zero.y1 + 0.5,
        "expected open_end_ext to extend both head and tail of curved Gothic stroke: def=({},{}) zero=({},{})",
        cb_def.y0,
        cb_def.y1,
        cb_zero.y0,
        cb_zero.y1
    );
    assert!(
        (cb_def.y0 - sb_def.y0).abs() < 1.5 && (cb_def.y1 - sb_def.y1).abs() < 1.5,
        "expected Gothic curved Open extension to match straight Open extent: curve=({},{}) straight=({},{})",
        cb_def.y0,
        cb_def.y1,
        sb_def.y0,
        sb_def.y1
    );
}

#[test]
fn default_params_lie_within_tunable_specs_bounds() {
    use moji_kage_engine::{GothicParams, MinchoParams};

    let m_def = MinchoParams::default();
    for spec in MinchoParams::tunable_specs() {
        let v = (spec.get)(&m_def);
        assert!(
            v >= spec.min && v <= spec.max,
            "MinchoParams::default().{} = {v} out of bounds [{}..={}]",
            spec.name,
            spec.min,
            spec.max
        );
    }

    let g_def = GothicParams::default();
    for spec in GothicParams::tunable_specs() {
        let v = (spec.get)(&g_def);
        assert!(
            v >= spec.min && v <= spec.max,
            "GothicParams::default().{} = {v} out of bounds [{}..={}]",
            spec.name,
            spec.min,
            spec.max
        );
    }
    for spec in GothicParams::tunable_kana_balance_specs() {
        let v = (spec.get)(&g_def);
        assert!(
            v >= spec.min && v <= spec.max,
            "GothicParams::default().{} = {v} out of kana-balance bounds [{}..={}]",
            spec.name,
            spec.min,
            spec.max
        );
    }
}

#[test]
fn stage22_clearance_guards_and_vf_master_compatibility() {
    use moji_kage_engine::{
        MinchoParams, RenderOptions, analyze_strokes, render_glyph,
        variable::MinchoMasterRenderer,
    };
    use moji_kage_format::expand_glyph;

    let mut store = MemoryGlyphStore::new();
    // 紅 (u7d05-j): crowded teardrop dots in 糸へん
    store.insert(
        "u7cf8-01",
        "2:0:7:66:16:52:37:35:56$2:7:8:14:45:38:56:48:76$2:0:7:95:39:67:76:34:110$2:0:7:16:113:58:109:95:101$2:7:8:74:78:93:91:101:114$1:32:0:62:109:62:186$2:0:7:38:127:34:155:14:180$2:7:8:75:122:93:136:100:161",
    );
    store.insert(
        "u5de5-02",
        "1:0:2:98:48:183:48$1:32:32:139:48:139:174$1:0:0:88:174:191:174",
    );
    store.insert(
        "u7d05",
        "99:0:0:2:0:165:200:u7cf8-01$99:0:0:0:0:200:200:u5de5-02",
    );
    // 施 (u65bd-jn): HookLeft colliding with neighboring strokes
    store.insert(
        "u65b9-01",
        "1:0:32:49:17:49:51$1:0:0:15:51:89:51$1:0:2:45:86:71:86$2:22:4:71:86:72:152:62:180$7:32:7:42:51:42:80:42:150:15:187",
    );
    store.insert(
        "u4e5f-j",
        "1:0:2:13:92:157:49$1:22:4:157:49:157:127$1:0:0:101:14:101:144$3:0:5:49:31:49:171:179:171",
    );
    store.insert(
        "u65bd",
        "99:0:0:0:0:187:200:u65b9-01$99:0:0:64:0:196:200:u4e5f-j",
    );
    // Tight overhead bar above an open horizontal bar (gap_above = 7.0 < 10.5)
    store.insert(
        "tight-uroko",
        "1:0:0:30:50:160:50$1:0:0:40:57:160:57",
    );
    // Open-left horizontal bar sitting 8 units right of a vertical column (like 興 right ヨ)
    store.insert(
        "tight-left-col",
        "1:22:32:130:39:130:149$1:0:2:138:75:165:75",
    );
    // Unobstructed open bar & unobstructed hooks (一, 丁, 永)
    store.insert("open-ichi", "1:0:0:20:100:180:100");
    store.insert("hook-cho", "1:0:2:20:40:180:40$1:32:4:100:40:100:180");
    store.insert(
        "hook-ei",
        "2:7:8:85:18:102:27:108:36$1:0:2:58:56:104:56$1:22:4:104:56:104:176$1:0:2:24:88:72:88$2:22:7:72:88:56:128:22:166$2:0:7:158:62:138:82:112:96$2:7:7:106:82:136:132:182:168",
    );
    // 阝 (2:7:4 / 6:7:4) curved HookLeft loop should preserve normal hook geometry
    store.insert("ear-loop", "1:0:2:30:20:30:180$2:7:4:65:80:70:120:42:118");
    store.insert(
        "ear-loop-cubic",
        "1:0:2:30:20:30:180$6:7:4:65:80:75:100:72:125:42:118",
    );
    // Long teardrop dot (chord_len > 55) near adjacent bar should keep dot_start_trim == 0.0
    store.insert(
        "long-dot-sweep",
        "1:0:0:95:100:95:170$2:7:8:102:120:155:145:180:185",
    );

    let params = MinchoParams::default();
    let renderer = MinchoMasterRenderer::new(params);
    let opts = RenderOptions::default();

    // 1. Crowded teardrop dot scales down dot_clearance_scale and trims tight short starts
    let exp_beni = expand_glyph(&store, "u7d05", 12);
    let an_beni = analyze_strokes(&exp_beni.strokes, &params);
    assert!(
        an_beni.iter().any(|s| s.dot_clearance_scale < 0.99),
        "expected crowded teardrop dot in 紅 to attenuate dot_clearance_scale"
    );
    assert!(
        an_beni.iter().any(|s| s.dot_start_trim > 0.01),
        "expected tight teardrop dot in 紅 to set dot_start_trim > 0.01"
    );
    let exp_long_dot = expand_glyph(&store, "long-dot-sweep", 12);
    let an_long_dot = analyze_strokes(&exp_long_dot.strokes, &params);
    assert!(
        an_long_dot
            .iter()
            .all(|s| s.dot_start_trim.abs() < 1e-12),
        "expected long teardrop dot (chord_len > 55) to keep dot_start_trim == 0.0"
    );

    // 2. Crowded HookLeft in 施 scales down hook_clearance_scale (< 1.0)
    let exp_shi = expand_glyph(&store, "u65bd", 12);
    let an_shi = analyze_strokes(&exp_shi.strokes, &params);
    assert!(
        an_shi.iter().any(|s| s.hook_clearance_scale < 0.99),
        "expected HookLeft in 施 to attenuate hook_clearance_scale"
    );

    // 3. Tight overhead bar attenuates uroko_scale vs unobstructed bar
    let exp_tight = expand_glyph(&store, "tight-uroko", 12);
    let an_tight = analyze_strokes(&exp_tight.strokes, &params);
    let exp_open = expand_glyph(&store, "open-ichi", 12);
    let an_open = analyze_strokes(&exp_open.strokes, &params);
    assert!(
        an_tight[1].uroko_scale < an_open[0].uroko_scale * 0.8,
        "expected tight overhead uroko attenuation: tight={} vs open={}",
        an_tight[1].uroko_scale,
        an_open[0].uroko_scale
    );

    // 4. Open-left horizontal bar near vertical column attenuates horiz_left_ext_scale
    let exp_left = expand_glyph(&store, "tight-left-col", 12);
    let an_left = analyze_strokes(&exp_left.strokes, &params);
    assert!(
        an_left[1].horiz_left_ext_scale < 0.8,
        "expected horiz_left_ext_scale < 0.8 near vertical column, got {}",
        an_left[1].horiz_left_ext_scale
    );
    assert!((an_open[0].horiz_left_ext_scale - 1.0).abs() < 1e-12);

    // 5. Unobstructed hooks (丁, 永) and 2:7:4/6:7:4 curved ear-loop hooks remain untouched (1.0)
    for name in ["hook-cho", "hook-ei", "ear-loop", "ear-loop-cubic"] {
        let exp = expand_glyph(&store, name, 12);
        let an = analyze_strokes(&exp.strokes, &params);
        assert!(
            an.iter().all(|s| (s.hook_clearance_scale - 1.0).abs() < 1e-12),
            "expected hook clearance in {name} to remain 1.0"
        );
    }

    // 6. All test glyphs render cleanly and produce 0 fallback parts in MinchoMasterRenderer
    for name in [
        "u7d05",
        "u65bd",
        "tight-uroko",
        "tight-left-col",
        "open-ichi",
        "hook-cho",
        "hook-ei",
        "ear-loop",
        "ear-loop-cubic",
        "long-dot-sweep",
    ] {
        let exp = expand_glyph(&store, name, 12);
        assert!(!render_glyph(&store, name, &opts).unwrap().is_empty());
        let mm = renderer.render_masters(&exp.strokes);
        assert_eq!(
            mm.fallback_parts, 0,
            "expected 0 VF fallback parts for {name}, got {}",
            mm.fallback_parts
        );
    }
}

#[test]
fn mincho_v7_bunsen_preset_loads_and_preserves_v6_neutrality() {
    use moji_kage_engine::variable::MinchoMasterRenderer;
    use moji_kage_engine::{MinchoParams, StyleParams, render_styled_strokes};
    use moji_kage_format::expand_glyph;

    let v6_json: serde_json::Value =
        serde_json::from_str(include_str!("../../../presets/mincho-v6.json"))
            .expect("parse mincho-v6.json");
    let v6: MinchoParams =
        serde_json::from_value(v6_json["params"].clone()).expect("deserialize mincho-v6 params");
    assert!((v6.kana_scale_x - 1.0).abs() < 1e-12);
    assert!((v6.kana_scale_y - 1.0).abs() < 1e-12);
    assert!((v6.kana_width_ratio - 1.0).abs() < 1e-12);
    assert!((v6.small_kana_scale - 1.0).abs() < 1e-12);

    let v7_json: serde_json::Value =
        serde_json::from_str(include_str!("../../../presets/mincho-v7-bunsen.json"))
            .expect("parse mincho-v7-bunsen.json");
    let v7: MinchoParams = serde_json::from_value(v7_json["params"].clone())
        .expect("deserialize mincho-v7-bunsen params");
    assert!((v7.kana_scale_x - 0.96).abs() < 1e-12);
    assert!((v7.kana_scale_y - 0.96).abs() < 1e-12);
    assert!((v7.kana_width_ratio - 1.14).abs() < 1e-12);
    assert!((v7.small_kana_scale - 0.97).abs() < 1e-12);

    let mut store = sample_store();
    // Calligraphic Hiragana 'あ', small Hiragana 'ぁ', and halfwidth curved Latin 'g'.
    store.insert(
        "u3042",
        "2:7:8:39:38:44:59:74:58$2:32:8:69:58:110:54:138:40$2:7:8:73:20:86:20:89:33$2:32:8:88:26:62:125:90:154$2:7:8:108:72:121:73:121:90$2:32:8:121:88:86:164:44:163$2:7:8:28:142:35:158:47:163$2:7:8:43:155:33:150:32:136$2:7:8:110:85:39:102:32:140$2:7:8:83:91:157:75:169:123$2:32:8:168:121:170:138:153:156$2:32:7:159:149:139:176:90:179$2:7:8:110:85:164:86:166:129$2:7:8:142:160:165:147:165:121",
    );
    store.insert("u3041", "99:0:0:19:39:179:199:u3042");
    store.insert(
        "u0067",
        "6:7:8:74:82:50:74:24:84:24:112$6:32:8:24:112:24:134:54:134:70:112$6:32:8:70:112:76:154:38:198:16:178",
    );

    let opts_v6 = RenderOptions {
        params: v6,
        ..Default::default()
    };
    let opts_v7 = RenderOptions {
        params: v7,
        ..Default::default()
    };

    // Kanji and halfwidth curved Latin remain bit-identical between v6 and v7.
    for gname in ["u6728-j", "u0067"] {
        let b6 = render_glyph(&store, gname, &opts_v6).unwrap().bounding_box();
        let b7 = render_glyph(&store, gname, &opts_v7).unwrap().bounding_box();
        assert!((b6.x0 - b7.x0).abs() < 1e-6, "{gname} x0 changed: {b6:?} vs {b7:?}");
        assert!((b6.y0 - b7.y0).abs() < 1e-6, "{gname} y0 changed: {b6:?} vs {b7:?}");
        assert!((b6.x1 - b7.x1).abs() < 1e-6, "{gname} x1 changed: {b6:?} vs {b7:?}");
        assert!((b6.y1 - b7.y1).abs() < 1e-6, "{gname} y1 changed: {b6:?} vs {b7:?}");
    }

    // Calligraphic Kana shrinks cleanly in v7 and Small Kana scales down additionally.
    let kana_v6 = render_glyph(&store, "u3042", &opts_v6).unwrap();
    let kana_v7 = render_glyph(&store, "u3042", &opts_v7).unwrap();
    let kb6 = kana_v6.bounding_box();
    let kb7 = kana_v7.bounding_box();
    assert!(
        kb7.width() < kb6.width() - 2.0 && kb7.height() < kb6.height() - 2.0,
        "expected v7 Kana bbox to frame smaller than v6: v6={kb6:?}, v7={kb7:?}"
    );

    let small_v6 = render_glyph(&store, "u3041", &opts_v6).unwrap().bounding_box();
    let small_v7 = render_glyph(&store, "u3041", &opts_v7).unwrap().bounding_box();
    let normal_ratio_h = kb7.height() / kb6.height();
    let small_ratio_h = small_v7.height() / small_v6.height();
    assert!(
        small_ratio_h < normal_ratio_h - 0.01,
        "expected Small Kana ratio ({small_ratio_h:.4}) < normal Kana ratio ({normal_ratio_h:.4})"
    );

    // All Mincho renderers (styled, VF, and optical/bold when enabled) agree on Kana framing.
    let exp_kana = expand_glyph(&store, "u3042", 12);
    let styled_v7 = render_styled_strokes(
        &exp_kana.strokes,
        &exp_kana.source_entry_indices,
        StyleParams {
            mincho: v7,
            ..StyleParams::mincho()
        },
    );
    let mut styled_combined = kurbo::BezPath::new();
    for s in &styled_v7.strokes {
        styled_combined.extend(s.outline.iter());
    }
    let sb7 = styled_combined.bounding_box();
    assert!((sb7.x0 - kb7.x0).abs() < 1e-4 && (sb7.x1 - kb7.x1).abs() < 1e-4);
    assert!((sb7.y0 - kb7.y0).abs() < 1e-4 && (sb7.y1 - kb7.y1).abs() < 1e-4);

    let renderer = MinchoMasterRenderer::new(v7);
    for gname in ["u6728-j", "u3042", "u3041"] {
        let exp = expand_glyph(&store, gname, 12);
        let mm = renderer.render_masters(&exp.strokes);
        assert_eq!(mm.fallback_parts, 0, "expected 0 VF fallback parts for {gname}");
        let reg_bb = mm.paths[mm.default_index].bounding_box();
        let ref_bb = render_glyph(&store, gname, &opts_v7).unwrap().bounding_box();
        assert!((reg_bb.x0 - ref_bb.x0).abs() < 1e-4 && (reg_bb.x1 - ref_bb.x1).abs() < 1e-4);
        assert!((reg_bb.y0 - ref_bb.y0).abs() < 1e-4 && (reg_bb.y1 - ref_bb.y1).abs() < 1e-4);
    }

    #[cfg(feature = "optical-weights")]
    {
        use moji_kage_engine::optical::{self, Pen, Pressure, Treatment};
        let pen = Pen::parse(optical::WEIGHTS).expect("parse optical weights");
        let items = optical::analyze(&exp_kana.strokes, &v7);
        let reg_layers = optical::assembled(&Pressure::Regular.layers(&items, &v7, Treatment::Balanced));
        let rb = reg_layers.bounding_box();
        assert!((rb.x0 - kb7.x0).abs() < 1e-4 && (rb.x1 - kb7.x1).abs() < 1e-4);
        assert!((rb.y0 - kb7.y0).abs() < 1e-4 && (rb.y1 - kb7.y1).abs() < 1e-4);

        let bold_layers = optical::assembled(&moji_kage_engine::variable::render_mincho_bold_layers(
            &items, &v7, &pen,
        ));
        let bb_bold = bold_layers.bounding_box();
        assert!(
            bb_bold.width() < kb6.width() + 2.0,
            "expected Bold Kana framing to honor v7 kana_scale: bold={bb_bold:?}, v6={kb6:?}"
        );
    }
}

#[test]
fn gothic_v4_halfwidth_latin_guard_preserves_kana_framing() {
    use moji_kage_engine::variable::GothicMasterRenderer;
    use moji_kage_engine::{
        DensityConfig, GothicParams, GothicRenderOptions, analyze_strokes_with_topology,
        render_gothic_glyph,
    };
    use moji_kage_format::expand_glyph;

    let v4_json: serde_json::Value =
        serde_json::from_str(include_str!("../../../presets/gothic-v4.json"))
            .expect("parse gothic-v4.json");
    let v4: GothicParams =
        serde_json::from_value(v4_json["params"].clone()).expect("deserialize gothic-v4 params");

    let mut v4_neutral_kana = v4;
    v4_neutral_kana.kana_scale_x = 1.0;
    v4_neutral_kana.kana_scale_y = 1.0;
    v4_neutral_kana.kana_offset_x = 0.0;
    v4_neutral_kana.kana_offset_y = 0.0;
    v4_neutral_kana.cursive_kana_scale = 1.0;
    v4_neutral_kana.cursive_kana_offset_x = 0.0;
    v4_neutral_kana.cursive_kana_offset_y = 0.0;
    v4_neutral_kana.cursive_kana_width_ratio = 1.0;
    v4_neutral_kana.kana_short_y_boost = 0.0;
    v4_neutral_kana.small_kana_scale = 1.0;
    v4_neutral_kana.small_kana_offset_y = 0.0;

    let mut store = sample_store();
    // Calligraphic Hiragana 'あ', small Hiragana 'ぁ', halfwidth cubic 'g', halfwidth quadratic DotStop, and halfwidth quadratic SweepSharp.
    store.insert(
        "u3042",
        "2:7:8:39:38:44:59:74:58$2:32:8:69:58:110:54:138:40$2:7:8:73:20:86:20:89:33$2:32:8:88:26:62:125:90:154$2:7:8:108:72:121:73:121:90$2:32:8:121:88:86:164:44:163$2:7:8:28:142:35:158:47:163$2:7:8:43:155:33:150:32:136$2:7:8:110:85:39:102:32:140$2:7:8:83:91:157:75:169:123$2:32:8:168:121:170:138:153:156$2:32:7:159:149:139:176:90:179$2:7:8:110:85:164:86:166:129$2:7:8:142:160:165:147:165:121",
    );
    store.insert("u3041", "99:0:0:19:39:179:199:u3042");
    store.insert(
        "u0067",
        "6:7:8:74:82:50:74:24:84:24:112$6:32:8:24:112:24:134:54:134:70:112$6:32:8:70:112:76:154:38:198:16:178",
    );
    store.insert(
        "halfwidth-quad",
        "2:7:8:74:82:30:74:24:108$2:32:7:24:108:30:136:74:128",
    );
    store.insert(
        "halfwidth-quad-sweep",
        "6:7:8:74:62:50:54:24:64:24:92$2:32:7:74:62:70:115:24:162",
    );

    // Confirm synthetic halfwidth glyphs trip is_calligraphic_kana yet are excluded by is_fullwidth_kana().
    let dcfg = DensityConfig::from_gothic(&v4);
    for gname in ["u0067", "halfwidth-quad", "halfwidth-quad-sweep"] {
        let exp = expand_glyph(&store, gname, 12);
        let (_, topo, _) = analyze_strokes_with_topology(&exp.strokes, &dcfg);
        assert!(topo.is_calligraphic_kana, "{gname} should trigger is_calligraphic_kana");
        assert!(!topo.is_fullwidth_kana(), "{gname} must not satisfy is_fullwidth_kana()");
    }
    let exp_kana = expand_glyph(&store, "u3042", 12);
    let (_, kana_topo, _) = analyze_strokes_with_topology(&exp_kana.strokes, &dcfg);
    assert!(kana_topo.is_fullwidth_kana());

    let opts_v4 = GothicRenderOptions {
        params: v4,
        ..Default::default()
    };
    let opts_neutral = GothicRenderOptions {
        params: v4_neutral_kana,
        ..Default::default()
    };

    // Kanji and halfwidth curved glyphs stay bit-identical when Kana framing/cursive/small params change.
    for gname in ["u6728-j", "u0067", "halfwidth-quad", "halfwidth-quad-sweep"] {
        let b_v4 = render_gothic_glyph(&store, gname, &opts_v4)
            .unwrap()
            .bounding_box();
        let b_neu = render_gothic_glyph(&store, gname, &opts_neutral)
            .unwrap()
            .bounding_box();
        assert!((b_v4.x0 - b_neu.x0).abs() < 1e-6, "{gname} x0 changed: {b_v4:?} vs {b_neu:?}");
        assert!((b_v4.y0 - b_neu.y0).abs() < 1e-6, "{gname} y0 changed: {b_v4:?} vs {b_neu:?}");
        assert!((b_v4.x1 - b_neu.x1).abs() < 1e-6, "{gname} x1 changed: {b_v4:?} vs {b_neu:?}");
        assert!((b_v4.y1 - b_neu.y1).abs() < 1e-6, "{gname} y1 changed: {b_v4:?} vs {b_neu:?}");
    }

    // Explicitly verify gothic.rs:650 SweepSharp guard blocks kana_curve_ratio on halfwidth quadratic SweepSharp.
    let mut kcr_low = v4;
    kcr_low.kana_curve_ratio = 1.0;
    let mut kcr_high = v4;
    kcr_high.kana_curve_ratio = 1.25;
    let b_sweep_low = render_gothic_glyph(
        &store,
        "halfwidth-quad-sweep",
        &GothicRenderOptions { params: kcr_low, ..Default::default() },
    )
    .unwrap()
    .bounding_box();
    let b_sweep_high = render_gothic_glyph(
        &store,
        "halfwidth-quad-sweep",
        &GothicRenderOptions { params: kcr_high, ..Default::default() },
    )
    .unwrap()
    .bounding_box();
    assert!((b_sweep_low.x0 - b_sweep_high.x0).abs() < 1e-6);
    assert!((b_sweep_low.y0 - b_sweep_high.y0).abs() < 1e-6);
    assert!((b_sweep_low.x1 - b_sweep_high.x1).abs() < 1e-6);
    assert!((b_sweep_low.y1 - b_sweep_high.y1).abs() < 1e-6);

    let b_kana_low = render_gothic_glyph(
        &store,
        "u3042",
        &GothicRenderOptions { params: kcr_low, ..Default::default() },
    )
    .unwrap()
    .bounding_box();
    let b_kana_high = render_gothic_glyph(
        &store,
        "u3042",
        &GothicRenderOptions { params: kcr_high, ..Default::default() },
    )
    .unwrap()
    .bounding_box();
    let kana_kcr_delta = (b_kana_high.x0 - b_kana_low.x0)
        .abs()
        .max((b_kana_high.y0 - b_kana_low.y0).abs())
        .max((b_kana_high.x1 - b_kana_low.x1).abs())
        .max((b_kana_high.y1 - b_kana_low.y1).abs());
    assert!(kana_kcr_delta > 0.2, "expected u3042 to scale with kana_curve_ratio ({kana_kcr_delta})");

    // Fullwidth Kana & Small Kana continue receiving gothic-v4 Kana framing & scaling.
    for gname in ["u3042", "u3041"] {
        let b_v4 = render_gothic_glyph(&store, gname, &opts_v4)
            .unwrap()
            .bounding_box();
        let b_neu = render_gothic_glyph(&store, gname, &opts_neutral)
            .unwrap()
            .bounding_box();
        let max_delta = (b_v4.x0 - b_neu.x0)
            .abs()
            .max((b_v4.y0 - b_neu.y0).abs())
            .max((b_v4.x1 - b_neu.x1).abs())
            .max((b_v4.y1 - b_neu.y1).abs());
        assert!(
            max_delta > 2.0,
            "expected {gname} to keep gothic-v4 Kana framing (max_delta={max_delta:.4})"
        );
    }

    let renderer = GothicMasterRenderer::new(v4);
    for gname in ["u6728-j", "u0067", "halfwidth-quad", "halfwidth-quad-sweep", "u3042", "u3041"] {
        let exp = expand_glyph(&store, gname, 12);
        let mm = renderer.render_masters(&exp.strokes);
        assert_eq!(mm.fallback_parts, 0, "expected 0 VF fallback parts for {gname}");
        let reg_bb = mm.paths[mm.default_index].bounding_box();
        let ref_bb = render_gothic_glyph(&store, gname, &opts_v4)
            .unwrap()
            .bounding_box();
        assert!(
            (reg_bb.x0 - ref_bb.x0).abs() < 0.5 && (reg_bb.x1 - ref_bb.x1).abs() < 0.5,
            "{gname} VF Regular x mismatch: reg={reg_bb:?}, ref={ref_bb:?}"
        );
        assert!(
            (reg_bb.y0 - ref_bb.y0).abs() < 0.5 && (reg_bb.y1 - ref_bb.y1).abs() < 0.5,
            "{gname} VF Regular y mismatch: reg={reg_bb:?}, ref={ref_bb:?}"
        );
    }
}

#[test]
fn mincho_v8_bunsen_and_gothic_v5_bunsen_presets_preserve_vf_compat_and_latin_guard() {
    use moji_kage_engine::variable::{
        GothicMasterRenderer, MinchoMasterRenderer, paths_are_compatible,
    };
    use moji_kage_engine::{GothicParams, GothicRenderOptions, MinchoParams, render_gothic_glyph};
    use moji_kage_format::expand_glyph;

    let m8_json: serde_json::Value =
        serde_json::from_str(include_str!("../../../presets/mincho-v8-bunsen.json"))
            .expect("parse mincho-v8-bunsen.json");
    let m8: MinchoParams = serde_json::from_value(m8_json["params"].clone())
        .expect("deserialize mincho-v8-bunsen params");
    let m_ratio = m8.vert_half_w / m8.horiz_half_w;
    assert!(
        (1.65..=1.80).contains(&m_ratio),
        "expected classic Mincho vert:horiz contrast in 1.65..=1.80, got {m_ratio:.3}"
    );
    assert!(m8.horiz_density_ratio <= 0.25);

    let g5_json: serde_json::Value =
        serde_json::from_str(include_str!("../../../presets/gothic-v5-bunsen.json"))
            .expect("parse gothic-v5-bunsen.json");
    let g5: GothicParams = serde_json::from_value(g5_json["params"].clone())
        .expect("deserialize gothic-v5-bunsen params");
    assert!(g5.connect_overlap >= 1.15);

    let mut store = sample_store();
    store.insert(
        "u3042",
        "2:7:8:39:38:44:59:74:58$2:32:8:69:58:110:54:138:40$2:7:8:73:20:86:20:89:33$2:32:8:88:26:62:125:90:154$2:7:8:108:72:121:73:121:90$2:32:8:121:88:86:164:44:163$2:7:8:28:142:35:158:47:163$2:7:8:43:155:33:150:32:136$2:7:8:110:85:39:102:32:140$2:7:8:83:91:157:75:169:123$2:32:8:168:121:170:138:153:156$2:32:7:159:149:139:176:90:179$2:7:8:110:85:164:86:166:129$2:7:8:142:160:165:147:165:121",
    );
    store.insert("u3041", "99:0:0:19:39:179:199:u3042");
    store.insert(
        "u0067",
        "6:7:8:74:82:50:74:24:84:24:112$6:32:8:24:112:24:134:54:134:70:112$6:32:8:70:112:76:154:38:198:16:178",
    );

    let m_neutral = MinchoParams {
        kana_scale_x: 1.0,
        kana_scale_y: 1.0,
        kana_offset_x: 0.0,
        kana_offset_y: 0.0,
        kana_width_ratio: 1.0,
        small_kana_scale: 1.0,
        ..m8
    };
    let g_neutral = GothicParams {
        kana_scale_x: 1.0,
        kana_scale_y: 1.0,
        kana_offset_x: 0.0,
        kana_offset_y: 0.0,
        cursive_kana_scale: 1.0,
        cursive_kana_offset_x: 0.0,
        cursive_kana_offset_y: 0.0,
        cursive_kana_width_ratio: 1.0,
        small_kana_scale: 1.0,
        small_kana_offset_y: 0.0,
        ..g5
    };
    let mb_g = render_glyph(&store, "u0067", &RenderOptions { params: m8, ..Default::default() })
        .unwrap()
        .bounding_box();
    let mb_gn = render_glyph(
        &store,
        "u0067",
        &RenderOptions {
            params: m_neutral,
            ..Default::default()
        },
    )
    .unwrap()
    .bounding_box();
    assert!((mb_g.x0 - mb_gn.x0).abs() < 1e-6 && (mb_g.y1 - mb_gn.y1).abs() < 1e-6);

    let gb_g = render_gothic_glyph(
        &store,
        "u0067",
        &GothicRenderOptions {
            params: g5,
            ..Default::default()
        },
    )
    .unwrap()
    .bounding_box();
    let gb_gn = render_gothic_glyph(
        &store,
        "u0067",
        &GothicRenderOptions {
            params: g_neutral,
            ..Default::default()
        },
    )
    .unwrap()
    .bounding_box();
    assert!((gb_g.x0 - gb_gn.x0).abs() < 1e-6 && (gb_g.y1 - gb_gn.y1).abs() < 1e-6);

    let m_renderer = MinchoMasterRenderer::new(m8);
    let g_renderer = GothicMasterRenderer::new(g5);
    for gname in ["u6728-j", "u3042", "u3041", "u0067"] {
        let exp = expand_glyph(&store, gname, 12);
        let mm = m_renderer.render_masters(&exp.strokes);
        assert_eq!(mm.fallback_parts, 0, "Mincho v8 VF fallback_parts != 0 for {gname}");
        for p in &mm.paths {
            assert!(
                paths_are_compatible(&mm.paths[mm.default_index], p),
                "Mincho v8 VF incompatible path for {gname}"
            );
        }
        let gm = g_renderer.render_masters(&exp.strokes);
        assert_eq!(gm.fallback_parts, 0, "Gothic v5 VF fallback_parts != 0 for {gname}");
        for p in &gm.paths {
            assert!(
                paths_are_compatible(&gm.paths[gm.default_index], p),
                "Gothic v5 VF incompatible path for {gname}"
            );
        }
    }
}

#[test]
fn mincho_v9_bunsen_and_gothic_v6_bunsen_presets_preserve_vf_compat_and_latin_guard() {
    use moji_kage_engine::variable::{
        GothicMasterRenderer, MinchoMasterRenderer, paths_are_compatible,
    };
    use moji_kage_engine::{GothicParams, GothicRenderOptions, MinchoParams, render_gothic_glyph};
    use moji_kage_format::expand_glyph;

    let m9_json: serde_json::Value =
        serde_json::from_str(include_str!("../../../presets/mincho-v9-bunsen.json"))
            .expect("parse mincho-v9-bunsen.json");
    let m9: MinchoParams = serde_json::from_value(m9_json["params"].clone())
        .expect("deserialize mincho-v9-bunsen params");
    let contrast = m9.vert_half_w / m9.horiz_half_w;
    assert!(
        (1.65..=1.80).contains(&contrast),
        "mincho-v9-bunsen vert:horiz contrast out of [1.65, 1.80]: {contrast:.3}"
    );
    assert!(
        m9.horiz_density_ratio <= 0.10,
        "mincho-v9-bunsen horiz_density_ratio expected <= 0.10, got {}",
        m9.horiz_density_ratio
    );

    let g6_json: serde_json::Value =
        serde_json::from_str(include_str!("../../../presets/gothic-v6-bunsen.json"))
            .expect("parse gothic-v6-bunsen.json");
    let g6: GothicParams = serde_json::from_value(g6_json["params"].clone())
        .expect("deserialize gothic-v6-bunsen params");
    assert!(
        g6.connect_overlap >= 1.25,
        "gothic-v6-bunsen connect_overlap expected >= 1.25, got {}",
        g6.connect_overlap
    );

    let mut store = sample_store();
    store.insert(
        "u3042",
        "2:7:8:39:38:44:59:74:58$2:32:8:69:58:110:54:138:40$2:7:8:73:20:86:20:89:33$2:32:8:88:26:62:125:90:154$2:7:8:108:72:121:73:121:90$2:32:8:121:88:86:164:44:163$2:7:8:28:142:35:158:47:163$2:7:8:43:155:33:150:32:136$2:7:8:110:85:39:102:32:140$2:7:8:83:91:157:75:169:123$2:32:8:168:121:170:138:153:156$2:32:7:159:149:139:176:90:179$2:7:8:110:85:164:86:166:129$2:7:8:142:160:165:147:165:121",
    );
    store.insert("u3041", "99:0:0:19:39:179:199:u3042");
    store.insert(
        "u0067",
        "6:7:8:74:82:50:74:24:84:24:112$6:32:8:24:112:24:134:54:134:70:112$6:32:8:70:112:76:154:38:198:16:178",
    );

    let m_neutral = MinchoParams {
        kana_scale_x: 1.0,
        kana_scale_y: 1.0,
        kana_offset_x: 0.0,
        kana_offset_y: 0.0,
        kana_width_ratio: 1.0,
        small_kana_scale: 1.0,
        ..m9
    };
    let g_neutral = GothicParams {
        kana_scale_x: 1.0,
        kana_scale_y: 1.0,
        kana_offset_x: 0.0,
        kana_offset_y: 0.0,
        cursive_kana_scale: 1.0,
        cursive_kana_offset_x: 0.0,
        cursive_kana_offset_y: 0.0,
        cursive_kana_width_ratio: 1.0,
        small_kana_scale: 1.0,
        small_kana_offset_y: 0.0,
        ..g6
    };
    let mb_g = render_glyph(
        &store,
        "u0067",
        &RenderOptions {
            params: m9,
            ..Default::default()
        },
    )
    .unwrap()
    .bounding_box();
    let mb_gn = render_glyph(
        &store,
        "u0067",
        &RenderOptions {
            params: m_neutral,
            ..Default::default()
        },
    )
    .unwrap()
    .bounding_box();
    assert!((mb_g.x0 - mb_gn.x0).abs() < 1e-6 && (mb_g.y1 - mb_gn.y1).abs() < 1e-6);

    let gb_g = render_gothic_glyph(
        &store,
        "u0067",
        &GothicRenderOptions {
            params: g6,
            ..Default::default()
        },
    )
    .unwrap()
    .bounding_box();
    let gb_gn = render_gothic_glyph(
        &store,
        "u0067",
        &GothicRenderOptions {
            params: g_neutral,
            ..Default::default()
        },
    )
    .unwrap()
    .bounding_box();
    assert!((gb_g.x0 - gb_gn.x0).abs() < 1e-6 && (gb_g.y1 - gb_gn.y1).abs() < 1e-6);

    let m_renderer = MinchoMasterRenderer::new(m9);
    let g_renderer = GothicMasterRenderer::new(g6);
    for gname in ["u6728-j", "u3042", "u3041", "u0067"] {
        let exp = expand_glyph(&store, gname, 12);
        let mm = m_renderer.render_masters(&exp.strokes);
        assert_eq!(mm.fallback_parts, 0, "Mincho v9 VF fallback_parts != 0 for {gname}");
        for p in &mm.paths {
            assert!(
                paths_are_compatible(&mm.paths[mm.default_index], p),
                "Mincho v9 VF incompatible path for {gname}"
            );
        }
        let gm = g_renderer.render_masters(&exp.strokes);
        assert_eq!(gm.fallback_parts, 0, "Gothic v6 VF fallback_parts != 0 for {gname}");
        for p in &gm.paths {
            assert!(
                paths_are_compatible(&gm.paths[gm.default_index], p),
                "Gothic v6 VF incompatible path for {gname}"
            );
        }
    }
}

#[test]
fn mincho_v10_bunsen_kana_brush_latin_arch_and_vf_compat() {
    use moji_kage_engine::variable::{MinchoMasterRenderer, paths_are_compatible};
    use moji_kage_engine::MinchoParams;
    use moji_kage_format::expand_glyph;

    // 1. Default MinchoParams preserves exact neutral values for v6 parity.
    let def = MinchoParams::default();
    assert_eq!(def.kana_cubic_ratio, 1.0);
    assert_eq!(def.kana_contrast_boost, 0.0);
    assert_eq!(def.joined_sweep_tip_ratio, 0.0);
    assert_eq!(def.latin_width_ratio, 1.0);

    // 2. Preset loads with expected Wave 1 tuning fields.
    let m10_json: serde_json::Value =
        serde_json::from_str(include_str!("../../../presets/mincho-v10-bunsen.json"))
            .expect("parse mincho-v10-bunsen.json");
    let m10: MinchoParams = serde_json::from_value(m10_json["params"].clone())
        .expect("deserialize mincho-v10-bunsen params");
    assert!(m10.joined_sweep_tip_ratio > 0.0);
    assert!(m10.kana_cubic_ratio > 1.0);
    assert!(m10.kana_contrast_boost > 0.0);
    assert!(m10.latin_width_ratio > 1.0);

    let mut store = sample_store();
    store.insert(
        "u3042",
        "2:7:8:39:38:44:59:74:58$2:32:8:69:58:110:54:138:40$2:7:8:73:20:86:20:89:33$2:32:8:88:26:62:125:90:154$2:7:8:108:72:121:73:121:90$2:32:8:121:88:86:164:44:163$2:7:8:28:142:35:158:47:163$2:7:8:43:155:33:150:32:136$2:7:8:110:85:39:102:32:140$2:7:8:83:91:157:75:169:123$2:32:8:168:121:170:138:153:156$2:32:7:159:149:139:176:90:179$2:7:8:110:85:164:86:166:129$2:7:8:142:160:165:147:165:121",
    );
    store.insert("u3041", "99:0:0:19:39:179:199:u3042");
    store.insert(
        "u306e",
        "2:7:8:86:41:100:46:101:60$2:32:8:101:54:81:134:52:150$6:32:8:56:148:37:159:24:132:30:99$6:32:7:29:102:35:69:60:43:103:39$6:7:8:82:42:130:34:167:54:171:99$6:32:7:171:96:175:149:136:168:114:174",
    );
    store.insert(
        "u0030",
        "6:32:7:18:100:17:57:33:32:52:32$6:32:7:18:100:17:143:33:168:52:168$6:32:7:82:100:83:143:67:168:48:168$6:32:7:82:100:83:57:67:32:48:32",
    );
    store.insert(
        "u0067",
        "6:7:8:74:82:50:74:24:84:24:112$6:32:8:24:112:24:134:54:134:70:112$6:32:8:70:112:76:154:38:198:16:178",
    );

    // 3. Kana params do not affect halfwidth Latin u0067.
    let m_kana_neutral = MinchoParams {
        kana_scale_x: 1.0,
        kana_scale_y: 1.0,
        kana_offset_x: 0.0,
        kana_offset_y: 0.0,
        kana_width_ratio: 1.0,
        small_kana_scale: 1.0,
        kana_cubic_ratio: 1.0,
        kana_contrast_boost: 0.0,
        ..m10
    };
    let g_with = render_glyph(&store, "u0067", &RenderOptions { params: m10, ..Default::default() })
        .unwrap()
        .bounding_box();
    let g_neutral = render_glyph(
        &store,
        "u0067",
        &RenderOptions {
            params: m_kana_neutral,
            ..Default::default()
        },
    )
    .unwrap()
    .bounding_box();
    assert!((g_with.x0 - g_neutral.x0).abs() < 1e-6 && (g_with.y1 - g_neutral.y1).abs() < 1e-6);

    // 4. joined_sweep_tip_ratio increases ink coverage of u0030 joined arches.
    let m_no_floor = MinchoParams {
        joined_sweep_tip_ratio: 0.0,
        ..m10
    };
    let area_with = render_glyph(&store, "u0030", &RenderOptions { params: m10, ..Default::default() })
        .unwrap()
        .area()
        .abs();
    let area_without = render_glyph(
        &store,
        "u0030",
        &RenderOptions {
            params: m_no_floor,
            ..Default::default()
        },
    )
    .unwrap()
    .area()
    .abs();
    assert!(
        area_with > area_without,
        "expected joined_sweep_tip_ratio to thicken u0030 arches: with={area_with}, without={area_without}"
    );

    // 5. 4-master VF compatibility across Kanji, Kana, and Latin.
    let m_renderer = MinchoMasterRenderer::new(m10);
    for gname in ["u6728-j", "u3042", "u3041", "u306e", "u0030", "u0067"] {
        let exp = expand_glyph(&store, gname, 12);
        let mm = m_renderer.render_masters(&exp.strokes);
        assert_eq!(mm.fallback_parts, 0, "Mincho v10 VF fallback_parts != 0 for {gname}");
        for p in &mm.paths {
            assert!(
                paths_are_compatible(&mm.paths[mm.default_index], p),
                "Mincho v10 VF incompatible path for {gname}"
            );
        }
    }
}

#[test]
fn mincho_v10_bunsen_wave2_spike_guard_and_sparse_boost() {
    use kurbo::{PathEl, Point, Vec2};
    use moji_kage_engine::MinchoParams;
    use moji_kage_engine::variable::{MinchoMasterRenderer, paths_are_compatible};
    use moji_kage_format::expand_glyph;

    fn push_dir(
        d: Vec2,
        acute_reversals: &mut usize,
        prev_dir: &mut Option<Vec2>,
        first_dir: &mut Option<Vec2>,
    ) {
        let len = d.hypot();
        if len <= 1e-6 {
            return;
        }
        let u = d / len;
        if let Some(p) = *prev_dir {
            if p.dot(u) < -0.999 {
                *acute_reversals += 1;
            }
        } else {
            *first_dir = Some(u);
        }
        *prev_dir = Some(u);
    }

    fn check_subpath_hygiene(path: &kurbo::BezPath) -> (usize, usize) {
        let mut open_subpaths = 0usize;
        let mut acute_reversals = 0usize;
        let mut in_sub = false;
        let mut sub_has_draw = false;
        let mut sub_start = Point::ZERO;
        let mut cur = Point::ZERO;
        let mut first_dir: Option<Vec2> = None;
        let mut prev_dir: Option<Vec2> = None;

        for el in path.elements() {
            match *el {
                PathEl::MoveTo(p) => {
                    if in_sub && sub_has_draw {
                        open_subpaths += 1;
                    }
                    in_sub = true;
                    sub_has_draw = false;
                    sub_start = p;
                    cur = p;
                    first_dir = None;
                    prev_dir = None;
                }
                PathEl::LineTo(p) => {
                    sub_has_draw = true;
                    push_dir(p - cur, &mut acute_reversals, &mut prev_dir, &mut first_dir);
                    cur = p;
                }
                PathEl::QuadTo(c, p) => {
                    sub_has_draw = true;
                    let d0 = if (c - cur).hypot() > 1e-6 { c - cur } else { p - cur };
                    let d1 = if (p - c).hypot() > 1e-6 { p - c } else { p - cur };
                    push_dir(d0, &mut acute_reversals, &mut prev_dir, &mut first_dir);
                    if (d1 - d0).hypot() > 1e-6 {
                        push_dir(d1, &mut acute_reversals, &mut prev_dir, &mut first_dir);
                    }
                    cur = p;
                }
                PathEl::CurveTo(c1, c2, p) => {
                    sub_has_draw = true;
                    let d0 = if (c1 - cur).hypot() > 1e-6 {
                        c1 - cur
                    } else if (c2 - cur).hypot() > 1e-6 {
                        c2 - cur
                    } else {
                        p - cur
                    };
                    let d1 = if (p - c2).hypot() > 1e-6 {
                        p - c2
                    } else if (p - c1).hypot() > 1e-6 {
                        p - c1
                    } else {
                        p - cur
                    };
                    push_dir(d0, &mut acute_reversals, &mut prev_dir, &mut first_dir);
                    if (d1 - d0).hypot() > 1e-6 {
                        push_dir(d1, &mut acute_reversals, &mut prev_dir, &mut first_dir);
                    }
                    cur = p;
                }
                PathEl::ClosePath => {
                    if in_sub && sub_has_draw {
                        if (sub_start - cur).hypot() > 1e-6 {
                            push_dir(
                                sub_start - cur,
                                &mut acute_reversals,
                                &mut prev_dir,
                                &mut first_dir,
                            );
                        }
                        if let (Some(p), Some(f)) = (prev_dir, first_dir)
                            && p.dot(f) < -0.999
                        {
                            acute_reversals += 1;
                        }
                    }
                    in_sub = false;
                    sub_has_draw = false;
                }
            }
        }
        if in_sub && sub_has_draw {
            open_subpaths += 1;
        }
        (open_subpaths, acute_reversals)
    }

    // 1. Neutral defaults preserve v6 parity.
    let def = MinchoParams::default();
    assert_eq!(def.min_tip_angle_ratio, 0.0);
    assert_eq!(def.sparse_boost, 0.0);

    // 2. mincho-v10-bunsen enables both Wave 2 parameters.
    let m10_json: serde_json::Value =
        serde_json::from_str(include_str!("../../../presets/mincho-v10-bunsen.json"))
            .expect("parse mincho-v10-bunsen.json");
    let m10: MinchoParams = serde_json::from_value(m10_json["params"].clone())
        .expect("deserialize mincho-v10-bunsen params");
    assert!(m10.min_tip_angle_ratio > 0.0);
    assert!(m10.sparse_boost > 0.0);

    let mut store = sample_store();
    store.insert(
        "u4eba-j",
        "2:0:7:100:19:100:148:16:184$2:7:0:105:20:104:140:180:178",
    );
    store.insert(
        "u4ebb-01",
        "2:0:7:79:15:52:72:12:117$1:0:0:52:73:52:186",
    );
    store.insert(
        "u201a2-03",
        "2:0:7:102:16:68:71:11:97$2:7:0:98:19:133:66:179:85",
    );
    store.insert("u4ebc-03", "99:0:0:0:0:200:200:u201a2-03$1:0:0:64:76:133:76");
    store.insert(
        "u5408-03",
        "99:0:0:0:2:200:151:u4ebc-03$1:12:13:53:79:53:103$1:2:2:53:79:147:79$1:22:23:147:79:147:103$1:2:2:53:103:147:103",
    );
    store.insert(
        "ufa1e-09",
        "1:0:2:22:68:88:68$1:22:4:88:68:88:132$2:0:7:65:73:49:92:18:108$2:0:7:78:95:58:114:20:132$1:0:2:107:68:172:68$1:22:4:172:68:172:132$2:0:7:149:73:133:92:102:108$2:0:7:162:95:142:114:104:132",
    );
    store.insert(
        "u7fd5-jn",
        "99:0:0:2:3:198:189:u5408-03:0:0:0$99:0:0:1:45:197:254:ufa1e-09:0:0:0",
    );
    store.insert("u7fd5-var-001", "99:0:0:0:0:200:200:u7fd5-jn");
    store.insert(
        "u3486-j",
        "99:0:0:2:0:160:200:u4ebb-01:0:0:0$99:0:0:49:0:196:198:u7fd5-var-001:0:0:0",
    );
    store.insert(
        "u3042",
        "2:7:8:39:38:44:59:74:58$2:32:8:69:58:110:54:138:40$2:7:8:73:20:86:20:89:33$2:32:8:88:26:62:125:90:154$2:7:8:108:72:121:73:121:90$2:32:8:121:88:86:164:44:163$2:7:8:28:142:35:158:47:163$2:7:8:43:155:33:150:32:136$2:7:8:110:85:39:102:32:140$2:7:8:83:91:157:75:169:123$2:32:8:168:121:170:138:153:156$2:32:7:159:149:139:176:90:179$2:7:8:110:85:164:86:166:129$2:7:8:142:160:165:147:165:121",
    );
    store.insert(
        "u0067",
        "6:7:8:74:82:50:74:24:84:24:112$6:32:8:24:112:24:134:54:134:70:112$6:32:8:70:112:76:154:38:198:16:178",
    );

    // 3. sparse_boost thickens 1–2 stroke Kanji (u4e00-j, u4eba-j).
    let m_no_sparse = MinchoParams {
        sparse_boost: 0.0,
        ..m10
    };
    for gname in ["u4e00-j", "u4eba-j"] {
        let area_with = render_glyph(&store, gname, &RenderOptions { params: m10, ..Default::default() })
            .unwrap()
            .area()
            .abs();
        let area_without = render_glyph(
            &store,
            gname,
            &RenderOptions {
                params: m_no_sparse,
                ..Default::default()
            },
        )
        .unwrap()
        .area()
        .abs();
        assert!(
            area_with > area_without,
            "expected sparse_boost to thicken {gname}: with={area_with}, without={area_without}"
        );
    }

    // 4. sparse_boost does not alter Kana (u3042) or halfwidth Latin (u0067).
    for gname in ["u3042", "u0067"] {
        let p_with = render_glyph(&store, gname, &RenderOptions { params: m10, ..Default::default() })
            .unwrap();
        let p_without = render_glyph(
            &store,
            gname,
            &RenderOptions {
                params: m_no_sparse,
                ..Default::default()
            },
        )
        .unwrap();
        let bb_w = p_with.bounding_box();
        let bb_wo = p_without.bounding_box();
        assert!((p_with.area().abs() - p_without.area().abs()).abs() < 1e-6);
        assert!((bb_w.x0 - bb_wo.x0).abs() < 1e-6 && (bb_w.y1 - bb_wo.y1).abs() < 1e-6);
    }

    // 5. min_tip_angle_ratio eliminates steep HeadShape::Open start-cap reversals.
    let m_no_guard = MinchoParams {
        min_tip_angle_ratio: 0.0,
        ..m10
    };
    for gname in ["u4ebb-01", "u3486-j"] {
        let p_guarded = render_glyph(&store, gname, &RenderOptions { params: m10, ..Default::default() })
            .unwrap();
        let stats = inspect_outline(&p_guarded);
        let (open_subpaths, acute_reversals) = check_subpath_hygiene(&p_guarded);
        assert_eq!(stats.non_finite_coords, 0, "non-finite coords in {gname}");
        assert_eq!(open_subpaths, 0, "open subpaths in {gname}");
        assert_eq!(acute_reversals, 0, "acute reversals remain in {gname} under mincho-v10-bunsen");

        let p_unguarded = render_glyph(
            &store,
            gname,
            &RenderOptions {
                params: m_no_guard,
                ..Default::default()
            },
        )
        .unwrap();
        let (_, unguarded_reversals) = check_subpath_hygiene(&p_unguarded);
        if gname == "u3486-j" {
            assert!(
                unguarded_reversals >= 1,
                "expected u3486-j without min_tip_angle_ratio to reproduce acute reversal"
            );
        }
    }

    // 6. 4-master VF compatibility across sparse Kanji, steep sweeps, Kana, and Latin.
    let m_renderer = MinchoMasterRenderer::new(m10);
    for gname in ["u4e00-j", "u4eba-j", "u4ebb-01", "u3486-j", "u3042", "u0067"] {
        let exp = expand_glyph(&store, gname, 12);
        let mm = m_renderer.render_masters(&exp.strokes);
        assert_eq!(mm.fallback_parts, 0, "Mincho v10 VF fallback_parts != 0 for {gname}");
        for p in &mm.paths {
            assert!(
                paths_are_compatible(&mm.paths[mm.default_index], p),
                "Mincho v10 VF incompatible path for {gname}"
            );
        }
    }
}

#[test]
fn mincho_v10_bunsen_wave3a_weights_and_pinch_cap_hygiene() {
    use kurbo::{PathEl, Point, Vec2};
    use moji_kage_engine::MinchoParams;
    use moji_kage_engine::variable::{MinchoMasterRenderer, paths_are_compatible};
    use moji_kage_format::expand_glyph;

    fn push_dir(
        d: Vec2,
        acute_reversals: &mut usize,
        prev_dir: &mut Option<Vec2>,
        first_dir: &mut Option<Vec2>,
    ) {
        let len = d.hypot();
        if len <= 1e-6 {
            return;
        }
        let u = d / len;
        if let Some(p) = *prev_dir {
            if p.dot(u) < -0.999 {
                *acute_reversals += 1;
            }
        } else {
            *first_dir = Some(u);
        }
        *prev_dir = Some(u);
    }

    fn count_acute_reversals(path: &kurbo::BezPath) -> usize {
        let mut acute = 0usize;
        let mut in_sub = false;
        let mut sub_has_draw = false;
        let mut sub_start = Point::ZERO;
        let mut cur = Point::ZERO;
        let mut first_dir: Option<Vec2> = None;
        let mut prev_dir: Option<Vec2> = None;

        for el in path.elements() {
            match *el {
                PathEl::MoveTo(p) => {
                    in_sub = true;
                    sub_has_draw = false;
                    sub_start = p;
                    cur = p;
                    first_dir = None;
                    prev_dir = None;
                }
                PathEl::LineTo(p) => {
                    sub_has_draw = true;
                    push_dir(p - cur, &mut acute, &mut prev_dir, &mut first_dir);
                    cur = p;
                }
                PathEl::QuadTo(c, p) => {
                    sub_has_draw = true;
                    let d0 = if (c - cur).hypot() > 1e-6 { c - cur } else { p - cur };
                    let d1 = if (p - c).hypot() > 1e-6 { p - c } else { p - cur };
                    push_dir(d0, &mut acute, &mut prev_dir, &mut first_dir);
                    if (d1 - d0).hypot() > 1e-6 {
                        push_dir(d1, &mut acute, &mut prev_dir, &mut first_dir);
                    }
                    cur = p;
                }
                PathEl::CurveTo(c1, c2, p) => {
                    sub_has_draw = true;
                    let d0 = if (c1 - cur).hypot() > 1e-6 {
                        c1 - cur
                    } else if (c2 - cur).hypot() > 1e-6 {
                        c2 - cur
                    } else {
                        p - cur
                    };
                    let d1 = if (p - c2).hypot() > 1e-6 {
                        p - c2
                    } else if (p - c1).hypot() > 1e-6 {
                        p - c1
                    } else {
                        p - cur
                    };
                    push_dir(d0, &mut acute, &mut prev_dir, &mut first_dir);
                    if (d1 - d0).hypot() > 1e-6 {
                        push_dir(d1, &mut acute, &mut prev_dir, &mut first_dir);
                    }
                    cur = p;
                }
                PathEl::ClosePath => {
                    if in_sub && sub_has_draw {
                        if (sub_start - cur).hypot() > 1e-6 {
                            push_dir(sub_start - cur, &mut acute, &mut prev_dir, &mut first_dir);
                        }
                        if let (Some(p), Some(f)) = (prev_dir, first_dir)
                            && p.dot(f) < -0.999
                        {
                            acute += 1;
                        }
                    }
                    in_sub = false;
                    sub_has_draw = false;
                }
            }
        }
        acute
    }

    // 1. Neutral defaults preserve v6 / legacy weight curves.
    let def = MinchoParams::default();
    assert_eq!(def.light_horiz_protect, 0.0);
    assert_eq!(def.bold_crowd_damp, 0.0);

    // 2. mincho-v10-bunsen enables both Wave 3A calibration fields.
    let m10_json: serde_json::Value =
        serde_json::from_str(include_str!("../../../presets/mincho-v10-bunsen.json"))
            .expect("parse mincho-v10-bunsen.json");
    let m10: MinchoParams = serde_json::from_value(m10_json["params"].clone())
        .expect("deserialize mincho-v10-bunsen params");
    assert!(m10.light_horiz_protect > 0.0);
    assert!(m10.bold_crowd_damp > 0.0);

    let mut store = sample_store();
    store.insert(
        "u002e",
        "6:32:0:50:155:44:155:44:164:50:164$6:32:0:50:155:56:155:56:164:50:164$1:32:32:50:154:50:165",
    );
    store.insert(
        "u309a",
        "6:4032:0:164:20:156:20:149:27:149:35$6:4032:0:149:35:149:43:156:50:164:50$6:4032:0:164:20:172:20:179:27:179:35$6:4032:0:179:35:179:43:172:50:164:50",
    );
    store.insert(
        "u3042",
        "2:7:8:39:38:44:59:74:58$2:32:8:69:58:110:54:138:40$2:7:8:73:20:86:20:89:33$2:32:8:88:26:62:125:90:154$2:7:8:108:72:121:73:121:90$2:32:8:121:88:86:164:44:163$2:7:8:28:142:35:158:47:163$2:7:8:43:155:33:150:32:136$2:7:8:110:85:39:102:32:140$2:7:8:83:91:157:75:169:123$2:32:8:168:121:170:138:153:156$2:32:7:159:149:139:176:90:179$2:7:8:110:85:164:86:166:129$2:7:8:142:160:165:147:165:121",
    );
    store.insert(
        "u0067",
        "6:7:8:74:82:50:74:24:84:24:112$6:32:8:24:112:24:134:54:134:70:112$6:32:8:70:112:76:154:38:198:16:178",
    );
    store.insert(
        "dense-grid",
        "1:0:0:20:20:180:20$1:0:0:20:45:180:45$1:0:0:20:70:180:70$1:0:0:20:95:180:95$1:0:0:20:120:180:120$1:0:0:20:145:180:145$1:0:0:20:170:180:170$1:0:0:45:15:45:185$1:0:0:100:15:100:185$1:0:0:155:15:155:185",
    );

    let m_renderer = MinchoMasterRenderer::new(m10);

    // 3. Pinched-cap fix eliminates 180-deg spikes on u002e and u309a across all 4 VF masters
    //    and static Bold, while keeping fallback_parts == 0 and exact command compatibility.
    for gname in ["u002e", "u309a"] {
        let exp = expand_glyph(&store, gname, 12);
        let mm = m_renderer.render_masters(&exp.strokes);
        assert_eq!(mm.fallback_parts, 0, "fallback_parts != 0 for {gname}");
        let def_path = &mm.paths[mm.default_index];
        for (mi, p) in mm.paths.iter().enumerate() {
            assert!(
                paths_are_compatible(def_path, p),
                "incompatible master {mi} for {gname}"
            );
            assert_eq!(
                count_acute_reversals(p),
                0,
                "acute reversal remained in {gname} master {mi}"
            );
        }
        #[cfg(feature = "optical-weights")]
        {
            let pen = moji_kage_engine::optical::Pen::parse(moji_kage_engine::optical::WEIGHTS)
                .expect("parse optical weights");
            let bold_static =
                moji_kage_engine::variable::render_mincho_bold_static(&exp.strokes, &m10, &pen);
            assert_eq!(
                count_acute_reversals(&bold_static),
                0,
                "acute reversal remained in static Bold {gname}"
            );
        }
    }

    // 4. Strict ink monotonicity Light < Regular < Medium < Bold across horizontal Kanji,
    //    general Kanji, Kana, Latin, and dense multi-stroke Kanji.
    let m_legacy = MinchoParams {
        light_horiz_protect: 0.0,
        bold_crowd_damp: 0.0,
        ..m10
    };
    let legacy_renderer = MinchoMasterRenderer::new(m_legacy);
    let ink_area = |p: &kurbo::BezPath| -> f64 { p.area().abs() };

    for gname in ["u4e00-j", "u6728-j", "u3042", "u0067", "dense-grid"] {
        let exp = expand_glyph(&store, gname, 12);
        let mm = m_renderer.render_masters(&exp.strokes);
        assert_eq!(mm.fallback_parts, 0, "fallback_parts != 0 for {gname}");
        let areas: Vec<f64> = mm.paths.iter().map(ink_area).collect();
        assert!(
            areas[0] < areas[1] && areas[1] < areas[2] && areas[2] < areas[3],
            "non-monotonic weight areas {areas:?} for {gname}"
        );
    }

    // 5. light_horiz_protect increases Light u4e00-j area vs legacy (while remaining < Regular),
    //    and bold_crowd_damp moderates dense-grid Bold area vs legacy (while remaining > Medium).
    let one_exp = expand_glyph(&store, "u4e00-j", 12);
    let one_new = m_renderer.render_masters(&one_exp.strokes);
    let one_old = legacy_renderer.render_masters(&one_exp.strokes);
    assert!(
        ink_area(&one_new.paths[0]) > ink_area(&one_old.paths[0]),
        "expected light_horiz_protect to thicken Light u4e00-j: new={}, old={}",
        ink_area(&one_new.paths[0]),
        ink_area(&one_old.paths[0])
    );
    assert!(ink_area(&one_new.paths[0]) < ink_area(&one_new.paths[1]));

    let dense_exp = expand_glyph(&store, "dense-grid", 12);
    let dense_new = m_renderer.render_masters(&dense_exp.strokes);
    let dense_old = legacy_renderer.render_masters(&dense_exp.strokes);
    assert!(
        ink_area(&dense_new.paths[3]) < ink_area(&dense_old.paths[3]),
        "expected bold_crowd_damp to moderate dense-grid Bold: new={}, old={}",
        ink_area(&dense_new.paths[3]),
        ink_area(&dense_old.paths[3])
    );
    assert!(ink_area(&dense_new.paths[3]) > ink_area(&dense_new.paths[2]));
}

#[test]
fn step3_halfwidth_kana_ornament_detection_and_ascii_guard() {
    use moji_kage_engine::GothicParams;
    use moji_kage_engine::analyze::{DensityConfig, analyze_strokes_with_topology};
    use moji_kage_format::{MemoryGlyphStore, expand_glyph};

    let mut store = MemoryGlyphStore::new();
    store.insert(
        "u30fc-var-001",
        "2:7:8:24:84:23:98:42:105$2:32:7:35:102:62:102:161:95$2:7:8:96:102:159:96:172:100$2:7:8:142:96:164:90:176:103",
    );
    store.insert(
        "u30a8",
        "2:7:8:45:54:45:66:61:73$2:32:7:55:71:70:70:135:63$2:7:8:83:71:138:64:148:66$2:7:8:128:66:139:56:152:69$2:7:8:85:72:97:73:102:86$1:32:32:100:82:100:138$99:0:0:0:42:200:242:u30fc-var-001",
    );
    store.insert(
        "u30fc",
        "2:7:8:23:77:22:100:43:104$2:7:8:23:77:25:99:43:101$2:32:8:32:101:100:100:178:100$6:7:8:146:97:164:99:169:93:177:103",
    );
    store.insert(
        "u30c1",
        "2:7:8:128:26:143:31:135:47$2:32:7:138:41:94:63:33:67$99:0:0:0:-1:200:199:u30fc-var-001$2:7:8:96:58:106:59:112:69$6:32:7:110:65:114:134:93:159:47:185$6:32:7:110:65:114:138:98:166:47:185",
    );
    store.insert(
        "u30b3",
        "2:7:8:40:50:40:63:57:71$2:32:7:48:67:64:66:144:60$2:7:8:86:67:142:61:152:64$2:7:8:134:63:149:52:159:71$1:32:32:153:68:140:142$2:7:8:36:129:36:143:53:151$2:32:7:47:148:76:146:138:142$2:7:8:92:148:139:143:150:146",
    );
    store.insert(
        "u30ed",
        "2:7:8:27:49:37:50:48:64$2:32:8:45:62:47:88:51:159$2:7:8:49:58:51:65:65:70$2:32:7:62:69:80:67:149:60$2:7:8:90:69:144:62:153:65$2:7:8:141:62:148:53:160:72$1:32:32:154:68:140:137$2:32:7:53:146:65:145:134:139$2:7:8:87:146:139:140:151:143",
    );
    store.insert("uff74", "99:0:0:-10:0:110:200:u30a8");
    store.insert("uff7a", "99:0:0:-10:0:110:200:u30b3");
    store.insert("uff9b", "99:0:0:-10:0:110:200:u30ed");

    // ASCII digits & letters that must NEVER have is_kana_ornament == true
    store.insert("u0030", "6:32:7:18:100:17:57:33:32:52:32$6:32:7:18:100:17:143:33:168:52:168$6:32:7:82:100:83:143:67:168:48:168$6:32:7:82:100:83:57:67:32:48:32$6:32:7:21:100:20:57:32:32:52:32$6:32:7:21:100:20:143:32:168:52:168$6:32:7:79:100:80:143:68:168:48:168$6:32:7:79:100:80:57:68:32:48:32");
    store.insert("u0032", "6:7:8:15:66:16:27:77:27:78:66$6:32:7:78:63:78:91:67:100:16:168$6:7:8:47:40:64:40:75:51:76:66$6:32:7:76:63:78:81:69:101:14:169$2:12:0:22:164:50:164:84:164$2:32:7:79:168:83:156:87:144$1:0:2:16:168:79:168");
    store.insert("u0033", "6:7:8:15:67:23:27:76:27:78:64$6:32:7:78:61:78:78:65:88:33:101$6:7:8:50:39:67:39:74:50:76:64$6:32:7:75:61:76:78:66:88:33:101$6:32:7:50:96:95:102:94:169:37:168$2:7:8:33:101:45:97:63:102$6:32:7:51:98:89:106:90:167:39:166$6:7:8:52:167:33:168:15:161:20:156$2:7:8:34:165:27:155:16:156");
    store.insert("u0038", "6:32:7:78:64:79:77:71:92:55:97$6:32:7:78:64:79:44:64:32:48:32$6:32:7:21:64:20:44:35:32:52:32$6:32:8:21:64:21:97:83:103:82:133$2:32:7:76:64:75:80:68:87$2:32:7:76:64:75:48:67:41$2:32:7:24:64:25:48:35:39$2:32:7:24:64:25:80:41:86$6:32:7:82:131:83:154:66:168:46:168$6:32:7:19:132:19:154:34:168:54:168$6:32:7:19:132:18:116:31:106:47:98$2:32:7:80:132:78:114:59:109$2:32:7:80:132:78:150:69:156$2:32:7:20:132:21:150:30:156$2:32:7:20:132:21:115:33:109");
    store.insert("u0041", "1:7032:32:46:31:14:168$1:7032:32:46:31:78:168$1:7032:32:50:31:82:168$1:7032:32:54:31:86:168$1:2:2:24:120:71:120$1:2:2:2:168:27:168$1:2:2:62:168:98:168");
    store.insert("u0043", "2:32:7:80:46:82:36:84:26$2:32:7:80:48:83:58:86:68$2:7:8:43:34:67:28:82:51$6:32:7:14:106:13:56:33:31:55:31$6:32:7:14:105:13:170:65:193:91:129$6:32:7:15:106:14:56:33:31:55:31$6:32:7:15:105:16:120:14:144:42:163");
    store.insert("u004f", "6:32:7:12:100:10:56:30:30:53:30$6:32:7:12:100:10:144:30:170:53:170$6:32:7:88:100:90:144:70:168:47:170$6:32:7:88:100:90:56:70:30:47:30$6:32:7:14:100:13:56:30:30:53:30$6:32:7:14:100:15:144:30:170:53:170$6:32:7:86:100:87:144:70:170:47:170$6:32:7:86:100:85:56:70:30:47:30");
    store.insert("u0063", "6:7:8:45:82:66:82:82:90:78:105$6:7:8:45:82:66:82:76:90:76:105$6:32:7:15:124:14:99:33:82:53:82$6:32:7:15:123:11:173:65:183:88:145$6:32:7:15:123:16:168:63:180:88:145");
    store.insert("u006f", "6:32:7:15:126:14:98:32:81:53:81$6:32:7:15:126:14:154:32:171:53:171$6:32:7:85:126:86:154:68:171:47:171$6:32:7:85:126:86:98:68:81:47:81$6:32:7:15:126:19:154:33:169:57:171$6:32:7:85:126:81:98:67:83:43:81");
    store.insert("u0073", "2:7032:0:40:84:61:82:73:94$2:7:8:53:83:22:84:22:103$6:32:8:22:102:20:126:76:118:78:149$2:32:7:78:146:78:168:40:168$2:7032:0:53:167:33:169:22:153$2:32:7:73:83:74:94:78:111$2:32:7:22:166:21:155:18:135");

    let cfg = DensityConfig::from_gothic(&GothicParams::default());
    for gname in ["u30a8", "u30fc-var-001", "u30c1", "uff9b", "uff7a", "uff74"] {
        let exp = expand_glyph(&store, gname, 8);
        let (analyzed, topo, _) = analyze_strokes_with_topology(&exp.strokes, &cfg);
        let orn_count = analyzed.iter().filter(|a| a.is_kana_ornament).count();
        assert!(
            orn_count >= 1,
            "expected >=1 Kana ornament in {gname}, got {orn_count} (topo={topo:?})"
        );
        if gname.starts_with("uff") {
            assert!(
                topo.is_halfwidth_kana(),
                "{gname} should classify as halfwidth Kana: {topo:?}"
            );
        }
    }

    for gname in [
        "u0030", "u0032", "u0033", "u0038", "u0063", "u006f", "u0073", "u0041", "u0043", "u004f",
    ] {
        let exp = expand_glyph(&store, gname, 8);
        let (analyzed, _, _) = analyze_strokes_with_topology(&exp.strokes, &cfg);
        let orn_count = analyzed.iter().filter(|a| a.is_kana_ornament).count();
        assert_eq!(
            orn_count, 0,
            "ASCII glyph {gname} must not trigger is_kana_ornament, got {orn_count}"
        );
    }
}

#[test]
fn gothic_v7_bunsen_omits_kana_whiskers_and_preserves_vf_compat() {
    use moji_kage_engine::variable::GothicMasterRenderer;
    use moji_kage_engine::{GothicParams, GothicRenderOptions, render_gothic_strokes};
    use moji_kage_format::{MemoryGlyphStore, expand_glyph};

    let v7_doc: serde_json::Value =
        serde_json::from_str(include_str!("../../../presets/gothic-v7-bunsen.json"))
            .expect("parse gothic-v7-bunsen.json");
    let v7: GothicParams = serde_json::from_value(v7_doc["params"].clone())
        .expect("deserialize gothic-v7-bunsen params");
    assert_eq!(v7.kana_ornament_scale, 0.0);

    let v6_doc: serde_json::Value =
        serde_json::from_str(include_str!("../../../presets/gothic-v6-bunsen.json"))
            .expect("parse gothic-v6-bunsen.json");
    let v6: GothicParams = serde_json::from_value(v6_doc["params"].clone())
        .expect("deserialize gothic-v6-bunsen params");

    let mut store = MemoryGlyphStore::new();
    store.insert(
        "u30fc-var-001",
        "2:7:8:24:84:23:98:42:105$2:32:7:35:102:62:102:161:95$2:7:8:96:102:159:96:172:100$2:7:8:142:96:164:90:176:103",
    );
    store.insert(
        "u30a8",
        "2:7:8:45:54:45:66:61:73$2:32:7:55:71:70:70:135:63$2:7:8:83:71:138:64:148:66$2:7:8:128:66:139:56:152:69$2:7:8:85:72:97:73:102:86$1:32:32:100:82:100:138$99:0:0:0:42:200:242:u30fc-var-001",
    );
    store.insert(
        "u30b3",
        "2:7:8:40:50:40:63:57:71$2:32:7:48:67:64:66:144:60$2:7:8:86:67:142:61:152:64$2:7:8:134:63:149:52:159:71$1:32:32:153:68:140:142$2:7:8:36:129:36:143:53:151$2:32:7:47:148:76:146:138:142$2:7:8:92:148:139:143:150:146",
    );
    store.insert(
        "u30ed",
        "2:7:8:27:49:37:50:48:64$2:32:8:45:62:47:88:51:159$2:7:8:49:58:51:65:65:70$2:32:7:62:69:80:67:149:60$2:7:8:90:69:144:62:153:65$2:7:8:141:62:148:53:160:72$1:32:32:154:68:140:137$2:32:7:53:146:65:145:134:139$2:7:8:87:146:139:140:151:143",
    );
    store.insert("uff7a", "99:0:0:-10:0:110:200:u30b3");
    store.insert("uff9b", "99:0:0:-10:0:110:200:u30ed");
    store.insert(
        "u3042",
        "2:7:8:39:38:44:59:74:58$2:32:8:69:58:110:54:138:40$2:7:8:73:20:86:20:89:33$2:32:8:88:26:62:125:90:154$2:7:8:108:72:121:73:121:90$2:32:8:121:88:86:164:44:163$6:32:7:44:163:18:162:26:124:68:100$6:32:7:68:100:138:70:176:128:114:174",
    );
    store.insert(
        "u304a",
        "6:7:8:25:57:29:84:67:71:101:58$2:7:8:53:27:68:26:74:41$1:32:0:71:35:71:162$6:32:8:71:157:72:165:74:171:66:176$2:32:7:68:172:62:162:37:147$2:7:8:22:135:19:149:32:154$6:32:7:29:153:55:134:91:95:130:96$6:7:8:118:96:174:90:181:157:131:160$2:32:7:133:160:108:159:96:134$2:7:8:129:42:159:45:173:71$2:32:7:172:67:153:67:140:76",
    );

    let count_subpaths = |p: &kurbo::BezPath| -> usize {
        p.elements()
            .iter()
            .filter(|e| matches!(e, kurbo::PathEl::MoveTo(_)))
            .count()
    };

    for gname in ["u30a8", "uff7a", "uff9b"] {
        let exp = expand_glyph(&store, gname, 8);
        let p6 = render_gothic_strokes(
            &exp.strokes,
            &GothicRenderOptions {
                params: v6,
                remove_overlaps: false,
                max_depth: 8,
            },
        )
        .unwrap();
        let p7 = render_gothic_strokes(
            &exp.strokes,
            &GothicRenderOptions {
                params: v7,
                remove_overlaps: false,
                max_depth: 8,
            },
        )
        .unwrap();
        assert!(
            count_subpaths(&p7) < count_subpaths(&p6),
            "gothic-v7 should omit Kana ornament subpaths on {gname}: v6={}, v7={}",
            count_subpaths(&p6),
            count_subpaths(&p7)
        );
    }

    let g_renderer = GothicMasterRenderer::new(v7);
    for gname in ["u30a8", "u3042", "u304a", "uff9b"] {
        let exp = expand_glyph(&store, gname, 8);
        let mm = g_renderer.render_masters(&exp.strokes);
        assert_eq!(mm.fallback_parts, 0, "VF fallback_parts != 0 for {gname}");
    }
}

#[test]
fn wave2_kana_brush_continuity_and_vf_compat() {
    use kurbo::{PathEl, Point, Vec2};
    use moji_kage_engine::MinchoParams;
    use moji_kage_engine::variable::{MinchoMasterRenderer, paths_are_compatible};
    use moji_kage_format::expand_glyph;

    fn count_acute_reversals(path: &kurbo::BezPath) -> usize {
        let push_dir = |v: Vec2, acute: &mut usize, prev: &mut Option<Vec2>, first: &mut Option<Vec2>| {
            let l = v.hypot();
            if l <= 1e-6 {
                return;
            }
            let d = v / l;
            if let Some(p) = *prev
                && p.dot(d) < -0.999
            {
                *acute += 1;
            }
            if first.is_none() {
                *first = Some(d);
            }
            *prev = Some(d);
        };
        let mut acute = 0usize;
        let mut in_sub = false;
        let mut sub_has_draw = false;
        let mut sub_start = Point::ZERO;
        let mut cur = Point::ZERO;
        let mut first_dir: Option<Vec2> = None;
        let mut prev_dir: Option<Vec2> = None;
        for el in path.elements() {
            match *el {
                PathEl::MoveTo(p) => {
                    in_sub = true;
                    sub_has_draw = false;
                    sub_start = p;
                    cur = p;
                    first_dir = None;
                    prev_dir = None;
                }
                PathEl::LineTo(p) => {
                    sub_has_draw = true;
                    push_dir(p - cur, &mut acute, &mut prev_dir, &mut first_dir);
                    cur = p;
                }
                PathEl::QuadTo(c, p) => {
                    sub_has_draw = true;
                    let d0 = if (c - cur).hypot() > 1e-6 { c - cur } else { p - cur };
                    let d1 = if (p - c).hypot() > 1e-6 { p - c } else { p - cur };
                    push_dir(d0, &mut acute, &mut prev_dir, &mut first_dir);
                    if (d1 - d0).hypot() > 1e-6 {
                        push_dir(d1, &mut acute, &mut prev_dir, &mut first_dir);
                    }
                    cur = p;
                }
                PathEl::CurveTo(c1, c2, p) => {
                    sub_has_draw = true;
                    let d0 = if (c1 - cur).hypot() > 1e-6 {
                        c1 - cur
                    } else if (c2 - cur).hypot() > 1e-6 {
                        c2 - cur
                    } else {
                        p - cur
                    };
                    let d1 = if (p - c2).hypot() > 1e-6 {
                        p - c2
                    } else if (p - c1).hypot() > 1e-6 {
                        p - c1
                    } else {
                        p - cur
                    };
                    push_dir(d0, &mut acute, &mut prev_dir, &mut first_dir);
                    if (d1 - d0).hypot() > 1e-6 {
                        push_dir(d1, &mut acute, &mut prev_dir, &mut first_dir);
                    }
                    cur = p;
                }
                PathEl::ClosePath => {
                    if in_sub && sub_has_draw {
                        if (sub_start - cur).hypot() > 1e-6 {
                            push_dir(sub_start - cur, &mut acute, &mut prev_dir, &mut first_dir);
                        }
                        if let (Some(p), Some(f)) = (prev_dir, first_dir)
                            && p.dot(f) < -0.999
                        {
                            acute += 1;
                        }
                    }
                    in_sub = false;
                    sub_has_draw = false;
                }
            }
        }
        acute
    }

    // 1. Neutral defaults preserve v6 / legacy behavior.
    let def = MinchoParams::default();
    assert_eq!(def.kana_chain_smooth, 0.0);
    assert_eq!(def.kana_curvature_thin, 0.0);
    assert_eq!(def.kana_dense_damp, 0.0);

    // 2. mincho-v10-bunsen enables Wave 2 Kana continuity & dense damping.
    let m10_json: serde_json::Value =
        serde_json::from_str(include_str!("../../../presets/mincho-v10-bunsen.json"))
            .expect("parse mincho-v10-bunsen.json");
    let m10: MinchoParams = serde_json::from_value(m10_json["params"].clone())
        .expect("deserialize mincho-v10-bunsen params");
    assert!(m10.kana_chain_smooth > 0.0);
    assert_eq!(m10.kana_curvature_thin, 0.0);
    assert!(m10.kana_dense_damp > 0.0);

    // 3. Chained Hentaigana (2:7:8 -> 2:32:7), u3059 (す), and u30f0 (ヰ) render cleanly
    //    with zero acute reversals and 100% VF master compatibility.
    let mut store = sample_store();
    store.insert(
        "hentai-chain",
        "2:7:8:29:28:53:43:83:28$6:7:8:82:30:68:17:66:22:67:88$2:7:8:43:77:57:87:68:87$2:7:8:71:53:49:55:35:72$2:7:8:56:86:40:74:36:69$2:7:8:35:67:57:49:79:51$2:7:8:50:99:65:72:77:49$6:7:8:51:95:46:117:75:115:73:149$2:7:8:40:175:66:185:74:141$2:7:8:119:48:37:155:34:173$2:7:8:50:178:38:174:33:169$2:7:8:116:51:132:35:145:45$2:7:8:129:86:149:53:141:41$2:7:8:137:72:123:98:141:107$2:7:8:120:148:152:112:137:105$2:7:8:126:140:101:173:171:169",
    );
    store.insert(
        "u3059",
        "2:7:8:21:52:24:68:42:73$2:32:7:35:72:58:69:147:58$2:7:8:71:65:167:55:179:59$2:7:8:90:22:108:22:119:35$6:32:8:114:31:112:99:120:126:100:135$6:32:7:101:135:76:141:69:106:85:93$6:7:8:80:97:102:81:114:91:118:121$6:32:7:118:119:121:156:101:175:73:187$2:7:8:142:56:166:50:178:60",
    );
    store.insert(
        "u30f0",
        "2:7:8:43:54:42:65:61:72$2:32:7:53:69:73:69:149:62$2:7:8:99:69:147:63:157:67$2:7:8:144:63:151:58:161:70$2:7:8:54:81:67:81:73:94$1:32:32:70:89:70:119$2:7:8:24:106:23:120:42:127$2:32:7:35:124:62:124:161:117$2:7:8:96:124:159:118:172:122$2:7:8:155:118:164:112:176:125$2:7:8:100:23:111:23:121:38$2:32:8:117:30:117:80:117:179",
    );

    let m_renderer = MinchoMasterRenderer::new(m10);
    for gname in ["hentai-chain", "u3059", "u30f0"] {
        let exp = expand_glyph(&store, gname, 12);
        let mm = m_renderer.render_masters(&exp.strokes);
        assert_eq!(mm.fallback_parts, 0, "fallback_parts != 0 for {gname}");
        let def_path = &mm.paths[mm.default_index];
        for (mi, p) in mm.paths.iter().enumerate() {
            assert!(
                paths_are_compatible(def_path, p),
                "incompatible master {mi} for {gname}"
            );
            assert_eq!(
                count_acute_reversals(p),
                0,
                "acute reversal in {gname} master {mi}"
            );
        }
    }

    // Also verify optional curvature thinning keeps VF master compatibility on u3059.
    let m_curv = MinchoParams {
        kana_curvature_thin: 0.2,
        ..m10
    };
    let exp_su = expand_glyph(&store, "u3059", 12);
    let mm_curv = MinchoMasterRenderer::new(m_curv).render_masters(&exp_su.strokes);
    assert_eq!(mm_curv.fallback_parts, 0, "fallback_parts != 0 for curvature-thinned u3059");
    let def_curv = &mm_curv.paths[mm_curv.default_index];
    for (mi, p) in mm_curv.paths.iter().enumerate() {
        assert!(
            paths_are_compatible(def_curv, p),
            "incompatible curvature-thinned master {mi} for u3059"
        );
    }
}
