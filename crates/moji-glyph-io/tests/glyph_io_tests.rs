use std::path::Path;

use image::{ColorType, ImageEncoder};
use moji_glyph_io::{
    FontAlignMode, ScriptHint, build_target_glyph, connected_components, edt_2d,
    extract_font_glyph_by_codepoint, load_image_bytes, parse_glyphwiki_reader, zhang_suen_thinning,
};
use moji_kage_engine::{StyleParams, raster::rasterize_doc_glyph as rasterize_glyph};
use moji_kage_format::MemoryGlyphStore;
use moji_kage_format::doc::parse_kage_doc as parse_kage;

#[test]
fn edt_and_sdf_and_skeleton_work_accurately() {
    // 32x32 cross shape
    let size = 32usize;
    let mut bin = vec![false; size * size];
    for y in 4..28 {
        for x in 14..18 {
            bin[y * size + x] = true;
        }
    }
    for y in 14..18 {
        for x in 4..28 {
            bin[y * size + x] = true;
        }
    }

    let dist_out = edt_2d(&bin, size, size, true);
    // Foreground pixel has distance 0
    assert_eq!(dist_out[16 * size + 16], 0.0);
    // Corner pixel (0,0) distance to (4,14) or (14,4) = sqrt(4^2 + 14^2) = sqrt(212) ~ 14.56
    assert!((dist_out[0] - 212.0f32.sqrt()).abs() < 0.05);

    let skel = zhang_suen_thinning(&bin, size, size);
    let skel_count: usize = skel.iter().filter(|&&v| v > 0.5).count();
    assert!(
        skel_count > 30 && skel_count < 70,
        "skel_count={skel_count}"
    );

    let (_labels, cc) = connected_components(&bin, size, size);
    assert_eq!(cc, 1);
}

#[test]
fn image_bytes_importer_normalizes_dark_on_light_png() {
    // Create a 64x64 white PNG with a black horizontal & vertical bar
    let mut rgb = vec![255u8; 64 * 64 * 3];
    for y in 28..36 {
        for x in 12..52 {
            let idx = (y * 64 + x) * 3;
            rgb[idx] = 15;
            rgb[idx + 1] = 15;
            rgb[idx + 2] = 15;
        }
    }
    let mut png_buf = Vec::new();
    let enc = image::codecs::png::PngEncoder::new(&mut png_buf);
    enc.write_image(&rgb, 64, 64, ColorType::Rgb8.into())
        .unwrap();

    let target = load_image_bytes("test-bar", &png_buf, ScriptHint::Kanji).unwrap();
    assert_eq!(target.features_128.size, 128);
    assert_eq!(target.features_64.size, 64);
    assert!(target.features_128.ink_ratio > 0.05);
    assert_eq!(target.features_128.cc_count, 1);
    assert!(target.preview_png_data_url.is_some());
}

#[test]
fn glyphwiki_reader_parses_pipe_dump() {
    let dump = "\
                                  name                                  | related | data
------------------------------------------------------------------------+---------+-----
 u4e00                                                                  | u4e00   | 1:0:0:12:100:188:100
 jgj-000001                                                             | u20004  | 99:0:0:0:0:200:200:u4e00\n\
 empty-glyph                                                            | u20004  |
";
    let ds = parse_glyphwiki_reader(dump.as_bytes()).unwrap();
    assert_eq!(ds.names, ["u4e00", "jgj-000001"]);
    assert_eq!(ds.related_of("jgj-000001"), "u20004");
    assert!(ds.lookup("empty-glyph").is_none());
    assert!(ds.resolves_non_empty("jgj-000001"));
    assert!(!ds.resolves_non_empty("jgj-999999"));
}

#[test]
fn acgjm_alignment_check_when_cache_present() {
    let zip_path =
        Path::new("/home/antigravity/.cache/moji-originals/gj-reference-font/acgjm-20260818.zip");
    if !zip_path.exists() {
        return;
    }
    let ttf_bytes = moji_glyph_io::extract_acgjm_ttf_from_zip(zip_path).unwrap();
    let target = extract_font_glyph_by_codepoint(
        "GJ000001",
        &ttf_bytes,
        0x100000,
        FontAlignMode::EmBox,
        None,
    )
    .unwrap();
    assert!(target.features_128.ink_ratio > 0.05);
    assert!(target.features_128.cc_count >= 1);

    // Also verify build_target_glyph consistency with moji-kage-engine raster
    let g = parse_kage("1:0:0:20:100:180:100$1:0:0:100:20:100:180").unwrap();
    let mask = rasterize_glyph(&g, &MemoryGlyphStore::new(), StyleParams::mincho(), 128);
    let tg = build_target_glyph("cross", mask, ScriptHint::Kanji, 0.0, 1, false);
    assert_eq!(tg.features_128.cc_count, 1);
}
