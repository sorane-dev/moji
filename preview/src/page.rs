use std::collections::BTreeMap;
use std::fmt::Write;

use super::{Detail, Relation, Version, detail_path};

pub(super) struct VersionView<'a> {
    pub choices: &'a [Version],
    pub selected: &'a Version,
    pub pinned: bool,
    pub editorial: bool,
}

pub(super) fn escape(value: &str) -> String {
    value
        .replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('"', "&quot;")
        .replace('\'', "&#39;")
}

fn link(
    value: &str,
    namespace: Option<&str>,
    version: Option<&str>,
    compare: Option<&str>,
) -> String {
    let mut url = url::form_urlencoded::Serializer::new(String::from("/search?"));
    url.append_pair("q", value);
    for (key, value) in [
        ("namespace", namespace),
        ("version", version),
        ("compare", compare),
    ] {
        if let Some(value) = value {
            url.append_pair(key, value);
        }
    }
    escape(&url.finish())
}

fn glyph(value: &str) -> Option<String> {
    value
        .split(' ')
        .map(|part| char::from_u32(u32::from_str_radix(part.strip_prefix("U+")?, 16).ok()?))
        .collect()
}

fn shown(namespace: &str, value: &str) -> String {
    if namespace == "unicode" {
        return glyph(value).unwrap_or_else(|| value.to_owned());
    }
    value.to_owned()
}

pub(super) fn kind(value: &str) -> &str {
    match value {
        "japanese_new_form" => "日本語の新旧字体",
        "semantic_variant" => "意味上の異体",
        "specialized_semantic_variant" => "特定用途の異体",
        "traditional_variant" => "繁体字",
        "simplified_variant" => "簡体字",
        "compatibility_variant" => "互換漢字",
        "variant_equivalent" => "異体字対応",
        "gj_substitution" => "GJ 代替変換（異体字）",
        "gj_approximation" => "GJ 代替変換（近似字）",
        "mj_substitution" => "MJ 代替変換（異体字）",
        "mj_approximation" => "MJ 代替変換（近似字）",
        "legacy_citation" => "旧注釈の対応（検証用）",
        "registered_ivs" => "登録 IVS",
        "mj_mapping" => "MJ 図形との対応",
        "shrink" => "縮退先",
        "listed_glyph" => "公式一覧に収録",
        "provisional_encoding" => "暫定符号",
        _ => value,
    }
}

pub(super) fn source(value: &str) -> &str {
    match value {
        "joyo" => "常用漢字表",
        "unicode-unihan" => "Unihan",
        "unicode-ivd" => "Unicode IVD",
        "mj-shrink" => "IPA の MJ 縮退マップ",
        "mj-list" => "IPA の MJ 文字情報一覧表",
        "gj-repertoire" => "行政事務標準文字の図形一覧",
        "gj-reference-font" => "参照フォントの同梱表",
        "gj-substitute-map" => "デジタル庁 代替マップ 1.0版（GJ 表）",
        "gj-substitute-map-mj" => "デジタル庁 代替マップ 1.0版（MJ 表）",
        "mozc-variants" => "Mozc 異体字ルール",
        "opencc-variants" => "OpenCC 日本語新字体辞書",
        "nijl-variants" => "国書データベース異体字リスト",
        "gjs-v2n" => "gjs の旧注釈",
        _ => value,
    }
}

fn locator_href(relation: &Relation) -> Option<String> {
    let uri = url::Url::parse(relation.uri.as_deref()?).ok()?;
    if uri.scheme() != "https" {
        return None;
    }
    let mut uri = uri;
    if uri.path().ends_with(".pdf")
        && let Some(page) = relation
            .locator
            .strip_prefix("page:")
            .and_then(|locator| locator.split(':').next())
        && page.parse::<u32>().is_ok()
    {
        uri.set_fragment(Some(&format!("page={page}")));
    }
    Some(uri.into())
}

fn resolve_glyph_text(
    namespace: &str,
    value: &str,
    gj_pua_map: &BTreeMap<String, String>,
) -> Option<String> {
    match namespace {
        "unicode" | "gj-pua-20260818" => glyph(value),
        "gj" => gj_pua_map.get(value).and_then(|pua| glyph(pua)),
        _ => None,
    }
}

fn glyph_span(text: &str) -> String {
    let escaped = escape(text);
    format!("<span class=\"bunsen-glyph\" data-bunsen-glyph=\"{escaped}\">{escaped}</span>")
}

pub(super) fn identifier_link(namespace: &str, value: &str, version: Option<&str>) -> String {
    let empty = BTreeMap::new();
    identifier_link_with_pua(namespace, value, version, &empty)
}

pub(super) fn identifier_link_with_pua(
    namespace: &str,
    value: &str,
    version: Option<&str>,
    gj_pua_map: &BTreeMap<String, String>,
) -> String {
    let href = if namespace == "gj-pua-20260818" {
        link(value, Some(namespace), version, None)
    } else {
        let mut href = detail_path(value);
        if let Some(version) = version {
            href = url::form_urlencoded::Serializer::new(format!("{href}?"))
                .append_pair("version", version)
                .finish();
        }
        escape(&href)
    };
    let inner = match (namespace, resolve_glyph_text(namespace, value, gj_pua_map)) {
        ("gj", Some(ch)) => format!("{} {}", glyph_span(&ch), escape(value)),
        ("unicode" | "gj-pua-20260818", Some(ch)) => glyph_span(&ch),
        _ => escape(&shown(namespace, value)),
    };
    format!(
        "<a class=\"identifier\" href=\"{href}\" title=\"{}\">{inner}</a>",
        escape(value),
    )
}

fn relation_row(
    out: &mut String,
    relation: &Relation,
    version: Option<&str>,
    editorial_base: Option<&str>,
    gj_pua_map: &BTreeMap<String, String>,
) {
    let label = escape(kind(&relation.kind));
    out.push_str("<tr><td>");
    if relation.kind == "registered_ivs" {
        let _ = write!(out, "<a href=\"/glossary/#ivs\">{label}</a>");
    } else {
        out.push_str(&label);
    }
    let _ = write!(
        out,
        "</td><td>{}",
        identifier_link_with_pua(
            &relation.subject_namespace,
            &relation.subject_value,
            version,
            gj_pua_map,
        )
    );
    if let (Some(scope), Some(value)) = (&relation.object_namespace, &relation.object_value) {
        let _ = write!(
            out,
            " <span aria-label=\"から\">→</span> {}",
            identifier_link_with_pua(scope, value, version, gj_pua_map)
        );
        if scope == "gj-pua-20260818" {
            out.push_str("<small>2026-08-18 版</small>");
        }
    }
    let name = escape(source(&relation.source_key));
    let citation = locator_href(relation).map_or_else(
        || name.clone(),
        |uri| format!("<a href=\"{}\">{name}</a>", escape(&uri)),
    );
    let location = relation
        .locator
        .strip_prefix("page:")
        .map(|location| ("PDF", location))
        .or_else(|| {
            relation
                .locator
                .strip_prefix("characters-map.pdf:page:")
                .map(|location| ("同梱 PDF", location))
        })
        .and_then(|(label, location)| {
            location
                .split(':')
                .next()
                .map(|page| format!("{label} {page}ページ"))
        })
        .unwrap_or_else(|| relation.locator.clone());
    let _ = write!(
        out,
        "</td><td>{citation} <span class=\"version\">{}</span><small title=\"{}\">{}</small><small>{}</small>",
        escape(&relation.source_version),
        escape(&relation.locator),
        escape(&location),
        escape(&relation.terms)
    );
    if let Some(base) = editorial_base {
        let query = url::form_urlencoded::Serializer::new(String::new())
            .append_pair("claim", &relation.claim_id.to_string())
            .append_pair("version", base)
            .finish();
        let _ = write!(
            out,
            "<small><a href=\"/editorial/propose?{}\">この記載の訂正を提案</a></small>",
            escape(&query)
        );
    }
    out.push_str("</td></tr>");
}

fn cluster_compare_query(members: &[String]) -> Option<String> {
    let mut chars = String::new();
    let mut count = 0usize;
    for member in members {
        if member.starts_with("U+")
            && let Some(text) = glyph(member)
        {
            chars.push_str(&text);
            count += 1;
            if count >= 16 {
                break;
            }
        }
    }
    (count >= 2).then_some(chars)
}

fn collection_badge_class(collection: &str) -> &'static str {
    if collection.contains("Adobe-Japan1") {
        "collection-badge collection-badge-aj1"
    } else if collection.contains("Moji_Joho") {
        "collection-badge collection-badge-mj"
    } else {
        "collection-badge"
    }
}

fn render_pitfall_badges(
    out: &mut String,
    badges: &[moji_search_core::diagnostics::PitfallBadge],
    linked_version: Option<&str>,
) {
    use moji_search_core::diagnostics::PitfallSeverity;
    if badges.is_empty() {
        return;
    }
    out.push_str("<div class=\"pitfall-badges\" aria-label=\"開発・DTP 注意点\">");
    for badge in badges {
        let sev_cls = match badge.severity {
            PitfallSeverity::Warn => "pitfall-badge pitfall-badge-warn",
            PitfallSeverity::Info => "pitfall-badge pitfall-badge-info",
        };
        if let Some(target_cp) = badge.link_cp {
            let target_val = format!("U+{target_cp:04X}");
            let mut href = detail_path(&target_val);
            if let Some(v) = linked_version {
                href = url::form_urlencoded::Serializer::new(format!("{href}?"))
                    .append_pair("version", v)
                    .finish();
            }
            let _ = write!(
                out,
                "<a class=\"{sev_cls}\" href=\"{}\" title=\"{}\">{}</a>",
                escape(&href),
                escape(&badge.detail),
                escape(&badge.label),
            );
        } else {
            let _ = write!(
                out,
                "<span class=\"{sev_cls}\" title=\"{}\">{}</span>",
                escape(&badge.detail),
                escape(&badge.label),
            );
        }
    }
    out.push_str("</div>");
}

fn render_jp90_compare(
    out: &mut String,
    base_cp: u32,
    info: moji_search_core::diagnostics::Jp90Info,
) {
    let jp04_glyph = glyph(info.jp04_ivs).unwrap_or_default();
    let jp90_glyph = glyph(info.jp90_ivs).unwrap_or_default();
    let _ = write!(
        out,
        "<section class=\"panel jp90-compare\" aria-label=\"JIS2004 / JIS90 字形比較\">\
         <h2>JIS2004 / JIS90 字形比較 <small>区点 {} · U+{base_cp:04X}</small></h2>\
         <div class=\"jp90-grid\">\
         <div class=\"jp90-card\">\
         <span class=\"jp90-label\">JIS X 0213:2004（現行既定）</span>\
         <div class=\"jp90-glyph bunsen-glyph\" data-bunsen-glyph=\"{}\">{}</div>\
         <code>{}</code>\
         {}\
         </div>\
         <div class=\"jp90-card\">\
         <span class=\"jp90-label\">JIS X 0208:1990（jp90 旧字形）</span>\
         <div class=\"jp90-glyph bunsen-glyph\" data-bunsen-glyph=\"{}\">{}</div>\
         <code>{}</code>\
         {}\
         </div>\
         </div>\
         <p class=\"secondary\">IVS 付きの符号列で字形を明示指定できます。対応フォント以外では両者が同じ字形に見えることがあります。</p>\
         </section>",
        escape(info.jis_cell),
        escape(&jp04_glyph),
        escape(&jp04_glyph),
        escape(info.jp04_ivs),
        copy_button(&jp04_glyph, "2004 字形をコピー"),
        escape(&jp90_glyph),
        escape(&jp90_glyph),
        escape(info.jp90_ivs),
        copy_button(&jp90_glyph, "90 字形をコピー"),
    );
}

fn render_cp932_cell_text(cp: u32) -> (String, String) {
    use moji_search_core::diagnostics::{Cp932Class, cp932_lookup};
    let info = cp932_lookup(cp);
    let hex = info.hex_string().unwrap_or_else(|| "不可".to_owned());
    let note = match info.class {
        Cp932Class::NonRoundtrip { roundtrip_cp } => {
            let rt_ch = char::from_u32(roundtrip_cp)
                .map(|c| c.to_string())
                .unwrap_or_else(|| format!("U+{roundtrip_cp:04X}"));
            format!("往復不可（→ {rt_ch}）")
        }
        _ => info.label_ja().to_owned(),
    };
    (hex, note)
}

fn jis_badge_summary(mask: u32, jis_level: u8) -> String {
    use moji_search_core::charset::{BIT_GJ, BIT_JINMEI, BIT_JISX0213, BIT_JOYO, BIT_MJ};
    let mut parts: Vec<&str> = Vec::new();
    if (mask & BIT_JOYO) != 0 {
        parts.push("常用");
    }
    if (mask & BIT_JINMEI) != 0 {
        parts.push("人名用");
    }
    if (mask & BIT_JISX0213) != 0 || (1..=4).contains(&jis_level) {
        parts.push(match jis_level {
            1 => "JIS第1水準",
            2 => "JIS第2水準",
            3 => "JIS第3水準",
            4 => "JIS第4水準",
            _ => "JIS X 0213",
        });
    }
    if (mask & BIT_MJ) != 0 {
        parts.push("MJ");
    }
    if (mask & BIT_GJ) != 0 {
        parts.push("GJ");
    }
    parts.join(" / ")
}

fn tray_add_button(
    id: &str,
    glyph_text: &str,
    cp932: &str,
    jis: &str,
    label: &str,
    compact: bool,
) -> String {
    let cls = if compact {
        "tray-add-btn tray-add-btn-compact"
    } else {
        "tray-add-btn"
    };
    format!(
        "<button type=\"button\" class=\"{cls}\" data-tray-add data-tray-id=\"{}\" data-tray-glyph=\"{}\" data-tray-cp932=\"{}\" data-tray-jis=\"{}\" title=\"作業かごに入れる\">{}</button>",
        escape(id),
        escape(glyph_text),
        escape(cp932),
        escape(jis),
        escape(label),
    )
}

fn tray_script(editorial: bool) -> &'static str {
    if editorial {
        ""
    } else {
        "<script type=\"module\" src=\"/search/tray.mjs\"></script>"
    }
}

fn cluster(
    out: &mut String,
    detail: &Detail,
    version: Option<&str>,
    editorial: bool,
    gj_pua_map: &BTreeMap<String, String>,
) {
    out.push_str("<section class=\"panel\"><div class=\"panel-head-row\"><h2>異体字クラスタ</h2>");
    if let Some(cmp_q) = cluster_compare_query(&detail.cluster) {
        let mut ser = url::form_urlencoded::Serializer::new(String::from("/search?"));
        ser.append_pair("q", &cmp_q);
        if let Some(v) = version {
            ser.append_pair("version", v);
        }
        let _ = write!(
            out,
            "<a class=\"tool-link\" href=\"{}\">クラスタ内をまとめて比較</a>",
            escape(&ser.finish())
        );
    }
    out.push_str("</div><p class=\"secondary\"><a href=\"/glossary/#variant\">異体字クラスタとは</a></p>");
    if detail.cluster.is_empty() {
        out.push_str("<p class=\"secondary\">この版にクラスタの記録はありません。</p>");
    } else {
        out.push_str("<ul class=\"glyph-card-grid\">");
        for member in &detail.cluster {
            let ns = if member.starts_with("GJ")
                && member.len() == 8
                && member.as_bytes()[2..].iter().all(u8::is_ascii_digit)
            {
                "gj"
            } else if member.starts_with("MJ")
                && member.len() == 8
                && member.as_bytes()[2..].iter().all(u8::is_ascii_digit)
            {
                "mj"
            } else {
                "unicode"
            };
            let resolved = resolve_glyph_text(ns, member, gj_pua_map);
            let copy_val = resolved.as_deref().unwrap_or(member.as_str());
            let mut href = detail_path(member);
            if let Some(v) = version {
                href = url::form_urlencoded::Serializer::new(format!("{href}?"))
                    .append_pair("version", v)
                    .finish();
            }
            let glyph_html = resolved
                .as_deref()
                .map(|ch| {
                    let e = escape(ch);
                    format!("<span class=\"glyph-card-glyph bunsen-glyph\" data-bunsen-glyph=\"{e}\">{e}</span>")
                })
                .unwrap_or_else(|| {
                    format!("<span class=\"glyph-card-code\">{}</span>", escape(member))
                });
            let tray_btn = if editorial {
                String::new()
            } else {
                let g_str = resolved.as_deref().unwrap_or("");
                format!(" {}", tray_add_button(member, g_str, "", "", "+ かご", true))
            };
            let _ = write!(
                out,
                "<li class=\"glyph-card\">\
                 <a class=\"glyph-card-link\" href=\"{}\" title=\"{}\">{glyph_html}</a>\
                 <div class=\"glyph-card-meta\"><code>{}</code></div>\
                 <div class=\"glyph-card-actions\">{}{tray_btn}</div>\
                 </li>",
                escape(&href),
                escape(member),
                escape(member),
                copy_button(copy_val, "コピー"),
            );
        }
        out.push_str("</ul>");
    }
    out.push_str("</section>");
}

