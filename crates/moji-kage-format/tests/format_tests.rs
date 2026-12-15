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
