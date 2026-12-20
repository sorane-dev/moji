use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

use moji_search_core::license::{Attribution, LicenseLayer};
use rusqlite::{Connection, params};
use serde::Serialize;

use crate::Result;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RelateSlice {
    Variants,
    Core,
}

impl RelateSlice {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Variants => "variants",
            Self::Core => "core",
        }
    }
}

#[derive(Debug, Serialize)]
pub struct RelateCharNode {
    pub id: i64,
    pub value: String,
    pub hex: String,
    pub ch: Option<String>,
    pub stroke: Option<i64>,
    pub rad: Option<i64>,
    pub freq: f64,
    pub mask: i64,
    pub cluster: Option<String>,
}

#[derive(Debug, Serialize)]
pub struct RelateReadingNode {
    pub key: String,
    pub reading_type: String,
    pub val: String,
    pub norm: String,
}

#[derive(Debug, Serialize)]
pub struct RelateVariantEdge {
    pub s: i64,
    pub t: i64,
    pub kind: String,
    pub directed: i64,
    pub src: String,
    pub claim_id: i64,
    pub license_layer: String,
}

#[derive(Debug, Serialize)]
pub struct RelateReadingEdge {
    pub cid: i64,
    pub rkey: String,
}

#[derive(Debug, Serialize)]
pub struct RelateExportPayload {
    pub publication_key: String,
    pub slice: &'static str,
    pub license_layer: &'static str,
    pub nodes: Vec<RelateCharNode>,
    pub readings: Vec<RelateReadingNode>,
    pub reading_edges: Vec<RelateReadingEdge>,
    pub variant_edges: Vec<RelateVariantEdge>,
    pub separated_pairs: Vec<(String, String)>,
    pub attributions: Vec<Attribution>,
}

#[derive(Debug, Serialize)]
pub struct RelateManifest {
    pub publication_key: String,
    pub slice: &'static str,
    pub license_layer: &'static str,
    pub data_file: String,
    pub checkpoint_format_note: &'static str,
    pub indexes: Vec<&'static str>,
    pub node_count: usize,
    pub reading_count: usize,
    pub variant_edge_count: usize,
    pub reading_edge_count: usize,
    pub separated_pair_count: usize,
    pub load_cypher: Vec<&'static str>,
}

