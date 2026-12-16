use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};

use serde::{Deserialize, Serialize};
use thiserror::Error;

use crate::expand::{ComponentLookup, ExpandResult, GlyphStore, SubstitutionEvent};
use crate::parser::parse_kage;
use crate::types::Stroke;

/// Split a KAGE glyph reference into `(base_name, Option<version>)` when a numeric `@N` suffix exists.
///
/// ```
/// use moji_kage_format::subst::parse_glyph_ref;
///
/// assert_eq!(parse_glyph_ref("u7a74-03"), ("u7a74-03", None));
/// assert_eq!(parse_glyph_ref("u7a74-03@11"), ("u7a74-03", Some(11)));
/// assert_eq!(parse_glyph_ref("u7a74-03@bad"), ("u7a74-03@bad", None));
/// ```
pub fn parse_glyph_ref(raw: &str) -> (&str, Option<u32>) {
    let trimmed = raw.trim();
    if let Some((base, ver_str)) = trimmed.rsplit_once('@')
        && !base.is_empty()
        && !ver_str.is_empty()
        && ver_str.bytes().all(|b| b.is_ascii_digit())
        && let Ok(ver) = ver_str.parse::<u32>()
    {
        return (base, Some(ver));
    }
    (trimmed, None)
}

/// Version constraint matched against a `99:` reference's explicit `@N` suffix (or lack thereof).
#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum VersionSelector {
    /// Match only unversioned references (`foo`, not `foo@N`).
    LatestOnly,
    /// Match both unversioned (`foo`) and any versioned (`foo@N`) references.
    Any,
    /// Match only a specific historical revision (`foo@N`).
    Exact { version: u32 },
    /// Match an inclusive version interval `[min, max]`, optionally including unversioned (`latest`).
    Range {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        min: Option<u32>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        max: Option<u32>,
        #[serde(default)]
        include_latest: bool,
    },
}

impl VersionSelector {
    pub fn matches(&self, requested_version: Option<u32>) -> bool {
        match self {
            Self::LatestOnly => requested_version.is_none(),
            Self::Any => true,
            Self::Exact { version } => requested_version == Some(*version),
            Self::Range {
                min,
                max,
                include_latest,
            } => match requested_version {
                None => *include_latest,
                Some(v) => min.is_none_or(|m| v >= m) && max.is_none_or(|m| v <= m),
            },
        }
    }

    pub fn describe(&self) -> String {
        match self {
            Self::LatestOnly => "latest".to_string(),
            Self::Any => "*".to_string(),
            Self::Exact { version } => format!("@{version}"),
            Self::Range {
                min,
                max,
                include_latest,
            } => {
                let bound = match (min, max) {
                    (Some(a), Some(b)) => format!("@{a}..=@{b}"),
                    (Some(a), None) => format!(">={a}"),
                    (None, Some(b)) => format!("<={b}"),
                    (None, None) => "*".to_string(),
                };
                if *include_latest && !(min.is_none() && max.is_none()) {
                    format!("{bound},latest")
                } else {
                    bound
                }
            }
        }
    }
}

/// Single component substitution rule targeting `source` references matching `selector`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct PartSubstitutionRule {
    pub source: String,
    pub selector: VersionSelector,
    pub target: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub note: Option<String>,
}

/// Named profile defining component substitution rules and inline custom part definitions.
#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct PartSubstitutionProfile {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub description: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub extends: Option<String>,
    #[serde(default)]
    pub rules: Vec<PartSubstitutionRule>,
    #[serde(default)]
    pub custom_parts: BTreeMap<String, String>,
}

const fn default_schema_version() -> u32 {
    1
}

/// Top-level multi-profile configuration for `99:` component substitutions.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct PartSubstitutionConfig {
    #[serde(default = "default_schema_version")]
    pub schema_version: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub default_profile: Option<String>,
    #[serde(default)]
    pub custom_parts: BTreeMap<String, String>,
    #[serde(default)]
    pub profiles: BTreeMap<String, PartSubstitutionProfile>,
}

impl Default for PartSubstitutionConfig {
    fn default() -> Self {
        Self {
            schema_version: 1,
            default_profile: None,
            custom_parts: BTreeMap::new(),
            profiles: BTreeMap::new(),
        }
    }
}

