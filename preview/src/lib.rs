#[cfg(feature = "editorial-preview")]
mod editorial;
mod page;

use serde::{Deserialize, Serialize, de::DeserializeOwned};
use std::fmt::Write;
use worker::{Context, D1Database, Env, Method, Request, Response, Result, event};

const RELATIONS: &str = include_str!("../../db/queries/preview_relations.sql");
const CLUSTER: &str = include_str!("../../db/queries/preview_cluster.sql");
const SITEMAP: &str = include_str!("../../db/queries/search_sitemap.sql");
const PUBLIC_ORIGIN: &str = "https://moji.sorane.dev";

#[derive(Serialize, Deserialize)]
struct Version {
    publication_key: String,
    label: String,
    active: u8,
}

#[derive(Serialize, Deserialize)]
struct Relation {
    claim_id: u32,
    kind: String,
    subject_namespace: String,
    subject_value: String,
    object_namespace: Option<String>,
    object_value: Option<String>,
    source_key: String,
    source_version: String,
    artifact: String,
    uri: Option<String>,
    sha256: String,
    locator: String,
    terms: String,
}

#[derive(Deserialize)]
struct Member {
    member_value: String,
}

#[derive(Deserialize)]
struct SitemapEntry {
    namespace: String,
    value: String,
}

#[derive(Serialize)]
struct Identifier {
    namespace: &'static str,
    value: String,
}

#[derive(Serialize)]
struct Detail {
    identifier: Identifier,
    version: String,
    relations: Vec<Relation>,
    cluster: Vec<String>,
}

fn detail_path(value: &str) -> String {
    format!("/char/{}", value.replace('+', "%2B").replace(' ', "%20"))
}

fn prevent_indexing(mut response: Response) -> Result<Response> {
    response.headers_mut().set("X-Robots-Tag", "noindex")?;
    Ok(response)
}

fn variation_selector(value: char) -> bool {
    matches!(value as u32, 0xFE00..=0xFE0F | 0xE0100..=0xE01EF)
}

fn identifier(input: &str, namespace: Option<&str>) -> Option<Identifier> {
    let input = input.trim();
    let upper = input.to_ascii_uppercase();
    let prefix = upper.get(..2).unwrap_or_default();
    let id = if matches!(prefix, "GJ" | "MJ")
        && upper.len() == 8
        && upper.as_bytes()[2..].iter().all(u8::is_ascii_digit)
    {
        Identifier {
            namespace: if prefix == "GJ" { "gj" } else { "mj" },
            value: upper,
        }
    } else {
        let scalars: Vec<char> = if upper.starts_with("U+") {
            upper
                .split_ascii_whitespace()
                .map(|part| {
                    let hex = part.strip_prefix("U+")?;
                    if !(4..=6).contains(&hex.len())
                        || !hex.bytes().all(|digit| digit.is_ascii_hexdigit())
                    {
                        return None;
                    }
                    char::from_u32(u32::from_str_radix(hex, 16).ok()?)
                })
                .collect::<Option<_>>()?
        } else {
            input.chars().collect()
        };
        let scope = match scalars.as_slice() {
            [value] if (0x100000..=0x10FFFD).contains(&(*value as u32)) => "gj-pua-20260818",
            [value] if !value.is_control() && !variation_selector(*value) => "unicode",
            [base, selector]
                if !base.is_control()
                    && !variation_selector(*base)
                    && variation_selector(*selector) =>
            {
                "unicode"
            }
            _ => return None,
        };
        Identifier {
            namespace: scope,
            value: scalars
                .iter()
                .map(|value| format!("U+{:04X}", *value as u32))
                .collect::<Vec<_>>()
                .join(" "),
        }
    };
    namespace
        .is_none_or(|scope| scope == id.namespace)
        .then_some(id)
}

async fn rows<T: DeserializeOwned>(db: &D1Database, sql: &str, args: &[&str]) -> Result<Vec<T>> {
    let values = args.iter().map(|value| (*value).into()).collect::<Vec<_>>();
    db.prepare(sql).bind(&values)?.all().await?.results()
}

