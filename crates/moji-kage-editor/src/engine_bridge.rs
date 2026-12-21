use std::sync::OnceLock;

use moji_kage_engine::{
    FontStyle, GothicParams, GothicRenderOptions, MinchoParams, RenderOptions, StyleParams,
    render_gothic_kage, render_kage, to_svg_document, to_svg_path,
};
use moji_kage_font::{FontBuildOptions, GlyphEntry, build_ttf};
use moji_kage_format::doc::{KageGlyph, expand_doc_glyph};
use moji_kage_format::{GlyphStore, PartSubstitutionConfig};

const PRESET_MINCHO_V10_JSON: &str =
    include_str!("../../../presets/mincho-v10-bunsen.json");
const PRESET_GOTHIC_V7_JSON: &str =
    include_str!("../../../presets/gothic-v7-bunsen.json");
const PART_PROFILES_JSON: &str =
    include_str!("../../../data/part-substitution-profiles.json");

fn parse_preset_params<T: serde::de::DeserializeOwned>(json: &str, label: &str) -> T {
    if let Ok(v) = serde_json::from_str::<serde_json::Value>(json)
        && let Some(inner) = v.get("params")
    {
        return serde_json::from_value(inner.clone())
            .unwrap_or_else(|e| panic!("failed to parse {label} params: {e}"));
    }
    serde_json::from_str(json).unwrap_or_else(|e| panic!("failed to parse {label}: {e}"))
}

pub fn bunsen_mincho_params() -> MinchoParams {
    static PARAMS: OnceLock<MinchoParams> = OnceLock::new();
    *PARAMS.get_or_init(|| parse_preset_params(PRESET_MINCHO_V10_JSON, "mincho-v10-bunsen"))
}

pub fn bunsen_gothic_params() -> GothicParams {
    static PARAMS: OnceLock<GothicParams> = OnceLock::new();
    *PARAMS.get_or_init(|| parse_preset_params(PRESET_GOTHIC_V7_JSON, "gothic-v7-bunsen"))
}

pub fn bunsen_style_params(style: FontStyle) -> StyleParams {
    StyleParams {
        style,
        mincho: bunsen_mincho_params(),
        gothic: bunsen_gothic_params(),
        wireframe_half_width: 1.6,
    }
}

pub fn default_parts_config() -> PartSubstitutionConfig {
    static CONFIG: OnceLock<PartSubstitutionConfig> = OnceLock::new();
    CONFIG
        .get_or_init(|| {
            serde_json::from_str(PART_PROFILES_JSON)
                .expect("failed to parse part-substitution-profiles.json")
        })
        .clone()
}

pub fn has_cutout_strokes(glyph: &KageGlyph, store: &dyn GlyphStore) -> bool {
    expand_doc_glyph(glyph, store, 16)
        .strokes
        .iter()
        .any(|s| s.is_cutout())
}

pub fn render_combined_svg_path(
    kage: &str,
    store: &dyn GlyphStore,
    style: FontStyle,
) -> Option<String> {
    let path = match style {
        FontStyle::Mincho => {
            let opts = RenderOptions {
                params: bunsen_mincho_params(),
                max_depth: 16,
                remove_overlaps: false,
            };
            render_kage(store, kage, &opts).ok()?
        }
        FontStyle::Gothic => {
            let opts = GothicRenderOptions {
                params: bunsen_gothic_params(),
                max_depth: 16,
                remove_overlaps: false,
            };
            render_gothic_kage(store, kage, &opts).ok()?
        }
        FontStyle::Wireframe => return None,
    };
    let d = to_svg_path(&path);
    if d.is_empty() { None } else { Some(d) }
}

