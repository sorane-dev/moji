use burn::module::Module;
use burn::optim::{AdamWConfig, GradientsParams};
use burn::prelude::Device;
use moji_glyph_io::{ScriptHint, build_target_glyph, parse_glyphwiki_reader};
use moji_kage_ai::neural::dataset::{
    build_multi_script_samples, collate_stroke_batch, make_contrastive_views,
};
use moji_kage_ai::neural::{
    GlyphEncoderNet, KageStrokeNet, features_to_tensor, load_module_bpk, nt_xent_loss,
    save_module_bpk,
};
use moji_kage_ai::{
    GlyphIndex, HybridKageDeriver, OptimizeConfig, evaluate_kage, optimize_kage,
    trace_target_to_kage,
};
use moji_kage_engine::{FontStyle, StyleParams, raster::rasterize_doc_glyph as rasterize_glyph};
use moji_kage_format::MemoryGlyphStore as MemoryComponentStore;
use moji_kage_format::doc::{
    KageEntry, KageStroke, Point, StrokeKind, parse_kage_doc as parse_kage,
};

fn mini_gw_dump() -> &'static str {
    "\
                                  name                                  | related | data
------------------------------------------------------------------------+---------+-----
 u4e00                                                                  | u4e00   | 1:0:0:18:100:182:100
 u5341                                                                  | u5341   | 1:0:0:20:100:180:100$1:0:0:100:20:100:180
 u6728-01                                                               | u6728   | 1:0:0:16:66:90:66$1:0:0:56:16:56:184$2:0:7:56:66:38:116:16:152$2:7:8:58:84:74:102:88:124
 u53e3-02                                                               | u53e3   | 1:12:13:104:42:104:156$1:2:2:104:42:182:42$1:22:23:182:42:182:156$1:2:2:104:156:182:156
 u674f-var                                                              | u3013   | 99:0:0:0:0:200:200:u6728-01$99:0:0:0:0:200:200:u53e3-02
 u3064                                                                  | u3064   | 6:7:8:28:78:150:42:168:122:72:154
"
}

