use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Path, PathBuf};

use moji_kage_engine::{FontStyle, GothicParams, MinchoParams};
use moji_kage_eval::{
    FontTableSummary, IntrinsicConfig, IntrinsicReport, IntrinsicTarget,
    compare_intrinsic_reports, evaluate_font_intrinsic, evaluate_kage_intrinsic,
    render_intrinsic_specimen_svg,
};
use moji_kage_font::{verify_collection, verify_font};
use moji_kage_format::{
    GlyphStore, MemoryGlyphStore, ProfiledGlyphStore, ResolvedPartProfile, expand_glyph,
    load_dump_with_history,
};
use read_fonts::{FontRef, TableProvider, types::NameId};
use serde::Deserialize;

use crate::{ai_catalog, kage_overlay, parts_profile};

pub struct IntrinsicAuditArgs {
    pub dump: Option<PathBuf>,
    pub ai_catalog: Option<PathBuf>,
    pub overlay_kage: Option<PathBuf>,
    pub parts_config: Option<PathBuf>,
    pub parts_profile: Option<String>,
    pub font: Option<PathBuf>,
    pub face_index: u32,
    pub style: FontStyle,
    pub mincho: MinchoParams,
    pub gothic: GothicParams,
    pub max_glyphs: usize,
    pub aperture_limit: usize,
    pub check_weights: bool,
    pub out_json: Option<PathBuf>,
    pub out_svg: Option<PathBuf>,
    pub compare_baseline: Option<PathBuf>,
    pub fail_on_regression: bool,
    pub max_overall_drop: f64,
    pub max_axis_drop: f64,
}

#[derive(Debug, Deserialize)]
struct AiCatalogMetaPack {
    #[serde(default)]
    items: Vec<AiCatalogMetaItem>,
}

#[derive(Debug, Deserialize)]
struct AiCatalogMetaItem {
    glyphwiki_name: String,
    provisional_codepoint_hex: Option<String>,
}

fn parse_codepoint_hex(hex: &str) -> Option<char> {
    let s = hex.trim();
    let raw = s
        .strip_prefix("U+")
        .or_else(|| s.strip_prefix("u+"))
        .or_else(|| s.strip_prefix("0x"))
        .or_else(|| s.strip_prefix("0X"))
        .unwrap_or(s);
    u32::from_str_radix(raw, 16).ok().and_then(char::from_u32)
}

fn codepoint_from_gw_name(name: &str) -> Option<char> {
    let body = name.strip_prefix('u')?;
    if body.contains('-') || body.contains('_') {
        return None;
    }
    u32::from_str_radix(body, 16).ok().and_then(char::from_u32)
}

fn cohort_for_entry(name: &str, cp: Option<char>) -> String {
    if name.starts_with("jgj-") || name.starts_with("GJ") {
        return "GJ".to_string();
    }
    if let Some(ch) = cp {
        let u = ch as u32;
        if u < 0x80 {
            "ASCII".to_string()
        } else if (0x3040..=0x30FF).contains(&u) || (0x31F0..=0x31FF).contains(&u) {
            "Kana".to_string()
        } else if (0x3000..=0x303F).contains(&u) {
            "CJK_Sym".to_string()
        } else if (0x3400..=0x4DBF).contains(&u)
            || (0x4E00..=0x9FFF).contains(&u)
            || (0x20000..=0x3FFFF).contains(&u)
        {
            "CJK_URO".to_string()
        } else {
            "Other".to_string()
        }
    } else {
        "CJK_Other".to_string()
    }
}

