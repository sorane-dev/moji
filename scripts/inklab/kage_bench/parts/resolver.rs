//! A view of a single root in a pinned component substitution profile.
//!
//! Do not swap the root or mutate the source store. Resolve a 99 edge once
//! against the unmodified store; match a requested version only when exact.
//! Rewrite just the name field, so the native expander still handles mapping,
//! nested frames, transforms and all optional forms of 99 stretch. An alias
//! (a glyph containing just a 99 reference) is an ordinary parent here.
use std::collections::{BTreeMap, BTreeSet};

use moji_kage_format::{
    ExpandResult, GlyphStore, MemoryGlyphStore, Stroke, expand_glyph, parse_kage,
};
use serde::{Deserialize, Serialize};

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Profile {
    pub name: String,
    pub rules: Vec<Rule>,
}
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Rule {
    pub source: String,
    /// Optional limit on the exact *resolved immediate parent*, not the root.
    pub parent: Option<String>,
    pub on: Versions,
    pub target: String,
    // This optional guard is evaluated *after* the normal overlays.
    pub expect: Option<String>,
}
#[derive(Debug, Deserialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum Versions {
    Latest,
    Range { first: u32, last: u32 },
}
#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
pub struct Match {
    pub via: Vec<String>,
    pub field: usize,
    pub requested: String,
    pub resolved: String,
    pub target: String,
    pub target_resolved: String,
    pub rule: usize,
}
#[derive(Debug)]
pub struct View<'s> {
    source: &'s MemoryGlyphStore,
    root: String,
    changed: BTreeMap<String, String>,
    pub hits: Vec<Match>,
    pub skipped_fallbacks: BTreeSet<String>,
}

fn valid(name: &str) -> bool {
    !name.is_empty()
        && !name
            .chars()
            .any(|c| matches!(c, '$' | ':' | '@' | '|') || c.is_whitespace() || c.is_control())
}
fn revision(name: &str) -> Option<(&str, Option<u32>)> {
    if let Some((base, v)) = name.rsplit_once('@') {
        let n = v.parse::<u32>().ok()?;
        if valid(base) && n > 0 && v == n.to_string() {
            return Some((base, Some(n)));
        }
        return None;
    }
    valid(name).then_some((name, None))
}

impl Versions {
    fn includes(&self, v: Option<u32>) -> bool {
        match (self, v) {
            (Self::Latest, None) => true,
            (Self::Range { first, last }, Some(n)) => (*first..=*last).contains(&n),
            _ => false,
        }
    }
    fn overlaps(&self, b: &Self) -> bool {
        match (self, b) {
            (Self::Latest, Self::Latest) => true,
            (Self::Range { first: a, last: b }, Self::Range { first: c, last: d }) => {
                a <= d && c <= b
            }
            _ => false,
        }
    }
}

