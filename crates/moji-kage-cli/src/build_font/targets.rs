use std::collections::{BTreeMap, HashMap, HashSet};

use moji_kage_eval::RefFont;
use moji_kage_format::doc::{KageEntry, parse_kage_doc};
use moji_kage_format::{ComponentLookup, GlyphStore, MemoryGlyphStore};

use crate::kage_overlay::OverlayEntry;

use super::latin::is_halfwidth_candidate;
use super::{GidReach, GlyphTarget};

pub(super) fn collect_mj_targets(store: &MemoryGlyphStore, ipamj_ref: &RefFont) -> (Vec<GlyphTarget>, usize) {
    let rev = ipamj_ref.reverse_post_names();
    let mut by_gid: BTreeMap<u32, GidReach> = BTreeMap::new();
    for (ch, gid) in ipamj_ref.codepoint_mappings() {
        by_gid.entry(gid.to_u32()).or_default().base_cps.push(ch);
    }
    for (&base, variants) in ipamj_ref.ivs_entries() {
        for &(vs, gid) in variants {
            by_gid
                .entry(gid.to_u32())
                .or_default()
                .ivs_pairs
                .push((base, vs));
        }
    }

    let mut targets = Vec::with_capacity(by_gid.len());
    let mut unmatched = 0usize;

    for (gid_u32, mut reach) in by_gid {
        reach.base_cps.sort_unstable();
        reach.base_cps.dedup();
        reach.ivs_pairs.sort_unstable();
        reach.ivs_pairs.dedup();

        let gid = skrifa::GlyphId::new(gid_u32);
        let post_nm = rev.get(&gid).cloned().unwrap_or_default();

        let resolved: Option<(String, &str)> = if let Some(rest) = post_nm.strip_prefix("mj")
            && rest.len() == 6
            && rest.chars().all(|c| c.is_ascii_digit())
            && store.get(&format!("jmj-{rest}")).is_some()
        {
            let kind = if reach.base_cps.is_empty() {
                "ivs_post_jmj"
            } else {
                "post_jmj"
            };
            Some((format!("jmj-{rest}"), kind))
        } else if let Some(kname) = reach.ivs_pairs.iter().find_map(|&(b, vs)| {
            let cand = format!("u{:04x}-u{:04x}", b as u32, vs as u32);
            store.get(&cand).map(|_| cand)
        }) {
            Some((kname, "ivs_u_fallback"))
        } else if let Some(kname) = reach.base_cps.iter().find_map(|&cp| {
            let plain = format!("u{:04x}", cp as u32);
            if store.get(&plain).is_some() {
                return Some(plain);
            }
            let j_var = format!("u{:04x}-j", cp as u32);
            if store.get(&j_var).is_some() {
                return Some(j_var);
            }
            None
        }) {
            Some((kname, "ucp_fallback"))
        } else {
            None
        };

        if let Some((kage_name, prov)) = resolved {
            let out_name = if post_nm.is_empty() {
                format!("gid{gid_u32}")
            } else {
                post_nm
            };
            targets.push(GlyphTarget {
                post_name: out_name,
                kage_name,
                provenance: prov.to_string(),
                base_cps: reach.base_cps,
                ivs_pairs: reach.ivs_pairs,
                ref_advance_width: ipamj_ref.advance_width(gid),
            });
        } else {
            unmatched += 1;
        }
    }

    (targets, unmatched)
}

