use std::collections::{BTreeMap, BTreeSet, VecDeque};
use std::fs;
use std::path::Path;

use moji_search_core::detect::{format_codepoint, format_hex};
use moji_search_core::license::LicenseLayer;
use rusqlite::{Connection, params};

use crate::{Result, ensure_identifier, ensure_snapshot, register_attribution, synthetic_sha256};

fn ensure_char(conn: &Connection, publication_key: &str, ch: char) -> Result<i64> {
    let cp = ch as u32;
    let val = format_codepoint(cp);
    let ident_id = ensure_identifier(conn, "unicode", &val)?;
    conn.execute(
        "INSERT OR IGNORE INTO search_characters
         (publication_key, identifier_id, codepoint, hex, char_text, plane, license_layer)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6, 'base')",
        params![
            publication_key,
            ident_id,
            i64::from(cp),
            format_hex(cp),
            ch.to_string(),
            i64::from(cp >> 16),
        ],
    )?;
    Ok(ident_id)
}

#[allow(clippy::too_many_arguments)]
fn add_pair_claim(
    conn: &Connection,
    publication_key: &str,
    snapshot_id: i64,
    locator: &str,
    raw_text: &str,
    predicate: &str,
    source_key: &str,
    from: char,
    to: char,
) -> Result<bool> {
    if from == to {
        return Ok(false);
    }
    let from_id = ensure_char(conn, publication_key, from)?;
    let to_id = ensure_char(conn, publication_key, to)?;
    let from_val = format_codepoint(from as u32);
    let to_val = format_codepoint(to as u32);
    conn.execute(
        "INSERT OR IGNORE INTO source_records (snapshot_id, locator, raw_text) VALUES (?1, ?2, ?3)",
        params![snapshot_id, locator, raw_text],
    )?;
    let record_id: i64 = conn.query_row(
        "SELECT id FROM source_records WHERE snapshot_id = ?1 AND locator = ?2",
        params![snapshot_id, locator],
        |r| r.get(0),
    )?;
    let claim_key = format!("{predicate}:{from_val}:{to_val}");
    conn.execute(
        "INSERT OR IGNORE INTO source_claims
         (record_id, parser_version, claim_key, source_predicate, literal_subject, literal_object, kind, subject_id, object_id)
         VALUES (?1, 'oss-variants-v1', ?2, ?3, ?4, ?5, 'variant_equivalent', ?6, ?7)",
        params![record_id, claim_key, predicate, from_val, to_val, from_id, to_id],
    )?;
    let claim_id: i64 = conn.query_row(
        "SELECT id FROM source_claims WHERE record_id = ?1 AND parser_version = 'oss-variants-v1' AND claim_key = ?2",
        params![record_id, claim_key],
        |r| r.get(0),
    )?;
    conn.execute(
        "INSERT OR IGNORE INTO publication_claims (publication_key, claim_id, status)
         VALUES (?1, ?2, 'included')",
        params![publication_key, claim_id],
    )?;
    let inserted = conn.execute(
        "INSERT OR IGNORE INTO search_variant_edges
         (publication_key, from_id, to_id, kind, claim_id, directed, source_key, license_layer)
         VALUES (?1, ?2, ?3, 'variant_equivalent', ?4, 0, ?5, 'base')",
        params![publication_key, from_id, to_id, claim_id, source_key],
    )?;
    Ok(inserted > 0)
}