impl Profile {
    pub fn checked(json: &str, source: &MemoryGlyphStore) -> Result<Self, String> {
        let profile: Self = serde_json::from_str(json).map_err(|e| e.to_string())?;
        if profile.name.trim().is_empty() {
            return Err("missing profile name".into());
        }
        for (i, rule) in profile.rules.iter().enumerate() {
            if !valid(&rule.source)
                || revision(&rule.target).is_none()
                || rule.parent.as_ref().is_some_and(|s| revision(s).is_none())
            {
                return Err(format!("invalid part name in rule {i}"));
            }
            if let Versions::Range { first, last } = rule.on
                && (first < 1 || first > last)
            {
                return Err(format!("invalid range in rule {i}"));
            }
            for other in &profile.rules[..i] {
                if rule.source == other.source
                    && rule.on.overlaps(&other.on)
                    && (rule.parent.is_none()
                        || other.parent.is_none()
                        || rule.parent == other.parent)
                {
                    return Err(format!("ambiguous source {} in rule {i}", rule.source));
                }
            }
            let key = &rule.target;
            let Some(data) = source.get_exact(key) else {
                return Err(format!("missing exact target {key}"));
            };
            if parse_kage(data).is_empty() {
                return Err(format!("empty target {key}"));
            }
        }
        Ok(profile)
    }
    fn rule(&self, key: &str, parent: &str) -> Option<(usize, &Rule)> {
        let (base, version) = revision(key)?;
        self.rules.iter().enumerate().find(|(_, r)| {
            r.source == base
                && r.on.includes(version)
                && r.parent.as_ref().is_none_or(|key| key == parent)
        })
    }
    pub fn view<'s>(&self, source: &'s MemoryGlyphStore, root: &str) -> Result<View<'s>, String> {
        let mut view = View {
            source,
            root: root.to_owned(),
            changed: BTreeMap::new(),
            hits: vec![],
            skipped_fallbacks: BTreeSet::new(),
        };
        if !self.rules.is_empty() {
            view.compile(self, root, &mut vec![], false)?;
        }
        Ok(view)
    }
}
impl<'s> View<'s> {
    fn compile(
        &mut self,
        profile: &Profile,
        request: &str,
        stack: &mut Vec<String>,
        strict: bool,
    ) -> Result<(), String> {
        let Some((key, data)) = self.source.get_resolved(request) else {
            if !strict {
                return Ok(());
            }
            return Err(format!("unresolved {request} in {stack:?}"));
        };
        // A pre-existing, unrelated cycle is still handled by the normal
        // expander. A cycle on any replaced branch is always an error.
        if stack.len() > 12 || stack.iter().any(|a| a == key) {
            if !strict {
                return Ok(());
            }
            return Err(format!("cycle or depth limit at {key} in {stack:?}"));
        }
        stack.push(key.to_string());
        let mut replacements = Vec::new();
        for (field, raw) in data.split('$').enumerate() {
            let Some((code, _)) = raw.split_once(':') else {
                continue;
            };
            if code.trim().parse::<i32>() != Ok(99) {
                continue;
            }
            let Some(Stroke::ComponentRef { name, .. }) = parse_kage(raw).into_iter().next() else {
                continue;
            };
            let matched = profile.rule(&name, key);
            let current = self.source.get_resolved(&name);
            let exact = current.is_some_and(|(key, _)| key == name);
            let mut child = &name;
            if matched.is_some() && !exact {
                self.skipped_fallbacks.insert(name.clone());
            }
            if let (Some((id, rule)), Some((resolved, before))) = (matched, current)
                && exact
            {
                if rule
                    .expect
                    .as_ref()
                    .is_some_and(|s| s.trim() != before.trim())
                {
                    return Err(format!("source {name} changed in {stack:?}"));
                }
                child = &rule.target;
                if self.source.get_exact(child).is_none() {
                    return Err(format!("missing exact target {child}"));
                }
                let mut fields: Vec<_> = raw.split(':').collect();
                fields[7] = child;
                replacements.push((field, fields.join(":")));
                self.hits.push(Match {
                    via: stack.clone(),
                    field,
                    requested: name.clone(),
                    resolved: resolved.to_owned(),
                    target: child.clone(),
                    target_resolved: child.clone(),
                    rule: id,
                });
            }
            self.compile(
                profile,
                child,
                stack,
                strict || (matched.is_some() && exact),
            )?;
        }
        if !replacements.is_empty() {
            let mut fields: Vec<_> = data.split('$').collect();
            for (i, new) in &replacements {
                fields[*i] = new;
            }
            self.changed.insert(key.to_owned(), fields.join("$"));
        }
        stack.pop();
        Ok(())
    }

    pub fn expand(&self) -> Result<ExpandResult, String> {
        let e = expand_glyph(self, &self.root, 12);
        if !self.hits.is_empty()
            && (e.truncated_depth || !e.missing_refs.is_empty() || e.strokes.is_empty())
        {
            return Err(format!(
                "incomplete profiled glyph {}: {:?}",
                self.root, e.missing_refs
            ));
        }
        Ok(e)
    }

