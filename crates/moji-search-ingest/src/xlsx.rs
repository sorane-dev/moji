//! Minimal, dependency-free streaming OOXML `.xlsx` reader.
//!
//! Supports both Strict OOXML (`http://purl.oclc.org/ooxml/spreadsheetml/main`,
//! used by `mji.00602.xlsx` and `MJIH00201.xlsx`) and Transitional OOXML
//! (`http://schemas.openxmlformats.org/spreadsheetml/2006/main`) by matching local
//! element names without namespace prefixes. Properly ignores `<rPh>` phonetic
//! runs in shared strings and inline strings, decodes XML character/named
//! entities, and handles sparse cell references (`A1`, `AA1`, `AJ58863`, ...).

use std::fs::File;
use std::io::{BufRead, BufReader, Cursor, Read, Seek};
use std::path::Path;

use zip::ZipArchive;

use crate::{IngestError, Result};

/// Returns the local name of an XML tag, stripping any namespace prefix.
fn local_name(raw: &str) -> &str {
    match raw.rsplit_once(':') {
        Some((_, local)) => local,
        None => raw,
    }
}

/// Decodes standard XML entities and numeric character references (`&#...;`, `&#x...;`).
fn decode_xml_entities(input: &str) -> String {
    if !input.contains('&') {
        return input.to_owned();
    }
    let mut out = String::with_capacity(input.len());
    let mut rest = input;
    while let Some(amp) = rest.find('&') {
        out.push_str(&rest[..amp]);
        let after = &rest[amp + 1..];
        if let Some(semi) = after.find(';') {
            let entity = &after[..semi];
            let decoded = match entity {
                "amp" => Some('&'),
                "lt" => Some('<'),
                "gt" => Some('>'),
                "quot" => Some('"'),
                "apos" => Some('\''),
                _ if entity.starts_with("#x") || entity.starts_with("#X") => {
                    u32::from_str_radix(&entity[2..], 16)
                        .ok()
                        .and_then(char::from_u32)
                }
                _ if entity.starts_with('#') => entity[1..].parse::<u32>().ok().and_then(char::from_u32),
                _ => None,
            };
            if let Some(ch) = decoded {
                out.push(ch);
                rest = &after[semi + 1..];
                continue;
            }
        }
        out.push('&');
        rest = after;
    }
    out.push_str(rest);
    out
}

/// Extracts an XML attribute value by local name (or exact name) from an opening tag's attribute slice.
fn get_attr<'a>(attrs: &'a str, target: &str) -> Option<&'a str> {
    let bytes = attrs.as_bytes();
    let mut i = 0;
    while i < bytes.len() {
        while i < bytes.len() && bytes[i].is_ascii_whitespace() {
            i += 1;
        }
        let name_start = i;
        while i < bytes.len() && !bytes[i].is_ascii_whitespace() && bytes[i] != b'=' {
            i += 1;
        }
        let name = &attrs[name_start..i];
        while i < bytes.len() && bytes[i].is_ascii_whitespace() {
            i += 1;
        }
        if i >= bytes.len() || bytes[i] != b'=' {
            continue;
        }
        i += 1; // skip '='
        while i < bytes.len() && bytes[i].is_ascii_whitespace() {
            i += 1;
        }
        if i >= bytes.len() {
            break;
        }
        let quote = bytes[i];
        if quote != b'"' && quote != b'\'' {
            continue;
        }
        i += 1;
        let val_start = i;
        while i < bytes.len() && bytes[i] != quote {
            i += 1;
        }
        let val = &attrs[val_start..i];
        if i < bytes.len() {
            i += 1; // skip closing quote
        }
        if name == target {
            return Some(val);
        }
    }
    None
}

/// Parses an Excel cell reference such as `"AJ58863"` into a 0-based column index (`35`).
fn parse_col_index(cell_ref: &str) -> Option<usize> {
    let mut col: usize = 0;
    let mut seen_letter = false;
    for b in cell_ref.bytes() {
        if b.is_ascii_alphabetic() {
            seen_letter = true;
            let digit = usize::from(b.to_ascii_uppercase() - b'A') + 1;
            col = col.checked_mul(26)?.checked_add(digit)?;
        } else {
            break;
        }
    }
    if seen_letter { Some(col - 1) } else { None }
}