fn difference(
    out: &mut String,
    detail: &Detail,
    version: &Version,
    other: &Detail,
    gj_pua_map: &BTreeMap<String, String>,
) {
    let _ = write!(
        out,
        "<section class=\"panel\" id=\"comparison\"><h2>版の差分</h2><p class=\"secondary\">{}から選択中の版への変更</p>",
        escape(&version.label)
    );
    for (label, from, to) in [
        ("追加された記載", other, detail),
        ("表示から外れた記載", detail, other),
    ] {
        let changed: Vec<_> = to
            .relations
            .iter()
            .filter(|relation| {
                !from
                    .relations
                    .iter()
                    .any(|old| old.claim_id == relation.claim_id)
            })
            .collect();
        if !changed.is_empty() {
            let _ = write!(
                out,
                "<h3>{label}</h3><div class=\"table-scroll\"><table><thead><tr><th scope=\"col\">種別</th><th scope=\"col\">対応</th><th scope=\"col\">出典</th></tr></thead><tbody>"
            );
            for relation in changed {
                relation_row(out, relation, Some(&to.version), None, gj_pua_map);
            }
            out.push_str("</tbody></table></div>");
        }
    }
    if detail.cluster == other.cluster {
        out.push_str("<p>クラスタの所属は同じです。</p>");
    } else {
        let _ = write!(
            out,
            "<p>クラスタの所属が変わりました。</p><p class=\"secondary\">比較元の所属 {} ／ 選択中の版の所属 {}</p>",
            escape(&other.cluster.join("、")),
            escape(&detail.cluster.join("、"))
        );
    }
    out.push_str("</section>");
}

fn webmcp_script(editorial: bool) -> &'static str {
    if editorial {
        ""
    } else {
        "<script type=\"module\" src=\"/search/webmcp.mjs\"></script>"
    }
}

fn bunsen_font_script(editorial: bool) -> &'static str {
    if editorial {
        ""
    } else {
        "<script type=\"module\" src=\"/search/bunsen-font.mjs\"></script>"
    }
}

fn char_actions_script(editorial: bool) -> &'static str {
    if editorial {
        ""
    } else {
        "<script type=\"module\" src=\"/search/char-actions.mjs\"></script>"
    }
}

fn search_suggest_script(editorial: bool) -> &'static str {
    if editorial {
        ""
    } else {
        "<script type=\"module\" src=\"/search/search-suggest.mjs\"></script>"
    }
}

fn reading_type_label(ty: &str) -> &str {
    match ty {
        "on" => "音読み",
        "kun" => "訓読み",
        "pinyin" => "ピンイン",
        "jyutping" => "粤拼",
        "hangul" => "ハングル",
        "hanviet" => "漢越音",
        "tang" => "中古音",
        "bopomofo" => "注音",
        _ => ty,
    }
}

fn admin_system_label(sys: &str) -> &str {
    match sys {
        "koseki" => "戸籍統一文字",
        "juki" => "住基ネット統一文字",
        "toki" => "登記統一文字",
        "x0213" | "jisx0213" => "JIS X 0213",
        "jisx0212" => "JIS X 0212",
        "mj" => "MJ 文字図形名",
        "gj" => "GJ 文字図形名",
        "gj_pua" => "GJ 暫定私用符号",
        "joyo" => "常用漢字",
        "jinmei" => "人名用漢字",
        "cangjie" => "倉頡コード",
        _ => sys,
    }
}

fn dict_code_label(code: &str) -> &str {
    match code {
        "morohashi" | "daikanwa" => "大漢和辞典",
        "kangxi" => "康熙字典",
        "nelson" => "Nelson",
        "hanyu" => "漢語大字典",
        "matthews" => "Matthews",
        "karlgren" => "Karlgren",
        "sbgy" => "宋本廣韻",
        _ => code,
    }
}

fn render_charset_badges(out: &mut String, mask: u32, jis_level: u8) {
    use moji_search_core::charset::{BIT_GJ, BIT_JINMEI, BIT_JISX0213, BIT_JOYO, BIT_MJ};
    let mut badges: Vec<(&str, String)> = Vec::new();
    if (mask & BIT_JOYO) != 0 {
        badges.push(("joyo", "常用漢字".to_owned()));
    }
    if (mask & BIT_JINMEI) != 0 {
        badges.push(("jinmei", "人名用漢字".to_owned()));
    }
    if (mask & BIT_JISX0213) != 0 || (1..=4).contains(&jis_level) {
        let label = match jis_level {
            1 => "JIS 第1水準".to_owned(),
            2 => "JIS 第2水準".to_owned(),
            3 => "JIS 第3水準".to_owned(),
            4 => "JIS 第4水準".to_owned(),
            _ => "JIS X 0213".to_owned(),
        };
        badges.push(("x0213", label));
    }
    if (mask & BIT_MJ) != 0 {
        badges.push(("mj", "MJ".to_owned()));
    }
    if (mask & BIT_GJ) != 0 {
        badges.push(("gyosei", "行政事務標準文字 (GJ)".to_owned()));
    }
    if badges.is_empty() {
        return;
    }
    out.push_str("<div class=\"charset-membership-summary\" aria-label=\"収録規格\">");
    for (attr, label) in badges {
        let _ = write!(
            out,
            "<span class=\"membership-badge\" data-charset=\"{attr}\">{}</span>",
            escape(&label)
        );
    }
    out.push_str("</div>");
}

fn format_utf8_hex(text: &str) -> String {
    text.as_bytes()
        .iter()
        .map(|b| format!("{b:02X}"))
        .collect::<Vec<_>>()
        .join(" ")
}

fn format_utf16_hex(text: &str) -> String {
    text.encode_utf16()
        .map(|u| format!("{u:04X}"))
        .collect::<Vec<_>>()
        .join(" ")
}

fn format_html_entities(text: &str) -> String {
    text.chars()
        .map(|c| format!("&#x{:X};", c as u32))
        .collect::<Vec<_>>()
        .join("")
}

fn copy_button(text: &str, label: &str) -> String {
    format!(
        "<button type=\"button\" class=\"copy-btn\" data-copy-text=\"{}\">{}</button>",
        escape(text),
        escape(label)
    )
}

fn render_search_form(
    out: &mut String,
    input: &str,
    view: &VersionView<'_>,
    selected_charsets: &[moji_search_core::charset::CharsetId],
    show_examples: bool,
) {
    let selected = view.selected;
    if view.editorial {
        out.push_str("<form method=\"get\" action=\"/search\">");
    } else {
        out.push_str("<form method=\"get\" action=\"/search\" toolname=\"open_character_search\" tooldescription=\"Open the moji character search results page for a character, Unicode codepoint, IVS, MJ/GJ figure code, reading, stroke count or range, radical+stroke, meaning, or dictionary/code reference.\" toolautosubmit>");
    }
    out.push_str("<div class=\"suggest-field\"><label for=\"search\">文字・符号・読み・画数・部首.画数・意味・複数字比較</label><input id=\"search\" name=\"q\" maxlength=\"80\" required autocomplete=\"off\" role=\"combobox\" aria-autocomplete=\"list\" aria-expanded=\"false\" aria-controls=\"search-suggest-list\" placeholder=\"例　壹、かん、かん 12、85.11、10-12、water、斎齋斉、GJ000001\" toolparamdescription=\"Character, Unicode codepoint, IVS sequence, MJ/GJ figure code, reading, reading+stroke, radical.residual (e.g. 85.11), stroke count or range (e.g. 10-12), meaning, multiple kanji to compare, or dictionary/code reference.\" value=\"");
    let _ = write!(
        out,
        "{}\"><ul id=\"search-suggest-list\" class=\"suggest-list\" role=\"listbox\" aria-label=\"検索候補\" hidden></ul></div><div><label for=\"version\">検索版</label><select id=\"version\" name=\"version\" toolparamdescription=\"Publication version key (empty for active version).\"><option value=\"\">現在の版</option>",
        escape(input)
    );
    for version in view.choices {
        let _ = write!(
            out,
            "<option value=\"{}\"{}>{}</option>",
            escape(&version.publication_key),
            if view.pinned && version.publication_key == selected.publication_key {
                " selected"
            } else {
                ""
            },
            escape(&version.label)
        );
    }
    out.push_str("</select></div><button type=\"submit\">検索</button>");
    if !view.editorial {
        use moji_search_core::charset::CharsetId;
        out.push_str("<fieldset class=\"charset-filter-row\"><legend class=\"sr-only\">文字規格フィルタ</legend><span class=\"filter-label\">規格絞り込み</span>");
        for (id, label) in [
            (CharsetId::Joyo, "常用"),
            (CharsetId::Jinmei, "人名用"),
            (CharsetId::JisX0213, "JIS X 0213"),
            (CharsetId::Mj, "MJ"),
            (CharsetId::Gj, "GJ"),
        ] {
            let checked = if selected_charsets.contains(&id) {
                " checked"
            } else {
                ""
            };
            let _ = write!(
                out,
                "<label class=\"filter-chip\"><input type=\"checkbox\" name=\"charset\" value=\"{}\"{checked}><span>{label}</span></label>",
                id.as_str()
            );
        }
        out.push_str("</fieldset>");
    }
    out.push_str("</form>");
    if show_examples {
        out.push_str("<nav aria-label=\"検索例\"><span>検索例</span>");
        for example in ["壹", "GJ000001", "かん 12", "85.11", "10-12", "斎齋斉齊"] {
            let _ = write!(
                out,
                "<a href=\"{}\">{example}</a>",
                link(example, None, None, None)
            );
        }
        out.push_str("</nav>");
    }
}

fn render_tool_links(
    out: &mut String,
    specimen_glyph: Option<&str>,
    cluster_members: &[String],
    linked_version: Option<&str>,
) {
    let mut links: Vec<(String, String)> = Vec::new();
    if let Some(ch) = specimen_glyph {
        let mut ck = url::form_urlencoded::Serializer::new(String::from("/check?"));
        ck.append_pair("text", ch);
        if let Some(v) = linked_version {
            ck.append_pair("version", v);
        }
        links.push((ck.finish(), "文字列チェックで診断".to_owned()));
    }
    if let Some(cmp_q) = cluster_compare_query(cluster_members) {
        let mut cmp = url::form_urlencoded::Serializer::new(String::from("/search?"));
        cmp.append_pair("q", &cmp_q);
        if let Some(v) = linked_version {
            cmp.append_pair("version", v);
        }
        links.push((cmp.finish(), "異体字をまとめて比較".to_owned()));
    }
    if links.is_empty() {
        return;
    }
    out.push_str("<div class=\"tool-links\" aria-label=\"関連ツール\">");
    for (href, label) in links {
        let _ = write!(
            out,
            "<a class=\"tool-link\" href=\"{}\">{}</a>",
            escape(&href),
            escape(&label)
        );
    }
    out.push_str("</div>");
}

