use moji_kage::{
    expand_single_component, iou_masks, parse_kage, parse_kage_lossy, rasterize_glyph,
    render_glyph, resolve_glyph, to_svg, ComponentStore, FontStyle, KageEntry,
    MemoryComponentStore, StrokeKind, StrokeRasterCache, StyleParams,
};

fn kan_store() -> MemoryComponentStore {
    let mut store = MemoryComponentStore::new();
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
    store
}

#[test]
fn round_trip_real_glyphwiki_kanji_and_kana() {
    let cases = [
        "99:150:0:9:12:73:200:u6c35-07:0:-10:50$99:0:0:54:10:190:199:u26c29-07",
        "2:7:8:39:38:44:59:74:58$2:32:8:69:58:110:54:138:40$2:7:8:73:20:86:20:89:33$6:7:7:69:72:111:60:119:81:115:112",
        "4:22:5:143:33:12:167:174:167$3:32:0:72:101:77:89:91:87$7:12:7:27:117:27:149:27:183:8:194",
        "99:0:0:0:0:200:200:u300c$0:99:2:0:0:200:200$0:-1:-1:-1",
        "101:3012:13:100:80:100:116$107:12:7:83:28:83:94:83:165:49:188",
    ];
    for raw in cases {
        let parsed = parse_kage(raw).expect("parse should succeed");
        let serialized = parsed.to_kage_string();
        let reparsed = parse_kage(&serialized).expect("reparse should succeed");
        assert_eq!(parsed, reparsed, "mismatch on {raw}");
    }
}

#[test]
fn resolves_components_version_fallback_and_cycles() {
    let store = kan_store();
    let glyph = parse_kage("99:0:0:0:0:200:200:u6f22@12").unwrap();
    let expanded = resolve_glyph(&glyph, &store, 16);
    // 4 strokes from u6c35-07 + 11 strokes from u26c29-07
    assert_eq!(expanded.len(), 15);
    assert!(expanded.iter().all(|e| e.source_entry_idx == 0));

    // Cycle guard should terminate safely and keep the valid stroke
    let cyclic = parse_kage("99:0:0:0:0:200:200:cycle-a").unwrap();
    let cyclic_exp = resolve_glyph(&cyclic, &store, 16);
    assert_eq!(cyclic_exp.len(), 1);
    assert_eq!(cyclic_exp[0].stroke.kind, StrokeKind::Straight);

    // Single component expansion
    if let KageEntry::Component(comp) = &parse_kage("99:0:0:50:50:150:150:u6c35-07").unwrap().entries[0] {
        let exp = expand_single_component(comp, &store).expect("expand component");
        assert_eq!(exp.len(), 4);
    } else {
        panic!("expected component");
    }
}

#[test]
fn renders_mincho_gothic_wireframe_and_transforms() {
    let store = kan_store();
    let glyph = parse_kage(store.get("u6f22").unwrap()).unwrap();
    for style in [FontStyle::Mincho, FontStyle::Gothic, FontStyle::Wireframe] {
        let rendered = render_glyph(&glyph, &store, StyleParams::for_style(style));
        assert_eq!(rendered.strokes.len(), 15);
        let svg = to_svg(&rendered, 200);
        assert!(svg.starts_with("<svg"));
        assert!(svg.contains("<path"));
    }

    // Verify 0:98 horizontal flip actually flips coordinates
    let orig = parse_kage("1:0:0:20:40:60:140").unwrap();
    let flipped = parse_kage("1:0:0:20:40:60:140$0:98:0:0:0:200:200").unwrap();
    let orig_exp = resolve_glyph(&orig, &store, 8);
    let flip_exp = resolve_glyph(&flipped, &store, 8);
    assert!((orig_exp[0].stroke.points[0].x - 20.0).abs() < 1e-3);
    assert!((flip_exp[0].stroke.points[0].x - 180.0).abs() < 1e-3);
}

#[test]
fn rasterizer_and_stroke_cache_match() {
    let store = kan_store();
    let glyph = parse_kage("1:0:0:30:90:170:90$1:0:0:100:25:100:175$6:7:8:40:120:90:160:150:110:170:150").unwrap();
    let params = StyleParams::mincho();
    let full = rasterize_glyph(&glyph, &store, params, 64);
    assert!(full.iter().any(|&v| v > 0.5));
    assert!((iou_masks(&full, &full, 0.4) - 1.0).abs() < 1e-5);

    let mut cache = StrokeRasterCache::build(&glyph, &store, params, 64);
    let cached = cache.composite();
    let iou = iou_masks(&full, &cached, 0.4);
    assert!(iou > 0.999, "cache IoU={iou}");

    // Mutate stroke 0 and verify update_entry matches full rasterization
    let mut modified = glyph.clone();
    if let KageEntry::Stroke(s) = &mut modified.entries[0] {
        s.points[0].y = 50.0;
        s.points[1].y = 50.0;
    }
    cache.update_entry(0, &modified, &store);
    let full2 = rasterize_glyph(&modified, &store, params, 64);
    let cached2 = cache.composite();
    assert!(iou_masks(&full2, &cached2, 0.4) > 0.999);

    // Lossy parser tolerates partial line while keeping valid lines
    let (lossy, diags) = parse_kage_lossy("1:0:0:10:20:30:40$bad:line");
    assert_eq!(lossy.entries.len(), 1);
    assert_eq!(diags.len(), 1);
}