pub fn collect_default_kage_targets(
    store: &MemoryGlyphStore,
    ai_frozen: Option<&MemoryGlyphStore>,
    profile: Option<&ResolvedPartProfile>,
    ai_cp_map: &BTreeMap<String, char>,
    max_glyphs: usize,
) -> Vec<IntrinsicTarget> {
    let limit = max_glyphs.max(1);
    let mut picked: Vec<(String, Option<char>)> = Vec::new();
    let mut seen: BTreeSet<String> = BTreeSet::new();

    fn try_push(
        picked: &mut Vec<(String, Option<char>)>,
        seen: &mut BTreeSet<String>,
        limit: usize,
        name: String,
        cp: Option<char>,
    ) {
        if picked.len() >= limit || !seen.insert(name.clone()) {
            return;
        }
        picked.push((name, cp));
    }

    // Representative yakumono, latin, kana, and landmark kanji if present in store.
    let rep_chars: &[char] = &[
        '、', '。', '，', '．', '「', '」', '『', '』', '（', '）', '・', 'ー', '0', '1', 'A', 'M',
        'g', 'a', 'あ', 'い', 'う', 'か', 'き', 'く', 'さ', 'た', 'な', 'は', 'ま', 'や', 'ら', 'わ',
        'ん', 'ア', 'カ', 'サ', 'タ', 'ナ', 'ハ', 'マ', 'ヤ', 'ラ', 'ワ', '一', '二', '三', '口',
        '日', '月', '木', '水', '火', '土', '人', '大', '小', '中', '山', '川', '田', '目', '手',
        '心', '言', '金', '食', '門', '魚', '鳥', '國', '龍', '鷹', '鬱', '鑿', '鸞',
    ];
    for &ch in rep_chars {
        let name = format!("u{:04x}", ch as u32);
        if store.contains(&name) {
            try_push(&mut picked, &mut seen, limit, name, Some(ch));
        }
    }

    // Sorted/deduplicated AI entries (supports standalone --ai-catalog mode deterministically).
    if let Some(frozen) = ai_frozen {
        let mut ai_names: Vec<String> = frozen
            .names()
            .filter(|n| !n.contains('@') && (n.starts_with("jgj-") || ai_cp_map.contains_key(*n)))
            .map(str::to_owned)
            .collect();
        ai_names.sort();
        ai_names.dedup();
        for name in ai_names {
            let cp = ai_cp_map
                .get(&name)
                .copied()
                .or_else(|| codepoint_from_gw_name(&name));
            try_push(&mut picked, &mut seen, limit, name, cp);
        }
    }

    // Deterministic sorted backfill from remaining entries up to `max_glyphs`.
    if picked.len() < limit {
        let mut all_names: Vec<String> = store
            .names()
            .filter(|n| !n.contains('@') && (n.starts_with('u') || n.starts_with("jmj-") || n.starts_with("jgj-")))
            .map(str::to_owned)
            .collect();
        all_names.sort();
        all_names.dedup();
        let step = (all_names.len() / (limit - picked.len()).max(1)).max(1);
        for name in all_names.iter().step_by(step) {
            let cp = ai_cp_map
                .get(name)
                .copied()
                .or_else(|| codepoint_from_gw_name(name));
            try_push(&mut picked, &mut seen, limit, name.clone(), cp);
        }
        for name in all_names {
            if picked.len() >= limit {
                break;
            }
            let cp = ai_cp_map
                .get(&name)
                .copied()
                .or_else(|| codepoint_from_gw_name(&name));
            try_push(&mut picked, &mut seen, limit, name, cp);
        }
    }

    let profiled_base = ProfiledGlyphStore::new(store, profile);
    let profiled_ai = ai_frozen.map(|f| ProfiledGlyphStore::new(f, profile));

    picked
        .into_iter()
        .filter_map(|(name, cp)| {
            let use_ai = ai_frozen.is_some_and(|f| f.get(&name).is_some());
            let kage = if use_ai {
                ai_frozen.and_then(|f| f.get(&name)).unwrap_or_default()
            } else {
                store.get(&name).unwrap_or_default()
            };
            let exp = if use_ai {
                expand_glyph(profiled_ai.as_ref().unwrap(), &name, 12)
            } else {
                expand_glyph(&profiled_base, &name, 12)
            };
            if exp.strokes.is_empty() && exp.missing_refs.is_empty() {
                return None;
            }
            let label = cp
                .map(|c| format!("{name} {c}"))
                .unwrap_or_else(|| name.clone());
            let cohort = cohort_for_entry(&name, cp);
            Some(IntrinsicTarget {
                id: name,
                label,
                codepoint: cp,
                cohort,
                kage: kage.to_string(),
                expanded: exp.strokes,
                component_count: exp.ref_count,
                used_box_transform: exp.used_box_transform,
                missing_ref_count: exp.missing_refs.len(),
                depth_truncated: exp.truncated_depth,
            })
        })
        .collect()
}