fn render_rich_detail_panels(
    out: &mut String,
    rich: &moji_search_core::api::CharacterDetailResponse,
    specimen_glyph: Option<&str>,
    linked_version: Option<&str>,
    editorial: bool,
    gj_pua_map: &BTreeMap<String, String>,
) {
    // 1. 基本属性・符号とバイト表現
    let has_summary = rich.summary.is_some();
    if has_summary || specimen_glyph.is_some() || rich.block_name.is_some() {
        out.push_str("<section class=\"panel\"><h2>基本属性と符号・バイト表現</h2><dl class=\"attr-grid\">");
        if let Some(s) = &rich.summary {
            if let Some(rad_id) = s.radical_id {
                let rad_label = moji_search_core::radicals::find_radical(rad_id)
                    .map(|r| format!("{}（第{}部・{}）", r.radical_char, r.number, r.name_ja))
                    .unwrap_or_else(|| format!("第{rad_id}部"));
                let mut rad_href = format!("/search?radical={rad_id}");
                if let Some(v) = linked_version {
                    rad_href = url::form_urlencoded::Serializer::new(String::from("/search?"))
                        .append_pair("radical", &rad_id.to_string())
                        .append_pair("version", v)
                        .finish();
                }
                let _ = write!(
                    out,
                    "<div><dt>康熙部首</dt><dd><a href=\"{}\">{}</a></dd></div>",
                    escape(&rad_href),
                    escape(&rad_label)
                );
            }
            if let Some(strokes) = s.stroke_count {
                let stroke_href = link(&strokes.to_string(), None, linked_version, None);
                let _ = write!(
                    out,
                    "<div><dt>総画数</dt><dd><a href=\"{stroke_href}\">{strokes} 画</a></dd></div>"
                );
            }
            if s.freq_score > 0.0 {
                let _ = write!(
                    out,
                    "<div><dt>頻度スコア</dt><dd>{:.1}</dd></div>",
                    s.freq_score
                );
            }
        }
        if let Some(block) = &rich.block_name {
            let _ = write!(
                out,
                "<div><dt>Unicode ブロック</dt><dd>{}</dd></div>",
                escape(block)
            );
        }
        if let Some(seq) = &rich.stroke_sequence {
            let _ = write!(
                out,
                "<div><dt>筆順列</dt><dd><code>{}</code></dd></div>",
                escape(seq)
            );
        }
        if let Some(ch) = specimen_glyph {
            let utf8 = format_utf8_hex(ch);
            let utf16 = format_utf16_hex(ch);
            let entities = format_html_entities(ch);
            let js_esc = moji_search_core::diagnostics::format_js_utf16_escape(ch);
            let brace_esc = moji_search_core::diagnostics::format_unicode_brace_escape(ch);
            let css_esc = moji_search_core::diagnostics::format_css_escape(ch);
            let url_esc = moji_search_core::diagnostics::format_url_percent_utf8(ch);
            let _ = write!(
                out,
                "<div><dt>符号位置</dt><dd><code>{}</code> {}</dd></div>",
                escape(&rich.value),
                copy_button(&rich.value, "コピー")
            );
            let mut ch_chars = ch.chars();
            if let Some(base_c) = ch_chars.next() {
                let has_vs = ch_chars.any(|c| {
                    moji_search_core::detect::is_variation_selector(c as u32)
                });
                if has_vs {
                    out.push_str("<div><dt>CP932 (Shift_JIS)</dt><dd><code>不可</code> <small>異体字セレクタを含むため表現不可</small></dd></div>");
                } else {
                    let (hex, note) = render_cp932_cell_text(base_c as u32);
                    if hex == "不可" {
                        let _ = write!(
                            out,
                            "<div><dt>CP932 (Shift_JIS)</dt><dd><code>不可</code> <small>{}</small></dd></div>",
                            escape(&note)
                        );
                    } else {
                        let _ = write!(
                            out,
                            "<div><dt>CP932 (Shift_JIS)</dt><dd><code>{}</code> <small>{}</small> {}</dd></div>",
                            escape(&hex),
                            escape(&note),
                            copy_button(&hex, "コピー")
                        );
                    }
                }
            }
            let _ = write!(
                out,
                "<div><dt>UTF-8 バイト列</dt><dd><code>{}</code> {}</dd></div>",
                escape(&utf8),
                copy_button(&utf8, "コピー")
            );
            let _ = write!(
                out,
                "<div><dt>UTF-16 符号単位</dt><dd><code>{}</code> {}</dd></div>",
                escape(&utf16),
                copy_button(&utf16, "コピー")
            );
            let _ = write!(
                out,
                "<div><dt>HTML 数値文字参照</dt><dd><code>{}</code> {}</dd></div>",
                escape(&entities),
                copy_button(&entities, "コピー")
            );
            let _ = write!(
                out,
                "<div><dt>JS / UTF-16 エスケープ</dt><dd><code>{}</code> {}</dd></div>",
                escape(&js_esc),
                copy_button(&js_esc, "コピー")
            );
            let _ = write!(
                out,
                "<div><dt>Rust / ES6 エスケープ</dt><dd><code>{}</code> {}</dd></div>",
                escape(&brace_esc),
                copy_button(&brace_esc, "コピー")
            );
            let _ = write!(
                out,
                "<div><dt>CSS エスケープ</dt><dd><code>{}</code> {}</dd></div>",
                escape(&css_esc),
                copy_button(&css_esc, "コピー")
            );
            let _ = write!(
                out,
                "<div><dt>URL エンコード (UTF-8)</dt><dd><code>{}</code> {}</dd></div>",
                escape(&url_esc),
                copy_button(&url_esc, "コピー")
            );
        }
        out.push_str("</dl></section>");
    }

    // 2. 読みと意味
    if !rich.readings.is_empty() || !rich.meanings.is_empty() {
        out.push_str("<section class=\"panel\"><h2>読みと意味</h2>");
        if !rich.readings.is_empty() {
            let mut by_type: BTreeMap<&str, Vec<&str>> = BTreeMap::new();
            for r in &rich.readings {
                by_type
                    .entry(r.reading_type.as_str())
                    .or_default()
                    .push(r.reading_value.as_str());
            }
            out.push_str("<dl class=\"attr-grid\">");
            for ty in ["on", "kun", "pinyin", "jyutping", "hangul", "hanviet", "tang", "bopomofo"] {
                if let Some(vals) = by_type.remove(ty) {
                    let _ = write!(out, "<div><dt>{}</dt><dd class=\"chip-list\">", escape(reading_type_label(ty)));
                    for v in vals {
                        if matches!(ty, "on" | "kun") {
                            let href = link(v, None, linked_version, None);
                            let _ = write!(out, "<a class=\"reading-chip\" href=\"{href}\">{}</a>", escape(v));
                        } else {
                            let _ = write!(out, "<span class=\"reading-chip\">{}</span>", escape(v));
                        }
                    }
                    out.push_str("</dd></div>");
                }
            }
            for (ty, vals) in by_type {
                let _ = write!(out, "<div><dt>{}</dt><dd class=\"chip-list\">", escape(reading_type_label(ty)));
                for v in vals {
                    let _ = write!(out, "<span class=\"reading-chip\">{}</span>", escape(v));
                }
                out.push_str("</dd></div>");
            }
            out.push_str("</dl>");
        }
        if !rich.meanings.is_empty() {
            out.push_str("<h3>意味（Unihan kDefinition）</h3><ul class=\"plain-list\">");
            for m in &rich.meanings {
                let _ = write!(out, "<li>{}</li>", escape(&m.meaning_text));
            }
            out.push_str("</ul>");
        }
        out.push_str("</section>");
    }

    // 3. 行政コード・辞典索引
    if !rich.admin_codes.is_empty() || !rich.dict_refs.is_empty() {
        out.push_str("<section class=\"panel\"><h2>行政コード・規格・辞典索引</h2><div class=\"split-tables\">");
        if !rich.admin_codes.is_empty() {
            out.push_str("<div><h3>行政・規格コード</h3><div class=\"table-scroll\"><table><thead><tr><th scope=\"col\">体系</th><th scope=\"col\">コード</th></tr></thead><tbody>");
            for a in &rich.admin_codes {
                let val_html = if a.system == "mj" || a.system == "gj" {
                    identifier_link_with_pua(&a.system, &a.value, linked_version, gj_pua_map)
                } else {
                    format!("<code>{}</code>", escape(&a.value))
                };
                let _ = write!(
                    out,
                    "<tr><td>{}</td><td>{val_html}</td></tr>",
                    escape(admin_system_label(&a.system))
                );
            }
            out.push_str("</tbody></table></div></div>");
        }
        if !rich.dict_refs.is_empty() {
            out.push_str("<div><h3>漢和辞典索引</h3><div class=\"table-scroll\"><table><thead><tr><th scope=\"col\">辞典</th><th scope=\"col\">番号</th></tr></thead><tbody>");
            for d in &rich.dict_refs {
                let _ = write!(
                    out,
                    "<tr><td>{}</td><td><code>{}</code></td></tr>",
                    escape(dict_code_label(&d.dict_code)),
                    escape(&d.ref_value)
                );
            }
            out.push_str("</tbody></table></div></div>");
        }
        out.push_str("</div></section>");
    }

    // 4. IVS 一覧（大きな字形カードで横並び比較）
    if !rich.ivs_sequences.is_empty() {
        out.push_str("<section class=\"panel\"><h2>登録 IVS（異体字セレクタ）</h2><ul class=\"glyph-card-grid\">");
        for ivs in &rich.ivs_sequences {
            let seq_val = format!("U+{:04X} U+{:04X}", ivs.base_cp, ivs.vs_cp);
            let seq_glyph = glyph(&seq_val).unwrap_or_default();
            let mut href = detail_path(&seq_val);
            if let Some(v) = linked_version {
                href = url::form_urlencoded::Serializer::new(format!("{href}?"))
                    .append_pair("version", v)
                    .finish();
            }
            let badge_cls = collection_badge_class(&ivs.collection);
            let tray_btn = if editorial {
                String::new()
            } else {
                format!(
                    " {}",
                    tray_add_button(&seq_val, &seq_glyph, "不可 (IVS)", &ivs.collection, "+ かご", true)
                )
            };
            let _ = write!(
                out,
                "<li class=\"glyph-card\">\
                 <a class=\"glyph-card-link\" href=\"{}\" title=\"{}\">\
                 <span class=\"glyph-card-glyph bunsen-glyph\" data-bunsen-glyph=\"{}\">{}</span>\
                 </a>\
                 <span class=\"{badge_cls}\">{}</span>\
                 <div class=\"glyph-card-meta\"><code>{}</code><small>{}</small></div>\
                 <div class=\"glyph-card-actions\">{}{tray_btn}</div>\
                 </li>",
                escape(&href),
                escape(&seq_val),
                escape(&seq_glyph),
                escape(&seq_glyph),
                escape(&ivs.collection),
                escape(&ivs.figure_code),
                escape(&seq_val),
                copy_button(&seq_glyph, "コピー"),
            );
        }
        out.push_str("</ul></section>");
    }

    // 5. 縮退・代替マップ（順引き・逆引き）
    if !rich.shrinkmaps.is_empty() || !rich.reverse_shrinkmaps.is_empty() {
        out.push_str("<section class=\"panel\"><h2>縮退・JIS X 0213 代替マップ</h2>");
        if !rich.shrinkmaps.is_empty() {
            out.push_str("<h3>この字・図形からの縮退先</h3><div class=\"table-scroll\"><table><thead><tr><th scope=\"col\">区分</th><th scope=\"col\">図形名</th><th scope=\"col\">変換先</th><th scope=\"col\">区点・備考</th></tr></thead><tbody>");
            for sh in &rich.shrinkmaps {
                let scheme_label = match sh.scheme.as_str() {
                    "gj" => "GJ 代替",
                    "mj" => "MJ 縮退",
                    "tk" => "登記縮退",
                    other => other,
                };
                let fig_ns = if sh.figure_code.starts_with("GJ") {
                    "gj"
                } else {
                    "mj"
                };
                let target_val = format!("U+{:04X}", sh.ucs_codepoint);
                let remark = sh.remark.as_deref().unwrap_or("");
                let _ = write!(
                    out,
                    "<tr><td>{}</td><td>{}</td><td>{} <small>{}</small></td><td><code>{}</code> <small>{} ({})</small></td></tr>",
                    escape(scheme_label),
                    identifier_link_with_pua(fig_ns, &sh.figure_code, linked_version, gj_pua_map),
                    identifier_link_with_pua("unicode", &target_val, linked_version, gj_pua_map),
                    escape(&target_val),
                    escape(&sh.jisx0213_kuten),
                    escape(remark),
                    escape(&sh.license_layer),
                );
            }
            out.push_str("</tbody></table></div>");
        }
        if !rich.reverse_shrinkmaps.is_empty() {
            let _ = write!(
                out,
                "<h3>この字へ縮退する外字・図形（逆引き：全 {} 件中 {} 件を表示）</h3>\
                 <div class=\"table-scroll\"><table><thead><tr><th scope=\"col\">区分</th><th scope=\"col\">元図形名</th><th scope=\"col\">区点・備考</th></tr></thead><tbody>",
                rich.reverse_shrinkmap_total,
                rich.reverse_shrinkmaps.len(),
            );
            for sh in &rich.reverse_shrinkmaps {
                let scheme_label = match sh.scheme.as_str() {
                    "gj" => "GJ 代替",
                    "mj" => "MJ 縮退",
                    "tk" => "登記縮退",
                    other => other,
                };
                let fig_ns = if sh.figure_code.starts_with("GJ") {
                    "gj"
                } else {
                    "mj"
                };
                let remark = sh.remark.as_deref().unwrap_or("");
                let _ = write!(
                    out,
                    "<tr><td>{}</td><td>{}</td><td><code>{}</code> <small>{} ({})</small></td></tr>",
                    escape(scheme_label),
                    identifier_link_with_pua(fig_ns, &sh.figure_code, linked_version, gj_pua_map),
                    escape(&sh.jisx0213_kuten),
                    escape(remark),
                    escape(&sh.license_layer),
                );
            }
            out.push_str("</tbody></table></div>");
        }
        out.push_str("</section>");
    }

    // 5b. 字形構成（IDS・MJ 構成部品）
    if !rich.ids_strings.is_empty() || !rich.components.is_empty() {
        out.push_str("<section class=\"panel\"><h2>字形構成（IDS・構成部品）</h2>");
        if !rich.ids_strings.is_empty() {
            out.push_str("<h3>IDS 構造記述列</h3><div class=\"chip-list\">");
            for ids in &rich.ids_strings {
                let mut ser = url::form_urlencoded::Serializer::new(String::from("/components?"));
                ser.append_pair("q", ids);
                if let Some(ver) = linked_version {
                    ser.append_pair("version", ver);
                }
                let _ = write!(
                    out,
                    "<a class=\"reading-chip\" href=\"{}\" title=\"この IDS を含む文字を検索\">{}</a> {}",
                    escape(&ser.finish()),
                    glyph_span(ids),
                    copy_button(ids, "コピー"),
                );
            }
            out.push_str("</div>");
        }
        if !rich.components.is_empty() {
            out.push_str("<h3>構成部品（クリックで部品逆引き）</h3><ul class=\"members\">");
            for comp in &rich.components {
                let mut ser = url::form_urlencoded::Serializer::new(String::from("/components?"));
                ser.append_pair("elements", &comp.element_value);
                ser.append_pair("scheme", &comp.scheme);
                if let Some(ver) = linked_version {
                    ser.append_pair("version", ver);
                }
                let glyph_html = comp
                    .char_text
                    .as_deref()
                    .map(|ch| format!("{} ", glyph_span(ch)))
                    .unwrap_or_default();
                let u_note = comp
                    .unicode_value
                    .as_deref()
                    .map(|u| format!(" · {u}"))
                    .unwrap_or_default();
                let _ = write!(
                    out,
                    "<li><a class=\"identifier\" href=\"{}\" title=\"{} を含む文字を検索\">{}{}</a> <small>{}{}</small></li>",
                    escape(&ser.finish()),
                    escape(&comp.element_value),
                    glyph_html,
                    escape(&comp.element_value),
                    escape(&comp.scheme),
                    escape(&u_note),
                );
            }
            out.push_str("</ul>");
            let mj_elems: Vec<&str> = rich
                .components
                .iter()
                .filter(|c| c.scheme == "mjdc")
                .map(|c| c.element_value.as_str())
                .take(4)
                .collect();
            if mj_elems.len() >= 2 {
                let mut ser = url::form_urlencoded::Serializer::new(String::from("/components?"));
                ser.append_pair("elements", &mj_elems.join(","));
                ser.append_pair("scheme", "mjdc");
                if let Some(ver) = linked_version {
                    ser.append_pair("version", ver);
                }
                let _ = write!(
                    out,
                    "<p class=\"secondary\"><a class=\"tool-link\" href=\"{}\">これらの部品をすべて含む文字を探す（AND 逆引き）</a></p>",
                    escape(&ser.finish()),
                );
            }
        }
        out.push_str("</section>");
    }

    // 6. 繁簡対応・混同字
    if !rich.hans_hant.is_empty() || !rich.confusables.is_empty() {
        out.push_str("<section class=\"panel\"><h2>繁簡対応・混同字</h2>");
        if !rich.hans_hant.is_empty() {
            out.push_str("<h3>繁体字・簡体字対応</h3><ul class=\"members\">");
            for h in &rich.hans_hant {
                let dir_label = match h.direction.as_str() {
                    "s2t" => "簡→繁",
                    "t2s" => "繁→簡",
                    _ => "双方向",
                };
                let _ = write!(
                    out,
                    "<li>{} <small>{} · {}</small></li>",
                    identifier_link_with_pua("unicode", &h.other_value, linked_version, gj_pua_map),
                    dir_label,
                    escape(&h.other_value),
                );
            }
            out.push_str("</ul>");
        }
        if !rich.confusables.is_empty() {
            out.push_str("<h3>UTS #39 混同字（Confusables）</h3><ul class=\"members\">");
            for c in &rich.confusables {
                let _ = write!(
                    out,
                    "<li>{} <small>{}</small></li>",
                    identifier_link_with_pua("unicode", &c.other_value, linked_version, gj_pua_map),
                    escape(&c.other_value),
                );
            }
            out.push_str("</ul>");
        }
        out.push_str("</section>");
    }
}