#[test]
fn burn_encoder_and_stroke_net_train_and_roundtrip_bpk() {
    let ds = parse_glyphwiki_reader(mini_gw_dump().as_bytes()).unwrap();
    let samples = build_multi_script_samples(&ds, 16, true);
    assert!(!samples.is_empty());

    let device = Device::flex();
    device.seed(7);
    let ad = device.clone().autodiff();

    // 1. GlyphEncoderNet gradient & loss drop + Burnpack round-trip
    let mut enc = GlyphEncoderNet::new(&ad);
    let mut enc_opt = AdamWConfig::new().init();
    let names = vec![
        "u5341".to_string(),
        "u3064".to_string(),
        "u6728-01".to_string(),
    ];
    let mut enc_losses = Vec::new();
    for step in 0..6 {
        let (va, vb) = make_contrastive_views(&ds, &names, &ad, step);
        let z1 = enc.forward(va);
        let z2 = enc.forward(vb);
        let loss = nt_xent_loss(z1, z2, 0.2);
        let lv = loss.clone().into_scalar::<f32>();
        assert!(lv.is_finite(), "encoder loss non-finite at step {step}");
        enc_losses.push(lv);
        let grads = GradientsParams::from_grads(loss.backward(), &enc);
        enc = enc_opt.step(2e-3, enc, grads);
    }
    assert!(
        enc_losses.last().unwrap() < enc_losses.first().unwrap(),
        "encoder loss did not decrease: {enc_losses:?}"
    );

    let tmp_dir = std::env::temp_dir().join("moji_ai_test_bpk");
    let _ = std::fs::create_dir_all(&tmp_dir);
    let enc_path = tmp_dir.join("enc.bpk");
    let enc_valid = enc.valid();
    let emb_before = enc_valid.embed_to_vec(features_to_tensor(&samples[0].features, &device));
    save_module_bpk(&enc_valid, &enc_path).expect("save enc bpk");
    let mut enc_loaded = GlyphEncoderNet::new(&device);
    load_module_bpk(&mut enc_loaded, &enc_path).expect("load enc bpk");
    let emb_after = enc_loaded.embed_to_vec(features_to_tensor(&samples[0].features, &device));
    assert_eq!(emb_before.len(), 128);
    let max_diff = emb_before
        .iter()
        .zip(emb_after.iter())
        .map(|(a, b)| (a - b).abs())
        .fold(0.0f32, f32::max);
    assert!(max_diff < 1e-5, "encoder bpk roundtrip diff={max_diff}");

    // 2. KageStrokeNet gradient & loss drop + Burnpack round-trip + decode_kage
    let mut snet = KageStrokeNet::new(&ad);
    let mut s_opt = AdamWConfig::new().init();
    let refs: Vec<_> = samples.iter().collect();
    let mut s_losses = Vec::new();
    for step in 0..8 {
        let batch = collate_stroke_batch(&refs, &ad);
        let loss = snet.forward_loss(batch);
        let lv = loss.clone().into_scalar::<f32>();
        assert!(lv.is_finite(), "stroke net loss non-finite at step {step}");
        s_losses.push(lv);
        let grads = GradientsParams::from_grads(loss.backward(), &snet);
        snet = s_opt.step(2e-3, snet, grads);
    }
    assert!(
        s_losses.last().unwrap() < s_losses.first().unwrap(),
        "stroke net loss did not decrease: {s_losses:?}"
    );

    let s_path = tmp_dir.join("stroke.bpk");
    let s_valid = snet.valid();
    save_module_bpk(&s_valid, &s_path).expect("save stroke bpk");
    let mut s_loaded = KageStrokeNet::new(&device);
    load_module_bpk(&mut s_loaded, &s_path).expect("load stroke bpk");
    let decoded = s_loaded.decode_kage(&samples[0].features, 10);
    assert!(!decoded.entries.is_empty());
}

#[test]
fn skeleton_tracer_and_optimizer_handle_kanji_kana_and_kuzushiji() {
    let store = MemoryComponentStore::new();

    // 1. Kanji cross
    let kanji = parse_kage("1:0:0:22:95:178:95$1:0:0:100:22:100:178").unwrap();
    let k_mask = rasterize_glyph(&kanji, &store, StyleParams::mincho(), 128);
    let k_target = build_target_glyph("cross", k_mask, ScriptHint::Kanji, 0.0, 1, false);
    let traced_k = trace_target_to_kage(&k_target);
    assert!(!traced_k.entries.is_empty());
    let (opt_k, rep_k) = optimize_kage(&k_target, &traced_k, &store, &OptimizeConfig::default());
    assert!(!opt_k.entries.is_empty());
    assert!(rep_k.iou > 0.55, "kanji traced iou={}", rep_k.iou);

    // 2. Kana sweeping curve
    let kana = parse_kage("6:7:8:28:78:150:42:168:122:72:154").unwrap();
    let kana_mask = rasterize_glyph(&kana, &store, StyleParams::mincho(), 128);
    let kana_target = build_target_glyph("tsu", kana_mask, ScriptHint::Kana, 1.0, 1, false);
    let traced_kana = trace_target_to_kage(&kana_target);
    let (_opt_kana, rep_kana) = optimize_kage(
        &kana_target,
        &traced_kana,
        &store,
        &OptimizeConfig::default(),
    );
    assert!(rep_kana.iou > 0.55, "kana traced iou={}", rep_kana.iou);

    // 3. Perturbed coordinates recover via optimizer
    let perturbed = parse_kage("1:0:0:32:108:165:108$1:0:0:88:30:88:165").unwrap();
    let rep_before = evaluate_kage(&k_target, &perturbed, &store, FontStyle::Mincho);
    let (_fixed, rep_after) =
        optimize_kage(&k_target, &perturbed, &store, &OptimizeConfig::default());
    assert!(
        rep_after.iou > rep_before.iou + 0.15,
        "optimizer did not recover: before={} after={}",
        rep_before.iou,
        rep_after.iou
    );
}

