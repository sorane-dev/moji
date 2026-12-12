use burn::module::Module;
use burn::optim::{AdamWConfig, GradientsParams};
use burn::prelude::Device;
use moji_glyph_io::{build_target_glyph, parse_glyphwiki_reader, ScriptHint};
use moji_kage::{
    parse_kage, rasterize_glyph, MemoryComponentStore, StyleParams,
};
use moji_kage_ai::neural::dataset::{
    build_multi_script_samples, collate_stroke_batch, make_contrastive_views,
};
use moji_kage_ai::neural::{
    features_to_tensor, load_module_bpk, nt_xent_loss, save_module_bpk, GlyphEncoderNet,
    KageStrokeNet,
};
use moji_kage_ai::{
    evaluate_kage, optimize_kage, trace_target_to_kage, GlyphIndex, HybridKageDeriver,
    OptimizeConfig,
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
    let names = vec!["u5341".to_string(), "u3064".to_string(), "u6728-01".to_string()];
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
    let (_opt_kana, rep_kana) =
        optimize_kage(&kana_target, &traced_kana, &store, &OptimizeConfig::default());
    assert!(rep_kana.iou > 0.55, "kana traced iou={}", rep_kana.iou);

    // 3. Perturbed coordinates recover via optimizer
    let perturbed = parse_kage("1:0:0:32:108:165:108$1:0:0:88:30:88:165").unwrap();
    let rep_before = evaluate_kage(&k_target, &perturbed, &store, moji_kage::FontStyle::Mincho);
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
    let target_glyph = parse_kage("99:0:0:6:4:194:196:u6728-01$99:0:0:6:4:194:196:u53e3-02").unwrap();
    let mask = rasterize_glyph(&target_glyph, &ds.store, StyleParams::mincho(), 128);
    let target = build_target_glyph("test-gj", mask, ScriptHint::Kanji, 0.2, 2, false);

    let deriver = HybridKageDeriver::new(&index, &ds.store, moji_kage::FontStyle::Mincho);
    let res = deriver.derive(&target, 3);
    assert!(
        res.best.quality.iou > 0.70,
        "expected strong IoU on component variant, got {}",
        res.best.quality.iou
    );
}