#[allow(clippy::too_many_arguments)]
pub(super) fn render(
    input: &str,
    view: &VersionView<'_>,
    detail: Option<&Detail>,
    rich: Option<&moji_search_core::api::CharacterDetailResponse>,
    diagram: Option<&moji_search_core::charset_diagram::CharsetDiagram>,
    other: Option<&(&Version, Detail)>,
    message: Option<&str>,
    canonical: Option<&str>,
    gj_pua_map: &BTreeMap<String, String>,
) -> String {
    let selected = view.selected;
    let mut out = String::from(concat!(
        "<!doctype html><html lang=\"ja\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
        "<link rel=\"stylesheet\" href=\"/search/style.css\">",
    ));
    if let (Some(canonical), Some(detail)) = (canonical, detail) {
        let id = &detail.identifier;
        let _ = write!(
            out,
            "<title>{} の字形と出典 | moji</title><link rel=\"canonical\" href=\"{}\">",
            escape(&shown(id.namespace, &id.value)),
            escape(canonical)
        );
    } else {
        out.push_str("<title>文字検索 | moji</title>");
    }
    out.push_str("</head><body><header class=\"masthead\"><a href=\"/\">moji</a><span>文字台帳・検索</span></header><main><section class=\"search-panel\"><h1>文字を探す</h1>");
    if !view.editorial {
        render_nav(&mut out, "/search");
    }
    render_search_form(&mut out, input, view, &[], true);
    out.push_str(
        "<p class=\"secondary\"><a href=\"/glossary/\">文字の用語集</a></p></section>",
    );
    if view.editorial {
        out.push_str("<nav aria-label=\"編集\"><a href=\"/editorial/proposals\">訂正提案を確認</a><a href=\"/editorial/account\">アカウント</a></nav>");
    } else {
        out.push_str(include_str!("handwriting.html"));
    }
    if let Some(message) = message {
        let _ = write!(
            out,
            "<p role=\"status\" class=\"panel\">{}</p>",
            escape(message)
        );
    }
    let mut show_variant_graph = false;
    if let Some(detail) = detail.filter(|_| message.is_none()) {
        let id = &detail.identifier;
        let linked_version = view.pinned.then_some(detail.version.as_str());
        let specimen_glyph = resolve_glyph_text(id.namespace, &id.value, gj_pua_map);
        out.push_str("<section class=\"panel result\">");
        if let Some(text) = &specimen_glyph {
            let escaped = escape(text);
            let _ = write!(
                out,
                "<div class=\"specimen bunsen-glyph\" data-bunsen-glyph=\"{escaped}\">{escaped}</div>"
            );
        }
        let _ = write!(
            out,
            "<div class=\"result-body\"><h2>{}</h2><p>{}</p>",
            escape(&id.value),
            escape(&selected.label)
        );
        if let Some(summary) = rich.and_then(|r| r.summary.as_ref()) {
            render_charset_badges(&mut out, summary.charset_mask, summary.jis_level);
        }
        let mut jp90_base: Option<(u32, moji_search_core::diagnostics::Jp90Info)> = None;
        if let Some(text) = &specimen_glyph {
            let mut ivs_cols: Vec<&str> = Vec::new();
            if let Some(r) = rich {
                for ivs in &r.ivs_sequences {
                    if !ivs_cols.contains(&ivs.collection.as_str()) {
                        ivs_cols.push(ivs.collection.as_str());
                    }
                }
            }
            let active_col = if id.namespace == "unicode" && id.value.contains(' ') {
                rich.and_then(|r| {
                    r.ivs_sequences.iter().find_map(|ivs| {
                        let seq = format!("U+{:04X} U+{:04X}", ivs.base_cp, ivs.vs_cp);
                        (seq == id.value).then_some(ivs.collection.as_str())
                    })
                })
            } else {
                None
            };
            let pitfalls =
                moji_search_core::diagnostics::analyze_char_pitfalls(text, &ivs_cols, active_col);
            render_pitfall_badges(&mut out, &pitfalls, linked_version);
            if let Some(base_c) = text.chars().next() {
                let bcp = base_c as u32;
                if let Some(info) = moji_search_core::diagnostics::jp90_lookup(bcp) {
                    jp90_base = Some((bcp, info));
                }
            }
        }
        if let Some(text) = &specimen_glyph {
            out.push_str("<div class=\"glyph-toolbar\">");
            let _ = write!(out, "{}", copy_button(text, "文字をコピー"));
            let _ = write!(out, "{}", copy_button(&id.value, "符号をコピー"));
            if !view.editorial {
                let mut cs = text.chars();
                let cp932_str = if let Some(bc) = cs.next() {
                    if cs.any(|c| moji_search_core::detect::is_variation_selector(c as u32)) {
                        "不可 (IVS)".to_owned()
                    } else {
                        let (hex, note) = render_cp932_cell_text(bc as u32);
                        format!("{hex} ({note})")
                    }
                } else {
                    String::new()
                };
                let jis_str = rich
                    .and_then(|r| r.summary.as_ref())
                    .map(|s| jis_badge_summary(s.charset_mask, s.jis_level))
                    .unwrap_or_default();
                let _ = write!(
                    out,
                    "{}",
                    tray_add_button(&id.value, text, &cp932_str, &jis_str, "+ 作業かご", false)
                );
                out.push_str("<div class=\"font-switcher\" role=\"group\" aria-label=\"表示書体\">\
                    <button type=\"button\" class=\"font-switch-btn is-active\" data-glyph-font-btn=\"mincho\" aria-pressed=\"true\">文選明朝</button>\
                    <button type=\"button\" class=\"font-switch-btn\" data-glyph-font-btn=\"gothic\" aria-pressed=\"false\">文選ゴシック</button>\
                    <button type=\"button\" class=\"font-switch-btn\" data-glyph-font-btn=\"system\" aria-pressed=\"false\">端末標準</button>\
                    </div>");
            }
            out.push_str("</div>");
            if !view.editorial {
                let escaped = escape(text);
                let _ = write!(
                    out,
                    "<div class=\"specimen-compare-strip\" aria-label=\"3書体見比べ\">\
                     <div class=\"specimen-compare-item\"><span class=\"specimen-compare-label\">文選明朝</span><span class=\"specimen-compare-glyph font-sample-mincho\" data-bunsen-glyph=\"{escaped}\">{escaped}</span></div>\
                     <div class=\"specimen-compare-item\"><span class=\"specimen-compare-label\">文選ゴシック</span><span class=\"specimen-compare-glyph font-sample-gothic\" data-bunsen-glyph=\"{escaped}\">{escaped}</span></div>\
                     <div class=\"specimen-compare-item\"><span class=\"specimen-compare-label\">端末標準</span><span class=\"specimen-compare-glyph font-sample-system\">{escaped}</span></div>\
                     </div>"
                );
            }
        }
        if !view.editorial {
            render_tool_links(&mut out, specimen_glyph.as_deref(), &detail.cluster, linked_version);
        }
        if selected.active == 0 {
            let _ = write!(
                out,
                "<a class=\"compare\" href=\"{}\">現在の版を開く</a> ",
                link(&id.value, Some(id.namespace), None, None)
            );
        }
        for version in view
            .choices
            .iter()
            .filter(|version| version.publication_key != detail.version)
        {
            let _ = write!(
                out,
                "<a class=\"compare\" href=\"{}#comparison\">{}と比較</a>",
                link(
                    &id.value,
                    Some(id.namespace),
                    Some(&detail.version),
                    Some(&version.publication_key)
                ),
                escape(&version.label)
            );
        }
        out.push_str("</div></section>");
        if let Some((bcp, info)) = jp90_base {
            render_jp90_compare(&mut out, bcp, info);
        }
        if let Some(rich_data) = rich {
            render_rich_detail_panels(
                &mut out,
                rich_data,
                specimen_glyph.as_deref(),
                linked_version,
                view.editorial,
                gj_pua_map,
            );
        }
        if let Some(d) = diagram {
            out.push_str("<section class=\"panel\"><h2>文字集合の包含図（異体字・IVS）</h2>");
            out.push_str(&moji_search_core::charset_diagram::render_diagram_html(
                d,
                linked_version,
            ));
            out.push_str("</section>");
        }
        if !view.editorial && (!detail.cluster.is_empty() || !detail.relations.is_empty()) {
            show_variant_graph = true;
            let version_attr = linked_version
                .map(|v| format!(" data-variant-graph-version=\"{}\"", escape(v)))
                .unwrap_or_default();
            let _ = write!(
                out,
                "<section class=\"panel variant-graph-panel\" id=\"variant-graph-section\" data-variant-graph-id=\"{}\"{version_attr}>\
                 <div class=\"variant-graph-header\"><h2>異体字関係グラフ</h2>\
                 <div class=\"variant-graph-controls\"><label for=\"vg-hops\">深さ</label>\
                 <select id=\"vg-hops\" data-vg-hops><option value=\"1\">1 hop</option><option value=\"2\" selected>2 hops</option><option value=\"3\">3 hops</option></select></div></div>\
                 <div class=\"vg-source-filters\" data-vg-sources aria-label=\"出典フィルタ\"></div>\
                 <div class=\"vg-path-bar\" data-vg-path-bar>\
                 <label for=\"vg-path-target\">2文字間の根拠付き最短経路</label>\
                 <input id=\"vg-path-target\" type=\"text\" maxlength=\"32\" placeholder=\"比較先の文字・U+・GJ/MJ（例　壱）\" data-vg-path-input>\
                 <button type=\"button\" data-vg-path-btn>経路を調べる</button>\
                 <button type=\"button\" class=\"secondary-btn\" data-vg-path-clear hidden>クリア</button>\
                 </div>\
                 <div class=\"vg-path-output\" data-vg-path-output aria-live=\"polite\"></div>\
                 <p class=\"secondary variant-graph-status\" data-vg-status role=\"status\">グラフを読み込み中…</p>\
                 <div class=\"variant-graph-canvas\" data-vg-canvas></div>\
                 <p class=\"secondary variant-graph-detail\" data-vg-detail></p>\
                 <div class=\"variant-graph-legend\" data-vg-legend></div></section>",
                escape(&id.value),
            );
        }
        cluster(&mut out, detail, linked_version, view.editorial, gj_pua_map);
        out.push_str("<section class=\"panel\"><h2>関係と出典</h2>");
        if detail.relations.is_empty() {
            out.push_str("<p class=\"secondary\">この版に対応関係・出典の記録はありません。</p>");
        } else {
            out.push_str("<div class=\"table-scroll\"><table><thead><tr><th scope=\"col\">種別</th><th scope=\"col\">対応</th><th scope=\"col\">出典</th></tr></thead><tbody>");
            for relation in &detail.relations {
                let editorial =
                    view.editorial && selected.active != 0 && relation.object_value.is_some();
                relation_row(
                    &mut out,
                    relation,
                    linked_version,
                    editorial.then_some(detail.version.as_str()),
                    gj_pua_map,
                );
            }
            out.push_str("</tbody></table></div>");
        }
        out.push_str("</section>");
        if let Some((version, compared)) = other {
            difference(&mut out, detail, version, compared, gj_pua_map);
        }
    }
    out.push_str("</main>");
    out.push_str(bunsen_font_script(view.editorial));
    out.push_str(char_actions_script(view.editorial));
    out.push_str(search_suggest_script(view.editorial));
    if show_variant_graph {
        out.push_str("<script type=\"module\" src=\"/search/variant-graph.mjs\"></script>");
    }
    out.push_str(tray_script(view.editorial));
    out.push_str(webmcp_script(view.editorial));
    out.push_str("</body></html>");
    out
}

#[allow(clippy::too_many_arguments)]
pub(super) fn render_list(
    input: &str,
    view: &VersionView<'_>,
    heading: &str,
    list: &moji_search_core::api::SearchListResponse<moji_search_core::api::CharacterSummary>,
    selected_charsets: &[moji_search_core::charset::CharsetId],
    matched_radicals: &[moji_search_core::api::RadicalRow],
    radical_filter: Option<u8>,
) -> String {
    let selected = view.selected;
    let linked_version = view.pinned.then_some(selected.publication_key.as_str());
    let mut out = String::from(concat!(
        "<!doctype html><html lang=\"ja\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
        "<link rel=\"stylesheet\" href=\"/search/style.css\"><title>文字検索 | moji</title></head>",
        "<body><header class=\"masthead\"><a href=\"/\">moji</a><span>文字台帳・検索</span></header><main>",
        "<section class=\"search-panel\"><h1>文字を探す</h1>",
    ));
    if !view.editorial {
        render_nav(&mut out, "/search");
    }
    render_search_form(&mut out, input, view, selected_charsets, false);
    out.push_str("</section>");

    if !matched_radicals.is_empty() {
        out.push_str("<section class=\"panel\"><h2>一致する康熙部首</h2><ul class=\"members\">");
        for rad in matched_radicals {
            let mut ser = url::form_urlencoded::Serializer::new(String::from("/search?"));
            ser.append_pair("radical", &rad.radical_id.to_string());
            if let Some(ver) = linked_version {
                ser.append_pair("version", ver);
            }
            for cs in selected_charsets {
                ser.append_pair("charset", cs.as_str());
            }
            let _ = write!(
                out,
                "<li><a class=\"identifier\" href=\"{}\">{} {}</a> <small>第{}部・{}画（{}）</small></li>",
                escape(&ser.finish()),
                glyph_span(&rad.radical_char),
                escape(&rad.name_ja),
                rad.radical_id,
                rad.stroke_count,
                escape(&rad.name_en),
            );
        }
        out.push_str("</ul></section>");
    }

    let start_idx = if list.results.is_empty() {
        0
    } else {
        u64::from(list.offset) + 1
    };
    let end_idx = u64::from(list.offset) + list.results.len() as u64;
    let _ = write!(
        out,
        "<section class=\"panel\"><h2>{}</h2><p class=\"secondary\">全 {} 件中 {}–{} 件を表示（{}）</p>",
        escape(heading),
        list.total,
        start_idx,
        end_idx,
        escape(&selected.label)
    );
    if list.results.is_empty() {
        out.push_str("<p class=\"secondary\">該当する文字はありませんでした。</p>");
    } else {
        out.push_str("<ul class=\"members\">");
        for item in &list.results {
            let label = item
                .char_text
                .as_deref()
                .unwrap_or(&item.identifier_value);
            let mut href = detail_path(&item.identifier_value);
            if let Some(ver) = linked_version {
                href = url::form_urlencoded::Serializer::new(format!("{href}?"))
                    .append_pair("version", ver)
                    .finish();
            }
            let meta = item
                .stroke_count
                .map(|s| format!("{s}画"))
                .unwrap_or_default();
            let reading_hint = item
                .matched_reading
                .as_deref()
                .map(|r| format!(" · {r}"))
                .unwrap_or_default();
            let tray_btn = if view.editorial {
                String::new()
            } else {
                let g_str = item.char_text.as_deref().unwrap_or("");
                let jis_str = jis_badge_summary(item.charset_mask, item.jis_level);
                format!(
                    " {}",
                    tray_add_button(&item.identifier_value, g_str, "", &jis_str, "+", true)
                )
            };
            let _ = write!(
                out,
                "<li><a class=\"identifier\" href=\"{}\" title=\"{}\">{}</a> <small>{} {}{}</small>{tray_btn}</li>",
                escape(&href),
                escape(&item.identifier_value),
                if item.char_text.is_some() {
                    glyph_span(label)
                } else {
                    escape(label)
                },
                escape(&item.hex),
                escape(&meta),
                escape(&reading_hint),
            );
        }
        out.push_str("</ul>");

        // Pagination links
        let has_prev = list.offset > 0;
        let has_next = u64::from(list.offset) + (list.results.len() as u64) < list.total;
        if has_prev || has_next {
            let page_href = |new_offset: u32| {
                let mut ser = url::form_urlencoded::Serializer::new(String::from("/search?"));
                if let Some(rad) = radical_filter {
                    ser.append_pair("radical", &rad.to_string());
                } else {
                    ser.append_pair("q", input);
                }
                if let Some(ver) = linked_version {
                    ser.append_pair("version", ver);
                }
                for cs in selected_charsets {
                    ser.append_pair("charset", cs.as_str());
                }
                ser.append_pair("limit", &list.limit.to_string());
                if new_offset > 0 {
                    ser.append_pair("offset", &new_offset.to_string());
                }
                escape(&ser.finish())
            };
            out.push_str("<nav class=\"pagination\" aria-label=\"ページ移動\">");
            if has_prev {
                let prev_off = list.offset.saturating_sub(list.limit);
                let _ = write!(
                    out,
                    "<a class=\"page-link\" href=\"{}\">← 前の {} 件</a>",
                    page_href(prev_off),
                    list.limit
                );
            }
            if has_next {
                let next_off = list.offset.saturating_add(list.limit);
                let _ = write!(
                    out,
                    "<a class=\"page-link\" href=\"{}\">次の {} 件 →</a>",
                    page_href(next_off),
                    list.limit
                );
            }
            out.push_str("</nav>");
        }
    }
    out.push_str("</section></main>");
    out.push_str(bunsen_font_script(view.editorial));
    out.push_str(char_actions_script(view.editorial));
    out.push_str(search_suggest_script(view.editorial));
    out.push_str(tray_script(view.editorial));
    out.push_str(webmcp_script(view.editorial));
    out.push_str("</body></html>");
    out
}