#[derive(Debug, Error, PartialEq, Eq)]
pub enum SubstitutionConfigError {
    #[error("unknown part substitution profile '{0}'")]
    UnknownProfile(String),
    #[error("no profile requested and no default_profile configured")]
    MissingDefaultProfile,
    #[error("cyclic profile inheritance while resolving '{0}'")]
    ProfileExtendsCycle(String),
    #[error("invalid substitution rule at index {index}: {reason}")]
    InvalidRule { index: usize, reason: String },
    #[error("invalid subst_parts line {line}: {reason}")]
    InvalidConfLine { line: usize, reason: String },
}

fn parse_conf_lhs(
    raw: &str,
    line_num: usize,
) -> Result<(String, VersionSelector), SubstitutionConfigError> {
    if let Some((src, rest)) = raw.split_once(">=") {
        let ver =
            rest.trim()
                .parse::<u32>()
                .map_err(|_| SubstitutionConfigError::InvalidConfLine {
                    line: line_num,
                    reason: format!("invalid '>=' version in '{raw}'"),
                })?;
        let src = src.trim();
        if src.is_empty() || src.contains('@') {
            return Err(SubstitutionConfigError::InvalidConfLine {
                line: line_num,
                reason: format!("invalid base component in '{raw}'"),
            });
        }
        return Ok((
            src.to_string(),
            VersionSelector::Range {
                min: Some(ver),
                max: None,
                include_latest: true,
            },
        ));
    }
    if let Some((src, rest)) = raw.split_once("<=") {
        let ver =
            rest.trim()
                .parse::<u32>()
                .map_err(|_| SubstitutionConfigError::InvalidConfLine {
                    line: line_num,
                    reason: format!("invalid '<=' version in '{raw}'"),
                })?;
        let src = src.trim();
        if src.is_empty() || src.contains('@') {
            return Err(SubstitutionConfigError::InvalidConfLine {
                line: line_num,
                reason: format!("invalid base component in '{raw}'"),
            });
        }
        return Ok((
            src.to_string(),
            VersionSelector::Range {
                min: None,
                max: Some(ver),
                include_latest: false,
            },
        ));
    }
    if let Some((src, rest)) = raw.split_once('@') {
        let src = src.trim();
        if src.is_empty() {
            return Err(SubstitutionConfigError::InvalidConfLine {
                line: line_num,
                reason: format!("empty component name in '{raw}'"),
            });
        }
        if let Some((lo_s, hi_s)) = rest.split_once("..=") {
            let lo = lo_s.trim().parse::<u32>().map_err(|_| {
                SubstitutionConfigError::InvalidConfLine {
                    line: line_num,
                    reason: format!("invalid range start version in '{raw}'"),
                }
            })?;
            let hi_clean = hi_s.trim().strip_prefix('@').unwrap_or(hi_s.trim());
            let hi =
                hi_clean
                    .parse::<u32>()
                    .map_err(|_| SubstitutionConfigError::InvalidConfLine {
                        line: line_num,
                        reason: format!("invalid range end version in '{raw}'"),
                    })?;
            if lo > hi {
                return Err(SubstitutionConfigError::InvalidConfLine {
                    line: line_num,
                    reason: format!("descending version range '{lo}..={hi}' in '{raw}'"),
                });
            }
            return Ok((
                src.to_string(),
                VersionSelector::Range {
                    min: Some(lo),
                    max: Some(hi),
                    include_latest: false,
                },
            ));
        }
        if rest.trim() == "*" {
            return Ok((src.to_string(), VersionSelector::Any));
        }
        let ver =
            rest.trim()
                .parse::<u32>()
                .map_err(|_| SubstitutionConfigError::InvalidConfLine {
                    line: line_num,
                    reason: format!("invalid exact version in '{raw}'"),
                })?;
        return Ok((src.to_string(), VersionSelector::Exact { version: ver }));
    }
    Ok((raw.trim().to_string(), VersionSelector::LatestOnly))
}

fn collect_refs_in_kage_body(kage: &str, out: &mut BTreeSet<String>) {
    for stroke in parse_kage(kage) {
        if let Stroke::ComponentRef { name, .. } = stroke
            && parse_glyph_ref(&name).1.is_some()
        {
            out.insert(name);
        }
    }
}

