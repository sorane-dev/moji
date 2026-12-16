use moji_kage_engine::{RenderOptions, render_glyph};
use moji_kage_font::{FontBuildOptions, GlyphEntry, build_ttf};
use moji_kage_format::MemoryGlyphStore;
use read_fonts::{FontRef, TableProvider};

#[test]
fn static_mincho_weights_share_a_typographic_family_but_have_unique_legacy_names() {
    use moji_kage_font::build_otf;
    use read_fonts::types::NameId;
    let mut store = MemoryGlyphStore::new();
    store.insert("u4e00-j", "1:0:0:14:101:186:101");
    let entry = GlyphEntry {
        name: "u4e00-j".into(),
        path: render_glyph(&store, "u4e00-j", &RenderOptions::default()).unwrap(),
        codepoints: vec!['一'],
        advance_width: None,
        advance_height: None,
        has_overlaps: None,
    };
    for (style, weight) in [("Light", 300), ("Regular", 400), ("Medium", 500)] {
        let opts = FontBuildOptions {
            family_name: "Bunsen".into(),
            family_name_ja: Some("文選".into()),
            style_name: style.into(),
            weight_class: weight,
            ..Default::default()
        };
        for build in [build_ttf, build_otf] {
            let data = build(std::slice::from_ref(&entry), &[], &opts).unwrap();
            let f = FontRef::new(&data).unwrap();
            assert_eq!(f.os2().unwrap().us_weight_class(), weight);
            let records = f.name().unwrap();
            for (lang, family) in [(0x0409, "Bunsen"), (0x0411, "文選")] {
                let get = |id| {
                    records
                        .name_record()
                        .iter()
                        .find(|r| r.language_id() == lang && r.name_id() == id)
                        .map(|r| {
                            r.string(records.string_data())
                                .unwrap()
                                .chars()
                                .collect::<String>()
                        })
                };
                let full = format!("{family} {style}");
                assert_eq!(get(NameId::FULL_NAME), Some(full.clone()));
                assert_eq!(get(NameId::SUBFAMILY_NAME).as_deref(), Some("Regular"));
                if weight == 400 {
                    assert_eq!(get(NameId::FAMILY_NAME).as_deref(), Some(family));
                    assert!(get(NameId::TYPOGRAPHIC_FAMILY_NAME).is_none());
                    assert!(get(NameId::TYPOGRAPHIC_SUBFAMILY_NAME).is_none());
                } else {
                    assert_eq!(get(NameId::FAMILY_NAME), Some(full));
                    assert_eq!(
                        get(NameId::TYPOGRAPHIC_FAMILY_NAME).as_deref(),
                        Some(family)
                    );
                    assert_eq!(
                        get(NameId::TYPOGRAPHIC_SUBFAMILY_NAME).as_deref(),
                        Some(style)
                    );
                }
            }
        }
    }
}
