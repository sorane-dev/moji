use std::collections::{BTreeMap, BTreeSet, VecDeque};

use moji_search_core::api::{
    AdminCodeRow, CharacterDetailResponse, CharacterSummary, ClaimProvenanceResponse,
    CodemapBlockRow, ComponentCharRow, ConfusableRow, DictRefRow, GraphEdge, GraphNode,
    GraphSubgraphResponse, HansHantRow, HentaiganaRow, IdsRow, IvdCollectionRow, IvsRow,
    MeaningRow, PublicTableInfo, RadicalRow, ReadingRow, SearchListResponse, ShrinkmapRow,
    StatsResponse, VariantEdgeRow,
};
use moji_search_core::charset::{charset_mask, parse_charset_values};
use moji_search_core::detect::normalize_kana;
use moji_search_core::license::{Attribution, LicenseLayer};
use moji_search_core::radicals::search_radicals;
use moji_search_core::sql_validator::{
    MAX_QUERY_LIMIT, PUBLIC_SEARCH_TABLES, validate_read_only_sql,
};
use serde::Deserialize;
use url::Url;
use worker::{D1Database, Response, Result};

use super::{Identifier, Relation, Version, identifier, prevent_indexing, rows};

const MAX_LIMIT: u32 = 1000;
const MAX_OFFSET: u32 = 1_000_000;

fn param(url: &Url, name: &str) -> Option<String> {
    url.query_pairs()
        .find(|(k, _)| k == name)
        .map(|(_, v)| v.into_owned())
}

fn params_all(url: &Url, name: &str) -> Vec<String> {
    url.query_pairs()
        .filter(|(k, _)| k == name)
        .map(|(_, v)| v.into_owned())
        .collect()
}

fn clamp_u32(raw: Option<String>, default: u32, min: u32, max: u32) -> u32 {
    raw.and_then(|v| v.parse::<u32>().ok())
        .unwrap_or(default)
        .clamp(min, max)
}

fn parse_layer(url: &Url) -> std::result::Result<Option<LicenseLayer>, &'static str> {
    match param(url, "layer") {
        None => Ok(None),
        Some(raw) if raw.trim().is_empty() || raw.trim() == "all" => Ok(None),
        Some(raw) => LicenseLayer::parse(&raw)
            .map(Some)
            .ok_or("Invalid layer. Valid values: base, mj-cc-by-sa, all"),
    }
}

fn layer_clause(alias: &str, layer: Option<LicenseLayer>) -> String {
    match layer {
        Some(l) => format!(" AND {alias}.license_layer = '{}'", l.as_str()),
        None => String::new(),
    }
}

pub(super) fn parse_charset_ids(
    url: &Url,
) -> std::result::Result<Vec<moji_search_core::charset::CharsetId>, String> {
    let raw = params_all(url, "charset");
    if raw.is_empty() {
        return Ok(Vec::new());
    }
    let refs: Vec<&str> = raw.iter().map(String::as_str).collect();
    parse_charset_values(refs)
}

pub(super) fn parse_charset_mask(url: &Url) -> std::result::Result<u32, String> {
    Ok(charset_mask(&parse_charset_ids(url)?))
}

async fn count_one(db: &D1Database, sql: &str, args: &[&str]) -> Result<u64> {
    #[derive(Deserialize)]
    struct CountRow {
        n: u64,
    }
    Ok(rows::<CountRow>(db, sql, args)
        .await?
        .first()
        .map_or(0, |r| r.n))
}

pub(super) async fn fetch_attributions(
    db: &D1Database,
    publication_key: &str,
    layer: Option<LicenseLayer>,
) -> Result<Vec<Attribution>> {
    let sql = format!(
        "SELECT source_key, source_version, terms, attribution_text, landing_url, license_layer
         FROM search_publication_attributions AS a
         WHERE a.publication_key = ?1{}
         ORDER BY a.license_layer, a.source_key",
        layer_clause("a", layer)
    );
    rows(db, &sql, &[publication_key]).await
}

async fn resolve_summary(
    db: &D1Database,
    publication_key: &str,
    id: &Identifier,
) -> Result<Option<CharacterSummary>> {
    let sql = "SELECT i.value AS identifier_value, i.namespace_key AS namespace,
                      c.codepoint, c.hex, c.char_text, c.radical_id, c.stroke_count,
                      c.freq_score, c.charset_mask, c.jis_level, c.license_layer
               FROM search_characters c
               JOIN identifiers i ON i.id = c.identifier_id
               WHERE c.publication_key = ?1 AND i.namespace_key = ?2 AND i.value = ?3
               LIMIT 1";
    let mut found = rows::<CharacterSummary>(db, sql, &[publication_key, id.namespace, &id.value]).await?;
    Ok(found.pop())
}

pub(super) async fn build_rich_detail(
    db: &D1Database,
    publication_key: &str,
    id: &Identifier,
    layer: Option<LicenseLayer>,
    relations: Vec<Relation>,
    cluster: Vec<String>,
) -> Result<CharacterDetailResponse> {
    let summary = resolve_summary(db, publication_key, id).await?;
    let lc_r = layer_clause("r", layer);
    let readings = rows::<ReadingRow>(
        db,
        &format!(
            "SELECT r.reading_type, r.reading_value, r.normalized_value, r.language, r.match_priority, r.license_layer
             FROM search_readings r
             JOIN identifiers i ON i.id = r.identifier_id
             WHERE r.publication_key = ?1 AND i.namespace_key = ?2 AND i.value = ?3{lc_r}
             ORDER BY r.reading_type, r.match_priority, r.reading_value"
        ),
        &[publication_key, id.namespace, &id.value],
    )
    .await?;

    let lc_m = layer_clause("m", layer);
    let meanings = rows::<MeaningRow>(
        db,
        &format!(
            "SELECT m.meaning_text, m.language, m.license_layer
             FROM search_meanings m
             JOIN identifiers i ON i.id = m.identifier_id
             WHERE m.publication_key = ?1 AND i.namespace_key = ?2 AND i.value = ?3{lc_m}
             ORDER BY m.id"
        ),
        &[publication_key, id.namespace, &id.value],
    )
    .await?;

    let lc_a = layer_clause("a", layer);
    let admin_codes = rows::<AdminCodeRow>(
        db,
        &format!(
            "SELECT a.system, a.value, a.license_layer
             FROM search_admin_codes a
             JOIN identifiers i ON i.id = a.identifier_id
             WHERE a.publication_key = ?1 AND i.namespace_key = ?2 AND i.value = ?3{lc_a}
             ORDER BY a.system, a.value"
        ),
        &[publication_key, id.namespace, &id.value],
    )
    .await?;

    let lc_d = layer_clause("d", layer);
    let dict_refs = rows::<DictRefRow>(
        db,
        &format!(
            "SELECT d.dict_code, d.ref_value, d.license_layer
             FROM search_dict_refs d
             JOIN identifiers i ON i.id = d.identifier_id
             WHERE d.publication_key = ?1 AND i.namespace_key = ?2 AND i.value = ?3{lc_d}
             ORDER BY d.dict_code, d.ref_value"
        ),
        &[publication_key, id.namespace, &id.value],
    )
    .await?;

    let ivs_sequences = if let Some(cp) = summary.as_ref().and_then(|s| s.codepoint) {
        let lc_s = layer_clause("s", layer);
        rows::<IvsRow>(
            db,
            &format!(
                "SELECT s.base_cp, s.vs_cp, s.collection, s.figure_code, s.license_layer
                 FROM search_ivd_sequences s
                 WHERE s.publication_key = ?1 AND s.base_cp = {cp}{lc_s}
                 ORDER BY s.vs_cp, s.collection"
            ),
            &[publication_key],
        )
        .await?
    } else {
        Vec::new()
    };

    let lc_sh = layer_clause("s", layer);
    let shrinkmaps = if matches!(id.namespace, "mj" | "gj") {
        rows::<ShrinkmapRow>(
            db,
            &format!(
                "SELECT s.scheme, s.figure_code, s.jisx0213_kuten, s.ucs_codepoint, s.remark, s.license_layer
                 FROM search_shrinkmaps s
                 WHERE s.publication_key = ?1 AND s.figure_code = ?2{lc_sh}
                 ORDER BY s.scheme, s.figure_code"
            ),
            &[publication_key, &id.value],
        )
        .await?
    } else if let Some(cp) = summary.as_ref().and_then(|s| s.codepoint) {
        rows::<ShrinkmapRow>(
            db,
            &format!(
                "SELECT s.scheme, s.figure_code, s.jisx0213_kuten, s.ucs_codepoint, s.remark, s.license_layer
                 FROM search_shrinkmaps s
                 WHERE s.publication_key = ?1 AND s.ucs_codepoint = {cp}{lc_sh}
                 ORDER BY s.scheme, s.figure_code"
            ),
            &[publication_key],
        )
        .await?
    } else {
        Vec::new()
    };

    let lc_e = layer_clause("e", layer);
    let variant_edges = rows::<VariantEdgeRow>(
        db,
        &format!(
            "SELECT i1.value AS from_value, i2.value AS to_value, e.kind, e.directed,
                    e.source_key, e.claim_id, e.license_layer
             FROM search_variant_edges e
             JOIN identifiers i1 ON i1.id = e.from_id
             JOIN identifiers i2 ON i2.id = e.to_id
             WHERE e.publication_key = ?1{lc_e}
               AND ((i1.namespace_key = ?2 AND i1.value = ?3)
                 OR (i2.namespace_key = ?2 AND i2.value = ?3))
             ORDER BY e.kind, i1.value, i2.value"
        ),
        &[publication_key, id.namespace, &id.value],
    )
    .await?;

    let block_name = if let Some(cp) = summary.as_ref().and_then(|s| s.codepoint) {
        #[derive(Deserialize)]
        struct BlockNameRow {
            block_name: String,
        }
        rows::<BlockNameRow>(
            db,
            &format!(
                "SELECT block_name FROM search_unicode_blocks
                 WHERE publication_key = ?1 AND start_cp <= {cp} AND end_cp >= {cp}
                 LIMIT 1"
            ),
            &[publication_key],
        )
        .await?
        .pop()
        .map(|r| r.block_name)
    } else {
        None
    };

    let lc_hh = layer_clause("h", layer);
    let hans_hant = rows::<HansHantRow>(
        db,
        &format!(
            "SELECT i2.value AS other_value, c2.char_text AS other_char, h.direction, h.license_layer
             FROM search_hans_hant h
             JOIN identifiers i1 ON i1.id = h.from_id
             JOIN identifiers i2 ON i2.id = h.to_id
             LEFT JOIN search_characters c2
               ON c2.publication_key = h.publication_key AND c2.identifier_id = h.to_id
             WHERE h.publication_key = ?1 AND i1.namespace_key = ?2 AND i1.value = ?3{lc_hh}
             ORDER BY h.direction, i2.value"
        ),
        &[publication_key, id.namespace, &id.value],
    )
    .await?;

    let lc_cf = layer_clause("cf", layer);
    let confusables = rows::<ConfusableRow>(
        db,
        &format!(
            "SELECT DISTINCT other_value, other_char, license_layer FROM (
               SELECT i2.value AS other_value, c2.char_text AS other_char, cf.license_layer
               FROM search_confusables cf
               JOIN identifiers i1 ON i1.id = cf.source_id
               JOIN identifiers i2 ON i2.id = cf.target_id
               LEFT JOIN search_characters c2
                 ON c2.publication_key = cf.publication_key AND c2.identifier_id = cf.target_id
               WHERE cf.publication_key = ?1 AND i1.namespace_key = ?2 AND i1.value = ?3{lc_cf}
               UNION ALL
               SELECT i1.value AS other_value, c1.char_text AS other_char, cf.license_layer
               FROM search_confusables cf
               JOIN identifiers i1 ON i1.id = cf.source_id
               JOIN identifiers i2 ON i2.id = cf.target_id
               LEFT JOIN search_characters c1
                 ON c1.publication_key = cf.publication_key AND c1.identifier_id = cf.source_id
               WHERE cf.publication_key = ?1 AND i2.namespace_key = ?2 AND i2.value = ?3{lc_cf}
             )
             ORDER BY other_value
             LIMIT 32"
        ),
        &[publication_key, id.namespace, &id.value],
    )
    .await?;

    #[derive(Deserialize)]
    struct StrokeSeqRow {
        sequence: String,
    }
    let lc_ss = layer_clause("ss", layer);
    let stroke_sequence = rows::<StrokeSeqRow>(
        db,
        &format!(
            "SELECT ss.sequence
             FROM search_stroke_sequences ss
             JOIN identifiers i ON i.id = ss.identifier_id
             WHERE ss.publication_key = ?1 AND i.namespace_key = ?2 AND i.value = ?3{lc_ss}
             LIMIT 1"
        ),
        &[publication_key, id.namespace, &id.value],
    )
    .await?
    .pop()
    .map(|r| r.sequence);

    let attribution = fetch_attributions(db, publication_key, layer).await?;
    let rel_rows = relations
        .into_iter()
        .map(|r| moji_search_core::api::RelationRow {
            claim_id: i64::from(r.claim_id),
            kind: r.kind,
            subject_namespace: r.subject_namespace,
            subject_value: r.subject_value,
            object_namespace: r.object_namespace,
            object_value: r.object_value,
            source_key: r.source_key,
            source_version: r.source_version,
            artifact: r.artifact,
            uri: r.uri,
            sha256: r.sha256,
            locator: r.locator,
            terms: r.terms,
        })
        .collect();

    Ok(CharacterDetailResponse {
        publication_key: publication_key.to_owned(),
        namespace: id.namespace.to_owned(),
        value: id.value.clone(),
        summary,
        block_name,
        readings,
        meanings,
        admin_codes,
        dict_refs,
        ivs_sequences,
        shrinkmaps,
        hans_hant,
        confusables,
        stroke_sequence,
        relations: rel_rows,
        cluster,
        variant_edges,
        attribution,
    })
}