/// Parses a 1-based row number from an Excel `<row r="12">` attribute.
fn parse_row_number(attrs: &str, fallback: usize) -> usize {
    get_attr(attrs, "r")
        .and_then(|v| v.parse::<usize>().ok())
        .unwrap_or(fallback)
}

enum XmlToken<'a> {
    Start {
        name: &'a str,
        attrs: &'a str,
        self_closing: bool,
    },
    End {
        name: &'a str,
    },
    Text(&'a str),
}

/// Lightweight streaming XML tokenizer operating on UTF-8 byte buffers.
///
/// Sufficient for OOXML `sharedStrings.xml` and `worksheets/sheet*.xml`, which
/// contain well-formed tags, text nodes, and rare processing instructions/comments.
fn scan_xml_chunk<F>(buf: &mut String, eof: bool, mut on_token: F) -> Result<()>
where
    F: FnMut(XmlToken<'_>) -> Result<()>,
{
    let mut pos = 0usize;
    let len = buf.len();
    while pos < len {
        let rem = &buf[pos..];
        if let Some(lt_rel) = rem.find('<') {
            if lt_rel > 0 {
                on_token(XmlToken::Text(&rem[..lt_rel]))?;
                pos += lt_rel;
            }
            let tag_start = &buf[pos..];
            if tag_start.starts_with("<!--") {
                if let Some(end_rel) = tag_start.find("-->") {
                    pos += end_rel + 3;
                    continue;
                }
                if eof {
                    return Err(IngestError::Invalid("unterminated XML comment".to_owned()));
                }
                break;
            }
            if tag_start.starts_with("<![CDATA[") {
                if let Some(end_rel) = tag_start.find("]]>") {
                    on_token(XmlToken::Text(&tag_start[9..end_rel]))?;
                    pos += end_rel + 3;
                    continue;
                }
                if eof {
                    return Err(IngestError::Invalid("unterminated CDATA section".to_owned()));
                }
                break;
            }
            let Some(gt_rel) = find_tag_end(tag_start) else {
                if eof {
                    return Err(IngestError::Invalid("unterminated XML tag".to_owned()));
                }
                break;
            };
            let inner = &tag_start[1..gt_rel];
            pos += gt_rel + 1;

            if inner.starts_with('?') || inner.starts_with('!') {
                continue;
            }
            if let Some(end_name) = inner.strip_prefix('/') {
                let name = end_name.trim();
                on_token(XmlToken::End {
                    name: local_name(name),
                })?;
            } else {
                let (body, self_closing) = match inner.strip_suffix('/') {
                    Some(b) => (b, true),
                    None => (inner, false),
                };
                let split_idx = body
                    .find(|c: char| c.is_ascii_whitespace())
                    .unwrap_or(body.len());
                let name = local_name(&body[..split_idx]);
                let attrs = &body[split_idx..];
                on_token(XmlToken::Start {
                    name,
                    attrs,
                    self_closing,
                })?;
            }
        } else {
            // Flush full text chunk safely (no '<' present).
            on_token(XmlToken::Text(rem))?;
            pos = len;
        }
    }
    buf.drain(..pos);
    Ok(())
}

/// Finds the closing `>` of an XML tag, respecting quoted attribute values.
fn find_tag_end(s: &str) -> Option<usize> {
    let bytes = s.as_bytes();
    let mut quote: Option<u8> = None;
    for (i, &b) in bytes.iter().enumerate() {
        match quote {
            Some(q) if b == q => quote = None,
            Some(_) => {}
            None if b == b'"' || b == b'\'' => quote = Some(b),
            None if b == b'>' => return Some(i),
            None => {}
        }
    }
    None
}

fn stream_xml<R: Read, F>(reader: R, mut on_token: F) -> Result<()>
where
    F: FnMut(XmlToken<'_>) -> Result<()>,
{
    let mut br = BufReader::with_capacity(64 * 1024, reader);
    let mut pending = String::new();
    loop {
        let bytes = br.fill_buf()?;
        if bytes.is_empty() {
            scan_xml_chunk(&mut pending, true, &mut on_token)?;
            break;
        }
        let n = bytes.len();
        // Ensure we don't split a multi-byte UTF-8 character across fill_buf boundaries.
        let valid_len = match std::str::from_utf8(bytes) {
            Ok(s) => {
                pending.push_str(s);
                n
            }
            Err(e) => {
                let good = e.valid_up_to();
                if good == 0 && e.error_len().is_some() {
                    return Err(IngestError::Invalid("invalid UTF-8 in OOXML part".to_owned()));
                }
                if good > 0 {
                    // Safe because `good` is validated UTF-8 length.
                    let s = std::str::from_utf8(&bytes[..good])
                        .map_err(|err| IngestError::Invalid(err.to_string()))?;
                    pending.push_str(s);
                    good
                } else {
                    // Wait for more bytes by reading one char-worth via read_to_string fallback.
                    let mut tail = vec![0u8; n];
                    tail.copy_from_slice(bytes);
                    br.consume(n);
                    let mut extra = [0u8; 3];
                    for ebyte in &mut extra {
                        if br.read(std::slice::from_mut(ebyte))? == 0 {
                            break;
                        }
                        tail.push(*ebyte);
                        if let Ok(s) = std::str::from_utf8(&tail) {
                            pending.push_str(s);
                            tail.clear();
                            break;
                        }
                    }
                    if !tail.is_empty() {
                        return Err(IngestError::Invalid(
                            "incomplete UTF-8 sequence in OOXML part".to_owned(),
                        ));
                    }
                    scan_xml_chunk(&mut pending, false, &mut on_token)?;
                    continue;
                }
            }
        };
        br.consume(valid_len);
        scan_xml_chunk(&mut pending, false, &mut on_token)?;
    }
    Ok(())
}

/// Parses `xl/sharedStrings.xml`, ignoring `<rPh>` phonetic hint runs.
fn parse_shared_strings<R: Read>(reader: R) -> Result<Vec<String>> {
    let mut strings = Vec::new();
    let mut in_si = false;
    let mut rph_depth = 0usize;
    let mut in_t = false;
    let mut current = String::new();

    stream_xml(reader, |tok| {
        match tok {
            XmlToken::Start {
                name,
                self_closing,
                ..
            } => match name {
                "si" => {
                    in_si = true;
                    current.clear();
                    if self_closing {
                        strings.push(String::new());
                        in_si = false;
                    }
                }
                "rPh" if in_si && !self_closing => {
                    rph_depth += 1;
                }
                "t" if in_si && rph_depth == 0 && !self_closing => {
                    in_t = true;
                }
                _ => {}
            },
            XmlToken::End { name } => match name {
                "si" if in_si => {
                    strings.push(decode_xml_entities(&current));
                    current.clear();
                    in_si = false;
                    in_t = false;
                    rph_depth = 0;
                }
                "rPh" if rph_depth > 0 => {
                    rph_depth -= 1;
                }
                "t" => {
                    in_t = false;
                }
                _ => {}
            },
            XmlToken::Text(text) if in_si && rph_depth == 0 && in_t => {
                current.push_str(text);
            }
            _ => {}
        }
        Ok(())
    })?;
    Ok(strings)
}

fn find_first_sheet_name<R: Read + Seek>(archive: &mut ZipArchive<R>) -> Result<String> {
    let mut candidates = Vec::new();
    for i in 0..archive.len() {
        let entry = archive.by_index(i)?;
        let name = entry.name()?.into_owned();
        if name == "xl/worksheets/sheet1.xml" {
            return Ok(name);
        }
        if name.starts_with("xl/worksheets/sheet") && name.ends_with(".xml") {
            candidates.push(name);
        }
    }
    candidates.sort();
    candidates
        .into_iter()
        .next()
        .ok_or_else(|| IngestError::Invalid("no worksheet XML found in .xlsx archive".to_owned()))
}

/// Streams rows from the first worksheet of an `.xlsx` archive opened from any `Read + Seek`.
///
/// The callback receives `(row_number_1based, cells)` where `cells` is dense up to
/// the rightmost populated cell in that row (missing intermediate cells are `""`).
pub fn for_each_xlsx_row_from_reader<R, F>(reader: R, mut on_row: F) -> Result<()>
where
    R: Read + Seek,
    F: FnMut(usize, &[String]) -> Result<()>,
{
    let mut archive = ZipArchive::new(reader)?;

    let shared_strings = if let Ok(sst_entry) = archive.by_name("xl/sharedStrings.xml") {
        parse_shared_strings(sst_entry)?
    } else {
        Vec::new()
    };

    let sheet_name = find_first_sheet_name(&mut archive)?;
    let sheet_entry = archive.by_name(&sheet_name)?;

    let mut row_num = 0usize;
    let mut auto_row = 0usize;
    let mut row_cells: Vec<String> = Vec::new();
    let mut next_col = 0usize;

    let mut in_row = false;
    let mut in_cell = false;
    let mut cell_col = 0usize;
    let mut cell_type = String::new();
    let mut cell_buf = String::new();
    let mut in_v = false;
    let mut in_is = false;
    let mut in_t = false;
    let mut rph_depth = 0usize;

    stream_xml(sheet_entry, |tok| {
        match tok {
            XmlToken::Start {
                name,
                attrs,
                self_closing,
            } => match name {
                "row" => {
                    auto_row += 1;
                    row_num = parse_row_number(attrs, auto_row);
                    row_cells.clear();
                    next_col = 0;
                    in_row = !self_closing;
                }
                "c" if in_row => {
                    cell_col = get_attr(attrs, "r")
                        .and_then(parse_col_index)
                        .unwrap_or(next_col);
                    next_col = cell_col + 1;
                    cell_type.clear();
                    if let Some(t) = get_attr(attrs, "t") {
                        cell_type.push_str(t);
                    }
                    cell_buf.clear();
                    in_v = false;
                    in_is = false;
                    in_t = false;
                    rph_depth = 0;
                    in_cell = !self_closing;
                }
                "v" if in_cell && !self_closing => {
                    in_v = true;
                }
                "is" if in_cell && !self_closing => {
                    in_is = true;
                }
                "rPh" if in_is && !self_closing => {
                    rph_depth += 1;
                }
                "t" if in_is && rph_depth == 0 && !self_closing => {
                    in_t = true;
                }
                _ => {}
            },
            XmlToken::End { name } => match name {
                "v" => in_v = false,
                "t" => in_t = false,
                "rPh" if rph_depth > 0 => rph_depth -= 1,
                "is" => {
                    in_is = false;
                    in_t = false;
                    rph_depth = 0;
                }
                "c" if in_cell => {
                    let resolved = if cell_type == "s" {
                        cell_buf
                            .trim()
                            .parse::<usize>()
                            .ok()
                            .and_then(|idx| shared_strings.get(idx))
                            .cloned()
                            .unwrap_or_default()
                    } else {
                        decode_xml_entities(&cell_buf)
                    };
                    if !resolved.is_empty() {
                        if row_cells.len() <= cell_col {
                            row_cells.resize(cell_col + 1, String::new());
                        }
                        row_cells[cell_col] = resolved;
                    }
                    in_cell = false;
                    in_v = false;
                    in_is = false;
                    in_t = false;
                    rph_depth = 0;
                    cell_buf.clear();
                }
                "row" if in_row => {
                    in_row = false;
                    on_row(row_num, &row_cells)?;
                }
                _ => {}
            },
            XmlToken::Text(text) => {
                if in_cell && (in_v || (in_is && rph_depth == 0 && in_t)) {
                    cell_buf.push_str(text);
                }
            }
        }
        Ok(())
    })?;

    Ok(())
}

/// Streams rows from the first worksheet of an `.xlsx` file on disk.
pub fn for_each_xlsx_row<F>(path: &Path, on_row: F) -> Result<()>
where
    F: FnMut(usize, &[String]) -> Result<()>,
{
    let file = File::open(path)?;
    for_each_xlsx_row_from_reader(file, on_row)
}

/// Reads all rows from the first worksheet of an in-memory `.xlsx` byte slice.
pub fn read_xlsx_rows_from_bytes(bytes: &[u8]) -> Result<Vec<Vec<String>>> {
    let mut rows = Vec::new();
    for_each_xlsx_row_from_reader(Cursor::new(bytes), |_rnum, cells| {
        rows.push(cells.to_vec());
        Ok(())
    })?;
    Ok(rows)
}

#[cfg(test)]
mod tests {
    use std::io::Write;

    use zip::ZipWriter;
    use zip::write::SimpleFileOptions;

    use super::*;

    fn build_test_xlsx(sst_xml: &str, sheet_xml: &str) -> Vec<u8> {
        let mut cursor = Cursor::new(Vec::new());
        {
            let mut z = ZipWriter::new(&mut cursor);
            let opts = SimpleFileOptions::default();
            z.start_file("xl/sharedStrings.xml", opts).unwrap();
            z.write_all(sst_xml.as_bytes()).unwrap();
            z.start_file("xl/worksheets/sheet1.xml", opts).unwrap();
            z.write_all(sheet_xml.as_bytes()).unwrap();
            z.finish().unwrap();
        }
        cursor.into_inner()
    }

    #[test]
    fn parses_strict_ooxml_skips_rph_and_handles_sparse_refs() {
        let sst = r#"<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<sst xmlns="http://purl.oclc.org/ooxml/spreadsheetml/main" count="3" uniqueCount="3">
  <si><t>MJ文字図形名</t><rPh sb="2" eb="4"><t>モジ</t></rPh></si>
  <si><r><t>漢</t></r><r><t>&amp;字</t></r><rPh sb="0" eb="1"><t>カン</t></rPh></si>
  <si><t>U+3005</t></si>
</sst>"#;
        let sheet = r#"<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://purl.oclc.org/ooxml/spreadsheetml/main">
  <sheetData>
    <row r="1">
      <c r="A1" t="s"><v>0</v></c>
      <c r="C1" t="inlineStr"><is><t>読み&lt;注&gt;</t><rPh sb="0" eb="2"><t>ヨミ</t></rPh></is></c>
      <c r="AA1" t="str"><f>1+1</f><v>AJ_STR</v></c>
      <c r="AJ1"><v>42</v></c>
    </row>
    <row r="2">
      <c r="A2" t="s"><v>1</v></c>
      <c r="B2" t="s"><v>2</v></c>
    </row>
  </sheetData>
</worksheet>"#;

        let bytes = build_test_xlsx(sst, sheet);
        let rows = read_xlsx_rows_from_bytes(&bytes).unwrap();
        assert_eq!(rows.len(), 2);

        // Row 1: sparse columns A=0, C=2, AA=26, AJ=35
        assert_eq!(rows[0][0], "MJ文字図形名");
        assert_eq!(rows[0][1], "");
        assert_eq!(rows[0][2], "読み<注>");
        assert_eq!(rows[0][26], "AJ_STR");
        assert_eq!(rows[0][35], "42");

        // Row 2: rich text concatenated, rPh skipped, XML entity decoded
        assert_eq!(rows[1][0], "漢&字");
        assert_eq!(rows[1][1], "U+3005");
    }

    #[test]
    fn parses_col_indices() {
        assert_eq!(parse_col_index("A1"), Some(0));
        assert_eq!(parse_col_index("Z9"), Some(25));
        assert_eq!(parse_col_index("AA1"), Some(26));
        assert_eq!(parse_col_index("AJ58863"), Some(35));
    }

    #[test]
    fn decodes_numeric_and_named_entities() {
        assert_eq!(decode_xml_entities("a&amp;b&#x3042;&#65;&lt;&gt;"), "a&bあA<>");
    }
}
