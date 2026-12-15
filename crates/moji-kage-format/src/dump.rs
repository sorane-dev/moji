use std::borrow::Cow;
use std::collections::{BTreeSet, HashMap, HashSet};
use std::fs::File;
use std::io::{self, BufRead, BufReader, Read};
use std::path::{Path, PathBuf};

use flate2::read::GzDecoder;
use tar::Archive;

use crate::FormatError;
use crate::expand::MemoryGlyphStore;

const BUFFER_SIZE: usize = 256 * 1024;
const LATEST: &str = "dump_newest_only.txt";
const HISTORY: &str = "dump_all_versions.txt";
const MAX_HISTORY_PASSES: usize = 16;

/// Load an uncompressed .txt dump or the latest definitions from a .tar.gz.
pub fn load_dump_file(path: &Path) -> Result<MemoryGlyphStore, FormatError> {
    read_latest(path, true, |reader| collect_store(reader))
}

/// Load the latest definitions and transitively populate any `@N` historical component
/// revisions referenced by loaded glyphs from `dump_all_versions.txt` (inside `.tar.gz`/`.tgz`
/// or as a sibling file / archive alongside `dump_newest_only.txt`).
pub fn load_dump_with_history(path: &Path) -> Result<MemoryGlyphStore, FormatError> {
    let name = path
        .file_name()
        .and_then(|name| name.to_str())
        .unwrap_or_default();
    if name.ends_with(".tar.gz") || name.ends_with(".tgz") {
        load_archive_with_history(path)
    } else if name.ends_with(".txt") {
        let mut store = load_dump_file(path)?;
        let _ = populate_dump_history(&mut store, path)?;
        Ok(store)
    } else {
        Err(FormatError::UnsupportedFormat(path.display().to_string()))
    }
}

/// Transitively populate exact `@N` historical component revisions needed by glyphs in `store`
/// using `dump_all_versions.txt` from `path` (if `.tar.gz`/`.tgz`) or a sibling
/// `dump_all_versions.txt` / `dump.tar.gz` / `dump.tgz` alongside `dump_newest_only.txt`.
pub fn populate_dump_history(
    store: &mut MemoryGlyphStore,
    path: &Path,
) -> Result<usize, FormatError> {
    let Some(source) = find_history_source(path) else {
        return Ok(0);
    };
    let (mut pending, mut seen_ever) = collect_initial_versioned_refs(store);
    if pending.is_empty() {
        return Ok(0);
    }
    resolve_history_passes(store, &source, &mut pending, &mut seen_ever, 0)
}

/// Transitively populate specific `@N` historical component revisions (for example,
/// explicit substitution targets required by a [`crate::subst::PartSubstitutionConfig`])
/// using `dump_all_versions.txt` or `dump.tar.gz` alongside `path`.
pub fn populate_dump_history_for_refs(
    store: &mut MemoryGlyphStore,
    path: &Path,
    extra_refs: impl IntoIterator<Item = String>,
) -> Result<usize, FormatError> {
    let Some(source) = find_history_source(path) else {
        return Ok(0);
    };
    let mut pending = HashMap::new();
    let mut seen_ever = HashSet::new();
    for raw_ref in extra_refs {
        let trimmed = raw_ref.trim();
        if crate::subst::parse_glyph_ref(trimmed).1.is_some()
            && !store.contains_exact(trimmed)
            && seen_ever.insert(trimmed.to_string())
        {
            pending.insert(trimmed.replace('@', "\\@"), trimmed.to_string());
        }
    }
    if pending.is_empty() {
        return Ok(0);
    }
    resolve_history_passes(store, &source, &mut pending, &mut seen_ever, 0)
}

enum HistorySource {
    Archive(PathBuf),
    PlainFile(PathBuf),
}

fn find_history_source(path: &Path) -> Option<HistorySource> {
    let file_name = path
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or_default();
    if file_name.ends_with(".tar.gz") || file_name.ends_with(".tgz") {
        return Some(HistorySource::Archive(path.to_path_buf()));
    }
    if file_name == LATEST
        && let Some(parent) = path.parent()
    {
        let sibling_txt = parent.join(HISTORY);
        if sibling_txt.is_file() {
            return Some(HistorySource::PlainFile(sibling_txt));
        }
        for archive_name in ["dump.tar.gz", "dump.tgz"] {
            let sibling_tar = parent.join(archive_name);
            if sibling_tar.is_file() {
                return Some(HistorySource::Archive(sibling_tar));
            }
        }
    }
    None
}