/// Computes the exclusive lexicographical upper bound for a UTF-8 prefix range scan
/// (`col >= prefix AND col < upper`), enabling B-tree index usage on D1/SQLite.
fn prefix_upper_bound(prefix: &str) -> Option<String> {
    let mut chars: Vec<char> = prefix.chars().collect();
    while let Some(last) = chars.pop() {
        let mut next_u32 = (last as u32).saturating_add(1);
        if (0xD800..=0xDFFF).contains(&next_u32) {
            next_u32 = 0xE000;
        }
        if let Some(next_ch) = char::from_u32(next_u32) {
            chars.push(next_ch);
            return Some(chars.into_iter().collect());
        }
    }
    None
}

fn escape_like(value: &str) -> String {
    let mut out = String::with_capacity(value.len());
    for ch in value.chars() {
        if matches!(ch, '%' | '_' | '\\') {
            out.push('\\');
        }
        out.push(ch);
    }
    out
}

#[allow(clippy::too_many_arguments)]
pub(super) async fn query_reading_list(
    db: &D1Database,
    publication_key: &str,
    raw_query: &str,
    reading_type: Option<&str>,
    mask: u32,
    layer: Option<LicenseLayer>,
    limit: u32,
    offset: u32,
) -> Result<SearchListResponse<CharacterSummary>> {
    let norm = normalize_kana(raw_query);
    let mask_clause = if mask > 0 {
        format!(" AND (c.charset_mask & {mask}) <> 0")
    } else {
        String::new()
    };
    let type_clause = match reading_type {
        Some(t) => format!(" AND r.reading_type = '{t}'"),
        None => String::new(),
    };
    let lc = layer_clause("r", layer);

    // Tiered match: exact (tier 0) > prefix (tier 1) via index range scan.
    let (total, results) = if let Some(upper) = prefix_upper_bound(&norm) {
        let count_sql = format!(
            "SELECT COUNT(DISTINCT r.identifier_id) AS n
             FROM search_readings r
             JOIN search_characters c ON c.publication_key = r.publication_key AND c.identifier_id = r.identifier_id
             WHERE r.publication_key = ?1
               AND r.normalized_value >= ?2 AND r.normalized_value < ?3{type_clause}{mask_clause}{lc}"
        );
        let range_total = count_one(db, &count_sql, &[publication_key, &norm, &upper]).await?;
        if range_total > 0 {
            let sql = format!(
                "SELECT i.value AS identifier_value, i.namespace_key AS namespace,
                        c.codepoint, c.hex, c.char_text, c.radical_id, c.stroke_count,
                        c.freq_score, c.charset_mask, c.jis_level, c.license_layer,
                        r.reading_value AS matched_reading, r.reading_type AS matched_reading_type
                 FROM search_readings r
                 JOIN search_characters c ON c.publication_key = r.publication_key AND c.identifier_id = r.identifier_id
                 JOIN identifiers i ON i.id = c.identifier_id
                 WHERE r.publication_key = ?1
                   AND r.normalized_value >= ?2 AND r.normalized_value < ?3{type_clause}{mask_clause}{lc}
                 GROUP BY c.identifier_id
                 ORDER BY MIN(CASE WHEN r.normalized_value = ?2 THEN 0 ELSE 1 END),
                          MIN(r.match_priority), c.jis_level, c.freq_score DESC, c.codepoint
                 LIMIT {limit} OFFSET {offset}"
            );
            let rows_out =
                rows::<CharacterSummary>(db, &sql, &[publication_key, &norm, &upper]).await?;
            (range_total, rows_out)
        } else if norm.chars().count() >= 2 {
            // Contains fallback only when exact/prefix yields zero rows.
            let pattern = format!("%{}%", escape_like(&norm));
            let count_sql = format!(
                "SELECT COUNT(DISTINCT r.identifier_id) AS n
                 FROM search_readings r
                 JOIN search_characters c ON c.publication_key = r.publication_key AND c.identifier_id = r.identifier_id
                 WHERE r.publication_key = ?1
                   AND r.normalized_value LIKE ?2 ESCAPE '\\'{type_clause}{mask_clause}{lc}"
            );
            let sub_total = count_one(db, &count_sql, &[publication_key, &pattern]).await?;
            let sql = format!(
                "SELECT i.value AS identifier_value, i.namespace_key AS namespace,
                        c.codepoint, c.hex, c.char_text, c.radical_id, c.stroke_count,
                        c.freq_score, c.charset_mask, c.jis_level, c.license_layer,
                        r.reading_value AS matched_reading, r.reading_type AS matched_reading_type
                 FROM search_readings r
                 JOIN search_characters c ON c.publication_key = r.publication_key AND c.identifier_id = r.identifier_id
                 JOIN identifiers i ON i.id = c.identifier_id
                 WHERE r.publication_key = ?1
                   AND r.normalized_value LIKE ?2 ESCAPE '\\'{type_clause}{mask_clause}{lc}
                 GROUP BY c.identifier_id
                 ORDER BY MIN(r.match_priority), c.jis_level, c.freq_score DESC, c.codepoint
                 LIMIT {limit} OFFSET {offset}"
            );
            let rows_out = rows::<CharacterSummary>(db, &sql, &[publication_key, &pattern]).await?;
            (sub_total, rows_out)
        } else {
            (0, Vec::new())
        }
    } else {
        (0, Vec::new())
    };

    let attribution = fetch_attributions(db, publication_key, layer).await?;
    Ok(SearchListResponse {
        publication_key: publication_key.to_owned(),
        total,
        count: results.len(),
        limit,
        offset,
        results,
        attribution,
    })
}

#[allow(clippy::too_many_arguments)]
pub(super) async fn query_reading_stroke_list(
    db: &D1Database,
    publication_key: &str,
    raw_reading: &str,
    stroke: u8,
    reading_type: Option<&str>,
    mask: u32,
    layer: Option<LicenseLayer>,
    limit: u32,
    offset: u32,
) -> Result<SearchListResponse<CharacterSummary>> {
    let norm = normalize_kana(raw_reading);
    let mask_clause = if mask > 0 {
        format!(" AND (c.charset_mask & {mask}) <> 0")
    } else {
        String::new()
    };
    let type_clause = match reading_type {
        Some(t) => format!(" AND r.reading_type = '{t}'"),
        None => String::new(),
    };
    let lc = layer_clause("r", layer);

    let (total, results) = if let Some(upper) = prefix_upper_bound(&norm) {
        let count_sql = format!(
            "SELECT COUNT(DISTINCT r.identifier_id) AS n
             FROM search_readings r
             JOIN search_characters c ON c.publication_key = r.publication_key AND c.identifier_id = r.identifier_id
             WHERE r.publication_key = ?1
               AND r.normalized_value >= ?2 AND r.normalized_value < ?3
               AND c.stroke_count = {stroke}{type_clause}{mask_clause}{lc}"
        );
        let total = count_one(db, &count_sql, &[publication_key, &norm, &upper]).await?;
        let sql = format!(
            "SELECT i.value AS identifier_value, i.namespace_key AS namespace,
                    c.codepoint, c.hex, c.char_text, c.radical_id, c.stroke_count,
                    c.freq_score, c.charset_mask, c.jis_level, c.license_layer,
                    r.reading_value AS matched_reading, r.reading_type AS matched_reading_type
             FROM search_readings r
             JOIN search_characters c ON c.publication_key = r.publication_key AND c.identifier_id = r.identifier_id
             JOIN identifiers i ON i.id = c.identifier_id
             WHERE r.publication_key = ?1
               AND r.normalized_value >= ?2 AND r.normalized_value < ?3
               AND c.stroke_count = {stroke}{type_clause}{mask_clause}{lc}
             GROUP BY c.identifier_id
             ORDER BY MIN(CASE WHEN r.normalized_value = ?2 THEN 0 ELSE 1 END),
                      MIN(r.match_priority), c.jis_level, c.freq_score DESC, c.codepoint
             LIMIT {limit} OFFSET {offset}"
        );
        let rows_out =
            rows::<CharacterSummary>(db, &sql, &[publication_key, &norm, &upper]).await?;
        (total, rows_out)
    } else {
        (0, Vec::new())
    };
    let attribution = fetch_attributions(db, publication_key, layer).await?;
    Ok(SearchListResponse {
        publication_key: publication_key.to_owned(),
        total,
        count: results.len(),
        limit,
        offset,
        results,
        attribution,
    })
}

