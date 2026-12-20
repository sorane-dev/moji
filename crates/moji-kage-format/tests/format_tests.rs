use std::io::BufReader;

use moji_kage_format::{
    EndpointCode, ExpandedStroke, GlyphStore, HeadShape, MemoryGlyphStore, StrokeKind, TailShape,
    expand_glyph, expand_kage, load_dump_reader, parse_kage,
};

#[test]
fn parses_classic_kanji_strokes() {
    let mut store = MemoryGlyphStore::new();
    store.insert("u4e00-j", "1:0:0:14:101:186:101");
    store.insert(
        "u53e3-j",
        "1:12:13:42:46:42:154$1:2:2:42:46:158:46$1:22:23:158:46:158:154$1:2:2:42:154:158:154",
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
        "u6708-j",
        "7:12:7:52:20:52:105:45:160:18:186$1:2:2:52:20:148:20$1:22:4:148:20:148:182",
    );

    let one = expand_glyph(&store, "u4e00-j", 8);
    assert_eq!(one.strokes.len(), 1);
    assert_eq!(one.strokes[0].kind(), StrokeKind::Straight);
    assert_eq!(one.strokes[0].head().head_shape(), HeadShape::Open);
    assert_eq!(one.strokes[0].tail().tail_shape(), TailShape::Open);

    let mouth = expand_glyph(&store, "u53e3-j", 8);
    assert_eq!(mouth.strokes.len(), 4);
    assert_eq!(
        mouth.strokes[0].head().head_shape(),
        HeadShape::CornerTopLeft
    );
    assert_eq!(
        mouth.strokes[0].tail().tail_shape(),
        TailShape::CornerBottomLeft
    );
    assert_eq!(
        mouth.strokes[2].head().head_shape(),
        HeadShape::CornerTopRight
    );
    assert_eq!(
        mouth.strokes[2].tail().tail_shape(),
        TailShape::CornerBottomRight
    );

    let heart = expand_glyph(&store, "u5fc3-j", 8);
    assert_eq!(heart.strokes.len(), 4);
    assert_eq!(heart.strokes[1].kind(), StrokeKind::Bend);
    assert_eq!(heart.strokes[1].tail().tail_shape(), TailShape::HookUpRight);
    assert_eq!(heart.strokes[0].head().head_shape(), HeadShape::ThinStart);
    assert_eq!(heart.strokes[0].tail().tail_shape(), TailShape::DotStop);

    let otsu = expand_glyph(&store, "u4e59-j", 8);
    assert_eq!(otsu.strokes[1].kind(), StrokeKind::OtsuCurve);

    let power = expand_glyph(&store, "u529b-j", 8);
    assert_eq!(power.strokes[2].kind(), StrokeKind::CubicCurve);
    assert_eq!(power.strokes[2].tail().tail_shape(), TailShape::SweepSharp);

    let moon = expand_glyph(&store, "u6708-j", 8);
    assert_eq!(moon.strokes[0].kind(), StrokeKind::VertSweep);
}

#[test]
fn expands_nested_components_and_version_fallback() {
    let mut store = MemoryGlyphStore::new();
    store.insert("u56d7-j", "1:12:13:20:20:20:180$1:22:23:180:20:180:180");
    store.insert("u7389-j", "1:0:0:50:100:150:100");
    store.insert(
        "u56fd-j",
        "99:0:0:0:0:200:200:u56d7-j@3:0:0:0$99:0:0:40:40:160:160:u7389-j",
    );

    let res = expand_glyph(&store, "u56fd-j", 8);
    assert!(res.missing_refs.is_empty());
    assert_eq!(res.strokes.len(), 3);
    assert_eq!(store.get("u7389-j@99"), Some("1:0:0:50:100:150:100"));
    assert_eq!(store.get_exact("u7389-j@99"), None);
    assert_eq!(store.get_exact("u7389-j"), Some("1:0:0:50:100:150:100"));
    match &res.strokes[2] {
        ExpandedStroke::Straight { p1, p2, .. } => {
            assert!((p1.x - 70.0).abs() < 1e-6);
            assert!((p1.y - 100.0).abs() < 1e-6);
            assert!((p2.x - 130.0).abs() < 1e-6);
        }
        other => panic!("unexpected stroke: {other:?}"),
    }
}