pub fn import_oss_variants(
    conn: &Connection,
    publication_key: &str,
    originals: &Path,
) -> Result<usize> {
    let mut added = 0usize;

    // OpenCC JPShinjitaiCharacters.txt (Apache-2.0)
    let opencc = originals.join("opencc-variants/JPShinjitaiCharacters.txt");
    if opencc.exists() {
        let sha = synthetic_sha256("opencc-variants:JPShinjitaiCharacters.txt");
        let snap = ensure_snapshot(
            conn,
            "opencc-variants",
            "6aa8c54e",
            "JPShinjitaiCharacters.txt",
            Some("https://github.com/BYVoid/OpenCC"),
            &sha,
            "Apache-2.0",
            true,
        )?;
        conn.execute(
            "INSERT OR IGNORE INTO publication_inputs (publication_key, snapshot_id, parser_version)
             VALUES (?1, ?2, 'oss-variants-v1')",
            params![publication_key, snap],
        )?;
        register_attribution(
            conn,
            publication_key,
            LicenseLayer::Base,
            "opencc-variants",
            "6aa8c54e",
            "Apache-2.0",
            "OpenCC JPShinjitaiCharacters (Apache-2.0)",
            Some("https://github.com/BYVoid/OpenCC"),
        )?;
        let text = fs::read_to_string(opencc)?;
        for (i, line) in text.lines().enumerate() {
            let trimmed = line.trim();
            if trimmed.is_empty() || trimmed.starts_with('#') {
                continue;
            }
            let Some((left, right)) = trimmed.split_once('\t') else {
                continue;
            };
            let Some(from_ch) = left.chars().next() else {
                continue;
            };
            let locator = format!("JPShinjitaiCharacters.txt:line:{}", i + 1);
            for target in right.split_ascii_whitespace() {
                if let Some(to_ch) = target.chars().next()
                    && add_pair_claim(
                        conn,
                        publication_key,
                        snap,
                        &locator,
                        trimmed,
                        "opencc_jp_shinjitai",
                        "opencc-variants",
                        from_ch,
                        to_ch,
                    )?
                {
                    added += 1;
                }
            }
        }
    }

    // Mozc variant_rule.txt (BSD-3-Clause)
    let mozc = originals.join("mozc-variants/variant_rule.txt");
    if mozc.exists() {
        let sha = synthetic_sha256("mozc-variants:variant_rule.txt");
        let snap = ensure_snapshot(
            conn,
            "mozc-variants",
            "6ae94251",
            "variant_rule.txt",
            Some("https://github.com/google/mozc"),
            &sha,
            "BSD-3-Clause",
            true,
        )?;
        conn.execute(
            "INSERT OR IGNORE INTO publication_inputs (publication_key, snapshot_id, parser_version)
             VALUES (?1, ?2, 'oss-variants-v1')",
            params![publication_key, snap],
        )?;
        register_attribution(
            conn,
            publication_key,
            LicenseLayer::Base,
            "mozc-variants",
            "6ae94251",
            "BSD-3-Clause",
            "Google Mozc variant_rule.txt (BSD-3-Clause)",
            Some("https://github.com/google/mozc"),
        )?;
        let text = fs::read_to_string(mozc)?;
        for (i, line) in text.lines().enumerate() {
            let trimmed = line.trim();
            if trimmed.is_empty() || trimmed.starts_with('#') {
                continue;
            }
            let cols: Vec<&str> = trimmed.split('\t').collect();
            if cols.len() < 2 {
                continue;
            }
            let (Some(a), Some(b)) = (cols[0].chars().next(), cols[1].chars().next()) else {
                continue;
            };
            if cols[0].chars().count() == 1 && cols[1].chars().count() == 1 {
                let locator = format!("variant_rule.txt:line:{}", i + 1);
                if add_pair_claim(
                    conn,
                    publication_key,
                    snap,
                    &locator,
                    trimmed,
                    "mozc_variant",
                    "mozc-variants",
                    a,
                    b,
                )? {
                    added += 1;
                }
            }
        }
    }

    // NIJL kokusho_itaiji.sql (MIT) — CJK ideograph pairs only
    let nijl = originals.join("nijl-variants/kokusho_itaiji.sql");
    if nijl.exists() {
        let sha = synthetic_sha256("nijl-variants:kokusho_itaiji.sql");
        let snap = ensure_snapshot(
            conn,
            "nijl-variants",
            "0fe0da90",
            "kokusho_itaiji.sql",
            Some("https://github.com/kokubunken/kokusho-itaiji-search"),
            &sha,
            "MIT",
            true,
        )?;
        conn.execute(
            "INSERT OR IGNORE INTO publication_inputs (publication_key, snapshot_id, parser_version)
             VALUES (?1, ?2, 'oss-variants-v1')",
            params![publication_key, snap],
        )?;
        register_attribution(
            conn,
            publication_key,
            LicenseLayer::Base,
            "nijl-variants",
            "0fe0da90",
            "MIT",
            "国文学研究資料館 — 国書データベース異体字リスト（MIT）",
            Some("https://github.com/kokubunken/kokusho-itaiji-search"),
        )?;
        let text = fs::read_to_string(nijl)?;
        for (i, line) in text.lines().enumerate() {
            let trimmed = line.trim();
            let Some(rest) = trimmed
                .strip_prefix("INSERT INTO synonyms VALUES ('")
                .and_then(|s| s.strip_suffix("');"))
            else {
                continue;
            };
            let Some((left, right)) = rest.split_once("', '") else {
                continue;
            };
            let mut lc = left.chars();
            let mut rc = right.chars();
            let (Some(a), None, Some(b), None) = (lc.next(), lc.next(), rc.next(), rc.next())
            else {
                continue;
            };
            if is_cjk_ideograph(a) && is_cjk_ideograph(b) && a != b {
                let locator = format!("kokusho_itaiji.sql:line:{}", i + 1);
                if add_pair_claim(
                    conn,
                    publication_key,
                    snap,
                    &locator,
                    trimmed,
                    "nijl_itaiji",
                    "nijl-variants",
                    a,
                    b,
                )? {
                    added += 1;
                }
            }
        }
    }

    Ok(added)
}