pub(super) async fn query_radical_list(
    db: &D1Database,
    publication_key: &str,
    radical: u8,
    mask: u32,
    limit: u32,
    offset: u32,
) -> Result<SearchListResponse<CharacterSummary>> {
    let mask_clause = if mask > 0 {
        format!(" AND (c.charset_mask & {mask}) <> 0")
    } else {
        String::new()
    };
    let count_sql = format!(
        "SELECT COUNT(*) AS n
         FROM search_characters c
         WHERE c.publication_key = ?1 AND c.radical_id = {radical}{mask_clause}"
    );
    let total = count_one(db, &count_sql, &[publication_key]).await?;
    let sql = format!(
        "SELECT i.value AS identifier_value, i.namespace_key AS namespace,
                c.codepoint, c.hex, c.char_text, c.radical_id, c.stroke_count,
                c.freq_score, c.charset_mask, c.jis_level, c.license_layer
         FROM search_characters c
         JOIN identifiers i ON i.id = c.identifier_id
         WHERE c.publication_key = ?1 AND c.radical_id = {radical}{mask_clause}
         ORDER BY c.jis_level, c.freq_score DESC, c.codepoint
         LIMIT {limit} OFFSET {offset}"
    );
    let results = rows::<CharacterSummary>(db, &sql, &[publication_key]).await?;
    let attribution = fetch_attributions(db, publication_key, None).await?;
    Ok(SearchListResponse {
        publication_key: publication_key.to_owned(),
        total,
        count: results.len(),
        limit,
        offset,
        results,
        attribution,
    })
}

pub(super) async fn query_stroke_list(
    db: &D1Database,
    publication_key: &str,
    stroke: u8,
    mask: u32,
    limit: u32,
    offset: u32,
) -> Result<SearchListResponse<CharacterSummary>> {
    let mask_clause = if mask > 0 {
        format!(" AND (c.charset_mask & {mask}) <> 0")
    } else {
        String::new()
    };
    let count_sql = format!(
        "SELECT COUNT(*) AS n FROM search_characters c
         WHERE c.publication_key = ?1 AND c.stroke_count = {stroke}{mask_clause}"
    );
    let total = count_one(db, &count_sql, &[publication_key]).await?;
    let sql = format!(
        "SELECT i.value AS identifier_value, i.namespace_key AS namespace,
                c.codepoint, c.hex, c.char_text, c.radical_id, c.stroke_count,
                c.freq_score, c.charset_mask, c.jis_level, c.license_layer
         FROM search_characters c
         JOIN identifiers i ON i.id = c.identifier_id
         WHERE c.publication_key = ?1 AND c.stroke_count = {stroke}{mask_clause}
         ORDER BY c.jis_level, c.freq_score DESC, c.codepoint
         LIMIT {limit} OFFSET {offset}"
    );
    let results = rows::<CharacterSummary>(db, &sql, &[publication_key]).await?;
    let attribution = fetch_attributions(db, publication_key, None).await?;
    Ok(SearchListResponse {
        publication_key: publication_key.to_owned(),
        total,
        count: results.len(),
        limit,
        offset,
        results,
        attribution,
    })
}

pub(super) async fn query_meaning_list(
    db: &D1Database,
    publication_key: &str,
    query: &str,
    mask: u32,
    limit: u32,
    offset: u32,
) -> Result<SearchListResponse<CharacterSummary>> {
    let pattern = format!("%{}%", query.trim().to_ascii_lowercase());
    let mask_clause = if mask > 0 {
        format!(" AND (c.charset_mask & {mask}) <> 0")
    } else {
        String::new()
    };
    let count_sql = format!(
        "SELECT COUNT(DISTINCT m.identifier_id) AS n
         FROM search_meanings m
         JOIN search_characters c ON c.publication_key = m.publication_key AND c.identifier_id = m.identifier_id
         WHERE m.publication_key = ?1 AND lower(m.meaning_text) LIKE ?2{mask_clause}"
    );
    let total = count_one(db, &count_sql, &[publication_key, &pattern]).await?;
    let sql = format!(
        "SELECT i.value AS identifier_value, i.namespace_key AS namespace,
                c.codepoint, c.hex, c.char_text, c.radical_id, c.stroke_count,
                c.freq_score, c.charset_mask, c.jis_level, c.license_layer,
                m.meaning_text AS matched_meaning
         FROM search_meanings m
         JOIN search_characters c ON c.publication_key = m.publication_key AND c.identifier_id = m.identifier_id
         JOIN identifiers i ON i.id = c.identifier_id
         WHERE m.publication_key = ?1 AND lower(m.meaning_text) LIKE ?2{mask_clause}
         GROUP BY c.identifier_id
         ORDER BY c.jis_level, c.freq_score DESC, c.codepoint
         LIMIT {limit} OFFSET {offset}"
    );
    let results = rows::<CharacterSummary>(db, &sql, &[publication_key, &pattern]).await?;
    let attribution = fetch_attributions(db, publication_key, None).await?;
    Ok(SearchListResponse {
        publication_key: publication_key.to_owned(),
        total,
        count: results.len(),
        limit,
        offset,
        results,
        attribution,
    })
}

pub(super) async fn query_dict_list(
    db: &D1Database,
    publication_key: &str,
    dict: &str,
    reference: &str,
    mask: u32,
    limit: u32,
    offset: u32,
) -> Result<SearchListResponse<CharacterSummary>> {
    let mask_clause = if mask > 0 {
        format!(" AND (c.charset_mask & {mask}) <> 0")
    } else {
        String::new()
    };
    let count_sql = format!(
        "SELECT COUNT(*) AS n
         FROM search_dict_refs d
         JOIN search_characters c ON c.publication_key = d.publication_key AND c.identifier_id = d.identifier_id
         WHERE d.publication_key = ?1 AND d.dict_code = ?2 AND d.ref_value = ?3{mask_clause}"
    );
    let total = count_one(db, &count_sql, &[publication_key, dict, reference]).await?;
    let sql = format!(
        "SELECT i.value AS identifier_value, i.namespace_key AS namespace,
                c.codepoint, c.hex, c.char_text, c.radical_id, c.stroke_count,
                c.freq_score, c.charset_mask, c.jis_level, c.license_layer
         FROM search_dict_refs d
         JOIN search_characters c ON c.publication_key = d.publication_key AND c.identifier_id = d.identifier_id
         JOIN identifiers i ON i.id = c.identifier_id
         WHERE d.publication_key = ?1 AND d.dict_code = ?2 AND d.ref_value = ?3{mask_clause}
         ORDER BY c.jis_level, c.freq_score DESC, c.codepoint
         LIMIT {limit} OFFSET {offset}"
    );
    let results = rows::<CharacterSummary>(db, &sql, &[publication_key, dict, reference]).await?;
    let attribution = fetch_attributions(db, publication_key, None).await?;
    Ok(SearchListResponse {
        publication_key: publication_key.to_owned(),
        total,
        count: results.len(),
        limit,
        offset,
        results,
        attribution,
    })
}

pub(super) async fn query_code_list(
    db: &D1Database,
    publication_key: &str,
    system: Option<&str>,
    value: Option<&str>,
    mask: u32,
    limit: u32,
    offset: u32,
) -> Result<SearchListResponse<CharacterSummary>> {
    let mask_clause = if mask > 0 {
        format!(" AND (c.charset_mask & {mask}) <> 0")
    } else {
        String::new()
    };
    let (results, total) = match (system, value) {
        (Some(sys), Some(val)) => {
            let pattern = format!("{val}%");
            let count_sql = format!(
                "SELECT COUNT(DISTINCT a.identifier_id) AS n
                 FROM search_admin_codes a
                 JOIN search_characters c ON c.publication_key = a.publication_key AND c.identifier_id = a.identifier_id
                 WHERE a.publication_key = ?1 AND a.system = ?2 AND a.value LIKE ?3{mask_clause}"
            );
            let total = count_one(db, &count_sql, &[publication_key, sys, &pattern]).await?;
            let sql = format!(
                "SELECT i.value AS identifier_value, i.namespace_key AS namespace,
                        c.codepoint, c.hex, c.char_text, c.radical_id, c.stroke_count,
                        c.freq_score, c.charset_mask, c.jis_level, c.license_layer
                 FROM search_admin_codes a
                 JOIN search_characters c ON c.publication_key = a.publication_key AND c.identifier_id = a.identifier_id
                 JOIN identifiers i ON i.id = c.identifier_id
                 WHERE a.publication_key = ?1 AND a.system = ?2 AND a.value LIKE ?3{mask_clause}
                 GROUP BY c.identifier_id
                 ORDER BY c.codepoint
                 LIMIT {limit} OFFSET {offset}"
            );
            (
                rows::<CharacterSummary>(db, &sql, &[publication_key, sys, &pattern]).await?,
                total,
            )
        }
        (Some(sys), None) => {
            let count_sql = format!(
                "SELECT COUNT(DISTINCT a.identifier_id) AS n
                 FROM search_admin_codes a
                 JOIN search_characters c ON c.publication_key = a.publication_key AND c.identifier_id = a.identifier_id
                 WHERE a.publication_key = ?1 AND a.system = ?2{mask_clause}"
            );
            let total = count_one(db, &count_sql, &[publication_key, sys]).await?;
            let sql = format!(
                "SELECT i.value AS identifier_value, i.namespace_key AS namespace,
                        c.codepoint, c.hex, c.char_text, c.radical_id, c.stroke_count,
                        c.freq_score, c.charset_mask, c.jis_level, c.license_layer
                 FROM search_admin_codes a
                 JOIN search_characters c ON c.publication_key = a.publication_key AND c.identifier_id = a.identifier_id
                 JOIN identifiers i ON i.id = c.identifier_id
                 WHERE a.publication_key = ?1 AND a.system = ?2{mask_clause}
                 GROUP BY c.identifier_id
                 ORDER BY c.codepoint
                 LIMIT {limit} OFFSET {offset}"
            );
            (
                rows::<CharacterSummary>(db, &sql, &[publication_key, sys]).await?,
                total,
            )
        }
        _ => {
            let count_sql = format!(
                "SELECT COUNT(*) AS n FROM search_characters c
                 WHERE c.publication_key = ?1{mask_clause}"
            );
            let total = count_one(db, &count_sql, &[publication_key]).await?;
            let sql = format!(
                "SELECT i.value AS identifier_value, i.namespace_key AS namespace,
                        c.codepoint, c.hex, c.char_text, c.radical_id, c.stroke_count,
                        c.freq_score, c.charset_mask, c.jis_level, c.license_layer
                 FROM search_characters c
                 JOIN identifiers i ON i.id = c.identifier_id
                 WHERE c.publication_key = ?1{mask_clause}
                 ORDER BY c.codepoint
                 LIMIT {limit} OFFSET {offset}"
            );
            (
                rows::<CharacterSummary>(db, &sql, &[publication_key]).await?,
                total,
            )
        }
    };
    let attribution = fetch_attributions(db, publication_key, None).await?;
    Ok(SearchListResponse {
        publication_key: publication_key.to_owned(),
        total,
        count: results.len(),
        limit,
        offset,
        results,
        attribution,
    })
}