async fn detail(db: &D1Database, version: &str, id: Identifier) -> Result<Detail> {
    let args = [version, id.namespace, id.value.as_str()];
    let relations = rows(db, RELATIONS, &args).await?;
    let cluster = rows::<Member>(db, CLUSTER, &args)
        .await?
        .into_iter()
        .map(|member| member.member_value)
        .collect();
    Ok(Detail {
        identifier: id,
        version: version.to_owned(),
        relations,
        cluster,
    })
}

async fn sitemap(db: &D1Database, version: &str) -> Result<Response> {
    let entries = rows::<SitemapEntry>(db, SITEMAP, &[version]).await?;
    let mut xml = String::from(
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<urlset xmlns=\"http://www.sitemaps.org/schemas/sitemap/0.9\">\n",
    );
    for entry in entries {
        if let Some(id) = identifier(&entry.value, Some(&entry.namespace))
            && id.value == entry.value
        {
            let _ = writeln!(
                xml,
                "<url><loc>{PUBLIC_ORIGIN}{}</loc></url>",
                detail_path(&id.value)
            );
        }
    }
    xml.push_str("</urlset>\n");
    let mut response = Response::ok(xml)?;
    response
        .headers_mut()
        .set("Content-Type", "application/xml; charset=utf-8")?;
    response
        .headers_mut()
        .set("Cache-Control", "public, max-age=300")?;
    Ok(response)
}

#[event(fetch)]
pub async fn fetch(request: Request, env: Env, ctx: Context) -> Result<Response> {
    match route(request, env, &ctx).await {
        Ok(mut response) => {
            if !response.headers().has("Cache-Control")? {
                response.headers_mut().set("Cache-Control", "no-store")?;
            }
            response
                .headers_mut()
                .set("X-Content-Type-Options", "nosniff")?;
            let is_html = response
                .headers()
                .get("Content-Type")?
                .is_some_and(|value| value.starts_with("text/html"));
            let policy = if is_html {
                "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; style-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
            } else {
                "default-src 'none'; style-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
            };
            response
                .headers_mut()
                .set("Content-Security-Policy", policy)?;
            Ok(response)
        }
        Err(error) => {
            worker::console_error!("Search preview: {error}");
            Response::error("検索プレビューを読み込めませんでした。", 500)
        }
    }
}

