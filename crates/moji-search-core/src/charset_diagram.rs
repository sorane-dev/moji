//! Concentric nested character-set inclusion diagram (Euler/Venn-style view),
//! modeled after `gjs`'s `charset-diagram` component.
//!
//! Pure `std` + `serde` with zero DOM or inline-style dependencies so it runs
//! safely in Cloudflare Workers under strict `style-src 'self'` CSP and is
//! fully unit-testable on native targets.

use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Write;

use serde::{Deserialize, Serialize};

/// Hierarchy order from outermost (largest) to innermost (smallest).
pub const CHARSET_LEVEL_ORDER: &[(&str, &str, &str)] = &[
    ("gyosei", "行政事務標準文字", "Gyōsei"),
    ("mj", "文字情報基盤", "MJ"),
    ("koseki", "戸籍統一文字", "Koseki"),
    ("juki", "住基ネット統一文字", "Jūki"),
    ("x0213", "JIS X 0213", "X0213"),
    ("joyo", "常用漢字", "Jōyō"),
];

fn admin_keys_for_level(level: &str) -> &'static [&'static str] {
    match level {
        "joyo" => &["x0213"],
        "x0213" => &["x0213"],
        "juki" => &["juki"],
        "koseki" => &["koseki"],
        "mj" => &["mj"],
        "gyosei" => &["mj", "gj"],
        _ => &[],
    }
}

fn own_code_keys(level: &str) -> &'static [&'static str] {
    match level {
        "gyosei" => &["mj", "gj", "gj_pua"],
        "mj" => &["mj"],
        "koseki" => &["koseki"],
        "juki" => &["juki"],
        "x0213" => &["x0213"],
        "joyo" => &["joyo"],
        _ => &[],
    }
}

#[derive(Debug, Clone, Default)]
pub struct MemberInput {
    pub namespace: String,
    pub value: String,
    pub codepoint: Option<u32>,
    pub admin_codes: BTreeMap<String, Vec<String>>,
}

#[derive(Debug, Clone, Default)]
pub struct IvdInput {
    pub base_cp: u32,
    pub vs_cp: u32,
    pub collection: String,
    pub figure_code: String,
    pub ivs_admin_codes: BTreeMap<String, Vec<String>>,
}