pub(super) async fn route_api_v1(
    db: &D1Database,
    url: &Url,
    versions: &[Version],
    selected: &Version,
) -> Result<Option<Response>> {
    let path = url.path();
    let pub_key = selected.publication_key.as_str();
    let layer = match parse_layer(url) {
        Ok(l) => l,
        Err(msg) => return Ok(Some(prevent_indexing(Response::error(msg, 400)?)?)),
    };

    if path == "/api/v1/versions" {
        return Ok(Some(prevent_indexing(Response::from_json(&versions)?)?));
    }

    if path == "/api/v1/stats" {
        let stats = StatsResponse {
            publication_key: pub_key.to_owned(),
            characters: count_one(
                db,
                "SELECT COUNT(*) AS n FROM search_characters WHERE publication_key = ?1",
                &[pub_key],
            )
            .await?,
            readings: count_one(
                db,
                "SELECT COUNT(*) AS n FROM search_readings WHERE publication_key = ?1",
                &[pub_key],
            )
            .await?,
            meanings: count_one(
                db,
                "SELECT COUNT(*) AS n FROM search_meanings WHERE publication_key = ?1",
                &[pub_key],
            )
            .await?,
            admin_codes: count_one(
                db,
                "SELECT COUNT(*) AS n FROM search_admin_codes WHERE publication_key = ?1",
                &[pub_key],
            )
            .await?,
            dict_refs: count_one(
                db,
                "SELECT COUNT(*) AS n FROM search_dict_refs WHERE publication_key = ?1",
                &[pub_key],
            )
            .await?,
            ids_entries: count_one(
                db,
                "SELECT COUNT(*) AS n FROM search_ids WHERE publication_key = ?1",
                &[pub_key],
            )
            .await?,
            components: count_one(
                db,
                "SELECT COUNT(*) AS n FROM search_components WHERE publication_key = ?1",
                &[pub_key],
            )
            .await?,
            ivd_sequences: count_one(
                db,
                "SELECT COUNT(*) AS n FROM search_ivd_sequences WHERE publication_key = ?1",
                &[pub_key],
            )
            .await?,
            shrinkmaps: count_one(
                db,
                "SELECT COUNT(*) AS n FROM search_shrinkmaps WHERE publication_key = ?1",
                &[pub_key],
            )
            .await?,
            variant_edges: count_one(
                db,
                "SELECT COUNT(*) AS n FROM search_variant_edges WHERE publication_key = ?1",
                &[pub_key],
            )
            .await?,
            clusters: count_one(
                db,
                "SELECT COUNT(DISTINCT representative_value) AS n FROM search_cluster_members WHERE publication_key = ?1",
                &[pub_key],
            )
            .await?,
            attribution: fetch_attributions(db, pub_key, layer).await?,
        };
        return Ok(Some(prevent_indexing(Response::from_json(&stats)?)?));
    }

    if let Some(slug) = path.strip_prefix("/api/v1/characters/") {
        let Ok(decoded) = percent_encoding::percent_decode_str(slug).decode_utf8() else {
            return Ok(Some(prevent_indexing(Response::error("Invalid identifier", 400)?)?));
        };
        let Some(id) = identifier(&decoded, param(url, "namespace").as_deref()) else {
            return Ok(Some(prevent_indexing(Response::error("Invalid identifier", 400)?)?));
        };
        let base = super::detail(db, pub_key, Identifier {
            namespace: id.namespace,
            value: id.value.clone(),
        })
        .await?;
        let rich = build_rich_detail(db, pub_key, &id, layer, base.relations, base.cluster).await?;
        let found = rich.summary.is_some()
            || !rich.relations.is_empty()
            || !rich.cluster.is_empty()
            || !rich.shrinkmaps.is_empty();
        return Ok(Some(prevent_indexing(
            Response::from_json(&rich)?.with_status(if found { 200 } else { 404 }),
        )?));
    }

    if path == "/api/v1/search/reading" {
        let Some(q) = param(url, "q").filter(|v| !v.trim().is_empty()) else {
            return Ok(Some(prevent_indexing(Response::error("Query parameter \"q\" is required", 400)?)?));
        };
        let reading_type = param(url, "type");
        const VALID: &[&str] = &["on", "kun", "pinyin", "jyutping", "hangul", "hanviet", "tang", "bopomofo"];
        if let Some(t) = reading_type.as_deref()
            && !VALID.contains(&t)
        {
            return Ok(Some(prevent_indexing(Response::error("Invalid reading type", 400)?)?));
        }
        let mask = match parse_charset_mask(url) {
            Ok(m) => m,
            Err(e) => return Ok(Some(prevent_indexing(Response::error(e, 400)?)?)),
        };
        let limit = clamp_u32(param(url, "limit"), 50, 1, MAX_LIMIT);
        let offset = clamp_u32(param(url, "offset"), 0, 0, MAX_OFFSET);
        let res = query_reading_list(db, pub_key, &q, reading_type.as_deref(), mask, layer, limit, offset).await?;
        return Ok(Some(prevent_indexing(Response::from_json(&res)?)?));
    }

    if path == "/api/v1/search/meaning" {
        let Some(q) = param(url, "q").filter(|v| !v.trim().is_empty()) else {
            return Ok(Some(prevent_indexing(Response::error("Query parameter \"q\" is required", 400)?)?));
        };
        let mask = match parse_charset_mask(url) {
            Ok(m) => m,
            Err(e) => return Ok(Some(prevent_indexing(Response::error(e, 400)?)?)),
        };
        let limit = clamp_u32(param(url, "limit"), 50, 1, MAX_LIMIT);
        let offset = clamp_u32(param(url, "offset"), 0, 0, MAX_OFFSET);
        let res = query_meaning_list(db, pub_key, &q, mask, limit, offset).await?;
        return Ok(Some(prevent_indexing(Response::from_json(&res)?)?));
    }

    if path == "/api/v1/search/stroke" {
        let Some(count) = param(url, "count").and_then(|v| v.parse::<u8>().ok()).filter(|&n| (1..=64).contains(&n)) else {
            return Ok(Some(prevent_indexing(Response::error("Query parameter \"count\" (1-64) is required", 400)?)?));
        };
        let mask = match parse_charset_mask(url) {
            Ok(m) => m,
            Err(e) => return Ok(Some(prevent_indexing(Response::error(e, 400)?)?)),
        };
        let limit = clamp_u32(param(url, "limit"), 200, 1, MAX_LIMIT);
        let offset = clamp_u32(param(url, "offset"), 0, 0, MAX_OFFSET);
        let res = query_stroke_list(db, pub_key, count, mask, limit, offset).await?;
        return Ok(Some(prevent_indexing(Response::from_json(&res)?)?));
    }

    if path == "/api/v1/search/reading-stroke" {
        let Some(reading) = param(url, "reading").filter(|v| !v.trim().is_empty()) else {
            return Ok(Some(prevent_indexing(Response::error("\"reading\" and \"stroke\" (1-64) are required", 400)?)?));
        };
        let Some(stroke) = param(url, "stroke").and_then(|v| v.parse::<u8>().ok()).filter(|&n| (1..=64).contains(&n)) else {
            return Ok(Some(prevent_indexing(Response::error("\"reading\" and \"stroke\" (1-64) are required", 400)?)?));
        };
        let reading_type = param(url, "type");
        const VALID: &[&str] = &["on", "kun", "pinyin", "jyutping", "hangul", "hanviet", "tang", "bopomofo"];
        if let Some(t) = reading_type.as_deref()
            && !VALID.contains(&t)
        {
            return Ok(Some(prevent_indexing(Response::error("Invalid reading type", 400)?)?));
        }
        let mask = match parse_charset_mask(url) {
            Ok(m) => m,
            Err(e) => return Ok(Some(prevent_indexing(Response::error(e, 400)?)?)),
        };
        let limit = clamp_u32(param(url, "limit"), 50, 1, MAX_LIMIT);
        let offset = clamp_u32(param(url, "offset"), 0, 0, MAX_OFFSET);
        let res = query_reading_stroke_list(
            db,
            pub_key,
            &reading,
            stroke,
            reading_type.as_deref(),
            mask,
            layer,
            limit,
            offset,
        )
        .await?;
        return Ok(Some(prevent_indexing(Response::from_json(&res)?)?));
    }

    if path == "/api/v1/search/dict" {
        let (Some(dict), Some(reference)) = (
            param(url, "dict").filter(|v| !v.trim().is_empty()),
            param(url, "ref").filter(|v| !v.trim().is_empty()),
        ) else {
            return Ok(Some(prevent_indexing(Response::error("\"dict\" and \"ref\" are required", 400)?)?));
        };
        let mask = match parse_charset_mask(url) {
            Ok(m) => m,
            Err(e) => return Ok(Some(prevent_indexing(Response::error(e, 400)?)?)),
        };
        let limit = clamp_u32(param(url, "limit"), 50, 1, MAX_LIMIT);
        let offset = clamp_u32(param(url, "offset"), 0, 0, MAX_OFFSET);
        let res = query_dict_list(db, pub_key, &dict, &reference, mask, limit, offset).await?;
        return Ok(Some(prevent_indexing(Response::from_json(&res)?)?));
    }

    if path == "/api/v1/search/code" {
        let system = param(url, "system").filter(|v| !v.trim().is_empty());
        let value = param(url, "value").filter(|v| !v.trim().is_empty());
        let mask = match parse_charset_mask(url) {
            Ok(m) => m,
            Err(e) => return Ok(Some(prevent_indexing(Response::error(e, 400)?)?)),
        };
        if system.is_none() && mask == 0 {
            return Ok(Some(prevent_indexing(Response::error("\"system\" or \"charset\" is required", 400)?)?));
        }
        let limit = clamp_u32(param(url, "limit"), 50, 1, MAX_LIMIT);
        let offset = clamp_u32(param(url, "offset"), 0, 0, MAX_OFFSET);
        let res = query_code_list(db, pub_key, system.as_deref(), value.as_deref(), mask, limit, offset).await?;
        return Ok(Some(prevent_indexing(Response::from_json(&res)?)?));
    }

    if path == "/api/v1/radicals/search" {
        let Some(q) = param(url, "q").filter(|v| !v.trim().is_empty()) else {
            return Ok(Some(prevent_indexing(Response::error("Query parameter \"q\" is required", 400)?)?));
        };
        let results: Vec<RadicalRow> = search_radicals(&q).into_iter().map(|r| r.to_row()).collect();
        return Ok(Some(prevent_indexing(Response::from_json(&serde_json::json!({
            "publication_key": pub_key,
            "count": results.len(),
            "results": results,
        }))?)?));
    }

    if let Some(num_s) = path.strip_prefix("/api/v1/radicals/") {
        let Ok(rad) = num_s.parse::<u8>().map_err(|_| ()).and_then(|n| if (1..=214).contains(&n) { Ok(n) } else { Err(()) }) else {
            return Ok(Some(prevent_indexing(Response::error("Invalid radical number (1-214)", 400)?)?));
        };
        let mask = match parse_charset_mask(url) {
            Ok(m) => m,
            Err(e) => return Ok(Some(prevent_indexing(Response::error(e, 400)?)?)),
        };
        let limit = clamp_u32(param(url, "limit"), 100, 1, MAX_LIMIT);
        let offset = clamp_u32(param(url, "offset"), 0, 0, MAX_OFFSET);
        let res = query_radical_list(db, pub_key, rad, mask, limit, offset).await?;
        return Ok(Some(prevent_indexing(Response::from_json(&res)?)?));
    }

    if path == "/api/v1/ivd/collections" {
        let collections = rows::<IvdCollectionRow>(
            db,
            "SELECT name, version, source_url FROM search_ivd_collections WHERE publication_key = ?1 ORDER BY name",
            &[pub_key],
        )
        .await?;
        return Ok(Some(prevent_indexing(Response::from_json(&serde_json::json!({
            "publication_key": pub_key,
            "results": collections,
        }))?)?));
    }

    if path == "/api/v1/ivd/search" {
        let Some(q) = param(url, "q").filter(|v| !v.trim().is_empty()) else {
            return Ok(Some(prevent_indexing(Response::error("Query parameter \"q\" is required", 400)?)?));
        };
        let limit = clamp_u32(param(url, "limit"), 50, 1, MAX_LIMIT);
        let pattern = format!("%{}%", q.trim());
        let results = rows::<IvsRow>(
            db,
            &format!(
                "SELECT base_cp, vs_cp, collection, figure_code, license_layer
                 FROM search_ivd_sequences
                 WHERE publication_key = ?1 AND figure_code LIKE ?2
                 ORDER BY figure_code, base_cp, vs_cp
                 LIMIT {limit}"
            ),
            &[pub_key, &pattern],
        )
        .await?;
        return Ok(Some(prevent_indexing(Response::from_json(&serde_json::json!({
            "publication_key": pub_key,
            "count": results.len(),
            "results": results,
        }))?)?));
    }

    if let Some(rest) = path.strip_prefix("/api/v1/variants/") {
        if let Some(slug) = rest.strip_suffix("/edges") {
            let Ok(decoded) = percent_encoding::percent_decode_str(slug).decode_utf8() else {
                return Ok(Some(prevent_indexing(Response::error("Invalid identifier", 400)?)?));
            };
            let Some(id) = identifier(&decoded, None) else {
                return Ok(Some(prevent_indexing(Response::error("Invalid identifier", 400)?)?));
            };
            let lc = layer_clause("e", layer);
            let edges = rows::<VariantEdgeRow>(
                db,
                &format!(
                    "SELECT i1.value AS from_value, i2.value AS to_value, e.kind, e.directed,
                            e.source_key, e.claim_id, e.license_layer
                     FROM search_variant_edges e
                     JOIN identifiers i1 ON i1.id = e.from_id
                     JOIN identifiers i2 ON i2.id = e.to_id
                     WHERE e.publication_key = ?1{lc}
                       AND ((i1.namespace_key = ?2 AND i1.value = ?3)
                         OR (i2.namespace_key = ?2 AND i2.value = ?3))
                     ORDER BY e.kind, i1.value, i2.value"
                ),
                &[pub_key, id.namespace, &id.value],
            )
            .await?;
            return Ok(Some(prevent_indexing(Response::from_json(&serde_json::json!({
                "publication_key": pub_key,
                "identifier": id,
                "edges": edges,
                "attribution": fetch_attributions(db, pub_key, layer).await?,
            }))?)?));
        }
        let Ok(decoded) = percent_encoding::percent_decode_str(rest).decode_utf8() else {
            return Ok(Some(prevent_indexing(Response::error("Invalid identifier", 400)?)?));
        };
        let Some(id) = identifier(&decoded, None) else {
            return Ok(Some(prevent_indexing(Response::error("Invalid identifier", 400)?)?));
        };
        let base = super::detail(db, pub_key, Identifier {
            namespace: id.namespace,
            value: id.value.clone(),
        })
        .await?;
        return Ok(Some(prevent_indexing(Response::from_json(&serde_json::json!({
            "publication_key": pub_key,
            "identifier": id,
            "cluster": base.cluster,
            "attribution": fetch_attributions(db, pub_key, layer).await?,
        }))?)?));
    }

    if path == "/api/v1/search/ids" {
        let Some(q) = param(url, "q").filter(|v| !v.trim().is_empty()) else {
            return Ok(Some(prevent_indexing(Response::error("Query parameter \"q\" is required", 400)?)?));
        };
        let exact = param(url, "match").as_deref() == Some("exact");
        let limit = clamp_u32(param(url, "limit"), 50, 1, MAX_LIMIT);
        let res = query_ids_list(db, pub_key, &q, exact, limit).await?;
        return Ok(Some(prevent_indexing(Response::from_json(&res)?)?));
    }

    if path == "/api/v1/components/search" {
        let Some(q) = param(url, "q").filter(|v| !v.trim().is_empty()) else {
            return Ok(Some(prevent_indexing(Response::error("Query parameter \"q\" is required", 400)?)?));
        };
        let scheme = param(url, "scheme").unwrap_or_else(|| "mjdc".to_owned());
        if !matches!(scheme.as_str(), "mjdc" | "cns") {
            return Ok(Some(prevent_indexing(Response::error("Invalid scheme (mjdc or cns)", 400)?)?));
        }
        let limit = clamp_u32(param(url, "limit"), 50, 1, MAX_LIMIT);
        let res = query_components_characters(db, pub_key, &[q], &scheme, limit, 0).await?;
        return Ok(Some(prevent_indexing(Response::from_json(&res)?)?));
    }

    if let Some(rest) = path.strip_prefix("/api/v1/components/")
        && let Some(raw_ids) = rest.strip_suffix("/characters")
    {
        let Ok(decoded) = percent_encoding::percent_decode_str(raw_ids).decode_utf8() else {
            return Ok(Some(prevent_indexing(Response::error("Invalid component ID", 400)?)?));
        };
        let elements: Vec<String> = decoded
            .split(',')
            .map(|s| s.trim().to_ascii_uppercase())
            .filter(|s| !s.is_empty())
            .collect();
        if elements.is_empty() {
            return Ok(Some(prevent_indexing(Response::error("At least one component ID is required", 400)?)?));
        }
        let scheme = param(url, "scheme").unwrap_or_else(|| "mjdc".to_owned());
        if !matches!(scheme.as_str(), "mjdc" | "cns") {
            return Ok(Some(prevent_indexing(Response::error("Invalid scheme (mjdc or cns)", 400)?)?));
        }
        let limit = clamp_u32(param(url, "limit"), 50, 1, MAX_LIMIT);
        let offset = clamp_u32(param(url, "offset"), 0, 0, MAX_OFFSET);
        let res = query_components_characters(db, pub_key, &elements, &scheme, limit, offset).await?;
        return Ok(Some(prevent_indexing(Response::from_json(&res)?)?));
    }

    if path == "/api/v1/graph/variants" {
        let Some(raw_id) = param(url, "id").filter(|v| !v.trim().is_empty()) else {
            return Ok(Some(prevent_indexing(Response::error("Query parameter \"id\" is required", 400)?)?));
        };
        let Some(id) = identifier(&raw_id, None) else {
            return Ok(Some(prevent_indexing(Response::error("Invalid identifier", 400)?)?));
        };
        let hops = clamp_u32(param(url, "hops"), 2, 1, 3) as u8;
        let graph = query_variant_graph(db, pub_key, &id.value, hops, layer).await?;
        return Ok(Some(prevent_indexing(Response::from_json(&graph)?)?));
    }

    if path == "/api/v1/graph/path" {
        let (Some(raw_from), Some(raw_to)) = (
            param(url, "from").filter(|v| !v.trim().is_empty()),
            param(url, "to").filter(|v| !v.trim().is_empty()),
        ) else {
            return Ok(Some(prevent_indexing(Response::error("Query parameters \"from\" and \"to\" are required", 400)?)?));
        };
        let (Some(from_id), Some(to_id)) = (identifier(&raw_from, None), identifier(&raw_to, None)) else {
            return Ok(Some(prevent_indexing(Response::error("Invalid \"from\" or \"to\" identifier", 400)?)?));
        };
        let hops = clamp_u32(param(url, "hops"), 4, 1, 4) as u8;
        let path_json = explain_variant_path(db, pub_key, &from_id.value, &to_id.value, hops, layer).await?;
        return Ok(Some(prevent_indexing(Response::from_json(&path_json)?)?));
    }

    if let Some(claim_s) = path.strip_prefix("/api/v1/claims/") {
        let Ok(claim_id) = claim_s.parse::<i64>() else {
            return Ok(Some(prevent_indexing(Response::error("Invalid claim ID", 400)?)?));
        };
        return match fetch_claim_provenance(db, pub_key, claim_id).await? {
            Some(prov) => Ok(Some(prevent_indexing(Response::from_json(&prov)?)?)),
            None => Ok(Some(prevent_indexing(Response::error("Claim not found", 404)?)?)),
        };
    }

    if path == "/api/v1/hentaigana" {
        let sound = param(url, "sound").filter(|v| !v.trim().is_empty());
        let source_kanji = param(url, "source_kanji").filter(|v| !v.trim().is_empty());
        let results = query_hentaigana_list(
            db,
            pub_key,
            sound.as_deref(),
            source_kanji.as_deref(),
            layer,
        )
        .await?;
        let attribution = fetch_attributions(db, pub_key, layer).await?;
        return Ok(Some(prevent_indexing(Response::from_json(&serde_json::json!({
            "publication_key": pub_key,
            "count": results.len(),
            "results": results,
            "attribution": attribution,
        }))?)?));
    }

    if let Some(cp_raw) = path.strip_prefix("/api/v1/hentaigana/") {
        let trimmed = cp_raw.trim();
        let parsed = if let Some(hex) = trimmed
            .strip_prefix("0x")
            .or_else(|| trimmed.strip_prefix("0X"))
            .or_else(|| trimmed.strip_prefix("U+"))
            .or_else(|| trimmed.strip_prefix("u+"))
        {
            u32::from_str_radix(hex, 16).ok()
        } else {
            trimmed.parse::<u32>().ok()
        };
        let Some(cp) = parsed else {
            return Ok(Some(prevent_indexing(Response::error("Invalid codepoint", 400)?)?));
        };
        let cp_val = format!("U+{cp:04X}");
        let lc = layer_clause("h", layer);
        let sql = format!(
            "SELECT h.mj_code, h.sound_value,
                    isk.value AS source_kanji_value, csk.char_text AS source_kanji_char,
                    h.unicode_name, h.koseki_code, h.gakujutsu_code, h.ninjal_url, h.license_layer
             FROM search_hentaigana h
             JOIN identifiers idh ON idh.id = h.identifier_id
             LEFT JOIN identifiers isk ON isk.id = h.source_kanji_id
             LEFT JOIN search_characters csk ON csk.publication_key = h.publication_key AND csk.identifier_id = h.source_kanji_id
             WHERE h.publication_key = ?1 AND idh.value = ?2{lc}
             LIMIT 1"
        );
        let mut found = rows::<HentaiganaRow>(db, &sql, &[pub_key, &cp_val]).await?;
        return match found.pop() {
            Some(row) => {
                let onka = rows::<serde_json::Value>(
                    db,
                    "SELECT sound_value FROM search_hentaigana_onka WHERE publication_key = ?1 AND mj_code = ?2 ORDER BY sound_value",
                    &[pub_key, &row.mj_code],
                )
                .await?
                .into_iter()
                .filter_map(|v| v.get("sound_value").and_then(|s| s.as_str()).map(str::to_owned))
                .collect::<Vec<_>>();
                Ok(Some(prevent_indexing(Response::from_json(&serde_json::json!({
                    "publication_key": pub_key,
                    "result": row,
                    "onka": onka,
                    "attribution": fetch_attributions(db, pub_key, layer).await?,
                }))?)?))
            }
            None => Ok(Some(prevent_indexing(Response::error("Hentaigana not found", 404)?)?)),
        };
    }

    if path == "/api/v1/codemap/coverage" {
        let blocks = query_codemap_coverage(db, pub_key).await?;
        return Ok(Some(prevent_indexing(Response::from_json(&serde_json::json!({
            "publication_key": pub_key,
            "blocks": blocks,
        }))?)?));
    }

    if path == "/api/v1/tables" {
        let tables = query_public_tables(db).await?;
        return Ok(Some(prevent_indexing(Response::from_json(&serde_json::json!({
            "tables": tables,
        }))?)?));
    }

    if path == "/api/v1/query" {
        let Some(sql) = param(url, "sql").filter(|v| !v.trim().is_empty()) else {
            return Ok(Some(prevent_indexing(Response::error("Query parameter \"sql\" is required", 400)?)?));
        };
        let limit = clamp_u32(param(url, "limit"), 100, 1, MAX_QUERY_LIMIT);
        return match execute_public_sql(db, pub_key, &sql, limit).await? {
            Ok(data) => Ok(Some(prevent_indexing(Response::from_json(&data)?)?)),
            Err(msg) => Ok(Some(prevent_indexing(Response::error(msg, 400)?)?)),
        };
    }

    Ok(None)
}

