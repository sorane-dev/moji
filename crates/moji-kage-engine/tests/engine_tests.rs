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
    store.insert(
        "u4e59-j",
        "1:0:2:32:33:143:33$4:22:5:143:33:12:167:174:167",
    );
    store.insert(
        "u529b-j",
        "1:0:2:22:60:169:60$2:22:4:169:60:169:150:153:175$6:0:7:97:15:97:132:71:163:13:185",
    );
    store.insert(
        "u8fb6-j",
        "2:7:8:27:21:46:30:58:46$2:7:8:16:57:35:65:49:81$1:0:2:14:107:50:107$1:22:0:50:107:50:158$2:0:7:16:179:35:168:55:154$6:7:0:53:152:68:172:84:181:179:177",
    );
    store.insert("u56d7-j", "1:12:13:26:20:26:182$1:2:2:26:20:174:20$1:22:23:174:20:174:182$1:2:2:26:174:174:174");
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
            assert!(area > 100.0, "expected positive area for {name}, got {area}");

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

    let svg = to_svg_document(&render_glyph(&store, "u6c34-j", &RenderOptions::default()).unwrap(), 200.0);
    assert!(svg.contains("<svg"));
    assert!(!to_svg_path(&render_glyph(&store, "u4e00-j", &RenderOptions::default()).unwrap()).is_empty());
}