#[test]
fn hybrid_deriver_produces_ranked_candidates() {
    let ds = parse_glyphwiki_reader(mini_gw_dump().as_bytes()).unwrap();
    let index = GlyphIndex::build_from_dataset(&ds, None, true);
    assert!(!index.entries.is_empty());

    // Target is a slightly shifted variant of u674f-var (木+口)
    let target_glyph =
        parse_kage("99:0:0:6:4:194:196:u6728-01$99:0:0:6:4:194:196:u53e3-02").unwrap();
    let mask = rasterize_glyph(&target_glyph, &ds.store, StyleParams::mincho(), 128);
    let target = build_target_glyph("test-gj", mask, ScriptHint::Kanji, 0.2, 2, false);

    let deriver = HybridKageDeriver::new(&index, &ds.store, FontStyle::Mincho);
    let res = deriver.derive(&target, 3);
    assert!(
        res.best.quality.iou > 0.70,
        "expected strong IoU on component variant, got {}",
        res.best.quality.iou
    );
}

#[test]
fn phase1_pruning_and_structural_scoring_suppress_fragmentation() {
    let store = MemoryComponentStore::new();

    // 1. Tracing + optimizing a 5-stroke kanji should stay compact and preserve strong IoU
    let kanji = parse_kage(
        "1:0:0:28:68:172:68$1:0:0:100:22:100:182$2:0:7:100:68:68:124:26:162$2:7:8:100:68:132:124:174:162$1:0:0:60:136:140:136",
    )
    .unwrap();
    let k_mask = rasterize_glyph(&kanji, &store, StyleParams::mincho(), 128);
    let target = build_target_glyph("ben", k_mask, ScriptHint::Kanji, 0.25, 1, false);
    let traced = trace_target_to_kage(&target);
    let (opt, rep) = optimize_kage(&target, &traced, &store, &OptimizeConfig::default());
    assert!(
        rep.stroke_count <= 25,
        "expected compact stroke count <= 25, got {} (entries={})",
        rep.stroke_count,
        opt.entries.len()
    );
    assert!(
        rep.tiny_stroke_count <= 2,
        "expected <= 2 tiny strokes, got {}",
        rep.tiny_stroke_count
    );
    assert!(rep.iou > 0.60, "expected iou > 0.60, got {}", rep.iou);

    // 2. Structural scoring penalizes redundant tiny fragments on an identical cross
    let cross = parse_kage("1:0:0:22:95:178:95$1:0:0:100:22:100:178").unwrap();
    let cross_mask = rasterize_glyph(&cross, &store, StyleParams::mincho(), 128);
    let cross_target =
        build_target_glyph("cross-clean", cross_mask, ScriptHint::Kanji, 0.0, 1, false);
    let mut polluted = cross.clone();
    for i in 0..25 {
        let x = 26.0 + (i % 15) as f32 * 9.0;
        let y = if i < 15 {
            95.0
        } else {
            26.0 + (i - 15) as f32 * 14.0
        };
        let tiny = KageStroke::new(
            StrokeKind::Straight,
            0,
            0,
            vec![Point::new(x, y), Point::new(x + 3.0, y)],
        );
        polluted.entries.push(KageEntry::Stroke(tiny));
    }
    let rep_clean = evaluate_kage(&cross_target, &cross, &store, FontStyle::Mincho);
    let rep_polluted = evaluate_kage(&cross_target, &polluted, &store, FontStyle::Mincho);
    assert!(
        rep_clean.structural_score > rep_polluted.structural_score + 0.2,
        "clean structural {} vs polluted {}",
        rep_clean.structural_score,
        rep_polluted.structural_score
    );
    assert!(
        rep_clean.composite_score > rep_polluted.composite_score,
        "clean composite {} vs polluted {}",
        rep_clean.composite_score,
        rep_polluted.composite_score
    );

    // 3. Phase C pruning must preserve valid multi-stroke kanji without boiling-frog erosion
    let (_kept_kanji, kept_rep) =
        optimize_kage(&target, &kanji, &store, &OptimizeConfig::default());
    assert!(
        kept_rep.stroke_count >= 5 && kept_rep.iou > 0.90,
        "pruning eroded valid strokes: stroke_count={} iou={}",
        kept_rep.stroke_count,
        kept_rep.iou
    );
}