    /// Independent replay for a preview bundle. Materialize the reachable
    /// closure using exact keys. No version/fallback settings are changed.
    pub fn preview_store(&self) -> Result<MemoryGlyphStore, String> {
        let mut local = MemoryGlyphStore::new();
        local.ignore_version = self.source.ignore_version;
        let mut pending = vec![self.root.clone()];
        while let Some(request) = pending.pop() {
            let (key, data) = self
                .get_resolved(&request)
                .ok_or_else(|| format!("missing {request}"))?;
            if local.contains_exact(key) {
                continue;
            }
            local.insert(key, data);
            for s in parse_kage(data) {
                if let Stroke::ComponentRef { name, .. } = s {
                    pending.push(name)
                }
            }
        }
        Ok(local)
    }
}
impl GlyphStore for View<'_> {
    fn get(&self, key: &str) -> Option<&str> {
        self.get_resolved(key).map(|(_, v)| v)
    }
    fn get_resolved<'a>(&self, name: &'a str) -> Option<(&'a str, &str)> {
        let (key, value) = self.source.get_resolved(name)?;
        Some((
            key,
            self.changed.get(key).map(String::as_str).unwrap_or(value),
        ))
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    const TEST: &str = r#"{"name":"second","rules":[
       {"source":"cap","on":{"kind":"range","first":3,"last":5},"target":"alt@8"},
       {"source":"cap","on":{"kind":"latest"},"target":"latest"}
    ]}"#;
    const A: &str = "1:0:0:44:42:188:42";
    const B: &str = "1:0:0:44:50:188:50";
    const C: &str = "2:0:7:23:64:126:88:160:139";
    fn part(n: &str) -> String {
        format!("99:135:20:11:9:195:176:{n}:1:33:10")
    }
    fn store() -> MemoryGlyphStore {
        let mut s = MemoryGlyphStore::new();
        for n in ["cap", "cap@2", "cap@3", "cap@4", "cap@5", "cap@6", "alt"] {
            s.insert(n, A)
        }
        s.insert("alt@8", B);
        s.insert("latest", C);
        s.insert("alias", part("cap@4"));
        s.insert("sub", format!("{}$1:0:0:13:12:34:27", part("alias")));
        s.insert("root", part("sub"));
        s
    }
    #[test]
    fn exact_range_preserves_mapping_including_optional_stretch() {
        let mut store = store();
        let p = Profile::checked(TEST, &store).unwrap();
        for (i, name) in ["cap", "cap@2", "cap@3", "cap@4", "cap@5", "cap@6", "cap@99"]
            .into_iter()
            .enumerate()
        {
            store.insert("x", part(name));
            let view = p.view(&store, "x").unwrap();
            let target = match i {
                0 => "latest",
                2..=4 => "alt@8",
                _ => name,
            };
            assert_eq!(view.get("x"), Some(part(target).as_str()));
            let expected = moji_kage_format::expand_kage(&store, &part(target), 12);
            let got = view.expand().unwrap();
            assert_eq!(got.strokes, expected.strokes);
            assert!(got.used_99_stretch && got.used_99_opt_stretch);
            assert_eq!(view.hits.len(), usize::from(target != name));
            assert_eq!(store.get("x"), Some(part(name).as_str()));
        }
        let root = p.view(&store, "cap@4").unwrap();
        assert_eq!(root.get("cap@4"), Some(A));
        assert_eq!(root.hits.len(), 0);
    }
    #[test]
    fn exact_history_miss_does_not_match_the_latest_rule() {
        let mut s = MemoryGlyphStore::new();
        s.insert("cap", A);
        s.insert("y", part("cap@4"));
        s.insert("alt@8", B);
        s.insert("latest", C);
        let p = Profile::checked(TEST, &s).unwrap();
        let leaf = p.view(&s, "y").unwrap();
        assert!(leaf.hits.is_empty());
        assert!(leaf.skipped_fallbacks.contains("cap@4"));
        assert_eq!(
            leaf.expand().unwrap().strokes,
            expand_glyph(&s, "y", 12).strokes
        );
        s.ignore_version = false;
        assert_eq!(
            p.view(&s, "y").unwrap().expand().unwrap().missing_refs,
            vec!["cap@4"]
        );
    }
    #[test]
    fn alias_trace_and_preview_are_reproducible() {
        let s = store();
        let p = Profile::checked(TEST, &s).unwrap();
        let v = p.view(&s, "root").unwrap();
        assert_eq!(v.hits[0].via, vec!["root", "sub", "alias"]);
        assert_eq!(v.hits[0].resolved, "cap@4");
        assert_eq!(v.hits[0].target_resolved, "alt@8");
        let ink = v.expand().unwrap();
        assert_ne!(ink.strokes, expand_glyph(&s, "root", 12).strokes);
        let preview = v.preview_store().unwrap();
        let replay = expand_glyph(&preview, "root", 12);
        assert_eq!(ink.strokes, replay.strokes);
        assert_eq!(ink.source_entry_indices, replay.source_entry_indices);
        assert_eq!(s.get("alias"), Some(part("cap@4").as_str()));
    }
    #[test]
    fn parent_key_is_the_immediate_resolved_version() {
        let mut s = store();
        s.insert("alias@3", part("cap@4"));
        s.insert("twin", [part("alias@3"), part("alias@6")].join("$"));
        let p = Profile::checked(
            &TEST.replace(
                r#""target":"alt@8""#,
                r#""target":"alt@8","parent":"alias@3""#,
            ),
            &s,
        )
        .unwrap();
        let v = p.view(&s, "twin").unwrap();
        assert_eq!(v.hits.len(), 1);
        assert_eq!(v.hits[0].via, vec!["twin", "alias@3"]);
        assert_eq!(v.get("alias@6"), Some(part("cap@4").as_str()));
        assert_eq!(v.get("alias@3"), Some(part("alt@8").as_str()));
        assert_eq!(
            v.expand().unwrap().strokes,
            expand_glyph(&v.preview_store().unwrap(), "twin", 12).strokes
        );
    }

    #[test]
    fn diagnosed_failures() {
        let mut s = store();
        for broken in [
            TEST.replace("alt@8", "alt@7"),
            TEST.replace("alt@8", "alt$more"),
            TEST.replace(r#""first":3"#, r#""first":6"#),
            TEST.replace(r#""kind":"latest""#, r#""kind":"range","first":5,"last":6"#),
        ] {
            assert!(Profile::checked(&broken, &s).is_err(), "{broken}")
        }
        let check = TEST.replace(
            r#""target":"alt@8""#,
            r#""target":"alt@8","expect":"changed""#,
        );
        let p = Profile::checked(&check, &s).unwrap();
        assert!(p.view(&s, "root").unwrap_err().contains("changed"));
        s.insert("alt@8", part("root"));
        let p = Profile::checked(TEST, &s).unwrap();
        assert!(p.view(&s, "root").unwrap_err().contains("cycle"));
        s.insert("alt@8", part("missing"));
        assert!(p.view(&s, "root").unwrap_err().contains("unresolved"));
    }
    #[test]
    fn distinct_edges_not_chained_and_profile_omission_is_identity() {
        let mut s = store();
        let def = [part("cap@4"), part("alt@8")].join("$$");
        s.insert("x", &def);
        let json = TEST.replace(
            r#""source":"cap","on":{"kind":"latest"}"#,
            r#""source":"alt","on":{"kind":"range","first":8,"last":8}"#,
        );
        let p = Profile::checked(&json, &s).unwrap();
        let v = p.view(&s, "x").unwrap();
        assert_eq!(
            v.hits.iter().map(|h| h.field).collect::<Vec<_>>(),
            vec![0, 2]
        );
        assert_eq!(
            v.get("x").unwrap(),
            [part("alt@8"), part("latest")].join("$$")
        );
        let off = Profile::checked(r#"{"name":"stock","rules":[]}"#, &s).unwrap();
        assert_eq!(off.view(&s, "x").unwrap().get("x"), Some(def.as_str()));
    }
}
