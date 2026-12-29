#[cfg(feature = "editorial-preview")]
mod editorial;
mod font_subset;
mod mcp;
mod page;
mod search_api;

use serde::{Deserialize, Serialize, de::DeserializeOwned};
#[cfg(all(target_arch = "wasm32", not(feature = "editorial-preview")))]
use std::cell::RefCell;
#[cfg(all(target_arch = "wasm32", not(feature = "editorial-preview")))]
use std::collections::BTreeMap;
use std::fmt::Write;
use worker::{Context, D1Database, Env, Method, Request, Response, Result, event};

const RELATIONS: &str = include_str!("../../db/queries/preview_relations.sql");
const CLUSTER: &str = include_str!("../../db/queries/preview_cluster.sql");
const SITEMAP_COUNT: &str = include_str!("../../db/queries/search_sitemap_count.sql");
const SITEMAP_PAGE: &str = include_str!("../../db/queries/search_sitemap_page.sql");
const SITEMAP_PAGE_SIZE: u64 = 10_000;
const PUBLIC_ORIGIN: &str = "https://moji.sorane.dev";
#[cfg(all(target_arch = "wasm32", not(feature = "editorial-preview")))]
const VERSIONS_CACHE_TTL_MS: u64 = 60_000;
#[cfg(all(target_arch = "wasm32", not(feature = "editorial-preview")))]
const SITEMAP_COUNT_CACHE_TTL_MS: u64 = 3_600_000;

#[derive(Clone, Serialize, Deserialize)]
struct Version {
    publication_key: String,
    label: String,
    active: u8,
}

#[cfg(all(target_arch = "wasm32", not(feature = "editorial-preview")))]
thread_local! {
    static VERSIONS_CACHE: RefCell<Option<(u64, Vec<Version>)>> = const { RefCell::new(None) };
    static SITEMAP_COUNT_CACHE: RefCell<BTreeMap<String, (u64, u64)>> = const { RefCell::new(BTreeMap::new()) };
}

const VERSIONS_SQL: &str = "SELECT version.publication_key, version.label, CASE WHEN active.slot IS NULL THEN 0 ELSE 1 END AS active FROM search_versions version LEFT JOIN search_active_version active USING (publication_key) ORDER BY version.publication_key";

async fn load_versions(db: &D1Database) -> Result<Vec<Version>> {
    #[cfg(all(target_arch = "wasm32", not(feature = "editorial-preview")))]
    {
        let now = worker::Date::now().as_millis();
        if let Some(cached) = VERSIONS_CACHE.with(|cache| {
            cache
                .borrow()
                .as_ref()
                .filter(|(ts, _)| now.saturating_sub(*ts) < VERSIONS_CACHE_TTL_MS)
                .map(|(_, data)| data.clone())
        }) {
            return Ok(cached);
        }
        let data = rows::<Version>(db, VERSIONS_SQL, &[]).await?;
        VERSIONS_CACHE.with(|cache| {
            *cache.borrow_mut() = Some((now, data.clone()));
        });
        return Ok(data);
    }

    #[cfg(not(all(target_arch = "wasm32", not(feature = "editorial-preview"))))]
    {
        rows::<Version>(db, VERSIONS_SQL, &[]).await
    }
}

fn public_cache_control(path: &str) -> Option<&'static str> {
    if cfg!(feature = "editorial-preview") {
        return None;
    }
    if path == "/sitemap.xml" || parse_sitemap_page(path).is_some() {
        return Some("public, max-age=3600, s-maxage=604800");
    }
    if matches!(path, "/style.css" | "/search/style.css") {
        return Some("public, max-age=3600, s-maxage=86400");
    }
    if path == "/api/v1/font/subset" {
        return Some("public, max-age=31536000, immutable");
    }
    if matches!(path, "/api/v1/query" | "/internals" | "/mcp/search") {
        return None;
    }
    if path.starts_with("/char/") {
        return Some("public, max-age=3600, s-maxage=86400");
    }
    if matches!(
        path,
        "/api/v1/stats"
            | "/api/v1/codemap/coverage"
            | "/api/v1/radicals"
            | "/api/v1/ivd/collections"
            | "/api/v1/versions"
            | "/api/v1/tables"
    ) {
        return Some("public, max-age=600, s-maxage=86400");
    }
    if matches!(
        path,
        "/" | "/search"
            | "/components"
            | "/handwriting"
            | "/hentaigana"
            | "/codemap"
            | "/check"
            | "/radicals"
            | "/api/search"
            | "/api/v1/search"
    ) || path.starts_with("/api/v1/")
    {
        return Some("public, max-age=300, s-maxage=3600");
    }
    None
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
struct SitemapCount {
    total: u64,
}

