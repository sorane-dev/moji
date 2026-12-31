//! Public read-only Streamable HTTP MCP server at `POST /mcp/search`.

use moji_search_core::charset::{charset_mask, parse_charset_values};
use moji_search_core::radicals::search_radicals;
use serde_json::{Value, json};
use worker::{D1Database, Method, Request, Response, Result};

use super::{Identifier, Version, detail, identifier, rows, search_api};

const PROTOCOL_VERSION: &str = "2025-03-26";
const MAX_BODY_BYTES: usize = 65_536;

fn tool_defs() -> Value {
    let mut defs = json!([
        {
            "name": "lookup_kanji",
            "description": "Look up a character, codepoint (U+XXXX), IVS, MJ, or GJ figure code with relations, readings, meanings, IDS/components, and provenance.",
            "inputSchema": { "type": "object", "required": ["query"], "properties": { "query": { "type": "string" } } }
        },
        {
            "name": "search_kanji",
            "description": "Auto-detecting search across readings, meanings, stroke counts/ranges (e.g. 10-12), radical+strokes (e.g. 85.11, さんずい 13), codepoint ranges (U+4E00..U+4E50), IDS, dict/admin codes, and multi-kanji comparison.",
            "inputSchema": { "type": "object", "required": ["query"], "properties": { "query": { "type": "string" }, "charset": { "type": "string" }, "limit": { "type": "integer", "minimum": 1, "maximum": 100 } } }
        },
        {
            "name": "get_variants",
            "description": "Get variant cluster members for a character.",
            "inputSchema": { "type": "object", "required": ["query"], "properties": { "query": { "type": "string" } } }
        },
        {
            "name": "get_cluster_edges",
            "description": "Get variant graph nodes and edges around a character (1-3 hops).",
            "inputSchema": { "type": "object", "required": ["query"], "properties": { "query": { "type": "string" }, "hops": { "type": "integer", "minimum": 1, "maximum": 3 } } }
        },
        {
            "name": "list_by_radical",
            "description": "List characters by Kangxi radical number (1-214), optionally filtered by total or residual stroke count.",
            "inputSchema": { "type": "object", "required": ["radical"], "properties": { "radical": { "type": "integer", "minimum": 1, "maximum": 214 }, "stroke": { "type": "integer", "minimum": 0, "maximum": 64 }, "residual": { "type": "boolean" }, "charset": { "type": "string" }, "limit": { "type": "integer", "minimum": 1, "maximum": 200 } } }
        },
        {
            "name": "search_by_stroke",
            "description": "Search characters by exact total stroke count (1-64) or stroke range (min..=max).",
            "inputSchema": { "type": "object", "properties": { "count": { "type": "integer", "minimum": 1, "maximum": 64 }, "min": { "type": "integer", "minimum": 1, "maximum": 64 }, "max": { "type": "integer", "minimum": 1, "maximum": 64 }, "charset": { "type": "string" }, "limit": { "type": "integer", "minimum": 1, "maximum": 200 } } }
        },
        {
            "name": "search_reading_stroke",
            "description": "Combined kana reading and total stroke count search.",
            "inputSchema": { "type": "object", "required": ["reading", "stroke"], "properties": { "reading": { "type": "string" }, "stroke": { "type": "integer", "minimum": 1, "maximum": 64 }, "limit": { "type": "integer", "minimum": 1, "maximum": 100 } } }
        },
        {
            "name": "search_by_dict",
            "description": "Search characters by dictionary reference (morohashi, kangxi, nelson, hanyu, etc.).",
            "inputSchema": { "type": "object", "required": ["dict", "ref"], "properties": { "dict": { "type": "string" }, "ref": { "type": "string" }, "limit": { "type": "integer", "minimum": 1, "maximum": 100 } } }
        },
        {
            "name": "search_by_code",
            "description": "Search characters by administrative code system (koseki, juki, x0213, cangjie, etc.).",
            "inputSchema": { "type": "object", "properties": { "system": { "type": "string" }, "value": { "type": "string" }, "charset": { "type": "string" }, "limit": { "type": "integer", "minimum": 1, "maximum": 100 } } }
        },
        {
            "name": "search_by_ids",
            "description": "Search characters by Ideographic Description Sequence (IDS).",
            "inputSchema": { "type": "object", "required": ["q"], "properties": { "q": { "type": "string" }, "exact": { "type": "boolean" }, "limit": { "type": "integer", "minimum": 1, "maximum": 100 } } }
        },
        {
            "name": "search_radical_name",
            "description": "Search Kangxi radicals by Japanese or English name.",
            "inputSchema": { "type": "object", "required": ["q"], "properties": { "q": { "type": "string" } } }
        },
        {
            "name": "lookup_ivs",
            "description": "Look up registered IVS sequences for a base character.",
            "inputSchema": { "type": "object", "required": ["query"], "properties": { "query": { "type": "string" } } }
        },
        {
            "name": "search_ivs",
            "description": "Search IVD sequences by MJ/CID figure code.",
            "inputSchema": { "type": "object", "required": ["q"], "properties": { "q": { "type": "string" }, "limit": { "type": "integer", "minimum": 1, "maximum": 100 } } }
        },
        {
            "name": "list_ivd_collections",
            "description": "List IVD collections indexed in the active publication.",
            "inputSchema": { "type": "object", "properties": {} }
        },
        {
            "name": "database_stats",
            "description": "Get row counts and attribution summary for the selected search publication.",
            "inputSchema": { "type": "object", "properties": {} }
        },
        {
            "name": "explain_variant_path",
            "description": "Find shortest variant path between two characters with per-edge source claims.",
            "inputSchema": { "type": "object", "required": ["from", "to"], "properties": { "from": { "type": "string" }, "to": { "type": "string" }, "hops": { "type": "integer", "minimum": 1, "maximum": 4 } } }
        },
        {
            "name": "get_claim_provenance",
            "description": "Inspect raw source record, SHA-256, locator, terms, and publication decision for a claim ID.",
            "inputSchema": { "type": "object", "required": ["claim_id"], "properties": { "claim_id": { "type": "integer" } } }
        },
        {
            "name": "search_hentaigana",
            "description": "Search historical kana variants (変体仮名) by phonetic sound value (hiragana) or source kanji.",
            "inputSchema": { "type": "object", "properties": { "sound": { "type": "string" }, "source_kanji": { "type": "string" } } }
        },
        {
            "name": "query_database",
            "description": "Execute a validated read-only SQL SELECT/WITH query against public search tables (max 1000 rows).",
            "inputSchema": { "type": "object", "required": ["sql"], "properties": { "sql": { "type": "string" }, "limit": { "type": "integer", "minimum": 1, "maximum": 1000 } } }
        },
        {
            "name": "check_text",
            "description": "Batch-check a Japanese string (up to 200 tokens including IVS) against Joyo, Jinmei, and JIS X 0213 character sets, returning official shrinkmap substitutes and a simulated JIS X 0213 converted text.",
            "inputSchema": { "type": "object", "required": ["text"], "properties": { "text": { "type": "string" }, "layer": { "type": "string", "enum": ["base", "mj-cc-by-sa"] } } }
        },
        {
            "name": "compare_publications",
            "description": "Compare relations and variant cluster membership for an identifier between two search publication versions.",
            "inputSchema": { "type": "object", "required": ["query"], "properties": { "query": { "type": "string" }, "from": { "type": "string" }, "to": { "type": "string" } } }
        }
    ]);
    if let Some(arr) = defs.as_array_mut() {
        for tool in arr.iter_mut() {
            if let Some(obj) = tool.as_object_mut() {
                obj.insert(
                    "annotations".to_owned(),
                    json!({
                        "readOnlyHint": true,
                        "destructiveHint": false,
                        "idempotentHint": true,
                        "openWorldHint": false
                    }),
                );
                if let Some(schema) = obj.get_mut("inputSchema").and_then(Value::as_object_mut) {
                    schema.insert("additionalProperties".to_owned(), Value::Bool(false));
                }
            }
        }
    }
    defs
}

