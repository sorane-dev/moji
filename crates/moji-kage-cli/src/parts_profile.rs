use std::fs;
use std::path::Path;

use moji_kage_format::{
    MemoryGlyphStore, PartSubstitutionConfig, ProfileDiagnostic, ProfileValidationReport,
    ResolvedPartProfile, populate_dump_history_for_refs, validate_profile,
};

pub struct PreparedPartProfile {
    pub profile: ResolvedPartProfile,
    pub validation: ProfileValidationReport,
}

pub fn load_parts_config(
    path: &Path,
) -> Result<PartSubstitutionConfig, Box<dyn std::error::Error>> {
    let raw = fs::read_to_string(path)?;
    let trimmed = raw.trim_start();
    let is_json = path
        .extension()
        .and_then(|e| e.to_str())
        .is_some_and(|e| e.eq_ignore_ascii_case("json"))
        || trimmed.starts_with('{');
    if is_json {
        Ok(serde_json::from_str(&raw)?)
    } else {
        let name = path
            .file_stem()
            .and_then(|s| s.to_str())
            .filter(|s| !s.is_empty())
            .unwrap_or("default");
        Ok(PartSubstitutionConfig::from_subst_parts_conf(name, &raw)?)
    }
}

pub fn format_diagnostic(d: &ProfileDiagnostic) -> String {
    match d {
        ProfileDiagnostic::MissingTarget {
            rule_index,
            source,
            selector,
            target,
        } => format!(
            "rule #{rule_index} ({source} [{}]): missing substitution target '{target}'",
            selector.describe()
        ),
        ProfileDiagnostic::RuleChainCycle { rule_index, cycle } => {
            format!(
                "rule #{rule_index}: cyclic substitution rule chain: {}",
                cycle.join(" -> ")
            )
        }
        ProfileDiagnostic::ExpansionCycle {
            rule_index,
            source,
            target,
            cycle,
        } => format!(
            "rule #{rule_index} ({source} -> {target}): cyclic component expansion: {}",
            cycle.join(" -> ")
        ),
        ProfileDiagnostic::MissingTargetDependency {
            rule_index,
            target,
            missing_ref,
            parent,
        } => format!(
            "rule #{rule_index} (target '{target}'): missing sub-component '{missing_ref}' inside '{parent}'"
        ),
    }
}

pub fn populate_profile_history(
    store: &mut MemoryGlyphStore,
    dump_path: &Path,
    config: &PartSubstitutionConfig,
    profile_name: Option<&str>,
) -> Result<usize, Box<dyn std::error::Error>> {
    let extra_refs = config.collect_required_history_refs(profile_name);
    if extra_refs.is_empty() {
        return Ok(0);
    }
    Ok(populate_dump_history_for_refs(
        store, dump_path, extra_refs,
    )?)
}

pub fn populate_all_profiles_history(
    store: &mut MemoryGlyphStore,
    dump_path: &Path,
    config: &PartSubstitutionConfig,
) -> Result<usize, Box<dyn std::error::Error>> {
    let extra_refs = config.collect_all_required_history_refs();
    if extra_refs.is_empty() {
        return Ok(0);
    }
    Ok(populate_dump_history_for_refs(
        store, dump_path, extra_refs,
    )?)
}

pub fn prepare_active_profile(
    store: &mut MemoryGlyphStore,
    dump_path: &Path,
    parts_config_path: Option<&Path>,
    parts_profile_name: Option<&str>,
    allow_invalid: bool,
) -> Result<Option<PreparedPartProfile>, Box<dyn std::error::Error>> {
    let Some(cfg_path) = parts_config_path else {
        if parts_profile_name.is_some() {
            return Err("--parts-profile requires --parts-config".into());
        }
        return Ok(None);
    };

    let cfg = load_parts_config(cfg_path)?;
    let profile = cfg.resolve_profile(parts_profile_name)?;
    let loaded_history = populate_profile_history(store, dump_path, &cfg, Some(&profile.name))?;
    let validation = validate_profile(store, &profile);

    println!(
        "Loaded part substitution profile '{}' from {}: rules={}, custom_parts={}, extra_history_loaded={}, diagnostics={}",
        profile.name,
        cfg_path.display(),
        profile.rules.len(),
        profile.custom_parts.len(),
        loaded_history,
        validation.diagnostics.len()
    );
    for d in &validation.diagnostics {
        eprintln!("  [parts diagnostic] {}", format_diagnostic(d));
    }

    if !allow_invalid && !validation.is_valid {
        let msgs: Vec<String> = validation
            .diagnostics
            .iter()
            .map(format_diagnostic)
            .collect();
        return Err(format!(
            "part substitution profile '{}' failed validation:\n  {}",
            profile.name,
            msgs.join("\n  ")
        )
        .into());
    }

    Ok(Some(PreparedPartProfile {
        profile,
        validation,
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn curated_part_substitution_profiles_pack_is_valid() {
        let raw = include_str!("../../../data/part-substitution-profiles.json");
        let cfg: PartSubstitutionConfig = serde_json::from_str(raw).unwrap();
        let def_prof = cfg.resolve_profile(Some("default")).unwrap();
        assert!(def_prof.is_empty());

        let approved = cfg.resolve_profile(Some("approved-tgap")).unwrap();
        assert_eq!(approved.rules.len(), 3);
        assert_eq!(approved.custom_parts.len(), 3);
        assert_eq!(
            cfg.collect_required_history_refs(Some("approved-tgap")),
            vec!["u5196-03@4".to_string()]
        );

        let mut store = MemoryGlyphStore::new();
        store.insert(
            "u5196-03",
            "2:7:8:30:16:31:53:15:65$1:2:2:30:31:177:31$2:22:7:177:31:171:43:157:63",
        );
        store.insert(
            "u5196-03@4",
            "2:7:8:31:16:32:53:16:65$1:0:2:32:31:176:31$2:22:7:176:31:170:43:156:63",
        );
        let rep = validate_profile(&store, &approved);
        assert!(
            rep.is_valid,
            "unexpected diagnostics: {:?}",
            rep.diagnostics
        );

        let bunsen = cfg.resolve_profile(Some("bunsen-aesthetic")).unwrap();
        assert_eq!(bunsen.rules.len(), 28);
        assert_eq!(bunsen.custom_parts.len(), 28);
        assert_eq!(
            cfg.collect_required_history_refs(Some("bunsen-aesthetic")),
            vec!["u5196-03@4".to_string()]
        );
        let bunsen_rep = validate_profile(&store, &bunsen);
        assert!(
            bunsen_rep.is_valid,
            "unexpected bunsen-aesthetic diagnostics: {:?}",
            bunsen_rep.diagnostics
        );
    }
}
