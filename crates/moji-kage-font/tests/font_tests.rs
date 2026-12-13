use kurbo::{BezPath, PathEl};
use moji_kage_engine::{RenderOptions, render_glyph};
use moji_kage_font::{FontBuildOptions, GlyphEntry, IvsMapping, build_ttf};
use moji_kage_format::MemoryGlyphStore;
use read_fonts::{FontRef, TableProvider};
use skrifa::MetadataProvider;
use skrifa::charmap::MapVariant;
use skrifa::instance::{LocationRef, Size};
use skrifa::outline::{DrawSettings, OutlinePen};
use tiny_skia::{FillRule, Paint, PathBuilder, Pixmap, Transform};

struct SkiaPen(PathBuilder);

impl OutlinePen for SkiaPen {
    fn move_to(&mut self, x: f32, y: f32) {
        self.0.move_to(x, y);
    }
    fn line_to(&mut self, x: f32, y: f32) {
        self.0.line_to(x, y);
    }
    fn quad_to(&mut self, cx0: f32, cy0: f32, x: f32, y: f32) {
        self.0.quad_to(cx0, cy0, x, y);
    }
    fn curve_to(&mut self, cx0: f32, cy0: f32, cx1: f32, cy1: f32, x: f32, y: f32) {
        self.0.cubic_to(cx0, cy0, cx1, cy1, x, y);
    }
    fn close(&mut self) {
        self.0.close();
    }
}

fn rasterize_kage_path(path: &BezPath, size: u32) -> Vec<u8> {
    let mut pixmap = Pixmap::new(size, size).unwrap();
    let mut pb = PathBuilder::new();
    for el in path.elements() {
        match *el {
            PathEl::MoveTo(p) => pb.move_to(p.x as f32, p.y as f32),
            PathEl::LineTo(p) => pb.line_to(p.x as f32, p.y as f32),
            PathEl::QuadTo(p1, p2) => {
                pb.quad_to(p1.x as f32, p1.y as f32, p2.x as f32, p2.y as f32)
            }
            PathEl::CurveTo(p1, p2, p3) => pb.cubic_to(
                p1.x as f32,
                p1.y as f32,
                p2.x as f32,
                p2.y as f32,
                p3.x as f32,
                p3.y as f32,
            ),
            PathEl::ClosePath => pb.close(),
        }
    }
    let skia_path = pb.finish().unwrap();
    let mut paint = Paint::default();
    paint.set_color_rgba8(255, 255, 255, 255);
    paint.anti_alias = true;
    let s = size as f32 / 200.0;
    pixmap.fill_path(
        &skia_path,
        &paint,
        FillRule::Winding,
        Transform::from_scale(s, s),
        None,
    );
    pixmap.data().iter().skip(3).step_by(4).copied().collect()
}

#[test]
fn builds_and_roundtrips_ttf_with_ivs_and_plane16() {
    let mut store = MemoryGlyphStore::new();
    store.insert("u4e00-j", "1:0:0:14:101:186:101");
    store.insert("u8fba-j", "1:0:2:32:33:143:33$4:22:5:143:33:12:167:174:167");
    store.insert(
        "u8fba-var",
        "1:0:2:38:38:150:38$4:22:5:150:38:20:170:178:170",
    );
    store.insert(
        "jgj-000001",
        "1:12:13:42:46:42:154$1:2:2:42:46:158:46$1:22:23:158:46:158:154$1:2:2:42:154:158:154",
    );

    let opts = RenderOptions::default();
    let p_one = render_glyph(&store, "u4e00-j", &opts).unwrap();
    let p_hen = render_glyph(&store, "u8fba-j", &opts).unwrap();
    let p_hen_v = render_glyph(&store, "u8fba-var", &opts).unwrap();
    let p_gj = render_glyph(&store, "jgj-000001", &opts).unwrap();

    let entries = vec![
        GlyphEntry {
            name: "mj000001".into(),
            path: p_one,
            codepoints: vec!['\u{4E00}'],
            advance_width: None,
            advance_height: None,
        },
        GlyphEntry {
            name: "mj000002".into(),
            path: p_hen.clone(),
            codepoints: vec!['\u{8FBA}'],
            advance_width: None,
            advance_height: None,
        },
        GlyphEntry {
            name: "mj000003".into(),
            path: p_hen_v,
            codepoints: vec![],
            advance_width: None,
            advance_height: None,
        },
        GlyphEntry {
            name: "gj000001".into(),
            path: p_gj,
            codepoints: vec!['\u{100000}'],
            advance_width: None,
            advance_height: None,
        },
    ];
    let ivs = vec![
        IvsMapping {
            base: '\u{8FBA}',
            selector: '\u{E0100}',
            glyph_name: "mj000002".into(),
        },
        IvsMapping {
            base: '\u{8FBA}',
            selector: '\u{E0101}',
            glyph_name: "mj000003".into(),
        },
    ];

    let bytes = build_ttf(&entries, &ivs, &FontBuildOptions::default()).unwrap();
    let font = FontRef::new(&bytes).unwrap();

    // Verify cmap lookups including BMP, Plane 16, and IVS
    let charmap = font.charmap();
    assert_eq!(charmap.map('\u{4E00}').unwrap().to_u32(), 1);
    assert_eq!(charmap.map('\u{8FBA}').unwrap().to_u32(), 2);
    assert_eq!(charmap.map('\u{100000}').unwrap().to_u32(), 4);
    assert_eq!(
        charmap.map_variant('\u{8FBA}', '\u{E0100}'),
        Some(MapVariant::UseDefault)
    );
    assert_eq!(
        charmap
            .map_variant('\u{8FBA}', '\u{E0101}')
            .map(|v| match v {
                MapVariant::Variant(g) => g.to_u32(),
                MapVariant::UseDefault => 0,
            }),
        Some(3)
    );

    // Verify post v2 glyph names
    let post = font.post().unwrap();
    assert_eq!(
        post.glyph_name(read_fonts::types::GlyphId16::new(4)),
        Some("gj000001")
    );

    // Verify rasterized TTF outline matches direct BezPath rasterization closely (IoU > 0.97)
    let size = 128u32;
    let direct_pix = rasterize_kage_path(&p_hen, size);

    let outlines = font.outline_glyphs();
    let glyph = outlines.get(skrifa::GlyphId::new(2)).unwrap();
    let mut pen = SkiaPen(PathBuilder::new());
    glyph
        .draw(
            DrawSettings::unhinted(Size::new(size as f32), LocationRef::default()),
            &mut pen,
        )
        .unwrap();
    let skia_path = pen.0.finish().unwrap();
    let mut pix = Pixmap::new(size, size).unwrap();
    let mut paint = Paint::default();
    paint.set_color_rgba8(255, 255, 255, 255);
    paint.anti_alias = true;
    let asc = 1802.0 / 2048.0 * size as f32;
    pix.fill_path(
        &skia_path,
        &paint,
        FillRule::Winding,
        Transform::from_scale(1.0, -1.0).post_translate(0.0, asc),
        None,
    );
    let font_pix: Vec<u8> = pix.data().iter().skip(3).step_by(4).copied().collect();

    let mut inter = 0u64;
    let mut union = 0u64;
    for (&a, &b) in direct_pix.iter().zip(font_pix.iter()) {
        let ba = a >= 128;
        let bb = b >= 128;
        if ba && bb {
            inter += 1;
        }
        if ba || bb {
            union += 1;
        }
    }
    let iou = inter as f64 / union as f64;
    assert!(iou > 0.97, "TTF roundtrip IoU too low: {iou:.4}");
}