fn validate_tool_args(name: &str, args: &Value) -> std::result::Result<(), String> {
    let Some(obj) = args.as_object() else {
        return Err("Tool arguments must be a JSON object".to_owned());
    };
    let defs = tool_defs();
    let Some(tool) = defs
        .as_array()
        .and_then(|arr| arr.iter().find(|t| t.get("name").and_then(Value::as_str) == Some(name)))
    else {
        return Err(format!("Unknown tool: {name}"));
    };
    let props = tool
        .get("inputSchema")
        .and_then(|s| s.get("properties"))
        .and_then(Value::as_object);
    for key in obj.keys() {
        if !props.is_some_and(|p| p.contains_key(key)) {
            return Err(format!("Unknown argument '{key}' for tool '{name}'"));
        }
    }
    Ok(())
}

fn cors_headers(mut res: Response) -> Result<Response> {
    let h = res.headers_mut();
    h.set("Access-Control-Allow-Origin", "*")?;
    h.set("Access-Control-Allow-Methods", "POST, OPTIONS")?;
    h.set("Access-Control-Allow-Headers", "Content-Type")?;
    h.set("X-Robots-Tag", "noindex")?;
    Ok(res)
}

fn jsonrpc_ok(id: Value, result: Value) -> Result<Response> {
    cors_headers(Response::from_json(&json!({
        "jsonrpc": "2.0",
        "id": id,
        "result": result,
    }))?)
}