pub fn render_mincho_svg_doc(
    kage: &str,
    store: &dyn GlyphStore,
    remove_overlaps: bool,
    size: f64,
) -> Result<String, String> {
    let opts = RenderOptions {
        params: bunsen_mincho_params(),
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
        params: bunsen_gothic_params(),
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
            params: bunsen_gothic_params(),
            max_depth: 12,
            remove_overlaps: false,
        };
        let p = render_gothic_kage(store, kage, &opts).map_err(|e| e.to_string())?;
        (p, format!("Bunsen Gothic {name}"))
    } else {
        let opts = RenderOptions {
            params: bunsen_mincho_params(),
            max_depth: 12,
            remove_overlaps: false,
        };
        let p = render_kage(store, kage, &opts).map_err(|e| e.to_string())?;
        (p, format!("Bunsen Mincho {name}"))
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
        version_str: "Version 0.9.0-dev".to_string(),
        has_overlaps: true,
        ..Default::default()
    };
    build_ttf(&[entry], &[], &opts).map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_engine::{render_doc_glyph, rendered_to_svg};
    use moji_kage_format::doc::parse_kage_lossy;
    use moji_kage_format::{
        MemoryGlyphStore, PartSubstitutionProfile, PartSubstitutionRule, ProfiledGlyphStore,
        VersionSelector, expand_glyph,
    };
    use std::collections::BTreeMap;

    #[test]
    fn preview_and_font_build_expansion_match_under_part_profile() {
        let mut store = MemoryGlyphStore::new();
        store.insert("part", "1:0:0:20:30:180:30");
        store.insert("part@4", "1:0:0:20:70:180:70");
        store.insert("alias_p", "99:0:0:0:0:200:200:part@4");
        store.insert(
            "parent",
            "99:20:0:10:15:185:185:alias_p:0:0:0$1:0:0:40:150:160:150",
        );

        let mut custom_parts = BTreeMap::new();
        custom_parts.insert("part_fixed".to_string(), "1:0:0:20:110:180:110".to_string());
        let mut cfg = PartSubstitutionConfig::default();
        cfg.profiles.insert(
            "swap_v4".to_string(),
            PartSubstitutionProfile {
                rules: vec![PartSubstitutionRule {
                    source: "part".to_string(),
                    selector: VersionSelector::Range {
                        min: Some(4),
                        max: Some(6),
                        include_latest: false,
                    },
                    target: "part_fixed".to_string(),
                    note: None,
                }],
                custom_parts,
                ..Default::default()
            },
        );
        let prof = cfg.resolve_profile(Some("swap_v4")).unwrap();

        let kage_str = store.get("parent").unwrap().to_string();
        let (doc, _) = parse_kage_lossy(&kage_str);

        // Baseline (no profile) vs active profile on the same shared store:
        let s_none = ProfiledGlyphStore::new(&store, None);
        let s_swap = ProfiledGlyphStore::new(&store, Some(&prof));

        let exp_none = expand_glyph(&s_none, "parent", 12);
        let exp_swap = expand_glyph(&s_swap, "parent", 12);
        assert!(exp_none.substitutions.is_empty());
        assert_eq!(exp_swap.substitutions.len(), 1);
        assert_eq!(
            exp_swap.substitutions[0].source_resolved_key.as_deref(),
            Some("part@4")
        );
        assert_eq!(
            exp_swap.substitutions[0].target_resolved_key.as_deref(),
            Some("part_fixed")
        );

        // Preview renderer (`render_doc_glyph`) and engine builder (`render_mincho_svg_doc`)
        // use identical expansion & outlines under `s_swap` and diverge cleanly from `s_none`:
        let prev_none = render_doc_glyph(&doc, &s_none, bunsen_style_params(FontStyle::Mincho));
        let prev_swap = render_doc_glyph(&doc, &s_swap, bunsen_style_params(FontStyle::Mincho));
        assert_ne!(
            rendered_to_svg(&prev_none, 200),
            rendered_to_svg(&prev_swap, 200)
        );

        let cli_svg_swap = render_mincho_svg_doc(&kage_str, &s_swap, false, 200.0).unwrap();
        let ttf_swap =
            build_single_glyph_ttf("parent", &kage_str, &s_swap, Some('漢'), FontStyle::Mincho)
                .unwrap();
        let face = ttf_parser::Face::parse(&ttf_swap, 0).unwrap();
        let gid = face.glyph_index('漢').unwrap();
        let ttf_bbox = face.glyph_bounding_box(gid).unwrap();

        let cli_svg_none = render_mincho_svg_doc(&kage_str, &s_none, false, 200.0).unwrap();
        let ttf_none =
            build_single_glyph_ttf("parent", &kage_str, &s_none, Some('漢'), FontStyle::Mincho)
                .unwrap();
        let face_none = ttf_parser::Face::parse(&ttf_none, 0).unwrap();
        let gid_none = face_none.glyph_index('漢').unwrap();
        let ttf_bbox_none = face_none.glyph_bounding_box(gid_none).unwrap();

        assert_ne!(cli_svg_none, cli_svg_swap);
        // Moved stroke from y=70 to y=110 raises top edge (lowers y_max in font up-axis coordinates)
        assert!(ttf_bbox.y_max < ttf_bbox_none.y_max);
    }

    #[test]
    fn embedded_bunsen_presets_and_parts_profile_load() {
        assert_ne!(bunsen_mincho_params(), MinchoParams::default());
        assert_ne!(bunsen_gothic_params(), GothicParams::default());
        let cfg = default_parts_config();
        let prof = cfg.resolve_profile(Some("bunsen-aesthetic")).unwrap();
        assert_eq!(prof.rules.len(), 47);
    }

    #[test]
    fn cutout_glyph_combined_svg_contains_outer_and_inner_contours() {
        let store = MemoryGlyphStore::new();
        let kage = "1:0:0:100:50:100:150$0:94:0:20:20:180:180";
        let (doc, _) = parse_kage_lossy(kage);
        assert!(has_cutout_strokes(&doc, &store));

        let mincho_d = render_combined_svg_path(kage, &store, FontStyle::Mincho).unwrap();
        assert!(
            mincho_d.matches('M').count() >= 2,
            "expected outer disc and inner cutout subpaths in mincho SVG path"
        );
        let gothic_d = render_combined_svg_path(kage, &store, FontStyle::Gothic).unwrap();
        assert!(
            gothic_d.matches('M').count() >= 2,
            "expected outer disc and inner cutout subpaths in gothic SVG path"
        );
        assert!(render_combined_svg_path(kage, &store, FontStyle::Wireframe).is_none());
    }

    #[test]
    fn single_glyph_ttf_uses_ofl_metadata() {
        let store = MemoryGlyphStore::new();
        let ttf = build_single_glyph_ttf(
            "demo",
            "1:0:0:20:100:180:100",
            &store,
            Some('一'),
            FontStyle::Mincho,
        )
        .unwrap();
        let face = ttf_parser::Face::parse(&ttf, 0).unwrap();
        let mut names = Vec::new();
        for name in face.names() {
            if let Some(s) = name.to_string() {
                names.push((name.name_id, s));
            }
        }
        assert!(
            names.iter().any(|(id, s)| *id == 1 && s.contains("Bunsen Mincho")),
            "expected Bunsen Mincho family name, got {names:?}"
        );
        assert!(
            names
                .iter()
                .any(|(id, s)| *id == 13 && s.contains("SIL Open Font License")),
            "expected SIL Open Font License in name ID 13, got {names:?}"
        );
    }
}
