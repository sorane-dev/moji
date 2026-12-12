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
    store.insert(
        "u4e59-j",
        "1:0:2:32:33:143:33$4:22:5:143:33:12:167:174:167",
    );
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
    assert_eq!(
        store.get("jmj-000001"),
        Some("99:0:0:0:0:200:200:u4e00-j")
    );
}