#[test]
fn guards_cycles_and_applies_box_transforms() {
    let mut store = MemoryGlyphStore::new();
    store.insert("loop_a", "99:0:0:0:0:200:200:loop_b");
    store.insert("loop_b", "99:0:0:0:0:200:200:loop_a");
    let cyc = expand_glyph(&store, "loop_a", 6);
    assert!(cyc.truncated_depth);

    let flip_v = expand_kage(&store, "1:0:0:20:40:180:40$0:97:0:0:0:200:200", 8);
    assert_eq!(flip_v.strokes.len(), 1);
    match &flip_v.strokes[0] {
        ExpandedStroke::Straight { p1, p2, .. } => {
            assert!((p1.x - 20.0).abs() < 1e-6);
            assert!((p1.y - 160.0).abs() < 1e-6);
            assert!((p2.x - 180.0).abs() < 1e-6);
            assert!((p2.y - 160.0).abs() < 1e-6);
        }
        _ => panic!("expected straight"),
    }

    let flip_h = expand_kage(&store, "1:0:0:20:40:180:90$0:98:0:0:0:200:200", 8);
    assert_eq!(flip_h.strokes.len(), 1);
    match &flip_h.strokes[0] {
        ExpandedStroke::Straight { p1, p2, .. } => {
            assert!((p1.x - 180.0).abs() < 1e-6);
            assert!((p1.y - 40.0).abs() < 1e-6);
            assert!((p2.x - 20.0).abs() < 1e-6);
            assert!((p2.y - 90.0).abs() < 1e-6);
        }
        _ => panic!("expected straight"),
    }

    let rot = expand_kage(&store, "1:0:0:0:0:200:0$0:99:1:0:0:200:200", 8);
    match &rot.strokes[0] {
        ExpandedStroke::Straight { p1, p2, .. } => {
            assert!((p1.x - 200.0).abs() < 1e-6);
            assert!((p1.y - 0.0).abs() < 1e-6);
            assert!((p2.x - 200.0).abs() < 1e-6);
            assert!((p2.y - 200.0).abs() < 1e-6);
        }
        _ => panic!("expected straight"),
    }
}

#[test]
fn applies_99_component_stretch_pivots() {
    let mut store = MemoryGlyphStore::new();
    store.insert("gt-00305", "1:0:0:14:68:185:68$1:0:4:100:15:100:182");
    store.insert("box_child", "1:0:0:20:20:180:20$1:0:0:160:20:160:180");

    let kei = expand_kage(&store, "99:245:-50:0:0:200:200:gt-00305:0:0:-30", 8);
    assert!(kei.used_99_stretch);
    assert!(kei.used_99_opt_stretch);
    assert_eq!(kei.strokes.len(), 2);
    match &kei.strokes[0] {
        ExpandedStroke::Straight { p1, p2, .. } => {
            assert!((p1.y - 48.727).abs() < 0.05, "got p1.y={}", p1.y);
            assert!((p2.y - 48.727).abs() < 0.05, "got p2.y={}", p2.y);
        }
        other => panic!("expected straight, got {other:?}"),
    }
    match &kei.strokes[1] {
        ExpandedStroke::Straight { p1, p2, .. } => {
            assert!((p1.x - 145.0).abs() < 1e-6, "got p1.x={}", p1.x);
            assert!((p2.x - 145.0).abs() < 1e-6, "got p2.x={}", p2.x);
        }
        other => panic!("expected straight, got {other:?}"),
    }

    let x_shift = expand_kage(&store, "99:205:0:0:0:200:200:box_child:0:60:0", 8);
    assert!(x_shift.used_99_stretch);
    match &x_shift.strokes[1] {
        ExpandedStroke::Straight { p1, .. } => {
            assert!((p1.x - 105.0).abs() < 1e-6, "got p1.x={}", p1.x);
        }
        other => panic!("expected straight, got {other:?}"),
    }
}

#[test]
fn decodes_extended_endpoint_and_modifier_codes() {
    let ep = EndpointCode::from_raw(7032);
    assert_eq!(ep.base, 32);
    assert_eq!(ep.opt, 70);
    assert_eq!(ep.head_shape(), HeadShape::ConnectVert);

    let ep_neg = EndpointCode::from_raw(-1500);
    assert_eq!(ep_neg.base, 0);
    assert_eq!(ep_neg.opt, -15);

    let strokes = parse_kage("101:3012:413:100:80:100:116$0:-1:-1:0$bad:entry");
    assert_eq!(strokes.len(), 1);
}

#[test]
fn parses_psql_dump_format() {
    let sample = "\
  name   | related | data\n\
---------+---------+---------------------\n\
 u4e00-j | u4e00   | 1:0:0:14:101:186:101\n\
 jmj-000001 | u3005 | 99:0:0:0:0:200:200:u4e00-j\n\
(2 rows)\n";
    let store = load_dump_reader(BufReader::new(sample.as_bytes())).unwrap();
    assert_eq!(store.len(), 2);
    assert_eq!(store.get("u4e00-j"), Some("1:0:0:14:101:186:101"));
    assert_eq!(store.get("jmj-000001"), Some("99:0:0:0:0:200:200:u4e00-j"));
}

