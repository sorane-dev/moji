use std::collections::HashMap;
use std::io::{self, BufRead, BufReader, Read};
use std::path::Path;

use moji_kage_format::doc::{parse_kage_lossy, resolve_glyph};
use moji_kage_format::{
    FormatError, GlyphStore, MemoryGlyphStore,
    dump::{populate_dump_history, read_latest_dump, visit_dump_rows},
};

use crate::error::GlyphIoError;

#[derive(Debug, Clone)]
pub struct GlyphWikiDataset {
    pub store: MemoryGlyphStore,
    pub names: Vec<String>,
    pub related: HashMap<String, String>,
}

impl GlyphWikiDataset {
    pub fn lookup(&self, name: &str) -> Option<&str> {
        self.store.get(name)
    }

    pub fn related_of(&self, name: &str) -> &str {
        self.related
            .get(name)
            .map(|s| s.as_str())
            .unwrap_or("u3013")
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
    let map_err = |error| match error {
        FormatError::Io(error) => GlyphIoError::Io(error),
        FormatError::MissingDumpEntry => {
            GlyphIoError::Format("dump_newest_only.txt not found inside tar.gz".into())
        }
        error => GlyphIoError::Format(error.to_string()),
    };
    let mut dataset = read_latest_dump(path, |reader| {
        collect_dataset(
            reader,
            MemoryGlyphStore::with_capacity(2_300_000, 175 * 1024 * 1024),
        )
    })
    .map_err(map_err)?;
    populate_dump_history(&mut dataset.store, path).map_err(map_err)?;
    Ok(dataset)
}

pub fn parse_glyphwiki_reader<R: Read>(reader: R) -> Result<GlyphWikiDataset, GlyphIoError> {
    Ok(collect_dataset(
        BufReader::with_capacity(512 * 1024, reader),
        MemoryGlyphStore::new(),
    )?)
}

fn collect_dataset(
    reader: impl BufRead,
    mut store: MemoryGlyphStore,
) -> io::Result<GlyphWikiDataset> {
    let mut names = Vec::with_capacity(300_000);
    let mut related_map = HashMap::new();

    visit_dump_rows(reader, |row| {
        if row.data.is_empty() {
            return true;
        }
        // Keep everything in store so recursive component lookups never break,
        // avoid storing duplicate data Strings or default "u3013" related tags.
        let name = row.name.to_string();
        if !row.related.is_empty() && row.related != "u3013" {
            related_map.insert(name.clone(), row.related.to_string());
        }
        store.insert(name.clone(), row.data);
        names.push(name);
        true
    })?;

    Ok(GlyphWikiDataset {
        store,
        names,
        related: related_map,
    })
}