#[test]
fn classify_glyphwiki_name_distinguishes_radicals_bmp_and_ext_f() {
    assert_eq!(
        moji_kage_ai::classify_glyphwiki_name("u2e80"),
        Some((moji_kage_ai::GlyphCategory::Component("-rad".into()), 0))
    );
    assert_eq!(
        moji_kage_ai::classify_glyphwiki_name("u6728-01"),
        Some((moji_kage_ai::GlyphCategory::Component("-01".into()), 0))
    );
    assert_eq!(
        moji_kage_ai::classify_glyphwiki_name("u6728"),
        Some((moji_kage_ai::GlyphCategory::WholeKanji, 1))
    );
    assert_eq!(
        moji_kage_ai::classify_glyphwiki_name("u2e24d"),
        Some((moji_kage_ai::GlyphCategory::WholeKanji, 3))
    );
    assert_eq!(
        moji_kage_ai::classify_glyphwiki_name("u3042"),
        Some((moji_kage_ai::GlyphCategory::Kana, 1))
    );
    assert_eq!(
        moji_kage_ai::classify_glyphwiki_name("u30af8"),
        Some((moji_kage_ai::GlyphCategory::WholeKanji, 3))
    );
    assert_eq!(
        moji_kage_ai::classify_glyphwiki_name("koseki-000100"),
        Some((moji_kage_ai::GlyphCategory::WholeKanji, 2))
    );
    assert_eq!(
        moji_kage_ai::classify_glyphwiki_name("juki-0001"),
        Some((moji_kage_ai::GlyphCategory::WholeKanji, 2))
    );
    assert_eq!(
        moji_kage_ai::classify_glyphwiki_name("toki-0001"),
        Some((moji_kage_ai::GlyphCategory::WholeKanji, 2))
    );
    assert_eq!(
        moji_kage_ai::classify_glyphwiki_name("jmj-000100"),
        Some((moji_kage_ai::GlyphCategory::MjExisting, 2))
    );
    assert_eq!(
        moji_kage_ai::classify_glyphwiki_name("u2ff0-u6728-u6728"),
        Some((moji_kage_ai::GlyphCategory::WholeKanji, 3))
    );
}

#[test]
fn unwrap_and_component_preserving_surgery_retains_matching_radicals() {
    let mut dump = mini_gw_dump().to_string();
    dump.push_str(" u674f-alias                                                             | u674f   | 99:0:0:0:0:200:200:u674f-var\n");
    let ds = parse_glyphwiki_reader(dump.as_bytes()).unwrap();
    let index = GlyphIndex::build_from_dataset(&ds, None, true);

    let alias_g = parse_kage("99:0:0:0:0:200:200:u674f-alias").unwrap();
    let unwrapped = moji_kage_ai::strategies::unwrap_component_aliases(&alias_g, &ds.store);
    assert_eq!(unwrapped.component_count(), 2);

    // Target shares u6728-01 left radical but replaces right u53e3-02 with horizontal+vertical strokes
    let target_g =
        parse_kage("99:0:0:0:0:200:200:u6728-01$1:0:0:104:42:184:42$1:0:0:144:42:144:162").unwrap();
    let mask = rasterize_glyph(&target_g, &ds.store, StyleParams::mincho(), 128);
    let target = build_target_glyph("test-partsurg", mask, ScriptHint::Kanji, 0.25, 2, false);

    let deriver = HybridKageDeriver::new(&index, &ds.store, FontStyle::Mincho);
    let res = deriver.derive(&target, 5);
    assert!(
        res.best.quality.component_count >= 1,
        "expected preserved 99: component in best candidate, got strat={:?} ref={:?} kage={}",
        res.best.strategy,
        res.best.source_reference,
        res.best.kage
    );
    assert!(
        res.best.quality.iou > 0.75,
        "expected high IoU > 0.75, got {}",
        res.best.quality.iou
    );
}