pub(super) fn collect_gj_targets(
    store: &MemoryGlyphStore,
    gj_ref: &RefFont,
    ai_match_kinds: &HashMap<String, String>,
) -> (Vec<GlyphTarget>, usize) {
    let rev = gj_ref.reverse_post_names();
    let mut by_gid: BTreeMap<u32, Vec<char>> = BTreeMap::new();
    for (ch, gid) in gj_ref.codepoint_mappings() {
        by_gid.entry(gid.to_u32()).or_default().push(ch);
    }

    let mut targets = Vec::with_capacity(by_gid.len());
    let mut unmatched = 0usize;

    for (gid_u32, mut base_cps) in by_gid {
        base_cps.sort_unstable();
        base_cps.dedup();
        let gid = skrifa::GlyphId::new(gid_u32);
        let post_nm = rev.get(&gid).cloned().unwrap_or_default();

        let resolved: Option<(String, String)> = if let Some(rest) = post_nm.strip_prefix("gj")
            && rest.len() == 6
            && rest.chars().all(|c| c.is_ascii_digit())
            && store.get(&format!("jgj-{rest}")).is_some()
        {
            let kname = format!("jgj-{rest}");
            let prov = ai_match_kinds
                .get(&kname)
                .cloned()
                .unwrap_or_else(|| "post_jgj".to_string());
            Some((kname, prov))
        } else {
            base_cps
                .iter()
                .find_map(|&cp| {
                    let plain = format!("u{:04x}", cp as u32);
                    store.get(&plain).map(|_| plain)
                })
                .map(|kname| (kname, "ucp_fallback".to_string()))
        };

        if let Some((kage_name, prov)) = resolved {
            let out_name = if post_nm.is_empty() {
                format!("gid{gid_u32}")
            } else {
                post_nm
            };
            targets.push(GlyphTarget {
                post_name: out_name,
                kage_name,
                provenance: prov,
                base_cps,
                ivs_pairs: Vec::new(),
                ref_advance_width: gj_ref.advance_width(gid),
            });
        } else {
            unmatched += 1;
        }
    }

    (targets, unmatched)
}

pub(crate) fn collect_mj_kage_names(store: &MemoryGlyphStore, ipamj_ref: &RefFont) -> Vec<String> {
    let (targets, _) = collect_mj_targets(store, ipamj_ref);
    targets.into_iter().map(|t| t.kage_name).collect()
}

pub(crate) fn collect_gj_kage_names(
    store: &MemoryGlyphStore,
    gj_ref: &RefFont,
    ai_match_kinds: &HashMap<String, String>,
) -> Vec<String> {
    let (targets, _) = collect_gj_targets(store, gj_ref, ai_match_kinds);
    targets.into_iter().map(|t| t.kage_name).collect()
}