fn build_font_table_summary(bytes: &[u8], face_index: u32) -> Result<FontTableSummary, Box<dyn std::error::Error>> {
    let is_collection = bytes.starts_with(b"ttcf");
    let face_rep = if is_collection {
        let col = verify_collection(bytes)?;
        col.faces
            .into_iter()
            .nth(face_index as usize)
            .ok_or_else(|| format!("face index {face_index} out of range"))?
    } else {
        if face_index != 0 {
            return Err(format!("face index {face_index} requires an OTC/TTC collection").into());
        }
        verify_font(bytes, &[], &[])?
    };

    let font = FontRef::from_index(bytes, face_index)?;
    let font_revision = font
        .head()
        .ok()
        .map(|h| f64::from(h.font_revision().to_f32()));
    let version_str = font.name().ok().and_then(|name_tbl| {
        let str_data = name_tbl.string_data();
        name_tbl
            .name_record()
            .iter()
            .filter(|r| r.name_id() == NameId::VERSION_STRING)
            .filter_map(|r| r.string(str_data).ok())
            .map(|ns| ns.chars().collect::<String>())
            .find(|s| !s.is_empty())
    });

    Ok(FontTableSummary {
        version_str,
        font_revision,
        glyph_count: usize::from(face_rep.num_glyphs),
        draw_errors: face_rep.outline_draw_errors,
        hinted_errors: face_rep.hinted_draw_errors,
        is_cid: face_rep.cff_hinting.as_ref().is_some_and(|c| c.is_cid),
        has_vorg: face_rep.vertical.as_ref().is_some_and(|v| v.has_vorg),
        has_gsub_vert: face_rep
            .vertical
            .as_ref()
            .is_some_and(|v| v.gsub_vert_count > 0),
        has_gpos: face_rep.gpos.as_ref().is_some_and(|g| g.present),
        is_variable: face_rep.variable.is_some(),
    })
}

fn write_parent_dir(path: &Path) -> Result<(), Box<dyn std::error::Error>> {
    if let Some(parent) = path.parent()
        && !parent.as_os_str().is_empty()
    {
        fs::create_dir_all(parent)?;
    }
    Ok(())
}