fn is_cjk_ideograph(c: char) -> bool {
    let cp = c as u32;
    (0x3400..=0x4DBF).contains(&cp)
        || (0x4E00..=0x9FFF).contains(&cp)
        || (0xF900..=0xFAFF).contains(&cp)
        || (0x20000..=0x323AF).contains(&cp)
}

/// Audited Mozc `variant_rule.txt` false-positive pairs that represent distinct characters
/// (see `docs/kanji-search-full-build-audit.md` §4.1) and must stay separated in clusters.
pub const CURATED_MOZC_SEPARATIONS: &[(char, char)] = &[
    ('戝', '財'), // U+621D vs U+8CA1
    ('劵', '倦'), // U+52B5 vs U+5026
    ('偖', '扠'), // U+5056 vs U+6260
];

/// Returns canonical `(first_value, second_value)` pairs for `CURATED_MOZC_SEPARATIONS`.
pub fn curated_separation_set() -> BTreeSet<(String, String)> {
    let mut out = BTreeSet::new();
    for &(a, b) in CURATED_MOZC_SEPARATIONS {
        let av = format_codepoint(a as u32);
        let bv = format_codepoint(b as u32);
        let pair = if av <= bv { (av, bv) } else { (bv, av) };
        out.insert(pair);
    }
    out
}

/// Imports Unicode UTS #39 single-scalar confusable pairs (`confusables.txt`) if present
/// under `originals/unicode-security/confusables.txt` or `originals/unicode-ucd/confusables.txt`.
pub fn import_confusables(
    conn: &Connection,
    publication_key: &str,
    originals: &Path,
) -> Result<usize> {
    let candidates = [
        originals.join("unicode-security/confusables.txt"),
        originals.join("unicode-ucd/confusables.txt"),
    ];
    let Some(path) = candidates.into_iter().find(|p| p.exists()) else {
        return Ok(0);
    };
    let sha = synthetic_sha256("unicode-security:confusables.txt");
    let snap = ensure_snapshot(
        conn,
        "unicode-security",
        "18.0.0",
        "confusables.txt",
        Some("https://www.unicode.org/Public/18.0.0/security/confusables.txt"),
        &sha,
        "Unicode-3.0",
        true,
    )?;
    conn.execute(
        "INSERT OR IGNORE INTO publication_inputs (publication_key, snapshot_id, parser_version)
         VALUES (?1, ?2, 'uts39-v1')",
        params![publication_key, snap],
    )?;
    register_attribution(
        conn,
        publication_key,
        LicenseLayer::Base,
        "unicode-security",
        "18.0.0",
        "Unicode-3.0",
        "Unicode, Inc. — UTS #39 Confusables (Unicode License V3)",
        Some("https://www.unicode.org/reports/tr39/"),
    )?;
    let text = fs::read_to_string(path)?;
    let mut inserted_total = 0usize;
    for line in text.lines() {
        let content = line.split('#').next().unwrap_or("").trim();
        if content.is_empty() {
            continue;
        }
        let cols: Vec<&str> = content.split(';').map(str::trim).collect();
        if cols.len() < 2 {
            continue;
        }
        let src_tokens: Vec<&str> = cols[0].split_ascii_whitespace().collect();
        let dst_tokens: Vec<&str> = cols[1].split_ascii_whitespace().collect();
        if src_tokens.len() != 1 || dst_tokens.len() != 1 {
            continue;
        }
        let (Ok(src_cp), Ok(dst_cp)) = (
            u32::from_str_radix(src_tokens[0], 16),
            u32::from_str_radix(dst_tokens[0], 16),
        ) else {
            continue;
        };
        if src_cp == dst_cp {
            continue;
        }
        let (Some(src_ch), Some(dst_ch)) = (char::from_u32(src_cp), char::from_u32(dst_cp)) else {
            continue;
        };
        let src_id = ensure_char(conn, publication_key, src_ch)?;
        let dst_id = ensure_char(conn, publication_key, dst_ch)?;
        let inserted = conn
            .prepare_cached(
                "INSERT OR IGNORE INTO search_confusables
                 (publication_key, source_id, target_id, license_layer)
                 VALUES (?1, ?2, ?3, 'base')",
            )?
            .execute(params![publication_key, src_id, dst_id])?;
        inserted_total += inserted;
    }
    Ok(inserted_total)
}