#[test]
fn doc_round_trip_resolve_single_component_and_99_stretch() {
    use moji_kage_format::doc::{
        KageEntry, StrokeKind as DocStrokeKind, expand_single_component, parse_kage_doc,
        parse_kage_lossy, resolve_glyph,
    };

    let cases = [
        "99:150:0:9:12:73:200:u6c35-07:0:-10:50$99:0:0:54:10:190:199:u26c29-07",
        "2:7:8:39:38:44:59:74:58$2:32:8:69:58:110:54:138:40$2:7:8:73:20:86:20:89:33$6:7:7:69:72:111:60:119:81:115:112",
        "4:22:5:143:33:12:167:174:167$3:32:0:72:101:77:89:91:87$7:12:7:27:117:27:149:27:183:8:194",
        "99:0:0:0:0:200:200:u300c$0:99:2:0:0:200:200$0:-1:-1:-1",
        "101:3012:13:100:80:100:116$107:12:7:83:28:83:94:83:165:49:188",
        "99:245:-50:0:0:200:200:gt-00305:0:0:-30",
    ];
    for raw in cases {
        let parsed = parse_kage_doc(raw).expect("doc parse should succeed");
        let serialized = parsed.to_kage_string();
        let reparsed = parse_kage_doc(&serialized).expect("doc reparse should succeed");
        assert_eq!(parsed, reparsed, "mismatch on {raw}");
    }

    let mut store = MemoryGlyphStore::new();
    store.insert(
        "u6c35-07",
        "2:7:8:42:12:99:23:124:35$2:7:8:20:62:75:71:97:85$2:7:8:12:123:90:151:81:188$2:2:7:63:144:109:118:188:51",
    );
    store.insert(
        "u26c29-07",
        "1:0:0:18:29:187:29$1:0:0:73:10:73:48$1:0:0:132:10:132:48$1:12:13:44:59:44:87$1:2:2:44:59:163:59$1:22:23:163:59:163:87$1:2:2:44:87:163:87$1:0:0:32:116:176:116$1:0:0:21:137:190:137$7:32:7:102:59:102:123:102:176:10:190$2:7:0:105:137:126:169:181:182",
    );
    store.insert(
        "u6f22",
        "99:150:0:9:12:73:200:u6c35-07:0:-10:50$99:0:0:54:10:190:199:u26c29-07",
    );
    store.insert("cycle-a", "99:0:0:0:0:200:200:cycle-b");
    store.insert("cycle-b", "99:0:0:0:0:200:200:cycle-a$1:0:0:20:100:180:100");
    store.insert("gt-00305", "1:0:0:14:68:185:68$1:0:4:100:15:100:182");

    let glyph = parse_kage_doc("99:0:0:0:0:200:200:u6f22@12").unwrap();
    let expanded = resolve_glyph(&glyph, &store, 16);
    assert_eq!(expanded.len(), 15);
    assert!(expanded.iter().all(|e| e.source_entry_idx == 0));

    let cyclic = parse_kage_doc("99:0:0:0:0:200:200:cycle-a").unwrap();
    let cyclic_exp = resolve_glyph(&cyclic, &store, 16);
    assert_eq!(cyclic_exp.len(), 1);
    assert_eq!(cyclic_exp[0].stroke.kind, DocStrokeKind::Straight);

    // 99: piecewise stretch works in both resolve_glyph and expand_single_component
    let stretch_doc = parse_kage_doc("99:245:-50:0:0:200:200:gt-00305:0:0:-30").unwrap();
    let stretch_res = resolve_glyph(&stretch_doc, &store, 8);
    assert!((stretch_res[0].stroke.points[0].y - 48.727).abs() < 0.05);
    assert!((stretch_res[1].stroke.points[0].x - 145.0).abs() < 1e-3);
    if let KageEntry::Component(comp) = &stretch_doc.entries[0] {
        let unfolded = expand_single_component(comp, &store).expect("expand stretched component");
        assert_eq!(unfolded.len(), 2);
        if let KageEntry::Stroke(s0) = &unfolded[0] {
            assert!((s0.points[0].y - 48.727).abs() < 0.05);
        } else {
            panic!("expected stroke");
        }
        if let KageEntry::Stroke(s1) = &unfolded[1] {
            assert!((s1.points[0].x - 145.0).abs() < 1e-3);
        } else {
            panic!("expected stroke");
        }
    }

    // 0:98 horizontal flip
    let orig = parse_kage_doc("1:0:0:20:40:60:140").unwrap();
    let flipped = parse_kage_doc("1:0:0:20:40:60:140$0:98:0:0:0:200:200").unwrap();
    assert!((resolve_glyph(&orig, &store, 8)[0].stroke.points[0].x - 20.0).abs() < 1e-3);
    assert!((resolve_glyph(&flipped, &store, 8)[0].stroke.points[0].x - 180.0).abs() < 1e-3);

    // Lossy parser tolerates malformed lines while keeping valid ones
    let (lossy, diags) = parse_kage_lossy("1:0:0:10:20:30:40$bad:line");
    assert_eq!(lossy.entries.len(), 1);
    assert_eq!(diags.len(), 1);
}

