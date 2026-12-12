use std::fs::File;
use std::io::{BufRead, BufReader, Read};
use std::path::Path;

use flate2::read::GzDecoder;
use tar::Archive;

use crate::FormatError;
use crate::expand::MemoryGlyphStore;

/// Load a GlyphWiki dump from either an uncompressed `dump_newest_only.txt`
/// or a `.tar.gz` archive containing `dump_newest_only.txt`.
pub fn load_dump_file(path: &Path) -> Result<MemoryGlyphStore, FormatError> {
    let file = File::open(path)?;
    let name = path
        .file_name()
        .and_then(|s| s.to_str())
        .unwrap_or_default();

    if name.ends_with(".tar.gz") || name.ends_with(".tgz") {
        let gz = GzDecoder::new(BufReader::with_capacity(256 * 1024, file));
        let mut archive = Archive::new(gz);
        for entry in archive.entries()? {
            let entry = entry?;
            let entry_path = entry.path()?;
            if entry_path
                .file_name()
                .and_then(|s| s.to_str())
                .is_some_and(|n| n == "dump_newest_only.txt")
            {
                return load_dump_reader(BufReader::with_capacity(256 * 1024, entry));
            }
        }
        Err(FormatError::MissingDumpEntry)
    } else if name.ends_with(".txt") {
        load_dump_reader(BufReader::with_capacity(256 * 1024, file))
    } else {
        Err(FormatError::UnsupportedFormat(path.display().to_string()))
    }
}

/// Stream-parse GlyphWiki psql-formatted dump rows (`name | related | data`).
pub fn load_dump_reader<R: Read>(reader: BufReader<R>) -> Result<MemoryGlyphStore, FormatError> {
    let mut store = MemoryGlyphStore::with_capacity(2_200_000, 160 * 1024 * 1024);
    let mut line = String::with_capacity(1024);
    let mut reader = reader;

    let mut skipped_header = false;
    loop {
        line.clear();
        let n = reader.read_line(&mut line)?;
        if n == 0 {
            break;
        }
        let trimmed = line.trim_end_matches(['\r', '\n']);
        if !skipped_header {
            if trimmed.starts_with("---") || trimmed.contains("-+-") {
                skipped_header = true;
                continue;
            }
            if trimmed.contains("name") && trimmed.contains("related") && trimmed.contains("data") {
                continue;
            }
        }
        let mut parts = trimmed.splitn(3, '|');
        let (Some(raw_name), Some(_raw_related), Some(raw_data)) =
            (parts.next(), parts.next(), parts.next())
        else {
            continue;
        };
        let glyph_name = raw_name.trim();
        let kage_data = raw_data.trim();
        if glyph_name.is_empty() {
            continue;
        }
        store.insert(glyph_name.to_string(), kage_data);
    }

    Ok(store)
}
