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
        "gj-repertoire" => "行政事務標準文字の図形一覧",
        "gj-reference-font" => "参照フォントの同梱表",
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

pub(super) fn identifier_link(namespace: &str, value: &str, version: Option<&str>) -> String {
    let name = shown(namespace, value);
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
    format!(
        "<a class=\"identifier\" href=\"{href}\" title=\"{}\">{}</a>",
        escape(value),
        escape(&name)
    )
}

fn relation_row(
    out: &mut String,
    relation: &Relation,
    version: Option<&str>,
    editorial_base: Option<&str>,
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
        identifier_link(
            &relation.subject_namespace,
            &relation.subject_value,
            version
        )
    );
    if let (Some(scope), Some(value)) = (&relation.object_namespace, &relation.object_value) {
        let _ = write!(
            out,
            " <span aria-label=\"から\">→</span> {}",
            identifier_link(scope, value, version)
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

fn cluster(out: &mut String, detail: &Detail, version: Option<&str>) {
    out.push_str("<section class=\"panel\"><h2>異体字クラスタ</h2><p class=\"secondary\"><a href=\"/glossary/#variant\">異体字クラスタとは</a></p>");
    if detail.cluster.is_empty() {
        out.push_str("<p class=\"secondary\">この版にクラスタの記録はありません。</p>");
    } else {
        out.push_str("<ul class=\"members\">");
        for member in &detail.cluster {
            let _ = write!(
                out,
                "<li>{} <small>{}</small></li>",
                identifier_link("unicode", member, version),
                escape(member)
            );
        }
        out.push_str("</ul>");
    }
    out.push_str("</section>");
}

fn difference(out: &mut String, detail: &Detail, version: &Version, other: &Detail) {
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
                relation_row(out, relation, Some(&to.version), None);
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

pub(super) fn render(
    input: &str,
    view: &VersionView<'_>,
    detail: Option<&Detail>,
    other: Option<&(&Version, Detail)>,
    message: Option<&str>,
    canonical: Option<&str>,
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
    out.push_str(concat!(
        "</head><body><header class=\"masthead\"><a href=\"/\">moji</a><span>文字台帳プレビュー</span></header><main>",
        "<section class=\"search-panel\"><h1>文字を探す</h1><form method=\"get\" action=\"/search\">",
        "<div><label for=\"search\">文字・符号・図形名</label><input id=\"search\" name=\"q\" maxlength=\"80\" required placeholder=\"例　壹、U+36A2 U+E0100、GJ000001\" value=\"",
    ));
    let _ = write!(
        out,
        "{}\"></div><div><label for=\"version\">検索版</label><select id=\"version\" name=\"version\"><option value=\"\">現在の版</option>",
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
    if let Some(detail) = detail.filter(|_| message.is_none()) {
        let id = &detail.identifier;
        let linked_version = view.pinned.then_some(detail.version.as_str());
        out.push_str("<section class=\"panel result\">");
        if id.namespace == "unicode" {
            let _ = write!(
                out,
                "<div class=\"specimen\">{}</div>",
                escape(&shown(id.namespace, &id.value))
            );
        }
        let _ = write!(
            out,
            "<div><h2>{}</h2><p>{}</p>",
            escape(&id.value),
            escape(&selected.label)
        );
        if id.namespace == "unicode" {
            out.push_str("<p class=\"secondary\">表示はブラウザーのフォントを使用します。</p>");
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
        out.push_str("</div></section><section class=\"panel\"><h2>関係と出典</h2>");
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
                );
            }
            out.push_str("</tbody></table></div>");
        }
        out.push_str("</section>");
        cluster(&mut out, detail, linked_version);
        if let Some((version, compared)) = other {
            difference(&mut out, detail, version, compared);
        }
    }
    out.push_str("</main></body></html>");
    out
}