#[test]
fn exact_version_overrides_latest_and_allows_self_version_ref() {
    let mut store = MemoryGlyphStore::new();
    store.insert("comp", "1:0:0:0:0:200:200");
    store.insert("comp@3", "1:0:0:10:20:30:40");
    assert_eq!(
        store.get_resolved("comp@3"),
        Some(("comp@3", "1:0:0:10:20:30:40"))
    );
    assert_eq!(
        store.get_resolved("comp@9"),
        Some(("comp", "1:0:0:0:0:200:200"))
    );

    // Self-referential older version (self_g -> self_g@1) must expand cleanly when exact @1 exists
    store.insert("self_g", "99:0:0:0:0:200:200:self_g@1");
    store.insert("self_g@1", "1:0:0:15:25:35:45");
    let ok = expand_glyph(&store, "self_g", 8);
    assert!(!ok.truncated_depth);
    assert!(ok.missing_refs.is_empty());
    assert_eq!(ok.strokes.len(), 1);
    match &ok.strokes[0] {
        ExpandedStroke::Straight { p1, p2, .. } => {
            assert!((p1.x - 15.0).abs() < 1e-6);
            assert!((p1.y - 25.0).abs() < 1e-6);
            assert!((p2.x - 35.0).abs() < 1e-6);
        }
        other => panic!("unexpected stroke: {other:?}"),
    }

    // Missing self-version falling back to base must still be caught as a cycle
    store.insert(
        "self_loop",
        "99:0:0:0:0:200:200:self_loop@2$1:0:0:50:50:60:60",
    );
    let cyc = expand_glyph(&store, "self_loop", 8);
    assert!(cyc.truncated_depth);
    assert_eq!(cyc.strokes.len(), 1);
}