fn jsonrpc_err(id: Value, code: i32, message: &str) -> Result<Response> {
    cors_headers(Response::from_json(&json!({
        "jsonrpc": "2.0",
        "id": id,
        "error": { "code": code, "message": message },
    }))?)
}

fn arg_str<'a>(args: &'a Value, key: &str) -> Option<&'a str> {
    args.get(key).and_then(Value::as_str).map(str::trim).filter(|s| !s.is_empty())
}

fn arg_u32(args: &Value, key: &str, default: u32, min: u32, max: u32) -> u32 {
    args.get(key)
        .and_then(Value::as_u64)
        .and_then(|v| u32::try_from(v).ok())
        .unwrap_or(default)
        .clamp(min, max)
}

fn parse_mask_arg(args: &Value) -> std::result::Result<u32, String> {
    match arg_str(args, "charset") {
        None => Ok(0),
        Some(raw) => Ok(charset_mask(&parse_charset_values([raw])?)),
    }
}

async fn call_tool(
    db: &D1Database,
    versions: &[Version],
    selected: &Version,
    name: &str,
    args: &Value,
) -> Result<std::result::Result<Value, String>> {
    let pub_key = selected.publication_key.as_str();
    match name {
        "lookup_kanji" => {
            let Some(q) = arg_str(args, "query") else {
                return Ok(Err("query is required".to_owned()));
            };
            let Some(id) = identifier(q, None) else {
                return Ok(Err("invalid identifier".to_owned()));
            };
            let base = detail(db, pub_key, Identifier { namespace: id.namespace, value: id.value.clone() }).await?;
            let rich = search_api::build_rich_detail(db, pub_key, &id, None, base.relations, base.cluster).await?;
            Ok(Ok(serde_json::to_value(rich).unwrap_or(Value::Null)))
        }
        "search_kanji" => {
            let Some(q) = arg_str(args, "query") else {
                return Ok(Err("query is required".to_owned()));
            };
            let mask = match parse_mask_arg(args) {
                Ok(m) => m,
                Err(e) => return Ok(Err(e)),
            };
            let limit = arg_u32(args, "limit", 50, 1, 100);
            let res = search_api::auto_search_json(db, pub_key, q, mask, None, limit, 0).await?;
            Ok(Ok(res))
        }
        "get_variants" => {
            let Some(q) = arg_str(args, "query") else {
                return Ok(Err("query is required".to_owned()));
            };
            let Some(id) = identifier(q, None) else {
                return Ok(Err("invalid identifier".to_owned()));
            };
            let base = detail(db, pub_key, id).await?;
            Ok(Ok(json!({ "publication_key": pub_key, "identifier": base.identifier, "cluster": base.cluster })))
        }
        "get_cluster_edges" => {
            let Some(q) = arg_str(args, "query") else {
                return Ok(Err("query is required".to_owned()));
            };
            let Some(id) = identifier(q, None) else {
                return Ok(Err("invalid identifier".to_owned()));
            };
            let hops = arg_u32(args, "hops", 2, 1, 3) as u8;
            let graph = search_api::query_variant_graph(db, pub_key, &id.value, hops, None).await?;
            Ok(Ok(serde_json::to_value(graph).unwrap_or(Value::Null)))
        }
        "list_by_radical" => {
            let rad = arg_u32(args, "radical", 0, 0, 214) as u8;
            if rad == 0 {
                return Ok(Err("radical (1-214) is required".to_owned()));
            }
            let mask = match parse_mask_arg(args) {
                Ok(m) => m,
                Err(e) => return Ok(Err(e)),
            };
            let limit = arg_u32(args, "limit", 100, 1, 200);
            let res = if let Some(stroke_val) = args
                .get("stroke")
                .and_then(Value::as_u64)
                .and_then(|v| u8::try_from(v).ok())
                .filter(|&n| n <= 64)
            {
                let is_residual = args.get("residual").and_then(Value::as_bool).unwrap_or(false);
                search_api::query_radical_stroke_list(
                    db, pub_key, rad, stroke_val, is_residual, mask, limit, 0,
                )
                .await?
            } else {
                search_api::query_radical_list(db, pub_key, rad, mask, limit, 0).await?
            };
            Ok(Ok(serde_json::to_value(res).unwrap_or(Value::Null)))
        }
        "search_by_stroke" => {
            let mask = match parse_mask_arg(args) {
                Ok(m) => m,
                Err(e) => return Ok(Err(e)),
            };
            let limit = arg_u32(args, "limit", 100, 1, 200);
            if let (Some(min_s), Some(max_s)) = (
                args.get("min").and_then(Value::as_u64).and_then(|v| u8::try_from(v).ok()).filter(|&n| (1..=64).contains(&n)),
                args.get("max").and_then(Value::as_u64).and_then(|v| u8::try_from(v).ok()).filter(|&n| (1..=64).contains(&n)),
            ) {
                if min_s > max_s {
                    return Ok(Err("min must be <= max".to_owned()));
                }
                let res = search_api::query_stroke_range_list(db, pub_key, min_s, max_s, mask, limit, 0).await?;
                return Ok(Ok(serde_json::to_value(res).unwrap_or(Value::Null)));
            }
            let count = arg_u32(args, "count", 0, 0, 64) as u8;
            if count == 0 {
                return Ok(Err("count (1-64) or min/max is required".to_owned()));
            }
            let res = search_api::query_stroke_list(db, pub_key, count, mask, limit, 0).await?;
            Ok(Ok(serde_json::to_value(res).unwrap_or(Value::Null)))
        }
        "search_reading_stroke" => {
            let Some(reading) = arg_str(args, "reading") else {
                return Ok(Err("reading is required".to_owned()));
            };
            let stroke = arg_u32(args, "stroke", 0, 0, 64) as u8;
            if stroke == 0 {
                return Ok(Err("stroke (1-64) is required".to_owned()));
            }
            let mask = match parse_mask_arg(args) {
                Ok(m) => m,
                Err(e) => return Ok(Err(e)),
            };
            let limit = arg_u32(args, "limit", 50, 1, 100);
            let res = search_api::query_reading_stroke_list(
                db, pub_key, reading, stroke, None, mask, None, limit, 0,
            )
            .await?;
            Ok(Ok(serde_json::to_value(res).unwrap_or(Value::Null)))
        }
        "search_by_dict" => {
            let (Some(dict), Some(reference)) = (arg_str(args, "dict"), arg_str(args, "ref")) else {
                return Ok(Err("dict and ref are required".to_owned()));
            };
            let limit = arg_u32(args, "limit", 50, 1, 100);
            let res = search_api::query_dict_list(db, pub_key, dict, reference, 0, limit, 0).await?;
            Ok(Ok(serde_json::to_value(res).unwrap_or(Value::Null)))
        }
        "search_by_code" => {
            let mask = match parse_mask_arg(args) {
                Ok(m) => m,
                Err(e) => return Ok(Err(e)),
            };
            let system = arg_str(args, "system");
            let value = arg_str(args, "value");
            if system.is_none() && mask == 0 {
                return Ok(Err("system or charset is required".to_owned()));
            }
            let limit = arg_u32(args, "limit", 50, 1, 100);
            let res = search_api::query_code_list(db, pub_key, system, value, mask, limit, 0).await?;
            Ok(Ok(serde_json::to_value(res).unwrap_or(Value::Null)))
        }
        "search_by_ids" => {
            let Some(q) = arg_str(args, "q") else {
                return Ok(Err("q is required".to_owned()));
            };
            let exact = args.get("exact").and_then(Value::as_bool).unwrap_or(false);
            let limit = arg_u32(args, "limit", 50, 1, 100);
            let res = search_api::query_ids_list(db, pub_key, q, exact, limit).await?;
            Ok(Ok(serde_json::to_value(res).unwrap_or(Value::Null)))
        }
        "search_radical_name" => {
            let Some(q) = arg_str(args, "q") else {
                return Ok(Err("q is required".to_owned()));
            };
            let results: Vec<_> = search_radicals(q).into_iter().map(|r| r.to_row()).collect();
            Ok(Ok(json!({ "count": results.len(), "results": results })))
        }
        "lookup_ivs" => {
            let Some(q) = arg_str(args, "query") else {
                return Ok(Err("query is required".to_owned()));
            };
            let Some(id) = identifier(q, None) else {
                return Ok(Err("invalid identifier".to_owned()));
            };
            let Some(cp) = id
                .value
                .strip_prefix("U+")
                .and_then(|s| s.split(' ').next())
                .and_then(|h| u32::from_str_radix(h, 16).ok())
            else {
                return Ok(Err("Unicode character or codepoint required".to_owned()));
            };
            let sql = format!(
                "SELECT base_cp, vs_cp, collection, figure_code, license_layer
                 FROM search_ivd_sequences WHERE publication_key = ?1 AND base_cp = {cp}
                 ORDER BY vs_cp, collection"
            );
            let results = rows::<moji_search_core::api::IvsRow>(db, &sql, &[pub_key]).await?;
            Ok(Ok(json!({ "publication_key": pub_key, "base": id.value, "results": results })))
        }
        "search_ivs" => {
            let Some(q) = arg_str(args, "q") else {
                return Ok(Err("q is required".to_owned()));
            };
            let limit = arg_u32(args, "limit", 50, 1, 100);
            let pattern = format!("%{q}%");
            let sql = format!(
                "SELECT base_cp, vs_cp, collection, figure_code, license_layer
                 FROM search_ivd_sequences WHERE publication_key = ?1 AND figure_code LIKE ?2
                 ORDER BY figure_code LIMIT {limit}"
            );
            let results = rows::<moji_search_core::api::IvsRow>(db, &sql, &[pub_key, &pattern]).await?;
            Ok(Ok(json!({ "publication_key": pub_key, "count": results.len(), "results": results })))
        }
        "list_ivd_collections" => {
            let results = rows::<moji_search_core::api::IvdCollectionRow>(
                db,
                "SELECT name, version, source_url FROM search_ivd_collections WHERE publication_key = ?1 ORDER BY name",
                &[pub_key],
            )
            .await?;
            Ok(Ok(json!({ "publication_key": pub_key, "results": results })))
        }
        "database_stats" => {
            let dummy = url::Url::parse("https://moji.sorane.dev/api/v1/stats").unwrap();
            let v = Version {
                publication_key: pub_key.to_owned(),
                label: pub_key.to_owned(),
                active: 1,
            };
            let Some(res) = search_api::route_api_v1(db, &dummy, std::slice::from_ref(&v), &v).await? else {
                return Ok(Err("stats unavailable".to_owned()));
            };
            let mut r = res;
            let val: Value = r.json().await?;
            Ok(Ok(val))
        }
        "explain_variant_path" => {
            let (Some(from_q), Some(to_q)) = (arg_str(args, "from"), arg_str(args, "to")) else {
                return Ok(Err("from and to are required".to_owned()));
            };
            let (Some(from_id), Some(to_id)) = (identifier(from_q, None), identifier(to_q, None)) else {
                return Ok(Err("invalid identifier".to_owned()));
            };
            let hops = arg_u32(args, "hops", 4, 1, 4) as u8;
            let res = search_api::explain_variant_path(db, pub_key, &from_id.value, &to_id.value, hops, None).await?;
            Ok(Ok(res))
        }
        "get_claim_provenance" => {
            let Some(claim_id) = args.get("claim_id").and_then(Value::as_i64) else {
                return Ok(Err("claim_id integer is required".to_owned()));
            };
            match search_api::fetch_claim_provenance(db, pub_key, claim_id).await? {
                Some(prov) => Ok(Ok(serde_json::to_value(prov).unwrap_or(Value::Null))),
                None => Ok(Err("claim not found".to_owned())),
            }
        }
        "search_hentaigana" => {
            let sound = arg_str(args, "sound");
            let source_kanji = arg_str(args, "source_kanji");
            let results = search_api::query_hentaigana_list(db, pub_key, sound, source_kanji, None).await?;
            Ok(Ok(json!({ "publication_key": pub_key, "count": results.len(), "results": results })))
        }
        "query_database" => {
            let Some(sql) = arg_str(args, "sql") else {
                return Ok(Err("sql is required".to_owned()));
            };
            let limit = arg_u32(args, "limit", 100, 1, 1000);
            search_api::execute_public_sql(db, pub_key, sql, limit).await
        }
        "check_text" => {
            let Some(text) = arg_str(args, "text") else {
                return Ok(Err("text is required".to_owned()));
            };
            let layer = match arg_str(args, "layer") {
                None | Some("all") => None,
                Some(raw) => match moji_search_core::license::LicenseLayer::parse(raw) {
                    Some(l) => Some(l),
                    None => {
                        return Ok(Err(
                            "Invalid layer. Valid values: base, mj-cc-by-sa, all".to_owned(),
                        ));
                    }
                },
            };
            let profile = arg_str(args, "profile").unwrap_or("all");
            let res = search_api::check_text(db, pub_key, text, layer, profile).await?;
            Ok(Ok(serde_json::to_value(res).unwrap_or(Value::Null)))
        }
        "compare_publications" => {
            let Some(q) = arg_str(args, "query") else {
                return Ok(Err("query is required".to_owned()));
            };
            let from = arg_str(args, "from");
            let to = arg_str(args, "to");
            match search_api::query_publication_diff(db, versions, selected, q, from, to).await? {
                Ok(diff) => Ok(Ok(serde_json::to_value(diff).unwrap_or(Value::Null))),
                Err(msg) => Ok(Err(msg)),
            }
        }
        _ => Ok(Err(format!("Unknown tool: {name}"))),
    }
}