pub(super) fn collect_sample_targets(
    store: &MemoryGlyphStore,
    ipamj_ref: Option<&RefFont>,
    acgjm_ref: Option<&RefFont>,
    ai_match_kinds: &HashMap<String, String>,
    limit: usize,
) -> Vec<GlyphTarget> {
    let mut kage_to_target: BTreeMap<String, GlyphTarget> = BTreeMap::new();

    if let Some(ipamj_ref) = ipamj_ref {
        let rev = ipamj_ref.reverse_post_names();
        let sample_chars = [
            '一', '口', '日', '月', '木', '水', '火', '心', '乙', '力', '国', '永', '高', '東',
            '京', '漢', '字', '文', '明', '朝', '法', '行', '政', '鬱', 'A', '1', 'ｱ', '、',
        ];
        for ch in sample_chars {
            if let Some(gid) = ipamj_ref.glyph_id_by_char(ch)
                && let Some(post_nm) = rev.get(&gid)
            {
                let kn_opt = if let Some(rest) = post_nm.strip_prefix("mj") {
                    let cand = format!("jmj-{rest}");
                    store.get(&cand).map(|_| (cand, "post_jmj"))
                } else {
                    let plain = format!("u{:04x}", ch as u32);
                    store.get(&plain).map(|_| (plain, "ucp_fallback"))
                };
                if let Some((kn, prov)) = kn_opt {
                    let ent = kage_to_target
                        .entry(kn.clone())
                        .or_insert_with(|| GlyphTarget {
                            post_name: post_nm.clone(),
                            kage_name: kn,
                            provenance: prov.to_string(),
                            base_cps: Vec::new(),
                            ivs_pairs: Vec::new(),
                            ref_advance_width: ipamj_ref.advance_width(gid),
                        });
                    if !ent.base_cps.contains(&ch) {
                        ent.base_cps.push(ch);
                    }
                }
            }
        }
        let mut bases: Vec<char> = ipamj_ref.ivs_entries().keys().copied().collect();
        bases.sort_unstable();
        let mut ivs_count = 0usize;
        for base in bases {
            if ivs_count >= 25 {
                break;
            }
            if let Some(b_gid) = ipamj_ref.glyph_id_by_char(base)
                && let Some(mj_b) = rev.get(&b_gid)
                && let Some(rest_b) = mj_b.strip_prefix("mj")
            {
                let kn_b = format!("jmj-{rest_b}");
                if store.get(&kn_b).is_some() {
                    let ent = kage_to_target
                        .entry(kn_b.clone())
                        .or_insert_with(|| GlyphTarget {
                            post_name: mj_b.clone(),
                            kage_name: kn_b,
                            provenance: "post_jmj".to_string(),
                            base_cps: Vec::new(),
                            ivs_pairs: Vec::new(),
                            ref_advance_width: ipamj_ref.advance_width(b_gid),
                        });
                    if !ent.base_cps.contains(&base) {
                        ent.base_cps.push(base);
                    }
                }
            }
            for &(vs, v_gid) in &ipamj_ref.ivs_entries()[&base] {
                if let Some(mj_v) = rev.get(&v_gid)
                    && let Some(rest_v) = mj_v.strip_prefix("mj")
                {
                    let kn_v = format!("jmj-{rest_v}");
                    if store.get(&kn_v).is_some() {
                        let ent =
                            kage_to_target
                                .entry(kn_v.clone())
                                .or_insert_with(|| GlyphTarget {
                                    post_name: mj_v.clone(),
                                    kage_name: kn_v,
                                    provenance: "ivs_post_jmj".to_string(),
                                    base_cps: Vec::new(),
                                    ivs_pairs: Vec::new(),
                                    ref_advance_width: ipamj_ref.advance_width(v_gid),
                                });
                        ent.ivs_pairs.push((base, vs));
                        ivs_count += 1;
                    }
                }
            }
        }
        let mj_target = (limit * 3) / 4;
        let mut names: Vec<&str> = store
            .names()
            .filter(|n| n.starts_with("jmj-") && !n.contains('@'))
            .collect();
        names.sort_unstable();
        for kn in names {
            if kage_to_target.len() >= mj_target {
                break;
            }
            let post_nm = format!("mj{}", &kn[4..]);
            kage_to_target
                .entry(kn.to_string())
                .or_insert_with(|| GlyphTarget {
                    post_name: post_nm,
                    kage_name: kn.to_string(),
                    provenance: "post_jmj".to_string(),
                    base_cps: Vec::new(),
                    ivs_pairs: Vec::new(),
                    ref_advance_width: 2048,
                });
        }
    }

    let mut gj_char_map: HashMap<String, char> = HashMap::new();
    if let Some(gj_ref) = acgjm_ref {
        let rev = gj_ref.reverse_post_names();
        for (ch, gid) in gj_ref.codepoint_mappings() {
            if let Some(pnm) = rev.get(&gid) {
                gj_char_map.entry(pnm.clone()).or_insert(ch);
            }
        }
    }
    let mut gj_names: Vec<&str> = store
        .names()
        .filter(|n| n.starts_with("jgj-") && !n.contains('@'))
        .collect();
    gj_names.sort_unstable();
    for kn in gj_names {
        if kage_to_target.len() >= limit {
            break;
        }
        let post_nm = format!("gj{}", &kn[4..]);
        let cps = gj_char_map.get(&post_nm).copied().into_iter().collect();
        let prov = ai_match_kinds
            .get(kn)
            .cloned()
            .unwrap_or_else(|| "post_jgj".to_string());
        kage_to_target
            .entry(kn.to_string())
            .or_insert_with(|| GlyphTarget {
                post_name: post_nm,
                kage_name: kn.to_string(),
                provenance: prov,
                base_cps: cps,
                ivs_pairs: Vec::new(),
                ref_advance_width: 2048,
            });
    }

    if kage_to_target.is_empty() {
        let mut names: Vec<&str> = store
            .names()
            .filter(|n| n.starts_with('u') && !n.contains('@'))
            .collect();
        names.sort_unstable();
        for kn in names.into_iter().take(limit) {
            kage_to_target.insert(
                kn.to_string(),
                GlyphTarget {
                    post_name: kn.to_string(),
                    kage_name: kn.to_string(),
                    provenance: "ucp_fallback".to_string(),
                    base_cps: Vec::new(),
                    ivs_pairs: Vec::new(),
                    ref_advance_width: 2048,
                },
            );
        }
    }

    kage_to_target.into_values().take(limit).collect()
}