#[test]
fn part_substitution_selectors_profiles_and_stretch_preserve_non_matching_refs() {
    use moji_kage_format::{
        PartSubstitutionConfig, PartSubstitutionProfile, PartSubstitutionRule, ProfiledGlyphStore,
        VersionSelector, inspect_glyphs_with_profile, validate_profile,
    };
    use std::collections::BTreeMap;

    let mut store = MemoryGlyphStore::new();
    // Base part and explicit versions
    store.insert("rad", "1:0:0:10:20:190:20");
    store.insert("rad@4", "1:0:0:10:40:190:40");
    store.insert("rad@5", "1:0:0:10:50:190:50");
    store.insert("rad@8", "1:0:0:10:80:190:80");
    store.insert("rad@10", "1:0:0:10:100:190:100");
    store.insert("other", "1:0:0:10:150:190:150");

    // Alias -> nested versioned part
    store.insert("alias_to_rad5", "99:0:0:0:0:200:200:rad@5");

    // Parent glyphs exercising latest, @4, @8, @10, nested alias, missing history @12 fallback,
    // non-matching other@9 fallback, and 99: stretch + bounding box framing
    store.insert("p_latest", "99:0:0:20:10:120:190:rad");
    store.insert("p_v4", "99:0:0:0:0:200:200:rad@4");
    store.insert("p_v8", "99:0:0:0:0:200:200:rad@8");
    store.insert("p_v10", "99:0:0:0:0:200:200:rad@10");
    store.insert("p_fallback_v12", "99:0:0:0:0:200:200:rad@12");
    store.insert("p_alias", "99:0:0:0:0:200:200:alias_to_rad5");
    store.insert("p_other", "99:0:0:0:0:200:200:other@9");
    store.insert("p_stretch", "99:20:-10:10:20:110:180:rad:0:0:0");

    let mut config = PartSubstitutionConfig::default();
    config.custom_parts.insert(
        "custom_latest".to_string(),
        "1:0:0:0:120:200:120".to_string(),
    );
    config.custom_parts.insert(
        "custom_range".to_string(),
        "1:0:0:0:140:200:140".to_string(),
    );
    config
        .custom_parts
        .insert("custom_any".to_string(), "1:0:0:0:160:200:160".to_string());

    let base_prof = PartSubstitutionProfile {
        description: Some("range+exact+latest".to_string()),
        extends: None,
        rules: vec![
            PartSubstitutionRule {
                source: "rad".to_string(),
                selector: VersionSelector::Range {
                    min: Some(4),
                    max: Some(6),
                    include_latest: false,
                },
                target: "custom_range".to_string(),
                note: None,
            },
            PartSubstitutionRule {
                source: "rad".to_string(),
                selector: VersionSelector::Range {
                    min: Some(10),
                    max: None,
                    include_latest: true,
                },
                target: "rad@8".to_string(),
                note: Some("pin latest and >=10 to historical @8".to_string()),
            },
        ],
        custom_parts: BTreeMap::new(),
    };
    let mut child_custom = BTreeMap::new();
    child_custom.insert(
        "custom_exact8".to_string(),
        "1:0:0:0:180:200:180".to_string(),
    );
    let child_prof = PartSubstitutionProfile {
        description: Some("child overrides latest + pins @8".to_string()),
        extends: Some("base_prof".to_string()),
        rules: vec![
            PartSubstitutionRule {
                source: "rad".to_string(),
                selector: VersionSelector::LatestOnly,
                target: "custom_latest".to_string(),
                note: None,
            },
            PartSubstitutionRule {
                source: "rad".to_string(),
                selector: VersionSelector::Exact { version: 8 },
                target: "custom_exact8".to_string(),
                note: None,
            },
        ],
        custom_parts: child_custom,
    };
    let any_prof = PartSubstitutionProfile {
        description: None,
        extends: None,
        rules: vec![PartSubstitutionRule {
            source: "rad".to_string(),
            selector: VersionSelector::Any,
            target: "custom_any".to_string(),
            note: None,
        }],
        custom_parts: BTreeMap::new(),
    };

    config.profiles.insert("base_prof".to_string(), base_prof);
    config.profiles.insert("child_prof".to_string(), child_prof);
    config.profiles.insert("any_prof".to_string(), any_prof);

    let r_base = config.resolve_profile(Some("base_prof")).unwrap();
    let r_child = config.resolve_profile(Some("child_prof")).unwrap();
    let r_any = config.resolve_profile(Some("any_prof")).unwrap();

    assert!(validate_profile(&store, &r_base).is_valid);
    assert!(validate_profile(&store, &r_child).is_valid);
    assert!(validate_profile(&store, &r_any).is_valid);
    assert_eq!(
        config.collect_required_history_refs(Some("base_prof")),
        vec!["rad@8".to_string()]
    );

    let y_of = |res: &moji_kage_format::ExpandResult| match &res.strokes[0] {
        ExpandedStroke::Straight { p1, .. } => p1.y,
        other => panic!("expected straight stroke, got {other:?}"),
    };

    // Profile = None on shared store: baseline behavior
    let s_none = ProfiledGlyphStore::new(&store, None);
    assert!((y_of(&expand_glyph(&s_none, "p_v4", 8)) - 40.0).abs() < 1e-12);
    assert!((y_of(&expand_glyph(&s_none, "p_v8", 8)) - 80.0).abs() < 1e-12);
    assert!((y_of(&expand_glyph(&s_none, "p_v10", 8)) - 100.0).abs() < 1e-12);
    assert!((y_of(&expand_glyph(&s_none, "p_fallback_v12", 8)) - 20.0).abs() < 1e-12);

    // Same store switched to base_prof: latest & @10 -> rad@8 (y=80), @4..=@6 -> custom_range (y=140), @8 untouched (y=80)
    let s_base = ProfiledGlyphStore::new(&store, Some(&r_base));
    assert!((y_of(&expand_glyph(&s_base, "p_v10", 8)) - 80.0).abs() < 1e-12);
    assert!((y_of(&expand_glyph(&s_base, "p_fallback_v12", 8)) - 80.0).abs() < 1e-12);
    assert!((y_of(&expand_glyph(&s_base, "p_v4", 8)) - 140.0).abs() < 1e-12);
    assert!((y_of(&expand_glyph(&s_base, "p_other", 8)) - 150.0).abs() < 1e-12);

    // Same store switched to child_prof: child LatestOnly overrides parent >=10+latest (y=120),
    // Exact @8 -> custom_exact8 (y=180), @10 inherits parent rule -> rad@8 (y=80),
    // nested alias -> rad@5 matches @4..=@6 -> custom_range (y=140)
    let s_child = ProfiledGlyphStore::new(&store, Some(&r_child));
    let exp_latest = expand_glyph(&s_child, "p_latest", 8);
    match &exp_latest.strokes[0] {
        ExpandedStroke::Straight { p1, p2, .. } => {
            // Frame mapping [20..120, 10..190] preserved!
            assert!((p1.x - 20.0).abs() < 1e-12);
            assert!((p2.x - 120.0).abs() < 1e-12);
            let expected_y = 10.0 + (120.0 / 200.0) * 180.0;
            assert!((p1.y - expected_y).abs() < 1e-12);
        }
        other => panic!("unexpected stroke: {other:?}"),
    }
    assert!((y_of(&expand_glyph(&s_child, "p_v8", 8)) - 180.0).abs() < 1e-12);
    assert!((y_of(&expand_glyph(&s_child, "p_v10", 8)) - 80.0).abs() < 1e-12);

    let exp_alias = expand_glyph(&s_child, "p_alias", 8);
    assert!((y_of(&exp_alias) - 140.0).abs() < 1e-12);
    assert_eq!(exp_alias.substitutions.len(), 1);
    assert_eq!(exp_alias.substitutions[0].requested_ref, "rad@5");
    assert_eq!(
        exp_alias.substitutions[0].source_resolved_key.as_deref(),
        Some("rad@5")
    );
    assert_eq!(
        exp_alias.substitutions[0].target_resolved_key.as_deref(),
        Some("custom_range")
    );
    assert_eq!(exp_alias.substitutions[0].depth, 1);
    assert_eq!(
        exp_alias.substitutions[0].via_parent.as_deref(),
        Some("alias_to_rad5")
    );

    // 99: stretch preservation check
    let mut manual_store = MemoryGlyphStore::new();
    manual_store.insert("rad", "1:0:0:0:120:200:120");
    manual_store.insert("p_stretch", "99:20:-10:10:20:110:180:rad:0:0:0");
    let expected_stretch = expand_glyph(&manual_store, "p_stretch", 8);
    let actual_stretch = expand_glyph(&s_child, "p_stretch", 8);
    match (&expected_stretch.strokes[0], &actual_stretch.strokes[0]) {
        (
            ExpandedStroke::Straight { p1: a1, p2: a2, .. },
            ExpandedStroke::Straight { p1: b1, p2: b2, .. },
        ) => {
            assert!((a1.x - b1.x).abs() < 1e-12 && (a1.y - b1.y).abs() < 1e-12);
            assert!((a2.x - b2.x).abs() < 1e-12 && (a2.y - b2.y).abs() < 1e-12);
        }
        other => panic!("unexpected stretch comparison: {other:?}"),
    }

    // Any selector catches all versions
    let s_any = ProfiledGlyphStore::new(&store, Some(&r_any));
    assert!((y_of(&expand_glyph(&s_any, "p_v4", 8)) - 160.0).abs() < 1e-12);
    assert!(
        (y_of(&expand_glyph(&s_any, "p_latest", 8)) - (10.0 + (160.0 / 200.0) * 180.0)).abs()
            < 1e-12
    );

    // Impact summary tracks hits and pairs cleanly
    let summary = inspect_glyphs_with_profile(
        &store,
        &r_child,
        ["p_latest", "p_v4", "p_alias", "p_other"],
        8,
        4,
        true,
    );
    assert!(summary.diagnostics.is_empty());
    assert_eq!(summary.total_glyphs_checked, 4);
    assert_eq!(summary.affected_glyph_count, 3);
    assert_eq!(summary.total_substitution_hits, 3);
    assert_eq!(summary.affected_glyphs.len(), 3);
}

