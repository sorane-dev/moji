//! Strict tokenizer-based validator for the public read-only SQL endpoint (`/api/v1/query`).

use std::collections::BTreeSet;

pub const MAX_QUERY_LIMIT: u32 = 1000;
pub const MAX_SQL_LENGTH: usize = 4000;
pub const MAX_TABLE_REFS: usize = 8;

/// Public tables/views exposed via `/api/v1/query` and `/api/v1/tables`.
/// Explicitly excludes `editorial_*`, `proposals`, `proposal_revisions`, `reviews`,
/// `review_evidence`, `identifiers`, `namespaces`, `sqlite_*`, `_cf_*`, `d1_migrations`.
pub const PUBLIC_SEARCH_TABLES: &[&str] = &[
    "published_relations",
    "search_active_version",
    "search_admin_codes",
    "search_characters",
    "search_cluster_members",
    "search_components",
    "search_confusables",
    "search_dict_refs",
    "search_hans_hant",
    "search_hentaigana",
    "search_hentaigana_onka",
    "search_ids",
    "search_ivd_collections",
    "search_ivd_sequences",
    "search_ivs_admin_codes",
    "search_meanings",
    "search_publication_attributions",
    "search_radicals",
    "search_readings",
    "search_shrinkmaps",
    "search_stroke_sequences",
    "search_unicode_blocks",
    "search_variant_closures",
    "search_variant_edges",
    "search_versions",
];

const ALLOWED_TABLE_FUNCTIONS: &[&str] = &["json_each", "json_tree"];

const BLOCKED_FUNCTIONS: &[&str] = &[
    "load_extension",
    "fts3_tokenizer",
    "randomblob",
    "zeroblob",
    "printf",
    "format",
    "readfile",
    "writefile",
    "edit",
    "sqlite_compileoption_get",
];

const WRITE_KEYWORDS: &[&str] = &[
    "INSERT",
    "UPDATE",
    "DELETE",
    "DROP",
    "CREATE",
    "ALTER",
    "REPLACE",
    "UPSERT",
    "MERGE",
    "PRAGMA",
    "ATTACH",
    "DETACH",
    "REINDEX",
    "VACUUM",
    "ANALYZE",
    "SAVEPOINT",
    "RELEASE",
    "ROLLBACK",
    "COMMIT",
    "BEGIN",
    "RETURNING",
];