pub(super) async fn query_hentaigana_list(
    db: &D1Database,
    publication_key: &str,
    sound: Option<&str>,
    source_kanji: Option<&str>,
    layer: Option<LicenseLayer>,
) -> Result<Vec<HentaiganaRow>> {
    let lc = layer_clause("h", layer);
    let cols = "h.mj_code, h.sound_value,
                isk.value AS source_kanji_value, csk.char_text AS source_kanji_char,
                h.unicode_name, h.koseki_code, h.gakujutsu_code, h.ninjal_url,
                COALESCE(apua.value, CASE WHEN ih.namespace_key = 'unicode' THEN ih.value END) AS glyph_value,
                h.license_layer";
    let joins = "LEFT JOIN identifiers isk ON isk.id = h.source_kanji_id
                 LEFT JOIN search_characters csk ON csk.publication_key = h.publication_key AND csk.identifier_id = h.source_kanji_id
                 LEFT JOIN identifiers ih ON ih.id = h.identifier_id
                 LEFT JOIN search_admin_codes apua ON apua.publication_key = h.publication_key AND apua.identifier_id = h.identifier_id AND apua.system = 'gj_pua'";
    match (sound, source_kanji) {
        (Some(s), _) => {
            let norm = normalize_kana(s);
            let sql = format!(
                "SELECT {cols}
                 FROM search_hentaigana h
                 {joins}
                 WHERE h.publication_key = ?1{lc}
                   AND (h.sound_value = ?2
                        OR EXISTS (SELECT 1 FROM search_hentaigana_onka o
                                   WHERE o.publication_key = h.publication_key AND o.mj_code = h.mj_code AND o.sound_value = ?2))
                 ORDER BY h.mj_code"
            );
            rows(db, &sql, &[publication_key, &norm]).await
        }
        (None, Some(sk)) => {
            let sql = format!(
                "SELECT {cols}
                 FROM search_hentaigana h
                 {joins}
                 WHERE h.publication_key = ?1{lc}
                   AND (csk.char_text = ?2 OR isk.value = ?2)
                 ORDER BY h.mj_code"
            );
            rows(db, &sql, &[publication_key, sk]).await
        }
        (None, None) => {
            let sql = format!(
                "SELECT {cols}
                 FROM search_hentaigana h
                 {joins}
                 WHERE h.publication_key = ?1{lc}
                 ORDER BY h.sound_value, h.mj_code
                 LIMIT 500"
            );
            rows(db, &sql, &[publication_key]).await
        }
    }
}