pub(super) async fn handle_mcp(
    mut request: Request,
    db: &D1Database,
    versions: &[Version],
    selected: &Version,
) -> Result<Response> {
    if request.method() == Method::Options {
        return cors_headers(Response::empty()?.with_status(204));
    }
    if request.method() != Method::Post {
        let mut r = Response::error("POST only", 405)?;
        r.headers_mut().set("Allow", "POST, OPTIONS")?;
        return cors_headers(r);
    }
    let content_type = request
        .headers()
        .get("Content-Type")?
        .unwrap_or_default();
    if !content_type.starts_with("application/json") {
        return cors_headers(Response::error("Content-Type must be application/json", 415)?);
    }
    let bytes = request.bytes().await?;
    if bytes.len() > MAX_BODY_BYTES {
        return cors_headers(Response::error("Payload too large", 413)?);
    }
    let Ok(body) = serde_json::from_slice::<Value>(&bytes) else {
        return jsonrpc_err(Value::Null, -32700, "Parse error");
    };
    let id = body.get("id").cloned().unwrap_or(Value::Null);
    let method = body.get("method").and_then(Value::as_str).unwrap_or("");
    let params = body.get("params").cloned().unwrap_or_else(|| json!({}));

    match method {
        "initialize" => jsonrpc_ok(
            id,
            json!({
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": { "tools": {} },
                "serverInfo": { "name": "moji-search", "version": "0.1.0" },
            }),
        ),
        "notifications/initialized" => cors_headers(Response::empty()?.with_status(202)),
        "tools/list" => jsonrpc_ok(id, json!({ "tools": tool_defs() })),
        "tools/call" => {
            let Some(name) = params.get("name").and_then(Value::as_str) else {
                return jsonrpc_err(id, -32602, "Missing tool name");
            };
            let args = params.get("arguments").cloned().unwrap_or_else(|| json!({}));
            if let Err(msg) = validate_tool_args(name, &args) {
                return jsonrpc_err(id, -32602, &msg);
            }
            match call_tool(db, versions, selected, name, &args).await? {
                Ok(data) => jsonrpc_ok(
                    id,
                    json!({
                        "content": [{ "type": "text", "text": serde_json::to_string(&data).unwrap_or_default() }],
                        "_meta": {
                            "sorane/treatAsDataOnly": true,
                            "sorane/sourceTool": name,
                        },
                    }),
                ),
                Err(msg) => jsonrpc_ok(
                    id,
                    json!({
                        "isError": true,
                        "content": [{ "type": "text", "text": msg }],
                        "_meta": {
                            "sorane/treatAsDataOnly": true,
                            "sorane/sourceTool": name,
                        },
                    }),
                ),
            }
        }
        _ => jsonrpc_err(id, -32601, "Method not found"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_tools_have_annotations_strict_schema_and_reject_unknown_args() {
        let defs = tool_defs();
        let arr = defs.as_array().expect("tool list array");
        assert_eq!(arr.len(), 21);
        for tool in arr {
            assert_eq!(tool["annotations"]["readOnlyHint"], true);
            assert_eq!(tool["annotations"]["destructiveHint"], false);
            assert_eq!(tool["inputSchema"]["additionalProperties"], false);
        }
        assert!(validate_tool_args("lookup_kanji", &json!({ "query": "漢" })).is_ok());
        assert!(validate_tool_args("lookup_kanji", &json!({ "query": "漢", "extra": 1 })).is_err());
        assert!(validate_tool_args("lookup_kanji", &json!(["not", "object"])).is_err());
    }
}
