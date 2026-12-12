use moji_kage::ComponentStore;
use moji_kage_engine::{
    render_kage, to_svg_document, to_svg_path, MinchoParams, RenderOptions,
};
use moji_kage_font::{build_ttf, FontBuildOptions, GlyphEntry};
use moji_kage_format::GlyphStore;

pub struct ComponentStoreAdapter<'a>(pub &'a dyn ComponentStore);

impl<'a> GlyphStore for ComponentStoreAdapter<'a> {
    fn get(&self, name: &str) -> Option<&str> {
        self.0.get(name)
    }
}

pub fn render_mincho_v2_svg_d(
    kage: &str,
    store: &dyn ComponentStore,
    remove_overlaps: bool,
) -> Result<String, String> {
    let adapter = ComponentStoreAdapter(store);
    let opts = RenderOptions {
        params: MinchoParams::default(),
        max_depth: 12,
        remove_overlaps,
    };
    let path = render_kage(&adapter, kage, &opts).map_err(|e| e.to_string())?;
    Ok(to_svg_path(&path))
}

pub fn render_mincho_v2_svg_doc(
    kage: &str,
    store: &dyn ComponentStore,
    remove_overlaps: bool,
    size: f64,
) -> Result<String, String> {
    let adapter = ComponentStoreAdapter(store);
    let opts = RenderOptions {
        params: MinchoParams::default(),
        max_depth: 12,
        remove_overlaps,
    };
    let path = render_kage(&adapter, kage, &opts).map_err(|e| e.to_string())?;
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
    store: &dyn ComponentStore,
    codepoint: Option<char>,
) -> Result<Vec<u8>, String> {
    let adapter = ComponentStoreAdapter(store);
    let opts = RenderOptions {
        params: MinchoParams::default(),
        max_depth: 12,
        remove_overlaps: false,
    };
    let path = render_kage(&adapter, kage, &opts).map_err(|e| e.to_string())?;
    let cp = codepoint.unwrap_or('\u{E000}');
    let entry = GlyphEntry {
        name: name.to_string(),
        path,
        codepoints: vec![cp],
        advance_width: None,
        advance_height: None,
    };
    let opts = FontBuildOptions {
        family_name: format!("Moji KAGE {name}"),
        style_name: "Regular".to_string(),
        has_overlaps: true,
        ..Default::default()
    };
    build_ttf(&[entry], &[], &opts).map_err(|e| e.to_string())
}
