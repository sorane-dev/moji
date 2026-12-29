use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum FigureScheme {
    Mj,
    Gj,
}

impl FigureScheme {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Mj => "mj",
            Self::Gj => "gj",
        }
    }
}

/// Result of smart query classification (ported and extended from `gjs/src/app/search/detect.ts`).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", content = "value", rename_all = "snake_case")]
pub enum DetectedQuery {
    IvsCodepoint { base: u32, vs: u32 },
    CodepointRange { start: u32, end: u32 },
    Codepoint { cp: u32, is_pua: bool },
    Figure { scheme: FigureScheme, code: String },
    Koseki(String),
    Toki(String),
    DictRef { dict: String, reference: String },
    AdminCode { system: String, value: String },
    Bopomofo(String),
    ReadingStroke { reading: String, stroke: u8 },
    RadicalStroke { radical: u8, stroke: u8, is_residual: bool },
    StrokeRange { min: u8, max: u8 },
    Stroke(u8),
    ReadingOrRadical(String),
    IvsChar { base: u32, vs: u32 },
    MultiKanji(Vec<(u32, Option<u32>)>),
    SingleChar(u32),
    Ids(String),
    Meaning(String),
    Auto(String),
}

pub const fn is_variation_selector(cp: u32) -> bool {
    matches!(cp, 0xFE00..=0xFE0F | 0xE0100..=0xE01EF)
}

pub const fn is_combining_kana_mark(cp: u32) -> bool {
    matches!(cp, 0x3099 | 0x309A)
}

pub const fn is_unicode_sequence_modifier(cp: u32) -> bool {
    is_variation_selector(cp) || is_combining_kana_mark(cp)
}

pub const fn is_pua_codepoint(cp: u32) -> bool {
    matches!(cp, 0xE000..=0xF8FF | 0xF0000..=0xFFFFD | 0x100000..=0x10FFFD)
}

pub const fn is_ids_operator(ch: char) -> bool {
    matches!(ch as u32, 0x2FF0..=0x2FFF)
}

pub fn format_codepoint(cp: u32) -> String {
    format!("U+{cp:04X}")
}

pub fn format_hex(cp: u32) -> String {
    format!("{cp:04X}")
}

pub fn format_ivs(base: u32, vs: u32) -> String {
    format!("U+{base:04X} U+{vs:04X}")
}

const fn is_kana_char(ch: char) -> bool {
    matches!(ch as u32, 0x3040..=0x30FF)
}

/// Converts Katakana to Hiragana and removes whitespace / okurigana separators.
pub fn normalize_kana(input: &str) -> String {
    let mut out = String::with_capacity(input.len());
    for ch in input.chars() {
        let code = ch as u32;
        if ch.is_whitespace() || matches!(ch, '.' | '-' | '・' | '‐' | '‑') {
            continue;
        }
        if (0x30A1..=0x30F6).contains(&code)
            && let Some(hira) = char::from_u32(code - 0x60)
        {
            out.push(hira);
        } else {
            out.push(ch);
        }
    }
    out
}

/// Decodes a UTF-8 byte sequence (1..=4 bytes) into a single Unicode scalar value.
pub fn decode_utf8_bytes(bytes: &[u8]) -> Option<u32> {
    if bytes.is_empty() || bytes.len() > 4 {
        return None;
    }
    let text = std::str::from_utf8(bytes).ok()?;
    let mut chars = text.chars();
    let first = chars.next()?;
    if chars.next().is_some() {
        return None;
    }
    Some(first as u32)
}

fn parse_u_hex(token: &str) -> Option<u32> {
    let hex = token
        .strip_prefix("U+")
        .or_else(|| token.strip_prefix("u+"))
        .or_else(|| token.strip_prefix('U'))
        .or_else(|| token.strip_prefix('u'))?;
    if !(4..=6).contains(&hex.len()) || !hex.bytes().all(|b| b.is_ascii_hexdigit()) {
        return None;
    }
    let cp = u32::from_str_radix(hex, 16).ok()?;
    char::from_u32(cp)?;
    Some(cp)
}

fn parse_figure(token: &str) -> Option<(FigureScheme, String)> {
    if token.len() != 8 {
        return None;
    }
    let bytes = token.as_bytes();
    if !bytes[2..].iter().all(u8::is_ascii_digit) {
        return None;
    }
    let prefix = token.get(..2)?.to_ascii_uppercase();
    let scheme = match prefix.as_str() {
        "MJ" => FigureScheme::Mj,
        "GJ" => FigureScheme::Gj,
        _ => return None,
    };
    Some((scheme, token.to_ascii_uppercase()))
}

