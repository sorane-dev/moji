use std::collections::BTreeMap;
use std::path::Path;

use rusqlite::{Connection, OpenFlags, params};
use serde::Serialize;

use crate::{Result, query_counts};

#[derive(Debug, Serialize)]
pub struct CountDiff {
    pub metric: &'static str,
    pub candidate: usize,
    pub baseline: Option<usize>,
}

#[derive(Debug, Serialize)]
pub struct ClusterOverlap {
    pub candidate_members: usize,
    pub baseline_members: usize,
    pub shared_members: usize,
    pub same_group_pairs_matched: usize,
    pub same_group_pairs_total: usize,
}

#[derive(Debug, Serialize)]
pub struct DiffReport {
    pub publication_key: String,
    pub counts: Vec<CountDiff>,
    pub cluster_overlap: Option<ClusterOverlap>,
}

fn count_table_opt(conn: &Connection, table: &str) -> Option<usize> {
    let sql = format!("SELECT COUNT(*) FROM {table}");
    conn.query_row(&sql, [], |r| r.get::<_, i64>(0))
        .ok()
        .map(|n| n as usize)
}

fn load_baseline_clusters_from_db(conn: &Connection) -> BTreeMap<String, String> {
    let mut map = BTreeMap::new();
    let sql = "SELECT c.codepoint_hex, CAST(vc.cluster_id AS TEXT)
               FROM variant_clusters vc
               JOIN characters c ON c.id = vc.character_id";
    let Ok(mut stmt) = conn.prepare(sql) else {
        return map;
    };
    let Ok(rows) = stmt.query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?)))
    else {
        return map;
    };
    for (hex, cid) in rows.flatten() {
        map.insert(format!("U+{hex}"), cid);
    }
    map
}

fn load_candidate_clusters(conn: &Connection, publication_key: &str) -> Result<BTreeMap<String, String>> {
    let mut map = BTreeMap::new();
    let mut stmt = conn.prepare(
        "SELECT member_value, representative_value
         FROM search_cluster_members WHERE publication_key = ?1",
    )?;
    for row in stmt.query_map(params![publication_key], |r| {
        Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?))
    })? {
        let (m, rep) = row?;
        map.insert(m, rep);
    }
    Ok(map)
}

/// Compares a candidate `moji` register against a baseline `gjs.db` (read-only).
pub fn eval_diff(
    candidate: &Connection,
    publication_key: &str,
    baseline_db_path: &Path,
) -> Result<DiffReport> {
    let base = Connection::open_with_flags(baseline_db_path, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let c = query_counts(candidate, publication_key)?;

    let counts = vec![
        CountDiff {
            metric: "characters",
            candidate: c.characters,
            baseline: count_table_opt(&base, "characters"),
        },
        CountDiff {
            metric: "readings",
            candidate: c.readings,
            baseline: count_table_opt(&base, "readings"),
        },
        CountDiff {
            metric: "meanings",
            candidate: c.meanings,
            baseline: count_table_opt(&base, "meanings"),
        },
        CountDiff {
            metric: "admin_codes",
            candidate: c.admin_codes,
            baseline: count_table_opt(&base, "admin_codes"),
        },
        CountDiff {
            metric: "dict_refs",
            candidate: c.dict_refs,
            baseline: count_table_opt(&base, "dictionary_references"),
        },
        CountDiff {
            metric: "ivd_sequences",
            candidate: c.ivd_sequences,
            baseline: count_table_opt(&base, "ivd_sequences"),
        },
        CountDiff {
            metric: "shrinkmaps",
            candidate: c.shrinkmaps,
            baseline: match (
                count_table_opt(&base, "mj_shrinkmap"),
                count_table_opt(&base, "tk_shrinkmap"),
            ) {
                (Some(a), Some(b)) => Some(a + b),
                (Some(a), None) => Some(a),
                (None, Some(b)) => Some(b),
                _ => None,
            },
        },
        CountDiff {
            metric: "variant_edges",
            candidate: c.variant_edges,
            baseline: count_table_opt(&base, "variant_relations"),
        },
        CountDiff {
            metric: "components",
            candidate: c.components,
            baseline: count_table_opt(&base, "mj_elements"),
        },
        CountDiff {
            metric: "ids_entries",
            candidate: c.ids_entries,
            baseline: count_table_opt(&base, "ids_entries"),
        },
        CountDiff {
            metric: "hentaigana",
            candidate: c.hentaigana,
            baseline: count_table_opt(&base, "hentaigana"),
        },
    ];

    let cand_clusters = load_candidate_clusters(candidate, publication_key)?;
    let base_clusters = load_baseline_clusters_from_db(&base);

    let shared: Vec<&String> = cand_clusters
        .keys()
        .filter(|k| base_clusters.contains_key(*k))
        .collect();

    // Check pairwise co-membership within each candidate cluster for shared members.
    let mut groups: BTreeMap<&str, Vec<&String>> = BTreeMap::new();
    for m in &shared {
        let rep = cand_clusters[*m].as_str();
        groups.entry(rep).or_default().push(*m);
    }
    let mut total_pairs = 0usize;
    let mut matched_pairs = 0usize;
    for members in groups.values() {
        for i in 0..members.len() {
            for j in (i + 1)..members.len() {
                total_pairs += 1;
                if base_clusters[members[i]] == base_clusters[members[j]] {
                    matched_pairs += 1;
                }
            }
        }
    }

    let cluster_overlap = Some(ClusterOverlap {
        candidate_members: cand_clusters.len(),
        baseline_members: base_clusters.len(),
        shared_members: shared.len(),
        same_group_pairs_matched: matched_pairs,
        same_group_pairs_total: total_pairs,
    });

    Ok(DiffReport {
        publication_key: publication_key.to_owned(),
        counts,
        cluster_overlap,
    })
}