async fn route(request: Request, env: Env, _ctx: &Context) -> Result<Response> {
    let url = request.url()?;
    let path = url.path();
    let editorial = cfg!(feature = "editorial-preview");
    #[cfg(feature = "editorial-preview")]
    {
        let audience = env
            .var("EDITORIAL_ACCESS_AUDIENCE")
            .ok()
            .map(|binding| binding.to_string());
        let Some(audience) = audience.as_deref().filter(|value| !value.is_empty()) else {
            return prevent_indexing(Response::error("編集環境の Access 設定が必要です。", 503)?);
        };
        let db = env.d1("DB")?;
        let Some(actor) = editorial::Actor::from_access(_ctx, &db, audience).await? else {
            return prevent_indexing(Response::error("編集環境にログインしてください。", 401)?);
        };
        if path.starts_with("/editorial/") {
            let solo_enabled = env
                .var("EDITORIAL_SOLO_PUBLICATION")
                .is_ok_and(|binding| binding.to_string() == "1");
            return prevent_indexing(
                editorial::route(request, db, &url, &actor, solo_enabled).await?,
            );
        }
        if path == "/sitemap.xml" {
            return prevent_indexing(Response::error("ページが見つかりません。", 404)?);
        }
    }
    if request.method() != Method::Get {
        let mut response = Response::error("GET only", 405)?;
        response.headers_mut().set("Allow", "GET")?;
        return Ok(response);
    }
    let permalink = path.strip_prefix("/char/");
    let api = match path {
        "/" | "/search" | "/sitemap.xml" => false,
        "/api/search" | "/api/v1/search" => true,
        "/style.css" | "/search/style.css" => {
            let mut response = Response::ok(include_str!("style.css"))?;
            response
                .headers_mut()
                .set("Content-Type", "text/css; charset=utf-8")?;
            return Ok(response);
        }
        _ if permalink.is_some() => false,
        _ => return Response::error("ページが見つかりません。", 404),
    };
    let parameter = |name: &str| {
        url.query_pairs()
            .find(|(key, _)| key == name)
            .map(|(_, value)| value.into_owned())
    };
    let input = if let Some(slug) = permalink {
        let decoded = percent_encoding::percent_decode_str(slug).decode_utf8();
        match decoded {
            Ok(value) if !value.is_empty() => value.into_owned(),
            _ => return Response::error("文字・図形が見つかりません。", 404),
        }
    } else {
        parameter("q").unwrap_or_default()
    };
    let requested = parameter("version").filter(|value| !value.is_empty());
    let namespace = parameter("namespace");
    let compare = parameter("compare");
    let db = env.d1("DB")?;
    let versions = rows::<Version>(&db, "SELECT version.publication_key, version.label, CASE WHEN active.slot IS NULL THEN 0 ELSE 1 END AS active FROM search_versions version LEFT JOIN search_active_version active USING (publication_key) ORDER BY version.publication_key", &[]).await?;
    if path == "/sitemap.xml" {
        return match versions.iter().find(|version| version.active != 0) {
            Some(version) => sitemap(&db, &version.publication_key).await,
            None => Response::error("検索版がありません。", 404),
        };
    }
    let selected = versions.iter().find(|version| {
        requested
            .as_ref()
            .map_or(version.active != 0, |key| &version.publication_key == key)
    });
    let Some(selected) = selected else {
        return Response::error("検索版がありません。", 404);
    };
    let view = page::VersionView {
        choices: &versions,
        selected,
        pinned: requested.is_some(),
        editorial,
    };
    if input.is_empty() && !api {
        return prevent_indexing(Response::from_html(page::render(
            &input, &view, None, None, None, None,
        ))?);
    }
    let Some(id) = (input.len() <= 80)
        .then(|| identifier(&input, namespace.as_deref()))
        .flatten()
    else {
        let message = "文字、Unicode の符号列、MJ または GJ の図形名を入力してください。";
        return if api {
            prevent_indexing(Response::error(message, 400)?)
        } else {
            prevent_indexing(
                Response::from_html(page::render(&input, &view, None, None, Some(message), None))?
                    .with_status(if permalink.is_some() { 404 } else { 400 }),
            )
        };
    };
    let result = detail(&db, &selected.publication_key, id).await?;
    let found = !result.relations.is_empty() || !result.cluster.is_empty();
    if api {
        return prevent_indexing(Response::from_json(&result)?.with_status(if found {
            200
        } else {
            404
        }));
    }
    let canonical = (!editorial
        && found
        && permalink.is_some()
        && requested.is_none()
        && compare.is_none()
        && result.identifier.namespace != "gj-pua-20260818")
        .then(|| format!("{PUBLIC_ORIGIN}{}", detail_path(&result.identifier.value)));
    let other = match compare.and_then(|key| {
        versions
            .iter()
            .find(|version| version.publication_key == key && key != selected.publication_key)
    }) {
        Some(version) => {
            let id = Identifier {
                namespace: result.identifier.namespace,
                value: result.identifier.value.clone(),
            };
            Some((version, detail(&db, &version.publication_key, id).await?))
        }
        None => None,
    };
    let show_unicode_glyph = permalink.is_some() && result.identifier.namespace == "unicode";
    let message =
        (!found && !show_unicode_glyph).then_some("この版に該当する文字・図形の記録はありません。");
    let response = Response::from_html(page::render(
        &input,
        &view,
        Some(&result),
        other.as_ref(),
        message,
        canonical.as_deref(),
    ))?
    .with_status(if found || show_unicode_glyph {
        200
    } else {
        404
    });
    if canonical.as_deref() == Some(url.as_str()) {
        Ok(response)
    } else {
        prevent_indexing(response)
    }
}