pub(super) fn render_compare(
    input: &str,
    view: &VersionView<'_>,
    items: &[moji_search_core::api::CharacterDetailResponse],
    gj_pua_map: &BTreeMap<String, String>,
) -> String {
    let selected = view.selected;
    let linked_version = view.pinned.then_some(selected.publication_key.as_str());
    let mut out = String::from(concat!(
        "<!doctype html><html lang=\"ja\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
        "<link rel=\"stylesheet\" href=\"/search/style.css\"><title>複数漢字の比較 | moji</title></head>",
        "<body><header class=\"masthead\"><a href=\"/\">moji</a><span>複数漢字の比較</span></header><main>",
        "<section class=\"search-panel\"><h1>複数漢字の比較</h1>",
    ));
    if !view.editorial {
        render_nav(&mut out, "/search");
    }
    render_search_form(&mut out, input, view, &[], false);
    out.push_str("</section><section class=\"panel\">");
    let _ = write!(
        out,
        "<h2>{} 文字を比較（{}）</h2>",
        items.len(),
        escape(&selected.label)
    );
    if !view.editorial {
        out.push_str("<div class=\"glyph-toolbar\"><button type=\"button\" class=\"secondary-btn\" data-tray-add-all>比較中の字をすべてかごへ</button><div class=\"font-switcher\" role=\"group\" aria-label=\"表示書体\">\
            <button type=\"button\" class=\"font-switch-btn is-active\" data-glyph-font-btn=\"mincho\" aria-pressed=\"true\">文選明朝</button>\
            <button type=\"button\" class=\"font-switch-btn\" data-glyph-font-btn=\"gothic\" aria-pressed=\"false\">文選ゴシック</button>\
            <button type=\"button\" class=\"font-switch-btn\" data-glyph-font-btn=\"system\" aria-pressed=\"false\">端末標準</button>\
            </div></div>");
    }
    out.push_str("<div class=\"table-scroll\"><table class=\"compare-table\"><thead><tr><th scope=\"col\">項目</th>");
    for item in items {
        let g = resolve_glyph_text(&item.namespace, &item.value, gj_pua_map);
        let display = g.as_deref().map(glyph_span).unwrap_or_else(|| escape(&item.value));
        let mut href = detail_path(&item.value);
        if let Some(ver) = linked_version {
            href = url::form_urlencoded::Serializer::new(format!("{href}?"))
                .append_pair("version", ver)
                .finish();
        }
        let tray_btn = if view.editorial {
            String::new()
        } else {
            let g_str = g.as_deref().unwrap_or("");
            let cp932_str = g
                .as_deref()
                .and_then(|t| {
                    let mut cs = t.chars();
                    let bc = cs.next()?;
                    if cs.any(|c| moji_search_core::detect::is_variation_selector(c as u32)) {
                        Some("不可 (IVS)".to_owned())
                    } else {
                        let (hex, note) = render_cp932_cell_text(bc as u32);
                        Some(format!("{hex} ({note})"))
                    }
                })
                .unwrap_or_default();
            let jis_str = item
                .summary
                .as_ref()
                .map(|s| jis_badge_summary(s.charset_mask, s.jis_level))
                .unwrap_or_default();
            format!(
                "<div>{}</div>",
                tray_add_button(&item.value, g_str, &cp932_str, &jis_str, "+ かご", true)
            )
        };
        let _ = write!(
            out,
            "<th scope=\"col\" class=\"compare-col-head\"><a href=\"{}\" class=\"compare-glyph-link\">{display}</a><div><code>{}</code></div>{tray_btn}</th>",
            escape(&href),
            escape(&item.value)
        );
    }
    out.push_str("</tr></thead><tbody>");

    // UTF-8
    out.push_str("<tr><th scope=\"row\">UTF-8</th>");
    for item in items {
        let g = resolve_glyph_text(&item.namespace, &item.value, gj_pua_map);
        let hex = g.as_deref().map(format_utf8_hex).unwrap_or_else(|| "—".to_owned());
        let _ = write!(out, "<td><code>{}</code></td>", escape(&hex));
    }
    out.push_str("</tr>");

    // CP932
    out.push_str("<tr><th scope=\"row\">CP932 (Shift_JIS)</th>");
    for item in items {
        let g = resolve_glyph_text(&item.namespace, &item.value, gj_pua_map);
        match g.as_deref() {
            Some(text) => {
                let mut cs = text.chars();
                if let Some(base_c) = cs.next() {
                    let has_vs = cs.any(|c| {
                        moji_search_core::detect::is_variation_selector(c as u32)
                    });
                    if has_vs {
                        out.push_str("<td><code>不可</code><small>IVS</small></td>");
                    } else {
                        let (hex, note) = render_cp932_cell_text(base_c as u32);
                        let _ = write!(
                            out,
                            "<td><code>{}</code><small>{}</small></td>",
                            escape(&hex),
                            escape(&note)
                        );
                    }
                } else {
                    out.push_str("<td>—</td>");
                }
            }
            None => out.push_str("<td>—</td>"),
        }
    }
    out.push_str("</tr>");

    // 開発・DTP 注意点
    out.push_str("<tr><th scope=\"row\">開発・DTP 注意点</th>");
    for item in items {
        let g = resolve_glyph_text(&item.namespace, &item.value, gj_pua_map);
        match g.as_deref() {
            Some(text) => {
                let mut ivs_cols: Vec<&str> = Vec::new();
                for ivs in &item.ivs_sequences {
                    if !ivs_cols.contains(&ivs.collection.as_str()) {
                        ivs_cols.push(ivs.collection.as_str());
                    }
                }
                let active_col = if item.namespace == "unicode" && item.value.contains(' ') {
                    item.ivs_sequences.iter().find_map(|ivs| {
                        let seq = format!("U+{:04X} U+{:04X}", ivs.base_cp, ivs.vs_cp);
                        (seq == item.value).then_some(ivs.collection.as_str())
                    })
                } else {
                    None
                };
                let badges = moji_search_core::diagnostics::analyze_char_pitfalls(
                    text,
                    &ivs_cols,
                    active_col,
                );
                out.push_str("<td>");
                if badges.is_empty() {
                    out.push('—');
                } else {
                    render_pitfall_badges(&mut out, &badges, linked_version);
                }
                out.push_str("</td>");
            }
            None => out.push_str("<td>—</td>"),
        }
    }
    out.push_str("</tr>");

    // 規格
    out.push_str("<tr><th scope=\"row\">収録規格</th>");
    for item in items {
        out.push_str("<td>");
        if let Some(s) = &item.summary {
            render_charset_badges(&mut out, s.charset_mask, s.jis_level);
        } else {
            out.push('—');
        }
        out.push_str("</td>");
    }
    out.push_str("</tr>");

    // 部首・画数
    out.push_str("<tr><th scope=\"row\">部首・画数</th>");
    for item in items {
        let text = match &item.summary {
            Some(s) => {
                let rad = s
                    .radical_id
                    .and_then(moji_search_core::radicals::find_radical)
                    .map(|r| format!("{}（{}）", r.radical_char, r.name_ja))
                    .unwrap_or_else(|| "—".to_owned());
                let st = s
                    .stroke_count
                    .map(|n| format!("{n}画"))
                    .unwrap_or_else(|| "—".to_owned());
                format!("{rad} / {st}")
            }
            None => "—".to_owned(),
        };
        let _ = write!(out, "<td>{}</td>", escape(&text));
    }
    out.push_str("</tr>");

    // 読み
    out.push_str("<tr><th scope=\"row\">読み（音・訓）</th>");
    for item in items {
        let jp: Vec<&str> = item
            .readings
            .iter()
            .filter(|r| matches!(r.reading_type.as_str(), "on" | "kun"))
            .map(|r| r.reading_value.as_str())
            .take(8)
            .collect();
        let text = if jp.is_empty() {
            "—".to_owned()
        } else {
            jp.join("・")
        };
        let _ = write!(out, "<td>{}</td>", escape(&text));
    }
    out.push_str("</tr>");

    // 意味
    out.push_str("<tr><th scope=\"row\">意味</th>");
    for item in items {
        let text = item
            .meanings
            .first()
            .map(|m| m.meaning_text.as_str())
            .unwrap_or("—");
        let _ = write!(out, "<td>{}</td>", escape(text));
    }
    out.push_str("</tr>");

    // IVS 件数
    out.push_str("<tr><th scope=\"row\">登録 IVS</th>");
    for item in items {
        let _ = write!(out, "<td>{} 件</td>", item.ivs_sequences.len());
    }
    out.push_str("</tr>");

    // 異体字クラスタ
    out.push_str("<tr><th scope=\"row\">異体字クラスタ</th>");
    for item in items {
        if item.cluster.is_empty() {
            out.push_str("<td>—</td>");
        } else {
            let preview: Vec<&str> = item.cluster.iter().take(6).map(String::as_str).collect();
            let suffix = if item.cluster.len() > 6 {
                format!(" 他{}件", item.cluster.len() - 6)
            } else {
                String::new()
            };
            let _ = write!(
                out,
                "<td><small>{}{}</small></td>",
                escape(&preview.join(" / ")),
                escape(&suffix)
            );
        }
    }
    out.push_str("</tr>");

    out.push_str("</tbody></table></div></section></main>");
    out.push_str(bunsen_font_script(view.editorial));
    out.push_str(char_actions_script(view.editorial));
    out.push_str(search_suggest_script(view.editorial));
    out.push_str(tray_script(view.editorial));
    out.push_str(webmcp_script(view.editorial));
    out.push_str("</body></html>");
    out
}

pub(super) fn render_components(
    ids_query: &str,
    elements_query: &str,
    scheme: &str,
    view: &VersionView<'_>,
    ids_list: Option<&moji_search_core::api::SearchListResponse<moji_search_core::api::IdsRow>>,
    comp_list: Option<
        &moji_search_core::api::SearchListResponse<moji_search_core::api::ComponentCharRow>,
    >,
) -> String {
    let selected = view.selected;
    let linked_version = view.pinned.then_some(selected.publication_key.as_str());
    let mut out = String::from(concat!(
        "<!doctype html><html lang=\"ja\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
        "<link rel=\"stylesheet\" href=\"/search/style.css\"><title>部品・IDS 逆引き | moji</title></head>",
        "<body><header class=\"masthead\"><a href=\"/\">moji</a><span>部品・IDS 逆引き</span></header><main>",
        "<section class=\"search-panel\"><h1>部品・IDS から探す</h1>",
    ));
    if !view.editorial {
        render_nav(&mut out, "/components");
    }
    if view.editorial {
        out.push_str("<form method=\"get\" action=\"/components\">");
    } else {
        out.push_str("<form method=\"get\" action=\"/components\" toolname=\"open_component_search\" tooldescription=\"Open the moji component and IDS reverse-lookup page.\" toolautosubmit>");
    }
    out.push_str("<div><label for=\"ids-q\">IDS 式</label><input id=\"ids-q\" name=\"q\" maxlength=\"80\" placeholder=\"例　⿰氵干\" toolparamdescription=\"Ideographic Description Sequence expression (e.g. ⿰氵干).\" value=\"");
    let _ = write!(
        out,
        "{}\"></div><div><label for=\"elems\">要素（漢字・U+符号・MJ図形 ID をカンマ区切り AND）</label><input id=\"elems\" name=\"elements\" maxlength=\"120\" placeholder=\"例　木,目 または MJ006357,MJ006368\" toolparamdescription=\"Comma-separated Kanji characters, U+ codepoints, or MJ component IDs for AND lookup (e.g. 木,目 or MJ006357,MJ006368).\" value=\"{}\"></div>",
        escape(ids_query),
        escape(elements_query)
    );
    let _ = write!(
        out,
        "<input type=\"hidden\" name=\"scheme\" value=\"{}\"><button type=\"submit\">検索</button></form>",
        escape(scheme)
    );
    out.push_str("<nav aria-label=\"部品検索例\"><span>検索例</span>");
    for (label, param_name, val) in [
        ("IDS: ⿰氵干", "q", "⿰氵干"),
        ("IDS: ⿰木目", "q", "⿰木目"),
        ("要素 AND: 木,目", "elements", "木,目"),
        ("要素 AND: 水,干", "elements", "水,干"),
        ("要素 AND: 口,木", "elements", "口,木"),
    ] {
        let mut ser = url::form_urlencoded::Serializer::new(String::from("/components?"));
        ser.append_pair(param_name, val);
        if let Some(ver) = linked_version {
            ser.append_pair("version", ver);
        }
        let _ = write!(out, "<a href=\"{}\">{label}</a>", escape(&ser.finish()));
    }
    out.push_str("</nav><p class=\"secondary\">漢字や <code>U+XXXX</code> を指定すると対応する MJ 要素図形 ID へ自動解決して AND 検索します。</p></section>");

    if let Some(list) = ids_list {
        let _ = write!(
            out,
            "<section class=\"panel\"><h2>IDS 検索結果</h2><p class=\"secondary\">{} 件（{}）</p>",
            list.count,
            escape(&selected.label)
        );
        if list.results.is_empty() {
            out.push_str("<p class=\"secondary\">該当する文字はありませんでした。</p>");
        } else {
            out.push_str("<ul class=\"members\">");
            for item in &list.results {
                let label = item.char_text.as_deref().unwrap_or(&item.identifier_value);
                let mut href = detail_path(&item.identifier_value);
                if let Some(ver) = linked_version {
                    href = url::form_urlencoded::Serializer::new(format!("{href}?"))
                        .append_pair("version", ver)
                        .finish();
                }
                let tray_btn = if view.editorial {
                    String::new()
                } else {
                    let g_str = item.char_text.as_deref().unwrap_or("");
                    format!(
                        " {}",
                        tray_add_button(&item.identifier_value, g_str, "", "", "+", true)
                    )
                };
                let _ = write!(
                    out,
                    "<li><a class=\"identifier\" href=\"{}\">{}</a> <small>{}</small>{tray_btn}</li>",
                    escape(&href),
                    if item.char_text.is_some() {
                        glyph_span(label)
                    } else {
                        escape(label)
                    },
                    escape(&item.ids_string)
                );
            }
            out.push_str("</ul>");
        }
        out.push_str("</section>");
    }

    if let Some(list) = comp_list {
        let _ = write!(
            out,
            "<section class=\"panel\"><h2>要素逆引き結果（{}）</h2><p class=\"secondary\">{} 件（{}）</p>",
            escape(scheme),
            list.count,
            escape(&selected.label)
        );
        if list.results.is_empty() {
            out.push_str("<p class=\"secondary\">該当する図形はありませんでした。</p>");
        } else {
            if !view.editorial {
                out.push_str("<div class=\"glyph-toolbar\"><div class=\"font-switcher\" role=\"group\" aria-label=\"表示書体\">\
                    <button type=\"button\" class=\"font-switch-btn is-active\" data-glyph-font-btn=\"mincho\" aria-pressed=\"true\">文選明朝</button>\
                    <button type=\"button\" class=\"font-switch-btn\" data-glyph-font-btn=\"gothic\" aria-pressed=\"false\">文選ゴシック</button>\
                    <button type=\"button\" class=\"font-switch-btn\" data-glyph-font-btn=\"system\" aria-pressed=\"false\">端末標準</button>\
                    </div></div>");
            }
            out.push_str("<ul class=\"members\">");
            for item in &list.results {
                let target_id = item.unicode_value.as_deref().unwrap_or(&item.parent_value);
                let mut href = detail_path(target_id);
                if let Some(ver) = linked_version {
                    href = url::form_urlencoded::Serializer::new(format!("{href}?"))
                        .append_pair("version", ver)
                        .finish();
                }
                let display = match item.char_text.as_deref() {
                    Some(ch) => format!("{} <small>{}</small>", glyph_span(ch), escape(&item.parent_value)),
                    None => escape(&item.parent_value),
                };
                let meta = match item.unicode_value.as_deref() {
                    Some(u) if u != item.parent_value => format!("{u} · {}", item.license_layer),
                    _ => item.license_layer.clone(),
                };
                let tray_btn = if view.editorial {
                    String::new()
                } else {
                    let g_str = item.char_text.as_deref().unwrap_or("");
                    format!(" {}", tray_add_button(target_id, g_str, "", "", "+", true))
                };
                let _ = write!(
                    out,
                    "<li><a class=\"identifier\" href=\"{}\" title=\"{}\">{display}</a> <small>{}</small>{tray_btn}</li>",
                    escape(&href),
                    escape(target_id),
                    escape(&meta)
                );
            }
            out.push_str("</ul>");
        }
        out.push_str("</section>");
    }

    out.push_str("</main>");
    out.push_str(bunsen_font_script(view.editorial));
    out.push_str(char_actions_script(view.editorial));
    out.push_str(tray_script(view.editorial));
    out.push_str(webmcp_script(view.editorial));
    out.push_str("</body></html>");
    out
}