/// Exports a deterministic JSON slice and manifest ready for `@relate/relate-wasm`
/// in the browser Web Worker or conversion into a JSON-checkpoint `.rl` bundle.
pub fn export_relate_bundle(
    conn: &Connection,
    publication_key: &str,
    slice: RelateSlice,
    layer: Option<LicenseLayer>,
    out_dir: &Path,
) -> Result<(String, RelateManifest)> {
    fs::create_dir_all(out_dir)?;
    let layer_label = layer.map_or("all", LicenseLayer::as_str);
    let layer_filter_e = match layer {
        Some(l) => format!(" AND e.license_layer = '{}'", l.as_str()),
        None => String::new(),
    };
    let layer_filter_r = match layer {
        Some(l) => format!(" AND r.license_layer = '{}'", l.as_str()),
        None => String::new(),
    };
    let layer_filter_a = match layer {
        Some(l) => format!(" AND license_layer = '{}'", l.as_str()),
        None => String::new(),
    };

    // Load cluster representatives map
    let mut rep_map: BTreeMap<String, String> = BTreeMap::new();
    let mut rep_stmt = conn.prepare(
        "SELECT member_value, representative_value FROM search_cluster_members WHERE publication_key = ?1",
    )?;
    for row in rep_stmt.query_map(params![publication_key], |r| {
        Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?))
    })? {
        let (m, rep) = row?;
        rep_map.insert(m, rep);
    }

    // Load variant edges
    let edge_sql = format!(
        "SELECT e.from_id, e.to_id, e.kind, e.directed, e.source_key, e.claim_id, e.license_layer
         FROM search_variant_edges e
         WHERE e.publication_key = ?1{layer_filter_e}
         ORDER BY e.from_id, e.to_id, e.kind, e.claim_id"
    );
    let mut variant_edges = Vec::new();
    let mut edge_stmt = conn.prepare(&edge_sql)?;
    for row in edge_stmt.query_map(params![publication_key], |r| {
        Ok(RelateVariantEdge {
            s: r.get(0)?,
            t: r.get(1)?,
            kind: r.get(2)?,
            directed: r.get(3)?,
            src: r.get(4)?,
            claim_id: r.get(5)?,
            license_layer: r.get(6)?,
        })
    })? {
        variant_edges.push(row?);
    }

    // Collect nodes
    let mut nodes_map: BTreeMap<i64, RelateCharNode> = BTreeMap::new();
    let mut char_stmt = conn.prepare(
        "SELECT c.identifier_id, i.value, c.hex, c.char_text, c.stroke_count,
                c.radical_id, c.freq_score, c.charset_mask
         FROM search_characters c
         JOIN identifiers i ON i.id = c.identifier_id
         WHERE c.publication_key = ?1
         ORDER BY c.identifier_id",
    )?;
    for row in char_stmt.query_map(params![publication_key], |r| {
        let val: String = r.get(1)?;
        let cluster = rep_map.get(&val).cloned();
        Ok(RelateCharNode {
            id: r.get(0)?,
            value: val,
            hex: r.get(2)?,
            ch: r.get(3)?,
            stroke: r.get(4)?,
            rad: r.get(5)?,
            freq: r.get(6)?,
            mask: r.get(7)?,
            cluster,
        })
    })? {
        let n = row?;
        nodes_map.insert(n.id, n);
    }

    let mut nodes = Vec::new();
    let mut readings = Vec::new();
    let mut reading_edges = Vec::new();

    match slice {
        RelateSlice::Variants => {
            let mut keep_ids = std::collections::BTreeSet::new();
            for e in &variant_edges {
                keep_ids.insert(e.s);
                keep_ids.insert(e.t);
            }
            for id in keep_ids {
                if let Some(node) = nodes_map.remove(&id) {
                    nodes.push(node);
                }
            }
        }
        RelateSlice::Core => {
            // Core slice keeps Joyo/Jinmei chars if flagged, or all chars present when dataset is small.
            let any_flagged = nodes_map.values().any(|n| (n.mask & 3) != 0);
            let keep_ids: std::collections::BTreeSet<i64> = nodes_map
                .iter()
                .filter(|(_, n)| !any_flagged || (n.mask & 3) != 0)
                .map(|(id, _)| *id)
                .collect();
            variant_edges.retain(|e| keep_ids.contains(&e.s) && keep_ids.contains(&e.t));
            for id in &keep_ids {
                if let Some(node) = nodes_map.remove(id) {
                    nodes.push(node);
                }
            }
            let r_sql = format!(
                "SELECT r.identifier_id, r.reading_type, r.reading_value, r.normalized_value
                 FROM search_readings r
                 WHERE r.publication_key = ?1{layer_filter_r}
                 ORDER BY r.identifier_id, r.reading_type, r.reading_value"
            );
            let mut r_map: BTreeMap<String, RelateReadingNode> = BTreeMap::new();
            let mut r_stmt = conn.prepare(&r_sql)?;
            for row in r_stmt.query_map(params![publication_key], |r| {
                Ok((
                    r.get::<_, i64>(0)?,
                    r.get::<_, String>(1)?,
                    r.get::<_, String>(2)?,
                    r.get::<_, String>(3)?,
                ))
            })? {
                let (cid, rt, val, norm) = row?;
                if !keep_ids.contains(&cid) {
                    continue;
                }
                let key = format!("{rt}:{val}");
                r_map.entry(key.clone()).or_insert_with(|| RelateReadingNode {
                    key: key.clone(),
                    reading_type: rt,
                    val,
                    norm,
                });
                reading_edges.push(RelateReadingEdge { cid, rkey: key });
            }
            readings = r_map.into_values().collect();
        }
    }

    // Separated pairs
    let mut sep_stmt = conn.prepare(
        "SELECT first_value, second_value FROM variant_cluster_separations
         WHERE publication_key = ?1 ORDER BY first_value, second_value",
    )?;
    let separated_pairs: Vec<(String, String)> = sep_stmt
        .query_map(params![publication_key], |r| {
            Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?))
        })?
        .collect::<std::result::Result<Vec<_>, _>>()?;

    // Attributions
    let attr_sql = format!(
        "SELECT source_key, source_version, terms, attribution_text, landing_url, license_layer
         FROM search_publication_attributions
         WHERE publication_key = ?1{layer_filter_a}
         ORDER BY license_layer, source_key"
    );
    let mut attr_stmt = conn.prepare(&attr_sql)?;
    let attributions: Vec<Attribution> = attr_stmt
        .query_map(params![publication_key], |r| {
            Ok(Attribution {
                source_key: r.get(0)?,
                source_version: r.get(1)?,
                terms: r.get(2)?,
                attribution_text: r.get(3)?,
                landing_url: r.get(4)?,
                license_layer: r.get(5)?,
            })
        })?
        .collect::<std::result::Result<Vec<_>, _>>()?;

    let data_file = format!("moji-relate-{publication_key}-{}.json", slice.as_str());
    let manifest_file = format!(
        "moji-relate-{publication_key}-{}.manifest.json",
        slice.as_str()
    );

    let payload = RelateExportPayload {
        publication_key: publication_key.to_owned(),
        slice: slice.as_str(),
        license_layer: layer_label,
        nodes,
        readings,
        reading_edges,
        variant_edges,
        separated_pairs,
        attributions,
    };
    let manifest = RelateManifest {
        publication_key: publication_key.to_owned(),
        slice: slice.as_str(),
        license_layer: layer_label,
        data_file: data_file.clone(),
        checkpoint_format_note: "For browser @relate/relate-wasm openBundle(), convert native .rl bundles with JSON checkpoint (`relate clone --to-snapshot-format json`); Parquet checkpoints are unsupported on wasm32.",
        indexes: vec![
            "CREATE INDEX ON :Character(cid)",
            "CREATE INDEX ON :Character(hex)",
            "CREATE INDEX ON :Reading(key)",
        ],
        node_count: payload.nodes.len(),
        reading_count: payload.readings.len(),
        variant_edge_count: payload.variant_edges.len(),
        reading_edge_count: payload.reading_edges.len(),
        separated_pair_count: payload.separated_pairs.len(),
        load_cypher: vec![
            "UNWIND $rows AS r CREATE (:Character {cid: r.id, value: r.value, hex: r.hex, ch: r.ch, stroke: r.stroke, rad: r.rad, freq: r.freq, mask: r.mask, cluster: r.cluster})",
            "UNWIND $rows AS r CREATE (:Reading {key: r.key, type: r.reading_type, val: r.val, norm: r.norm})",
            "UNWIND $rows AS r MATCH (c:Character {cid: r.cid}), (rd:Reading {key: r.rkey}) CREATE (c)-[:HAS_READING]->(rd)",
            "UNWIND $rows AS r MATCH (a:Character {cid: r.s}), (b:Character {cid: r.t}) CREATE (a)-[:VARIANT_OF {kind: r.kind, directed: r.directed, src: r.src, claim_id: r.claim_id, license_layer: r.license_layer}]->(b)",
        ],
    };

    fs::write(out_dir.join(&data_file), serde_json::to_string(&payload)?)?;
    fs::write(
        out_dir.join(&manifest_file),
        serde_json::to_string_pretty(&manifest)?,
    )?;

    Ok((data_file, manifest))
}