pub(super) fn apply_overlay_to_targets(targets: &mut Vec<GlyphTarget>, overlay: &[OverlayEntry]) {
    if overlay.is_empty() {
        return;
    }
    let _existing_cps: HashSet<char> = targets
        .iter()
        .flat_map(|t| t.base_cps.iter().copied())
        .collect();
    for ov in overlay {
        let mut matched_kage = false;
        for t in targets.iter_mut() {
            if t.kage_name == ov.kage_name() {
                t.provenance = "overlay".to_string();
                matched_kage = true;
            }
            if let Some(cp) = ov.codepoint {
                t.base_cps.retain(|c| *c != cp);
            }
        }
        if let Some(cp) = ov.codepoint {
            targets.push(GlyphTarget {
                post_name: ov.name.clone(),
                kage_name: ov.name.clone(),
                provenance: "overlay".to_string(),
                base_cps: vec![cp],
                ivs_pairs: Vec::new(),
                ref_advance_width: if is_halfwidth_candidate(cp, 2048) {
                    1024
                } else {
                    2048
                },
            });
        } else if !matched_kage && targets.is_empty() {
            targets.push(GlyphTarget {
                post_name: ov.name.clone(),
                kage_name: ov.name.clone(),
                provenance: "overlay".to_string(),
                base_cps: Vec::new(),
                ivs_pairs: Vec::new(),
                ref_advance_width: 2048,
            });
        }
    }
}

pub(super) fn tag_overlay_provenance(targets: &mut [GlyphTarget], overlay: &[OverlayEntry]) {
    if overlay.is_empty() {
        return;
    }
    let names: HashSet<&str> = overlay.iter().map(|ov| ov.kage_name()).collect();
    for t in targets.iter_mut() {
        if names.contains(t.kage_name.as_str()) {
            t.provenance = "overlay".to_string();
        }
    }
}

trait OverlayExt {
    fn kage_name(&self) -> &str;
}
impl OverlayExt for OverlayEntry {
    fn kage_name(&self) -> &str {
        &self.name
    }
}

pub(super) fn uses_versioned_history<S: GlyphStore + ?Sized>(store: &S, root_name: &str) -> bool {
    let mut stack = Vec::new();
    let mut visited = HashSet::new();
    if let Some((root_key, raw)) = store.get_resolved(root_name) {
        if root_key.contains('@') {
            return true;
        }
        visited.insert(root_key.to_string());
        if let Ok(doc) = parse_kage_doc(raw) {
            for entry in doc.entries {
                if let KageEntry::Component(c) = entry {
                    if c.name.contains('@') {
                        return true;
                    }
                    stack.push((c.name, 1usize));
                }
            }
        }
    }
    while let Some((name, depth)) = stack.pop() {
        if depth > 12 || !visited.insert(name.clone()) {
            continue;
        }
        let raw = match store.resolve_component(&name) {
            ComponentLookup::Direct { resolved_key, kage } => {
                if resolved_key.contains('@') {
                    return true;
                }
                kage
            }
            ComponentLookup::Substituted {
                target_resolved_key,
                kage,
                ..
            } => {
                if target_resolved_key.contains('@') {
                    return true;
                }
                kage
            }
            ComponentLookup::MissingSubstitutionTarget { .. } | ComponentLookup::Missing => {
                continue;
            }
        };
        let Ok(doc) = parse_kage_doc(raw) else {
            continue;
        };
        for entry in doc.entries {
            if let KageEntry::Component(c) = entry {
                if c.name.contains('@') {
                    return true;
                }
                stack.push((c.name, depth + 1));
            }
        }
    }
    false
}