fn render_nav(out: &mut String, current: &str) {
    out.push_str("<nav aria-label=\"検索機能\">");
    for (href, label) in [
        ("/search", "文字検索"),
        ("/radicals", "部首一覧"),
        ("/check", "文字列チェック"),
        ("/components", "部品・IDS"),
        ("/handwriting", "手書き"),
        ("/hentaigana", "変体仮名"),
        ("/codemap", "コードマップ"),
        ("/internals", "内部データ"),
    ] {
        if href == current {
            let _ = write!(out, "<strong>{label}</strong>");
        } else {
            let _ = write!(out, "<a href=\"{href}\">{label}</a>");
        }
    }
    out.push_str("</nav>");
}

pub(super) fn render_handwriting(view: &VersionView<'_>) -> String {
    let mut out = String::from(concat!(
        "<!doctype html><html lang=\"ja\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
        "<link rel=\"stylesheet\" href=\"/search/style.css\"><title>手書き文字検索 | moji</title></head>",
        "<body><header class=\"masthead\"><a href=\"/\">moji</a><span>手書き文字検索</span></header><main>",
        "<section class=\"search-panel\"><h1>手書き文字検索</h1>",
    ));
    render_nav(&mut out, "/handwriting");
    let _ = write!(
        out,
        "<p class=\"secondary\">選択中の版: {}（候補はブラウザー内 WASM で照合します）</p></section>",
        escape(&view.selected.label)
    );
    out.push_str(
        &include_str!("handwriting.html")
            .replace("hidden>", "open>"),
    );
    out.push_str("</main>");
    out.push_str(tray_script(view.editorial));
    out.push_str(webmcp_script(view.editorial));
    out.push_str("</body></html>");
    out
}

pub(super) fn render_hentaigana(
    sound: &str,
    source_kanji: &str,
    view: &VersionView<'_>,
    rows: &[moji_search_core::api::HentaiganaRow],
) -> String {
    let mut out = String::from(concat!(
        "<!doctype html><html lang=\"ja\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
        "<link rel=\"stylesheet\" href=\"/search/style.css\"><title>変体仮名検索 | moji</title></head>",
        "<body><header class=\"masthead\"><a href=\"/\">moji</a><span>変体仮名</span></header><main>",
        "<section class=\"search-panel\"><h1>変体仮名を探す</h1>",
    ));
    render_nav(&mut out, "/hentaigana");
    if view.editorial {
        out.push_str("<form method=\"get\" action=\"/hentaigana\">");
    } else {
        out.push_str("<form method=\"get\" action=\"/hentaigana\" toolname=\"open_hentaigana_search\" tooldescription=\"Open the moji hentaigana search page filtered by phonetic sound (hiragana) or source kanji.\" toolautosubmit>");
    }
    let _ = write!(
        out,
        "<div><label for=\"sound\">音価（ひらがな）</label><input id=\"sound\" name=\"sound\" maxlength=\"16\" placeholder=\"例　え\" toolparamdescription=\"Phonetic sound value in hiragana (e.g. え).\" value=\"{}\"></div>",
        escape(sound)
    );
    let _ = write!(
        out,
        "<div><label for=\"sk\">字母漢字</label><input id=\"sk\" name=\"source_kanji\" maxlength=\"16\" placeholder=\"例　衣\" toolparamdescription=\"Source kanji (字母漢字, e.g. 衣).\" value=\"{}\"></div><button type=\"submit\">検索</button></form></section>",
        escape(source_kanji)
    );
    let _ = write!(
        out,
        "<section class=\"panel\"><h2>結果（{} 件・{}）</h2>",
        rows.len(),
        escape(&view.selected.label)
    );
    if rows.is_empty() {
        out.push_str("<p class=\"secondary\">該当する変体仮名はありませんでした。</p>");
    } else {
        out.push_str("<div class=\"table-scroll\"><table><thead><tr><th scope=\"col\">字形</th><th scope=\"col\">図形名</th><th scope=\"col\">音価</th><th scope=\"col\">字母</th><th scope=\"col\">Unicode 名・出典</th></tr></thead><tbody>");
        for r in rows {
            let sk = r
                .source_kanji_char
                .as_deref()
                .map(glyph_span)
                .or_else(|| r.source_kanji_value.as_deref().map(escape))
                .unwrap_or_else(|| "—".to_owned());
            let glyph_cell = r
                .glyph_value
                .as_deref()
                .and_then(glyph)
                .map(|g| glyph_span(&g))
                .unwrap_or_else(|| "<span class=\"muted-badge\" title=\"MJ変体仮名編で他符号へ統合済みの図形\">統合済</span>".to_owned());
            let code_ns = if r.mj_code.starts_with("GJ") { "gj" } else { "mj" };
            let name = r.unicode_name.as_deref().unwrap_or("");
            let ninjal = r
                .ninjal_url
                .as_deref()
                .filter(|u| u.starts_with("https://"))
                .map(|u| format!(" <a href=\"{}\">NINJAL</a>", escape(u)))
                .unwrap_or_default();
            let unified_note = if r.glyph_value.is_none() && code_ns == "mj" {
                " · UCS 未割当 / MJ 統合済図形"
            } else {
                ""
            };
            let tray_btn = if view.editorial {
                String::new()
            } else {
                let g_str = r
                    .glyph_value
                    .as_deref()
                    .and_then(glyph)
                    .unwrap_or_default();
                format!(" {}", tray_add_button(&r.mj_code, &g_str, "", "変体仮名", "+", true))
            };
            let _ = write!(
                out,
                "<tr><td class=\"hentaigana-glyph\">{glyph_cell}</td><td>{}{tray_btn}</td><td>{}</td><td>{sk}</td><td>{}{ninjal}<small>{}{unified_note}</small></td></tr>",
                identifier_link(code_ns, &r.mj_code, None),
                escape(&r.sound_value),
                escape(name),
                escape(&r.license_layer),
            );
        }
        out.push_str("</tbody></table></div>");
    }
    out.push_str("<p class=\"secondary\">出典: IPA / 文字情報技術促進協議会 MJ文字情報一覧表 変体仮名編（CC BY-SA 2.1 JP）・デジタル庁 代替マップ 1.0版</p></section></main>");
    out.push_str(bunsen_font_script(view.editorial));
    out.push_str(tray_script(view.editorial));
    out.push_str(webmcp_script(view.editorial));
    out.push_str("</body></html>");
    out
}

pub(super) fn render_codemap(
    view: &VersionView<'_>,
    blocks: &[moji_search_core::api::CodemapBlockRow],
    block_view: Option<
        &(
            moji_search_core::api::CodemapBlockRow,
            moji_search_core::api::SearchListResponse<moji_search_core::api::CharacterSummary>,
        ),
    >,
    selected_charsets: &[moji_search_core::charset::CharsetId],
) -> String {
    let selected = view.selected;
    let linked_version = view.pinned.then_some(selected.publication_key.as_str());
    let mut out = String::from(concat!(
        "<!doctype html><html lang=\"ja\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
        "<link rel=\"stylesheet\" href=\"/search/style.css\"><title>コードマップ | moji</title></head>",
        "<body><header class=\"masthead\"><a href=\"/\">moji</a><span>コードマップ</span></header><main>",
        "<section class=\"search-panel\"><h1>Unicode ブロック別収録状況</h1>",
    ));
    render_nav(&mut out, "/codemap");
    let _ = write!(
        out,
        "<p class=\"secondary\">対象版: {}（ブロック名をクリックすると収録文字一覧を閲覧できます）</p></section>",
        escape(&selected.label)
    );

    if let Some((block, list)) = block_view {
        let start_idx = if list.results.is_empty() {
            0
        } else {
            u64::from(list.offset) + 1
        };
        let end_idx = u64::from(list.offset) + list.results.len() as u64;
        out.push_str("<section class=\"panel\"><div class=\"codemap-block-header\">");
        let _ = write!(
            out,
            "<h2>{}（U+{:04X}–U+{:04X}）</h2><a href=\"/codemap\">ブロック一覧に戻る</a></div>\
             <p class=\"secondary\">全 {} 件中 {}–{} 件を表示（常用 {} / 人名用 {} / JIS X 0213 {} / MJ {} / GJ {}）</p>",
            escape(&block.block_name),
            block.start_cp,
            block.end_cp,
            list.total,
            start_idx,
            end_idx,
            block.joyo,
            block.jinmei,
            block.jisx0213,
            block.mj,
            block.gj,
        );
        // Charset filter form for this block
        out.push_str("<form method=\"get\" action=\"/codemap\">");
        let _ = write!(out, "<input type=\"hidden\" name=\"block\" value=\"{}\">", block.block_id);
        if let Some(ver) = linked_version {
            let _ = write!(out, "<input type=\"hidden\" name=\"version\" value=\"{}\">", escape(ver));
        }
        {
            use moji_search_core::charset::CharsetId;
            out.push_str("<fieldset class=\"charset-filter-row\"><legend class=\"sr-only\">文字規格フィルタ</legend><span class=\"filter-label\">規格絞り込み</span>");
            for (id, label) in [
                (CharsetId::Joyo, "常用"),
                (CharsetId::Jinmei, "人名用"),
                (CharsetId::JisX0213, "JIS X 0213"),
                (CharsetId::Mj, "MJ"),
                (CharsetId::Gj, "GJ"),
            ] {
                let checked = if selected_charsets.contains(&id) {
                    " checked"
                } else {
                    ""
                };
                let _ = write!(
                    out,
                    "<label class=\"filter-chip\"><input type=\"checkbox\" name=\"charset\" value=\"{}\"{checked}><span>{label}</span></label>",
                    id.as_str()
                );
            }
            out.push_str("<button type=\"submit\">絞り込む</button></fieldset>");
        }
        out.push_str("</form>");

        if list.results.is_empty() {
            out.push_str("<p class=\"secondary\">該当する文字はありませんでした。</p>");
        } else {
            out.push_str("<ul class=\"members\">");
            for item in &list.results {
                let label = item
                    .char_text
                    .as_deref()
                    .unwrap_or(&item.identifier_value);
                let mut href = detail_path(&item.identifier_value);
                if let Some(ver) = linked_version {
                    href = url::form_urlencoded::Serializer::new(format!("{href}?"))
                        .append_pair("version", ver)
                        .finish();
                }
                let _ = write!(
                    out,
                    "<li><a class=\"identifier\" href=\"{}\" title=\"{}\">{}</a> <small>{}</small></li>",
                    escape(&href),
                    escape(&item.identifier_value),
                    if item.char_text.is_some() {
                        glyph_span(label)
                    } else {
                        escape(label)
                    },
                    escape(&item.hex),
                );
            }
            out.push_str("</ul>");

            let has_prev = list.offset > 0;
            let has_next = u64::from(list.offset) + (list.results.len() as u64) < list.total;
            if has_prev || has_next {
                let page_href = |new_offset: u32| {
                    let mut ser = url::form_urlencoded::Serializer::new(String::from("/codemap?"));
                    ser.append_pair("block", &block.block_id.to_string());
                    if let Some(ver) = linked_version {
                        ser.append_pair("version", ver);
                    }
                    for cs in selected_charsets {
                        ser.append_pair("charset", cs.as_str());
                    }
                    ser.append_pair("limit", &list.limit.to_string());
                    if new_offset > 0 {
                        ser.append_pair("offset", &new_offset.to_string());
                    }
                    escape(&ser.finish())
                };
                out.push_str("<nav class=\"pagination\" aria-label=\"ページ移動\">");
                if has_prev {
                    let prev_off = list.offset.saturating_sub(list.limit);
                    let _ = write!(
                        out,
                        "<a class=\"page-link\" href=\"{}\">← 前の {} 件</a>",
                        page_href(prev_off),
                        list.limit
                    );
                }
                if has_next {
                    let next_off = list.offset.saturating_add(list.limit);
                    let _ = write!(
                        out,
                        "<a class=\"page-link\" href=\"{}\">次の {} 件 →</a>",
                        page_href(next_off),
                        list.limit
                    );
                }
                out.push_str("</nav>");
            }
        }
        out.push_str("</section>");
    }

    out.push_str("<section class=\"panel\"><h2>ブロック一覧</h2>");
    if blocks.is_empty() {
        out.push_str("<p class=\"secondary\">この版にブロック集計データはありません。</p>");
    } else {
        out.push_str("<div class=\"table-scroll\"><table><thead><tr><th scope=\"col\">ブロック</th><th scope=\"col\">範囲</th><th scope=\"col\">収録</th><th scope=\"col\">収録率</th><th scope=\"col\">常用</th><th scope=\"col\">人名用</th><th scope=\"col\">JIS X 0213</th><th scope=\"col\">MJ</th><th scope=\"col\">GJ</th></tr></thead><tbody>");
        for b in blocks {
            let span = u64::from(b.end_cp.saturating_sub(b.start_cp)) + 1;
            let pct = b
                .total
                .min(span)
                .saturating_mul(1000)
                .checked_div(span)
                .unwrap_or(0) as f64
                / 10.0;
            let mut ser = url::form_urlencoded::Serializer::new(String::from("/codemap?"));
            ser.append_pair("block", &b.block_id.to_string());
            if let Some(ver) = linked_version {
                ser.append_pair("version", ver);
            }
            let _ = write!(
                out,
                "<tr><td><a href=\"{}\">{}</a></td><td><code>U+{:04X}–U+{:04X}</code></td><td>{}</td><td class=\"coverage-cell\"><progress class=\"coverage-meter\" value=\"{}\" max=\"{}\"></progress> <small>{pct:.1}%</small></td><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>",
                escape(&ser.finish()),
                escape(&b.block_name),
                b.start_cp,
                b.end_cp,
                b.total,
                b.total.min(span),
                span,
                b.joyo,
                b.jinmei,
                b.jisx0213,
                b.mj,
                b.gj
            );
        }
        out.push_str("</tbody></table></div>");
    }
    out.push_str("</section></main>");
    if block_view.is_some() {
        out.push_str(bunsen_font_script(view.editorial));
    }
    out.push_str(tray_script(view.editorial));
    out.push_str(webmcp_script(view.editorial));
    out.push_str("</body></html>");
    out
}

