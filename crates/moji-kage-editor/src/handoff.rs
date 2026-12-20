use std::collections::HashMap;

use base64::{
    Engine as _,
    engine::general_purpose::{URL_SAFE, URL_SAFE_NO_PAD},
};
use moji_kage_engine::FontStyle;
use serde::{Deserialize, Serialize};

pub const FITGAP_HANDOFF_STORAGE_KEY: &str = "moji_fitgap_handoff_v1";
const HANDOFF_TTL_MS: f64 = 900_000.0;

#[derive(Debug, Clone, Default, Serialize, Deserialize, PartialEq)]
pub struct ImportMetrics {
    pub iou: Option<f64>,
    pub aligned_iou: Option<f64>,
    pub chamfer_px: Option<f64>,
    pub cause: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct UrlImportPayload {
    pub v: Option<u8>,
    pub id: String,
    #[serde(default)]
    pub style: Option<String>,
    pub ref_name: Option<String>,
    pub cp: Option<String>,
    pub font_source: Option<String>,
    pub gid: Option<u32>,
    pub kage: String,
    #[serde(default)]
    pub deps: HashMap<String, String>,
    pub metrics: Option<ImportMetrics>,
    pub return_url: Option<String>,
}

pub fn parse_font_style(raw: &str) -> Option<FontStyle> {
    match raw.trim().to_ascii_lowercase().as_str() {
        "gothic" | "gothic-v1" | "gothic-v2" | "gothic-v3" | "gothic-v4" | "gothic-v5"
        | "gothic-v5-bunsen" | "gothic-v6" | "gothic-v6-bunsen" | "gothic-v7"
        | "gothic-v7-bunsen" => Some(FontStyle::Gothic),
        "mincho" | "mincho-v4" | "mincho-v5" | "mincho-v6" | "mincho-v7" | "mincho-v7-bunsen"
        | "mincho-v8" | "mincho-v8-bunsen" | "mincho-v9" | "mincho-v9-bunsen" | "mincho-v10"
        | "mincho-v10-bunsen" => Some(FontStyle::Mincho),
        _ => None,
    }
}

#[derive(Debug, Clone, PartialEq)]
pub struct ImportedGlyphContext {
    pub id: String,
    pub ref_name: Option<String>,
    pub cp: Option<String>,
    pub font_source: Option<String>,
    pub gid: Option<u32>,
    pub return_url: Option<String>,
    pub metrics_summary: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LocalHandoffRef {
    pub id: String,
    pub ref_png_data_url: String,
    pub ts: f64,
}

pub fn format_metrics_summary(metrics: Option<&ImportMetrics>) -> Option<String> {
    let m = metrics?;
    let mut parts = Vec::new();
    if let Some(v) = m.iou {
        parts.push(format!("IoU {v:.3}"));
    }
    if let Some(v) = m.aligned_iou {
        parts.push(format!("Aln {v:.3}"));
    }
    if let Some(v) = m.chamfer_px {
        parts.push(format!("Ch {v:.2}px"));
    }
    if parts.is_empty() {
        None
    } else {
        Some(parts.join(" · "))
    }
}

pub fn decode_import_hash(hash: &str) -> Option<UrlImportPayload> {
    let trimmed = hash.trim().strip_prefix('#').unwrap_or(hash.trim());
    if trimmed.is_empty() {
        return None;
    }
    for part in trimmed.split('&') {
        if let Some(raw_b64) = part.strip_prefix("import=") {
            if raw_b64.is_empty() {
                return None;
            }
            let bytes = URL_SAFE_NO_PAD
                .decode(raw_b64.trim_end_matches('='))
                .or_else(|_| URL_SAFE.decode(raw_b64))
                .ok()?;
            let payload: UrlImportPayload = serde_json::from_slice(&bytes).ok()?;
            if payload.id.trim().is_empty() || payload.kage.trim().is_empty() {
                return None;
            }
            return Some(payload);
        }
    }
    None
}

pub fn parse_kage_query(search: &str, decode: impl Fn(&str) -> String) -> Option<UrlImportPayload> {
    let q = search.trim().strip_prefix('?').unwrap_or(search.trim());
    if q.is_empty() {
        return None;
    }
    let mut kage: Option<String> = None;
    let mut id: Option<String> = None;
    let mut style: Option<String> = None;
    let mut ref_name: Option<String> = None;
    let mut cp: Option<String> = None;
    let mut font_source: Option<String> = None;
    let mut gid: Option<u32> = None;
    let mut return_url: Option<String> = None;

    for pair in q.split('&') {
        if let Some((k, v)) = pair.split_once('=') {
            let val = decode(v);
            if val.is_empty() {
                continue;
            }
            match k {
                "kage" => kage = Some(val),
                "id" => id = Some(val),
                "style" => style = Some(val),
                "ref" | "ref_name" => ref_name = Some(val),
                "cp" => cp = Some(val),
                "source" | "font_source" => font_source = Some(val),
                "gid" => gid = val.parse::<u32>().ok(),
                "return_url" => return_url = Some(val),
                _ => {}
            }
        }
    }

    let kage = kage?;
    if kage.trim().is_empty() {
        return None;
    }
    let id = id
        .filter(|s| !s.trim().is_empty())
        .or_else(|| ref_name.clone())
        .unwrap_or_else(|| "fit-gap-glyph".to_string());

    Some(UrlImportPayload {
        v: Some(1),
        id,
        style,
        ref_name,
        cp,
        font_source,
        gid,
        kage,
        deps: HashMap::new(),
        metrics: None,
        return_url,
    })
}

pub fn sanitize_return_url(raw: &str, current_origin: Option<&str>) -> Option<String> {
    let s = raw.trim();
    if s.is_empty()
        || s.bytes().any(|b| b < 0x20 || b == 0x7f)
        || s.contains('\\')
        || s.starts_with("//")
    {
        return None;
    }
    let lower = s.to_ascii_lowercase();
    if lower.starts_with("javascript:") || lower.starts_with("data:") {
        return None;
    }

    if s == "/fit-gap"
        || s.starts_with("/fit-gap/")
        || s.starts_with("/fit-gap?")
        || s == "../fit-gap"
        || s.starts_with("../fit-gap/")
        || s.starts_with("../fit-gap?")
    {
        return Some(s.to_string());
    }

    if let Some(origin) = current_origin {
        let origin_clean = origin.trim_end_matches('/');
        if !origin_clean.is_empty() && s.starts_with(origin_clean) {
            let rest = &s[origin_clean.len()..];
            if rest == "/fit-gap" || rest.starts_with("/fit-gap/") || rest.starts_with("/fit-gap?")
            {
                return Some(s.to_string());
            }
        }
    }

    None
}

fn decode_uri_component_js(v: &str) -> String {
    js_sys::decode_uri_component(v)
        .ok()
        .and_then(|s| s.as_string())
        .unwrap_or_else(|| v.to_string())
}

pub fn read_url_import_from_window() -> Option<UrlImportPayload> {
    let win = web_sys::window()?;
    if let Ok(hash) = win.location().hash()
        && let Some(payload) = decode_import_hash(&hash)
    {
        return Some(payload);
    }
    if let Ok(search) = win.location().search()
        && let Some(payload) = parse_kage_query(&search, decode_uri_component_js)
    {
        return Some(payload);
    }
    None
}

pub fn read_initial_style_from_window() -> Option<FontStyle> {
    let win = web_sys::window()?;
    let search = win.location().search().ok()?;
    let q = search.trim().strip_prefix('?').unwrap_or(search.trim());
    for pair in q.split('&') {
        if let Some(("style", v)) = pair.split_once('=') {
            let val = decode_uri_component_js(v);
            if let Some(st) = parse_font_style(&val) {
                return Some(st);
            }
        }
    }
    None
}

pub fn load_matching_local_ref_png(id: &str) -> Option<String> {
    let win = web_sys::window()?;
    let Ok(Some(storage)) = win.local_storage() else {
        return None;
    };
    let Ok(Some(raw)) = storage.get_item(FITGAP_HANDOFF_STORAGE_KEY) else {
        return None;
    };
    let rec: LocalHandoffRef = serde_json::from_str(&raw).ok()?;
    if rec.id != id {
        return None;
    }
    let now = js_sys::Date::now();
    if !rec.ts.is_finite() || (now - rec.ts).abs() > HANDOFF_TTL_MS {
        return None;
    }
    if !rec.ref_png_data_url.starts_with("data:image/png;base64,") {
        return None;
    }
    Some(rec.ref_png_data_url)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn decode_import_hash_roundtrips_utf8_and_deps() {
        let payload = UrlImportPayload {
            v: Some(1),
            id: "jmj-015039".into(),
            style: Some("mincho".into()),
            ref_name: Some("mj015039".into()),
            cp: Some("U+6C38".into()),
            font_source: Some("IPAmj".into()),
            gid: Some(15039),
            kage: "1:0:2:40:100:160:100$99:0:0:10:10:190:190:comp-a".into(),
            deps: HashMap::from([
                ("comp-a".into(), "99:0:0:0:0:200:200:comp-b".into()),
                ("comp-b".into(), "1:0:0:20:20:180:180".into()),
            ]),
            metrics: Some(ImportMetrics {
                iou: Some(0.619),
                aligned_iou: Some(0.712),
                chamfer_px: Some(1.36),
                cause: Some("stroke_rendering".into()),
            }),
            return_url: Some("/fit-gap/?cohort=ipamj_kanji_clean&q=%E6%B0%B8".into()),
        };
        let encoded = URL_SAFE_NO_PAD.encode(serde_json::to_vec(&payload).unwrap());
        let decoded = decode_import_hash(&format!("#import={encoded}")).unwrap();
        assert_eq!(decoded, payload);
        assert!(decode_import_hash("#other=123").is_none());
        assert!(decode_import_hash("#import=!!!").is_none());
    }

    #[test]
    fn parse_font_style_and_gothic_handoff_roundtrip() {
        assert_eq!(parse_font_style("gothic"), Some(FontStyle::Gothic));
        assert_eq!(parse_font_style("GOTHIC-V1"), Some(FontStyle::Gothic));
        assert_eq!(parse_font_style("gothic-v2"), Some(FontStyle::Gothic));
        assert_eq!(parse_font_style("gothic-v3"), Some(FontStyle::Gothic));
        assert_eq!(parse_font_style("gothic-v4"), Some(FontStyle::Gothic));
        assert_eq!(parse_font_style("gothic-v5"), Some(FontStyle::Gothic));
        assert_eq!(parse_font_style("gothic-v5-bunsen"), Some(FontStyle::Gothic));
        assert_eq!(parse_font_style("gothic-v6"), Some(FontStyle::Gothic));
        assert_eq!(parse_font_style("gothic-v6-bunsen"), Some(FontStyle::Gothic));
        assert_eq!(parse_font_style("gothic-v7"), Some(FontStyle::Gothic));
        assert_eq!(parse_font_style("gothic-v7-bunsen"), Some(FontStyle::Gothic));
        assert_eq!(parse_font_style("mincho"), Some(FontStyle::Mincho));
        assert_eq!(parse_font_style("mincho-v4"), Some(FontStyle::Mincho));
        assert_eq!(parse_font_style("mincho-v5"), Some(FontStyle::Mincho));
        assert_eq!(parse_font_style("mincho-v6"), Some(FontStyle::Mincho));
        assert_eq!(parse_font_style("mincho-v7"), Some(FontStyle::Mincho));
        assert_eq!(parse_font_style("mincho-v7-bunsen"), Some(FontStyle::Mincho));
        assert_eq!(parse_font_style("mincho-v8"), Some(FontStyle::Mincho));
        assert_eq!(parse_font_style("mincho-v8-bunsen"), Some(FontStyle::Mincho));
        assert_eq!(parse_font_style("mincho-v9"), Some(FontStyle::Mincho));
        assert_eq!(parse_font_style("mincho-v9-bunsen"), Some(FontStyle::Mincho));
        assert_eq!(parse_font_style("mincho-v10"), Some(FontStyle::Mincho));
        assert_eq!(parse_font_style("mincho-v10-bunsen"), Some(FontStyle::Mincho));
        assert_eq!(parse_font_style("unknown"), None);

        let gothic_payload = UrlImportPayload {
            v: Some(1),
            id: "u9b31-j".into(),
            style: Some("gothic".into()),
            ref_name: Some("cid12345".into()),
            cp: Some("U+9B31".into()),
            font_source: Some("NotoSansCJKjp".into()),
            gid: Some(12345),
            kage: "1:0:0:20:20:180:20".into(),
            deps: HashMap::new(),
            metrics: None,
            return_url: Some("/fit-gap/?style=gothic&q=%E9%AC%B1".into()),
        };
        let encoded = URL_SAFE_NO_PAD.encode(serde_json::to_vec(&gothic_payload).unwrap());
        let decoded = decode_import_hash(&format!("#import={encoded}")).unwrap();
        assert_eq!(decoded.style.as_deref(), Some("gothic"));
        assert_eq!(
            decoded.style.as_deref().and_then(parse_font_style),
            Some(FontStyle::Gothic)
        );

        let qp = parse_kage_query("?kage=1:0:0:20:20:180:20&id=u3042&style=gothic", |s| {
            s.to_string()
        })
        .unwrap();
        assert_eq!(qp.style.as_deref(), Some("gothic"));
        assert_eq!(qp.id, "u3042");
    }

    #[test]
    fn sanitize_return_url_allows_only_safe_fit_gap_urls() {
        assert_eq!(
            sanitize_return_url("/fit-gap/?q=test", Some("https://moji.sorane.dev")),
            Some("/fit-gap/?q=test".into())
        );
        assert_eq!(
            sanitize_return_url("../fit-gap/?glyph=IPAmj:10", None),
            Some("../fit-gap/?glyph=IPAmj:10".into())
        );
        assert_eq!(
            sanitize_return_url(
                "https://moji.sorane.dev/fit-gap/?page=2",
                Some("https://moji.sorane.dev")
            ),
            Some("https://moji.sorane.dev/fit-gap/?page=2".into())
        );
        assert_eq!(
            sanitize_return_url(
                "https://evil.example/fit-gap/",
                Some("https://moji.sorane.dev")
            ),
            None
        );
        assert_eq!(sanitize_return_url("//evil.example/fit-gap/", None), None);
        assert_eq!(sanitize_return_url("javascript:alert(1)", None), None);
        assert_eq!(sanitize_return_url("/fit-gap-evil", None), None);
        assert_eq!(sanitize_return_url("/other/path", None), None);
    }
}
