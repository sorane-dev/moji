#[cfg(all(target_arch = "wasm32", not(feature = "editorial-preview")))]
use std::cell::RefCell;
use std::collections::{BTreeMap, BTreeSet, VecDeque};

use moji_search_core::api::{
    AdminCodeRow, CharacterDetailResponse, CharacterSummary, ClaimProvenanceResponse,
    CodemapBlockRow, ComponentCharRow, ComponentElementRow, ConfusableRow, DictRefRow, GraphEdge,
    GraphNode, GraphSubgraphResponse, HansHantRow, HentaiganaRow, IdsRow, IvdCollectionRow, IvsRow,
    MeaningRow, PublicationDiffResponse, PublicTableInfo, RadicalRow, RadicalSummaryRow,
    ReadingRow, RelationRow, SearchListResponse, ShrinkmapLookupResponse, ShrinkmapRow,
    StatsResponse, SuggestItem, SuggestResponse, TextCheckItem, TextCheckResponse,
    TextCheckSubstitute, TextCheckSummary, TextCheckVariantGroup, VariantEdgeRow,
};
use moji_search_core::charset::{
    BIT_JINMEI, BIT_JISX0213, BIT_JOYO, charset_mask, parse_charset_values,
};
use moji_search_core::detect::{
    DetectedQuery, detect_query, format_codepoint, format_ivs, normalize_kana, split_text_tokens,
};
use moji_search_core::license::{Attribution, LicenseLayer};
use moji_search_core::radicals::{KANGXI_RADICALS, find_radical, search_radicals};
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

#[cfg(all(target_arch = "wasm32", not(feature = "editorial-preview")))]
const ATTRIBUTIONS_CACHE_TTL_MS: u64 = 60_000;
#[cfg(all(target_arch = "wasm32", not(feature = "editorial-preview")))]
const STATIC_AGG_CACHE_TTL_MS: u64 = 600_000;

#[cfg(all(target_arch = "wasm32", not(feature = "editorial-preview")))]
thread_local! {
    static ATTRIBUTIONS_CACHE: RefCell<BTreeMap<(String, Option<&'static str>), (u64, Vec<Attribution>)>> =
        const { RefCell::new(BTreeMap::new()) };
    static STATS_CACHE: RefCell<BTreeMap<(String, Option<&'static str>), (u64, StatsResponse)>> =
        const { RefCell::new(BTreeMap::new()) };
    static CODEMAP_COVERAGE_CACHE: RefCell<BTreeMap<String, (u64, Vec<CodemapBlockRow>)>> =
        const { RefCell::new(BTreeMap::new()) };
    static PUBLIC_TABLES_CACHE: RefCell<Option<(u64, Vec<PublicTableInfo>)>> =
        const { RefCell::new(None) };
}

pub(super) async fn fetch_attributions(
    db: &D1Database,
    publication_key: &str,
    layer: Option<LicenseLayer>,
) -> Result<Vec<Attribution>> {
    #[cfg(all(target_arch = "wasm32", not(feature = "editorial-preview")))]
    {
        let now = worker::Date::now().as_millis();
        let cache_key = (publication_key.to_owned(), layer.map(LicenseLayer::as_str));
        if let Some(cached) = ATTRIBUTIONS_CACHE.with(|cache| {
            cache
                .borrow()
                .get(&cache_key)
                .filter(|(ts, _)| now.saturating_sub(*ts) < ATTRIBUTIONS_CACHE_TTL_MS)
                .map(|(_, data)| data.clone())
        }) {
            return Ok(cached);
        }
        let sql = format!(
            "SELECT source_key, source_version, terms, attribution_text, landing_url, license_layer
             FROM search_publication_attributions AS a
             WHERE a.publication_key = ?1{}
             ORDER BY a.license_layer, a.source_key",
            layer_clause("a", layer)
        );
        let data = rows::<Attribution>(db, &sql, &[publication_key]).await?;
        ATTRIBUTIONS_CACHE.with(|cache| {
            cache.borrow_mut().insert(cache_key, (now, data.clone()));
        });
        return Ok(data);
    }

    #[cfg(not(all(target_arch = "wasm32", not(feature = "editorial-preview"))))]
    {
        let sql = format!(
            "SELECT source_key, source_version, terms, attribution_text, landing_url, license_layer
             FROM search_publication_attributions AS a
             WHERE a.publication_key = ?1{}
             ORDER BY a.license_layer, a.source_key",
            layer_clause("a", layer)
        );
        rows(db, &sql, &[publication_key]).await
    }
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

async fn fetch_variant_edges_for_id(
    db: &D1Database,
    publication_key: &str,
    id: &Identifier,
    layer: Option<LicenseLayer>,
) -> Result<Vec<VariantEdgeRow>> {
    let lc_e = layer_clause("e", layer);
    let sql = format!(
        "WITH target AS (
             SELECT id FROM identifiers WHERE namespace_key = ?2 AND value = ?3
         )
         SELECT from_value, to_value, kind, directed, source_key, claim_id, license_layer
         FROM (
             SELECT i1.value AS from_value, i2.value AS to_value, e.kind, e.directed,
                    e.source_key, e.claim_id, e.license_layer
             FROM search_variant_edges e
             JOIN target t ON e.from_id = t.id
             JOIN identifiers i1 ON i1.id = e.from_id
             JOIN identifiers i2 ON i2.id = e.to_id
             WHERE e.publication_key = ?1{lc_e}
             UNION ALL
             SELECT i1.value AS from_value, i2.value AS to_value, e.kind, e.directed,
                    e.source_key, e.claim_id, e.license_layer
             FROM search_variant_edges e
             JOIN target t ON e.to_id = t.id
             JOIN identifiers i1 ON i1.id = e.from_id
             JOIN identifiers i2 ON i2.id = e.to_id
             WHERE e.publication_key = ?1{lc_e} AND e.from_id <> t.id
         )
         ORDER BY kind, from_value, to_value"
    );
    rows::<VariantEdgeRow>(db, &sql, &[publication_key, id.namespace, &id.value]).await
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
             FROM identifiers i
             CROSS JOIN search_meanings m ON m.identifier_id = i.id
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
             FROM identifiers i
             CROSS JOIN search_admin_codes a ON a.identifier_id = i.id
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
             FROM identifiers i
             CROSS JOIN search_dict_refs d ON d.identifier_id = i.id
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
                 WHERE s.publication_key = ?1 AND s.scheme IN ('gj', 'mj', 'tk') AND s.figure_code = ?2{lc_sh}
                 ORDER BY CASE s.scheme WHEN 'gj' THEN 0 WHEN 'mj' THEN 1 ELSE 2 END, s.figure_code"
            ),
            &[publication_key, &id.value],
        )
        .await?
    } else {
        let mut fig_codes: Vec<String> = admin_codes
            .iter()
            .filter(|a| matches!(a.system.as_str(), "mj" | "gj"))
            .map(|a| a.value.clone())
            .collect::<BTreeSet<_>>()
            .into_iter()
            .take(32)
            .collect();
        if fig_codes.is_empty() && id.namespace == "unicode" && id.value.contains(' ') {
            // For IVS sequences, check IVD figure code mapping for forward shrinkmaps
            let mut parts = id.value.split(' ');
            if let (Some(b), Some(v)) = (parts.next(), parts.next())
                && let (Some(b_cp), Some(v_cp)) = (parse_unicode_scalar_cp(b), parse_unicode_scalar_cp(v))
            {
                #[derive(Deserialize)]
                struct FigOnly {
                    figure_code: String,
                }
                let ivd_figs = rows::<FigOnly>(
                    db,
                    &format!(
                        "SELECT figure_code FROM search_ivd_sequences
                         WHERE publication_key = ?1 AND base_cp = {b_cp} AND vs_cp = {v_cp}
                         LIMIT 8"
                    ),
                    &[publication_key],
                )
                .await?;
                fig_codes = ivd_figs.into_iter().map(|r| r.figure_code).collect();
            }
        }
        if fig_codes.is_empty() {
            Vec::new()
        } else {
            let placeholders = (0..fig_codes.len())
                .map(|i| format!("?{}", i + 2))
                .collect::<Vec<_>>()
                .join(", ");
            let mut args: Vec<&str> = Vec::with_capacity(fig_codes.len() + 1);
            args.push(publication_key);
            for f in &fig_codes {
                args.push(f.as_str());
            }
            rows::<ShrinkmapRow>(
                db,
                &format!(
                    "SELECT s.scheme, s.figure_code, s.jisx0213_kuten, s.ucs_codepoint, s.remark, s.license_layer
                     FROM search_shrinkmaps s
                     WHERE s.publication_key = ?1 AND s.scheme IN ('gj', 'mj', 'tk') AND s.figure_code IN ({placeholders}){lc_sh}
                     ORDER BY CASE s.scheme WHEN 'gj' THEN 0 WHEN 'mj' THEN 1 ELSE 2 END, s.figure_code"
                ),
                &args,
            )
            .await?
        }
    };

    let (reverse_shrinkmaps, reverse_shrinkmap_total) = if id.namespace == "unicode"
        && let Some(cp) = summary.as_ref().and_then(|s| s.codepoint)
    {
        let total = count_one(
            db,
            &format!(
                "SELECT COUNT(*) AS n FROM search_shrinkmaps s
                 WHERE s.publication_key = ?1 AND s.ucs_codepoint = {cp}{lc_sh}"
            ),
            &[publication_key],
        )
        .await?;
        let items = if total > 0 {
            rows::<ShrinkmapRow>(
                db,
                &format!(
                    "SELECT s.scheme, s.figure_code, s.jisx0213_kuten, s.ucs_codepoint, s.remark, s.license_layer
                     FROM search_shrinkmaps s
                     WHERE s.publication_key = ?1 AND s.ucs_codepoint = {cp}{lc_sh}
                     ORDER BY CASE s.scheme WHEN 'gj' THEN 0 WHEN 'mj' THEN 1 ELSE 2 END, s.figure_code
                     LIMIT 40"
                ),
                &[publication_key],
            )
            .await?
        } else {
            Vec::new()
        };
        (items, total)
    } else {
        (Vec::new(), 0)
    };

    let variant_edges = fetch_variant_edges_for_id(db, publication_key, id, layer).await?;

    let block_name = if let Some(cp) = summary.as_ref().and_then(|s| s.codepoint) {
        #[derive(Deserialize)]
        struct BlockNameRow {
            block_name: String,
            end_cp: i64,
        }
        rows::<BlockNameRow>(
            db,
            &format!(
                "SELECT block_name, end_cp FROM search_unicode_blocks
                 WHERE publication_key = ?1 AND start_cp <= {cp}
                 ORDER BY start_cp DESC
                 LIMIT 1"
            ),
            &[publication_key],
        )
        .await?
        .pop()
        .filter(|r| r.end_cp >= i64::from(cp))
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

    #[derive(Deserialize)]
    struct IdsStrRow {
        ids_string: String,
    }
    let lc_ids = layer_clause("s", layer);
    let ids_strings: Vec<String> = rows::<IdsStrRow>(
        db,
        &format!(
            "SELECT s.ids_string
             FROM search_ids s
             JOIN identifiers i ON i.id = s.identifier_id
             WHERE s.publication_key = ?1 AND i.namespace_key = ?2 AND i.value = ?3{lc_ids}
             ORDER BY s.ids_string
             LIMIT 12"
        ),
        &[publication_key, id.namespace, &id.value],
    )
    .await?
    .into_iter()
    .map(|r| r.ids_string)
    .collect();

    // Fetch component elements for MJ figure or Unicode character (via its MJ admin_codes)
    let parent_mj_codes: Vec<String> = if id.namespace == "mj" {
        vec![id.value.clone()]
    } else if id.namespace == "unicode" {
        admin_codes
            .iter()
            .filter(|a| a.system == "mj" && a.value.starts_with("MJ"))
            .map(|a| a.value.clone())
            .collect::<BTreeSet<_>>()
            .into_iter()
            .take(6)
            .collect()
    } else {
        Vec::new()
    };
    let mut components: Vec<ComponentElementRow> = Vec::new();
    if !parent_mj_codes.is_empty() {
        #[derive(Deserialize)]
        struct IdOnly {
            id: i64,
        }
        let ph = (0..parent_mj_codes.len())
            .map(|i| format!("?{}", i + 1))
            .collect::<Vec<_>>()
            .join(", ");
        let id_args: Vec<&str> = parent_mj_codes.iter().map(String::as_str).collect();
        let parent_ids: Vec<i64> = rows::<IdOnly>(
            db,
            &format!(
                "SELECT id FROM identifiers WHERE namespace_key = 'mj' AND value IN ({ph})"
            ),
            &id_args,
        )
        .await?
        .into_iter()
        .map(|r| r.id)
        .collect();
        if !parent_ids.is_empty() {
            #[derive(Deserialize)]
            struct RawCompElem {
                element_value: String,
                scheme: String,
                license_layer: String,
            }
            let lc_sc = layer_clause("sc", layer);
            let id_list = parent_ids
                .iter()
                .map(i64::to_string)
                .collect::<Vec<_>>()
                .join(", ");
            let raw_elems = rows::<RawCompElem>(
                db,
                &format!(
                    "SELECT DISTINCT ie.value AS element_value, sc.scheme, sc.license_layer
                     FROM search_components sc
                     JOIN identifiers ie ON ie.id = sc.element_id
                     WHERE sc.publication_key = ?1 AND sc.parent_id IN ({id_list}){lc_sc}
                     ORDER BY sc.scheme, ie.value
                     LIMIT 40"
                ),
                &[publication_key],
            )
            .await?;
            let elem_codes: Vec<String> = raw_elems
                .iter()
                .filter(|e| e.element_value.starts_with("MJ"))
                .map(|e| e.element_value.clone())
                .collect();
            let resolved_map =
                resolve_mj_figures_to_unicode(db, publication_key, &elem_codes).await?;
            for e in raw_elems {
                let (unicode_value, char_text) = resolved_map
                    .get(&e.element_value)
                    .map(|(u, ch)| (Some(u.clone()), Some(ch.clone())))
                    .unwrap_or((None, None));
                components.push(ComponentElementRow {
                    element_value: e.element_value,
                    scheme: e.scheme,
                    unicode_value,
                    char_text,
                    license_layer: e.license_layer,
                });
            }
        }
    }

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
        reverse_shrinkmaps,
        reverse_shrinkmap_total,
        ids_strings,
        components,
        hans_hant,
        confusables,
        stroke_sequence,
        relations: rel_rows,
        cluster,
        variant_edges,
        attribution,
    })
}