impl PartSubstitutionConfig {
    /// Parse a single-profile `subst_parts.conf`-style line list:
    /// `source[>=N|<=N|@N|@A..=@B|@*] target[@M]`
    pub fn from_subst_parts_conf(
        profile_name: &str,
        text: &str,
    ) -> Result<Self, SubstitutionConfigError> {
        let mut rules = Vec::new();
        for (idx, raw_line) in text.lines().enumerate() {
            let line_num = idx + 1;
            let no_comment = raw_line.split('#').next().unwrap_or("").trim();
            if no_comment.is_empty() {
                continue;
            }
            let parts: Vec<&str> = no_comment.split_whitespace().collect();
            if parts.len() != 2 {
                return Err(SubstitutionConfigError::InvalidConfLine {
                    line: line_num,
                    reason: format!(
                        "expected `<source[selector]> <target>`, found {} token(s)",
                        parts.len()
                    ),
                });
            }
            let (source, selector) = parse_conf_lhs(parts[0], line_num)?;
            let target = parts[1].trim().to_string();
            if target.is_empty() {
                return Err(SubstitutionConfigError::InvalidConfLine {
                    line: line_num,
                    reason: "empty target glyph".to_string(),
                });
            }
            rules.push(PartSubstitutionRule {
                source,
                selector,
                target,
                note: None,
            });
        }

        let mut profiles = BTreeMap::new();
        profiles.insert(
            profile_name.to_string(),
            PartSubstitutionProfile {
                description: Some("Imported from subst_parts.conf".to_string()),
                extends: None,
                rules,
                custom_parts: BTreeMap::new(),
            },
        );
        Ok(Self {
            schema_version: 1,
            default_profile: Some(profile_name.to_string()),
            custom_parts: BTreeMap::new(),
            profiles,
        })
    }

    /// Resolve `profile_name` (or `default_profile`), flattening `extends` inheritance.
    pub fn resolve_profile(
        &self,
        profile_name: Option<&str>,
    ) -> Result<ResolvedPartProfile, SubstitutionConfigError> {
        let target_name = profile_name
            .or(self.default_profile.as_deref())
            .ok_or(SubstitutionConfigError::MissingDefaultProfile)?;
        if !self.profiles.contains_key(target_name) {
            return Err(SubstitutionConfigError::UnknownProfile(
                target_name.to_string(),
            ));
        }

        // Build inheritance chain from child -> ancestor while detecting cycles.
        let mut chain: Vec<(&str, &PartSubstitutionProfile)> = Vec::new();
        let mut seen = HashSet::new();
        let mut cur_name = target_name;
        loop {
            if !seen.insert(cur_name.to_string()) {
                return Err(SubstitutionConfigError::ProfileExtendsCycle(
                    cur_name.to_string(),
                ));
            }
            let prof = self
                .profiles
                .get(cur_name)
                .ok_or_else(|| SubstitutionConfigError::UnknownProfile(cur_name.to_string()))?;
            chain.push((cur_name, prof));
            if let Some(ref parent) = prof.extends {
                cur_name = parent.as_str();
            } else {
                break;
            }
        }

        // Custom parts: config-level shared < parent profiles < child profile.
        let mut custom_parts = self.custom_parts.clone();
        for (_name, prof) in chain.iter().rev() {
            for (k, v) in &prof.custom_parts {
                custom_parts.insert(k.trim().to_string(), v.trim().to_string());
            }
        }

        // Rules: child rules appear first so more specific overrides win over parents.
        let mut rules = Vec::new();
        for (_name, prof) in &chain {
            for rule in &prof.rules {
                let src = rule.source.trim();
                let tgt = rule.target.trim();
                let idx = rules.len();
                if src.is_empty() {
                    return Err(SubstitutionConfigError::InvalidRule {
                        index: idx,
                        reason: "rule source must not be empty".to_string(),
                    });
                }
                if src.contains('@') {
                    return Err(SubstitutionConfigError::InvalidRule {
                        index: idx,
                        reason: format!(
                            "rule source '{src}' must not contain '@'; specify version constraints in selector"
                        ),
                    });
                }
                if tgt.is_empty() {
                    return Err(SubstitutionConfigError::InvalidRule {
                        index: idx,
                        reason: format!("rule for '{src}' must have a non-empty target"),
                    });
                }
                if let VersionSelector::Range {
                    min: Some(a),
                    max: Some(b),
                    ..
                } = rule.selector
                    && a > b
                {
                    return Err(SubstitutionConfigError::InvalidRule {
                        index: idx,
                        reason: format!("rule for '{src}' has descending range min={a} > max={b}"),
                    });
                }
                rules.push(PartSubstitutionRule {
                    source: src.to_string(),
                    selector: rule.selector.clone(),
                    target: tgt.to_string(),
                    note: rule.note.clone(),
                });
            }
        }

        Ok(ResolvedPartProfile::from_parts(
            target_name.to_string(),
            rules,
            custom_parts,
        ))
    }