pub(super) async fn query_codemap_coverage(
    db: &D1Database,
    publication_key: &str,
) -> Result<Vec<CodemapBlockRow>> {
    let sql = "SELECT b.block_id, b.block_name, b.plane, b.start_cp, b.end_cp,
                      COUNT(c.identifier_id) AS total,
                      COALESCE(SUM(CASE WHEN (c.charset_mask & 1) <> 0 THEN 1 ELSE 0 END), 0) AS joyo,
                      COALESCE(SUM(CASE WHEN (c.charset_mask & 2) <> 0 THEN 1 ELSE 0 END), 0) AS jinmei,
                      COALESCE(SUM(CASE WHEN (c.charset_mask & 4) <> 0 THEN 1 ELSE 0 END), 0) AS jisx0213,
                      COALESCE(SUM(CASE WHEN (c.charset_mask & 8) <> 0 THEN 1 ELSE 0 END), 0) AS mj,
                      COALESCE(SUM(CASE WHEN (c.charset_mask & 16) <> 0 THEN 1 ELSE 0 END), 0) AS gj
               FROM search_unicode_blocks b
               LEFT JOIN search_characters c
                 ON c.publication_key = b.publication_key AND c.block_id = b.block_id
               WHERE b.publication_key = ?1
               GROUP BY b.block_id
               ORDER BY b.start_cp";
    rows(db, sql, &[publication_key]).await
}

pub(super) async fn query_public_tables(db: &D1Database) -> Result<Vec<PublicTableInfo>> {
    let mut out = Vec::with_capacity(PUBLIC_SEARCH_TABLES.len());
    for &table in PUBLIC_SEARCH_TABLES {
        let sql = format!("SELECT COUNT(*) AS n FROM {table}");
        let n = count_one(db, &sql, &[]).await.unwrap_or(0);
        out.push(PublicTableInfo {
            name: table.to_owned(),
            row_count: n,
        });
    }
    Ok(out)
}

pub(super) async fn execute_public_sql(
    db: &D1Database,
    publication_key: &str,
    raw_sql: &str,
    limit: u32,
) -> Result<std::result::Result<serde_json::Value, String>> {
    let validated = match validate_read_only_sql(raw_sql, limit) {
        Ok(v) => v,
        Err(msg) => return Ok(Err(msg)),
    };
    let result_rows = rows::<serde_json::Value>(db, &validated.wrapped_sql, &[]).await?;
    let attribution = fetch_attributions(db, publication_key, None).await?;
    Ok(Ok(serde_json::json!({
        "publication_key": publication_key,
        "count": result_rows.len(),
        "referenced_tables": validated.referenced_tables,
        "rows": result_rows,
        "attribution": attribution,
    })))
}