fn load_archive_with_history(path: &Path) -> Result<MemoryGlyphStore, FormatError> {
    let file = File::open(path)?;
    let reader = BufReader::with_capacity(BUFFER_SIZE, file);
    let mut archive = Archive::new(GzDecoder::new(reader));

    let mut store: Option<MemoryGlyphStore> = None;
    let mut pending = HashMap::new();
    let mut seen_ever = HashSet::new();
    let mut newly_discovered = HashSet::new();
    let mut saw_history_entry = false;
    let mut passes_done = 0usize;

    for entry in archive.entries()? {
        let entry = entry?;
        let (is_latest, is_history) = {
            let entry_path = entry.path()?;
            (entry_path.ends_with(LATEST), entry_path.ends_with(HISTORY))
        };
        if is_latest && store.is_none() {
            let s = collect_store(BufReader::with_capacity(BUFFER_SIZE, entry))?;
            (pending, seen_ever) = collect_initial_versioned_refs(&s);
            store = Some(s);
        } else if is_history {
            saw_history_entry = true;
            if let Some(ref mut s) = store {
                if !pending.is_empty() {
                    scan_history_pass(
                        &mut BufReader::with_capacity(BUFFER_SIZE, entry),
                        s,
                        &mut pending,
                        &mut seen_ever,
                        &mut newly_discovered,
                    )?;
                    pending.retain(|k, _| newly_discovered.contains(k));
                    newly_discovered.clear();
                    passes_done = 1;
                }
                break;
            }
        }
    }

    let mut store = store.ok_or(FormatError::MissingDumpEntry)?;
    if saw_history_entry && !pending.is_empty() {
        let source = HistorySource::Archive(path.to_path_buf());
        let _ = resolve_history_passes(
            &mut store,
            &source,
            &mut pending,
            &mut seen_ever,
            passes_done,
        )?;
    }
    Ok(store)
}

fn resolve_history_passes(
    store: &mut MemoryGlyphStore,
    source: &HistorySource,
    pending: &mut HashMap<String, String>,
    seen_ever: &mut HashSet<String>,
    start_pass: usize,
) -> Result<usize, FormatError> {
    let mut newly_discovered = HashSet::new();
    let mut total_loaded = 0usize;
    for _pass in start_pass..MAX_HISTORY_PASSES {
        if pending.is_empty() {
            break;
        }
        newly_discovered.clear();
        let loaded_opt = match source {
            HistorySource::Archive(archive_path) => {
                let reader = BufReader::with_capacity(BUFFER_SIZE, File::open(archive_path)?);
                read_archive_entry(reader, HISTORY, |rows| {
                    scan_history_pass(rows, store, pending, seen_ever, &mut newly_discovered)
                })?
            }
            HistorySource::PlainFile(history_path) => {
                let mut reader = BufReader::with_capacity(BUFFER_SIZE, File::open(history_path)?);
                Some(scan_history_pass(
                    &mut reader,
                    store,
                    pending,
                    seen_ever,
                    &mut newly_discovered,
                )?)
            }
        };
        let Some(loaded) = loaded_opt else {
            break;
        };
        total_loaded += loaded;
        pending.retain(|k, _| newly_discovered.contains(k));
    }
    Ok(total_loaded)
}

fn visit_versioned_refs(kage: &str, mut f: impl FnMut(&str)) {
    if !kage.as_bytes().contains(&b'@') {
        return;
    }
    for raw_seg in kage.split('$') {
        let seg = raw_seg.trim();
        if !seg.as_bytes().contains(&b'@') {
            continue;
        }
        let mut cols = seg.split(':');
        let Some(kind_col) = cols.next() else {
            continue;
        };
        if kind_col.trim().parse::<i32>() != Ok(99) {
            continue;
        }
        if let Some(name_col) = cols.nth(6) {
            let name = name_col.trim();
            if !name.is_empty() && name.as_bytes().contains(&b'@') {
                f(name);
            }
        }
    }
}

fn collect_initial_versioned_refs(
    store: &MemoryGlyphStore,
) -> (HashMap<String, String>, HashSet<String>) {
    let mut pending = HashMap::new();
    let mut seen_ever = HashSet::new();
    for (_glyph_name, kage) in store.iter() {
        visit_versioned_refs(kage, |vref| {
            if !store.contains_exact(vref) && seen_ever.insert(vref.to_string()) {
                pending.insert(vref.replace('@', "\\@"), vref.to_string());
            }
        });
    }
    (pending, seen_ever)
}