    /// Collect all explicit `@N` component references needed by the selected profile
    /// (or across all profiles when `profile_name` is `None` and no `default_profile` is set).
    pub fn collect_required_history_refs(&self, profile_name: Option<&str>) -> Vec<String> {
        let mut refs = BTreeSet::new();
        for body in self.custom_parts.values() {
            collect_refs_in_kage_body(body, &mut refs);
        }

        let target_profile = profile_name.or(self.default_profile.as_deref());
        if let Some(name) = target_profile
            && let Ok(resolved) = self.resolve_profile(Some(name))
        {
            for rule in &resolved.rules {
                if parse_glyph_ref(&rule.target).1.is_some() {
                    refs.insert(rule.target.clone());
                }
            }
            for body in resolved.custom_parts.values() {
                collect_refs_in_kage_body(body, &mut refs);
            }
            return refs.into_iter().collect();
        }

        for prof in self.profiles.values() {
            for rule in &prof.rules {
                let tgt = rule.target.trim();
                if parse_glyph_ref(tgt).1.is_some() {
                    refs.insert(tgt.to_string());
                }
            }
            for body in prof.custom_parts.values() {
                collect_refs_in_kage_body(body, &mut refs);
            }
        }
        refs.into_iter().collect()
    }

    /// Collect all explicit `@N` component references across `custom_parts` and every profile.
    pub fn collect_all_required_history_refs(&self) -> Vec<String> {
        let mut refs = BTreeSet::new();
        for body in self.custom_parts.values() {
            collect_refs_in_kage_body(body, &mut refs);
        }
        for prof in self.profiles.values() {
            for rule in &prof.rules {
                let tgt = rule.target.trim();
                if parse_glyph_ref(tgt).1.is_some() {
                    refs.insert(tgt.to_string());
                }
            }
            for body in prof.custom_parts.values() {
                collect_refs_in_kage_body(body, &mut refs);
            }
        }
        refs.into_iter().collect()
    }
}

/// Flattened, validated single-profile rule table ready for fast O(1) per-component matching.
#[derive(Debug, Clone)]
pub struct ResolvedPartProfile {
    pub name: String,
    pub rules: Vec<PartSubstitutionRule>,
    pub custom_parts: BTreeMap<String, String>,
    rules_by_source: HashMap<String, Vec<usize>>,
}

impl ResolvedPartProfile {
    fn from_parts(
        name: String,
        rules: Vec<PartSubstitutionRule>,
        custom_parts: BTreeMap<String, String>,
    ) -> Self {
        let mut rules_by_source: HashMap<String, Vec<usize>> = HashMap::new();
        for (idx, r) in rules.iter().enumerate() {
            rules_by_source
                .entry(r.source.clone())
                .or_default()
                .push(idx);
        }
        Self {
            name,
            rules,
            custom_parts,
            rules_by_source,
        }
    }

    pub fn is_empty(&self) -> bool {
        self.rules.is_empty()
    }

    /// Match a `99:` requested component reference against rules in priority order.
    pub fn match_rule(&self, requested_ref: &str) -> Option<(usize, &PartSubstitutionRule)> {
        let (base, version) = parse_glyph_ref(requested_ref);
        let candidate_indices = self.rules_by_source.get(base)?;
        for &idx in candidate_indices {
            let rule = &self.rules[idx];
            if rule.selector.matches(version) {
                return Some((idx, rule));
            }
        }
        None
    }
}

