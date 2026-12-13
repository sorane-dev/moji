use moji_kage_engine::{
    FontStyle, GothicParams, GothicRenderOptions, MinchoParams, RenderOptions, render_gothic_kage,
    render_kage, to_svg_document,
};
use moji_kage_font::{FontBuildOptions, GlyphEntry, build_ttf};
use moji_kage_format::GlyphStore;

pub fn render_mincho_svg_doc(
    kage: &str,
    store: &dyn GlyphStore,
    remove_overlaps: bool,
    size: f64,
) -> Result<String, String> {
    let opts = RenderOptions {
        params: MinchoParams::default(),
        max_depth: 12,
        remove_overlaps,
    };
    let path = render_kage(store, kage, &opts).map_err(|e| e.to_string())?;
    Ok(to_svg_document(&path, size))
}

pub fn render_gothic_svg_doc(
    kage: &str,
    store: &dyn GlyphStore,
    remove_overlaps: bool,
    size: f64,
) -> Result<String, String> {
    let opts = GothicRenderOptions {
        params: GothicParams::default(),
        max_depth: 12,
        remove_overlaps,
    };
    let path = render_gothic_kage(store, kage, &opts).map_err(|e| e.to_string())?;
    Ok(to_svg_document(&path, size))
}

pub fn parse_codepoint_hex(hex: &str) -> Option<char> {
    let s = hex.trim();
    let stripped = s
        .strip_prefix("U+")
        .or_else(|| s.strip_prefix("u+"))
        .or_else(|| s.strip_prefix("0x"))
        .or_else(|| s.strip_prefix("0X"))
        .unwrap_or(s);
    if stripped.is_empty() {
        return None;
    }
    let val = u32::from_str_radix(stripped, 16).ok()?;
    char::from_u32(val)
}

pub fn build_single_glyph_ttf(
    name: &str,
    kage: &str,
    store: &dyn GlyphStore,
    codepoint: Option<char>,
    style: FontStyle,
) -> Result<Vec<u8>, String> {
    let (path, family_name) = if style == FontStyle::Gothic {
        let opts = GothicRenderOptions {
            params: GothicParams::default(),
            max_depth: 12,
            remove_overlaps: false,
        };
        let p = render_gothic_kage(store, kage, &opts).map_err(|e| e.to_string())?;
        (p, format!("Moji KAGE Gothic {name}"))
    } else {
        let opts = RenderOptions {
            params: MinchoParams::default(),
            max_depth: 12,
            remove_overlaps: false,
        };
        let p = render_kage(store, kage, &opts).map_err(|e| e.to_string())?;
        (p, format!("Moji KAGE {name}"))
    };
    let cp = codepoint.unwrap_or('\u{E000}');
    let entry = GlyphEntry {
        name: name.to_string(),
        path,
        codepoints: vec![cp],
        advance_width: None,
        advance_height: None,
        has_overlaps: None,
    };
    let opts = FontBuildOptions {
        family_name,
        style_name: "Regular".to_string(),
        has_overlaps: true,
        ..Default::default()
    };
    build_ttf(&[entry], &[], &opts).map_err(|e| e.to_string())
}