#[test]
fn part_substitution_diagnostics_catch_missing_targets_rule_cycles_and_alias_loops() {
    use moji_kage_format::{
        PartSubstitutionConfig, PartSubstitutionProfile, PartSubstitutionRule, ProfileDiagnostic,
        ProfiledGlyphStore, SubstitutionConfigError, VersionSelector, validate_profile,
    };
    use std::collections::BTreeMap;

    let mut store = MemoryGlyphStore::new();
    store.insert("part_a", "1:0:0:10:10:190:10");
    store.insert("part_a@2", "1:0:0:10:25:190:25");
    store.insert("part_b", "1:0:0:10:40:190:40");
    store.insert("alias_b", "99:0:0:0:0:200:200:part_b");
    store.insert("safe_parent", "99:0:0:0:0:200:200:part_a");
    store.insert("alias_parent", "99:0:0:0:0:200:200:alias_b");
    store.insert("missing_target_parent", "99:0:0:0:0:200:200:part_c");

    // 1. Inheritance cycle detected cleanly
    let mut cyc_cfg = PartSubstitutionConfig::default();
    cyc_cfg.profiles.insert(
        "p1".to_string(),
        PartSubstitutionProfile {
            extends: Some("p2".to_string()),
            ..Default::default()
        },
    );
    cyc_cfg.profiles.insert(
        "p2".to_string(),
        PartSubstitutionProfile {
            extends: Some("p1".to_string()),
            ..Default::default()
        },
    );
    assert!(matches!(
        cyc_cfg.resolve_profile(Some("p1")),
        Err(SubstitutionConfigError::ProfileExtendsCycle(_))
    ));

    // 2. Missing explicit target must NOT fall back from @999 to latest, and triggers MissingTarget + MissingSubstitutionTarget
    let mut miss_cfg = PartSubstitutionConfig::default();
    miss_cfg.profiles.insert(
        "miss".to_string(),
        PartSubstitutionProfile {
            rules: vec![PartSubstitutionRule {
                source: "part_c".to_string(),
                selector: VersionSelector::LatestOnly,
                target: "part_a@999".to_string(),
                note: None,
            }],
            ..Default::default()
        },
    );
    store.insert("part_c", "1:0:0:0:0:200:200");
    let r_miss = miss_cfg.resolve_profile(Some("miss")).unwrap();
    let rep_miss = validate_profile(&store, &r_miss);
    assert!(!rep_miss.is_valid);
    assert!(matches!(
        rep_miss.diagnostics[0],
        ProfileDiagnostic::MissingTarget { .. }
    ));
    let s_miss = ProfiledGlyphStore::new(&store, Some(&r_miss));
    let exp_miss = expand_glyph(&s_miss, "missing_target_parent", 8);
    assert_eq!(exp_miss.missing_refs, vec!["part_a@999"]);
    assert_eq!(exp_miss.substitutions.len(), 1);
    assert_eq!(exp_miss.substitutions[0].target_resolved_key, None);

    // 3. Rule-chain cycle + alias-mediated expansion cycle
    let mut loop_custom = BTreeMap::new();
    // part_b -> loop_entry -> alias_b -> part_b (latest) -> loop_entry!
    loop_custom.insert(
        "loop_entry".to_string(),
        "99:0:0:0:0:200:200:alias_b".to_string(),
    );
    let mut loop_cfg = PartSubstitutionConfig::default();
    loop_cfg.profiles.insert(
        "bad_loops".to_string(),
        PartSubstitutionProfile {
            rules: vec![
                PartSubstitutionRule {
                    source: "part_a".to_string(),
                    selector: VersionSelector::LatestOnly,
                    target: "part_x".to_string(),
                    note: None,
                },
                PartSubstitutionRule {
                    source: "part_x".to_string(),
                    selector: VersionSelector::LatestOnly,
                    target: "part_a".to_string(),
                    note: None,
                },
                PartSubstitutionRule {
                    source: "part_b".to_string(),
                    selector: VersionSelector::LatestOnly,
                    target: "loop_entry".to_string(),
                    note: None,
                },
            ],
            custom_parts: loop_custom,
            ..Default::default()
        },
    );
    store.insert("part_x", "1:0:0:0:0:10:10");
    let r_loop = loop_cfg.resolve_profile(Some("bad_loops")).unwrap();
    let rep_loop = validate_profile(&store, &r_loop);
    assert!(!rep_loop.is_valid);
    assert!(
        rep_loop
            .diagnostics
            .iter()
            .any(|d| matches!(d, ProfileDiagnostic::RuleChainCycle { .. })),
        "expected RuleChainCycle in {:?}",
        rep_loop.diagnostics
    );
    assert!(
        rep_loop
            .diagnostics
            .iter()
            .any(|d| matches!(d, ProfileDiagnostic::ExpansionCycle { .. })),
        "expected ExpansionCycle in {:?}",
        rep_loop.diagnostics
    );
    let s_loop = ProfiledGlyphStore::new(&store, Some(&r_loop));
    let exp_loop = expand_glyph(&s_loop, "alias_parent", 8);
    assert!(exp_loop.truncated_depth);
    assert_eq!(exp_loop.cycle_refs, vec!["alias_b"]);

    // 4. Non-cyclic substitution referencing its own historical @2 version is VALID
    let mut safe_custom = BTreeMap::new();
    safe_custom.insert(
        "part_a_patched".to_string(),
        "99:0:0:0:0:200:200:part_a@2$1:0:0:10:80:190:80".to_string(),
    );
    let mut safe_cfg = PartSubstitutionConfig::default();
    safe_cfg.profiles.insert(
        "safe".to_string(),
        PartSubstitutionProfile {
            rules: vec![PartSubstitutionRule {
                source: "part_a".to_string(),
                selector: VersionSelector::LatestOnly,
                target: "part_a_patched".to_string(),
                note: None,
            }],
            custom_parts: safe_custom,
            ..Default::default()
        },
    );
    let r_safe = safe_cfg.resolve_profile(Some("safe")).unwrap();
    let rep_safe = validate_profile(&store, &r_safe);
    assert!(
        rep_safe.is_valid,
        "unexpected diag: {:?}",
        rep_safe.diagnostics
    );
    let s_safe = ProfiledGlyphStore::new(&store, Some(&r_safe));
    let exp_safe = expand_glyph(&s_safe, "safe_parent", 8);
    assert!(!exp_safe.truncated_depth);
    assert!(exp_safe.cycle_refs.is_empty());
    assert_eq!(exp_safe.strokes.len(), 2);
}