#[derive(Debug, Clone, Default)]
pub struct DiagramInput {
    pub current_namespace: String,
    pub current_value: String,
    pub members: Vec<MemberInput>,
    pub ivd_sequences: Vec<IvdInput>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct CharsetTile {
    pub glyph: String,
    pub namespace: String,
    pub link_value: String,
    pub label: String,
    pub sub_label: Option<String>,
    pub collection: Option<String>,
    pub is_current: bool,
    pub is_secondary: bool,
    pub is_koseki_overlay: bool,
    #[serde(skip_serializing)]
    admin_codes: BTreeMap<String, Vec<String>>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct CharsetLevel {
    pub id: String,
    pub label: String,
    pub label_en: String,
    pub code: Option<String>,
    pub is_member: bool,
    pub entries: Vec<CharsetTile>,
    pub children: Vec<CharsetLevel>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct MembershipBadge {
    pub id: String,
    pub label: String,
    pub code: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct SummaryRow {
    pub id: String,
    pub label: String,
    pub code: Option<String>,
    pub glyph_count: usize,
    /// `"included"` | `"via_variant"` | `"not_included"`
    pub status: String,
    pub sample_glyphs: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct CharsetDiagram {
    pub badges: Vec<MembershipBadge>,
    pub hierarchy: Vec<CharsetLevel>,
    pub summary_rows: Vec<SummaryRow>,
}

fn first_code(map: &BTreeMap<String, Vec<String>>, key: &str) -> Option<String> {
    map.get(key)
        .and_then(|v| v.first())
        .map(String::as_str)
        .filter(|s| !s.is_empty() && *s != "1")
        .map(str::to_owned)
}

fn has_code(map: &BTreeMap<String, Vec<String>>, key: &str) -> bool {
    map.get(key).is_some_and(|v| !v.is_empty())
}

fn code_for_level(tile: &CharsetTile, level: &str) -> Option<String> {
    for &key in admin_keys_for_level(level) {
        if let Some(code) = tile.admin_codes.get(key).and_then(|v| v.first())
            && !code.is_empty()
        {
            return Some(code.clone());
        }
    }
    if level == "mj" && tile.label.starts_with("MJ") {
        return Some(tile.label.clone());
    }
    if level == "gyosei" && tile.label.starts_with("GJ") {
        return Some(tile.label.clone());
    }
    None
}

fn union_admin_codes(members: &[MemberInput]) -> BTreeMap<String, Vec<String>> {
    let mut union: BTreeMap<String, BTreeSet<String>> = BTreeMap::new();
    for m in members {
        for (k, vals) in &m.admin_codes {
            let entry = union.entry(k.clone()).or_default();
            for v in vals {
                if !v.is_empty() {
                    entry.insert(v.clone());
                }
            }
        }
        if m.namespace == "gj" {
            union.entry("gj".to_owned()).or_default().insert(m.value.clone());
        } else if m.namespace == "mj" {
            union.entry("mj".to_owned()).or_default().insert(m.value.clone());
        }
    }
    union
        .into_iter()
        .map(|(k, s)| (k, s.into_iter().collect()))
        .collect()
}

fn innermost_level_for_codes(admin_codes: &BTreeMap<String, Vec<String>>) -> Option<&'static str> {
    ["joyo", "x0213", "juki", "koseki", "mj"]
        .into_iter()
        .find(|&level| has_code(admin_codes, level))
}

fn parse_single_u_plus(val: &str) -> Option<char> {
    if val.contains(' ') {
        return None;
    }
    let hex = val.strip_prefix("U+")?;
    char::from_u32(u32::from_str_radix(hex, 16).ok()?)
}

fn member_glyph_text(m: &MemberInput) -> String {
    if let Some(cp) = m.codepoint
        && let Some(c) = char::from_u32(cp)
    {
        return c.to_string();
    }
    if m.namespace == "unicode"
        && let Some(hex) = m.value.strip_prefix("U+")
        && let Ok(cp) = u32::from_str_radix(hex, 16)
        && let Some(c) = char::from_u32(cp)
    {
        return c.to_string();
    }
    m.value.clone()
}

fn ivs_glyph_text(base_cp: u32, vs_cp: u32) -> String {
    let mut s = String::new();
    if let Some(b) = char::from_u32(base_cp) {
        s.push(b);
    }
    if let Some(v) = char::from_u32(vs_cp) {
        s.push(v);
    }
    s
}

/// Promotes duplicate-code entries outward so each inner level keeps one primary tile per code.
fn redistribute_for_unique_codes(
    buckets: &mut BTreeMap<&'static str, Vec<CharsetTile>>,
    membership: &BTreeMap<&'static str, bool>,
) {
    let inner_to_outer: [&str; 6] = ["joyo", "x0213", "juki", "koseki", "mj", "gyosei"];
    for (li, &level_id) in inner_to_outer.iter().enumerate() {
        if !membership.get(level_id).copied().unwrap_or(false) {
            continue;
        }
        let Some(entries) = buckets.remove(level_id) else {
            continue;
        };
        let mut by_code: BTreeMap<String, Vec<CharsetTile>> = BTreeMap::new();
        let mut no_code: Vec<CharsetTile> = Vec::new();
        for tile in entries {
            if let Some(code) = code_for_level(&tile, level_id) {
                by_code.entry(code).or_default().push(tile);
            } else {
                no_code.push(tile);
            }
        }
        let mut kept = no_code;
        for (_, mut group) in by_code {
            if group.len() <= 1 {
                kept.extend(group);
                continue;
            }
            group.sort_by_key(|t| {
                let is_curr = usize::from(!t.is_current);
                let is_joyo = usize::from(!has_code(&t.admin_codes, "joyo"));
                (is_curr, is_joyo, t.label.clone())
            });
            let primary = group.remove(0);
            for tile in group {
                let mut promoted: Option<&'static str> = None;
                for &outer in &inner_to_outer[li + 1..] {
                    if !membership.get(outer).copied().unwrap_or(false) {
                        continue;
                    }
                    let c_tile = code_for_level(&tile, outer);
                    let c_prim = code_for_level(&primary, outer);
                    if c_tile.is_some() && c_tile != c_prim {
                        promoted = Some(outer);
                        break;
                    }
                }
                if let Some(outer) = promoted {
                    buckets.entry(outer).or_default().push(tile);
                } else {
                    kept.push(tile);
                }
            }
            kept.push(primary);
        }
        buckets.insert(level_id, kept);
    }
}

fn mark_secondary_entries(entries: &mut [CharsetTile], level_id: &str) {
    if entries.len() <= 1 || admin_keys_for_level(level_id).is_empty() {
        return;
    }
    entries.sort_by_key(|t| (usize::from(!t.is_current), t.label.clone()));
    let mut seen = BTreeSet::new();
    for tile in entries.iter_mut() {
        if let Some(code) = code_for_level(tile, level_id)
            && !seen.insert(code)
        {
            tile.is_secondary = true;
        }
    }
}

/// Builds a concentric nested charset inclusion diagram for a character and its variant cluster.
pub fn build_diagram(input: &DiagramInput) -> CharsetDiagram {
    let union = union_admin_codes(&input.members);
    let has_mj = has_code(&union, "mj");
    let has_gj = has_code(&union, "gj") || input.members.iter().any(|m| m.namespace == "gj");
    let has_koseki = has_code(&union, "koseki");
    let has_juki = has_code(&union, "juki");
    let has_x0213 = has_code(&union, "x0213");
    let has_joyo = has_code(&union, "joyo");
    let has_jinmei = has_code(&union, "jinmei");

    let mut membership: BTreeMap<&'static str, bool> = BTreeMap::new();
    membership.insert("gyosei", has_mj || has_gj);
    membership.insert("mj", has_mj);
    membership.insert("koseki", has_koseki);
    membership.insert("juki", has_juki);
    membership.insert("x0213", has_x0213);
    membership.insert("joyo", has_joyo);

    let mut code_values: BTreeMap<&'static str, String> = BTreeMap::new();
    for (key, sys) in [
        ("joyo", "joyo"),
        ("x0213", "x0213"),
        ("juki", "juki"),
        ("koseki", "koseki"),
        ("mj", "mj"),
    ] {
        if let Some(c) = first_code(&union, sys) {
            code_values.insert(key, c);
        }
    }
    if let Some(c) = first_code(&union, "mj").or_else(|| first_code(&union, "gj")) {
        code_values.insert("gyosei", c);
    }

    // Membership summary badges
    let mut badges = Vec::new();
    for (id, label, code_key) in [
        ("joyo", "常用", Some("joyo")),
        ("jinmei", "人名用", Some("jinmei")),
        ("x0213", "X0213", Some("x0213")),
        ("juki", "住基", Some("juki")),
        ("koseki", "戸籍", Some("koseki")),
        ("mj", "MJ", Some("mj")),
        ("gyosei", "行政", Some("gyosei")),
    ] {
        let is_mem = if id == "jinmei" {
            has_jinmei
        } else {
            membership.get(id).copied().unwrap_or(false)
        };
        if is_mem {
            let code = code_key.and_then(|k| code_values.get(k).cloned());
            badges.push(MembershipBadge {
                id: id.to_owned(),
                label: label.to_owned(),
                code,
            });
        }
    }
    if badges.is_empty() {
        badges.push(MembershipBadge {
            id: "none".to_owned(),
            label: "収録なし".to_owned(),
            code: None,
        });
    }

    let mut buckets: BTreeMap<&'static str, Vec<CharsetTile>> = BTreeMap::new();
    let mut placed_keys: BTreeSet<String> = BTreeSet::new();

    // Place cluster members
    for m in &input.members {
        let is_current = m.namespace == input.current_namespace && m.value == input.current_value;
        if m.namespace == "gj" {
            let key = format!("gj:{}", m.value);
            if placed_keys.insert(key) {
                let gj_pua = first_code(&m.admin_codes, "gj_pua");
                let glyph = gj_pua
                    .as_deref()
                    .and_then(parse_single_u_plus)
                    .map_or_else(|| m.value.clone(), |ch| ch.to_string());
                buckets.entry("gyosei").or_default().push(CharsetTile {
                    glyph,
                    namespace: "gj".to_owned(),
                    link_value: m.value.clone(),
                    label: m.value.clone(),
                    sub_label: gj_pua,
                    collection: Some("GJ".to_owned()),
                    is_current,
                    is_secondary: false,
                    is_koseki_overlay: has_code(&m.admin_codes, "koseki"),
                    admin_codes: m.admin_codes.clone(),
                });
            }
            continue;
        }
        if m.namespace == "mj" {
            let key = format!("mj:{}", m.value);
            if placed_keys.insert(key) {
                buckets.entry("mj").or_default().push(CharsetTile {
                    glyph: m.value.clone(),
                    namespace: "mj".to_owned(),
                    link_value: m.value.clone(),
                    label: m.value.clone(),
                    sub_label: None,
                    collection: Some("MJ".to_owned()),
                    is_current,
                    is_secondary: false,
                    is_koseki_overlay: false,
                    admin_codes: m.admin_codes.clone(),
                });
            }
            continue;
        }

        let target = innermost_level_for_codes(&m.admin_codes).unwrap_or("other_unicode");
        let key = format!("u:{}", m.value);
        if placed_keys.insert(key) {
            buckets.entry(target).or_default().push(CharsetTile {
                glyph: member_glyph_text(m),
                namespace: "unicode".to_owned(),
                link_value: m.value.clone(),
                label: m.value.clone(),
                sub_label: first_code(&m.admin_codes, target),
                collection: None,
                is_current,
                is_secondary: false,
                is_koseki_overlay: false,
                admin_codes: m.admin_codes.clone(),
            });
        }
    }

    // Place IVD sequences (Moji_Joho / Adobe-Japan1 / Other IVS)
    for ivd in &input.ivd_sequences {
        let ivs_val = format!("U+{:04X} U+{:04X}", ivd.base_cp, ivd.vs_cp);
        let is_current = input.current_namespace == "unicode" && input.current_value == ivs_val;
        let glyph = ivs_glyph_text(ivd.base_cp, ivd.vs_cp);
        let vs_label = format!("VS{:X}", ivd.vs_cp);
        let key = format!("ivd:{}:{}:{}", ivd.collection, ivs_val, ivd.figure_code);
        if !placed_keys.insert(key) {
            continue;
        }
        let target = if ivd.collection == "Moji_Joho" {
            innermost_level_for_codes(&ivd.ivs_admin_codes).unwrap_or("mj")
        } else if ivd.collection == "Adobe-Japan1" {
            "aj1"
        } else {
            "other_ivs"
        };
        let sub_label = if !ivd.figure_code.is_empty() {
            Some(ivd.figure_code.clone())
        } else {
            None
        };
        buckets.entry(target).or_default().push(CharsetTile {
            glyph,
            namespace: "unicode".to_owned(),
            link_value: ivs_val,
            label: vs_label,
            sub_label,
            collection: Some(ivd.collection.clone()),
            is_current,
            is_secondary: false,
            is_koseki_overlay: false,
            admin_codes: ivd.ivs_admin_codes.clone(),
        });
    }

    // Promote entries out of non-member levels (innermost -> outermost)
    let inner_to_outer: [&str; 6] = ["joyo", "x0213", "juki", "koseki", "mj", "gyosei"];
    for (i, &id) in inner_to_outer.iter().enumerate() {
        if membership.get(id).copied().unwrap_or(false) {
            continue;
        }
        if let Some(entries) = buckets.remove(id)
            && !entries.is_empty()
        {
            let mut promoted = false;
            for &outer in &inner_to_outer[i + 1..] {
                if membership.get(outer).copied().unwrap_or(false) {
                    buckets.entry(outer).or_default().extend(entries.clone());
                    promoted = true;
                    break;
                }
            }
            if !promoted {
                buckets.entry("other_unicode").or_default().extend(entries);
            }
        }
    }

    redistribute_for_unique_codes(&mut buckets, &membership);
    for &id in &inner_to_outer {
        if let Some(entries) = buckets.get_mut(id) {
            mark_secondary_entries(entries, id);
        }
    }
    for &id in ["aj1", "other_ivs", "other_unicode"].iter() {
        if let Some(entries) = buckets.get_mut(id) {
            entries.sort_by_key(|t| (usize::from(!t.is_current), t.label.clone()));
        }
    }

    // Build nested concentric hierarchy from active levels
    let mut hierarchy: Vec<CharsetLevel> = Vec::new();
    let active_levels: Vec<(&'static str, &'static str, &'static str)> = CHARSET_LEVEL_ORDER
        .iter()
        .copied()
        .filter(|(id, _, _)| membership.get(id).copied().unwrap_or(false))
        .collect();

    if !active_levels.is_empty() {
        let mut inner_opt: Option<CharsetLevel> = None;
        for &(id, label, label_en) in active_levels.iter().rev() {
            let entries = buckets.get(id).cloned().unwrap_or_default();
            let children = inner_opt.into_iter().collect();
            inner_opt = Some(CharsetLevel {
                id: id.to_owned(),
                label: label.to_owned(),
                label_en: label_en.to_owned(),
                code: code_values.get(id).cloned(),
                is_member: true,
                entries,
                children,
            });
        }
        if let Some(root) = inner_opt {
            hierarchy.push(root);
        }
    }

    // Side/outer collections (Adobe-Japan1, other IVS, other Unicode variants)
    for (id, label, label_en) in [
        ("aj1", "Adobe-Japan1", "AJ1"),
        ("other_ivs", "その他 IVS", "Other IVS"),
        ("other_unicode", "その他 Unicode 異体字", "Other Unicode"),
    ] {
        if let Some(entries) = buckets.get(id)
            && !entries.is_empty()
        {
            hierarchy.push(CharsetLevel {
                id: id.to_owned(),
                label: label.to_owned(),
                label_en: label_en.to_owned(),
                code: None,
                is_member: true,
                entries: entries.clone(),
                children: Vec::new(),
            });
        }
    }

    // Summary table rows
    let current_member_codes = input
        .members
        .iter()
        .find(|m| m.namespace == input.current_namespace && m.value == input.current_value)
        .map(|m| &m.admin_codes);
    let mut summary_rows = Vec::new();
    for &(id, label, _) in CHARSET_LEVEL_ORDER {
        let is_mem = membership.get(id).copied().unwrap_or(false);
        let entries = buckets.get(id).cloned().unwrap_or_default();
        let own = if let Some(own_map) = current_member_codes {
            own_code_keys(id).iter().any(|k| has_code(own_map, k))
                || (id == "gyosei" && input.current_namespace == "gj")
                || (id == "mj" && input.current_namespace == "mj")
        } else {
            false
        };
        let status = if is_mem && own {
            "included"
        } else if is_mem {
            "via_variant"
        } else {
            "not_included"
        };
        summary_rows.push(SummaryRow {
            id: id.to_owned(),
            label: label.to_owned(),
            code: code_values.get(id).cloned(),
            glyph_count: entries.len(),
            status: status.to_owned(),
            sample_glyphs: entries.iter().take(8).map(|t| t.glyph.clone()).collect(),
        });
    }
    for (id, label) in [
        ("aj1", "Adobe-Japan1"),
        ("other_ivs", "その他 IVS"),
        ("other_unicode", "その他 Unicode 異体字"),
    ] {
        if let Some(entries) = buckets.get(id)
            && !entries.is_empty()
        {
            summary_rows.push(SummaryRow {
                id: id.to_owned(),
                label: label.to_owned(),
                code: None,
                glyph_count: entries.len(),
                status: "included".to_owned(),
                sample_glyphs: entries.iter().take(8).map(|t| t.glyph.clone()).collect(),
            });
        }
    }

    CharsetDiagram {
        badges,
        hierarchy,
        summary_rows,
    }
}

fn escape_html(value: &str) -> String {
    value
        .replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('"', "&quot;")
        .replace('\'', "&#39;")
}

fn encode_char_href(value: &str, version: Option<&str>) -> String {
    let mut href = format!("/char/{}", value.replace('+', "%2B").replace(' ', "%20"));
    if let Some(ver) = version {
        href.push_str("?version=");
        for b in ver.bytes() {
            if b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'.') {
                href.push(b as char);
            } else {
                let _ = write!(href, "%{b:02X}");
            }
        }
    }
    escape_html(&href)
}

fn render_level(out: &mut String, level: &CharsetLevel, depth: usize, version: Option<&str>) {
    let _ = write!(
        out,
        "<div class=\"charset-level {}\" data-depth=\"{depth}\" data-set=\"{}\">",
        if level.is_member {
            "is-member"
        } else {
            "not-member"
        },
        escape_html(&level.id),
    );
    for child in &level.children {
        render_level(out, child, depth.saturating_add(1), version);
    }
    if !level.entries.is_empty() {
        out.push_str("<div class=\"charset-entries\">");
        for tile in &level.entries {
            let mut classes = String::from("glyph-tile charset-entry");
            if tile.is_secondary {
                classes.push_str(" charset-entry-secondary");
            }
            if tile.is_current {
                classes.push_str(" charset-entry-matched");
            }
            if tile.is_koseki_overlay {
                classes.push_str(" charset-entry-koseki-overlay");
            }
            let title = match &tile.collection {
                Some(col) => format!("{col} {}", tile.label),
                None => tile.label.clone(),
            };
            let _ = write!(
                out,
                "<a class=\"{classes}\" href=\"{}\" title=\"{}\">",
                encode_char_href(&tile.link_value, version),
                escape_html(&title),
            );
            let escaped_glyph = escape_html(&tile.glyph);
            let _ = write!(
                out,
                "<span class=\"tile-glyph bunsen-glyph\" data-bunsen-glyph=\"{escaped_glyph}\" lang=\"ja\">{escaped_glyph}</span><span class=\"tile-label\">{}</span>",
                escape_html(&tile.label),
            );
            if let Some(sub) = &tile.sub_label {
                let _ = write!(out, "<span class=\"entry-id\">{}</span>", escape_html(sub));
            }
            out.push_str("</a>");
        }
        out.push_str("</div>");
    }
    out.push_str("<div class=\"charset-level-header\">");
    let _ = write!(
        out,
        "<span class=\"level-label\">{}</span> <span class=\"level-label-en\">{}</span>",
        escape_html(&level.label),
        escape_html(&level.label_en),
    );
    if let Some(code) = &level.code {
        let _ = write!(out, " <span class=\"code-value\">{}</span>", escape_html(code));
    }
    out.push_str("</div></div>");
}

/// Renders the diagram as semantic HTML with zero inline styles or scripts.
pub fn render_diagram_html(diagram: &CharsetDiagram, version: Option<&str>) -> String {
    let mut out = String::from("<div class=\"charset-diagram\">");
    out.push_str("<div class=\"charset-membership-summary\">");
    for badge in &diagram.badges {
        let _ = write!(
            out,
            "<span class=\"membership-badge\" data-charset=\"{}\">{}",
            escape_html(&badge.id),
            escape_html(&badge.label),
        );
        if let Some(code) = &badge.code {
            let _ = write!(out, " ({})", escape_html(code));
        }
        out.push_str("</span>");
    }
    out.push_str("</div>");

    if !diagram.hierarchy.is_empty() {
        out.push_str("<div class=\"charset-hierarchy\">");
        for root in &diagram.hierarchy {
            render_level(&mut out, root, 0, version);
        }
        out.push_str("</div>");
    }

    if !diagram.summary_rows.is_empty() {
        out.push_str(
            "<details class=\"charset-summary-details\"><summary>規格別収録一覧</summary>\
             <div class=\"table-scroll\"><table class=\"cs-sum\"><thead><tr>\
             <th scope=\"col\">規格</th><th scope=\"col\">コード</th>\
             <th scope=\"col\">字形数</th><th scope=\"col\">収録</th>\
             </tr></thead><tbody>",
        );
        for row in &diagram.summary_rows {
            let (status_cls, status_label) = match row.status.as_str() {
                "included" => ("cs-sum__yes", "収録"),
                "via_variant" => ("cs-sum__via", "異体字で収録"),
                _ => ("cs-sum__no", "未収録"),
            };
            let _ = write!(
                out,
                "<tr class=\"cs-sum__row {}\" data-set=\"{}\"><th scope=\"row\">{}</th><td>{}</td><td>{}</td><td><span class=\"{status_cls}\">{status_label}</span></td></tr>",
                if row.status == "not_included" {
                    "not-member"
                } else {
                    "is-member"
                },
                escape_html(&row.id),
                escape_html(&row.label),
                row.code.as_deref().map_or_else(|| "—".to_owned(), escape_html),
                row.glyph_count,
            );
        }
        out.push_str("</tbody></table></div></details>");
    }

    out.push_str("</div>");
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn mk_codes(pairs: &[(&str, &str)]) -> BTreeMap<String, Vec<String>> {
        let mut map: BTreeMap<String, Vec<String>> = BTreeMap::new();
        for &(k, v) in pairs {
            map.entry(k.to_owned()).or_default().push(v.to_owned());
        }
        map
    }

    #[test]
    fn nests_concentric_levels_and_side_boxes_correctly() {
        let input = DiagramInput {
            current_namespace: "unicode".to_owned(),
            current_value: "U+658E".to_owned(),
            members: vec![
                MemberInput {
                    namespace: "unicode".to_owned(),
                    value: "U+658E".to_owned(),
                    codepoint: Some(0x658E),
                    admin_codes: mk_codes(&[
                        ("joyo", "1"),
                        ("x0213", "1-84-51"),
                        ("juki", "J+658E"),
                        ("koseki", "001122"),
                        ("mj", "MJ017300"),
                    ]),
                },
                MemberInput {
                    namespace: "unicode".to_owned(),
                    value: "U+9F4B".to_owned(),
                    codepoint: Some(0x9F4B),
                    admin_codes: mk_codes(&[("x0213", "1-94-40"), ("koseki", "001123")]),
                },
                MemberInput {
                    namespace: "unicode".to_owned(),
                    value: "U+2E076".to_owned(),
                    codepoint: Some(0x2E076),
                    admin_codes: mk_codes(&[("mj", "MJ050000")]),
                },
                MemberInput {
                    namespace: "gj".to_owned(),
                    value: "GJ009142".to_owned(),
                    codepoint: None,
                    admin_codes: mk_codes(&[("gj", "GJ009142"), ("gj_pua", "U+10F001")]),
                },
                MemberInput {
                    namespace: "unicode".to_owned(),
                    value: "U+4E9D".to_owned(),
                    codepoint: Some(0x4E9D),
                    admin_codes: BTreeMap::new(),
                },
            ],
            ivd_sequences: vec![IvdInput {
                base_cp: 0x658E,
                vs_cp: 0xE0100,
                collection: "Adobe-Japan1".to_owned(),
                figure_code: "CID+1234".to_owned(),
                ivs_admin_codes: BTreeMap::new(),
            }],
        };

        let d = build_diagram(&input);
        assert_eq!(d.hierarchy.len(), 3); // gyosei root + aj1 + other_unicode
        assert_eq!(d.hierarchy[0].id, "gyosei");
        assert_eq!(d.hierarchy[0].entries[0].label, "GJ009142");
        assert_eq!(d.hierarchy[0].entries[0].glyph, "\u{10F001}");
        assert_eq!(d.hierarchy[0].children[0].id, "mj");
        assert_eq!(d.hierarchy[0].children[0].children[0].id, "koseki");
        assert_eq!(d.hierarchy[0].children[0].children[0].children[0].id, "juki");
        let x0213 = &d.hierarchy[0].children[0].children[0].children[0].children[0];
        assert_eq!(x0213.id, "x0213");
        assert_eq!(x0213.entries[0].label, "U+9F4B");
        let joyo = &x0213.children[0];
        assert_eq!(joyo.id, "joyo");
        assert_eq!(joyo.entries[0].label, "U+658E");
        assert!(joyo.entries[0].is_current);

        let html = render_diagram_html(&d, Some("v1"));
        assert!(html.contains("data-set=\"gyosei\""));
        assert!(html.contains("data-set=\"joyo\""));
        assert!(html.contains("data-set=\"aj1\""));
        assert!(html.contains("data-set=\"other_unicode\""));
        assert!(html.contains("charset-entry-matched"));
        assert!(html.contains("data-bunsen-glyph=\"\u{10F001}\""));
        assert!(!html.contains("style="));
    }

    #[test]
    fn falls_back_cleanly_without_admin_codes() {
        let input = DiagramInput {
            current_namespace: "unicode".to_owned(),
            current_value: "U+658E".to_owned(),
            members: vec![
                MemberInput {
                    namespace: "unicode".to_owned(),
                    value: "U+658E".to_owned(),
                    codepoint: Some(0x658E),
                    admin_codes: BTreeMap::new(),
                },
                MemberInput {
                    namespace: "unicode".to_owned(),
                    value: "U+9F4B".to_owned(),
                    codepoint: Some(0x9F4B),
                    admin_codes: BTreeMap::new(),
                },
            ],
            ivd_sequences: Vec::new(),
        };
        let d = build_diagram(&input);
        assert_eq!(d.badges[0].id, "none");
        assert_eq!(d.hierarchy.len(), 1);
        assert_eq!(d.hierarchy[0].id, "other_unicode");
        assert_eq!(d.hierarchy[0].entries.len(), 2);
    }
}