pub(super) async fn query_ids_list(
    db: &D1Database,
    publication_key: &str,
    query: &str,
    exact: bool,
    limit: u32,
) -> Result<SearchListResponse<IdsRow>> {
    let q = query.trim();
    let (sql, arg) = if exact {
        (
            format!(
                "SELECT i.value AS identifier_value, COALESCE(c.hex, '') AS hex, c.char_text,
                        s.ids_string, s.license_layer
                 FROM search_ids s
                 JOIN identifiers i ON i.id = s.identifier_id
                 LEFT JOIN search_characters c ON c.publication_key = s.publication_key AND c.identifier_id = s.identifier_id
                 WHERE s.publication_key = ?1 AND s.ids_string = ?2
                 ORDER BY i.value
                 LIMIT {limit}"
            ),
            q.to_owned(),
        )
    } else {
        (
            format!(
                "SELECT i.value AS identifier_value, COALESCE(c.hex, '') AS hex, c.char_text,
                        s.ids_string, s.license_layer
                 FROM search_ids s
                 JOIN identifiers i ON i.id = s.identifier_id
                 LEFT JOIN search_characters c ON c.publication_key = s.publication_key AND c.identifier_id = s.identifier_id
                 WHERE s.publication_key = ?1 AND s.ids_string LIKE ?2
                 ORDER BY i.value
                 LIMIT {limit}"
            ),
            format!("%{q}%"),
        )
    };
    let results = rows::<IdsRow>(db, &sql, &[publication_key, &arg]).await?;
    let attribution = fetch_attributions(db, publication_key, None).await?;
    Ok(SearchListResponse {
        publication_key: publication_key.to_owned(),
        total: results.len() as u64,
        count: results.len(),
        limit,
        offset: 0,
        results,
        attribution,
    })
}

async fn resolve_component_token(
    db: &D1Database,
    publication_key: &str,
    scheme: &str,
    raw: &str,
) -> Result<Vec<String>> {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return Ok(Vec::new());
    }
    let upper = trimmed.to_ascii_uppercase();
    if scheme != "mjdc"
        || (upper.starts_with("MJ")
            && upper.len() == 8
            && upper.as_bytes()[2..].iter().all(u8::is_ascii_digit))
    {
        return Ok(vec![upper]);
    }
    // Resolve a single character or U+XXXX token to its MJ figure ID(s).
    let cp_val = if let Some(id) = identifier(trimmed, Some("unicode")) {
        id.value
    } else {
        return Ok(vec![upper]);
    };
    #[derive(Deserialize)]
    struct ValRow {
        value: String,
    }
    let mut resolved: BTreeSet<String> = BTreeSet::new();
    let admin_rows = rows::<ValRow>(
        db,
        "SELECT a.value
         FROM search_admin_codes a
         JOIN identifiers i ON i.id = a.identifier_id
         WHERE a.publication_key = ?1 AND a.system = 'mj' AND i.value = ?2
         LIMIT 16",
        &[publication_key, &cp_val],
    )
    .await?;
    for r in admin_rows {
        if r.value.starts_with("MJ") {
            resolved.insert(r.value);
        }
    }
    if let Some(cp) = parse_unicode_scalar_cp(&cp_val) {
        let ivs_rows = rows::<ValRow>(
            db,
            &format!(
                "SELECT figure_code AS value
                 FROM search_ivd_sequences
                 WHERE publication_key = ?1 AND base_cp = {cp} AND figure_code LIKE 'MJ%'
                 LIMIT 16"
            ),
            &[publication_key],
        )
        .await?;
        for r in ivs_rows {
            resolved.insert(r.value);
        }
    }
    if resolved.is_empty() {
        resolved.insert(cp_val);
    }
    Ok(resolved.into_iter().collect())
}

pub(super) async fn query_components_characters(
    db: &D1Database,
    publication_key: &str,
    elements: &[String],
    scheme: &str,
    limit: u32,
    offset: u32,
) -> Result<SearchListResponse<ComponentCharRow>> {
    let mut groups: Vec<Vec<String>> = Vec::with_capacity(elements.len());
    for raw in elements.iter().take(8) {
        let cands = resolve_component_token(db, publication_key, scheme, raw).await?;
        if !cands.is_empty() {
            groups.push(cands);
        }
    }
    if groups.is_empty() {
        let attribution = fetch_attributions(db, publication_key, None).await?;
        return Ok(SearchListResponse {
            publication_key: publication_key.to_owned(),
            total: 0,
            count: 0,
            limit,
            offset,
            results: Vec::new(),
            attribution,
        });
    }

    let mut args: Vec<String> = vec![publication_key.to_owned(), scheme.to_owned()];
    let mut exists_clauses = Vec::with_capacity(groups.len());
    for group in &groups {
        let mut placeholders = Vec::with_capacity(group.len());
        for cand in group {
            args.push(cand.clone());
            placeholders.push(format!("?{}", args.len()));
        }
        let in_clause = placeholders.join(", ");
        exists_clauses.push(format!(
            "EXISTS (SELECT 1 FROM search_components scx
                     JOIN identifiers iex ON iex.id = scx.element_id
                     WHERE scx.publication_key = ?1 AND scx.scheme = ?2
                       AND scx.parent_id = sc.parent_id
                       AND iex.value IN ({in_clause}))"
        ));
    }

    // Seed from the first group for index selectivity, then enforce remaining groups via EXISTS.
    let first_placeholders: Vec<String> = (0..groups[0].len())
        .map(|i| format!("?{}", 3 + i))
        .collect();
    let first_in = first_placeholders.join(", ");
    let extra_where = if exists_clauses.len() > 1 {
        format!(" AND {}", exists_clauses[1..].join(" AND "))
    } else {
        String::new()
    };

    let sql = format!(
        "SELECT DISTINCT ip.namespace_key AS parent_namespace, ip.value AS parent_value,
                sc.scheme, sc.license_layer
         FROM search_components sc
         JOIN identifiers ip ON ip.id = sc.parent_id
         JOIN identifiers ie ON ie.id = sc.element_id
         WHERE sc.publication_key = ?1 AND sc.scheme = ?2
           AND ie.value IN ({first_in}){extra_where}
         ORDER BY ip.value
         LIMIT {limit} OFFSET {offset}"
    );
    let arg_refs: Vec<&str> = args.iter().map(String::as_str).collect();
    let results = rows::<ComponentCharRow>(db, &sql, &arg_refs).await?;
    let attribution = fetch_attributions(db, publication_key, None).await?;
    Ok(SearchListResponse {
        publication_key: publication_key.to_owned(),
        total: results.len() as u64,
        count: results.len(),
        limit,
        offset,
        results,
        attribution,
    })
}

pub(super) async fn fetch_claim_provenance(
    db: &D1Database,
    publication_key: &str,
    claim_id: i64,
) -> Result<Option<ClaimProvenanceResponse>> {
    let id_str = claim_id.to_string();
    let sql = "SELECT sc.id AS claim_id, sc.kind, sc.source_predicate, sc.literal_subject,
                      sc.literal_object, ss.source_key, ss.version AS source_version,
                      ss.artifact, ss.uri, ss.sha256, ss.terms, sr.locator, sr.raw_text,
                      pc.status AS publication_status, pc.review_id
               FROM source_claims sc
               JOIN source_records sr ON sr.id = sc.record_id
               JOIN source_snapshots ss ON ss.id = sr.snapshot_id
               LEFT JOIN publication_claims pc ON pc.publication_key = ?1 AND pc.claim_id = sc.id
               WHERE sc.id = ?2
               LIMIT 1";
    let mut found = rows::<ClaimProvenanceResponse>(db, sql, &[publication_key, &id_str]).await?;
    Ok(found.pop())
}

pub(super) async fn query_variant_graph(
    db: &D1Database,
    publication_key: &str,
    center_value: &str,
    max_hops: u8,
    layer: Option<LicenseLayer>,
) -> Result<GraphSubgraphResponse> {
    let lc = layer_clause("e", layer);
    let mut hop_map: BTreeMap<String, u8> = BTreeMap::new();
    let mut nodes: Vec<GraphNode> = Vec::new();
    let mut edges: Vec<GraphEdge> = Vec::new();
    let mut seen_edges: BTreeSet<(String, String, i64)> = BTreeSet::new();

    hop_map.insert(center_value.to_owned(), 0);
    let mut frontier = vec![center_value.to_owned()];

    for hop in 1..=max_hops {
        let mut next_frontier = Vec::new();
        for current in &frontier {
            let sql = format!(
                "SELECT i1.value AS from_value, i2.value AS to_value, e.kind, e.directed,
                        e.source_key, e.claim_id, e.license_layer
                 FROM search_variant_edges e
                 JOIN identifiers i1 ON i1.id = e.from_id
                 JOIN identifiers i2 ON i2.id = e.to_id
                 WHERE e.publication_key = ?1{lc}
                   AND (i1.value = ?2 OR i2.value = ?2)
                 LIMIT 60"
            );
            let adj = rows::<VariantEdgeRow>(db, &sql, &[publication_key, current]).await?;
            for e in adj {
                let key = (e.from_value.clone(), e.to_value.clone(), e.claim_id);
                if seen_edges.insert(key) {
                    edges.push(GraphEdge {
                        from: e.from_value.clone(),
                        to: e.to_value.clone(),
                        kind: e.kind,
                        directed: e.directed,
                        source_key: e.source_key,
                        claim_id: e.claim_id,
                        license_layer: e.license_layer,
                    });
                }
                for end in [e.from_value, e.to_value] {
                    if let std::collections::btree_map::Entry::Vacant(vac) = hop_map.entry(end.clone()) {
                        vac.insert(hop);
                        if hop_map.len() < 120 {
                            next_frontier.push(end);
                        }
                    }
                }
            }
        }
        if next_frontier.is_empty() {
            break;
        }
        frontier = next_frontier;
    }

    let gj_codes: Vec<String> = hop_map
        .keys()
        .filter(|val| infer_member_namespace(val) == "gj")
        .cloned()
        .collect();
    let gj_pua_map = load_gj_pua_map(db, publication_key, &gj_codes).await;

    for (val, hop) in &hop_map {
        let namespace = infer_member_namespace(val);
        let char_text = if namespace == "gj" {
            gj_pua_map
                .get(val)
                .and_then(|pua| parse_u_plus_sequence(pua))
        } else {
            parse_u_plus_sequence(val)
        };
        let label = char_text.clone().unwrap_or_else(|| val.clone());
        nodes.push(GraphNode {
            id: val.clone(),
            label,
            namespace: namespace.to_owned(),
            char_text,
            hop: *hop,
        });
    }

    let attribution = fetch_attributions(db, publication_key, layer).await?;
    Ok(GraphSubgraphResponse {
        publication_key: publication_key.to_owned(),
        center: center_value.to_owned(),
        max_hops,
        nodes,
        edges,
        attribution,
    })
}