#[test]
fn parses_subst_parts_conf_syntax_cleanly() {
    use moji_kage_format::{PartSubstitutionConfig, VersionSelector};

    let conf = r#"
# comment line
u6c35-01>=10  u6c35-01@8
u7a74-03     moji_u7a74_patched   # inline comment
u5b80-03@8   u5b80-03@7
u961d-01@4..=@9 u961d-01@11
u72ad-01@*   u72ad-01@5
"#;
    let cfg = PartSubstitutionConfig::from_subst_parts_conf("editorial", conf).unwrap();
    let prof = cfg.resolve_profile(Some("editorial")).unwrap();
    assert_eq!(prof.rules.len(), 5);
    assert_eq!(
        prof.rules[0].selector,
        VersionSelector::Range {
            min: Some(10),
            max: None,
            include_latest: true,
        }
    );
    assert_eq!(prof.rules[1].selector, VersionSelector::LatestOnly);
    assert_eq!(
        prof.rules[2].selector,
        VersionSelector::Exact { version: 8 }
    );
    assert_eq!(
        prof.rules[3].selector,
        VersionSelector::Range {
            min: Some(4),
            max: Some(9),
            include_latest: false,
        }
    );
    assert_eq!(prof.rules[4].selector, VersionSelector::Any);
}