/// Computes `search_cluster_members` and `search_variant_closures` (up to 4 hops)
/// from admitted variant edges while excluding separated pairs from both
/// `variant_cluster_separations` and `CURATED_MOZC_SEPARATIONS` (including removing
/// any Mozc edge that would indirectly bridge a separated pair).
pub fn build_clusters_and_closures(
    conn: &Connection,
    publication_key: &str,
) -> Result<(usize, usize)> {
    conn.execute(
        "DELETE FROM search_cluster_members WHERE publication_key = ?1",
        params![publication_key],
    )?;
    conn.execute(
        "DELETE FROM search_variant_closures WHERE publication_key = ?1",
        params![publication_key],
    )?;

    let mut sep_stmt = conn.prepare(
        "SELECT first_value, second_value FROM variant_cluster_separations WHERE publication_key = ?1",
    )?;
    let mut separated: BTreeSet<(String, String)> = curated_separation_set();
    for row in sep_stmt.query_map(params![publication_key], |r| {
        Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?))
    })? {
        let (a, b) = row?;
        let pair = if a <= b { (a, b) } else { (b, a) };
        separated.insert(pair);
    }

    let mut edge_stmt = conn.prepare(
        "SELECT e.from_id, i1.value, e.to_id, i2.value, e.source_key
         FROM search_variant_edges e
         JOIN identifiers i1 ON i1.id = e.from_id
         JOIN identifiers i2 ON i2.id = e.to_id
         WHERE e.publication_key = ?1
           AND e.kind IN (
               'variant_equivalent',
               'japanese_new_form',
               'traditional_variant',
               'simplified_variant',
               'semantic_variant',
               'compatibility_variant',
               'gj_substitution',
               'mj_substitution'
           )
           AND instr(i1.value, ' ') = 0
           AND instr(i2.value, ' ') = 0",
    )?;
    let mut adj: BTreeMap<i64, BTreeSet<i64>> = BTreeMap::new();
    let mut val_by_id: BTreeMap<i64, String> = BTreeMap::new();
    let mut id_by_val: BTreeMap<String, i64> = BTreeMap::new();
    let mut mozc_edges: Vec<(i64, i64)> = Vec::new();
    for row in edge_stmt.query_map(params![publication_key], |r| {
        Ok((
            r.get::<_, i64>(0)?,
            r.get::<_, String>(1)?,
            r.get::<_, i64>(2)?,
            r.get::<_, String>(3)?,
            r.get::<_, String>(4)?,
        ))
    })? {
        let (a, av, b, bv, source_key) = row?;
        let pair = if av <= bv {
            (av.clone(), bv.clone())
        } else {
            (bv.clone(), av.clone())
        };
        if separated.contains(&pair) || a == b {
            continue;
        }
        val_by_id.insert(a, av.clone());
        val_by_id.insert(b, bv.clone());
        id_by_val.insert(av, a);
        id_by_val.insert(bv, b);
        adj.entry(a).or_default().insert(b);
        adj.entry(b).or_default().insert(a);
        if source_key == "mozc-variants" {
            mozc_edges.push((a, b));
        }
    }

    // Guard against indirect bridging of separated pairs through Mozc edges.
    if !separated.is_empty() && !mozc_edges.is_empty() {
        let mut comp_of: BTreeMap<i64, usize> = BTreeMap::new();
        let mut cid = 0usize;
        for &start in adj.keys() {
            if comp_of.contains_key(&start) {
                continue;
            }
            cid += 1;
            let mut q = VecDeque::from([start]);
            comp_of.insert(start, cid);
            while let Some(u) = q.pop_front() {
                if let Some(ns) = adj.get(&u) {
                    for &v in ns {
                        if let std::collections::btree_map::Entry::Vacant(e) = comp_of.entry(v) {
                            e.insert(cid);
                            q.push_back(v);
                        }
                    }
                }
            }
        }
        let mut violated_cids: BTreeSet<usize> = BTreeSet::new();
        for (a_val, b_val) in &separated {
            if let (Some(&a_id), Some(&b_id)) = (id_by_val.get(a_val), id_by_val.get(b_val))
                && comp_of.get(&a_id) == comp_of.get(&b_id)
                && let Some(&c) = comp_of.get(&a_id)
            {
                violated_cids.insert(c);
            }
        }
        if !violated_cids.is_empty() {
            for (u, v) in mozc_edges {
                if comp_of.get(&u).is_some_and(|c| violated_cids.contains(c)) {
                    if let Some(set) = adj.get_mut(&u) {
                        set.remove(&v);
                    }
                    if let Some(set) = adj.get_mut(&v) {
                        set.remove(&u);
                    }
                }
            }
        }
    }

    let mut visited: BTreeSet<i64> = BTreeSet::new();
    let mut insert_member = conn.prepare(
        "INSERT OR REPLACE INTO search_cluster_members
         (publication_key, member_value, representative_value)
         VALUES (?1, ?2, ?3)",
    )?;
    let mut members = 0usize;
    for (&start, neighbors) in &adj {
        if neighbors.is_empty() || visited.contains(&start) {
            continue;
        }
        let mut comp = Vec::new();
        let mut queue = VecDeque::from([start]);
        visited.insert(start);
        while let Some(node) = queue.pop_front() {
            comp.push(node);
            if let Some(neighbors) = adj.get(&node) {
                for &n in neighbors {
                    if visited.insert(n) {
                        queue.push_back(n);
                    }
                }
            }
        }
        if comp.len() < 2 {
            continue;
        }
        let rep = comp
            .iter()
            .filter_map(|id| val_by_id.get(id))
            .min_by_key(|v| (!v.starts_with("U+"), v.as_str()))
            .cloned()
            .unwrap_or_default();
        for id in comp {
            if let Some(val) = val_by_id.get(&id) {
                insert_member.execute(params![publication_key, val, rep])?;
                members += 1;
            }
        }
    }

    // BFS transitive closures up to 4 hops.
    let mut insert_closure = conn.prepare(
        "INSERT OR REPLACE INTO search_variant_closures
         (publication_key, source_id, target_id, hop_count)
         VALUES (?1, ?2, ?3, ?4)",
    )?;
    let mut closures = 0usize;
    for (&start, neighbors) in &adj {
        if neighbors.is_empty() {
            continue;
        }
        let mut dist: BTreeMap<i64, i64> = BTreeMap::new();
        let mut queue = VecDeque::from([(start, 0i64)]);
        dist.insert(start, 0);
        while let Some((node, d)) = queue.pop_front() {
            if d >= 4 {
                continue;
            }
            if let Some(neighbors) = adj.get(&node) {
                for &next in neighbors {
                    if let std::collections::btree_map::Entry::Vacant(e) = dist.entry(next) {
                        let nd = d + 1;
                        e.insert(nd);
                        insert_closure.execute(params![publication_key, start, next, nd])?;
                        closures += 1;
                        queue.push_back((next, nd));
                    }
                }
            }
        }
    }

    Ok((members, closures))
}