const FROM_TERMINATORS: &[&str] = &[
    "WHERE",
    "GROUP",
    "HAVING",
    "ORDER",
    "LIMIT",
    "UNION",
    "INTERSECT",
    "EXCEPT",
    "WINDOW",
    "SELECT",
    "VALUES",
];

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ValidatedSql {
    pub wrapped_sql: String,
    pub referenced_tables: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
enum TokenKind {
    Word,
    QuotedIdent,
    StringLit,
    Number,
    Punct,
}

#[derive(Debug, Clone)]
struct Token {
    kind: TokenKind,
    text: String,
}

impl Token {
    fn upper(&self) -> String {
        self.text.to_ascii_uppercase()
    }
    fn lower(&self) -> String {
        self.text.to_ascii_lowercase()
    }
    fn is_word(&self, kw: &str) -> bool {
        self.kind == TokenKind::Word && self.text.eq_ignore_ascii_case(kw)
    }
    fn is_punct(&self, p: &str) -> bool {
        self.kind == TokenKind::Punct && self.text == p
    }
}

pub fn is_public_table(name: &str) -> bool {
    let lower = name.to_ascii_lowercase();
    PUBLIC_SEARCH_TABLES.contains(&lower.as_str())
}

fn tokenize(input: &str) -> Result<Vec<Token>, String> {
    let chars: Vec<char> = input.chars().collect();
    let mut out = Vec::new();
    let mut i = 0;

    while i < chars.len() {
        let ch = chars[i];
        if ch.is_whitespace() {
            i += 1;
            continue;
        }
        // Line comment --
        if ch == '-' && chars.get(i + 1) == Some(&'-') {
            i += 2;
            while i < chars.len() && chars[i] != '\n' {
                i += 1;
            }
            continue;
        }
        // Block comment /* ... */
        if ch == '/' && chars.get(i + 1) == Some(&'*') {
            i += 2;
            let mut closed = false;
            while i + 1 < chars.len() {
                if chars[i] == '*' && chars[i + 1] == '/' {
                    i += 2;
                    closed = true;
                    break;
                }
                i += 1;
            }
            if !closed {
                return Err("Unterminated block comment".to_owned());
            }
            continue;
        }
        // Single-quoted string literal
        if ch == '\'' {
            i += 1;
            let mut s = String::new();
            let mut closed = false;
            while i < chars.len() {
                if chars[i] == '\'' {
                    if chars.get(i + 1) == Some(&'\'') {
                        s.push('\'');
                        i += 2;
                    } else {
                        i += 1;
                        closed = true;
                        break;
                    }
                } else {
                    s.push(chars[i]);
                    i += 1;
                }
            }
            if !closed {
                return Err("Unterminated string literal".to_owned());
            }
            out.push(Token {
                kind: TokenKind::StringLit,
                text: s,
            });
            continue;
        }
        // Quoted identifier: "...", `...`, [...]
        if matches!(ch, '"' | '`' | '[') {
            let end_ch = if ch == '[' { ']' } else { ch };
            i += 1;
            let mut s = String::new();
            let mut closed = false;
            while i < chars.len() {
                if chars[i] == end_ch {
                    if end_ch != ']' && chars.get(i + 1) == Some(&end_ch) {
                        s.push(end_ch);
                        i += 2;
                    } else {
                        i += 1;
                        closed = true;
                        break;
                    }
                } else {
                    s.push(chars[i]);
                    i += 1;
                }
            }
            if !closed {
                return Err("Unterminated quoted identifier".to_owned());
            }
            out.push(Token {
                kind: TokenKind::QuotedIdent,
                text: s,
            });
            continue;
        }
        // Numbers
        if ch.is_ascii_digit() {
            let start = i;
            while i < chars.len() && (chars[i].is_ascii_alphanumeric() || chars[i] == '.') {
                i += 1;
            }
            out.push(Token {
                kind: TokenKind::Number,
                text: chars[start..i].iter().collect(),
            });
            continue;
        }
        // Bare words / identifiers
        if ch.is_ascii_alphabetic() || ch == '_' {
            let start = i;
            while i < chars.len() && (chars[i].is_ascii_alphanumeric() || chars[i] == '_') {
                i += 1;
            }
            out.push(Token {
                kind: TokenKind::Word,
                text: chars[start..i].iter().collect(),
            });
            continue;
        }
        // Single-char punctuation
        out.push(Token {
            kind: TokenKind::Punct,
            text: ch.to_string(),
        });
        i += 1;
    }

    Ok(out)
}

fn collect_cte_names(tokens: &[Token]) -> Result<BTreeSet<String>, String> {
    let mut ctes = BTreeSet::new();
    if tokens.first().is_none_or(|t| !t.is_word("WITH")) {
        return Ok(ctes);
    }
    let mut i = 1;
    if tokens.get(i).is_some_and(|t| t.is_word("RECURSIVE")) {
        return Err("WITH RECURSIVE is not permitted".to_owned());
    }
    while i < tokens.len() {
        let Some(name_tok) = tokens.get(i) else {
            break;
        };
        if !matches!(name_tok.kind, TokenKind::Word | TokenKind::QuotedIdent) {
            return Err("Expected CTE name after WITH".to_owned());
        }
        ctes.insert(name_tok.lower());
        i += 1;
        // Optional column list: (col1, col2)
        if tokens.get(i).is_some_and(|t| t.is_punct("(")) {
            let mut depth = 0i32;
            while i < tokens.len() {
                if tokens[i].is_punct("(") {
                    depth += 1;
                } else if tokens[i].is_punct(")") {
                    depth -= 1;
                    if depth == 0 {
                        i += 1;
                        break;
                    }
                }
                i += 1;
            }
        }
        if tokens.get(i).is_none_or(|t| !t.is_word("AS")) {
            return Err("Expected AS in CTE definition".to_owned());
        }
        i += 1;
        // Optional MATERIALIZED / NOT MATERIALIZED
        if tokens.get(i).is_some_and(|t| t.is_word("NOT")) {
            i += 1;
        }
        if tokens.get(i).is_some_and(|t| t.is_word("MATERIALIZED")) {
            i += 1;
        }
        if tokens.get(i).is_none_or(|t| !t.is_punct("(")) {
            return Err("Expected '(' after CTE AS".to_owned());
        }
        let mut depth = 0i32;
        while i < tokens.len() {
            if tokens[i].is_punct("(") {
                depth += 1;
            } else if tokens[i].is_punct(")") {
                depth -= 1;
                if depth == 0 {
                    i += 1;
                    break;
                }
            }
            i += 1;
        }
        if tokens.get(i).is_some_and(|t| t.is_punct(",")) {
            i += 1;
            continue;
        }
        break;
    }
    Ok(ctes)
}

fn check_table_ref(
    tokens: &[Token],
    mut i: usize,
    ctes: &BTreeSet<String>,
    referenced: &mut BTreeSet<String>,
    ref_count: &mut usize,
) -> Result<usize, String> {
    if tokens.get(i).is_some_and(|t| t.is_punct("(")) {
        // Subquery or parenthesised join: let outer scanner handle inside.
        return Ok(i + 1);
    }
    let Some(first) = tokens.get(i) else {
        return Ok(i);
    };
    if !matches!(
        first.kind,
        TokenKind::Word | TokenKind::QuotedIdent | TokenKind::StringLit
    ) {
        return Ok(i);
    }
    let mut name = first.lower();
    i += 1;

    // Optional schema qualifier: main.table
    if tokens.get(i).is_some_and(|t| t.is_punct(".")) {
        if name != "main" {
            return Err(format!("Schema '{name}' is not allowed; only 'main' is permitted"));
        }
        i += 1;
        let Some(tbl) = tokens.get(i) else {
            return Err("Expected table name after schema qualifier".to_owned());
        };
        if !matches!(
            tbl.kind,
            TokenKind::Word | TokenKind::QuotedIdent | TokenKind::StringLit
        ) {
            return Err("Invalid table name after schema qualifier".to_owned());
        }
        name = tbl.lower();
        i += 1;
    }

    // Table-valued function check: func(...)
    if tokens.get(i).is_some_and(|t| t.is_punct("(")) {
        if ALLOWED_TABLE_FUNCTIONS.contains(&name.as_str()) {
            return Ok(i);
        }
        return Err(format!("Table function '{name}' is not permitted"));
    }

    if name.starts_with("sqlite_") || name.starts_with("_cf_") || name == "d1_migrations" {
        return Err(format!("Access to internal table '{name}' is not permitted"));
    }

    *ref_count += 1;
    if *ref_count > MAX_TABLE_REFS {
        return Err(format!("Too many table references (max {MAX_TABLE_REFS})"));
    }

    if !ctes.contains(&name) {
        if !is_public_table(&name) {
            return Err(format!("Table '{name}' is not in the public search allowlist"));
        }
        referenced.insert(name);
    }

    Ok(i)
}

/// Validates a read-only SQL query and wraps it with a hard row cap.
pub fn validate_read_only_sql(raw: &str, max_rows: u32) -> Result<ValidatedSql, String> {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return Err("SQL query is required".to_owned());
    }
    if trimmed.len() > MAX_SQL_LENGTH {
        return Err(format!("SQL exceeds max length of {MAX_SQL_LENGTH} characters"));
    }
    let stripped = trimmed.trim_end_matches(';').trim();
    if stripped.is_empty() {
        return Err("SQL query is required".to_owned());
    }

    let tokens = tokenize(stripped)?;
    if tokens.is_empty() {
        return Err("SQL query is required".to_owned());
    }
    if !tokens[0].is_word("SELECT") && !tokens[0].is_word("WITH") {
        return Err("Only single SELECT or WITH statements are allowed".to_owned());
    }

    // Reject embedded semicolons, write/admin keywords, WITH RECURSIVE, and blocked functions.
    for (idx, tok) in tokens.iter().enumerate() {
        if tok.is_punct(";") {
            return Err("Multiple statements are not permitted".to_owned());
        }
        if tok.kind == TokenKind::Word {
            let up = tok.upper();
            if WRITE_KEYWORDS.contains(&up.as_str()) {
                return Err(format!("Keyword '{up}' is not permitted"));
            }
            if up == "RECURSIVE"
                && idx > 0
                && tokens[idx - 1].is_word("WITH")
            {
                return Err("WITH RECURSIVE is not permitted".to_owned());
            }
            let lower = tok.lower();
            if BLOCKED_FUNCTIONS.contains(&lower.as_str())
                && tokens.get(idx + 1).is_some_and(|n| n.is_punct("("))
            {
                return Err(format!("Function '{lower}' is not permitted"));
            }
        }
    }

    let ctes = collect_cte_names(&tokens)?;
    let mut referenced = BTreeSet::new();
    let mut ref_count = 0usize;
    let mut in_from_depth: Vec<i32> = Vec::new();
    let mut paren_depth = 0i32;

    let mut i = 0;
    while i < tokens.len() {
        let tok = &tokens[i];
        if tok.is_punct("(") {
            paren_depth += 1;
            i += 1;
            continue;
        }
        if tok.is_punct(")") {
            if in_from_depth.last() == Some(&paren_depth) {
                in_from_depth.pop();
            }
            paren_depth -= 1;
            i += 1;
            continue;
        }
        if tok.is_word("FROM") {
            if !in_from_depth.contains(&paren_depth) {
                in_from_depth.push(paren_depth);
            }
            i = check_table_ref(&tokens, i + 1, &ctes, &mut referenced, &mut ref_count)?;
            continue;
        }
        if tok.is_word("JOIN") {
            i = check_table_ref(&tokens, i + 1, &ctes, &mut referenced, &mut ref_count)?;
            continue;
        }
        if in_from_depth.last() == Some(&paren_depth) {
            if tok.is_punct(",") {
                i = check_table_ref(&tokens, i + 1, &ctes, &mut referenced, &mut ref_count)?;
                continue;
            }
            if tok.kind == TokenKind::Word && FROM_TERMINATORS.contains(&tok.upper().as_str()) {
                in_from_depth.pop();
            }
        }
        i += 1;
    }

    let cap = max_rows.clamp(1, MAX_QUERY_LIMIT);
    Ok(ValidatedSql {
        wrapped_sql: format!("SELECT * FROM ({stripped}) LIMIT {cap}"),
        referenced_tables: referenced.into_iter().collect(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn accepts_valid_public_queries() {
        let v = validate_read_only_sql(
            "SELECT hex, char_text FROM main.search_characters WHERE stroke_count = 13;",
            50,
        )
        .unwrap();
        assert_eq!(v.referenced_tables, vec!["search_characters"]);
        assert!(v.wrapped_sql.ends_with("LIMIT 50"));

        let cte = validate_read_only_sql(
            "WITH top AS (SELECT identifier_id FROM search_characters LIMIT 10)
             SELECT r.reading_value FROM top JOIN search_readings r ON r.identifier_id = top.identifier_id",
            2000,
        )
        .unwrap();
        assert_eq!(cte.referenced_tables, vec!["search_characters", "search_readings"]);
        assert!(cte.wrapped_sql.ends_with("LIMIT 1000"));
    }

    #[test]
    fn rejects_unsafe_and_private_queries() {
        for bad in [
            "DROP TABLE search_characters",
            "PRAGMA table_info(search_characters)",
            "SELECT 1; SELECT 2",
            "WITH RECURSIVE x(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM x) SELECT * FROM x",
            "SELECT * FROM editorial_users",
            "SELECT * FROM \"sqlite_master\"",
            "SELECT * FROM [d1_migrations]",
            "SELECT * FROM 'sqlite_schema'",
            "SELECT randomblob(1024)",
            "SELECT * FROM search_characters c1, search_characters c2, search_characters c3, search_characters c4, search_characters c5, search_characters c6, search_characters c7, search_characters c8, search_characters c9",
            "SELECT * FROM other.search_characters",
        ] {
            assert!(
                validate_read_only_sql(bad, 10).is_err(),
                "Expected rejection for: {bad}"
            );
        }
    }
}