pub(super) async fn explain_variant_path(
    db: &D1Database,
    publication_key: &str,
    from_value: &str,
    to_value: &str,
    max_hops: u8,
    layer: Option<LicenseLayer>,
) -> Result<serde_json::Value> {
    if from_value == to_value {
        return Ok(serde_json::json!({
            "publication_key": publication_key,
            "from": from_value,
            "to": to_value,
            "connected": true,
            "hops": 0,
            "path": [from_value],
            "edges": [],
        }));
    }
    let graph = query_variant_graph(db, publication_key, from_value, max_hops, layer).await?;
    let mut adj: BTreeMap<&str, Vec<&GraphEdge>> = BTreeMap::new();
    for e in &graph.edges {
        adj.entry(e.from.as_str()).or_default().push(e);
        adj.entry(e.to.as_str()).or_default().push(e);
    }
    let mut visited: BTreeSet<&str> = BTreeSet::new();
    let mut parent: BTreeMap<&str, (&str, &GraphEdge)> = BTreeMap::new();
    let mut queue: VecDeque<&str> = VecDeque::from([from_value]);
    visited.insert(from_value);
    let mut found = false;
    while let Some(curr) = queue.pop_front() {
        if curr == to_value {
            found = true;
            break;
        }
        if let Some(edges) = adj.get(curr) {
            for edge in edges {
                let next = if edge.from == curr {
                    edge.to.as_str()
                } else {
                    edge.from.as_str()
                };
                if visited.insert(next) {
                    parent.insert(next, (curr, edge));
                    queue.push_back(next);
                }
            }
        }
    }
    let (first, second) = if from_value <= to_value {
        (from_value, to_value)
    } else {
        (to_value, from_value)
    };
    let separated = count_one(
        db,
        "SELECT COUNT(*) AS n FROM variant_cluster_separations
         WHERE publication_key = ?1 AND first_value = ?2 AND second_value = ?3",
        &[publication_key, first, second],
    )
    .await?
        > 0;
    if !found {
        return Ok(serde_json::json!({
            "publication_key": publication_key,
            "from": from_value,
            "to": to_value,
            "connected": false,
            "separated": separated,
            "max_hops": max_hops,
            "path": [],
            "edges": [],
        }));
    }
    let mut path = vec![to_value.to_owned()];
    let mut path_edges = Vec::new();
    let mut curr = to_value;
    while curr != from_value {
        let (prev, edge) = parent[curr];
        path.push(prev.to_owned());
        path_edges.push(edge);
        curr = prev;
    }
    path.reverse();
    path_edges.reverse();
    Ok(serde_json::json!({
        "publication_key": publication_key,
        "from": from_value,
        "to": to_value,
        "connected": true,
        "separated": separated,
        "hops": path_edges.len(),
        "path": path,
        "edges": path_edges,
    }))
}

fn infer_member_namespace(value: &str) -> &'static str {
    if value.starts_with("GJ") && value.len() == 8 && value.as_bytes()[2..].iter().all(u8::is_ascii_digit) {
        "gj"
    } else if value.starts_with("MJ") && value.len() == 8 && value.as_bytes()[2..].iter().all(u8::is_ascii_digit) {
        "mj"
    } else {
        "unicode"
    }
}

fn parse_unicode_scalar_cp(value: &str) -> Option<u32> {
    if value.contains(' ') {
        return None;
    }
    let hex = value.strip_prefix("U+")?;
    u32::from_str_radix(hex, 16).ok()
}

pub(super) fn parse_u_plus_sequence(value: &str) -> Option<String> {
    value
        .split(' ')
        .map(|part| char::from_u32(u32::from_str_radix(part.strip_prefix("U+")?, 16).ok()?))
        .collect()
}

/// Resolves `GJ######` codes to their provisional Plane-16 PUA `U+10XXXX` string via D1
/// (chunked to stay well under D1's 100-bind-parameter limit). Degrades gracefully on error.
pub(super) async fn load_gj_pua_map(
    db: &D1Database,
    publication_key: &str,
    gj_codes: &[String],
) -> BTreeMap<String, String> {
    let mut map = BTreeMap::new();
    let mut uniq: Vec<&str> = gj_codes
        .iter()
        .map(String::as_str)
        .filter(|v| infer_member_namespace(v) == "gj")
        .collect();
    uniq.sort_unstable();
    uniq.dedup();
    #[derive(Deserialize)]
    struct GjPuaRow {
        value: String,
        pua: String,
    }
    for chunk in uniq.chunks(50) {
        let placeholders = (0..chunk.len())
            .map(|i| format!("?{}", i + 2))
            .collect::<Vec<_>>()
            .join(", ");
        let sql = format!(
            "SELECT i.value AS value, a.value AS pua
             FROM search_admin_codes a
             JOIN identifiers i ON i.id = a.identifier_id
             WHERE a.publication_key = ?1 AND a.system = 'gj_pua' AND i.value IN ({placeholders})"
        );
        let mut args: Vec<&str> = Vec::with_capacity(chunk.len() + 1);
        args.push(publication_key);
        args.extend_from_slice(chunk);
        if let Ok(found) = rows::<GjPuaRow>(db, &sql, &args).await {
            for r in found {
                map.insert(r.value, r.pua);
            }
        }
    }
    map
}

/// Loads cluster admin codes & IVD sequences from D1 (chunked to stay well under
/// D1's 100-bind-parameter limit) and builds the concentric charset Venn/Euler diagram.
/// Degrades gracefully if `0007` search tables are absent on an older D1 database.
pub(super) async fn load_charset_diagram(
    db: &D1Database,
    publication_key: &str,
    detail: &super::Detail,
) -> moji_search_core::charset_diagram::CharsetDiagram {
    use moji_search_core::charset_diagram::{DiagramInput, IvdInput, MemberInput, build_diagram};

    let mut member_values: Vec<String> = detail.cluster.clone();
    if !member_values.iter().any(|v| v == &detail.identifier.value) {
        member_values.push(detail.identifier.value.clone());
    }

    let mut admin_by_val: BTreeMap<String, BTreeMap<String, Vec<String>>> = BTreeMap::new();
    #[derive(Deserialize)]
    struct MemberAdminRow {
        value: String,
        system: String,
        code: String,
    }
    for chunk in member_values.chunks(50) {
        let placeholders = (0..chunk.len())
            .map(|i| format!("?{}", i + 2))
            .collect::<Vec<_>>()
            .join(", ");
        let sql = format!(
            "SELECT i.value AS value, a.system AS system, a.value AS code
             FROM search_admin_codes a
             JOIN identifiers i ON i.id = a.identifier_id
             WHERE a.publication_key = ?1 AND i.value IN ({placeholders})
             ORDER BY a.system, a.value"
        );
        let mut args: Vec<&str> = Vec::with_capacity(chunk.len() + 1);
        args.push(publication_key);
        for v in chunk {
            args.push(v.as_str());
        }
        if let Ok(found) = rows::<MemberAdminRow>(db, &sql, &args).await {
            for r in found {
                admin_by_val
                    .entry(r.value)
                    .or_default()
                    .entry(r.system)
                    .or_default()
                    .push(r.code);
            }
        }
    }

    let members: Vec<MemberInput> = member_values
        .iter()
        .map(|val| MemberInput {
            namespace: infer_member_namespace(val).to_owned(),
            value: val.clone(),
            codepoint: parse_unicode_scalar_cp(val),
            admin_codes: admin_by_val.remove(val).unwrap_or_default(),
        })
        .collect();

    let scalar_cps: Vec<u32> = members.iter().filter_map(|m| m.codepoint).collect();
    let mut ivd_sequences: Vec<IvdInput> = Vec::new();
    #[derive(Deserialize)]
    struct IvdLookupRow {
        base_cp: u32,
        vs_cp: u32,
        collection: String,
        figure_code: String,
        identifier_id: Option<i64>,
    }
    let mut ivs_ids: Vec<String> = Vec::new();
    let mut ivd_id_by_idx: Vec<Option<i64>> = Vec::new();
    for chunk in scalar_cps.chunks(50) {
        let in_list = chunk
            .iter()
            .map(u32::to_string)
            .collect::<Vec<_>>()
            .join(", ");
        let sql = format!(
            "SELECT base_cp, vs_cp, collection, figure_code, identifier_id
             FROM search_ivd_sequences
             WHERE publication_key = ?1 AND base_cp IN ({in_list})
             ORDER BY base_cp, vs_cp, collection"
        );
        if let Ok(found) = rows::<IvdLookupRow>(db, &sql, &[publication_key]).await {
            for r in found {
                if let Some(id) = r.identifier_id {
                    ivs_ids.push(id.to_string());
                }
                ivd_id_by_idx.push(r.identifier_id);
                ivd_sequences.push(IvdInput {
                    base_cp: r.base_cp,
                    vs_cp: r.vs_cp,
                    collection: r.collection,
                    figure_code: r.figure_code,
                    ivs_admin_codes: BTreeMap::new(),
                });
            }
        }
    }

    if !ivs_ids.is_empty() {
        #[derive(Deserialize)]
        struct IvsAdminLookupRow {
            ivs_identifier_id: i64,
            system: String,
            value: String,
        }
        let mut ivs_admin_map: BTreeMap<i64, BTreeMap<String, Vec<String>>> = BTreeMap::new();
        ivs_ids.sort();
        ivs_ids.dedup();
        for chunk in ivs_ids.chunks(50) {
            let in_list = chunk.join(", ");
            let sql = format!(
                "SELECT ivs_identifier_id, system, value
                 FROM search_ivs_admin_codes
                 WHERE publication_key = ?1 AND ivs_identifier_id IN ({in_list})
                 ORDER BY system, value"
            );
            if let Ok(found) = rows::<IvsAdminLookupRow>(db, &sql, &[publication_key]).await {
                for r in found {
                    ivs_admin_map
                        .entry(r.ivs_identifier_id)
                        .or_default()
                        .entry(r.system)
                        .or_default()
                        .push(r.value);
                }
            }
        }
        for (ivd, id_opt) in ivd_sequences.iter_mut().zip(ivd_id_by_idx) {
            if let Some(id) = id_opt
                && let Some(codes) = ivs_admin_map.get(&id)
            {
                ivd.ivs_admin_codes = codes.clone();
            }
        }
    }

    build_diagram(&DiagramInput {
        current_namespace: detail.identifier.namespace.to_owned(),
        current_value: detail.identifier.value.clone(),
        members,
        ivd_sequences,
    })
}