fn parse_prefixed<'a>(query: &'a str, prefixes: &[(&str, &'static str)]) -> Option<(&'static str, &'a str)> {
    let lower = query.to_ascii_lowercase();
    for &(prefix, canonical) in prefixes {
        let matched_len = if prefix.is_ascii() {
            if lower.starts_with(prefix) {
                Some(prefix.len())
            } else {
                None
            }
        } else {
            query.starts_with(prefix).then_some(prefix.len())
        };
        if let Some(len) = matched_len {
            let rest = &query[len..];
            let trimmed = rest.strip_prefix(':').or_else(|| rest.strip_prefix(' ')).unwrap_or(rest).trim();
            if !trimmed.is_empty() && (rest.starts_with(':') || rest.starts_with(' ') || matches!(canonical, "morohashi" | "kangxi" | "nelson" | "hanyu" | "matthews" | "karlgren" | "sbgy")) {
                return Some((canonical, trimmed));
            }
        }
    }
    None
}

fn parse_utf8_byte_query(query: &str) -> Option<u32> {
    let tokens: Vec<&str> = query
        .split(|c: char| c.is_ascii_whitespace() || c == '-')
        .filter(|t| !t.is_empty())
        .collect();
    if tokens.len() < 2 || tokens.len() > 4 {
        return None;
    }
    let mut bytes = Vec::with_capacity(tokens.len());
    for token in tokens {
        let hex = token
            .strip_prefix("0x")
            .or_else(|| token.strip_prefix("0X"))
            .unwrap_or(token);
        if hex.len() != 2 || !hex.bytes().all(|b| b.is_ascii_hexdigit()) {
            return None;
        }
        bytes.push(u8::from_str_radix(hex, 16).ok()?);
    }
    decode_utf8_bytes(&bytes)
}

/// Splits arbitrary text into base scalar + optional variation selector / combining kana mark pairs.
pub fn split_text_tokens(input: &str) -> Vec<(u32, Option<u32>)> {
    let chars: Vec<char> = input.chars().collect();
    let mut out = Vec::new();
    let mut i = 0;
    while i < chars.len() {
        let base = chars[i] as u32;
        if let Some(&next) = chars.get(i + 1)
            && is_unicode_sequence_modifier(next as u32)
        {
            out.push((base, Some(next as u32)));
            i += 2;
        } else {
            out.push((base, None));
            i += 1;
        }
    }
    out
}

fn parse_radical_dot_stroke(query: &str) -> Option<(u8, u8)> {
    let (left, right) = query.split_once('.')?;
    if left.is_empty() || right.is_empty() {
        return None;
    }
    let rad_str = left.trim_end_matches('\'');
    if !rad_str.bytes().all(|b| b.is_ascii_digit()) || !right.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    let rad = rad_str.parse::<u8>().ok()?;
    let residual = right.parse::<u8>().ok()?;
    if (1..=214).contains(&rad) && residual <= 64 {
        Some((rad, residual))
    } else {
        None
    }
}

fn parse_stroke_range(query: &str) -> Option<(u8, u8)> {
    let (left, right) = query
        .split_once("..")
        .or_else(|| query.split_once('-'))
        .or_else(|| query.split_once('~'))
        .or_else(|| query.split_once('〜'))?;
    let left = left.trim();
    let right = right.trim();
    if left.is_empty()
        || right.is_empty()
        || !left.bytes().all(|b| b.is_ascii_digit())
        || !right.bytes().all(|b| b.is_ascii_digit())
    {
        return None;
    }
    let a = left.parse::<u8>().ok()?;
    let b = right.parse::<u8>().ok()?;
    if (1..=64).contains(&a) && (1..=64).contains(&b) && a <= b {
        Some((a, b))
    } else {
        None
    }
}

fn exact_long_radical_name(raw: &str) -> Option<u8> {
    let norm = normalize_kana(raw);
    if norm.chars().count() < 3 {
        return None;
    }
    let mut matched: Option<u8> = None;
    for r in &crate::radicals::KANGXI_RADICALS {
        if r.name_ja.split('・').any(|part| part == norm) {
            if matched.is_some() {
                return None;
            }
            matched = Some(r.number);
        }
    }
    matched
}

fn parse_codepoint_range(query: &str) -> Option<(u32, u32)> {
    const SEPS: &[&str] = &["..", "-", "–", "—", "~", "〜", "～"];
    let (left, right) = SEPS.iter().find_map(|sep| query.split_once(sep))?;
    let start = parse_u_hex(left.trim())?;
    let end = parse_u_hex(right.trim())?;
    if start <= end && end - start <= 4096 {
        Some((start, end))
    } else {
        None
    }
}

fn scalars_to_query(scalars: &[u32]) -> Option<DetectedQuery> {
    match scalars {
        [cp] => char::from_u32(*cp).map(|_| DetectedQuery::Codepoint {
            cp: *cp,
            is_pua: is_pua_codepoint(*cp),
        }),
        [base, vs] if is_unicode_sequence_modifier(*vs) && char::from_u32(*base).is_some() => {
            Some(DetectedQuery::IvsCodepoint {
                base: *base,
                vs: *vs,
            })
        }
        _ => None,
    }
}

fn combine_utf16_surrogates(units: &[u16]) -> Option<Vec<u32>> {
    let mut out = Vec::with_capacity(units.len());
    let mut i = 0;
    while i < units.len() {
        let u = units[i];
        if (0xD800..=0xDBFF).contains(&u) {
            let low = *units.get(i + 1)?;
            if !(0xDC00..=0xDFFF).contains(&low) {
                return None;
            }
            let cp = 0x10000 + (((u32::from(u - 0xD800)) << 10) | u32::from(low - 0xDC00));
            out.push(cp);
            i += 2;
        } else if (0xDC00..=0xDFFF).contains(&u) {
            return None;
        } else {
            out.push(u32::from(u));
            i += 1;
        }
    }
    Some(out)
}

fn parse_backslash_escape_query(query: &str) -> Option<DetectedQuery> {
    if !query.starts_with('\\') {
        return None;
    }
    // 1) \u{...} (1 or 2)
    if query.starts_with("\\u{") {
        let mut rest = query;
        let mut scalars = Vec::new();
        while !rest.is_empty() {
            let after = rest.strip_prefix("\\u{")?;
            let (hex, tail) = after.split_once('}')?;
            if !(1..=6).contains(&hex.len()) || !hex.bytes().all(|b| b.is_ascii_hexdigit()) {
                return None;
            }
            scalars.push(u32::from_str_radix(hex, 16).ok()?);
            rest = tail.trim_start();
            if scalars.len() > 2 {
                return None;
            }
        }
        return scalars_to_query(&scalars);
    }
    // 2) \uXXXX (supports UTF-16 surrogate pairs, e.g. \uD842\uDFB7 or \u845B\uDB40\uDD00)
    if query.starts_with("\\u") {
        let mut rest = query;
        let mut units = Vec::new();
        while !rest.is_empty() {
            let after = rest.strip_prefix("\\u")?;
            let hex = after.get(..4)?;
            if !hex.bytes().all(|b| b.is_ascii_hexdigit()) {
                return None;
            }
            units.push(u16::from_str_radix(hex, 16).ok()?);
            rest = after[4..].trim_start();
            if units.len() > 4 {
                return None;
            }
        }
        let scalars = combine_utf16_surrogates(&units)?;
        return scalars_to_query(&scalars);
    }
    // 3) \UXXXXXXXX (Python/C 8-digit Unicode escape)
    if query.starts_with("\\U") {
        let mut rest = query;
        let mut scalars = Vec::new();
        while !rest.is_empty() {
            let after = rest.strip_prefix("\\U")?;
            let hex = after.get(..8)?;
            if !hex.bytes().all(|b| b.is_ascii_hexdigit()) {
                return None;
            }
            scalars.push(u32::from_str_radix(hex, 16).ok()?);
            rest = after[8..].trim_start();
            if scalars.len() > 2 {
                return None;
            }
        }
        return scalars_to_query(&scalars);
    }
    // 4) CSS escape: \58F9 or \20BB7 (4..=6 hex digits, optional trailing space)
    let hex = query.strip_prefix('\\')?.trim_end();
    if (4..=6).contains(&hex.len()) && hex.bytes().all(|b| b.is_ascii_hexdigit()) {
        let cp = u32::from_str_radix(hex, 16).ok()?;
        return scalars_to_query(&[cp]);
    }
    None
}

fn parse_html_entity_query(query: &str) -> Option<DetectedQuery> {
    if !query.starts_with("&#") {
        return None;
    }
    let mut rest = query;
    let mut scalars = Vec::new();
    while !rest.is_empty() {
        let after = rest.strip_prefix("&#")?;
        let (body, tail) = after.split_once(';')?;
        let cp = if let Some(hex) = body.strip_prefix('x').or_else(|| body.strip_prefix('X')) {
            if !(1..=6).contains(&hex.len()) || !hex.bytes().all(|b| b.is_ascii_hexdigit()) {
                return None;
            }
            u32::from_str_radix(hex, 16).ok()?
        } else {
            if body.is_empty() || body.len() > 7 || !body.bytes().all(|b| b.is_ascii_digit()) {
                return None;
            }
            body.parse::<u32>().ok()?
        };
        scalars.push(cp);
        rest = tail.trim_start();
        if scalars.len() > 2 {
            return None;
        }
    }
    scalars_to_query(&scalars)
}

fn parse_percent_utf8_query(query: &str) -> Option<DetectedQuery> {
    if !query.starts_with('%') || !query.len().is_multiple_of(3) {
        return None;
    }
    let raw = query.as_bytes();
    let byte_len = raw.len() / 3;
    if !(2..=8).contains(&byte_len) {
        return None;
    }
    let mut bytes = Vec::with_capacity(byte_len);
    for chunk in raw.as_chunks::<3>().0 {
        if chunk[0] != b'%' {
            return None;
        }
        let hex = std::str::from_utf8(&chunk[1..3]).ok()?;
        if !hex.bytes().all(|b| b.is_ascii_hexdigit()) {
            return None;
        }
        bytes.push(u8::from_str_radix(hex, 16).ok()?);
    }
    let text = std::str::from_utf8(&bytes).ok()?;
    let scalars: Vec<u32> = text.chars().map(|c| c as u32).collect();
    scalars_to_query(&scalars)
}

fn parse_cp932_query(query: &str) -> Option<DetectedQuery> {
    const PREFIXES: &[&str] = &["shift_jis", "cp932", "sjis"];
    let lower = query.to_ascii_lowercase();
    let rest = PREFIXES.iter().find_map(|p| {
        if let Some(after) = lower.strip_prefix(p)
            && (after.starts_with(':') || after.starts_with(' '))
        {
            Some(query[p.len() + 1..].trim())
        } else {
            None
        }
    })?;
    if rest.is_empty() {
        return None;
    }
    let mut compact = String::new();
    for part in rest.split(|c: char| c.is_ascii_whitespace() || c == '-') {
        if part.is_empty() {
            continue;
        }
        let hex = part
            .strip_prefix("0x")
            .or_else(|| part.strip_prefix("0X"))
            .unwrap_or(part);
        if !hex.bytes().all(|b| b.is_ascii_hexdigit()) {
            return None;
        }
        compact.push_str(hex);
    }
    let word = match compact.len() {
        2 | 4 => u16::from_str_radix(&compact, 16).ok()?,
        _ => return None,
    };
    let cp = crate::diagnostics::cp932_decode_word(word)?;
    scalars_to_query(&[cp])
}

/// Classifies a user search string into a structured query intent.
pub fn detect_query(raw: &str) -> DetectedQuery {
    let query = raw.trim();
    if query.is_empty() {
        return DetectedQuery::Auto(String::new());
    }

    // 1. IVS or combining kana mark codepoint pair: U+XXXX U+EXXXX / U+3099 / U+309A
    let ws_parts: Vec<&str> = query.split_ascii_whitespace().collect();
    if ws_parts.len() == 2
        && let (Some(base), Some(vs)) = (parse_u_hex(ws_parts[0]), parse_u_hex(ws_parts[1]))
        && is_unicode_sequence_modifier(vs)
    {
        return DetectedQuery::IvsCodepoint { base, vs };
    }

    // 1b. Unicode codepoint range: U+4E00..U+4E50 / U+4E00-U+4E50 / U+4E00〜U+4E50
    if let Some((start, end)) = parse_codepoint_range(query) {
        return DetectedQuery::CodepointRange { start, end };
    }

    // 2. Single codepoint: U+XXXX / U+XXXXXX
    if let Some(cp) = parse_u_hex(query) {
        return DetectedQuery::Codepoint {
            cp,
            is_pua: is_pua_codepoint(cp),
        };
    }

    // 2b. Developer escape sequences, HTML entities, UTF-8 percent-encoding, and prefixed CP932/SJIS hex
    if let Some(hit) = parse_backslash_escape_query(query)
        .or_else(|| parse_html_entity_query(query))
        .or_else(|| parse_percent_utf8_query(query))
        .or_else(|| parse_cp932_query(query))
    {
        return hit;
    }

    // 3. MJ / GJ figure code
    if let Some((scheme, code)) = parse_figure(query) {
        return DetectedQuery::Figure { scheme, code };
    }

    // 4. 6-digit koseki / 8-digit toki
    if query.len() == 6 && query.bytes().all(|b| b.is_ascii_digit()) {
        return DetectedQuery::Koseki(query.to_owned());
    }
    if query.len() == 8 && query.bytes().all(|b| b.is_ascii_digit()) {
        return DetectedQuery::Toki(query.to_owned());
    }

    // 5. Dictionary reference prefixes
    const DICT_PREFIXES: &[(&str, &str)] = &[
        ("大漢和", "morohashi"),
        ("morohashi", "morohashi"),
        ("康熙", "kangxi"),
        ("kangxi", "kangxi"),
        ("nelson", "nelson"),
        ("漢語", "hanyu"),
        ("hanyu", "hanyu"),
        ("matthews", "matthews"),
        ("karlgren", "karlgren"),
        ("sbgy", "sbgy"),
    ];
    if let Some((dict, reference)) = parse_prefixed(query, DICT_PREFIXES) {
        return DetectedQuery::DictRef {
            dict: dict.to_owned(),
            reference: reference.to_owned(),
        };
    }

    // 6. Cangjie input code
    const CANGJIE_PREFIXES: &[(&str, &str)] = &[
        ("cangjie", "cangjie"),
        ("倉頡", "cangjie"),
        ("仓颉", "cangjie"),
        ("cj", "cangjie"),
    ];
    if let Some((system, value)) = parse_prefixed(query, CANGJIE_PREFIXES)
        && (query.contains(':') || query.contains(' '))
    {
        return DetectedQuery::AdminCode {
            system: system.to_owned(),
            value: value.to_ascii_uppercase(),
        };
    }

    // 7. Bopomofo reading
    const BPMF_PREFIXES: &[(&str, &str)] = &[
        ("bopomofo", "bopomofo"),
        ("zhuyin", "bopomofo"),
        ("bpmf", "bopomofo"),
        ("注音", "bopomofo"),
    ];
    if let Some((_, value)) = parse_prefixed(query, BPMF_PREFIXES)
        && (query.contains(':') || query.contains(' '))
    {
        return DetectedQuery::Bopomofo(value.to_owned());
    }

    // 8. Admin code prefixes
    const ADMIN_PREFIXES: &[(&str, &str)] = &[
        ("koseki", "koseki"),
        ("戸籍", "koseki"),
        ("juki", "juki"),
        ("住基", "juki"),
        ("x0213", "x0213"),
        ("jis", "x0213"),
        ("gj_name", "gj_name"),
        ("gj", "gj_name"),
    ];
    if let Some((system, value)) = parse_prefixed(query, ADMIN_PREFIXES)
        && (query.contains(':') || query.contains(' '))
    {
        return DetectedQuery::AdminCode {
            system: system.to_owned(),
            value: value.to_owned(),
        };
    }

    // 8b. Unihan radical.residual notation (e.g. "85.11" -> radical 85 + 11 residual strokes)
    if let Some((radical, stroke)) = parse_radical_dot_stroke(query) {
        return DetectedQuery::RadicalStroke {
            radical,
            stroke,
            is_residual: true,
        };
    }

    // 9. Exact 3+ char radical name + total strokes (e.g. "さんずい 13") or Reading + stroke ("かん 12")
    if ws_parts.len() == 2
        && ws_parts[0].chars().all(is_kana_char)
        && let Ok(stroke) = ws_parts[1].parse::<u8>()
        && (1..=64).contains(&stroke)
    {
        if let Some(radical) = exact_long_radical_name(ws_parts[0]) {
            return DetectedQuery::RadicalStroke {
                radical,
                stroke,
                is_residual: false,
            };
        }
        return DetectedQuery::ReadingStroke {
            reading: ws_parts[0].to_owned(),
            stroke,
        };
    }

    // 10. UTF-8 byte sequence: E6 BC A2 / E6-BC-A2 / 0xE6 0xBC 0xA2
    if let Some(cp) = parse_utf8_byte_query(query) {
        return DetectedQuery::Codepoint {
            cp,
            is_pua: is_pua_codepoint(cp),
        };
    }

    // 10b. Stroke range: 10-12 / 10..12 / 10〜12
    if let Some((min, max)) = parse_stroke_range(query) {
        return DetectedQuery::StrokeRange { min, max };
    }

    // 11. 1-2 digit stroke count (1..=64)
    if (1..=2).contains(&query.len())
        && query.bytes().all(|b| b.is_ascii_digit())
        && let Ok(stroke) = query.parse::<u8>()
        && (1..=64).contains(&stroke)
    {
        return DetectedQuery::Stroke(stroke);
    }

    // 11b. Single base + combining kana voiced/semi-voiced mark (e.g. か + U+309A, 𛀗 + U+3099)
    let mut chars = query.chars();
    if let (Some(base), Some(mark), None) = (chars.next(), chars.next(), chars.next())
        && !base.is_control()
        && !is_unicode_sequence_modifier(base as u32)
        && is_combining_kana_mark(mark as u32)
    {
        return DetectedQuery::IvsChar {
            base: base as u32,
            vs: mark as u32,
        };
    }

    // 12. Hiragana / Katakana only -> reading or radical name
    if query.chars().all(is_kana_char) {
        return DetectedQuery::ReadingOrRadical(query.to_owned());
    }

    // 13. IDS operator check (before single/multi CJK)
    if query.chars().any(is_ids_operator) {
        return DetectedQuery::Ids(query.to_owned());
    }

    // 14. Segment base + optional VS
    let segments = split_text_tokens(query);
    if segments.len() == 1
        && let Some((base, Some(vs))) = segments.first().copied()
    {
        return DetectedQuery::IvsChar { base, vs };
    }

    // 15. Multi-kanji (2+ CJK segments)
    if segments.len() >= 2 && segments.iter().all(|(cp, _)| *cp > 0x2E7F) {
        return DetectedQuery::MultiKanji(segments);
    }

    // 16. Single non-ASCII character (or single CJK char)
    if segments.len() == 1 {
        let (cp, None) = segments[0] else {
            unreachable!();
        };
        if cp > 0x7F {
            return DetectedQuery::SingleChar(cp);
        }
    }

    // 17. ASCII letters + spaces -> English meaning search
    if query.chars().all(|c| c.is_ascii_alphabetic() || c == ' ') {
        return DetectedQuery::Meaning(query.to_owned());
    }

    DetectedQuery::Auto(query.to_owned())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn detects_all_primary_patterns() {
        assert_eq!(
            detect_query("U+36A2 U+E0100"),
            DetectedQuery::IvsCodepoint {
                base: 0x36A2,
                vs: 0xE0100
            }
        );
        assert_eq!(
            detect_query("U+1B017 U+3099"),
            DetectedQuery::IvsCodepoint {
                base: 0x1B017,
                vs: 0x3099
            }
        );
        assert_eq!(
            detect_query("U+304B U+309A"),
            DetectedQuery::IvsCodepoint {
                base: 0x304B,
                vs: 0x309A
            }
        );
        assert_eq!(
            detect_query("\u{1B017}\u{3099}"),
            DetectedQuery::IvsChar {
                base: 0x1B017,
                vs: 0x3099
            }
        );
        assert_eq!(
            detect_query("か\u{309A}"),
            DetectedQuery::IvsChar {
                base: 'か' as u32,
                vs: 0x309A
            }
        );
        assert_eq!(
            detect_query("u+6f22"),
            DetectedQuery::Codepoint {
                cp: 0x6F22,
                is_pua: false
            }
        );
        assert_eq!(
            detect_query("U+100000"),
            DetectedQuery::Codepoint {
                cp: 0x100000,
                is_pua: true
            }
        );
        assert_eq!(
            detect_query("mj000583"),
            DetectedQuery::Figure {
                scheme: FigureScheme::Mj,
                code: "MJ000583".to_owned()
            }
        );
        assert_eq!(
            detect_query("GJ000001"),
            DetectedQuery::Figure {
                scheme: FigureScheme::Gj,
                code: "GJ000001".to_owned()
            }
        );
        assert_eq!(detect_query("123456"), DetectedQuery::Koseki("123456".to_owned()));
        assert_eq!(detect_query("12345678"), DetectedQuery::Toki("12345678".to_owned()));
        assert_eq!(
            detect_query("大漢和12345"),
            DetectedQuery::DictRef {
                dict: "morohashi".to_owned(),
                reference: "12345".to_owned()
            }
        );
        assert_eq!(
            detect_query("康熙:214.01"),
            DetectedQuery::DictRef {
                dict: "kangxi".to_owned(),
                reference: "214.01".to_owned()
            }
        );
        assert_eq!(
            detect_query("cangjie:abc"),
            DetectedQuery::AdminCode {
                system: "cangjie".to_owned(),
                value: "ABC".to_owned()
            }
        );
        assert_eq!(
            detect_query("koseki:000123"),
            DetectedQuery::AdminCode {
                system: "koseki".to_owned(),
                value: "000123".to_owned()
            }
        );
        assert_eq!(
            detect_query("注音:ㄧ"),
            DetectedQuery::Bopomofo("ㄧ".to_owned())
        );
        assert_eq!(
            detect_query("かん 13"),
            DetectedQuery::ReadingStroke {
                reading: "かん".to_owned(),
                stroke: 13
            }
        );
        assert_eq!(
            detect_query("E6 BC A2"),
            DetectedQuery::Codepoint {
                cp: 0x6F22,
                is_pua: false
            }
        );
        assert_eq!(
            detect_query("0xE6-0xBC-0xA2"),
            DetectedQuery::Codepoint {
                cp: 0x6F22,
                is_pua: false
            }
        );
        assert_eq!(detect_query("13"), DetectedQuery::Stroke(13));
        assert_eq!(
            detect_query("さんずい"),
            DetectedQuery::ReadingOrRadical("さんずい".to_owned())
        );
        assert_eq!(
            detect_query("葛\u{E0100}"),
            DetectedQuery::IvsChar {
                base: '葛' as u32,
                vs: 0xE0100
            }
        );
        assert_eq!(
            detect_query("壹壱"),
            DetectedQuery::MultiKanji(vec![('壹' as u32, None), ('壱' as u32, None)])
        );
        assert_eq!(detect_query("漢"), DetectedQuery::SingleChar('漢' as u32));
        assert_eq!(detect_query("⿰氵干"), DetectedQuery::Ids("⿰氵干".to_owned()));
        assert_eq!(
            detect_query("water"),
            DetectedQuery::Meaning("water".to_owned())
        );
    }

    #[test]
    fn normalizes_kana_readings() {
        assert_eq!(normalize_kana("カン"), "かん");
        assert_eq!(normalize_kana("あ-お・い"), "あおい");
        assert_eq!(normalize_kana("ショウ "), "しょう");
    }

    #[test]
    fn rejects_invalid_utf8_bytes() {
        assert_eq!(decode_utf8_bytes(&[0xFF, 0xFE]), None);
        assert_eq!(decode_utf8_bytes(&[0xE6, 0xBC, 0xA2]), Some(0x6F22));
    }

    #[test]
    fn detects_radical_stroke_and_stroke_range() {
        assert_eq!(
            detect_query("85.11"),
            DetectedQuery::RadicalStroke {
                radical: 85,
                stroke: 11,
                is_residual: true
            }
        );
        assert_eq!(
            detect_query("さんずい 13"),
            DetectedQuery::RadicalStroke {
                radical: 85,
                stroke: 13,
                is_residual: false
            }
        );
        assert_eq!(
            detect_query("10-12"),
            DetectedQuery::StrokeRange { min: 10, max: 12 }
        );
        assert_eq!(
            detect_query("10〜14"),
            DetectedQuery::StrokeRange { min: 10, max: 14 }
        );
        assert_eq!(
            split_text_tokens("葛\u{E0100}飾か\u{309A}"),
            vec![
                ('葛' as u32, Some(0xE0100)),
                ('飾' as u32, None),
                ('か' as u32, Some(0x309A)),
            ]
        );
    }

    #[test]
    fn detects_codepoint_ranges() {
        assert_eq!(
            detect_query("U+4E00..U+4E50"),
            DetectedQuery::CodepointRange {
                start: 0x4E00,
                end: 0x4E50
            }
        );
        assert_eq!(
            detect_query("u+3400-u+3420"),
            DetectedQuery::CodepointRange {
                start: 0x3400,
                end: 0x3420
            }
        );
        assert_eq!(
            detect_query("U+658E〜U+6590"),
            DetectedQuery::CodepointRange {
                start: 0x658E,
                end: 0x6590
            }
        );
        // Reversed or oversized range is not treated as CodepointRange
        assert!(!matches!(
            detect_query("U+4E50..U+4E00"),
            DetectedQuery::CodepointRange { .. }
        ));
        assert!(!matches!(
            detect_query("U+4E00..U+9FFF"),
            DetectedQuery::CodepointRange { .. }
        ));
    }

    #[test]
    fn detects_developer_escapes_entities_percent_and_cp932() {
        assert_eq!(
            detect_query("\\u58F9"),
            DetectedQuery::Codepoint {
                cp: 0x58F9,
                is_pua: false
            }
        );
        assert_eq!(
            detect_query("\\uD842\\uDFB7"),
            DetectedQuery::Codepoint {
                cp: 0x20BB7,
                is_pua: false
            }
        );
        assert_eq!(
            detect_query("\\u845B\\uDB40\\uDD00"),
            DetectedQuery::IvsCodepoint {
                base: 0x845B,
                vs: 0xE0100
            }
        );
        assert_eq!(
            detect_query("\\u{20BB7}"),
            DetectedQuery::Codepoint {
                cp: 0x20BB7,
                is_pua: false
            }
        );
        assert_eq!(
            detect_query("\\u{845B}\\u{E0100}"),
            DetectedQuery::IvsCodepoint {
                base: 0x845B,
                vs: 0xE0100
            }
        );
        assert_eq!(
            detect_query("\\U00020BB7"),
            DetectedQuery::Codepoint {
                cp: 0x20BB7,
                is_pua: false
            }
        );
        assert_eq!(
            detect_query("\\58F9"),
            DetectedQuery::Codepoint {
                cp: 0x58F9,
                is_pua: false
            }
        );
        assert_eq!(
            detect_query("\\20BB7 "),
            DetectedQuery::Codepoint {
                cp: 0x20BB7,
                is_pua: false
            }
        );
        assert_eq!(
            detect_query("&#x58F9;"),
            DetectedQuery::Codepoint {
                cp: 0x58F9,
                is_pua: false
            }
        );
        assert_eq!(
            detect_query("&#22777;"),
            DetectedQuery::Codepoint {
                cp: 0x58F9,
                is_pua: false
            }
        );
        assert_eq!(
            detect_query("&#x845B;&#xE0100;"),
            DetectedQuery::IvsCodepoint {
                base: 0x845B,
                vs: 0xE0100
            }
        );
        assert_eq!(
            detect_query("%E5%A3%B9"),
            DetectedQuery::Codepoint {
                cp: 0x58F9,
                is_pua: false
            }
        );
        assert_eq!(
            detect_query("%E8%91%9B%F3%A0%84%80"),
            DetectedQuery::IvsCodepoint {
                base: 0x845B,
                vs: 0xE0100
            }
        );
        assert_eq!(
            detect_query("sjis:88EA"),
            DetectedQuery::Codepoint {
                cp: '一' as u32,
                is_pua: false
            }
        );
        assert_eq!(
            detect_query("cp932: 0xEE 0xE0"),
            DetectedQuery::Codepoint {
                cp: '髙' as u32,
                is_pua: false
            }
        );
        assert_eq!(
            detect_query("shift_jis:ED-95"),
            DetectedQuery::Codepoint {
                cp: '﨑' as u32,
                is_pua: false
            }
        );
        assert!(!matches!(
            detect_query("\\uD842"),
            DetectedQuery::Codepoint { .. }
        ));
        assert!(!matches!(
            detect_query("sjis:8100"),
            DetectedQuery::Codepoint { .. }
        ));
    }

    #[test]
    fn detected_query_all_variants_serde_roundtrip() {
        let variants = vec![
            DetectedQuery::IvsCodepoint { base: 0x36A2, vs: 0xE0100 },
            DetectedQuery::CodepointRange { start: 0x4E00, end: 0x4E10 },
            DetectedQuery::Codepoint { cp: 0x658E, is_pua: false },
            DetectedQuery::Figure { scheme: FigureScheme::Mj, code: "MJ000001".to_owned() },
            DetectedQuery::Koseki("123456".to_owned()),
            DetectedQuery::Toki("12345678".to_owned()),
            DetectedQuery::DictRef { dict: "daikanwa".to_owned(), reference: "1234".to_owned() },
            DetectedQuery::AdminCode { system: "x0213".to_owned(), value: "1-16-01".to_owned() },
            DetectedQuery::Bopomofo("ㄧ".to_owned()),
            DetectedQuery::ReadingStroke { reading: "かん".to_owned(), stroke: 12 },
            DetectedQuery::RadicalStroke { radical: 85, stroke: 11, is_residual: true },
            DetectedQuery::StrokeRange { min: 10, max: 12 },
            DetectedQuery::Stroke(10),
            DetectedQuery::ReadingOrRadical("さい".to_owned()),
            DetectedQuery::IvsChar { base: 0x36A2, vs: 0xE0100 },
            DetectedQuery::MultiKanji(vec![('壹' as u32, None), ('壱' as u32, Some(0xE0100))]),
            DetectedQuery::SingleChar('斎' as u32),
            DetectedQuery::Ids("⿵齐示".to_owned()),
            DetectedQuery::Meaning("water".to_owned()),
            DetectedQuery::Auto("foo".to_owned()),
        ];
        assert_eq!(variants.len(), 20);
        for v in variants {
            let json = serde_json::to_value(&v).expect("serialize DetectedQuery");
            assert!(json.get("kind").and_then(|k| k.as_str()).is_some(), "missing kind: {json}");
            let back: DetectedQuery = serde_json::from_value(json.clone())
                .unwrap_or_else(|e| panic!("deserialize failed for {json}: {e}"));
            assert_eq!(back, v);
        }
    }
}