/// Non-mutating `GlyphStore` overlay wrapper applying a [`ResolvedPartProfile`] to `99:` refs.
///
/// Resolution order:
/// 1. Root glyph lookup (`get`, `get_resolved`, `get_exact`) always delegates directly to `base`,
///    so switching profiles on a single shared store never mutates base definitions or root glyphs.
/// 2. Component reference lookup (`resolve_component`, invoked for every `99:` entry at every
///    nesting depth):
///    - If `profile` is `None` or no rule matches `(base_name, version)` of the requested reference,
///      delegates to `base.resolve_component(name)` (preserving exact base-store behavior including
///      `ignore_version` fallback).
///    - If a rule matches `name` (evaluated **before** base-store `@N -> latest` fallback), resolves
///      `rule.target` strictly:
///      a. `profile.custom_parts.get(target)`
///      b. `base.get_exact(target)` (no silent `@N -> latest` fallback for explicit `@N` targets)
///      c. Otherwise returns `ComponentLookup::MissingSubstitutionTarget`.
#[derive(Clone, Copy)]
pub struct ProfiledGlyphStore<'a, S: GlyphStore + ?Sized> {
    base: &'a S,
    profile: Option<&'a ResolvedPartProfile>,
}

impl<'a, S: GlyphStore + ?Sized> ProfiledGlyphStore<'a, S> {
    pub fn new(base: &'a S, profile: Option<&'a ResolvedPartProfile>) -> Self {
        Self { base, profile }
    }

    pub fn base(&self) -> &'a S {
        self.base
    }

    pub fn profile(&self) -> Option<&'a ResolvedPartProfile> {
        self.profile
    }
}

impl<'a, S: GlyphStore + ?Sized> GlyphStore for ProfiledGlyphStore<'a, S> {
    fn get(&self, name: &str) -> Option<&str> {
        self.base.get(name)
    }

    fn get_resolved<'r>(&self, name: &'r str) -> Option<(&'r str, &str)> {
        self.base.get_resolved(name)
    }

    fn get_exact(&self, name: &str) -> Option<&str> {
        self.base.get_exact(name)
    }

    fn resolve_component<'r>(&'r self, name: &'r str) -> ComponentLookup<'r> {
        let Some(profile) = self.profile else {
            return self.base.resolve_component(name);
        };
        let Some((rule_index, rule)) = profile.match_rule(name) else {
            return self.base.resolve_component(name);
        };

        let source_resolved_key = self.base.get_resolved(name).map(|(k, _)| k);
        let target_ref = rule.target.as_str();
        if let Some((target_resolved_key, kage)) = profile.custom_parts.get_key_value(target_ref) {
            return ComponentLookup::Substituted {
                source_resolved_key,
                target_ref,
                target_resolved_key: target_resolved_key.as_str(),
                kage: kage.as_str(),
                rule_index,
            };
        }
        if let Some(kage) = self.base.get_exact(target_ref) {
            return ComponentLookup::Substituted {
                source_resolved_key,
                target_ref,
                target_resolved_key: target_ref,
                kage,
                rule_index,
            };
        }

        ComponentLookup::MissingSubstitutionTarget {
            source_resolved_key,
            target_ref,
            rule_index,
        }
    }
}

/// Static validation finding detected when inspecting a resolved profile against a store.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum ProfileDiagnostic {
    MissingTarget {
        rule_index: usize,
        source: String,
        selector: VersionSelector,
        target: String,
    },
    RuleChainCycle {
        rule_index: usize,
        cycle: Vec<String>,
    },
    ExpansionCycle {
        rule_index: usize,
        source: String,
        target: String,
        cycle: Vec<String>,
    },
    MissingTargetDependency {
        rule_index: usize,
        target: String,
        missing_ref: String,
        parent: String,
    },
}

/// Full static validation summary for a [`ResolvedPartProfile`].
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ProfileValidationReport {
    pub profile: String,
    pub rule_count: usize,
    pub diagnostics: Vec<ProfileDiagnostic>,
    pub is_valid: bool,
}

fn format_rule_edge(idx: usize, rule: &PartSubstitutionRule) -> String {
    format!(
        "#{idx}:{}({})->{}",
        rule.source,
        rule.selector.describe(),
        rule.target
    )
}