#[test]
fn effective_script_hint_detects_cursive_pua() {
    let store = MemoryComponentStore::new();
    let kana_like = parse_kage("6:7:8:40:40:150:40:50:150:155:155").unwrap();
    let mask = rasterize_glyph(&kana_like, &store, StyleParams::mincho(), 128);
    let pua_target = build_target_glyph(
        "GJ-pua-cursive",
        mask.clone(),
        ScriptHint::Kanji,
        0.94,
        4,
        false,
    );
    assert_eq!(
        moji_kage_ai::effective_script_hint(&pua_target),
        ScriptHint::Kana
    );

    let dense_kanji = build_target_glyph("kanji-dense", mask, ScriptHint::Kanji, 0.55, 8, false);
    assert_eq!(
        moji_kage_ai::effective_script_hint(&dense_kanji),
        ScriptHint::Kanji
    );
}

#[test]
fn quantize_unit_emb_and_embed_batch_are_consistent() {
    let store = MemoryComponentStore::new();
    let g1 = parse_kage("1:0:0:20:100:180:100").unwrap();
    let g2 = parse_kage("1:0:0:100:20:100:180").unwrap();
    let m1 = rasterize_glyph(&g1, &store, StyleParams::mincho(), 128);
    let m2 = rasterize_glyph(&g2, &store, StyleParams::mincho(), 128);
    let t1 = build_target_glyph("g1", m1, ScriptHint::Kanji, 0.0, 1, false);
    let t2 = build_target_glyph("g2", m2, ScriptHint::Kanji, 0.0, 1, false);

    let dev = Device::flex();
    dev.seed(11);
    let enc = GlyphEncoderNet::new(&dev);
    let embs = enc.embed_batch(moji_kage_ai::neural::batch_features_to_tensor(
        &[&t1.features_64, &t2.features_64],
        &dev,
    ));
    assert_eq!(embs.len(), 2);
    assert_eq!(embs[0].len(), 128);
    let norm0: f32 = embs[0].iter().map(|v| v * v).sum::<f32>().sqrt();
    assert!((norm0 - 1.0).abs() < 1e-3, "norm={norm0}");
    let q0 = moji_kage_ai::quantize_unit_emb(&embs[0]);
    assert_eq!(q0.len(), 128);
    let approx_dot: f32 = embs[0]
        .iter()
        .zip(&q0)
        .map(|(&a, &b)| a * (b as f32 / 127.0))
        .sum();
    assert!(approx_dot > 0.99, "quantized dot={approx_dot}");
}

#[test]
fn fit_component_box_compensates_internal_margins() {
    // Component occupying [25..175, 20..180] in 200x200 mapped into left column [12..92, 16..184]
    let comp_bbox = [25.0, 20.0, 175.0, 180.0];
    let target_box = [12.0, 16.0, 92.0, 184.0];
    let fitted = moji_kage_ai::fit_component_box_to_region(comp_bbox, target_box);
    let sx = (fitted[2] - fitted[0]) / 200.0;
    let sy = (fitted[3] - fitted[1]) / 200.0;
    let mapped_x1 = fitted[0] + comp_bbox[0] * sx;
    let mapped_y1 = fitted[1] + comp_bbox[1] * sy;
    let mapped_x2 = fitted[0] + comp_bbox[2] * sx;
    let mapped_y2 = fitted[1] + comp_bbox[3] * sy;
    assert!(
        (mapped_x1 - target_box[0]).abs() < 1.5,
        "mapped_x1={mapped_x1}"
    );
    assert!(
        (mapped_y1 - target_box[1]).abs() < 1.5,
        "mapped_y1={mapped_y1}"
    );
    assert!(
        (mapped_x2 - target_box[2]).abs() < 1.5,
        "mapped_x2={mapped_x2}"
    );
    assert!(
        (mapped_y2 - target_box[3]).abs() < 1.5,
        "mapped_y2={mapped_y2}"
    );
}