pub(super) fn render_radicals(
    filter_q: &str,
    stroke_filter: Option<u8>,
    view: &VersionView<'_>,
    radicals: &[moji_search_core::api::RadicalSummaryRow],
    selected_charsets: &[moji_search_core::charset::CharsetId],
) -> String {
    let selected = view.selected;
    let linked_version = view.pinned.then_some(selected.publication_key.as_str());
    let mut out = String::from(concat!(
        "<!doctype html><html lang=\"ja\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
        "<link rel=\"stylesheet\" href=\"/search/style.css\"><title>康熙部首一覧（214 部首） | moji</title></head>",
        "<body><header class=\"masthead\"><a href=\"/\">moji</a><span>康熙部首一覧</span></header><main>",
        "<section class=\"search-panel\"><h1>康熙部首一覧（214 部首）</h1>",
    ));
    if !view.editorial {
        render_nav(&mut out, "/radicals");
    }
    out.push_str("<form method=\"get\" action=\"/radicals\">");
    let _ = write!(
        out,
        "<div><label for=\"rad-q\">部首名（日本語・英語）</label><input id=\"rad-q\" name=\"q\" maxlength=\"40\" placeholder=\"例　さんずい、きへん、water\" value=\"{}\"></div>",
        escape(filter_q),
    );
    out.push_str("<div><label for=\"rad-stroke\">部首画数</label><select id=\"rad-stroke\" name=\"stroke\"><option value=\"\">すべて（1〜17画）</option>");
    for s in 1..=17u8 {
        let sel = if stroke_filter == Some(s) {
            " selected"
        } else {
            ""
        };
        let _ = write!(out, "<option value=\"{s}\"{sel}>{s} 画</option>");
    }
    out.push_str("</select></div>");
    if let Some(ver) = linked_version {
        let _ = write!(out, "<input type=\"hidden\" name=\"version\" value=\"{}\">", escape(ver));
    }
    out.push_str("<button type=\"submit\">絞り込む</button>");
    {
        use moji_search_core::charset::CharsetId;
        out.push_str("<fieldset class=\"charset-filter-row\"><legend class=\"sr-only\">文字規格フィルタ</legend><span class=\"filter-label\">規格絞り込み</span>");
        for (id, label) in [
            (CharsetId::Joyo, "常用"),
            (CharsetId::Jinmei, "人名用"),
            (CharsetId::JisX0213, "JIS X 0213"),
            (CharsetId::Mj, "MJ"),
            (CharsetId::Gj, "GJ"),
        ] {
            let checked = if selected_charsets.contains(&id) {
                " checked"
            } else {
                ""
            };
            let _ = write!(
                out,
                "<label class=\"filter-chip\"><input type=\"checkbox\" name=\"charset\" value=\"{}\"{checked}><span>{label}</span></label>",
                id.as_str()
            );
        }
        out.push_str("</fieldset>");
    }
    out.push_str("</form>");

    // Quick jump bar by stroke count
    out.push_str("<div class=\"stroke-jump-bar\" aria-label=\"画数ジャンプ\">");
    for s in 1..=17u8 {
        let mut ser = url::form_urlencoded::Serializer::new(String::from("/radicals?"));
        ser.append_pair("stroke", &s.to_string());
        if let Some(ver) = linked_version {
            ser.append_pair("version", ver);
        }
        for cs in selected_charsets {
            ser.append_pair("charset", cs.as_str());
        }
        let active = if stroke_filter == Some(s) {
            " is-active"
        } else {
            ""
        };
        let _ = write!(
            out,
            "<a class=\"stroke-jump-link{active}\" href=\"{}\">{s}画</a>",
            escape(&ser.finish())
        );
    }
    if stroke_filter.is_some() || !filter_q.trim().is_empty() || !selected_charsets.is_empty() {
        out.push_str("<a class=\"stroke-jump-link\" href=\"/radicals\">リセット</a>");
    }
    out.push_str("</div>");
    let _ = write!(
        out,
        "<p class=\"secondary\">対象版: {}（{} 部首を表示 · 検索欄では <code>85.11</code> や <code>さんずい 13</code> のように部首＋画数でも検索できます）</p></section>",
        escape(&selected.label),
        radicals.len(),
    );

    out.push_str("<section class=\"panel\">");
    if radicals.is_empty() {
        out.push_str("<p class=\"secondary\">一致する部首はありませんでした。</p>");
    } else {
        let mut by_stroke: BTreeMap<u8, Vec<&moji_search_core::api::RadicalSummaryRow>> =
            BTreeMap::new();
        for r in radicals {
            by_stroke.entry(r.stroke_count).or_default().push(r);
        }
        for (st, group) in by_stroke {
            let _ = write!(
                out,
                "<div class=\"radical-stroke-group\" id=\"stroke-{st}\"><h3>{st} 画（{} 部首）</h3><ul class=\"radical-grid\">",
                group.len(),
            );
            for r in group {
                let mut ser = url::form_urlencoded::Serializer::new(String::from("/search?"));
                ser.append_pair("radical", &r.radical_id.to_string());
                if let Some(ver) = linked_version {
                    ser.append_pair("version", ver);
                }
                for cs in selected_charsets {
                    ser.append_pair("charset", cs.as_str());
                }
                let _ = write!(
                    out,
                    "<li><a class=\"radical-tile\" href=\"{}\" title=\"第{}部 {} ({})\">\
                     <span class=\"radical-tile-glyph\">{}</span>\
                     <span class=\"radical-tile-name\">{}</span>\
                     <span class=\"radical-tile-meta\">#{} · {}字</span></a></li>",
                    escape(&ser.finish()),
                    r.radical_id,
                    escape(&r.name_ja),
                    escape(&r.name_en),
                    glyph_span(&r.radical_char),
                    escape(&r.name_ja),
                    r.radical_id,
                    r.char_count,
                );
            }
            out.push_str("</ul></div>");
        }
    }
    out.push_str("</section></main>");
    out.push_str(bunsen_font_script(view.editorial));
    out.push_str(tray_script(view.editorial));
    out.push_str(webmcp_script(view.editorial));
    out.push_str("</body></html>");
    out
}

pub(super) fn render_internals(
    view: &VersionView<'_>,
    tables: &[moji_search_core::api::PublicTableInfo],
    sql: &str,
    sql_result: Option<&std::result::Result<serde_json::Value, String>>,
) -> String {
    let mut out = String::from(concat!(
        "<!doctype html><html lang=\"ja\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
        "<link rel=\"stylesheet\" href=\"/search/style.css\"><title>内部データ・SQL 照会 | moji</title></head>",
        "<body><header class=\"masthead\"><a href=\"/\">moji</a><span>内部データ閲覧</span></header><main>",
        "<section class=\"search-panel\"><h1>公開テーブルと読み取り専用 SQL</h1>",
    ));
    render_nav(&mut out, "/internals");
    let _ = write!(
        out,
        "<p class=\"secondary\">対象版: {}（公開テーブル許可リスト制・最大 1,000 行）</p>",
        escape(&view.selected.label)
    );
    let _ = write!(
        out,
        "<form class=\"editorial-form\" method=\"get\" action=\"/internals\"><div><label for=\"sql\">SQL（SELECT / WITH のみ）</label><textarea id=\"sql\" name=\"sql\" rows=\"3\" placeholder=\"SELECT hex, char_text FROM search_characters LIMIT 20\">{}</textarea></div><button type=\"submit\">実行</button></form></section>",
        escape(sql)
    );
    if let Some(res) = sql_result {
        out.push_str("<section class=\"panel\"><h2>実行結果</h2>");
        match res {
            Ok(data) => {
                let text = serde_json::to_string_pretty(data).unwrap_or_default();
                let _ = write!(out, "<pre>{}</pre>", escape(&text));
            }
            Err(msg) => {
                let _ = write!(out, "<p role=\"alert\">{}</p>", escape(msg));
            }
        }
        out.push_str("</section>");
    }
    if !view.editorial {
        out.push_str(
            "<section class=\"panel\" id=\"relate-cypher-panel\">\
             <h2>ブラウザ内グラフ探索（Relate Web Worker / 読み取り専用 Cypher）</h2>\
             <p class=\"secondary\">API から任意の文字の近傍サブグラフ（最大 3 hop）またはローカルの <code>export-relate</code> JSON スライスを読み込み、読み取り専用 Cypher クエリを検証・実行できます。</p>\
             <div class=\"relate-controls\">\
               <label for=\"relate-seed\">中心文字 / 符号</label>\
               <input id=\"relate-seed\" type=\"text\" maxlength=\"32\" value=\"斎\" data-relate-seed>\
               <label for=\"relate-hops\">深さ</label>\
               <select id=\"relate-hops\" data-relate-hops><option value=\"1\">1 hop</option><option value=\"2\" selected>2 hops</option><option value=\"3\">3 hops</option></select>\
               <button type=\"button\" data-relate-load>API からサブグラフ読込</button>\
               <label class=\"file-upload-btn\">JSON スライス読込<input type=\"file\" accept=\".json\" data-relate-file hidden></label>\
             </div>\
             <div class=\"editorial-form\">\
               <div><label for=\"relate-cypher\">読み取り専用 Cypher クエリ</label>\
               <textarea id=\"relate-cypher\" rows=\"3\" data-relate-cypher>MATCH (a:Character)-[r:VARIANT_OF]-(b:Character) RETURN a.value, r.kind, r.src, b.value LIMIT 25</textarea></div>\
               <div class=\"editorial-actions\">\
                 <button type=\"button\" data-relate-run>Cypher を検証・実行</button>\
                 <button type=\"button\" class=\"secondary-btn\" data-relate-sample=\"edges\">辺一覧サンプル</button>\
                 <button type=\"button\" class=\"secondary-btn\" data-relate-sample=\"sources\">出典別集計サンプル</button>\
               </div>\
             </div>\
             <p class=\"secondary\" data-relate-status role=\"status\">サブグラフを読み込むとブラウザ内で探索できます。</p>\
             <pre data-relate-output hidden></pre>\
             </section>",
        );
    }
    out.push_str("<section class=\"panel\"><h2>公開テーブル一覧</h2><div class=\"table-scroll\"><table><thead><tr><th scope=\"col\">テーブル</th><th scope=\"col\">行数</th></tr></thead><tbody>");
    for t in tables {
        let _ = write!(
            out,
            "<tr><td><code>{}</code></td><td>{}</td></tr>",
            escape(&t.name),
            t.row_count
        );
    }
    out.push_str("</tbody></table></div></section></main>");
    if !view.editorial {
        out.push_str("<script type=\"module\" src=\"/search/internals-relate.mjs\"></script>");
    }
    out.push_str(tray_script(view.editorial));
    out.push_str(webmcp_script(view.editorial));
    out.push_str("</body></html>");
    out
}

fn check_warning_label(code: &str) -> (&'static str, &'static str) {
    match code {
        "outside_jisx0213" => ("JIS外", "check-warn-chip"),
        "cp932_unsupported" => ("CP932不可", "check-warn-chip"),
        "cp932_non_roundtrip" => ("CP932往復不可", "check-warn-chip"),
        "cp932_vendor_ext" => ("機種依存", "check-warn-chip"),
        "nfc_change" => ("NFC変化", "check-warn-chip"),
        "nfkc_radical" => ("部首文字", "check-warn-chip"),
        "surrogate_pair" => ("サロゲート", "check-warn-chip"),
        "pua" => ("PUA", "check-warn-chip"),
        "jp90_diff" => ("JIS90/2004差", "check-info-chip"),
        "ivs_moji_joho_only" => ("Moji_Johoのみ", "check-info-chip"),
        "invisible_or_nfd" => ("不可視/NFD", "check-warn-chip"),
        "variant_mix" => ("表記ゆれ", "check-info-chip"),
        _ => ("注意", "check-info-chip"),
    }
}