fn scan_history_pass(
    reader: &mut dyn BufRead,
    store: &mut MemoryGlyphStore,
    pending: &mut HashMap<String, String>,
    seen_ever: &mut HashSet<String>,
    newly_discovered: &mut HashSet<String>,
) -> io::Result<usize> {
    let mut buf = Vec::with_capacity(2048);
    let mut loaded = 0usize;
    while reader.read_until(b'\n', &mut buf)? != 0 {
        if let Some(pipe1) = buf.iter().position(|&b| b == b'|') {
            let raw_name = &buf[..pipe1];
            if raw_name.contains(&b'@')
                && let Ok(name_str) = std::str::from_utf8(raw_name)
            {
                let name = name_str.trim_start_matches('\u{feff}').trim();
                let matched_key = if pending.contains_key(name) {
                    Some(Cow::Borrowed(name))
                } else if !name.contains("\\@") {
                    let esc = name.replace('@', "\\@");
                    pending.contains_key(&esc).then_some(Cow::Owned(esc))
                } else {
                    None
                };
                if let Some(key) = matched_key
                    && let Some(rel_pipe2) = buf[pipe1 + 1..].iter().position(|&b| b == b'|')
                    && let Ok(rest_str) = std::str::from_utf8(&buf[pipe1 + 1..])
                {
                    let related = rest_str[..rel_pipe2].trim();
                    let data = rest_str[rel_pipe2 + 1..].trim();
                    if !name.is_empty()
                        && (name, related, data) != ("name", "related", "data")
                        && let Some(orig_name) = pending.remove(key.as_ref())
                    {
                        newly_discovered.remove(key.as_ref());
                        store.insert(orig_name, data);
                        loaded += 1;
                        visit_versioned_refs(data, |sub_ref| {
                            if !store.contains_exact(sub_ref)
                                && seen_ever.insert(sub_ref.to_string())
                            {
                                let esc = sub_ref.replace('@', "\\@");
                                newly_discovered.insert(esc.clone());
                                pending.insert(esc, sub_ref.to_string());
                            }
                        });
                        if pending.is_empty() {
                            break;
                        }
                    }
                }
            }
        }
        buf.clear();
    }
    Ok(loaded)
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
    let mut store = MemoryGlyphStore::with_capacity(2_300_000, 175 * 1024 * 1024);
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
    use crate::expand::{GlyphStore, expand_glyph};
    use flate2::{Compression, write::GzEncoder};

    fn build_tar_gz(entries: &[(&str, &[u8])]) -> Vec<u8> {
        let mut archive = tar::Builder::new(GzEncoder::new(Vec::new(), Compression::fast()));
        for (name, contents) in entries {
            let mut header = tar::Header::new_gnu();
            header.set_mode(0o644);
            header.set_size(contents.len() as u64);
            header.set_cksum();
            archive.append_data(&mut header, name, *contents).unwrap();
        }
        archive.into_inner().unwrap().finish().unwrap()
    }

    struct TempDirGuard(PathBuf);

    impl TempDirGuard {
        fn new(prefix: &str) -> Self {
            static SEQ: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
            let id = SEQ.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
            let dir =
                std::env::temp_dir().join(format!("moji_{prefix}_{}_{}", std::process::id(), id));
            std::fs::create_dir_all(&dir).unwrap();
            Self(dir)
        }
    }

    impl Drop for TempDirGuard {
        fn drop(&mut self) {
            let _ = std::fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn history_selects_only_requested_revisions_from_the_history_member() {
        let bytes = build_tar_gz(&[
            (LATEST, b"u3687-jv | u3687 | latest\n"),
            (
                HISTORY,
                b"name | related | data\n----+----+----\nu3687-jv\\@1 | u3687 | original\nu3687-jv\\@2 | u3013 | 99:0:0:0:0:200:200:u3687-k@3\nx\\@2 | u3013 | unrelated\n",
            ),
        ]);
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

    #[test]
    fn load_dump_with_history_resolves_transitive_revisions_from_archive() {
        let latest_data = concat!(
            "u9b31-j | u9b31 | 99:0:0:0:0:200:200:comp_b@3$99:0:0:0:0:200:200:deleted_comp@2$99:0:0:0:0:200:200:missing@9\n",
            "comp_b | u3013 | 1:0:0:0:0:200:200\n",
            "comp_a | u3013 | 1:0:0:10:10:190:190\n",
            "comp_c | u3013 | 1:0:0:20:20:180:180\n",
        );
        let history_data = concat!(
            "name | related | data\n",
            "-----+---------+-----\n",
            "comp_a\\@1 | u3013 | 1:0:0:11:22:33:44\n",
            "comp_b\\@3 | u3013 | 99:0:0:0:0:200:200:comp_a@1$99:0:0:0:0:200:200:comp_c@2\n",
            "comp_c\\@2 | u3013 | 1:0:0:55:66:77:88\n",
            "deleted_comp\\@2 | u3013 | 1:0:0:99:88:77:66\n",
            "unused\\@4 | u3013 | 1:0:0:1:1:2:2\n",
        );

        let dir = TempDirGuard::new("hist_archive");
        for (order_name, entries) in [
            (
                "latest_first.tar.gz",
                vec![
                    (LATEST, latest_data.as_bytes()),
                    (HISTORY, history_data.as_bytes()),
                ],
            ),
            (
                "history_first.tar.gz",
                vec![
                    (HISTORY, history_data.as_bytes()),
                    (LATEST, latest_data.as_bytes()),
                ],
            ),
        ] {
            let tar_path = dir.0.join(order_name);
            std::fs::write(&tar_path, build_tar_gz(&entries)).unwrap();

            // load_dump_file must continue loading ONLY latest definitions
            let latest_only = load_dump_file(&tar_path).unwrap();
            assert!(!latest_only.contains_exact("comp_b@3"));
            assert!(!latest_only.contains_exact("comp_a@1"));
            assert_eq!(latest_only.len(), 4);

            // load_dump_with_history resolves backward & forward transitive @N + deleted bases
            let full = load_dump_with_history(&tar_path).unwrap();
            assert!(full.contains_exact("comp_b@3"));
            assert!(full.contains_exact("comp_a@1"));
            assert!(full.contains_exact("comp_c@2"));
            assert!(full.contains_exact("deleted_comp@2"));
            assert!(!full.contains_exact("unused@4"));

            let expanded = expand_glyph(&full, "u9b31-j", 8);
            assert_eq!(expanded.strokes.len(), 3);
            assert_eq!(expanded.missing_refs, vec!["missing@9"]);
            assert_eq!(full.get("comp_a@1"), Some("1:0:0:11:22:33:44"));
        }
    }

    #[test]
    fn load_dump_with_history_discovers_sibling_history_for_plain_newest_txt() {
        let latest_data = concat!(
            "root | u3013 | 99:0:0:0:0:200:200:comp@2\n",
            "comp | u3013 | 1:0:0:0:0:200:200\n",
        );
        let history_data = concat!(
            "comp\\@2 | u3013 | 99:0:0:0:0:200:200:sub@1\n",
            "sub\\@1 | u3013 | 1:0:0:12:34:56:78\n",
        );

        // 1. Sibling dump_all_versions.txt
        let dir1 = TempDirGuard::new("sib_txt");
        let newest1 = dir1.0.join(LATEST);
        std::fs::write(&newest1, latest_data).unwrap();
        std::fs::write(dir1.0.join(HISTORY), history_data).unwrap();
        let store1 = load_dump_with_history(&newest1).unwrap();
        assert_eq!(store1.get("sub@1"), Some("1:0:0:12:34:56:78"));

        // 2. Sibling dump.tar.gz
        let dir2 = TempDirGuard::new("sib_tar");
        let newest2 = dir2.0.join(LATEST);
        std::fs::write(&newest2, latest_data).unwrap();
        std::fs::write(
            dir2.0.join("dump.tar.gz"),
            build_tar_gz(&[
                (LATEST, latest_data.as_bytes()),
                (HISTORY, history_data.as_bytes()),
            ]),
        )
        .unwrap();
        let store2 = load_dump_with_history(&newest2).unwrap();
        assert_eq!(store2.get("sub@1"), Some("1:0:0:12:34:56:78"));

        // 3. Standalone dump_newest_only.txt (no sibling) loads without error
        let dir3 = TempDirGuard::new("standalone_txt");
        let newest3 = dir3.0.join(LATEST);
        std::fs::write(&newest3, latest_data).unwrap();
        let store3 = load_dump_with_history(&newest3).unwrap();
        assert!(!store3.contains_exact("comp@2"));
        assert_eq!(store3.get("comp@2"), Some("1:0:0:0:0:200:200"));
    }

    #[test]
    fn populate_dump_history_for_refs_loads_unreferenced_targets_and_transitive_deps() {
        let latest_data = concat!(
            "parent | u3013 | 99:0:0:0:0:200:200:rad\n",
            "rad | u3013 | 1:0:0:20:20:180:20\n",
        );
        let history_data = concat!(
            "rad\\@4 | u3013 | 99:0:0:0:0:200:200:sub@2\n",
            "sub\\@2 | u3013 | 1:0:0:30:90:170:90\n",
        );

        let dir = TempDirGuard::new("extra_hist_refs");
        let newest = dir.0.join(LATEST);
        std::fs::write(&newest, latest_data).unwrap();
        std::fs::write(dir.0.join(HISTORY), history_data).unwrap();

        let mut store = load_dump_with_history(&newest).unwrap();
        // Neither rad@4 nor sub@2 was referenced by dump_newest_only.txt
        assert!(!store.contains_exact("rad@4"));
        assert!(!store.contains_exact("sub@2"));

        let loaded =
            populate_dump_history_for_refs(&mut store, &newest, vec!["rad@4".into()]).unwrap();
        assert_eq!(loaded, 2);
        assert_eq!(store.get_exact("rad@4"), Some("99:0:0:0:0:200:200:sub@2"));
        assert_eq!(store.get_exact("sub@2"), Some("1:0:0:30:90:170:90"));
    }
}