#[test]
fn derive_skeleton_candidates_returns_ranked_wasm_candidates() {
    let store = MemoryComponentStore::new();
    let pua_curve = parse_kage("6:7:8:36:40:155:42:48:145:162:156").unwrap();
    let mask = rasterize_glyph(&pua_curve, &store, StyleParams::mincho(), 128);
    let target = build_target_glyph("GJ-wasm-pua", mask, ScriptHint::Kanji, 0.94, 1, false);
    let cands = moji_kage_ai::derive_skeleton_candidates(&target, &store, FontStyle::Mincho);
    assert!(!cands.is_empty());
    assert!(cands[0].2.iou > 0.65, "iou={}", cands[0].2.iou);
    for w in cands.windows(2) {
        assert!(w[0].2.composite_score >= w[1].2.composite_score - 1e-6);
    }
}

#[test]
fn priority_approved_samples_are_retained_in_stroke_dataset() {
    let mut dump = mini_gw_dump().to_string();
    dump.push_str(" jgj-000557                                                             | u3013   | 1:0:0:30:90:170:90$1:0:0:100:30:100:170\n");
    let ds = parse_glyphwiki_reader(dump.as_bytes()).unwrap();
    let samples = moji_kage_ai::neural::dataset::build_multi_script_samples_with_priority(
        &ds,
        8,
        false,
        &["jgj-000557".to_string()],
    );
    let hit_cnt = samples.iter().filter(|s| s.name == "jgj-000557").count();
    assert!(
        hit_cnt >= 2,
        "expected priority copies in dataset, got {hit_cnt}"
    );
}

#[test]
fn refine_connected_endpoints_suppresses_interior_uroko_in_box() {
    let mut strokes = vec![
        // Top, middle, bottom horizontal bars initially with open 0:0 endpoints
        KageStroke::new(
            StrokeKind::Straight,
            0,
            0,
            vec![Point::new(40.0, 40.0), Point::new(160.0, 40.0)],
        ),
        KageStroke::new(
            StrokeKind::Straight,
            0,
            0,
            vec![Point::new(40.0, 100.0), Point::new(160.0, 100.0)],
        ),
        KageStroke::new(
            StrokeKind::Straight,
            0,
            0,
            vec![Point::new(40.0, 160.0), Point::new(160.0, 160.0)],
        ),
        // Left, middle, right verticals
        KageStroke::new(
            StrokeKind::Straight,
            0,
            0,
            vec![Point::new(40.0, 40.0), Point::new(40.0, 160.0)],
        ),
        KageStroke::new(
            StrokeKind::Straight,
            0,
            0,
            vec![Point::new(100.0, 40.0), Point::new(100.0, 160.0)],
        ),
        KageStroke::new(
            StrokeKind::Straight,
            0,
            0,
            vec![Point::new(160.0, 40.0), Point::new(160.0, 160.0)],
        ),
        // Unconnected stroke below should keep 0:0
        KageStroke::new(
            StrokeKind::Straight,
            0,
            0,
            vec![Point::new(20.0, 186.0), Point::new(180.0, 186.0)],
        ),
    ];
    moji_kage_ai::refine_connected_endpoints(&mut strokes);

    assert_eq!((strokes[0].head, strokes[0].tail), (2, 2));
    assert_eq!((strokes[1].head, strokes[1].tail), (2, 2));
    assert_eq!((strokes[2].head, strokes[2].tail), (2, 2));
    assert_eq!((strokes[3].head, strokes[3].tail), (12, 13));
    assert_eq!((strokes[4].head, strokes[4].tail), (2, 2));
    assert_eq!((strokes[5].head, strokes[5].tail), (22, 23));
    assert_eq!((strokes[6].head, strokes[6].tail), (0, 0));
}