pub fn run_intrinsic_audit(args: IntrinsicAuditArgs) -> Result<(), Box<dyn std::error::Error>> {
    let cfg = IntrinsicConfig {
        style: args.style,
        mincho: args.mincho,
        gothic: args.gothic,
        check_weights: args.check_weights,
        aperture_limit: args.aperture_limit,
        max_glyphs: args.max_glyphs,
        max_overall_drop: args.max_overall_drop,
        max_axis_drop: args.max_axis_drop,
    };

    let (report, samples) = if let Some(ref font_path) = args.font {
        let bytes = fs::read(font_path)?;
        let table_summary = build_font_table_summary(&bytes, args.face_index)?;
        evaluate_font_intrinsic(&bytes, args.face_index, &cfg, Some(table_summary))?
    } else {
        if args.dump.is_none() && args.ai_catalog.is_none() {
            return Err("intrinsic-audit requires either --font or --dump / --ai-catalog".into());
        }
        let mut store = match args.dump {
            Some(ref d) => load_dump_with_history(d)?,
            None => MemoryGlyphStore::new(),
        };
        if let Some(ref ov_path) = args.overlay_kage {
            let _ = kage_overlay::load_kage_overlay(&mut store, ov_path)?;
        }

        let mut ai_cp_map = BTreeMap::new();
        let ai_overlay = if let Some(ref ai_path) = args.ai_catalog {
            if let Ok(raw) = fs::read_to_string(ai_path)
                && let Ok(meta) = serde_json::from_str::<AiCatalogMetaPack>(&raw)
            {
                for it in meta.items {
                    if let Some(hex) = it.provisional_codepoint_hex
                        && let Some(ch) = parse_codepoint_hex(&hex)
                    {
                        ai_cp_map.insert(it.glyphwiki_name.trim().to_string(), ch);
                    }
                }
            }
            Some(ai_catalog::overlay_ai_catalog(&mut store, ai_path)?)
        } else {
            None
        };

        let standalone_profile = if args.dump.is_none() {
            match (&args.parts_config, &args.parts_profile) {
                (Some(cfg_p), prof_name) => {
                    let loaded = parts_profile::load_parts_config(cfg_p)?;
                    Some(loaded.resolve_profile(prof_name.as_deref())?)
                }
                (None, Some(_)) => {
                    return Err("--parts-profile requires --parts-config".into());
                }
                (None, None) => None,
            }
        } else {
            None
        };

        let prepared_profile = if let Some(ref d) = args.dump {
            parts_profile::prepare_active_profile(
                &mut store,
                d,
                args.parts_config.as_deref(),
                args.parts_profile.as_deref(),
                false,
            )?
        } else {
            None
        };

        let active_profile = prepared_profile
            .as_ref()
            .map(|p| &p.profile)
            .or(standalone_profile.as_ref());

        let targets = collect_default_kage_targets(
            &store,
            ai_overlay.as_ref().map(|o| &o.frozen),
            active_profile,
            &ai_cp_map,
            cfg.max_glyphs,
        );
        if targets.is_empty() {
            return Err("no valid KAGE targets found to audit".into());
        }
        evaluate_kage_intrinsic(&targets, &cfg)
    };

    println!(
        "Intrinsic Audit: mode={}, style={}, targets={}, overall={:.2}",
        report.mode, report.style, report.target_count, report.overall_score
    );
    for ax in &report.axes {
        let sc = ax
            .score
            .map(|s| format!("{s:6.2}"))
            .unwrap_or_else(|| "   N/A".to_string());
        println!("  [{sc}] {:<34} {}", ax.name, ax.summary);
    }

    if let Some(ref json_path) = args.out_json {
        write_parent_dir(json_path)?;
        fs::write(json_path, serde_json::to_string_pretty(&report)?)?;
        println!("Wrote intrinsic JSON -> {}", json_path.display());
    }
    if let Some(ref svg_path) = args.out_svg {
        write_parent_dir(svg_path)?;
        let svg = render_intrinsic_specimen_svg(&report, &samples);
        fs::write(svg_path, svg)?;
        println!("Wrote specimen SVG -> {}", svg_path.display());
    }

    if let Some(ref base_path) = args.compare_baseline {
        let base: IntrinsicReport = serde_json::from_str(&fs::read_to_string(base_path)?)?;
        let cmp =
            compare_intrinsic_reports(&base, &report, args.max_overall_drop, args.max_axis_drop);
        println!(
            "Baseline Comparison: {:.2} -> {:.2} ({:+.2}) [{}]",
            cmp.baseline_overall,
            cmp.current_overall,
            cmp.delta_overall,
            if cmp.passed { "PASS" } else { "FAIL" }
        );
        for d in &cmp.axis_deltas {
            if let (Some(b), Some(c), Some(diff)) = (d.baseline, d.current, d.delta) {
                println!("  axis {:<20} {:.2} -> {:.2} ({diff:+.2})", d.id, b, c);
            }
        }
        if args.fail_on_regression && !cmp.passed {
            return Err(format!("intrinsic regression detected: {}", cmp.failures.join("; ")).into());
        }
    }

    Ok(())
}
