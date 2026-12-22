//! Primary-source ingest pipeline and D1 SQL exporter for moji Kanji search.
//!
//! Builds reproducible versioned SQLite registers (`db/migrations/0001..0007`)
//! with explicit `base` (SA-free) vs `mj-cc-by-sa` (CC BY-SA 2.1 JP) separation.

pub mod codemap;
pub mod components;
pub mod eval_diff;
pub mod export;
pub mod gj;
pub mod hentaigana;
pub mod ivd;
pub mod joyo_jinmei;
pub mod mj_layer;
pub mod mj_list;
pub mod relate;
pub mod schema;
pub mod substitute_map;
pub mod ucd;
pub mod unihan;
pub mod variants;
pub mod xlsx;

use std::path::Path;

use moji_search_core::license::LicenseLayer;
use rusqlite::{Connection, params};
use thiserror::Error;

#[derive(Debug, Error)]
pub enum IngestError {
    #[error("SQLite error: {0}")]
    Sqlite(#[from] rusqlite::Error),
    #[error("I/O error: {0}")]
    Io(#[from] std::io::Error),
    #[error("ZIP error: {0}")]
    Zip(#[from] zip::result::ZipError),
    #[error("JSON error: {0}")]
    Json(#[from] serde_json::Error),
    #[error("Invalid data: {0}")]
    Invalid(String),
}

pub type Result<T> = std::result::Result<T, IngestError>;

#[derive(Debug, Clone)]
pub struct BuildOptions {
    pub publication_key: String,
    pub label: String,
    pub include_mj_cc_by_sa: bool,
    /// Opt-in flag for `cjkvi-ids/ids.txt` (CHISE upstream / GPLv2 review note).
    pub include_ids: bool,
    pub activate: bool,
}

#[derive(Debug, Default, Clone)]
pub struct BuildReport {
    pub characters: usize,
    pub blocks: usize,
    pub readings: usize,
    pub meanings: usize,
    pub admin_codes: usize,
    pub ivs_admin_codes: usize,
    pub dict_refs: usize,
    pub ids_entries: usize,
    pub components: usize,
    pub ivd_collections: usize,
    pub ivd_sequences: usize,
    pub variant_edges: usize,
    pub variant_closures: usize,
    pub cluster_members: usize,
    pub shrinkmaps: usize,
    pub hentaigana: usize,
}

/// Ensures a namespace exists and returns its key.
pub(crate) fn ensure_namespace(
    conn: &Connection,
    key: &str,
    scheme: &str,
    is_public: bool,
) -> Result<()> {
    conn.execute(
        "INSERT OR IGNORE INTO namespaces (key, scheme, owner_key, collection, version, is_public)
         VALUES (?1, ?2, '', '', '', ?3)",
        params![key, scheme, i32::from(is_public)],
    )?;
    Ok(())
}

/// Ensures an identifier exists and returns its integer ID.
pub(crate) fn ensure_identifier(conn: &Connection, namespace_key: &str, value: &str) -> Result<i64> {
    conn.prepare_cached(
        "INSERT OR IGNORE INTO identifiers (namespace_key, value) VALUES (?1, ?2)",
    )?
    .execute(params![namespace_key, value])?;
    let id: i64 = conn
        .prepare_cached("SELECT id FROM identifiers WHERE namespace_key = ?1 AND value = ?2")?
        .query_row(params![namespace_key, value], |row| row.get(0))?;
    Ok(id)
}

/// Ensures a source snapshot exists and returns its ID.
#[allow(clippy::too_many_arguments)]
pub(crate) fn ensure_snapshot(
    conn: &Connection,
    source_key: &str,
    version: &str,
    artifact: &str,
    uri: Option<&str>,
    sha256: &str,
    terms: &str,
    permits_public_index: bool,
) -> Result<i64> {
    conn.execute(
        "INSERT OR IGNORE INTO source_snapshots
         (source_key, version, artifact, uri, sha256, terms, permits_public_index)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)",
        params![
            source_key,
            version,
            artifact,
            uri,
            sha256,
            terms,
            i32::from(permits_public_index),
        ],
    )?;
    let id: i64 = conn.query_row(
        "SELECT id FROM source_snapshots
         WHERE source_key = ?1 AND version = ?2 AND artifact = ?3 AND sha256 = ?4",
        params![source_key, version, artifact, sha256],
        |row| row.get(0),
    )?;
    Ok(id)
}

/// Records an attribution entry for a publication & license layer.
#[allow(clippy::too_many_arguments)]
pub(crate) fn register_attribution(
    conn: &Connection,
    publication_key: &str,
    layer: LicenseLayer,
    source_key: &str,
    source_version: &str,
    terms: &str,
    attribution_text: &str,
    landing_url: Option<&str>,
) -> Result<()> {
    conn.execute(
        "INSERT OR REPLACE INTO search_publication_attributions
         (publication_key, license_layer, source_key, source_version, terms, attribution_text, landing_url)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)",
        params![
            publication_key,
            layer.as_str(),
            source_key,
            source_version,
            terms,
            attribution_text,
            landing_url,
        ],
    )?;
    Ok(())
}

/// Deterministic placeholder SHA-256 hex for synthetic/unpinned local inputs when
/// caller does not supply a digest from `data/sources.json`.
pub(crate) fn synthetic_sha256(seed: &str) -> String {
    // 64 lowercase hex digits derived deterministically via FNV-1a folds.
    let mut out = String::with_capacity(64);
    for round in 0u64..4 {
        let mut h: u64 = 0xcbf29ce484222325 ^ round.wrapping_mul(0x9e3779b97f4a7c15);
        for b in seed.bytes() {
            h ^= u64::from(b);
            h = h.wrapping_mul(0x100000001b3);
        }
        out.push_str(&format!("{h:016x}"));
    }
    out
}

/// Runs the full Phase 1 build pipeline against an `originals` directory.
pub fn build_register(
    conn: &mut Connection,
    originals: &Path,
    opts: &BuildOptions,
) -> Result<BuildReport> {
    schema::apply_all(conn)?;
    let tx = conn.transaction()?;

    ensure_namespace(&tx, "unicode", "unicode", true)?;
    ensure_namespace(&tx, "mj", "mj", true)?;
    ensure_namespace(&tx, "gj", "gj", true)?;
    tx.execute(
        "INSERT OR IGNORE INTO publications (key, policy_version) VALUES (?1, 'phase1-v1')",
        params![opts.publication_key],
    )?;
    tx.execute(
        "INSERT OR REPLACE INTO search_versions (publication_key, label) VALUES (?1, ?2)",
        params![opts.publication_key, opts.label],
    )?;
    if opts.activate {
        tx.execute(
            "INSERT INTO search_active_version (slot, publication_key) VALUES (1, ?1)
             ON CONFLICT (slot) DO UPDATE SET publication_key = excluded.publication_key",
            params![opts.publication_key],
        )?;
    }

    // Seed built-in 214 Kangxi radicals.
    ucd::seed_radicals(&tx, &opts.publication_key)?;

    // UCD Blocks.txt + UnicodeData.txt
    let ucd_dir = originals.join("unicode-ucd");
    let blocks_path = ucd_dir.join("Blocks.txt");
    if blocks_path.exists() {
        ucd::import_blocks(&tx, &opts.publication_key, &blocks_path)?;
    }
    let ucd_path = ucd_dir.join("UnicodeData.txt");
    if ucd_path.exists() {
        ucd::import_unicode_data(&tx, &opts.publication_key, &ucd_path)?;
    }

    // Unihan.zip (or extracted directory)
    let unihan_dir = originals.join("unicode-unihan");
    let unihan_zip = unihan_dir.join("Unihan.zip");
    if unihan_zip.exists() || unihan_dir.join("Unihan_Readings.txt").exists() {
        unihan::import_unihan(&tx, &opts.publication_key, &unihan_dir)?;
    }

    // IVD
    let ivd_dir = originals.join("unicode-ivd");
    if ivd_dir.join("IVD_Collections.txt").exists() || ivd_dir.join("IVD_Sequences.txt").exists() {
        ivd::import_ivd(&tx, &opts.publication_key, &ivd_dir)?;
    }

    // OSS base variants (Mozc / OpenCC / NIJL) & optional UTS #39 confusables
    variants::import_oss_variants(&tx, &opts.publication_key, originals)?;
    variants::import_confusables(&tx, &opts.publication_key, originals)?;

    // Official base-layer Japanese character lists (常用漢字表, 人名用漢字, 行政事務標準文字 GJ)
    joyo_jinmei::import_joyo(&tx, &opts.publication_key, originals)?;
    joyo_jinmei::import_jinmei(&tx, &opts.publication_key, originals)?;
    gj::import_gj(&tx, &opts.publication_key, originals)?;
    substitute_map::import_gj_substitute_map(&tx, &opts.publication_key, originals)?;

    // MJ element decomposition (`mjdc.comp.xml`, CC BY 4.0 per bundled XSD)
    components::import_mj_components(&tx, &opts.publication_key, originals)?;

    // Optional CJKVI IDS (`ids.txt`, opt-in due to CHISE upstream / GPLv2 conditions)
    if opts.include_ids {
        components::import_cjkvi_ids(&tx, &opts.publication_key, originals)?;
    }

    // Optional MJ CC BY-SA 2.1 JP layer
    if opts.include_mj_cc_by_sa {
        mj_list::import_mj_list(&tx, &opts.publication_key, originals)?;
        mj_layer::import_mj_shrinkmaps(&tx, &opts.publication_key, originals)?;
        substitute_map::import_mj_substitute_map(&tx, &opts.publication_key, originals)?;
        hentaigana::import_hentaigana(&tx, &opts.publication_key, originals)?;
    }

    // Composite deterministic frequency score combining Unihan kFrequency/kGradeLevel
    // with official Japanese character set membership (Joyo > Jinmei > JIS levels).
    compute_frequency_scores(&tx, &opts.publication_key)?;

    // Clusters & transitive closures (computed after all active layers are imported,
    // so --layer base uses only base edges while --layer all also includes mj_substitution).
    variants::build_clusters_and_closures(&tx, &opts.publication_key)?;

    let report = query_counts(&tx, &opts.publication_key)?;
    tx.commit()?;
    Ok(report)
}

/// Applies deterministic charset/JIS ranking weights on top of Unihan `kFrequency`/`kGradeLevel`
/// signals so reading, stroke, and radical listings surface everyday Japanese kanji first.
fn compute_frequency_scores(conn: &Connection, publication_key: &str) -> Result<()> {
    conn.execute(
        "UPDATE search_characters
         SET freq_score = freq_score
             + CASE WHEN (charset_mask & 1) <> 0 THEN 40.0 ELSE 0.0 END
             + CASE WHEN (charset_mask & 2) <> 0 THEN 20.0 ELSE 0.0 END
             + CASE jis_level
                 WHEN 1 THEN 25.0
                 WHEN 2 THEN 15.0
                 WHEN 3 THEN 8.0
                 WHEN 4 THEN 4.0
                 ELSE 0.0
               END
             + CASE WHEN (charset_mask & 8) <> 0 THEN 2.0 ELSE 0.0 END
             + CASE WHEN (charset_mask & 16) <> 0 THEN 1.0 ELSE 0.0 END
         WHERE publication_key = ?1",
        params![publication_key],
    )?;
    Ok(())
}

pub fn query_counts(conn: &Connection, publication_key: &str) -> Result<BuildReport> {
    let count = |table: &str| -> Result<usize> {
        let sql = format!("SELECT COUNT(*) FROM {table} WHERE publication_key = ?1");
        let n: i64 = conn.query_row(&sql, params![publication_key], |r| r.get(0))?;
        Ok(n as usize)
    };
    Ok(BuildReport {
        characters: count("search_characters")?,
        blocks: count("search_unicode_blocks")?,
        readings: count("search_readings")?,
        meanings: count("search_meanings")?,
        admin_codes: count("search_admin_codes")?,
        ivs_admin_codes: count("search_ivs_admin_codes")?,
        dict_refs: count("search_dict_refs")?,
        ids_entries: count("search_ids")?,
        components: count("search_components")?,
        ivd_collections: count("search_ivd_collections")?,
        ivd_sequences: count("search_ivd_sequences")?,
        variant_edges: count("search_variant_edges")?,
        variant_closures: count("search_variant_closures")?,
        cluster_members: count("search_cluster_members")?,
        shrinkmaps: count("search_shrinkmaps")?,
        hentaigana: count("search_hentaigana")?,
    })
}