#[test]
fn polish_final_mincho_v2_trims_spurious_extra_stroke_and_is_monotonic() {
    let store = MemoryComponentStore::new();
    let clean = parse_kage("1:0:0:24:100:176:100$1:0:0:100:24:100:176").unwrap();
    let mask = rasterize_glyph(&clean, &store, StyleParams::mincho(), 128);
    let target = build_target_glyph("cross-v2pol", mask, ScriptHint::Kanji, 0.0, 2, false);

    // Overshoot right tip slightly + add spurious off-target bar
    let noisy = parse_kage("1:0:0:24:100:192:100$1:0:0:100:24:100:176$1:0:0:20:30:92:30").unwrap();
    let orig_rep = evaluate_kage(&target, &noisy, &store, FontStyle::Mincho);
    let (polished, pol_rep) =
        moji_kage_ai::polish_final_mincho_v2(&target, &noisy, &store, FontStyle::Mincho);

    assert_eq!(
        polished.entries.len(),
        2,
        "expected spurious stroke pruned: {}",
        polished.to_kage_string()
    );
    assert!(pol_rep.composite_score >= orig_rep.composite_score);
    assert!(
        pol_rep.iou > orig_rep.iou + 0.05,
        "iou {} -> {}",
        orig_rep.iou,
        pol_rep.iou
    );
    assert!(
        pol_rep.max_extra_blob < orig_rep.max_extra_blob,
        "extra blob {} -> {}",
        orig_rep.max_extra_blob,
        pol_rep.max_extra_blob
    );
}

#[test]
fn polish_final_mincho_v2_prunes_mutually_masking_duplicate_extra_strokes() {
    let store = MemoryComponentStore::new();
    let clean = parse_kage("1:0:0:24:100:176:100$1:0:0:100:24:100:176").unwrap();
    let mask = rasterize_glyph(&clean, &store, StyleParams::mincho(), 128);
    let target = build_target_glyph("cross-dup-pair", mask, ScriptHint::Kanji, 0.0, 2, false);

    // Two overlapping off-target strokes mask each other against single-stroke removal
    let noisy =
        parse_kage("1:0:0:24:100:176:100$1:0:0:100:24:100:176$1:0:0:20:30:95:30$1:0:0:22:31:93:31")
            .unwrap();
    let orig_rep = evaluate_kage(&target, &noisy, &store, FontStyle::Mincho);
    let (polished, pol_rep) =
        moji_kage_ai::polish_final_mincho_v2(&target, &noisy, &store, FontStyle::Mincho);

    assert_eq!(
        polished.entries.len(),
        2,
        "expected both masking duplicate off-target strokes removed: {}",
        polished.to_kage_string()
    );
    assert_eq!(pol_rep.status, moji_kage_ai::TriageStatus::HighConfidence);
    assert!(pol_rep.max_extra_blob <= 18);
    assert!(pol_rep.iou > orig_rep.iou + 0.05);
}

#[test]
fn polish_final_mincho_v2_patches_concentrated_missing_blob() {
    let store = MemoryComponentStore::new();
    let clean =
        parse_kage("1:0:0:24:100:176:100$1:0:0:100:24:100:176$1:0:0:118:145:178:145").unwrap();
    let mask = rasterize_glyph(&clean, &store, StyleParams::mincho(), 128);
    let target = build_target_glyph("cross-patch-miss", mask, ScriptHint::Kanji, 0.0, 3, false);

    let missing_bar = parse_kage("1:0:0:24:100:176:100$1:0:0:100:24:100:176").unwrap();
    let orig_rep = evaluate_kage(&target, &missing_bar, &store, FontStyle::Mincho);
    assert!(
        orig_rep.max_missing_blob > 18,
        "test setup must start with >18 missing blob, got {}",
        orig_rep.max_missing_blob
    );

    let (polished, pol_rep) =
        moji_kage_ai::polish_final_mincho_v2(&target, &missing_bar, &store, FontStyle::Mincho);
    assert!(
        pol_rep.max_missing_blob <= 18,
        "expected missing blob <= 18 after patching, got {} (kage={})",
        pol_rep.max_missing_blob,
        polished.to_kage_string()
    );
    assert!(
        pol_rep.iou > orig_rep.iou + 0.05,
        "expected iou gain > 0.05 ({} -> {})",
        orig_rep.iou,
        pol_rep.iou
    );
}

