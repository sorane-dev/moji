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

fn cluster(
    out: &mut String,
    detail: &Detail,
    version: Option<&str>,
    gj_pua_map: &BTreeMap<String, String>,
) {
    out.push_str("<section class=\"panel\"><h2>異体字クラスタ</h2><p class=\"secondary\"><a href=\"/glossary/#variant\">異体字クラスタとは</a></p>");
    if detail.cluster.is_empty() {
        out.push_str("<p class=\"secondary\">この版にクラスタの記録はありません。</p>");
    } else {
        out.push_str("<ul class=\"members\">");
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
            let _ = write!(
                out,
                "<li>{} <small>{}</small></li>",
                identifier_link_with_pua(ns, member, version, gj_pua_map),
                escape(member)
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

#[allow(clippy::too_many_arguments)]
pub(super) fn render(
    input: &str,
    view: &VersionView<'_>,
    detail: Option<&Detail>,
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
    out.push_str("</head><body><header class=\"masthead\"><a href=\"/\">moji</a><span>文字台帳プレビュー</span></header><main><section class=\"search-panel\"><h1>文字を探す</h1>");
    if view.editorial {
        out.push_str("<form method=\"get\" action=\"/search\">");
    } else {
        out.push_str("<form method=\"get\" action=\"/search\" toolname=\"open_character_search\" tooldescription=\"Open the moji character search results page for a character, Unicode codepoint, IVS, MJ/GJ figure code, reading, stroke count, meaning, or dictionary/code reference.\" toolautosubmit>");
    }
    out.push_str("<div><label for=\"search\">文字・符号・図形名</label><input id=\"search\" name=\"q\" maxlength=\"80\" required placeholder=\"例　壹、U+36A2 U+E0100、GJ000001\" toolparamdescription=\"Character, Unicode codepoint, IVS sequence, MJ/GJ figure code, reading, stroke count, meaning, or dictionary/code reference.\" value=\"");
    let _ = write!(
        out,
        "{}\"></div><div><label for=\"version\">検索版</label><select id=\"version\" name=\"version\" toolparamdescription=\"Publication version key (empty for active version).\"><option value=\"\">現在の版</option>",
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
    out.push_str("</select></div><button type=\"submit\">検索</button></form><nav aria-label=\"検索例\"><span>検索例</span>");
    for example in ["壹", "㚢", "GJ000001"] {
        let _ = write!(
            out,
            "<a href=\"{}\">{example}</a>",
            link(example, None, None, None)
        );
    }
    out.push_str(
        "</nav><p class=\"secondary\"><a href=\"/glossary/\">文字の用語集</a></p></section>",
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
            "<div><h2>{}</h2><p>{}</p>",
            escape(&id.value),
            escape(&selected.label)
        );
        if specimen_glyph.is_some() {
            out.push_str("<p class=\"secondary\">字形は文選明朝（Bunsen Mincho）の動的サブセット WOFF2 で表示します。</p>");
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
                 <p class=\"secondary variant-graph-status\" data-vg-status role=\"status\">グラフを読み込み中…</p>\
                 <div class=\"variant-graph-canvas\" data-vg-canvas></div>\
                 <p class=\"secondary variant-graph-detail\" data-vg-detail></p>\
                 <div class=\"variant-graph-legend\" data-vg-legend></div></section>",
                escape(&id.value),
            );
        }
        cluster(&mut out, detail, linked_version, gj_pua_map);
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
    if show_variant_graph {
        out.push_str("<script type=\"module\" src=\"/search/variant-graph.mjs\"></script>");
    }
    out.push_str(webmcp_script(view.editorial));
    out.push_str("</body></html>");
    out
}

pub(super) fn render_list(
    input: &str,
    view: &VersionView<'_>,
    heading: &str,
    list: &moji_search_core::api::SearchListResponse<moji_search_core::api::CharacterSummary>,
) -> String {
    let selected = view.selected;
    let linked_version = view.pinned.then_some(selected.publication_key.as_str());
    let mut out = String::from(concat!(
        "<!doctype html><html lang=\"ja\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
        "<link rel=\"stylesheet\" href=\"/search/style.css\"><title>文字検索 | moji</title></head>",
        "<body><header class=\"masthead\"><a href=\"/\">moji</a><span>文字台帳プレビュー</span></header><main>",
        "<section class=\"search-panel\"><h1>文字を探す</h1>",
    ));
    if view.editorial {
        out.push_str("<form method=\"get\" action=\"/search\">");
    } else {
        out.push_str("<form method=\"get\" action=\"/search\" toolname=\"open_character_search\" tooldescription=\"Open the moji character search results page for a character, Unicode codepoint, IVS, MJ/GJ figure code, reading, stroke count, meaning, or dictionary/code reference.\" toolautosubmit>");
    }
    out.push_str("<div><label for=\"search\">文字・符号・図形名・読み・画数・意味</label><input id=\"search\" name=\"q\" maxlength=\"80\" required placeholder=\"例　壹、かん、13、water、GJ000001\" toolparamdescription=\"Character, Unicode codepoint, IVS sequence, MJ/GJ figure code, reading, stroke count, meaning, or dictionary/code reference.\" value=\"");
    let _ = write!(
        out,
        "{}\"></div><div><label for=\"version\">検索版</label><select id=\"version\" name=\"version\" toolparamdescription=\"Publication version key (empty for active version).\"><option value=\"\">現在の版</option>",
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
    out.push_str("</select></div><button type=\"submit\">検索</button></form></section>");
    let _ = write!(
        out,
        "<section class=\"panel\"><h2>{}</h2><p class=\"secondary\">{} 件中 {} 件を表示（{}）</p>",
        escape(heading),
        list.total,
        list.count,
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
            let _ = write!(
                out,
                "<li><a class=\"identifier\" href=\"{}\" title=\"{}\">{}</a> <small>{} {}</small></li>",
                escape(&href),
                escape(&item.identifier_value),
                if item.char_text.is_some() {
                    glyph_span(label)
                } else {
                    escape(label)
                },
                escape(&item.hex),
                escape(&meta),
            );
        }
        out.push_str("</ul>");
    }
    out.push_str("</section></main>");
    out.push_str(bunsen_font_script(view.editorial));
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
    if view.editorial {
        out.push_str("<form method=\"get\" action=\"/components\">");
    } else {
        out.push_str("<form method=\"get\" action=\"/components\" toolname=\"open_component_search\" tooldescription=\"Open the moji component and IDS reverse-lookup page.\" toolautosubmit>");
    }
    out.push_str("<div><label for=\"ids-q\">IDS 式</label><input id=\"ids-q\" name=\"q\" maxlength=\"80\" placeholder=\"例　⿰氵干\" toolparamdescription=\"Ideographic Description Sequence expression (e.g. ⿰氵干).\" value=\"");
    let _ = write!(
        out,
        "{}\"></div><div><label for=\"elems\">要素図形 ID（カンマ区切り AND）</label><input id=\"elems\" name=\"elements\" maxlength=\"120\" placeholder=\"例　MJ006357,MJ006368\" toolparamdescription=\"Comma-separated component element IDs for AND lookup (e.g. MJ006357,MJ006368).\" value=\"{}\"></div>",
        escape(ids_query),
        escape(elements_query)
    );
    let _ = write!(
        out,
        "<input type=\"hidden\" name=\"scheme\" value=\"{}\"><button type=\"submit\">検索</button></form>",
        escape(scheme)
    );
    out.push_str("<p class=\"secondary\"><a href=\"/search\">文字検索へ戻る</a></p></section>");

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
                let _ = write!(
                    out,
                    "<li><a class=\"identifier\" href=\"{}\">{}</a> <small>{}</small></li>",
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
            out.push_str("<ul class=\"members\">");
            for item in &list.results {
                let mut href = detail_path(&item.parent_value);
                if let Some(ver) = linked_version {
                    href = url::form_urlencoded::Serializer::new(format!("{href}?"))
                        .append_pair("version", ver)
                        .finish();
                }
                let _ = write!(
                    out,
                    "<li><a class=\"identifier\" href=\"{}\">{}</a> <small>{}</small></li>",
                    escape(&href),
                    escape(&item.parent_value),
                    escape(&item.license_layer)
                );
            }
            out.push_str("</ul>");
        }
        out.push_str("</section>");
    }

    out.push_str("</main>");
    out.push_str(bunsen_font_script(view.editorial));
    out.push_str(webmcp_script(view.editorial));
    out.push_str("</body></html>");
    out
}

fn render_nav(out: &mut String, current: &str) {
    out.push_str("<nav aria-label=\"検索機能\">");
    for (href, label) in [
        ("/search", "文字検索"),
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
                .unwrap_or_else(|| "—".to_owned());
            let code_ns = if r.mj_code.starts_with("GJ") { "gj" } else { "mj" };
            let name = r.unicode_name.as_deref().unwrap_or("");
            let ninjal = r
                .ninjal_url
                .as_deref()
                .filter(|u| u.starts_with("https://"))
                .map(|u| format!(" <a href=\"{}\">NINJAL</a>", escape(u)))
                .unwrap_or_default();
            let _ = write!(
                out,
                "<tr><td class=\"hentaigana-glyph\">{glyph_cell}</td><td>{}</td><td>{}</td><td>{sk}</td><td>{}{ninjal}<small>{}</small></td></tr>",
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
    out.push_str(webmcp_script(view.editorial));
    out.push_str("</body></html>");
    out
}

pub(super) fn render_codemap(
    view: &VersionView<'_>,
    blocks: &[moji_search_core::api::CodemapBlockRow],
) -> String {
    let mut out = String::from(concat!(
        "<!doctype html><html lang=\"ja\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
        "<link rel=\"stylesheet\" href=\"/search/style.css\"><title>コードマップ | moji</title></head>",
        "<body><header class=\"masthead\"><a href=\"/\">moji</a><span>コードマップ</span></header><main>",
        "<section class=\"search-panel\"><h1>Unicode ブロック別収録状況</h1>",
    ));
    render_nav(&mut out, "/codemap");
    let _ = write!(
        out,
        "<p class=\"secondary\">対象版: {}</p></section><section class=\"panel\">",
        escape(&view.selected.label)
    );
    if blocks.is_empty() {
        out.push_str("<p class=\"secondary\">この版にブロック集計データはありません。</p>");
    } else {
        out.push_str("<div class=\"table-scroll\"><table><thead><tr><th scope=\"col\">ブロック</th><th scope=\"col\">範囲</th><th scope=\"col\">収録</th><th scope=\"col\">常用</th><th scope=\"col\">人名用</th><th scope=\"col\">JIS X 0213</th><th scope=\"col\">MJ</th><th scope=\"col\">GJ</th></tr></thead><tbody>");
        for b in blocks {
            let _ = write!(
                out,
                "<tr><td>{}</td><td>U+{:04X}–U+{:04X}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>",
                escape(&b.block_name),
                b.start_cp,
                b.end_cp,
                b.total,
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
    out.push_str("<section class=\"panel\"><h2>公開テーブル一覧</h2><div class=\"table-scroll\"><table><thead><tr><th scope=\"col\">テーブル</th><th scope=\"col\">行数</th></tr></thead><tbody>");
    for t in tables {
        let _ = write!(
            out,
            "<tr><td><code>{}</code></td><td>{}</td></tr>",
            escape(&t.name),
            t.row_count
        );
    }
    out.push_str("</tbody></table></div><p class=\"secondary\">グラフ探索（Cypher）は <code>/search/relate-client.mjs</code> から専用 Web Worker 上の <code>@relate/relate-wasm</code>（JSON チェックポイント <code>.rl</code> / スライス JSON）で実行できます。</p></section></main>");
    out.push_str(webmcp_script(view.editorial));
    out.push_str("</body></html>");
    out
}