/// Batch-resolves MJ figure codes (`MJxxxxxx`) to `(unicode_value, char_text)` using
/// `search_admin_codes` (base Unicode scalar) with `search_ivd_sequences` (IVS) fallback.
async fn resolve_mj_figures_to_unicode(
    db: &D1Database,
    publication_key: &str,
    figures: &[String],
) -> Result<BTreeMap<String, (String, String)>> {
    let unique: Vec<String> = figures
        .iter()
        .filter(|f| f.starts_with("MJ"))
        .cloned()
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect();
    let mut resolved: BTreeMap<String, (String, String)> = BTreeMap::new();
    if unique.is_empty() {
        return Ok(resolved);
    }

    #[derive(Deserialize)]
    struct MjCharRow {
        figure: String,
        ident: String,
        char_text: Option<String>,
    }
    for chunk in unique.chunks(40) {
        let placeholders = (0..chunk.len())
            .map(|i| format!("?{}", i + 2))
            .collect::<Vec<_>>()
            .join(", ");
        let mut args: Vec<&str> = Vec::with_capacity(chunk.len() + 1);
        args.push(publication_key);
        for f in chunk {
            args.push(f.as_str());
        }
        let sql = format!(
            "SELECT a.value AS figure, i.value AS ident, c.char_text
             FROM search_admin_codes a
             JOIN identifiers i ON i.id = a.identifier_id
             LEFT JOIN search_characters c
               ON c.publication_key = a.publication_key AND c.identifier_id = a.identifier_id
             WHERE a.publication_key = ?1 AND a.system = 'mj' AND i.namespace_key = 'unicode'
               AND a.value IN ({placeholders})
             ORDER BY c.jis_level, c.codepoint"
        );
        for r in rows::<MjCharRow>(db, &sql, &args).await? {
            if resolved.contains_key(&r.figure) {
                continue;
            }
            let ch = r.char_text.or_else(|| parse_u_plus_sequence(&r.ident));
            if let Some(text) = ch {
                resolved.insert(r.figure, (r.ident, text));
            }
        }
    }

    let missing: Vec<String> = unique
        .into_iter()
        .filter(|f| !resolved.contains_key(f))
        .collect();
    #[derive(Deserialize)]
    struct MjIvdRow {
        figure_code: String,
        base_cp: u32,
        vs_cp: u32,
    }
    for chunk in missing.chunks(40) {
        let placeholders = (0..chunk.len())
            .map(|i| format!("?{}", i + 2))
            .collect::<Vec<_>>()
            .join(", ");
        let mut args: Vec<&str> = Vec::with_capacity(chunk.len() + 1);
        args.push(publication_key);
        for f in chunk {
            args.push(f.as_str());
        }
        let sql = format!(
            "SELECT figure_code, base_cp, vs_cp
             FROM search_ivd_sequences
             WHERE publication_key = ?1 AND figure_code IN ({placeholders})
             ORDER BY base_cp, vs_cp"
        );
        for r in rows::<MjIvdRow>(db, &sql, &args).await? {
            if resolved.contains_key(&r.figure_code) {
                continue;
            }
            if let (Some(b), Some(v)) = (char::from_u32(r.base_cp), char::from_u32(r.vs_cp)) {
                let mut text = String::new();
                text.push(b);
                text.push(v);
                let ident = format!("U+{:04X} U+{:04X}", r.base_cp, r.vs_cp);
                resolved.insert(r.figure_code, (ident, text));
            }
        }
    }

    Ok(resolved)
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
    let trimmed = query.trim();
    let pattern = format!("%{}%", trimmed.to_ascii_lowercase());
    let mask_clause = if mask > 0 {
        format!(" AND (c.charset_mask & {mask}) <> 0")
    } else {
        String::new()
    };
    let (total, results) = if trimmed.chars().count() >= 3 {
        let fts_query = format!("\"{}\"", trimmed.replace('"', "\"\""));
        let fts_count_sql = format!(
            "SELECT COUNT(DISTINCT m.identifier_id) AS n
             FROM search_meanings_fts fts
             JOIN search_meanings m ON m.rowid = fts.rowid
             JOIN search_characters c ON c.publication_key = m.publication_key AND c.identifier_id = m.identifier_id
             WHERE search_meanings_fts MATCH ?2
               AND m.publication_key = ?1
               AND lower(m.meaning_text) LIKE ?3{mask_clause}"
        );
        let fts_sql = format!(
            "SELECT i.value AS identifier_value, i.namespace_key AS namespace,
                    c.codepoint, c.hex, c.char_text, c.radical_id, c.stroke_count,
                    c.freq_score, c.charset_mask, c.jis_level, c.license_layer,
                    m.meaning_text AS matched_meaning
             FROM search_meanings_fts fts
             JOIN search_meanings m ON m.rowid = fts.rowid
             JOIN search_characters c ON c.publication_key = m.publication_key AND c.identifier_id = m.identifier_id
             JOIN identifiers i ON i.id = c.identifier_id
             WHERE search_meanings_fts MATCH ?2
               AND m.publication_key = ?1
               AND lower(m.meaning_text) LIKE ?3{mask_clause}
             GROUP BY c.identifier_id
             ORDER BY c.jis_level, c.freq_score DESC, c.codepoint
             LIMIT {limit} OFFSET {offset}"
        );
        if let Ok(r) = rows::<CharacterSummary>(db, &fts_sql, &[publication_key, &fts_query, &pattern]).await {
            let t = if offset == 0 && r.len() < limit as usize {
                r.len() as u64
            } else {
                count_one(db, &fts_count_sql, &[publication_key, &fts_query, &pattern]).await?
            };
            (t, r)
        } else {
            let count_sql = format!(
                "SELECT COUNT(DISTINCT m.identifier_id) AS n
                 FROM search_meanings m
                 JOIN search_characters c ON c.publication_key = m.publication_key AND c.identifier_id = m.identifier_id
                 WHERE m.publication_key = ?1 AND lower(m.meaning_text) LIKE ?2{mask_clause}"
            );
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
            let r = rows::<CharacterSummary>(db, &sql, &[publication_key, &pattern]).await?;
            let t = if offset == 0 && r.len() < limit as usize {
                r.len() as u64
            } else {
                count_one(db, &count_sql, &[publication_key, &pattern]).await?
            };
            (t, r)
        }
    } else {
        let count_sql = format!(
            "SELECT COUNT(DISTINCT m.identifier_id) AS n
             FROM search_meanings m
             JOIN search_characters c ON c.publication_key = m.publication_key AND c.identifier_id = m.identifier_id
             WHERE m.publication_key = ?1 AND lower(m.meaning_text) LIKE ?2{mask_clause}"
        );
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
        let r = rows::<CharacterSummary>(db, &sql, &[publication_key, &pattern]).await?;
        let t = if offset == 0 && r.len() < limit as usize {
            r.len() as u64
        } else {
            count_one(db, &count_sql, &[publication_key, &pattern]).await?
        };
        (t, r)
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
        #[cfg(all(target_arch = "wasm32", not(feature = "editorial-preview")))]
        {
            let now = worker::Date::now().as_millis();
            let cache_key = (pub_key.to_owned(), layer.map(LicenseLayer::as_str));
            if let Some(cached) = STATS_CACHE.with(|cache| {
                cache
                    .borrow()
                    .get(&cache_key)
                    .filter(|(ts, _)| now.saturating_sub(*ts) < STATIC_AGG_CACHE_TTL_MS)
                    .map(|(_, data)| data.clone())
            }) {
                return Ok(Some(prevent_indexing(Response::from_json(&cached)?)?));
            }
        }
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
        #[cfg(all(target_arch = "wasm32", not(feature = "editorial-preview")))]
        {
            let now = worker::Date::now().as_millis();
            let cache_key = (pub_key.to_owned(), layer.map(LicenseLayer::as_str));
            STATS_CACHE.with(|cache| {
                cache.borrow_mut().insert(cache_key, (now, stats.clone()));
            });
        }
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

    if path == "/api/v1/check" {
        let Some(text) = param(url, "text").filter(|v| !v.is_empty()) else {
            return Ok(Some(prevent_indexing(Response::error("Query parameter \"text\" is required", 400)?)?));
        };
        let profile = param(url, "profile").unwrap_or_default();
        let res = check_text(db, pub_key, &text, layer, &profile).await?;
        return Ok(Some(prevent_indexing(Response::from_json(&res)?)?));
    }

    if path == "/api/v1/suggest" {
        let q = param(url, "q").unwrap_or_default();
        let limit = clamp_u32(param(url, "limit"), 10, 1, 20);
        let res = query_suggest(db, pub_key, &q, limit).await?;
        return Ok(Some(prevent_indexing(Response::from_json(&res)?)?));
    }

    if path == "/api/v1/search/stroke" {
        let mask = match parse_charset_mask(url) {
            Ok(m) => m,
            Err(e) => return Ok(Some(prevent_indexing(Response::error(e, 400)?)?)),
        };
        let limit = clamp_u32(param(url, "limit"), 200, 1, MAX_LIMIT);
        let offset = clamp_u32(param(url, "offset"), 0, 0, MAX_OFFSET);
        if let (Some(min_s), Some(max_s)) = (
            param(url, "min").and_then(|v| v.parse::<u8>().ok()).filter(|&n| (1..=64).contains(&n)),
            param(url, "max").and_then(|v| v.parse::<u8>().ok()).filter(|&n| (1..=64).contains(&n)),
        ) {
            if min_s > max_s {
                return Ok(Some(prevent_indexing(Response::error("\"min\" must be <= \"max\"", 400)?)?));
            }
            let res = query_stroke_range_list(db, pub_key, min_s, max_s, mask, limit, offset).await?;
            return Ok(Some(prevent_indexing(Response::from_json(&res)?)?));
        }
        let Some(count) = param(url, "count").and_then(|v| v.parse::<u8>().ok()).filter(|&n| (1..=64).contains(&n)) else {
            return Ok(Some(prevent_indexing(Response::error("Query parameter \"count\" (1-64) or \"min\"/\"max\" is required", 400)?)?));
        };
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
        let res = if let Some(stroke) = param(url, "stroke")
            .and_then(|v| v.parse::<u8>().ok())
            .filter(|&n| n <= 64)
        {
            let is_residual = matches!(
                param(url, "residual").as_deref(),
                Some("1" | "true" | "yes")
            );
            query_radical_stroke_list(db, pub_key, rad, stroke, is_residual, mask, limit, offset)
                .await?
        } else {
            query_radical_list(db, pub_key, rad, mask, limit, offset).await?
        };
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
            let edges = fetch_variant_edges_for_id(db, pub_key, &id, layer).await?;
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

    if path == "/api/v1/radicals" {
        let stroke = param(url, "stroke")
            .and_then(|v| v.parse::<u8>().ok())
            .filter(|&n| (1..=17).contains(&n));
        let mask = match parse_charset_mask(url) {
            Ok(m) => m,
            Err(e) => return Ok(Some(prevent_indexing(Response::error(e, 400)?)?)),
        };
        let results = query_radicals_summary(db, pub_key, stroke, mask).await?;
        return Ok(Some(prevent_indexing(Response::from_json(&serde_json::json!({
            "publication_key": pub_key,
            "count": results.len(),
            "results": results,
        }))?)?));
    }

    if path == "/api/v1/codemap/coverage" {
        let blocks = query_codemap_coverage(db, pub_key).await?;
        return Ok(Some(prevent_indexing(Response::from_json(&serde_json::json!({
            "publication_key": pub_key,
            "blocks": blocks,
        }))?)?));
    }

    if let Some(block_s) = path.strip_prefix("/api/v1/codemap/blocks/") {
        let Ok(block_id) = block_s.parse::<i64>() else {
            return Ok(Some(prevent_indexing(Response::error("Invalid block ID", 400)?)?));
        };
        let mask = match parse_charset_mask(url) {
            Ok(m) => m,
            Err(e) => return Ok(Some(prevent_indexing(Response::error(e, 400)?)?)),
        };
        let limit = clamp_u32(param(url, "limit"), 100, 1, MAX_LIMIT);
        let offset = clamp_u32(param(url, "offset"), 0, 0, MAX_OFFSET);
        return match query_codemap_block_chars(db, pub_key, block_id, mask, limit, offset).await? {
            Some((block, list)) => Ok(Some(prevent_indexing(Response::from_json(&serde_json::json!({
                "publication_key": pub_key,
                "block": block,
                "total": list.total,
                "count": list.count,
                "limit": list.limit,
                "offset": list.offset,
                "results": list.results,
                "attribution": list.attribution,
            }))?)?)),
            None => Ok(Some(prevent_indexing(Response::error("Unicode block not found", 404)?)?)),
        };
    }

    if path == "/api/v1/diff" {
        let Some(q) = param(url, "q").filter(|v| !v.trim().is_empty()) else {
            return Ok(Some(prevent_indexing(Response::error("Query parameter \"q\" is required", 400)?)?));
        };
        let from_ver = param(url, "from").filter(|v| !v.trim().is_empty());
        let to_ver = param(url, "to").filter(|v| !v.trim().is_empty());
        return match query_publication_diff(
            db,
            versions,
            selected,
            &q,
            from_ver.as_deref(),
            to_ver.as_deref(),
        )
        .await?
        {
            Ok(diff) => Ok(Some(prevent_indexing(Response::from_json(&diff)?)?)),
            Err(msg) => Ok(Some(prevent_indexing(Response::error(msg, 400)?)?)),
        };
    }

    if let Some(raw_id) = path.strip_prefix("/api/v1/shrinkmaps/") {
        let Ok(decoded) = percent_encoding::percent_decode_str(raw_id).decode_utf8() else {
            return Ok(Some(prevent_indexing(Response::error("Invalid identifier", 400)?)?));
        };
        let Some(id) = identifier(&decoded, None) else {
            return Ok(Some(prevent_indexing(Response::error("Invalid identifier", 400)?)?));
        };
        let limit = clamp_u32(param(url, "limit"), 100, 1, MAX_LIMIT);
        let res = query_shrinkmaps_for_id(db, pub_key, &id, layer, limit).await?;
        return Ok(Some(prevent_indexing(Response::from_json(&res)?)?));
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
    #[cfg(all(target_arch = "wasm32", not(feature = "editorial-preview")))]
    {
        let now = worker::Date::now().as_millis();
        if let Some(cached) = CODEMAP_COVERAGE_CACHE.with(|cache| {
            cache
                .borrow()
                .get(publication_key)
                .filter(|(ts, _)| now.saturating_sub(*ts) < STATIC_AGG_CACHE_TTL_MS)
                .map(|(_, data)| data.clone())
        }) {
            return Ok(cached);
        }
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
        let data = rows::<CodemapBlockRow>(db, sql, &[publication_key]).await?;
        CODEMAP_COVERAGE_CACHE.with(|cache| {
            cache.borrow_mut().insert(publication_key.to_owned(), (now, data.clone()));
        });
        return Ok(data);
    }

    #[cfg(not(all(target_arch = "wasm32", not(feature = "editorial-preview"))))]
    {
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
}

pub(super) async fn query_public_tables(db: &D1Database) -> Result<Vec<PublicTableInfo>> {
    #[cfg(all(target_arch = "wasm32", not(feature = "editorial-preview")))]
    {
        let now = worker::Date::now().as_millis();
        if let Some(cached) = PUBLIC_TABLES_CACHE.with(|cache| {
            cache
                .borrow()
                .as_ref()
                .filter(|(ts, _)| now.saturating_sub(*ts) < STATIC_AGG_CACHE_TTL_MS)
                .map(|(_, data)| data.clone())
        }) {
            return Ok(cached);
        }
        let mut out = Vec::with_capacity(PUBLIC_SEARCH_TABLES.len());
        for &table in PUBLIC_SEARCH_TABLES {
            let sql = format!("SELECT COUNT(*) AS n FROM {table}");
            let n = count_one(db, &sql, &[]).await.unwrap_or(0);
            out.push(PublicTableInfo {
                name: table.to_owned(),
                row_count: n,
            });
        }
        PUBLIC_TABLES_CACHE.with(|cache| {
            *cache.borrow_mut() = Some((now, out.clone()));
        });
        return Ok(out);
    }

    #[cfg(not(all(target_arch = "wasm32", not(feature = "editorial-preview"))))]
    {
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
    if q.is_empty() {
        let attribution = fetch_attributions(db, publication_key, None).await?;
        return Ok(SearchListResponse {
            publication_key: publication_key.to_owned(),
            total: 0,
            count: 0,
            limit,
            offset: 0,
            results: Vec::new(),
            attribution,
        });
    }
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

    // Batch-resolve all candidate element values to integer identifiers.id for covering-index seeks.
    let all_vals: Vec<String> = groups
        .iter()
        .flat_map(|g| g.iter().cloned())
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect();
    #[derive(Deserialize)]
    struct IdValRow {
        id: i64,
        value: String,
    }
    let mut ids_by_val: BTreeMap<String, Vec<i64>> = BTreeMap::new();
    for chunk in all_vals.chunks(40) {
        let ph = (0..chunk.len())
            .map(|i| format!("?{}", i + 1))
            .collect::<Vec<_>>()
            .join(", ");
        let id_args: Vec<&str> = chunk.iter().map(String::as_str).collect();
        let sql = format!("SELECT id, value FROM identifiers WHERE value IN ({ph})");
        for r in rows::<IdValRow>(db, &sql, &id_args).await? {
            ids_by_val.entry(r.value).or_default().push(r.id);
        }
    }

    let mut id_groups: Vec<Vec<i64>> = Vec::with_capacity(groups.len());
    for group in &groups {
        let g_ids: Vec<i64> = group
            .iter()
            .filter_map(|v| ids_by_val.get(v))
            .flat_map(|ids| ids.iter().copied())
            .collect::<BTreeSet<_>>()
            .into_iter()
            .collect();
        if g_ids.is_empty() {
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
        id_groups.push(g_ids);
    }

    // Covering-index INTERSECT on search_components_reverse (publication_key, element_id, scheme, parent_id).
    let selects: Vec<String> = id_groups
        .iter()
        .map(|g| {
            let list = g.iter().map(i64::to_string).collect::<Vec<_>>().join(", ");
            format!(
                "SELECT parent_id FROM search_components
                 WHERE publication_key = ?1 AND scheme = ?2 AND element_id IN ({list})"
            )
        })
        .collect();
    let intersect_sql = format!(
        "SELECT parent_id FROM ({}) ORDER BY parent_id LIMIT {limit} OFFSET {offset}",
        selects.join(" INTERSECT ")
    );
    #[derive(Deserialize)]
    struct ParentIdRow {
        parent_id: i64,
    }
    let parent_ids: Vec<i64> = rows::<ParentIdRow>(db, &intersect_sql, &[publication_key, scheme])
        .await?
        .into_iter()
        .map(|r| r.parent_id)
        .collect();

    let mut results: Vec<ComponentCharRow> = Vec::with_capacity(parent_ids.len());
    if !parent_ids.is_empty() {
        #[derive(Deserialize)]
        struct ParentMetaRow {
            parent_namespace: String,
            parent_value: String,
        }
        let pid_list = parent_ids
            .iter()
            .map(i64::to_string)
            .collect::<Vec<_>>()
            .join(", ");
        let p_rows = rows::<ParentMetaRow>(
            db,
            &format!(
                "SELECT namespace_key AS parent_namespace, value AS parent_value
                 FROM identifiers WHERE id IN ({pid_list}) ORDER BY value"
            ),
            &[],
        )
        .await?;
        let license_layer = if scheme == "mjdc" {
            "base".to_owned()
        } else {
            "mj-cc-by-sa".to_owned()
        };
        for p in p_rows {
            results.push(ComponentCharRow {
                parent_namespace: p.parent_namespace,
                parent_value: p.parent_value,
                scheme: scheme.to_owned(),
                unicode_value: None,
                char_text: None,
                license_layer: license_layer.clone(),
            });
        }
    }

    let mj_parents: Vec<String> = results
        .iter()
        .filter(|r| r.parent_namespace == "mj")
        .map(|r| r.parent_value.clone())
        .collect();
    let resolved = resolve_mj_figures_to_unicode(db, publication_key, &mj_parents).await?;
    for row in &mut results {
        if let Some((u, ch)) = resolved.get(&row.parent_value) {
            row.unicode_value = Some(u.clone());
            row.char_text = Some(ch.clone());
        } else if row.parent_namespace == "unicode" {
            row.unicode_value = Some(row.parent_value.clone());
            row.char_text = parse_u_plus_sequence(&row.parent_value);
        }
    }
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
                "WITH target AS (
                     SELECT id FROM identifiers WHERE value = ?2
                 )
                 SELECT from_value, to_value, kind, directed, source_key, claim_id, license_layer
                 FROM (
                     SELECT i1.value AS from_value, i2.value AS to_value, e.kind, e.directed,
                            e.source_key, e.claim_id, e.license_layer
                     FROM search_variant_edges e
                     JOIN target t ON e.from_id = t.id
                     JOIN identifiers i1 ON i1.id = e.from_id
                     JOIN identifiers i2 ON i2.id = e.to_id
                     WHERE e.publication_key = ?1{lc}
                     UNION ALL
                     SELECT i1.value AS from_value, i2.value AS to_value, e.kind, e.directed,
                            e.source_key, e.claim_id, e.license_layer
                     FROM search_variant_edges e
                     JOIN target t ON e.to_id = t.id
                     JOIN identifiers i1 ON i1.id = e.from_id
                     JOIN identifiers i2 ON i2.id = e.to_id
                     WHERE e.publication_key = ?1{lc} AND e.from_id NOT IN (SELECT id FROM target)
                 )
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
             FROM identifiers i
             CROSS JOIN search_admin_codes a ON a.identifier_id = i.id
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

pub(super) async fn query_stroke_range_list(
    db: &D1Database,
    publication_key: &str,
    min_stroke: u8,
    max_stroke: u8,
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
         WHERE c.publication_key = ?1 AND c.stroke_count BETWEEN {min_stroke} AND {max_stroke}{mask_clause}"
    );
    let total = count_one(db, &count_sql, &[publication_key]).await?;
    let sql = format!(
        "SELECT i.value AS identifier_value, i.namespace_key AS namespace,
                c.codepoint, c.hex, c.char_text, c.radical_id, c.stroke_count,
                c.freq_score, c.charset_mask, c.jis_level, c.license_layer
         FROM search_characters c
         JOIN identifiers i ON i.id = c.identifier_id
         WHERE c.publication_key = ?1 AND c.stroke_count BETWEEN {min_stroke} AND {max_stroke}{mask_clause}
         ORDER BY c.stroke_count, c.jis_level, c.freq_score DESC, c.codepoint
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

#[allow(clippy::too_many_arguments)]
pub(super) async fn query_radical_stroke_list(
    db: &D1Database,
    publication_key: &str,
    radical: u8,
    stroke: u8,
    is_residual: bool,
    mask: u32,
    limit: u32,
    offset: u32,
) -> Result<SearchListResponse<CharacterSummary>> {
    let target_total = if is_residual {
        let base = find_radical(radical).map_or(0, |r| r.stroke_count);
        base.saturating_add(stroke)
    } else {
        stroke
    };
    let mask_clause = if mask > 0 {
        format!(" AND (c.charset_mask & {mask}) <> 0")
    } else {
        String::new()
    };
    let count_sql = format!(
        "SELECT COUNT(*) AS n
         FROM search_characters c
         WHERE c.publication_key = ?1 AND c.radical_id = {radical} AND c.stroke_count = {target_total}{mask_clause}"
    );
    let total = count_one(db, &count_sql, &[publication_key]).await?;
    let sql = format!(
        "SELECT i.value AS identifier_value, i.namespace_key AS namespace,
                c.codepoint, c.hex, c.char_text, c.radical_id, c.stroke_count,
                c.freq_score, c.charset_mask, c.jis_level, c.license_layer
         FROM search_characters c
         JOIN identifiers i ON i.id = c.identifier_id
         WHERE c.publication_key = ?1 AND c.radical_id = {radical} AND c.stroke_count = {target_total}{mask_clause}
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

fn is_basic_jis_non_kanji(cp: u32) -> bool {
    matches!(
        cp,
        0x0000..=0x007F
            | 0x3000..=0x303F
            | 0x3041..=0x3096
            | 0x3099..=0x30FF
            | 0xFF01..=0xFF60
    )
}

/// Batch-checks up to 200 text tokens (preserving IVS and combining kana marks) against
/// official Japanese character sets, JIS X 0213 shrinkmaps, and JIS-compatible cluster variants.
pub(super) fn normalize_check_profile(raw: &str) -> &'static str {
    match raw.trim().to_ascii_lowercase().as_str() {
        "dev" => "dev",
        "dtp" => "dtp",
        "admin" => "admin",
        _ => "all",
    }
}

pub(super) async fn check_text(
    db: &D1Database,
    publication_key: &str,
    input: &str,
    layer: Option<LicenseLayer>,
    raw_profile: &str,
) -> Result<TextCheckResponse> {
    use moji_search_core::detect::{is_pua_codepoint, is_variation_selector};
    use moji_search_core::diagnostics::{
        Cp932Class, cp932_lookup, invisible_or_nfd_label, jp90_lookup, normalization_lookup,
    };

    const MAX_CHECK_TOKENS: usize = 2_000;
    const MAX_UNIQUE_NON_ASCII: usize = 400;

    let profile = normalize_check_profile(raw_profile);
    let raw_tokens = split_text_tokens(input);
    let truncated = raw_tokens.len() > MAX_CHECK_TOKENS;
    let capped: Vec<(u32, Option<u32>)> = raw_tokens.into_iter().take(MAX_CHECK_TOKENS).collect();

    let mut base_vals: BTreeSet<String> = BTreeSet::new();
    let mut pua_vals: BTreeSet<String> = BTreeSet::new();
    for &(base, _) in &capped {
        if base > 0x7F && base_vals.len() < MAX_UNIQUE_NON_ASCII {
            let val = format_codepoint(base);
            if (0x100000..=0x10FFFD).contains(&base) {
                pua_vals.insert(val.clone());
            }
            base_vals.insert(val);
        }
    }

    // 1. Batch character summaries
    let mut summary_by_val: BTreeMap<String, CharacterSummary> = BTreeMap::new();
    let base_vec: Vec<String> = base_vals.iter().cloned().collect();
    for chunk in base_vec.chunks(40) {
        let placeholders = (0..chunk.len())
            .map(|i| format!("?{}", i + 2))
            .collect::<Vec<_>>()
            .join(", ");
        let sql = format!(
            "SELECT i.value AS identifier_value, i.namespace_key AS namespace,
                    c.codepoint, c.hex, c.char_text, c.radical_id, c.stroke_count,
                    c.freq_score, c.charset_mask, c.jis_level, c.license_layer
             FROM search_characters c
             JOIN identifiers i ON i.id = c.identifier_id
             WHERE c.publication_key = ?1 AND i.namespace_key = 'unicode' AND i.value IN ({placeholders})"
        );
        let mut args: Vec<&str> = Vec::with_capacity(chunk.len() + 1);
        args.push(publication_key);
        for v in chunk {
            args.push(v.as_str());
        }
        for row in rows::<CharacterSummary>(db, &sql, &args).await? {
            summary_by_val.insert(row.identifier_value.clone(), row);
        }
    }

    // 2. Resolve GJ figure names for provisional PUA tokens (U+100000..=U+10FFFD)
    let mut gj_by_pua: BTreeMap<String, String> = BTreeMap::new();
    let pua_vec: Vec<String> = pua_vals.iter().cloned().collect();
    for chunk in pua_vec.chunks(40) {
        #[derive(Deserialize)]
        struct PuaGjRow {
            pua: String,
            gj: String,
        }
        let placeholders = (0..chunk.len())
            .map(|i| format!("?{}", i + 2))
            .collect::<Vec<_>>()
            .join(", ");
        let sql = format!(
            "SELECT a.value AS pua, i.value AS gj
             FROM search_admin_codes a
             JOIN identifiers i ON i.id = a.identifier_id
             WHERE a.publication_key = ?1 AND a.system = 'gj_pua' AND a.value IN ({placeholders})"
        );
        let mut args: Vec<&str> = Vec::with_capacity(chunk.len() + 1);
        args.push(publication_key);
        for v in chunk {
            args.push(v.as_str());
        }
        for row in rows::<PuaGjRow>(db, &sql, &args).await? {
            gj_by_pua.entry(row.pua).or_insert(row.gj);
        }
    }

    // 3. Resolve figure codes & collections for IVS sequences & Unicode base codepoints
    let mut fig_by_ivs: BTreeMap<(u32, u32), Vec<String>> = BTreeMap::new();
    let mut cols_by_ivs: BTreeMap<(u32, u32), Vec<String>> = BTreeMap::new();
    let mut figs_by_base_val: BTreeMap<String, Vec<String>> = BTreeMap::new();
    let mut all_figures: BTreeSet<String> = gj_by_pua.values().cloned().collect();

    let ivs_bases: Vec<u32> = capped
        .iter()
        .filter_map(|&(b, vs)| vs.filter(|&v| is_variation_selector(v)).map(|_| b))
        .collect::<BTreeSet<_>>()
        .into_iter()
        .take(MAX_UNIQUE_NON_ASCII)
        .collect();
    for chunk in ivs_bases.chunks(40) {
        #[derive(Deserialize)]
        struct IvdFigRow {
            base_cp: u32,
            vs_cp: u32,
            figure_code: String,
            collection: String,
        }
        let in_list = chunk.iter().map(u32::to_string).collect::<Vec<_>>().join(", ");
        let sql = format!(
            "SELECT base_cp, vs_cp, figure_code, collection
             FROM search_ivd_sequences
             WHERE publication_key = ?1 AND base_cp IN ({in_list})"
        );
        for r in rows::<IvdFigRow>(db, &sql, &[publication_key]).await? {
            fig_by_ivs
                .entry((r.base_cp, r.vs_cp))
                .or_default()
                .push(r.figure_code.clone());
            let col_list = cols_by_ivs.entry((r.base_cp, r.vs_cp)).or_default();
            if !col_list.contains(&r.collection) {
                col_list.push(r.collection);
            }
            all_figures.insert(r.figure_code);
        }
    }

    for chunk in base_vec.chunks(40) {
        #[derive(Deserialize)]
        struct AdminFigRow {
            ident: String,
            figure: String,
        }
        let placeholders = (0..chunk.len())
            .map(|i| format!("?{}", i + 2))
            .collect::<Vec<_>>()
            .join(", ");
        let sql = format!(
            "SELECT i.value AS ident, a.value AS figure
             FROM search_admin_codes a
             JOIN identifiers i ON i.id = a.identifier_id
             WHERE a.publication_key = ?1 AND a.system IN ('mj', 'gj') AND i.value IN ({placeholders})"
        );
        let mut args: Vec<&str> = Vec::with_capacity(chunk.len() + 1);
        args.push(publication_key);
        for v in chunk {
            args.push(v.as_str());
        }
        for r in rows::<AdminFigRow>(db, &sql, &args).await? {
            figs_by_base_val
                .entry(r.ident)
                .or_default()
                .push(r.figure.clone());
            all_figures.insert(r.figure);
        }
    }

    // 4. Batch cluster representative lookup for variant-mix detection
    let mut rep_by_val: BTreeMap<String, String> = BTreeMap::new();
    for chunk in base_vec.chunks(40) {
        #[derive(Deserialize)]
        struct RepRow {
            member_value: String,
            representative_value: String,
        }
        let placeholders = (0..chunk.len())
            .map(|i| format!("?{}", i + 2))
            .collect::<Vec<_>>()
            .join(", ");
        let sql = format!(
            "SELECT member_value, representative_value
             FROM search_cluster_members
             WHERE publication_key = ?1 AND member_value IN ({placeholders})"
        );
        let mut args: Vec<&str> = Vec::with_capacity(chunk.len() + 1);
        args.push(publication_key);
        for v in chunk {
            args.push(v.as_str());
        }
        for r in rows::<RepRow>(db, &sql, &args).await? {
            rep_by_val.entry(r.member_value).or_insert(r.representative_value);
        }
    }

    // Group distinct tokens appearing in input by cluster representative
    let mut group_order: Vec<String> = Vec::new();
    let mut group_variants: BTreeMap<String, Vec<String>> = BTreeMap::new();
    let mut group_positions: BTreeMap<String, Vec<usize>> = BTreeMap::new();
    for (idx, &(base, vs)) in capped.iter().enumerate() {
        if base <= 0x7F {
            continue;
        }
        let base_val = format_codepoint(base);
        let Some(rep) = rep_by_val.get(&base_val) else {
            continue;
        };
        let mut tok = String::new();
        if let Some(ch) = char::from_u32(base) {
            tok.push(ch);
        }
        if let Some(v) = vs
            && let Some(ch) = char::from_u32(v)
        {
            tok.push(ch);
        }
        if !group_variants.contains_key(rep) {
            group_order.push(rep.clone());
        }
        let vars = group_variants.entry(rep.clone()).or_default();
        if !vars.contains(&tok) {
            vars.push(tok);
        }
        group_positions.entry(rep.clone()).or_default().push(idx + 1);
    }
    let mut variant_mixes: Vec<TextCheckVariantGroup> = Vec::new();
    let mut mixed_reps: BTreeSet<String> = BTreeSet::new();
    for rep in group_order {
        let variants = group_variants.remove(&rep).unwrap_or_default();
        if variants.len() >= 2 {
            let positions = group_positions.remove(&rep).unwrap_or_default();
            mixed_reps.insert(rep.clone());
            variant_mixes.push(TextCheckVariantGroup {
                representative: rep,
                variants,
                positions,
            });
        }
    }

    // 5. Batch shrinkmaps for all collected MJ / GJ figure codes
    let mut shrink_by_fig: BTreeMap<String, Vec<TextCheckSubstitute>> = BTreeMap::new();
    let fig_vec: Vec<String> = all_figures.into_iter().collect();
    let lc_sh = layer_clause("s", layer);
    for chunk in fig_vec.chunks(40) {
        let placeholders = (0..chunk.len())
            .map(|i| format!("?{}", i + 2))
            .collect::<Vec<_>>()
            .join(", ");
        let sql = format!(
            "SELECT s.scheme, s.figure_code, s.jisx0213_kuten, s.ucs_codepoint, s.remark, s.license_layer
             FROM search_shrinkmaps s
             WHERE s.publication_key = ?1 AND s.scheme IN ('gj', 'mj', 'tk') AND s.figure_code IN ({placeholders}){lc_sh}
             ORDER BY CASE s.scheme WHEN 'gj' THEN 0 WHEN 'mj' THEN 1 ELSE 2 END, s.figure_code"
        );
        let mut args: Vec<&str> = Vec::with_capacity(chunk.len() + 1);
        args.push(publication_key);
        for f in chunk {
            args.push(f.as_str());
        }
        for sh in rows::<ShrinkmapRow>(db, &sql, &args).await? {
            let target_char = char::from_u32(sh.ucs_codepoint).map(|c| c.to_string());
            let sub = TextCheckSubstitute {
                scheme: sh.scheme,
                figure_code: sh.figure_code.clone(),
                target_hex: format_codepoint(sh.ucs_codepoint),
                target_char,
                jisx0213_kuten: sh.jisx0213_kuten,
                remark: sh.remark,
                license_layer: sh.license_layer,
            };
            shrink_by_fig.entry(sh.figure_code).or_default().push(sub);
        }
    }

    // 6. Batch JIS X 0213 cluster alternatives for out-of-JIS characters
    let mut jis_alts_by_val: BTreeMap<String, Vec<String>> = BTreeMap::new();
    let non_jis_vals: Vec<String> = base_vec
        .iter()
        .filter(|val| {
            let Some(cp) = parse_unicode_scalar_cp(val) else {
                return false;
            };
            if is_basic_jis_non_kanji(cp) {
                return false;
            }
            summary_by_val.get(*val).is_none_or(|s| {
                (s.charset_mask & BIT_JISX0213) == 0 && !(1..=4).contains(&s.jis_level)
            })
        })
        .cloned()
        .collect();
    for chunk in non_jis_vals.chunks(35) {
        #[derive(Deserialize)]
        struct AltRow {
            src_val: String,
            alt_char: String,
        }
        let placeholders = (0..chunk.len())
            .map(|i| format!("?{}", i + 2))
            .collect::<Vec<_>>()
            .join(", ");
        let sql = format!(
            "SELECT m1.member_value AS src_val, c2.char_text AS alt_char
             FROM search_cluster_members m1
             JOIN search_cluster_members m2
               ON m2.publication_key = m1.publication_key
              AND m2.representative_value = m1.representative_value
             JOIN identifiers i2 ON i2.namespace_key = 'unicode' AND i2.value = m2.member_value
             JOIN search_characters c2
               ON c2.publication_key = m1.publication_key AND c2.identifier_id = i2.id
             WHERE m1.publication_key = ?1
               AND m1.member_value IN ({placeholders})
               AND m2.member_value <> m1.member_value
               AND c2.char_text IS NOT NULL
               AND ((c2.charset_mask & {BIT_JISX0213}) <> 0 OR c2.jis_level BETWEEN 1 AND 4)
             ORDER BY c2.jis_level, c2.freq_score DESC, c2.codepoint"
        );
        let mut args: Vec<&str> = Vec::with_capacity(chunk.len() + 1);
        args.push(publication_key);
        for v in chunk {
            args.push(v.as_str());
        }
        for r in rows::<AltRow>(db, &sql, &args).await? {
            let entry = jis_alts_by_val.entry(r.src_val).or_default();
            if entry.len() < 6 && !entry.contains(&r.alt_char) {
                entry.push(r.alt_char);
            }
        }
    }

    // Assemble per-token diagnostics & simulated JIS X 0213 text
    let mut items = Vec::with_capacity(capped.len());
    let mut converted_text = String::with_capacity(input.len());
    let mut summary = TextCheckSummary {
        total_tokens: capped.len(),
        non_ascii_tokens: 0,
        joyo_count: 0,
        jinmei_count: 0,
        jisx0213_count: 0,
        outside_jisx0213_count: 0,
        ivs_count: 0,
        with_substitute_count: 0,
        truncated,
        cp932_unsupported_count: 0,
        cp932_vendor_count: 0,
        cp932_non_roundtrip_count: 0,
        norm_change_count: 0,
        surrogate_count: 0,
        jp90_diff_count: 0,
        invisible_count: 0,
        variant_mix_group_count: variant_mixes.len(),
    };

    for (index, &(base, vs)) in capped.iter().enumerate() {
        let mut token = String::new();
        if let Some(ch) = char::from_u32(base) {
            token.push(ch);
        }
        if let Some(v) = vs
            && let Some(ch) = char::from_u32(v)
        {
            token.push(ch);
        }
        let base_val = format_codepoint(base);
        let is_ivs = vs.is_some();
        let is_non_ascii = base > 0x7F;
        let is_pua = is_pua_codepoint(base);
        let is_surrogate = base > 0xFFFF || vs.is_some_and(|v| v > 0xFFFF);

        let (namespace, identifier_value) = if let Some(v) = vs {
            ("unicode".to_owned(), format!("U+{base:04X} U+{v:04X}"))
        } else if is_pua {
            if let Some(gj) = gj_by_pua.get(&base_val) {
                ("gj".to_owned(), gj.clone())
            } else {
                ("gj-pua-20260818".to_owned(), base_val.clone())
            }
        } else {
            ("unicode".to_owned(), base_val.clone())
        };

        let char_summary = summary_by_val.get(&base_val);
        let charset_mask_val = char_summary.map_or(0, |s| s.charset_mask);
        let jis_level = char_summary.map_or(99, |s| s.jis_level);
        let in_joyo = !is_ivs && (charset_mask_val & BIT_JOYO) != 0;
        let in_jinmei = !is_ivs && (charset_mask_val & BIT_JINMEI) != 0;
        let in_jisx0213 = !is_ivs
            && !is_pua
            && (is_basic_jis_non_kanji(base)
                || (charset_mask_val & BIT_JISX0213) != 0
                || (1..=4).contains(&jis_level));

        let mut substitutes: Vec<TextCheckSubstitute> = Vec::new();
        let mut seen_sub: BTreeSet<(String, String, String)> = BTreeSet::new();
        let candidate_figs: Vec<String> = if let Some(v) = vs {
            fig_by_ivs.get(&(base, v)).cloned().unwrap_or_default()
        } else if is_pua {
            gj_by_pua.get(&base_val).cloned().into_iter().collect()
        } else {
            figs_by_base_val.get(&base_val).cloned().unwrap_or_default()
        };
        for fig in candidate_figs {
            if let Some(list) = shrink_by_fig.get(&fig) {
                for s in list {
                    let key = (
                        s.scheme.clone(),
                        s.figure_code.clone(),
                        s.target_hex.clone(),
                    );
                    if seen_sub.insert(key) {
                        substitutes.push(s.clone());
                    }
                }
            }
        }

        let jis_cluster_candidates = if !in_jisx0213 {
            jis_alts_by_val.get(&base_val).cloned().unwrap_or_default()
        } else {
            Vec::new()
        };

        let suggested_replacement = if !in_jisx0213 {
            substitutes
                .iter()
                .find_map(|s| s.target_char.clone())
                .or_else(|| jis_cluster_candidates.first().cloned())
                .or_else(|| {
                    if is_ivs
                        && char_summary.is_some_and(|s| {
                            (s.charset_mask & BIT_JISX0213) != 0 || (1..=4).contains(&s.jis_level)
                        })
                    {
                        char::from_u32(base).map(|c| c.to_string())
                    } else {
                        None
                    }
                })
        } else {
            None
        };

        if let Some(rep) = &suggested_replacement {
            converted_text.push_str(rep);
        } else {
            converted_text.push_str(&token);
        }

        let mut warnings: Vec<String> = Vec::new();
        if is_non_ascii && !in_jisx0213 {
            warnings.push("outside_jisx0213".to_owned());
        }

        // CP932 diagnostics
        let cp932 = cp932_lookup(base);
        let (cp932_hex, cp932_class, cp932_label) = if is_ivs {
            summary.cp932_unsupported_count += 1;
            warnings.push("cp932_unsupported".to_owned());
            (
                None,
                "unsupported".to_owned(),
                "不可（IVS/結合）".to_owned(),
            )
        } else {
            let class_str = match cp932.class {
                Cp932Class::Ascii => "ascii",
                Cp932Class::HalfwidthKana => "halfwidth_kana",
                Cp932Class::JisX0208 => "jisx0208",
                Cp932Class::NecSpecial => {
                    summary.cp932_vendor_count += 1;
                    warnings.push("cp932_vendor_ext".to_owned());
                    "nec_special"
                }
                Cp932Class::NecSelectedIbm => {
                    summary.cp932_vendor_count += 1;
                    warnings.push("cp932_vendor_ext".to_owned());
                    "nec_selected_ibm"
                }
                Cp932Class::IbmExtended => {
                    summary.cp932_vendor_count += 1;
                    warnings.push("cp932_vendor_ext".to_owned());
                    "ibm_extended"
                }
                Cp932Class::NonRoundtrip { .. } => {
                    summary.cp932_non_roundtrip_count += 1;
                    warnings.push("cp932_non_roundtrip".to_owned());
                    "non_roundtrip"
                }
                Cp932Class::Unsupported => {
                    summary.cp932_unsupported_count += 1;
                    warnings.push("cp932_unsupported".to_owned());
                    "unsupported"
                }
            };
            let label = match cp932.class {
                Cp932Class::NonRoundtrip { roundtrip_cp } => {
                    let rt_ch = char::from_u32(roundtrip_cp)
                        .map(|c| c.to_string())
                        .unwrap_or_else(|| format!("U+{roundtrip_cp:04X}"));
                    format!("往復不可 → {rt_ch}")
                }
                _ => cp932.label_ja().to_owned(),
            };
            (cp932.hex_string(), class_str.to_owned(), label)
        };

        // Normalization diagnostics (NFC / NFKC radical)
        let norm_change = normalization_lookup(base).map(|n| {
            let target_ch = char::from_u32(n.target_cp)
                .map(|c| c.to_string())
                .unwrap_or_else(|| format!("U+{:04X}", n.target_cp));
            summary.norm_change_count += 1;
            if n.kind == "NFC" {
                warnings.push("nfc_change".to_owned());
                format!("NFC → {target_ch} (U+{:04X})", n.target_cp)
            } else {
                warnings.push("nfkc_radical".to_owned());
                format!("部首NFKC → {target_ch} (U+{:04X})", n.target_cp)
            }
        });

        if is_surrogate {
            summary.surrogate_count += 1;
            warnings.push("surrogate_pair".to_owned());
        }
        if is_pua {
            warnings.push("pua".to_owned());
        }

        // JIS90 / JIS2004 difference
        let jp90 = jp90_lookup(base);
        let is_jp90_diff = jp90.is_some();
        let jp90_jis_cell = jp90.map(|j| j.jis_cell.to_owned());
        if is_jp90_diff {
            summary.jp90_diff_count += 1;
            warnings.push("jp90_diff".to_owned());
        }

        // IVS collections
        let ivs_collections = vs
            .and_then(|v| cols_by_ivs.get(&(base, v)).cloned())
            .unwrap_or_default();
        if !ivs_collections.is_empty() {
            let has_aj1 = ivs_collections.iter().any(|c| c.contains("Adobe-Japan1"));
            let has_mj = ivs_collections.iter().any(|c| c.contains("Moji_Joho"));
            if has_mj && !has_aj1 {
                warnings.push("ivs_moji_joho_only".to_owned());
            }
        }

        // Invisible / NFD combining kana
        let invisible_label = invisible_or_nfd_label(base, vs).map(|(_code, label)| {
            summary.invisible_count += 1;
            warnings.push("invisible_or_nfd".to_owned());
            label.to_owned()
        });

        // Variant mix in input text
        if is_non_ascii
            && rep_by_val
                .get(&base_val)
                .is_some_and(|rep| mixed_reps.contains(rep))
        {
            warnings.push("variant_mix".to_owned());
        }

        if is_non_ascii {
            summary.non_ascii_tokens += 1;
        }
        if in_joyo {
            summary.joyo_count += 1;
        }
        if in_jinmei {
            summary.jinmei_count += 1;
        }
        if in_jisx0213 {
            if is_non_ascii {
                summary.jisx0213_count += 1;
            }
        } else if is_non_ascii {
            summary.outside_jisx0213_count += 1;
        }
        if is_ivs {
            summary.ivs_count += 1;
        }
        if suggested_replacement.is_some() {
            summary.with_substitute_count += 1;
        }

        items.push(TextCheckItem {
            index,
            token,
            identifier_value,
            namespace,
            is_ivs,
            is_cjk_or_non_ascii: is_non_ascii,
            charset_mask: charset_mask_val,
            jis_level,
            in_jisx0213,
            in_joyo,
            in_jinmei,
            stroke_count: char_summary.and_then(|s| s.stroke_count),
            radical_id: char_summary.and_then(|s| s.radical_id),
            substitutes,
            jis_cluster_candidates,
            suggested_replacement,
            cp932_hex,
            cp932_class,
            cp932_label,
            is_surrogate,
            is_pua,
            norm_change,
            is_jp90_diff,
            jp90_jis_cell,
            ivs_collections,
            invisible_label,
            warnings,
        });
    }

    let attribution = fetch_attributions(db, publication_key, layer).await?;
    Ok(TextCheckResponse {
        publication_key: publication_key.to_owned(),
        input: input.to_owned(),
        converted_text,
        summary,
        items,
        attribution,
        profile: profile.to_owned(),
        variant_mixes,
    })
}

/// Lightweight autocomplete suggestions (`GET /api/v1/suggest?q=...`).
pub(super) async fn query_suggest(
    db: &D1Database,
    publication_key: &str,
    raw_query: &str,
    limit: u32,
) -> Result<SuggestResponse> {
    let q = raw_query.trim();
    let max_items = limit.clamp(1, 20) as usize;
    let mut items: Vec<SuggestItem> = Vec::new();
    if q.is_empty() {
        return Ok(SuggestResponse {
            publication_key: publication_key.to_owned(),
            query: String::new(),
            items,
        });
    }

    match detect_query(q) {
        DetectedQuery::ReadingOrRadical(ref kana) => {
            for r in search_radicals(kana).into_iter().take(2) {
                items.push(SuggestItem {
                    kind: "radical".to_owned(),
                    value: r.number.to_string(),
                    display: format!("{} {}", r.radical_char, r.name_ja),
                    subtitle: format!("康熙第{}部・{}画", r.number, r.stroke_count),
                    href: format!("/search?radical={}", r.number),
                });
            }
            let rem = max_items.saturating_sub(items.len()) as u32;
            if rem > 0 {
                let list = query_reading_list(db, publication_key, kana, None, 0, None, rem, 0).await?;
                for c in list.results {
                    let ch = c.char_text.clone().unwrap_or_else(|| c.identifier_value.clone());
                    let reading = c.matched_reading.unwrap_or_default();
                    let strokes = c.stroke_count.map(|n| format!("{n}画")).unwrap_or_default();
                    items.push(SuggestItem {
                        kind: "character".to_owned(),
                        value: c.identifier_value.clone(),
                        display: ch,
                        subtitle: format!("{} {} {}", c.hex, reading, strokes).trim().to_owned(),
                        href: super::detail_path(&c.identifier_value),
                    });
                }
            }
        }
        DetectedQuery::ReadingStroke { ref reading, stroke } => {
            let list = query_reading_stroke_list(
                db, publication_key, reading, stroke, None, 0, None, max_items as u32, 0,
            )
            .await?;
            for c in list.results {
                let ch = c.char_text.clone().unwrap_or_else(|| c.identifier_value.clone());
                items.push(SuggestItem {
                    kind: "character".to_owned(),
                    value: c.identifier_value.clone(),
                    display: ch,
                    subtitle: format!("{} {stroke}画", c.hex),
                    href: super::detail_path(&c.identifier_value),
                });
            }
        }
        DetectedQuery::RadicalStroke {
            radical,
            stroke,
            is_residual,
        } => {
            let list = query_radical_stroke_list(
                db, publication_key, radical, stroke, is_residual, 0, max_items as u32, 0,
            )
            .await?;
            for c in list.results {
                let ch = c.char_text.clone().unwrap_or_else(|| c.identifier_value.clone());
                let st = c.stroke_count.map(|n| format!("{n}画")).unwrap_or_default();
                items.push(SuggestItem {
                    kind: "character".to_owned(),
                    value: c.identifier_value.clone(),
                    display: ch,
                    subtitle: format!("{} 第{}部 {}", c.hex, radical, st).trim().to_owned(),
                    href: super::detail_path(&c.identifier_value),
                });
            }
        }
        DetectedQuery::Meaning(ref eng) => {
            for r in search_radicals(eng).into_iter().take(2) {
                items.push(SuggestItem {
                    kind: "radical".to_owned(),
                    value: r.number.to_string(),
                    display: format!("{} {}", r.radical_char, r.name_ja),
                    subtitle: format!("Radical #{} ({})", r.number, r.name_en),
                    href: format!("/search?radical={}", r.number),
                });
            }
            let rem = max_items.saturating_sub(items.len()) as u32;
            if rem > 0 {
                let list = query_meaning_list(db, publication_key, eng, 0, rem, 0).await?;
                for c in list.results {
                    let ch = c.char_text.clone().unwrap_or_else(|| c.identifier_value.clone());
                    let meaning = c.matched_meaning.unwrap_or_default();
                    items.push(SuggestItem {
                        kind: "character".to_owned(),
                        value: c.identifier_value.clone(),
                        display: ch,
                        subtitle: format!("{} {}", c.hex, meaning).trim().to_owned(),
                        href: super::detail_path(&c.identifier_value),
                    });
                }
            }
        }
        DetectedQuery::SingleChar(cp) => {
            let val = format_codepoint(cp);
            let ch = char::from_u32(cp).map(|c| c.to_string()).unwrap_or_else(|| val.clone());
            items.push(SuggestItem {
                kind: "character".to_owned(),
                value: val.clone(),
                display: ch,
                subtitle: format!("{val} の詳細を開く"),
                href: super::detail_path(&val),
            });
        }
        DetectedQuery::Figure { ref code, .. } => {
            items.push(SuggestItem {
                kind: "figure".to_owned(),
                value: code.clone(),
                display: code.clone(),
                subtitle: "図形の詳細を開く".to_owned(),
                href: super::detail_path(code),
            });
        }
        _ => {
            let upper = q.to_ascii_uppercase();
            if (upper.starts_with("GJ") || upper.starts_with("MJ"))
                && upper.len() >= 3
                && upper.len() <= 8
                && upper.as_bytes()[2..].iter().all(u8::is_ascii_digit)
                && let Some(upper_bound) = prefix_upper_bound(&upper)
            {
                let ns = if upper.starts_with("GJ") { "gj" } else { "mj" };
                #[derive(Deserialize)]
                struct FigRow {
                    value: String,
                }
                let sql = format!(
                    "SELECT i.value
                     FROM identifiers i
                     JOIN search_characters c ON c.identifier_id = i.id
                     WHERE c.publication_key = ?1 AND i.namespace_key = ?2
                       AND i.value >= ?3 AND i.value < ?4
                     ORDER BY i.value
                     LIMIT {max_items}"
                );
                for r in rows::<FigRow>(db, &sql, &[publication_key, ns, &upper, &upper_bound]).await? {
                    items.push(SuggestItem {
                        kind: "figure".to_owned(),
                        value: r.value.clone(),
                        display: r.value.clone(),
                        subtitle: format!("{} 図形", ns.to_ascii_uppercase()),
                        href: super::detail_path(&r.value),
                    });
                }
            }
        }
    }

    Ok(SuggestResponse {
        publication_key: publication_key.to_owned(),
        query: q.to_owned(),
        items,
    })
}

/// Lists all 214 Kangxi radicals (optionally filtered by radical stroke count 1..=17)
/// enriched with character counts for the active publication and optional charset mask.
pub(super) async fn query_radicals_summary(
    db: &D1Database,
    publication_key: &str,
    stroke_filter: Option<u8>,
    mask: u32,
) -> Result<Vec<RadicalSummaryRow>> {
    #[derive(Deserialize)]
    struct RadCountRow {
        radical_id: u8,
        n: u64,
    }
    let mask_clause = if mask > 0 {
        format!(" AND (charset_mask & {mask}) <> 0")
    } else {
        String::new()
    };
    let sql = format!(
        "SELECT radical_id, COUNT(*) AS n
         FROM search_characters
         WHERE publication_key = ?1 AND radical_id IS NOT NULL{mask_clause}
         GROUP BY radical_id"
    );
    let mut counts: BTreeMap<u8, u64> = BTreeMap::new();
    for r in rows::<RadCountRow>(db, &sql, &[publication_key]).await? {
        counts.insert(r.radical_id, r.n);
    }
    let out = KANGXI_RADICALS
        .iter()
        .filter(|r| stroke_filter.is_none_or(|s| r.stroke_count == s))
        .map(|r| RadicalSummaryRow {
            radical_id: r.number,
            radical_char: r.radical_char.to_string(),
            stroke_count: r.stroke_count,
            name_ja: r.name_ja.to_owned(),
            name_en: r.name_en.to_owned(),
            char_count: counts.get(&r.number).copied().unwrap_or(0),
        })
        .collect();
    Ok(out)
}

/// Queries characters within an inclusive Unicode scalar codepoint range `[start, end]`.
pub(super) async fn query_codepoint_range_list(
    db: &D1Database,
    publication_key: &str,
    start: u32,
    end: u32,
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
         WHERE c.publication_key = ?1 AND c.codepoint BETWEEN {start} AND {end}{mask_clause}"
    );
    let total = count_one(db, &count_sql, &[publication_key]).await?;
    let sql = format!(
        "SELECT i.value AS identifier_value, i.namespace_key AS namespace,
                c.codepoint, c.hex, c.char_text, c.radical_id, c.stroke_count,
                c.freq_score, c.charset_mask, c.jis_level, c.license_layer
         FROM search_characters c
         JOIN identifiers i ON i.id = c.identifier_id
         WHERE c.publication_key = ?1 AND c.codepoint BETWEEN {start} AND {end}{mask_clause}
         ORDER BY c.codepoint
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

/// Looks up a Unicode block's metadata and returns a paginated list of indexed characters in it.
pub(super) async fn query_codemap_block_chars(
    db: &D1Database,
    publication_key: &str,
    block_id: i64,
    mask: u32,
    limit: u32,
    offset: u32,
) -> Result<Option<(CodemapBlockRow, SearchListResponse<CharacterSummary>)>> {
    let sql = format!(
        "SELECT b.block_id, b.block_name, b.plane, b.start_cp, b.end_cp,
                COUNT(c.identifier_id) AS total,
                COALESCE(SUM(CASE WHEN (c.charset_mask & 1) <> 0 THEN 1 ELSE 0 END), 0) AS joyo,
                COALESCE(SUM(CASE WHEN (c.charset_mask & 2) <> 0 THEN 1 ELSE 0 END), 0) AS jinmei,
                COALESCE(SUM(CASE WHEN (c.charset_mask & 4) <> 0 THEN 1 ELSE 0 END), 0) AS jisx0213,
                COALESCE(SUM(CASE WHEN (c.charset_mask & 8) <> 0 THEN 1 ELSE 0 END), 0) AS mj,
                COALESCE(SUM(CASE WHEN (c.charset_mask & 16) <> 0 THEN 1 ELSE 0 END), 0) AS gj
         FROM search_unicode_blocks b
         LEFT JOIN search_characters c
           ON c.publication_key = b.publication_key AND c.block_id = b.block_id
         WHERE b.publication_key = ?1 AND b.block_id = {block_id}
         GROUP BY b.block_id
         LIMIT 1"
    );
    let Some(block) = rows::<CodemapBlockRow>(db, &sql, &[publication_key]).await?.pop() else {
        return Ok(None);
    };
    let list = query_codepoint_range_list(
        db,
        publication_key,
        block.start_cp,
        block.end_cp,
        mask,
        limit,
        offset,
    )
    .await?;
    Ok(Some((block, list)))
}

fn to_relation_row(r: Relation) -> RelationRow {
    RelationRow {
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
    }
}

fn relation_signature(r: &Relation) -> (String, String, String, Option<String>, Option<String>, String, String) {
    (
        r.kind.clone(),
        r.subject_namespace.clone(),
        r.subject_value.clone(),
        r.object_namespace.clone(),
        r.object_value.clone(),
        r.source_key.clone(),
        r.locator.clone(),
    )
}

/// Compares relations and variant cluster membership for an identifier across two publications.
pub(super) async fn query_publication_diff(
    db: &D1Database,
    versions: &[Version],
    selected: &Version,
    raw_query: &str,
    from_opt: Option<&str>,
    to_opt: Option<&str>,
) -> Result<std::result::Result<PublicationDiffResponse, String>> {
    let Some(id) = identifier(raw_query, None) else {
        return Ok(Err("Invalid identifier".to_owned()));
    };
    let from_key = match from_opt {
        Some(k) => {
            if versions.iter().any(|v| v.publication_key == k) {
                k.to_owned()
            } else {
                return Ok(Err(format!("Unknown \"from\" publication version: {k}")));
            }
        }
        None => selected.publication_key.clone(),
    };
    let to_key = match to_opt {
        Some(k) => {
            if versions.iter().any(|v| v.publication_key == k) {
                k.to_owned()
            } else {
                return Ok(Err(format!("Unknown \"to\" publication version: {k}")));
            }
        }
        None => {
            match versions.iter().find(|v| v.publication_key != from_key) {
                Some(v) => v.publication_key.clone(),
                None => return Ok(Err("Only one publication version is available to compare".to_owned())),
            }
        }
    };

    let from_det = super::detail(
        db,
        &from_key,
        Identifier {
            namespace: id.namespace,
            value: id.value.clone(),
        },
    )
    .await?;
    let to_det = super::detail(
        db,
        &to_key,
        Identifier {
            namespace: id.namespace,
            value: id.value.clone(),
        },
    )
    .await?;

    let from_sigs: BTreeSet<_> = from_det.relations.iter().map(relation_signature).collect();
    let to_sigs: BTreeSet<_> = to_det.relations.iter().map(relation_signature).collect();

    let mut added_relations = Vec::new();
    let mut unchanged_relation_count = 0usize;
    for r in to_det.relations {
        if from_sigs.contains(&relation_signature(&r)) {
            unchanged_relation_count += 1;
        } else {
            added_relations.push(to_relation_row(r));
        }
    }
    let removed_relations: Vec<RelationRow> = from_det
        .relations
        .into_iter()
        .filter(|r| !to_sigs.contains(&relation_signature(r)))
        .map(to_relation_row)
        .collect();

    let from_cluster: BTreeSet<String> = from_det.cluster.into_iter().collect();
    let to_cluster: BTreeSet<String> = to_det.cluster.into_iter().collect();
    let added_cluster_members: Vec<String> = to_cluster.difference(&from_cluster).cloned().collect();
    let removed_cluster_members: Vec<String> = from_cluster.difference(&to_cluster).cloned().collect();
    let unchanged_cluster_count = from_cluster.intersection(&to_cluster).count();

    Ok(Ok(PublicationDiffResponse {
        identifier_namespace: id.namespace.to_owned(),
        identifier_value: id.value,
        from_version: from_key,
        to_version: to_key,
        added_relations,
        removed_relations,
        unchanged_relation_count,
        added_cluster_members,
        removed_cluster_members,
        unchanged_cluster_count,
    }))
}

/// Looks up both forward shrinkmaps (this figure/character -> JIS X 0213) and reverse shrinkmaps
/// (external figures shrinking -> this Unicode character).
pub(super) async fn query_shrinkmaps_for_id(
    db: &D1Database,
    publication_key: &str,
    id: &Identifier,
    layer: Option<LicenseLayer>,
    limit: u32,
) -> Result<ShrinkmapLookupResponse> {
    let lc_sh = layer_clause("s", layer);
    let forward = if matches!(id.namespace, "mj" | "gj") {
        rows::<ShrinkmapRow>(
            db,
            &format!(
                "SELECT s.scheme, s.figure_code, s.jisx0213_kuten, s.ucs_codepoint, s.remark, s.license_layer
                 FROM search_shrinkmaps s
                 WHERE s.publication_key = ?1 AND s.scheme IN ('gj', 'mj', 'tk') AND s.figure_code = ?2{lc_sh}
                 ORDER BY CASE s.scheme WHEN 'gj' THEN 0 WHEN 'mj' THEN 1 ELSE 2 END, s.figure_code"
            ),
            &[publication_key, &id.value],
        )
        .await?
    } else {
        #[derive(Deserialize)]
        struct FigRow {
            figure: String,
        }
        let mut figs: Vec<String> = rows::<FigRow>(
            db,
            "SELECT a.value AS figure
             FROM search_admin_codes a
             JOIN identifiers i ON i.id = a.identifier_id
             WHERE a.publication_key = ?1 AND a.system IN ('mj', 'gj') AND i.namespace_key = ?2 AND i.value = ?3
             LIMIT 32",
            &[publication_key, id.namespace, &id.value],
        )
        .await?
        .into_iter()
        .map(|r| r.figure)
        .collect();
        if figs.is_empty() && id.namespace == "unicode" && id.value.contains(' ') {
            let mut parts = id.value.split(' ');
            if let (Some(b), Some(v)) = (parts.next(), parts.next())
                && let (Some(b_cp), Some(v_cp)) = (parse_unicode_scalar_cp(b), parse_unicode_scalar_cp(v))
            {
                figs = rows::<FigRow>(
                    db,
                    &format!(
                        "SELECT figure_code AS figure FROM search_ivd_sequences
                         WHERE publication_key = ?1 AND base_cp = {b_cp} AND vs_cp = {v_cp}
                         LIMIT 8"
                    ),
                    &[publication_key],
                )
                .await?
                .into_iter()
                .map(|r| r.figure)
                .collect();
            }
        }
        if figs.is_empty() {
            Vec::new()
        } else {
            let placeholders = (0..figs.len())
                .map(|i| format!("?{}", i + 2))
                .collect::<Vec<_>>()
                .join(", ");
            let mut args: Vec<&str> = Vec::with_capacity(figs.len() + 1);
            args.push(publication_key);
            for f in &figs {
                args.push(f.as_str());
            }
            rows::<ShrinkmapRow>(
                db,
                &format!(
                    "SELECT s.scheme, s.figure_code, s.jisx0213_kuten, s.ucs_codepoint, s.remark, s.license_layer
                     FROM search_shrinkmaps s
                     WHERE s.publication_key = ?1 AND s.scheme IN ('gj', 'mj', 'tk') AND s.figure_code IN ({placeholders}){lc_sh}
                     ORDER BY CASE s.scheme WHEN 'gj' THEN 0 WHEN 'mj' THEN 1 ELSE 2 END, s.figure_code"
                ),
                &args,
            )
            .await?
        }
    };

    let (reverse, reverse_total) = if id.namespace == "unicode"
        && let Some(cp) = parse_unicode_scalar_cp(&id.value)
    {
        let total = count_one(
            db,
            &format!(
                "SELECT COUNT(*) AS n FROM search_shrinkmaps s
                 WHERE s.publication_key = ?1 AND s.ucs_codepoint = {cp}{lc_sh}"
            ),
            &[publication_key],
        )
        .await?;
        let items = if total > 0 {
            rows::<ShrinkmapRow>(
                db,
                &format!(
                    "SELECT s.scheme, s.figure_code, s.jisx0213_kuten, s.ucs_codepoint, s.remark, s.license_layer
                     FROM search_shrinkmaps s
                     WHERE s.publication_key = ?1 AND s.ucs_codepoint = {cp}{lc_sh}
                     ORDER BY CASE s.scheme WHEN 'gj' THEN 0 WHEN 'mj' THEN 1 ELSE 2 END, s.figure_code
                     LIMIT {limit}"
                ),
                &[publication_key],
            )
            .await?
        } else {
            Vec::new()
        };
        (items, total)
    } else {
        (Vec::new(), 0)
    };

    let attribution = fetch_attributions(db, publication_key, layer).await?;
    Ok(ShrinkmapLookupResponse {
        publication_key: publication_key.to_owned(),
        query: id.value.clone(),
        forward,
        reverse,
        reverse_total,
        attribution,
    })
}

/// Unified auto-detecting JSON search (`GET /api/v1/search?q=...&auto=1`).
#[allow(clippy::too_many_arguments)]
pub(super) async fn auto_search_json(
    db: &D1Database,
    publication_key: &str,
    raw_query: &str,
    mask: u32,
    layer: Option<LicenseLayer>,
    limit: u32,
    offset: u32,
) -> Result<serde_json::Value> {
    let query = raw_query.trim();
    let detected = detect_query(query);
    match detected.clone() {
        DetectedQuery::ReadingOrRadical(ref kana) => {
            let matched_radicals: Vec<_> = search_radicals(kana).into_iter().map(|r| r.to_row()).collect();
            let list = query_reading_list(db, publication_key, kana, None, mask, layer, limit, offset).await?;
            Ok(serde_json::json!({
                "publication_key": publication_key,
                "query": query,
                "detected": detected,
                "mode": "list",
                "matched_radicals": matched_radicals,
                "total": list.total,
                "count": list.count,
                "limit": list.limit,
                "offset": list.offset,
                "results": list.results,
                "attribution": list.attribution,
            }))
        }
        DetectedQuery::ReadingStroke { ref reading, stroke } => {
            let list = query_reading_stroke_list(
                db, publication_key, reading, stroke, None, mask, layer, limit, offset,
            )
            .await?;
            Ok(serde_json::json!({
                "publication_key": publication_key,
                "query": query,
                "detected": detected,
                "mode": "list",
                "total": list.total,
                "count": list.count,
                "limit": list.limit,
                "offset": list.offset,
                "results": list.results,
                "attribution": list.attribution,
            }))
        }
        DetectedQuery::RadicalStroke {
            radical,
            stroke,
            is_residual,
        } => {
            let list = query_radical_stroke_list(
                db, publication_key, radical, stroke, is_residual, mask, limit, offset,
            )
            .await?;
            Ok(serde_json::json!({
                "publication_key": publication_key,
                "query": query,
                "detected": detected,
                "mode": "list",
                "total": list.total,
                "count": list.count,
                "limit": list.limit,
                "offset": list.offset,
                "results": list.results,
                "attribution": list.attribution,
            }))
        }
        DetectedQuery::Stroke(n) => {
            let list = query_stroke_list(db, publication_key, n, mask, limit, offset).await?;
            Ok(serde_json::json!({
                "publication_key": publication_key,
                "query": query,
                "detected": detected,
                "mode": "list",
                "total": list.total,
                "count": list.count,
                "limit": list.limit,
                "offset": list.offset,
                "results": list.results,
                "attribution": list.attribution,
            }))
        }
        DetectedQuery::StrokeRange { min, max } => {
            let list = query_stroke_range_list(db, publication_key, min, max, mask, limit, offset).await?;
            Ok(serde_json::json!({
                "publication_key": publication_key,
                "query": query,
                "detected": detected,
                "mode": "list",
                "total": list.total,
                "count": list.count,
                "limit": list.limit,
                "offset": list.offset,
                "results": list.results,
                "attribution": list.attribution,
            }))
        }
        DetectedQuery::CodepointRange { start, end } => {
            let list = query_codepoint_range_list(db, publication_key, start, end, mask, limit, offset).await?;
            Ok(serde_json::json!({
                "publication_key": publication_key,
                "query": query,
                "detected": detected,
                "mode": "list",
                "total": list.total,
                "count": list.count,
                "limit": list.limit,
                "offset": list.offset,
                "results": list.results,
                "attribution": list.attribution,
            }))
        }
        DetectedQuery::Bopomofo(ref bpmf) => {
            let list = query_reading_list(db, publication_key, bpmf, Some("bopomofo"), mask, layer, limit, offset).await?;
            Ok(serde_json::json!({
                "publication_key": publication_key,
                "query": query,
                "detected": detected,
                "mode": "list",
                "total": list.total,
                "count": list.count,
                "limit": list.limit,
                "offset": list.offset,
                "results": list.results,
                "attribution": list.attribution,
            }))
        }
        DetectedQuery::Meaning(ref eng) => {
            let matched_radicals: Vec<_> = search_radicals(eng).into_iter().map(|r| r.to_row()).collect();
            let list = query_meaning_list(db, publication_key, eng, mask, limit, offset).await?;
            Ok(serde_json::json!({
                "publication_key": publication_key,
                "query": query,
                "detected": detected,
                "mode": "list",
                "matched_radicals": matched_radicals,
                "total": list.total,
                "count": list.count,
                "limit": list.limit,
                "offset": list.offset,
                "results": list.results,
                "attribution": list.attribution,
            }))
        }
        DetectedQuery::DictRef {
            ref dict,
            ref reference,
        } => {
            let list = query_dict_list(db, publication_key, dict, reference, mask, limit, offset).await?;
            Ok(serde_json::json!({
                "publication_key": publication_key,
                "query": query,
                "detected": detected,
                "mode": "list",
                "total": list.total,
                "count": list.count,
                "limit": list.limit,
                "offset": list.offset,
                "results": list.results,
                "attribution": list.attribution,
            }))
        }
        DetectedQuery::AdminCode {
            ref system,
            ref value,
        } => {
            let list = query_code_list(db, publication_key, Some(system), Some(value), mask, limit, offset).await?;
            Ok(serde_json::json!({
                "publication_key": publication_key,
                "query": query,
                "detected": detected,
                "mode": "list",
                "total": list.total,
                "count": list.count,
                "limit": list.limit,
                "offset": list.offset,
                "results": list.results,
                "attribution": list.attribution,
            }))
        }
        DetectedQuery::Koseki(ref code) => {
            let list = query_code_list(db, publication_key, Some("koseki"), Some(code), mask, limit, offset).await?;
            Ok(serde_json::json!({
                "publication_key": publication_key,
                "query": query,
                "detected": detected,
                "mode": "list",
                "total": list.total,
                "count": list.count,
                "limit": list.limit,
                "offset": list.offset,
                "results": list.results,
                "attribution": list.attribution,
            }))
        }
        DetectedQuery::Toki(ref code) => {
            let list = query_code_list(db, publication_key, Some("toki"), Some(code), mask, limit, offset).await?;
            Ok(serde_json::json!({
                "publication_key": publication_key,
                "query": query,
                "detected": detected,
                "mode": "list",
                "total": list.total,
                "count": list.count,
                "limit": list.limit,
                "offset": list.offset,
                "results": list.results,
                "attribution": list.attribution,
            }))
        }
        DetectedQuery::Ids(ref expr) => {
            let list = query_ids_list(db, publication_key, expr, false, limit).await?;
            Ok(serde_json::json!({
                "publication_key": publication_key,
                "query": query,
                "detected": detected,
                "mode": "ids",
                "total": list.total,
                "count": list.count,
                "limit": list.limit,
                "offset": list.offset,
                "results": list.results,
                "attribution": list.attribution,
            }))
        }
        DetectedQuery::MultiKanji(ref pairs) => {
            let items = build_compare_details(db, publication_key, pairs, layer).await?;
            Ok(serde_json::json!({
                "publication_key": publication_key,
                "query": query,
                "detected": detected,
                "mode": "compare",
                "count": items.len(),
                "items": items,
            }))
        }
        _ => {
            let resolved_q = match &detected {
                DetectedQuery::Codepoint { cp, .. } => format_codepoint(*cp),
                DetectedQuery::IvsCodepoint { base, vs } => format_ivs(*base, *vs),
                _ => query.to_owned(),
            };
            if let Some(cid) = identifier(&resolved_q, None) {
                let base_det = super::detail(
                    db,
                    publication_key,
                    Identifier {
                        namespace: cid.namespace,
                        value: cid.value.clone(),
                    },
                )
                .await?;
                let rich = build_rich_detail(
                    db,
                    publication_key,
                    &cid,
                    layer,
                    base_det.relations,
                    base_det.cluster,
                )
                .await?;
                Ok(serde_json::json!({
                    "publication_key": publication_key,
                    "query": query,
                    "detected": detected,
                    "mode": "detail",
                    "detail": rich,
                }))
            } else {
                let list = query_reading_list(db, publication_key, query, None, mask, layer, limit, offset).await?;
                Ok(serde_json::json!({
                    "publication_key": publication_key,
                    "query": query,
                    "detected": detected,
                    "mode": "list",
                    "total": list.total,
                    "count": list.count,
                    "limit": list.limit,
                    "offset": list.offset,
                    "results": list.results,
                    "attribution": list.attribution,
                }))
            }
        }
    }
}

/// Batched comparison loader for `MultiKanji` queries (up to 12 tokens).
/// Executes only 5 batched D1 queries total instead of N x full detail queries,
/// keeping multi-character comparison well within Cloudflare Workers subrequest/latency limits.
pub(super) async fn build_compare_details(
    db: &D1Database,
    publication_key: &str,
    pairs: &[(u32, Option<u32>)],
    layer: Option<LicenseLayer>,
) -> Result<Vec<CharacterDetailResponse>> {
    let capped: Vec<(u32, Option<u32>)> = pairs.iter().copied().take(12).collect();
    if capped.is_empty() {
        return Ok(Vec::new());
    }
    let mut id_strings: Vec<String> = Vec::with_capacity(capped.len());
    let mut base_vals: BTreeSet<String> = BTreeSet::new();
    let mut base_cps: BTreeSet<u32> = BTreeSet::new();
    for &(base, vs) in &capped {
        let base_val = format_codepoint(base);
        let id_str = match vs {
            Some(v) => format!("U+{base:04X} U+{v:04X}"),
            None => base_val.clone(),
        };
        id_strings.push(id_str);
        base_vals.insert(base_val);
        base_cps.insert(base);
    }

    let val_vec: Vec<String> = base_vals.into_iter().collect();
    let ph = (0..val_vec.len())
        .map(|i| format!("?{}", i + 2))
        .collect::<Vec<_>>()
        .join(", ");
    let mut args: Vec<&str> = Vec::with_capacity(val_vec.len() + 1);
    args.push(publication_key);
    for v in &val_vec {
        args.push(v.as_str());
    }

    // 1. Summaries
    let mut summary_by_val: BTreeMap<String, CharacterSummary> = BTreeMap::new();
    let sum_sql = format!(
        "SELECT i.value AS identifier_value, i.namespace_key AS namespace,
                c.codepoint, c.hex, c.char_text, c.radical_id, c.stroke_count,
                c.freq_score, c.charset_mask, c.jis_level, c.license_layer
         FROM search_characters c
         JOIN identifiers i ON i.id = c.identifier_id
         WHERE c.publication_key = ?1 AND i.namespace_key = 'unicode' AND i.value IN ({ph})"
    );
    for row in rows::<CharacterSummary>(db, &sum_sql, &args).await? {
        summary_by_val.insert(row.identifier_value.clone(), row);
    }

    // 2. Japanese readings (on / kun)
    #[derive(Deserialize)]
    struct BatchReadingRow {
        ident: String,
        reading_type: String,
        reading_value: String,
        normalized_value: String,
        language: String,
        match_priority: i32,
        license_layer: String,
    }
    let lc_r = layer_clause("r", layer);
    let mut readings_by_val: BTreeMap<String, Vec<ReadingRow>> = BTreeMap::new();
    let read_sql = format!(
        "SELECT i.value AS ident, r.reading_type, r.reading_value, r.normalized_value,
                r.language, r.match_priority, r.license_layer
         FROM search_readings r
         JOIN identifiers i ON i.id = r.identifier_id
         WHERE r.publication_key = ?1 AND i.namespace_key = 'unicode'
           AND i.value IN ({ph}) AND r.reading_type IN ('on', 'kun'){lc_r}
         ORDER BY r.reading_type, r.match_priority, r.reading_value"
    );
    for r in rows::<BatchReadingRow>(db, &read_sql, &args).await? {
        let entry = readings_by_val.entry(r.ident).or_default();
        if entry.len() < 16 {
            entry.push(ReadingRow {
                reading_type: r.reading_type,
                reading_value: r.reading_value,
                normalized_value: r.normalized_value,
                language: r.language,
                match_priority: r.match_priority,
                license_layer: r.license_layer,
            });
        }
    }

    // 3. Meanings
    #[derive(Deserialize)]
    struct BatchMeaningRow {
        ident: String,
        meaning_text: String,
        language: String,
        license_layer: String,
    }
    let lc_m = layer_clause("m", layer);
    let mut meanings_by_val: BTreeMap<String, Vec<MeaningRow>> = BTreeMap::new();
    let mean_sql = format!(
        "SELECT i.value AS ident, m.meaning_text, m.language, m.license_layer
         FROM identifiers i
         CROSS JOIN search_meanings m ON m.identifier_id = i.id
         WHERE m.publication_key = ?1 AND i.namespace_key = 'unicode'
           AND i.value IN ({ph}){lc_m}
         ORDER BY m.id"
    );
    for m in rows::<BatchMeaningRow>(db, &mean_sql, &args).await? {
        let entry = meanings_by_val.entry(m.ident).or_default();
        if entry.len() < 4 {
            entry.push(MeaningRow {
                meaning_text: m.meaning_text,
                language: m.language,
                license_layer: m.license_layer,
            });
        }
    }

    // 4. IVS sequences
    let lc_s = layer_clause("s", layer);
    let cp_list = base_cps
        .iter()
        .map(u32::to_string)
        .collect::<Vec<_>>()
        .join(", ");
    let mut ivs_by_base: BTreeMap<u32, Vec<IvsRow>> = BTreeMap::new();
    let ivs_sql = format!(
        "SELECT s.base_cp, s.vs_cp, s.collection, s.figure_code, s.license_layer
         FROM search_ivd_sequences s
         WHERE s.publication_key = ?1 AND s.base_cp IN ({cp_list}){lc_s}
         ORDER BY s.vs_cp, s.collection"
    );
    for ivs in rows::<IvsRow>(db, &ivs_sql, &[publication_key]).await? {
        ivs_by_base.entry(ivs.base_cp).or_default().push(ivs);
    }

    // 5. Variant cluster members
    #[derive(Deserialize)]
    struct BatchClusterRow {
        src_val: String,
        member_value: String,
    }
    let mut cluster_by_val: BTreeMap<String, Vec<String>> = BTreeMap::new();
    let cl_sql = format!(
        "SELECT m1.member_value AS src_val, m2.member_value
         FROM search_cluster_members m1
         JOIN search_cluster_members m2
           ON m2.publication_key = m1.publication_key
          AND m2.representative_value = m1.representative_value
         WHERE m1.publication_key = ?1 AND m1.member_value IN ({ph})
         ORDER BY m2.member_value"
    );
    for c in rows::<BatchClusterRow>(db, &cl_sql, &args).await? {
        cluster_by_val.entry(c.src_val).or_default().push(c.member_value);
    }

    let mut out = Vec::with_capacity(capped.len());
    for ((base, _vs), id_str) in capped.into_iter().zip(id_strings) {
        let base_val = format_codepoint(base);
        out.push(CharacterDetailResponse {
            publication_key: publication_key.to_owned(),
            namespace: "unicode".to_owned(),
            value: id_str,
            summary: summary_by_val.get(&base_val).cloned(),
            block_name: None,
            readings: readings_by_val.get(&base_val).cloned().unwrap_or_default(),
            meanings: meanings_by_val.get(&base_val).cloned().unwrap_or_default(),
            admin_codes: Vec::new(),
            dict_refs: Vec::new(),
            ivs_sequences: ivs_by_base.get(&base).cloned().unwrap_or_default(),
            shrinkmaps: Vec::new(),
            reverse_shrinkmaps: Vec::new(),
            reverse_shrinkmap_total: 0,
            ids_strings: Vec::new(),
            components: Vec::new(),
            hans_hant: Vec::new(),
            confusables: Vec::new(),
            stroke_sequence: None,
            relations: Vec::new(),
            cluster: cluster_by_val.get(&base_val).cloned().unwrap_or_default(),
            variant_edges: Vec::new(),
            attribution: Vec::new(),
        });
    }
    Ok(out)
}