#[test]
fn polish_ornaments_unlocks_paired_thin_curve_from_open_endpoints() {
    let store = MemoryComponentStore::new();
    let target_kage = parse_kage("106:7:8:40:35:140:40:60:145:160:155").unwrap();
    let mask = rasterize_glyph(&target_kage, &store, StyleParams::mincho(), 128);
    let target = build_target_glyph("kana-paired-slim", mask, ScriptHint::Kana, 0.95, 1, false);

    let open_init = parse_kage("6:0:0:40:35:140:40:60:145:160:155").unwrap();
    let orig_rep = evaluate_kage(&target, &open_init, &store, FontStyle::Mincho);
    let (polished, pol_rep) =
        moji_kage_ai::polish_final_mincho_v2(&target, &open_init, &store, FontStyle::Mincho);

    let KageEntry::Stroke(ps) = &polished.entries[0] else {
        panic!("expected single stroke");
    };
    assert!(
        ps.head == 7 || ps.tail == 7 || ps.tail == 8 || ps.narrow,
        "expected slimmed paired ornament or narrow stroke, got {}",
        polished.to_kage_string()
    );
    assert!(
        pol_rep.iou > orig_rep.iou + 0.05,
        "expected iou improvement > 0.05 ({} -> {}, kage={})",
        orig_rep.iou,
        pol_rep.iou,
        polished.to_kage_string()
    );
}

#[test]
fn glyph_index_search_union_matches_separate_searches() {
    let ds = parse_glyphwiki_reader(mini_gw_dump().as_bytes()).unwrap();
    let mut index = GlyphIndex::build_from_dataset(&ds, None, true);
    for (i, entry) in index.entries.iter_mut().enumerate() {
        let mut emb = vec![0.0f32; 128];
        emb[i % 128] = 1.0;
        entry.neural_emb_i8 = Some(moji_kage_ai::quantize_unit_emb(&emb));
    }
    let query_glyph = parse_kage("1:0:0:20:100:180:100$1:0:0:100:20:100:180").unwrap();
    let mask = rasterize_glyph(&query_glyph, &ds.store, StyleParams::mincho(), 128);
    let target = build_target_glyph("q", mask, ScriptHint::Kanji, 0.2, 2, false);

    let mut q_neural = vec![0.0f32; 128];
    if !index.entries.is_empty() {
        q_neural[(index.entries.len() - 1) % 128] = 1.0;
    }

    let mut expected = index.search_by_features(&target.features_64, None, 3, false);
    let mut seen: std::collections::HashSet<usize> = expected.iter().map(|h| h.index).collect();
    for h in index.search_by_features(&target.features_64, Some(&q_neural), 2, false) {
        if seen.insert(h.index) {
            expected.push(h);
        }
    }

    let actual = index.search_union_by_features(&target.features_64, Some(&q_neural), 3, 2);
    let exp_idx: Vec<usize> = expected.iter().map(|h| h.index).collect();
    let act_idx: Vec<usize> = actual.iter().map(|h| h.index).collect();
    assert_eq!(act_idx, exp_idx);

    let raw_only = index.search_union_by_features(&target.features_64, None, 3, 2);
    let exp_raw: Vec<usize> = index
        .search_by_features(&target.features_64, None, 3, false)
        .iter()
        .map(|h| h.index)
        .collect();
    let act_raw: Vec<usize> = raw_only.iter().map(|h| h.index).collect();
    assert_eq!(act_raw, exp_raw);
}