#[allow(clippy::too_many_arguments)]
fn check_target_dependencies<S: GlyphStore + ?Sized>(
    store: &ProfiledGlyphStore<'_, S>,
    rule_index: usize,
    rule_source: &str,
    rule_target: &str,
    cur_key: &str,
    cur_kage: &str,
    depth: usize,
    max_depth: usize,
    stack: &mut Vec<String>,
    safe_cache: &mut HashSet<String>,
    reported_cycles: &mut HashSet<(usize, String)>,
    reported_missing: &mut HashSet<(usize, String, String)>,
    diagnostics: &mut Vec<ProfileDiagnostic>,
) {
    if depth >= max_depth {
        return;
    }
    for stroke in parse_kage(cur_kage) {
        let Stroke::ComponentRef { name, .. } = stroke else {
            continue;
        };
        enum NextStep {
            Recurse { key: String, kage: String },
            Cycle(Vec<String>),
            Missing(String),
        }
        let step = match store.resolve_component(&name) {
            ComponentLookup::Direct { resolved_key, kage } => {
                if stack.iter().any(|s| s == resolved_key) {
                    let mut cyc = stack.clone();
                    cyc.push(resolved_key.to_string());
                    NextStep::Cycle(cyc)
                } else {
                    NextStep::Recurse {
                        key: resolved_key.to_string(),
                        kage: kage.to_string(),
                    }
                }
            }
            ComponentLookup::Substituted {
                target_resolved_key,
                kage,
                ..
            } => {
                if stack.iter().any(|s| s == target_resolved_key) {
                    let mut cyc = stack.clone();
                    cyc.push(format!("{name} -> {target_resolved_key}"));
                    NextStep::Cycle(cyc)
                } else {
                    NextStep::Recurse {
                        key: target_resolved_key.to_string(),
                        kage: kage.to_string(),
                    }
                }
            }
            ComponentLookup::MissingSubstitutionTarget { target_ref, .. } => {
                NextStep::Missing(format!("{name} -> {target_ref}"))
            }
            ComponentLookup::Missing => NextStep::Missing(name.clone()),
        };

        match step {
            NextStep::Recurse { key, kage } => {
                if safe_cache.contains(&key) {
                    continue;
                }
                let before_len = diagnostics.len();
                stack.push(key.clone());
                check_target_dependencies(
                    store,
                    rule_index,
                    rule_source,
                    rule_target,
                    &key,
                    &kage,
                    depth + 1,
                    max_depth,
                    stack,
                    safe_cache,
                    reported_cycles,
                    reported_missing,
                    diagnostics,
                );
                stack.pop();
                if diagnostics.len() == before_len {
                    safe_cache.insert(key);
                }
            }
            NextStep::Cycle(cycle) => {
                let sig = cycle.join(" -> ");
                if reported_cycles.insert((rule_index, sig)) {
                    diagnostics.push(ProfileDiagnostic::ExpansionCycle {
                        rule_index,
                        source: rule_source.to_string(),
                        target: rule_target.to_string(),
                        cycle,
                    });
                }
            }
            NextStep::Missing(missing_ref) => {
                if reported_missing.insert((rule_index, cur_key.to_string(), missing_ref.clone())) {
                    diagnostics.push(ProfileDiagnostic::MissingTargetDependency {
                        rule_index,
                        target: rule_target.to_string(),
                        missing_ref,
                        parent: cur_key.to_string(),
                    });
                }
            }
        }
    }
}

