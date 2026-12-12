use std::collections::{BTreeSet, HashMap};
use std::fs::File;
use std::io::{self, BufRead, BufReader, Read};
use std::path::Path;

use flate2::read::GzDecoder;
use tar::Archive;

use crate::FormatError;
use crate::expand::MemoryGlyphStore;

const BUFFER_SIZE: usize = 256 * 1024;
const LATEST: &str = "dump_newest_only.txt";
const HISTORY: &str = "dump_all_versions.txt";

/// Load an uncompressed .txt dump or the latest definitions from a .tar.gz.
pub fn load_dump_file(path: &Path) -> Result<MemoryGlyphStore, FormatError> {
    read_latest(path, true, |reader| collect_store(reader))
}

/// Load the latest definitions from a plain file or a .tar.gz. The caller
/// chooses which row metadata to retain.
pub fn read_latest_dump<T>(
    path: &Path,
    read: impl FnOnce(&mut dyn BufRead) -> io::Result<T>,
) -> Result<T, FormatError> {
    read_latest(path, false, read)
}

fn read_latest<T>(
    path: &Path,
    require_txt_extension: bool,
    read: impl FnOnce(&mut dyn BufRead) -> io::Result<T>,
) -> Result<T, FormatError> {
    let file = File::open(path)?;
    let name = path
        .file_name()
        .and_then(|name| name.to_str())
        .unwrap_or_default();
    let mut reader = BufReader::with_capacity(BUFFER_SIZE, file);
    if name.ends_with(".tar.gz") || name.ends_with(".tgz") {
        read_archive_entry(reader, LATEST, read)?.ok_or(FormatError::MissingDumpEntry)
    } else if !require_txt_extension || name.ends_with(".txt") {
        Ok(read(&mut reader)?)
    } else {
        Err(FormatError::UnsupportedFormat(path.display().to_string()))
    }
}

fn read_archive_entry<T>(
    input: impl Read,
    name: &str,
    read: impl FnOnce(&mut dyn BufRead) -> io::Result<T>,
) -> io::Result<Option<T>> {
    let mut archive = Archive::new(GzDecoder::new(input));
    for entry in archive.entries()? {
        let entry = entry?;
        if entry.path()?.ends_with(name) {
            return read(&mut BufReader::with_capacity(BUFFER_SIZE, entry)).map(Some);
        }
    }
    Ok(None)
}

pub struct DumpRow<'a> {
    pub name: &'a str,
    pub related: &'a str,
    pub data: &'a str,
}

/// Visit trimmed psql dump rows in source order. Return false from the visitor
/// to stop reading. Empty glyph data is passed through for the caller to handle.
pub fn visit_dump_rows(
    mut reader: impl BufRead,
    mut visit: impl FnMut(DumpRow<'_>) -> bool,
) -> io::Result<()> {
    let mut line = String::with_capacity(1024);
    while reader.read_line(&mut line)? != 0 {
        let mut fields = line
            .trim_start_matches('\u{feff}')
            .splitn(3, '|')
            .map(str::trim);
        if let (Some(name), Some(related), Some(data)) =
            (fields.next(), fields.next(), fields.next())
            && !name.is_empty()
            && (name, related, data) != ("name", "related", "data")
            && !visit(DumpRow {
                name,
                related,
                data,
            })
        {
            break;
        }
        line.clear();
    }
    Ok(())
}

/// Stream-parse the latest definitions into the KAGE renderer's store.
pub fn load_dump_reader<R: Read>(reader: BufReader<R>) -> Result<MemoryGlyphStore, FormatError> {
    Ok(collect_store(reader)?)
}

fn collect_store(reader: impl BufRead) -> io::Result<MemoryGlyphStore> {
    let mut store = MemoryGlyphStore::with_capacity(2_200_000, 160 * 1024 * 1024);
    visit_dump_rows(reader, |row| {
        store.insert(row.name.to_string(), row.data);
        true
    })?;
    Ok(store)
}

/// Retrieve exact revisions by unescaped names such as `u3687-jv@2`.
/// When the archive has no history member, the selection is empty.
pub fn load_dump_history(
    path: &Path,
    needed: BTreeSet<String>,
) -> Result<HashMap<String, String>, FormatError> {
    if needed.is_empty() {
        return Ok(HashMap::new());
    }
    let reader = BufReader::with_capacity(BUFFER_SIZE, File::open(path)?);
    Ok(read_dump_history(reader, needed)?)
}

fn read_dump_history(
    reader: impl Read,
    needed: BTreeSet<String>,
) -> io::Result<HashMap<String, String>> {
    let mut escaped: HashMap<_, _> = needed
        .into_iter()
        .map(|name| (name.replace('@', "\\@"), name))
        .collect();
    let mut history = HashMap::new();
    read_archive_entry(reader, HISTORY, |rows| {
        visit_dump_rows(rows, |row| {
            if let Some(name) = escaped.remove(row.name) {
                history.insert(name, row.data.to_string());
            }
            !escaped.is_empty()
        })
    })?;
    Ok(history)
}

#[cfg(test)]
mod tests {
    use super::*;
    use flate2::{Compression, write::GzEncoder};

    #[test]
    fn history_selects_only_requested_revisions_from_the_history_member() {
        let mut archive = tar::Builder::new(GzEncoder::new(Vec::new(), Compression::fast()));
        for (name, contents) in [
            (LATEST, b"u3687-jv | u3687 | latest\n".as_slice()),
            (
                HISTORY,
                b"name | related | data\n----+----+----\nu3687-jv\\@1 | u3687 | original\nu3687-jv\\@2 | u3013 | 99:0:0:0:0:200:200:u3687-k@3\nx\\@2 | u3013 | unrelated\n",
            ),
        ] {
            let mut header = tar::Header::new_gnu();
            header.set_mode(0o644);
            header.set_size(contents.len() as u64);
            header.set_cksum();
            archive.append_data(&mut header, name, contents).unwrap();
        }
        let bytes = archive.into_inner().unwrap().finish().unwrap();
        let history = read_dump_history(
            bytes.as_slice(),
            BTreeSet::from(["u3687-jv@2".to_string(), "missing@1".to_string()]),
        )
        .unwrap();
        assert_eq!(
            history,
            HashMap::from([("u3687-jv@2".into(), "99:0:0:0:0:200:200:u3687-k@3".into())])
        );
    }
}