#[test]
fn fill_shape_and_cutout_parse_roundtrip_scale_and_transform() {
    use moji_kage_format::{FillShapeKind, Stroke};
    use moji_kage_format::doc::{expand_single_component, parse_kage_doc, resolve_glyph};
    use moji_kage_format::naturalness::analyze_expanded_strokes;

    let raw = "0:96:0:10:20:190:80$0:96:1:20:20:180:180$0:96:2:100:10:190:180:10:180$0:94:1:12:12:188:188";
    let parsed = parse_kage(raw);
    assert_eq!(parsed.len(), 4);
    assert!(matches!(
        &parsed[0],
        Stroke::FillShape {
            kind: FillShapeKind::Rect,
            cutout: false,
            points,
        } if points.len() == 2
    ));
    assert!(matches!(
        &parsed[1],
        Stroke::FillShape {
            kind: FillShapeKind::Ellipse,
            cutout: false,
            points,
        } if points.len() == 2
    ));
    assert!(matches!(
        &parsed[2],
        Stroke::FillShape {
            kind: FillShapeKind::Polygon,
            cutout: false,
            points,
        } if points.len() == 3
    ));
    assert!(matches!(
        &parsed[3],
        Stroke::FillShape {
            kind: FillShapeKind::Ellipse,
            cutout: true,
            points,
        } if points.len() == 2
    ));

    // Polygon with <3 vertices is rejected
    assert!(parse_kage("0:96:2:10:20:30:40").is_empty());

    // Doc round-trip preserves exact representation including polygon extra_points
    let doc = parse_kage_doc(raw).unwrap();
    let ser = doc.to_kage_string();
    assert_eq!(ser, raw);
    assert_eq!(doc, parse_kage_doc(&ser).unwrap());

    // Component scaling and box transform apply to FillShape via expand_kage
    let mut store = MemoryGlyphStore::new();
    store.insert("tri", "0:96:2:0:0:200:0:100:200");
    let scaled = expand_kage(&store, "99:0:0:50:50:150:150:tri$0:99:2:50:50:150:150", 8);
    assert_eq!(scaled.strokes.len(), 1);
    match &scaled.strokes[0] {
        ExpandedStroke::FillShape {
            kind: FillShapeKind::Polygon,
            points,
            cutout: false,
        } => {
            assert!((points[0].x - 150.0).abs() < 1e-6);
            assert!((points[0].y - 150.0).abs() < 1e-6);
            assert!((points[1].x - 50.0).abs() < 1e-6);
            assert!((points[1].y - 150.0).abs() < 1e-6);
            assert!((points[2].x - 100.0).abs() < 1e-6);
            assert!((points[2].y - 50.0).abs() < 1e-6);
        }
        other => panic!("expected transformed polygon, got {other:?}"),
    }

    // expand_single_component maps extra_points too
    let comp = match &parse_kage_doc("99:0:0:50:50:150:150:tri").unwrap().entries[0] {
        moji_kage_format::doc::KageEntry::Component(c) => c.clone(),
        _ => panic!("expected component"),
    };
    let single = expand_single_component(&comp, &store).unwrap();
    match &single[0] {
        moji_kage_format::doc::KageEntry::Transform(t) => {
            assert!((t.x1 - 50.0).abs() < 1e-4);
            assert!((t.y1 - 50.0).abs() < 1e-4);
            assert!((t.x2 - 150.0).abs() < 1e-4);
            assert!((t.y2 - 50.0).abs() < 1e-4);
            assert_eq!(t.extra_points.len(), 1);
            assert!((t.extra_points[0].x - 100.0).abs() < 1e-4);
            assert!((t.extra_points[0].y - 150.0).abs() < 1e-4);
        }
        _ => panic!("expected transform directive"),
    }

    // resolve_glyph skips FillShape without panicking and naturalness reports 0 defects
    assert!(resolve_glyph(&doc, &store, 8).is_empty());
    let exp = expand_kage(&store, raw, 8);
    let nat = analyze_expanded_strokes(&exp.strokes, 0, false);
    assert_eq!(nat.summary.p0_count, 0);
    assert_eq!(nat.summary.p1_count, 0);
}