#[derive(Deserialize)]
struct SitemapEntry {
    namespace: String,
    value: String,
}

fn parse_sitemap_page(path: &str) -> Option<u64> {
    let rest = path.strip_prefix("/sitemap/")?.strip_suffix(".xml")?;
    if rest.is_empty() || rest.starts_with('0') || !rest.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    rest.parse::<u64>().ok().filter(|&n| (1..=10_000).contains(&n))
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

fn unicode_sequence_modifier(value: char) -> bool {
    matches!(
        value as u32,
        0x3099 | 0x309A | 0xFE00..=0xFE0F | 0xE0100..=0xE01EF
    )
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
            [value] if !value.is_control() && !unicode_sequence_modifier(*value) => "unicode",
            [base, selector]
                if !base.is_control()
                    && !unicode_sequence_modifier(*base)
                    && unicode_sequence_modifier(*selector) =>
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

async fn load_sitemap_count(db: &D1Database, version: &str) -> Result<u64> {
    #[cfg(all(target_arch = "wasm32", not(feature = "editorial-preview")))]
    {
        let now = worker::Date::now().as_millis();
        if let Some(cached) = SITEMAP_COUNT_CACHE.with(|cache| {
            cache
                .borrow()
                .get(version)
                .filter(|(ts, _)| now.saturating_sub(*ts) < SITEMAP_COUNT_CACHE_TTL_MS)
                .map(|(_, total)| *total)
        }) {
            return Ok(cached);
        }
        let total = rows::<SitemapCount>(db, SITEMAP_COUNT, &[version])
            .await?
            .first()
            .map_or(0, |row| row.total);
        SITEMAP_COUNT_CACHE.with(|cache| {
            cache.borrow_mut().insert(version.to_owned(), (now, total));
        });
        return Ok(total);
    }

    #[cfg(not(all(target_arch = "wasm32", not(feature = "editorial-preview"))))]
    {
        Ok(rows::<SitemapCount>(db, SITEMAP_COUNT, &[version])
            .await?
            .first()
            .map_or(0, |row| row.total))
    }
}

async fn sitemap_index(db: &D1Database, version: &str) -> Result<Response> {
    let total = load_sitemap_count(db, version).await?;
    let pages = total.div_ceil(SITEMAP_PAGE_SIZE);
    let mut xml = String::from(
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<sitemapindex xmlns=\"http://www.sitemaps.org/schemas/sitemap/0.9\">\n",
    );
    for page_num in 1..=pages {
        let _ = writeln!(
            xml,
            "<sitemap><loc>{PUBLIC_ORIGIN}/sitemap/{page_num}.xml</loc></sitemap>"
        );
    }
    xml.push_str("</sitemapindex>\n");
    let mut response = Response::ok(xml)?;
    response
        .headers_mut()
        .set("Content-Type", "application/xml; charset=utf-8")?;
    response
        .headers_mut()
        .set("Cache-Control", "public, max-age=3600, s-maxage=604800")?;
    Ok(response)
}

async fn sitemap_page(db: &D1Database, version: &str, page_num: u64) -> Result<Response> {
    let Some(offset) = (page_num - 1).checked_mul(SITEMAP_PAGE_SIZE) else {
        return Response::error("ページが見つかりません。", 404);
    };
    let limit = SITEMAP_PAGE_SIZE.to_string();
    let offset = offset.to_string();
    let entries = rows::<SitemapEntry>(db, SITEMAP_PAGE, &[version, &limit, &offset]).await?;
    if entries.is_empty() {
        return Response::error("ページが見つかりません。", 404);
    }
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
        .set("Cache-Control", "public, max-age=3600, s-maxage=604800")?;
    Ok(response)
}

#[event(fetch)]
pub async fn fetch(request: Request, env: Env, ctx: Context) -> Result<Response> {
    let cache_spec = if !cfg!(feature = "editorial-preview") && request.method() == Method::Get {
        request.url().ok().and_then(|url| {
            let cc = public_cache_control(url.path())?;
            Some((url.to_string(), cc))
        })
    } else {
        None
    };
    #[cfg(all(target_arch = "wasm32", not(feature = "editorial-preview")))]
    if let Some((ref key, _)) = cache_spec {
        if let Ok(Some(cached)) = worker::Cache::default().get(key.as_str(), false).await {
            return Ok(cached);
        }
    }
    match route(request, env, &ctx).await {
        Ok(mut response) => {
            if !response.headers().has("Cache-Control")? {
                let cc = if response.status_code() == 200 {
                    cache_spec.as_ref().map_or("no-store", |(_, value)| *value)
                } else {
                    "no-store"
                };
                response.headers_mut().set("Cache-Control", cc)?;
            }
            response
                .headers_mut()
                .set("X-Content-Type-Options", "nosniff")?;
            let is_html = response
                .headers()
                .get("Content-Type")?
                .is_some_and(|value| value.starts_with("text/html"));
            let policy = if is_html {
                "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; style-src 'self'; font-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
            } else {
                "default-src 'none'; style-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
            };
            response
                .headers_mut()
                .set("Content-Security-Policy", policy)?;
            #[cfg(all(target_arch = "wasm32", not(feature = "editorial-preview")))]
            if response.status_code() == 200
                && !response.headers().has("Set-Cookie")?
                && response
                    .headers()
                    .get("Cache-Control")?
                    .is_some_and(|v| v.starts_with("public,"))
                && let Some((key, _)) = cache_spec
                && let Ok(cloned) = response.cloned()
            {
                ctx.wait_until(async move {
                    let _ = worker::Cache::default().put(key.as_str(), cloned).await;
                });
            }
            Ok(response)
        }
        Err(error) => {
            worker::console_error!("Search preview: {error}");
            Response::error("検索プレビューを読み込めませんでした。", 500)
        }
    }
}

async fn route(mut request: Request, env: Env, _ctx: &Context) -> Result<Response> {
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
        if path == "/sitemap.xml" || path.starts_with("/sitemap/") {
            return prevent_indexing(Response::error("ページが見つかりません。", 404)?);
        }
    }
    if path == "/api/v1/font/subset" {
        if request.method() != Method::Get {
            let mut response = Response::error("GET only", 405)?;
            response.headers_mut().set("Allow", "GET")?;
            return Ok(response);
        }
        return prevent_indexing(font_subset::handle_subset(&env, &url).await?);
    }
    if path == "/mcp/search" {
        let db = env.d1("DB")?;
        let versions = load_versions(&db).await?;
        let requested = url
            .query_pairs()
            .find(|(k, _)| k == "version")
            .map(|(_, v)| v.into_owned())
            .filter(|v| !v.is_empty());
        let Some(selected) = versions.iter().find(|version| {
            requested
                .as_ref()
                .map_or(version.active != 0, |key| &version.publication_key == key)
        }) else {
            return Response::error("検索版がありません。", 404);
        };
        return mcp::handle_mcp(request, &db, &versions, selected).await;
    }
    if request.method() == Method::Post && matches!(path, "/check" | "/api/v1/check") {
        const MAX_CHECK_BODY: usize = 65_536;
        let content_type = request
            .headers()
            .get("Content-Type")?
            .unwrap_or_default()
            .to_ascii_lowercase();
        let bytes = request.bytes().await?;
        if bytes.len() > MAX_CHECK_BODY {
            return prevent_indexing(Response::error("Payload too large (max 64 KiB)", 413)?);
        }
        let mut text = String::new();
        let mut profile = String::new();
        let mut requested_ver: Option<String> = url
            .query_pairs()
            .find(|(k, _)| k == "version")
            .map(|(_, v)| v.into_owned())
            .filter(|v| !v.is_empty());
        let mut layer_raw: Option<String> = None;

        if path == "/api/v1/check" && content_type.starts_with("application/json") {
            let Ok(v) = serde_json::from_slice::<serde_json::Value>(&bytes) else {
                return prevent_indexing(Response::error("Invalid JSON body", 400)?);
            };
            text = v
                .get("text")
                .and_then(|x| x.as_str())
                .unwrap_or_default()
                .to_owned();
            profile = v
                .get("profile")
                .and_then(|x| x.as_str())
                .unwrap_or_default()
                .to_owned();
            if let Some(ver) = v.get("version").and_then(|x| x.as_str()).filter(|s| !s.is_empty()) {
                requested_ver = Some(ver.to_owned());
            }
            if let Some(l) = v.get("layer").and_then(|x| x.as_str()).filter(|s| !s.is_empty()) {
                layer_raw = Some(l.to_owned());
            }
        } else if content_type.starts_with("application/x-www-form-urlencoded") {
            let mut form = url::form_urlencoded::parse(&bytes);
            for (k, v) in form.by_ref() {
                match k.as_ref() {
                    "text" => text = v.into_owned(),
                    "profile" => profile = v.into_owned(),
                    "version" if !v.is_empty() => requested_ver = Some(v.into_owned()),
                    "layer" if !v.is_empty() => layer_raw = Some(v.into_owned()),
                    _ => {}
                }
            }
        } else {
            return prevent_indexing(Response::error(
                "Unsupported Content-Type (expected application/x-www-form-urlencoded or application/json)",
                415,
            )?);
        }

        let db = env.d1("DB")?;
        let versions = load_versions(&db).await?;
        let Some(selected) = versions.iter().find(|version| {
            requested_ver
                .as_ref()
                .map_or(version.active != 0, |key| &version.publication_key == key)
        }) else {
            return prevent_indexing(Response::error("指定した検索版が見つかりません。", 404)?);
        };
        let norm_profile = search_api::normalize_check_profile(&profile);
        let layer = match layer_raw.as_deref() {
            None | Some("all") => None,
            Some(raw) => match moji_search_core::license::LicenseLayer::parse(raw) {
                Some(l) => Some(l),
                None => {
                    return prevent_indexing(Response::error(
                        "Invalid layer. Valid values: base, mj-cc-by-sa, all",
                        400,
                    )?);
                }
            },
        };
        if path == "/api/v1/check" {
            if text.is_empty() {
                return prevent_indexing(Response::error(
                    "Field \"text\" is required",
                    400,
                )?);
            }
            let res = search_api::check_text(&db, &selected.publication_key, &text, layer, norm_profile).await?;
            return prevent_indexing(Response::from_json(&res)?);
        }
        let view = page::VersionView {
            choices: &versions,
            selected,
            pinned: requested_ver.is_some(),
            editorial,
        };
        let res = if !text.trim().is_empty() {
            Some(search_api::check_text(&db, &selected.publication_key, &text, None, norm_profile).await?)
        } else {
            None
        };
        return prevent_indexing(Response::from_html(page::render_check(
            &text,
            &view,
            norm_profile,
            res.as_ref(),
        ))?);
    }
    if request.method() != Method::Get {
        let mut response = Response::error("GET only", 405)?;
        response.headers_mut().set("Allow", "GET")?;
        return Ok(response);
    }
    let permalink = path.strip_prefix("/char/");
    let sitemap_page_num = parse_sitemap_page(path);
    let is_v1_subroute = path.starts_with("/api/v1/") && path != "/api/v1/search";
    let is_components = path == "/components";
    let is_page = matches!(path, "/handwriting" | "/hentaigana" | "/codemap" | "/internals" | "/check" | "/radicals");
    let api = match path {
        "/" | "/search" | "/sitemap.xml" | "/components" | "/handwriting" | "/hentaigana" | "/codemap" | "/internals" | "/check" | "/radicals" => false,
        "/api/search" | "/api/v1/search" => true,
        "/style.css" | "/search/style.css" => {
            let mut response = Response::ok(include_str!("style.css"))?;
            response
                .headers_mut()
                .set("Content-Type", "text/css; charset=utf-8")?;
            return Ok(response);
        }
        _ if is_v1_subroute => true,
        _ if permalink.is_some() => false,
        _ if sitemap_page_num.is_some() => false,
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
    let versions = load_versions(&db).await?;
    if path == "/sitemap.xml" {
        return match versions.iter().find(|version| version.active != 0) {
            Some(version) => sitemap_index(&db, &version.publication_key).await,
            None => Response::error("検索版がありません。", 404),
        };
    }
    if let Some(page_num) = sitemap_page_num {
        return match versions.iter().find(|version| version.active != 0) {
            Some(version) => sitemap_page(&db, &version.publication_key, page_num).await,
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
    if is_v1_subroute {
        return match search_api::route_api_v1(&db, &url, &versions, selected).await? {
            Some(response) => Ok(response),
            None => prevent_indexing(Response::error("Not found", 404)?),
        };
    }
    let view = page::VersionView {
        choices: &versions,
        selected,
        pinned: requested.is_some(),
        editorial,
    };
    if is_page {
        return match path {
            "/handwriting" => Ok(Response::from_html(page::render_handwriting(&view))?),
            "/hentaigana" => {
                let sound = parameter("sound").filter(|v| !v.trim().is_empty());
                let source_kanji = parameter("source_kanji").filter(|v| !v.trim().is_empty());
                let list = search_api::query_hentaigana_list(
                    &db,
                    &selected.publication_key,
                    sound.as_deref(),
                    source_kanji.as_deref(),
                    None,
                )
                .await?;
                Ok(Response::from_html(page::render_hentaigana(
                    sound.as_deref().unwrap_or(""),
                    source_kanji.as_deref().unwrap_or(""),
                    &view,
                    &list,
                ))?)
            }
            "/codemap" => {
                let blocks = search_api::query_codemap_coverage(&db, &selected.publication_key).await?;
                let selected_charsets = match search_api::parse_charset_ids(&url) {
                    Ok(ids) => ids,
                    Err(msg) => return prevent_indexing(Response::error(msg, 400)?),
                };
                let mask = moji_search_core::charset::charset_mask(&selected_charsets);
                let block_limit = parameter("limit")
                    .and_then(|v| v.parse::<u32>().ok())
                    .unwrap_or(100)
                    .clamp(1, 200);
                let block_offset = parameter("offset")
                    .and_then(|v| v.parse::<u32>().ok())
                    .unwrap_or(0)
                    .min(100_000);
                let block_view = match parameter("block").and_then(|v| v.parse::<i64>().ok()) {
                    Some(block_id) => {
                        search_api::query_codemap_block_chars(
                            &db,
                            &selected.publication_key,
                            block_id,
                            mask,
                            block_limit,
                            block_offset,
                        )
                        .await?
                    }
                    None => None,
                };
                let html = page::render_codemap(
                    &view,
                    &blocks,
                    block_view.as_ref(),
                    &selected_charsets,
                );
                if block_view.is_some() || !selected_charsets.is_empty() {
                    prevent_indexing(Response::from_html(html)?)
                } else {
                    Ok(Response::from_html(html)?)
                }
            }
            "/radicals" => {
                let q = parameter("q").unwrap_or_default();
                let stroke = parameter("stroke")
                    .and_then(|v| v.parse::<u8>().ok())
                    .filter(|&n| (1..=17).contains(&n));
                let selected_charsets = match search_api::parse_charset_ids(&url) {
                    Ok(ids) => ids,
                    Err(msg) => return prevent_indexing(Response::error(msg, 400)?),
                };
                let mask = moji_search_core::charset::charset_mask(&selected_charsets);
                let mut radicals = search_api::query_radicals_summary(
                    &db,
                    &selected.publication_key,
                    stroke,
                    mask,
                )
                .await?;
                if !q.trim().is_empty() {
                    let allowed: std::collections::BTreeSet<u8> =
                        moji_search_core::radicals::search_radicals(&q)
                            .into_iter()
                            .map(|r| r.number)
                            .collect();
                    radicals.retain(|r| allowed.contains(&r.radical_id));
                }
                let html = page::render_radicals(
                    &q,
                    stroke,
                    &view,
                    &radicals,
                    &selected_charsets,
                );
                if !q.trim().is_empty() || stroke.is_some() || !selected_charsets.is_empty() {
                    prevent_indexing(Response::from_html(html)?)
                } else {
                    Ok(Response::from_html(html)?)
                }
            }
            "/internals" => {
                let tables = search_api::query_public_tables(&db).await?;
                let sql = parameter("sql").filter(|v| !v.trim().is_empty());
                let sql_result = match sql.as_deref() {
                    Some(q) => Some(
                        search_api::execute_public_sql(&db, &selected.publication_key, q, 100)
                            .await?,
                    ),
                    None => None,
                };
                prevent_indexing(Response::from_html(page::render_internals(
                    &view,
                    &tables,
                    sql.as_deref().unwrap_or(""),
                    sql_result.as_ref(),
                ))?)
            }
            "/check" => {
                let text = parameter("text").unwrap_or_default();
                let profile = search_api::normalize_check_profile(
                    parameter("profile").as_deref().unwrap_or("all"),
                );
                let res = if !text.trim().is_empty() {
                    Some(
                        search_api::check_text(
                            &db,
                            &selected.publication_key,
                            &text,
                            None,
                            profile,
                        )
                        .await?,
                    )
                } else {
                    None
                };
                prevent_indexing(Response::from_html(page::render_check(
                    &text,
                    &view,
                    profile,
                    res.as_ref(),
                ))?)
            }
            _ => unreachable!(),
        };
    }
    if is_components {
        let q = parameter("q").unwrap_or_default();
        let elements_raw = parameter("elements").unwrap_or_default();
        let scheme = parameter("scheme").unwrap_or_else(|| "mjdc".to_owned());
        let ids_res = if !q.trim().is_empty() {
            Some(search_api::query_ids_list(&db, &selected.publication_key, &q, false, 100).await?)
        } else {
            None
        };
        let comp_res = if !elements_raw.trim().is_empty() {
            let elems: Vec<String> = elements_raw
                .split(',')
                .map(|s| s.trim().to_ascii_uppercase())
                .filter(|s| !s.is_empty())
                .collect();
            if !elems.is_empty() && matches!(scheme.as_str(), "mjdc" | "cns") {
                Some(
                    search_api::query_components_characters(
                        &db,
                        &selected.publication_key,
                        &elems,
                        &scheme,
                        100,
                        0,
                    )
                    .await?,
                )
            } else {
                None
            }
        } else {
            None
        };
        return prevent_indexing(Response::from_html(page::render_components(
            &q,
            &elements_raw,
            &scheme,
            &view,
            ids_res.as_ref(),
            comp_res.as_ref(),
        ))?);
    }
    let selected_charsets = match search_api::parse_charset_ids(&url) {
        Ok(ids) => ids,
        Err(msg) => {
            return prevent_indexing(Response::error(msg, 400)?);
        }
    };
    let charset_mask_val = moji_search_core::charset::charset_mask(&selected_charsets);
    let page_limit = parameter("limit")
        .and_then(|v| v.parse::<u32>().ok())
        .unwrap_or(50)
        .clamp(1, 200);
    let page_offset = parameter("offset")
        .and_then(|v| v.parse::<u32>().ok())
        .unwrap_or(0)
        .min(100_000);
    let radical_param = parameter("radical")
        .and_then(|v| v.parse::<u8>().ok())
        .filter(|&n| (1..=214).contains(&n));

    let auto_mode = matches!(
        parameter("auto").as_deref(),
        Some("1" | "true" | "yes")
    ) || parameter("mode").as_deref() == Some("auto");
    if api && auto_mode {
        if input.trim().is_empty() {
            return prevent_indexing(Response::error("Query parameter \"q\" is required", 400)?);
        }
        let layer = match parameter("layer").as_deref().map(str::trim) {
            None | Some("") | Some("all") => None,
            Some(raw) => match moji_search_core::license::LicenseLayer::parse(raw) {
                Some(l) => Some(l),
                None => {
                    return prevent_indexing(Response::error(
                        "Invalid layer. Valid values: base, mj-cc-by-sa, all",
                        400,
                    )?);
                }
            },
        };
        let payload = search_api::auto_search_json(
            &db,
            &selected.publication_key,
            &input,
            charset_mask_val,
            layer,
            page_limit,
            page_offset,
        )
        .await?;
        return prevent_indexing(Response::from_json(&payload)?);
    }

    if !api && permalink.is_none() && input.is_empty() {
        if let Some(rad_num) = radical_param {
            let list = search_api::query_radical_list(
                &db,
                &selected.publication_key,
                rad_num,
                charset_mask_val,
                page_limit,
                page_offset,
            )
            .await?;
            let heading = moji_search_core::radicals::find_radical(rad_num)
                .map(|r| format!("部首「{}」（第{}部・{}）の漢字", r.radical_char, r.number, r.name_ja))
                .unwrap_or_else(|| format!("第{rad_num}部の漢字"));
            return prevent_indexing(Response::from_html(page::render_list(
                "",
                &view,
                &heading,
                &list,
                &selected_charsets,
                &[],
                Some(rad_num),
            ))?);
        }
        let empty_pua = std::collections::BTreeMap::new();
        return prevent_indexing(Response::from_html(page::render(
            &input, &view, None, None, None, None, None, None, &empty_pua,
        ))?);
    }

    let mut effective_input = input.clone();
    if !api && permalink.is_none() {
        use moji_search_core::detect::{DetectedQuery, detect_query, format_codepoint, format_ivs};
        let detected = detect_query(&input);
        match detected {
            DetectedQuery::ReadingOrRadical(ref q) => {
                let matched_radicals: Vec<_> = moji_search_core::radicals::search_radicals(q)
                    .into_iter()
                    .map(|r| r.to_row())
                    .collect();
                let list = search_api::query_reading_list(
                    &db,
                    &selected.publication_key,
                    q,
                    None,
                    charset_mask_val,
                    None,
                    page_limit,
                    page_offset,
                )
                .await?;
                return prevent_indexing(Response::from_html(page::render_list(
                    &input,
                    &view,
                    "読み検索の結果",
                    &list,
                    &selected_charsets,
                    &matched_radicals,
                    None,
                ))?);
            }
            DetectedQuery::ReadingStroke { ref reading, stroke } => {
                let list = search_api::query_reading_stroke_list(
                    &db,
                    &selected.publication_key,
                    reading,
                    stroke,
                    None,
                    charset_mask_val,
                    None,
                    page_limit,
                    page_offset,
                )
                .await?;
                let heading = format!("読み「{reading}」・{stroke}画の検索結果");
                return prevent_indexing(Response::from_html(page::render_list(
                    &input,
                    &view,
                    &heading,
                    &list,
                    &selected_charsets,
                    &[],
                    None,
                ))?);
            }
            DetectedQuery::Bopomofo(ref q) => {
                let list = search_api::query_reading_list(
                    &db,
                    &selected.publication_key,
                    q,
                    Some("bopomofo"),
                    charset_mask_val,
                    None,
                    page_limit,
                    page_offset,
                )
                .await?;
                return prevent_indexing(Response::from_html(page::render_list(
                    &input,
                    &view,
                    "注音検索の結果",
                    &list,
                    &selected_charsets,
                    &[],
                    None,
                ))?);
            }
            DetectedQuery::Stroke(n) => {
                let list = search_api::query_stroke_list(
                    &db,
                    &selected.publication_key,
                    n,
                    charset_mask_val,
                    page_limit,
                    page_offset,
                )
                .await?;
                let heading = format!("{n}画の漢字");
                return prevent_indexing(Response::from_html(page::render_list(
                    &input,
                    &view,
                    &heading,
                    &list,
                    &selected_charsets,
                    &[],
                    None,
                ))?);
            }
            DetectedQuery::StrokeRange { min, max } => {
                let list = search_api::query_stroke_range_list(
                    &db,
                    &selected.publication_key,
                    min,
                    max,
                    charset_mask_val,
                    page_limit,
                    page_offset,
                )
                .await?;
                let heading = format!("{min}〜{max}画の漢字");
                return prevent_indexing(Response::from_html(page::render_list(
                    &input,
                    &view,
                    &heading,
                    &list,
                    &selected_charsets,
                    &[],
                    None,
                ))?);
            }
            DetectedQuery::RadicalStroke {
                radical,
                stroke,
                is_residual,
            } => {
                let list = search_api::query_radical_stroke_list(
                    &db,
                    &selected.publication_key,
                    radical,
                    stroke,
                    is_residual,
                    charset_mask_val,
                    page_limit,
                    page_offset,
                )
                .await?;
                let rad_label = moji_search_core::radicals::find_radical(radical)
                    .map(|r| format!("{}（第{}部・{}）", r.radical_char, r.number, r.name_ja))
                    .unwrap_or_else(|| format!("第{radical}部"));
                let heading = if is_residual {
                    format!("部首「{rad_label}」＋残画{stroke}画の漢字")
                } else {
                    format!("部首「{rad_label}」・総画{stroke}画の漢字")
                };
                return prevent_indexing(Response::from_html(page::render_list(
                    &input,
                    &view,
                    &heading,
                    &list,
                    &selected_charsets,
                    &[],
                    None,
                ))?);
            }
            DetectedQuery::Meaning(ref q) => {
                let matched_radicals: Vec<_> = moji_search_core::radicals::search_radicals(q)
                    .into_iter()
                    .map(|r| r.to_row())
                    .collect();
                let list = search_api::query_meaning_list(
                    &db,
                    &selected.publication_key,
                    q,
                    charset_mask_val,
                    page_limit,
                    page_offset,
                )
                .await?;
                return prevent_indexing(Response::from_html(page::render_list(
                    &input,
                    &view,
                    "意味検索の結果",
                    &list,
                    &selected_charsets,
                    &matched_radicals,
                    None,
                ))?);
            }
            DetectedQuery::DictRef {
                ref dict,
                ref reference,
            } => {
                let list = search_api::query_dict_list(
                    &db,
                    &selected.publication_key,
                    dict,
                    reference,
                    charset_mask_val,
                    page_limit,
                    page_offset,
                )
                .await?;
                return prevent_indexing(Response::from_html(page::render_list(
                    &input,
                    &view,
                    "辞典索引の検索結果",
                    &list,
                    &selected_charsets,
                    &[],
                    None,
                ))?);
            }
            DetectedQuery::AdminCode {
                ref system,
                ref value,
            } => {
                let list = search_api::query_code_list(
                    &db,
                    &selected.publication_key,
                    Some(system),
                    Some(value),
                    charset_mask_val,
                    page_limit,
                    page_offset,
                )
                .await?;
                return prevent_indexing(Response::from_html(page::render_list(
                    &input,
                    &view,
                    "コード検索の結果",
                    &list,
                    &selected_charsets,
                    &[],
                    None,
                ))?);
            }
            DetectedQuery::Koseki(ref code) => {
                let list = search_api::query_code_list(
                    &db,
                    &selected.publication_key,
                    Some("koseki"),
                    Some(code),
                    charset_mask_val,
                    page_limit,
                    page_offset,
                )
                .await?;
                return prevent_indexing(Response::from_html(page::render_list(
                    &input,
                    &view,
                    "戸籍統一文字番号の検索結果",
                    &list,
                    &selected_charsets,
                    &[],
                    None,
                ))?);
            }
            DetectedQuery::Toki(ref code) => {
                let list = search_api::query_code_list(
                    &db,
                    &selected.publication_key,
                    Some("toki"),
                    Some(code),
                    charset_mask_val,
                    page_limit,
                    page_offset,
                )
                .await?;
                return prevent_indexing(Response::from_html(page::render_list(
                    &input,
                    &view,
                    "登記統一文字番号の検索結果",
                    &list,
                    &selected_charsets,
                    &[],
                    None,
                ))?);
            }
            DetectedQuery::Ids(ref q) => {
                let ids = search_api::query_ids_list(
                    &db,
                    &selected.publication_key,
                    q,
                    false,
                    page_limit,
                )
                .await?;
                return prevent_indexing(Response::from_html(page::render_components(
                    q,
                    "",
                    "mjdc",
                    &view,
                    Some(&ids),
                    None,
                ))?);
            }
            DetectedQuery::MultiKanji(ref pairs) => {
                let items = search_api::build_compare_details(
                    &db,
                    &selected.publication_key,
                    pairs,
                    None,
                )
                .await?;
                let empty_pua = std::collections::BTreeMap::new();
                return prevent_indexing(Response::from_html(page::render_compare(
                    &input,
                    &view,
                    &items,
                    &empty_pua,
                ))?);
            }
            DetectedQuery::CodepointRange { start, end } => {
                let list = search_api::query_codepoint_range_list(
                    &db,
                    &selected.publication_key,
                    start,
                    end,
                    charset_mask_val,
                    page_limit,
                    page_offset,
                )
                .await?;
                let heading = format!("符号範囲 U+{start:04X}–U+{end:04X} の文字");
                return prevent_indexing(Response::from_html(page::render_list(
                    &input,
                    &view,
                    &heading,
                    &list,
                    &selected_charsets,
                    &[],
                    None,
                ))?);
            }
            DetectedQuery::Codepoint { cp, .. } => {
                // Handles UTF-8 byte sequence / escape / CP932 queries resolved by detect_query.
                effective_input = format_codepoint(cp);
            }
            DetectedQuery::IvsCodepoint { base, vs } => {
                // Handles escape / entity / percent-encoded IVS pairs resolved by detect_query.
                effective_input = format_ivs(base, vs);
            }
            _ => {}
        }
    }
    let Some(id) = (effective_input.len() <= 80)
        .then(|| identifier(&effective_input, namespace.as_deref()))
        .flatten()
    else {
        let message = "文字、Unicode の符号列、MJ または GJ の図形名を入力してください。";
        return if api {
            prevent_indexing(Response::error(message, 400)?)
        } else {
            let empty_pua = std::collections::BTreeMap::new();
            prevent_indexing(
                Response::from_html(page::render(
                    &input,
                    &view,
                    None,
                    None,
                    None,
                    None,
                    Some(message),
                    None,
                    &empty_pua,
                ))?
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
    let rich_detail = search_api::build_rich_detail(
        &db,
        &selected.publication_key,
        &result.identifier,
        None,
        Vec::new(),
        Vec::new(),
    )
    .await?;
    let found = found
        || rich_detail.summary.is_some()
        || !rich_detail.readings.is_empty()
        || !rich_detail.shrinkmaps.is_empty()
        || !rich_detail.ivs_sequences.is_empty();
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
    let diagram = if found {
        Some(search_api::load_charset_diagram(&db, &selected.publication_key, &result).await)
    } else {
        None
    };
    let mut gj_codes = Vec::new();
    if result.identifier.namespace == "gj" {
        gj_codes.push(result.identifier.value.clone());
    }
    for member in &result.cluster {
        if member.starts_with("GJ") {
            gj_codes.push(member.clone());
        }
    }
    for rel in &result.relations {
        if rel.subject_namespace == "gj" {
            gj_codes.push(rel.subject_value.clone());
        }
        if rel.object_namespace.as_deref() == Some("gj")
            && let Some(val) = &rel.object_value
        {
            gj_codes.push(val.clone());
        }
    }
    for sh in &rich_detail.shrinkmaps {
        if sh.figure_code.starts_with("GJ") {
            gj_codes.push(sh.figure_code.clone());
        }
    }
    let mut gj_pua_map =
        search_api::load_gj_pua_map(&db, &selected.publication_key, &gj_codes).await;
    for rel in &result.relations {
        if rel.kind == "provisional_encoding"
            && rel.subject_namespace == "gj"
            && let Some(pua) = &rel.object_value
        {
            gj_pua_map
                .entry(rel.subject_value.clone())
                .or_insert_with(|| pua.clone());
        }
    }
    let show_unicode_glyph = permalink.is_some() && result.identifier.namespace == "unicode";
    let message =
        (!found && !show_unicode_glyph).then_some("この版に該当する文字・図形の記録はありません。");
    let response = Response::from_html(page::render(
        &input,
        &view,
        Some(&result),
        Some(&rich_detail),
        diagram.as_ref(),
        other.as_ref(),
        message,
        canonical.as_deref(),
        &gj_pua_map,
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
