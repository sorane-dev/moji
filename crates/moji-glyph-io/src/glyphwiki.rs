use std::collections::HashMap;
use std::fs::File;
use std::io::{BufRead, BufReader, Read};
use std::path::Path;

use flate2::read::GzDecoder;
use moji_kage::{parse_kage_lossy, resolve_glyph, ComponentStore, MemoryComponentStore};
use tar::Archive;

use crate::error::GlyphIoError;

#[derive(Debug, Clone)]
pub struct GlyphWikiDataset {
    pub store: MemoryComponentStore,
    pub names: Vec<String>,
    pub related: HashMap<String, String>,
}

impl GlyphWikiDataset {
    pub fn lookup(&self, name: &str) -> Option<&str> {
        self.store.get(name)
    }

    pub fn related_of(&self, name: &str) -> &str {
        self.related.get(name).map(|s| s.as_str()).unwrap_or("u3013")
    }

    pub fn resolves_non_empty(&self, name: &str) -> bool {
        let Some(raw) = self.store.get(name) else {
            return false;
        };
        if !is_non_empty_kage(raw) {
            return false;
        }
        let (parsed, _) = parse_kage_lossy(raw);
        let strokes = resolve_glyph(&parsed, &self.store, 16);
        !strokes.is_empty()
    }
}

pub fn is_non_empty_kage(data: &str) -> bool {
    let t = data.trim();
    if t.is_empty()
        || t == "99:0:0:0:0:200:200:u3013"
        || t == "99:0:0:0:0:200:200:undefined"
        || t == "0:0:0:0"
    {
        return false;
    }
    true
}

pub fn load_glyphwiki_dump(path: &Path) -> Result<GlyphWikiDataset, GlyphIoError> {
    let ext_gz = path
        .file_name()
        .and_then(|s| s.to_str())
        .map(|s| s.ends_with(".tar.gz") || s.ends_with(".tgz"))
        .unwrap_or(false);

    if ext_gz {
        let file = File::open(path)?;
        let gz = GzDecoder::new(BufReader::new(file));
        let mut archive = Archive::new(gz);
        for entry_res in archive.entries()? {
            let entry = entry_res?;
            let entry_path = entry.path()?.to_string_lossy().to_string();
            if entry_path.ends_with("dump_newest_only.txt") {
                return parse_glyphwiki_reader(BufReader::new(entry));
            }
        }
        Err(GlyphIoError::Format(
            "dump_newest_only.txt not found inside tar.gz".into(),
        ))
    } else {
        let file = File::open(path)?;
        parse_glyphwiki_reader(BufReader::new(file))
    }
}

pub fn parse_glyphwiki_reader<R: Read>(reader: R) -> Result<GlyphWikiDataset, GlyphIoError> {
    let buf = BufReader::with_capacity(512 * 1024, reader);
    let mut store = MemoryComponentStore::new();
    let mut names = Vec::with_capacity(300_000);
    let mut related_map = HashMap::new();

    for (line_no, line_res) in buf.lines().enumerate() {
        let line = line_res?;
        if line_no < 2 {
            let trimmed = line.trim();
            if trimmed.starts_with("name") || trimmed.starts_with("---") || trimmed.is_empty() {
                continue;
            }
        }
        let mut parts = line.splitn(3, '|');
        let Some(name_raw) = parts.next() else {
            continue;
        };
        let Some(rel_raw) = parts.next() else {
            continue;
        };
        let Some(data_raw) = parts.next() else {
            continue;
        };
        let name = name_raw.trim();
        let rel = rel_raw.trim();
        let data = data_raw.trim();
        if name.is_empty() || data.is_empty() {
            continue;
        }
        // Keep everything in store so recursive component lookups never break,
        // avoid storing duplicate data Strings or default "u3013" related tags.
        let name_owned = name.to_string();
        if !rel.is_empty() && rel != "u3013" {
            related_map.insert(name_owned.clone(), rel.to_string());
        }
        store.insert(name_owned.clone(), data.to_string());
        names.push(name_owned);
    }

    Ok(GlyphWikiDataset {
        store,
        names,
        related: related_map,
    })
}