/// Diagnose missing targets, rule-chain cycles, expansion cycles, and missing target dependencies.
pub fn validate_profile<S: GlyphStore + ?Sized>(
    base: &S,
    profile: &ResolvedPartProfile,
) -> ProfileValidationReport {
    let mut diagnostics = Vec::new();
    let profiled = ProfiledGlyphStore::new(base, Some(profile));
    let mut safe_cache = HashSet::new();
    let mut reported_exp_cycles = HashSet::new();
    let mut reported_missing_deps = HashSet::new();
    let mut reported_chain_cycles: HashSet<Vec<usize>> = HashSet::new();

    for (idx, rule) in profile.rules.iter().enumerate() {
        let target_kage = profile
            .custom_parts
            .get(&rule.target)
            .map(String::as_str)
            .or_else(|| base.get_exact(&rule.target));
        let Some(kage_body) = target_kage else {
            diagnostics.push(ProfileDiagnostic::MissingTarget {
                rule_index: idx,
                source: rule.source.clone(),
                selector: rule.selector.clone(),
                target: rule.target.clone(),
            });
            continue;
        };

        // Check for rule-chain loops (allowing single-step base@>=N -> base@M version pins).
        let (target_base, target_ver) = parse_glyph_ref(&rule.target);
        let self_identity_ver = matches!(rule.selector, VersionSelector::Exact { version } if Some(version) == target_ver);
        let self_unversioned = target_base == rule.source && target_ver.is_none();
        if self_unversioned || (target_base == rule.source && self_identity_ver) {
            if reported_chain_cycles.insert(vec![idx]) {
                diagnostics.push(ProfileDiagnostic::RuleChainCycle {
                    rule_index: idx,
                    cycle: vec![format_rule_edge(idx, rule)],
                });
            }
        } else if !(target_base == rule.source && target_ver.is_some()) {
            let mut visited = vec![idx];
            let mut chain_labels = vec![format_rule_edge(idx, rule)];
            let mut cur_target = rule.target.as_str();
            while let Some((next_idx, next_rule)) = profile.match_rule(cur_target) {
                chain_labels.push(format_rule_edge(next_idx, next_rule));
                if let Some(pos) = visited.iter().position(|&v| v == next_idx) {
                    let mut canon = visited[pos..].to_vec();
                    canon.sort_unstable();
                    if reported_chain_cycles.insert(canon) {
                        diagnostics.push(ProfileDiagnostic::RuleChainCycle {
                            rule_index: idx,
                            cycle: chain_labels,
                        });
                    }
                    break;
                }
                let (nb, nv) = parse_glyph_ref(&next_rule.target);
                if nb == next_rule.source && nv.is_some() {
                    break;
                }
                visited.push(next_idx);
                cur_target = next_rule.target.as_str();
            }
        }

        // Check full KAGE expansion tree under `profiled`.
        let mut stack = vec![rule.target.clone()];
        check_target_dependencies(
            &profiled,
            idx,
            &rule.source,
            &rule.target,
            &rule.target,
            kage_body,
            0,
            16,
            &mut stack,
            &mut safe_cache,
            &mut reported_exp_cycles,
            &mut reported_missing_deps,
            &mut diagnostics,
        );
    }

    let is_valid = diagnostics.is_empty();
    ProfileValidationReport {
        profile: profile.name.clone(),
        rule_count: profile.rules.len(),
        diagnostics,
        is_valid,
    }
}

/// Distinct `(requested_ref, source_resolved_key, target_resolved_key)` pair observed during expansion.
#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
pub struct ResolvedVersionPair {
    pub requested_ref: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_resolved_key: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub target_resolved_key: Option<String>,
}

/// Per-rule impact summary showing resolved source/target versions and affected parent glyphs.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct RuleImpactEntry {
    pub rule_index: usize,
    pub source: String,
    pub selector: VersionSelector,
    pub target: String,
    pub hit_count: usize,
    pub affected_glyph_count: usize,
    pub resolved_pairs: Vec<ResolvedVersionPair>,
    pub sample_parent_glyphs: Vec<String>,
}

/// Individual parent glyph affected by one or more substitution rules.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct AffectedGlyphEntry {
    pub glyph_name: String,
    pub events: Vec<SubstitutionEvent>,
}

/// Aggregate substitution report shared between `inspect-parts` and `build-font` manifests.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct SubstitutionImpactSummary {
    pub profile: String,
    pub total_glyphs_checked: usize,
    pub affected_glyph_count: usize,
    pub total_substitution_hits: usize,
    pub diagnostics: Vec<ProfileDiagnostic>,
    pub rule_hits: Vec<RuleImpactEntry>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub affected_glyphs: Vec<AffectedGlyphEntry>,
}

struct RuleAccumulator {
    rule_index: usize,
    rule: PartSubstitutionRule,
    hit_count: usize,
    affected_glyphs: BTreeSet<String>,
    resolved_pairs: BTreeSet<ResolvedVersionPair>,
    sample_parents: Vec<String>,
}