pub(super) fn render_check(
    input: &str,
    view: &VersionView<'_>,
    profile: &str,
    result: Option<&moji_search_core::api::TextCheckResponse>,
) -> String {
    let selected = view.selected;
    let linked_version = view.pinned.then_some(selected.publication_key.as_str());
    let mut out = String::from(concat!(
        "<!doctype html><html lang=\"ja\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
        "<link rel=\"stylesheet\" href=\"/search/style.css\"><title>文字列チェック・JIS X 0213 縮退プレビュー | moji</title></head>",
        "<body><header class=\"masthead\"><a href=\"/\">moji</a><span>文字列チェック</span></header><main>",
        "<section class=\"search-panel\"><h1>文字列チェック・JIS X 0213 縮退プレビュー</h1>",
    ));
    if !view.editorial {
        render_nav(&mut out, "/check");
    }
    if view.editorial {
        out.push_str("<form class=\"editorial-form\" method=\"post\" action=\"/check\">");
    } else {
        out.push_str("<form class=\"editorial-form\" method=\"post\" action=\"/check\" toolname=\"open_text_check\" tooldescription=\"Open the moji batch text character preflight checker (CP932, NFC/NFKC, surrogate pairs, invisible/NFD marks, JIS90/2004, IVS, variant mixing, and JIS X 0213 shrink preview).\" toolautosubmit>");
    }
    let _ = write!(
        out,
        "<div><label for=\"check-text\">診断する文字列（最大 2,000 トークン・IVS / 結合文字対応）</label>\
         <textarea id=\"check-text\" name=\"text\" rows=\"4\" maxlength=\"4000\" required placeholder=\"例　葛\u{E0100}飾区髙橋齋藤・斎藤・﨑山・𠮷野家・福神・〜\" toolparamdescription=\"Japanese text to check against CP932, Unicode normalization, JIS90/2004, IVS collections, Joyo, Jinmei, and JIS X 0213.\">{}</textarea></div>",
        escape(input),
    );
    out.push_str("<fieldset class=\"check-profile-row\"><legend class=\"sr-only\">チェック目的プリセット</legend><span class=\"filter-label\">目的プリセット</span>");
    for (val, label) in [
        ("all", "総合"),
        ("dev", "開発・システム"),
        ("dtp", "DTP・校正"),
        ("admin", "行政・移行"),
    ] {
        let checked = if profile == val { " checked" } else { "" };
        let _ = write!(
            out,
            "<label class=\"filter-chip\"><input type=\"radio\" name=\"profile\" value=\"{val}\"{checked}><span>{label}</span></label>"
        );
    }
    out.push_str("</fieldset>");
    if !view.editorial {
        out.push_str("<div class=\"check-file-row\"><label class=\"file-upload-btn\" for=\"check-file-input\">テキスト / CSV / TSV ファイルを読込</label><input id=\"check-file-input\" type=\"file\" accept=\".txt,.csv,.tsv,.md,text/plain\" class=\"sr-only\"><small>ファイルはブラウザ内でのみ読み込まれます</small></div>");
    }
    out.push_str("<div><label for=\"version\">検索版</label><select id=\"version\" name=\"version\"><option value=\"\">現在の版</option>");
    for version in view.choices {
        let _ = write!(
            out,
            "<option value=\"{}\"{}>{}</option>",
            escape(&version.publication_key),
            if view.pinned && version.publication_key == selected.publication_key {
                " selected"
            } else {
                ""
            },
            escape(&version.label)
        );
    }
    out.push_str("</select></div><button type=\"submit\">チェックする</button></form>");

    out.push_str("<nav aria-label=\"チェック例\"><span>入力例</span>");
    for (label, sample, ex_profile) in [
        ("葛󠄀飾区髙橋齋藤・斎藤", "葛\u{E0100}飾区髙橋齋藤・斎藤", "dtp"),
        ("髙島屋・﨑山・𠮷野家・福神・〜", "髙島屋・﨑山・𠮷野家・福神・〜", "dev"),
        ("壹岐・邊見・渡邊", "壹岐・邊見・渡邊", "admin"),
        ("斎藤・齋藤・斉藤・齊藤", "斎藤・齋藤・斉藤・齊藤", "all"),
    ] {
        let mut ser = url::form_urlencoded::Serializer::new(String::from("/check?"));
        ser.append_pair("text", sample);
        ser.append_pair("profile", ex_profile);
        if let Some(ver) = linked_version {
            ser.append_pair("version", ver);
        }
        let _ = write!(out, "<a href=\"{}\">{label}</a>", escape(&ser.finish()));
    }
    out.push_str("</nav><p class=\"secondary\">入力文字列を 1 トークン単位（IVS・結合濁点を含む）で分解し、CP932 文字化け/機種依存/往復不可、NFC/部首変化、サロゲートペア、不可視・NFD 結合、JIS90/2004 字形差、IVS コレクション、異体字の表記ゆれ、JIS X 0213 縮退候補を一括診断します。</p></section>");

    if let Some(res) = result {
        let s = &res.summary;
        let cp932_risk = s.cp932_vendor_count + s.cp932_non_roundtrip_count;
        let _ = write!(
            out,
            "<section class=\"panel\"><h2>判定サマリー（{}）</h2>",
            escape(&selected.label),
        );
        if s.truncated {
            out.push_str("<p class=\"check-status-warn\" role=\"status\">入力が上限（2,000 トークン）を超えたため、先頭 2,000 トークンを診断しています。</p>");
        }
        let _ = write!(
            out,
            "<div class=\"check-summary-grid\">\
             <div class=\"check-metric\"><span class=\"check-metric-label\">総トークン</span><span class=\"check-metric-val\">{}</span></div>\
             <div class=\"check-metric\"><span class=\"check-metric-label\">常用 / 人名用</span><span class=\"check-metric-val\">{} / {}</span></div>\
             <div class=\"check-metric\"><span class=\"check-metric-label\">JIS X 0213 内</span><span class=\"check-metric-val\">{}</span></div>\
             <div class=\"check-metric{}\"><span class=\"check-metric-label\">JIS X 0213 外</span><span class=\"check-metric-val\">{}</span></div>\
             <div class=\"check-metric{}\"><span class=\"check-metric-label\">CP932 不可</span><span class=\"check-metric-val\">{}</span></div>\
             <div class=\"check-metric{}\"><span class=\"check-metric-label\">CP932 機種依存・往復</span><span class=\"check-metric-val\">{}</span></div>\
             <div class=\"check-metric{}\"><span class=\"check-metric-label\">NFC・部首変化</span><span class=\"check-metric-val\">{}</span></div>\
             <div class=\"check-metric{}\"><span class=\"check-metric-label\">サロゲートペア</span><span class=\"check-metric-val\">{}</span></div>\
             <div class=\"check-metric{}\"><span class=\"check-metric-label\">不可視・NFD</span><span class=\"check-metric-val\">{}</span></div>\
             <div class=\"check-metric\"><span class=\"check-metric-label\">IVS 異体字</span><span class=\"check-metric-val\">{}</span></div>\
             <div class=\"check-metric\"><span class=\"check-metric-label\">JIS90/2004 差</span><span class=\"check-metric-val\">{}</span></div>\
             <div class=\"check-metric{}\"><span class=\"check-metric-label\">表記ゆれ群</span><span class=\"check-metric-val\">{}</span></div>\
             <div class=\"check-metric\"><span class=\"check-metric-label\">代替候補あり</span><span class=\"check-metric-val\">{}</span></div>\
             </div></section>",
            s.total_tokens,
            s.joyo_count,
            s.jinmei_count,
            s.jisx0213_count,
            if s.outside_jisx0213_count > 0 { " check-metric-warn" } else { "" },
            s.outside_jisx0213_count,
            if s.cp932_unsupported_count > 0 { " check-metric-warn" } else { "" },
            s.cp932_unsupported_count,
            if cp932_risk > 0 { " check-metric-warn" } else { "" },
            cp932_risk,
            if s.norm_change_count > 0 { " check-metric-warn" } else { "" },
            s.norm_change_count,
            if s.surrogate_count > 0 { " check-metric-warn" } else { "" },
            s.surrogate_count,
            if s.invisible_count > 0 { " check-metric-warn" } else { "" },
            s.invisible_count,
            s.ivs_count,
            s.jp90_diff_count,
            if s.variant_mix_group_count > 0 { " check-metric-warn" } else { "" },
            s.variant_mix_group_count,
            s.with_substitute_count,
        );

        if !res.variant_mixes.is_empty() {
            let _ = write!(
                out,
                "<section class=\"panel\"><h2>表記ゆれ・異体字混在の検出（{} グループ）</h2>\
                 <p class=\"secondary\">同じ異体字クラスタに属する異なる字形が入力テキスト内に混在しています。</p>\
                 <ul class=\"variant-mix-list\">",
                res.variant_mixes.len()
            );
            for grp in &res.variant_mixes {
                let cmp_q: String = grp.variants.join("");
                let mut cmp_ser = url::form_urlencoded::Serializer::new(String::from("/search?"));
                cmp_ser.append_pair("q", &cmp_q);
                if let Some(v) = linked_version {
                    cmp_ser.append_pair("version", v);
                }
                let pos_str = grp
                    .positions
                    .iter()
                    .take(12)
                    .map(|p| format!("#{p}"))
                    .collect::<Vec<_>>()
                    .join(", ");
                out.push_str("<li class=\"variant-mix-item\"><div class=\"variant-mix-glyphs\">");
                for var in &grp.variants {
                    let _ = write!(out, "<span class=\"variant-mix-char\">{}</span>", glyph_span(var));
                }
                let _ = write!(
                    out,
                    "</div><div class=\"variant-mix-meta\"><small>位置: {}</small> <a class=\"tool-link\" href=\"{}\">この組を比較</a></div></li>",
                    escape(&pos_str),
                    escape(&cmp_ser.finish())
                );
            }
            out.push_str("</ul></section>");
        }

        out.push_str("<section class=\"panel\"><h2>JIS X 0213 縮退シミュレーション結果</h2><div class=\"glyph-toolbar\">");
        let _ = write!(
            out,
            "<button type=\"button\" class=\"copy-btn\" data-copy-text=\"{}\" data-check-converted-copy>変換後テキストをコピー</button>{}",
            escape(&res.converted_text),
            copy_button(&res.input, "元テキストをコピー"),
        );
        if !view.editorial {
            out.push_str("<div class=\"font-switcher\" role=\"group\" aria-label=\"表示書体\">\
                <button type=\"button\" class=\"font-switch-btn is-active\" data-glyph-font-btn=\"mincho\" aria-pressed=\"true\">文選明朝</button>\
                <button type=\"button\" class=\"font-switch-btn\" data-glyph-font-btn=\"gothic\" aria-pressed=\"false\">文選ゴシック</button>\
                <button type=\"button\" class=\"font-switch-btn\" data-glyph-font-btn=\"system\" aria-pressed=\"false\">端末標準</button>\
                </div>");
        }
        let escaped_conv = escape(&res.converted_text);
        let _ = write!(
            out,
            "</div><div id=\"check-converted-box\" class=\"check-converted-box bunsen-glyph\" data-bunsen-glyph=\"{escaped_conv}\">{escaped_conv}</div>\
             <p class=\"secondary\">JIS X 0213 外の文字・IVS に対して、公式の GJ/MJ/登記縮退マップ、異体字クラスタ内の JIS 収録字、または IVS 基底文字の優先順で適用したプレビューです。下の表の「適用」ボタンで個別に差し替えできます。</p></section>"
        );

        let initial_filter = match res.profile.as_str() {
            "dev" => "dev",
            "dtp" => "dtp",
            "admin" => "outside_jisx0213",
            _ => "all",
        };
        let _ = write!(
            out,
            "<section class=\"panel\" data-check-table-section data-initial-filter=\"{}\">\
             <div class=\"panel-head-row\"><h2>文字別診断（<span data-check-visible-count>{}</span> / {} 件）</h2>",
            escape(initial_filter),
            res.items.len(),
            res.items.len(),
        );
        if !view.editorial {
            out.push_str("<div class=\"check-toolbar\">\
                <button type=\"button\" class=\"secondary-btn\" data-tray-add-flagged>警告のある字をかごへ</button>\
                <button type=\"button\" class=\"secondary-btn\" data-check-export=\"csv\">CSV 書き出し</button>\
                <button type=\"button\" class=\"secondary-btn\" data-check-export=\"tsv\">TSV 書き出し</button>\
                </div>");
        }
        out.push_str("</div>");
        if !view.editorial {
            out.push_str("<div class=\"check-filter-bar\" role=\"group\" aria-label=\"診断行フィルタ\">");
            for (fk, flbl) in [
                ("all", "すべて"),
                ("warn", "問題・警告あり"),
                ("cp932", "CP932 問題"),
                ("outside_jisx0213", "JIS 外"),
                ("dtp", "DTP・IVS・JIS90"),
                ("dev", "開発（正規化・サロゲート・不可視）"),
            ] {
                let active_cls = if fk == initial_filter {
                    "font-switch-btn is-active"
                } else {
                    "font-switch-btn"
                };
                let pressed = if fk == initial_filter { "true" } else { "false" };
                let _ = write!(
                    out,
                    "<button type=\"button\" class=\"{active_cls}\" data-check-filter=\"{fk}\" aria-pressed=\"{pressed}\">{flbl}</button>"
                );
            }
            out.push_str("</div>");
        }
        out.push_str("<div class=\"table-scroll\"><table id=\"check-results-table\"><thead><tr>\
             <th scope=\"col\">#</th><th scope=\"col\">文字</th><th scope=\"col\">識別子</th>\
             <th scope=\"col\">CP932</th><th scope=\"col\">JIS X 0213</th>\
             <th scope=\"col\">開発・DTP 診断</th><th scope=\"col\">縮退マップ / クラスタ候補</th>\
             <th scope=\"col\">提案置換</th>\
             </tr></thead><tbody>");
        for item in &res.items {
            let outside = !item.in_jisx0213 && item.is_cjk_or_non_ascii;
            let has_warn = !item.warnings.is_empty();
            let row_cls = if outside || item.warnings.iter().any(|w| w == "cp932_unsupported" || w == "invisible_or_nfd") {
                " class=\"check-row-outside\""
            } else if has_warn {
                " class=\"check-row-warn\""
            } else {
                ""
            };
            let jis_label = if !item.is_cjk_or_non_ascii {
                "ASCII"
            } else if item.in_jisx0213 {
                "JIS X 0213 内"
            } else if item.is_ivs {
                "IVS（JIS外）"
            } else {
                "JIS X 0213 外"
            };
            let cp932_attr = item
                .cp932_hex
                .as_deref()
                .map(|h| format!("{h} ({})", item.cp932_label))
                .unwrap_or_else(|| item.cp932_label.clone());
            let mut notes_vec: Vec<String> = Vec::new();
            if let Some(ref n) = item.norm_change {
                notes_vec.push(n.clone());
            }
            if let Some(ref inv) = item.invisible_label {
                notes_vec.push(inv.clone());
            }
            if let Some(ref cell) = item.jp90_jis_cell {
                notes_vec.push(format!("JIS90/2004差 (区点 {cell})"));
            }
            if !item.ivs_collections.is_empty() {
                notes_vec.push(format!("IVS: {}", item.ivs_collections.join(", ")));
            }
            let notes_joined = notes_vec.join(" / ");
            let warnings_joined = item.warnings.join(",");
            let suggested_attr = item.suggested_replacement.as_deref().unwrap_or("");
            let status_html = if !item.is_cjk_or_non_ascii {
                "<span class=\"muted-badge\">ASCII</span>"
            } else if item.in_jisx0213 {
                "<span class=\"check-status-ok\">JIS X 0213 内</span>"
            } else if item.is_ivs {
                "<span class=\"check-status-warn\">IVS（JIS外）</span>"
            } else {
                "<span class=\"check-status-warn\">JIS X 0213 外</span>"
            };
            let glyph_disp = if item.invisible_label.is_some() && !item.is_ivs && item.token.chars().all(|c| c.is_control() || matches!(c as u32, 0x00A0 | 0x00AD | 0x200B..=0x200F | 0x202A..=0x202E | 0x2060 | 0x2066..=0x2069 | 0xFEFF)) {
                format!("<span class=\"muted-badge\">{}</span>", escape(&item.identifier_value))
            } else {
                glyph_span(&item.token)
            };
            let _ = write!(
                out,
                "<tr{row_cls} data-check-index=\"{}\" data-check-token=\"{}\" data-check-id=\"{}\" data-check-jis=\"{}\" data-check-cp932=\"{}\" data-check-warnings=\"{}\" data-check-notes=\"{}\" data-check-suggested=\"{}\">\
                 <td>{}</td><td class=\"check-glyph-cell\">{glyph_disp}</td><td>{} <small>{}</small></td><td>",
                item.index,
                escape(&item.token),
                escape(&item.identifier_value),
                escape(jis_label),
                escape(&cp932_attr),
                escape(&warnings_joined),
                escape(&notes_joined),
                escape(suggested_attr),
                item.index + 1,
                identifier_link(&item.namespace, &item.identifier_value, linked_version),
                escape(&item.identifier_value),
            );
            if let Some(ref hex) = item.cp932_hex {
                let _ = write!(
                    out,
                    "<code>{}</code><small>{}</small>",
                    escape(hex),
                    escape(&item.cp932_label)
                );
            } else {
                let _ = write!(
                    out,
                    "<span class=\"check-status-warn\">不可</span><small>{}</small>",
                    escape(&item.cp932_label)
                );
            }
            let _ = write!(out, "</td><td>{status_html}");
            if item.charset_mask != 0 || (1..=4).contains(&item.jis_level) {
                render_charset_badges(&mut out, item.charset_mask, item.jis_level);
            }
            out.push_str("</td><td>");
            if item.warnings.is_empty() && notes_vec.is_empty() {
                out.push('—');
            } else {
                out.push_str("<div class=\"check-diag-chips\">");
                for w in &item.warnings {
                    let (wlbl, wcls) = check_warning_label(w);
                    let _ = write!(out, "<span class=\"{wcls}\">{wlbl}</span>");
                }
                out.push_str("</div>");
                if !notes_vec.is_empty() {
                    let _ = write!(out, "<small>{}</small>", escape(&notes_joined));
                }
            }
            out.push_str("</td><td>");
            if item.substitutes.is_empty() && item.jis_cluster_candidates.is_empty() {
                out.push('—');
            } else {
                for sub in &item.substitutes {
                    let scheme_label = match sub.scheme.as_str() {
                        "gj" => "GJ代替",
                        "mj" => "MJ縮退",
                        "tk" => "登記縮退",
                        other => other,
                    };
                    let target = sub
                        .target_char
                        .as_deref()
                        .map(glyph_span)
                        .unwrap_or_else(|| escape(&sub.target_hex));
                    let apply_btn = sub
                        .target_char
                        .as_deref()
                        .filter(|_| !view.editorial)
                        .map(|tc| {
                            format!(
                                " <button type=\"button\" class=\"replace-chip-btn\" data-replace-index=\"{}\" data-replace-text=\"{}\">適用</button>",
                                item.index,
                                escape(tc)
                            )
                        })
                        .unwrap_or_default();
                    let _ = write!(
                        out,
                        "<div><small>{} {} →</small> {} <small>({})</small>{apply_btn}</div>",
                        escape(scheme_label),
                        escape(&sub.figure_code),
                        target,
                        escape(&sub.jisx0213_kuten),
                    );
                }
                if !item.jis_cluster_candidates.is_empty() {
                    out.push_str("<div><small>クラスタ JIS 候補:</small> ");
                    for cand in &item.jis_cluster_candidates {
                        if !view.editorial {
                            let _ = write!(
                                out,
                                "<button type=\"button\" class=\"replace-chip-btn\" data-replace-index=\"{}\" data-replace-text=\"{}\" title=\"変換後テキストに適用\">{}</button> ",
                                item.index,
                                escape(cand),
                                glyph_span(cand),
                            );
                        } else {
                            let _ = write!(out, "{} ", glyph_span(cand));
                        }
                    }
                    out.push_str("</div>");
                }
            }
            out.push_str("</td><td>");
            if let Some(rep) = &item.suggested_replacement {
                let _ = write!(out, "{} {}", glyph_span(rep), copy_button(rep, "コピー"));
            } else {
                out.push('—');
            }
            out.push_str("</td></tr>");
        }
        out.push_str("</tbody></table></div></section>");
    }

    out.push_str("</main>");
    out.push_str(bunsen_font_script(view.editorial));
    out.push_str(char_actions_script(view.editorial));
    if !view.editorial {
        out.push_str("<script type=\"module\" src=\"/search/check-tools.mjs\"></script>");
    }
    out.push_str(tray_script(view.editorial));
    out.push_str(webmcp_script(view.editorial));
    out.push_str("</body></html>");
    out
}