/// Incremental aggregator of [`ExpandResult::substitutions`] across rendered or inspected glyphs.
pub struct SubstitutionImpactBuilder {
    profile_name: String,
    max_sample_parents_per_rule: usize,
    include_all_affected: bool,
    total_glyphs_checked: usize,
    affected_glyph_count: usize,
    total_substitution_hits: usize,
    accumulators: Vec<RuleAccumulator>,
    affected_glyphs: Vec<AffectedGlyphEntry>,
}

impl SubstitutionImpactBuilder {
    pub fn new(
        profile: &ResolvedPartProfile,
        max_sample_parents_per_rule: usize,
        include_all_affected: bool,
    ) -> Self {
        let accumulators = profile
            .rules
            .iter()
            .enumerate()
            .map(|(rule_index, rule)| RuleAccumulator {
                rule_index,
                rule: rule.clone(),
                hit_count: 0,
                affected_glyphs: BTreeSet::new(),
                resolved_pairs: BTreeSet::new(),
                sample_parents: Vec::new(),
            })
            .collect();
        Self {
            profile_name: profile.name.clone(),
            max_sample_parents_per_rule,
            include_all_affected,
            total_glyphs_checked: 0,
            affected_glyph_count: 0,
            total_substitution_hits: 0,
            accumulators,
            affected_glyphs: Vec::new(),
        }
    }

    pub fn record(&mut self, glyph_name: &str, expanded: &ExpandResult) {
        self.total_glyphs_checked += 1;
        if expanded.substitutions.is_empty() {
            return;
        }
        self.affected_glyph_count += 1;
        self.total_substitution_hits += expanded.substitutions.len();
        for ev in &expanded.substitutions {
            if let Some(acc) = self.accumulators.get_mut(ev.rule_index) {
                acc.hit_count += 1;
                if acc.affected_glyphs.insert(glyph_name.to_string())
                    && acc.sample_parents.len() < self.max_sample_parents_per_rule
                {
                    acc.sample_parents.push(glyph_name.to_string());
                }
                acc.resolved_pairs.insert(ResolvedVersionPair {
                    requested_ref: ev.requested_ref.clone(),
                    source_resolved_key: ev.source_resolved_key.clone(),
                    target_resolved_key: ev.target_resolved_key.clone(),
                });
            }
        }
        if self.include_all_affected {
            self.affected_glyphs.push(AffectedGlyphEntry {
                glyph_name: glyph_name.to_string(),
                events: expanded.substitutions.clone(),
            });
        }
    }

    pub fn finish(self, diagnostics: Vec<ProfileDiagnostic>) -> SubstitutionImpactSummary {
        let rule_hits = self
            .accumulators
            .into_iter()
            .map(|acc| RuleImpactEntry {
                rule_index: acc.rule_index,
                source: acc.rule.source,
                selector: acc.rule.selector,
                target: acc.rule.target,
                hit_count: acc.hit_count,
                affected_glyph_count: acc.affected_glyphs.len(),
                resolved_pairs: acc.resolved_pairs.into_iter().collect(),
                sample_parent_glyphs: acc.sample_parents,
            })
            .collect();
        SubstitutionImpactSummary {
            profile: self.profile_name,
            total_glyphs_checked: self.total_glyphs_checked,
            affected_glyph_count: self.affected_glyph_count,
            total_substitution_hits: self.total_substitution_hits,
            diagnostics,
            rule_hits,
            affected_glyphs: self.affected_glyphs,
        }
    }
}

/// Validate `profile` and inspect its impact over `glyph_names` without mutating `base`.
pub fn inspect_glyphs_with_profile<'a, S: GlyphStore + ?Sized>(
    base: &'a S,
    profile: &'a ResolvedPartProfile,
    glyph_names: impl IntoIterator<Item = &'a str>,
    max_depth: usize,
    max_sample_parents_per_rule: usize,
    include_all_affected: bool,
) -> SubstitutionImpactSummary {
    let validation = validate_profile(base, profile);
    let profiled = ProfiledGlyphStore::new(base, Some(profile));
    let mut builder =
        SubstitutionImpactBuilder::new(profile, max_sample_parents_per_rule, include_all_affected);
    for gname in glyph_names {
        let exp = crate::expand::expand_glyph(&profiled, gname, max_depth);
        builder.record(gname, &exp);
    }
    builder.finish(validation.diagnostics)
}
