//! Extract observed component placements. scripts/build_part_usage.py indexes the result.
use moji_glyph_io::load_glyphwiki_dump;
use moji_kage_format::{
    GlyphStore, MemoryGlyphStore,
    doc::{KageEntry, entry_to_string, expand_doc_glyph, parse_kage_doc},
};
use rayon::prelude::*;
use std::{
    env,
    fs::File,
    io::{BufWriter, Write},
    path::PathBuf,
};

#[derive(Clone, Copy)]
struct Bounds(f64, f64, f64, f64);

impl Bounds {
    // Classify from the expanded centerlines, not from padded reference boxes.
    // A small corner piece may have two roles. Keep it out of the training pool.
    fn role(self) -> &'static str {
        let Self(l, t, r, b) = self;
        let mut found = None;
        for (matches, label) in [
            (r <= 135. && l <= 38., "left"),
            (l >= 55. && r >= 162., "right"),
            (b <= 135. && t <= 38., "top"),
            (t >= 35. && b >= 162., "bottom"),
        ] {
            if matches {
                if found.is_some() {
                    return "corner";
                }
                found = Some(label);
            }
        }
        found.unwrap_or("other")
    }
}

// Empty, opaque, single-reference aliases and truncated trees are not evidence
// for how a component is used alongside another element.
fn placements(name: &str, raw: &str, store: &MemoryGlyphStore) -> String {
    use std::fmt::Write;
    let mut text = String::new();
    if !raw.contains('$') || !raw.contains("99:") {
        return text;
    }
    let Ok(glyph) = parse_kage_doc(raw) else {
        return text;
    };
    if glyph.component_count() == 0
        || glyph
            .entries
            .iter()
            .any(|e| matches!(e, KageEntry::Transform(_)))
    {
        return text;
    }
    let expanded = expand_doc_glyph(&glyph, store, 12);
    if expanded.truncated_depth || !expanded.missing_refs.is_empty() {
        return text;
    }
    let mut boxes = vec![Bounds(f64::MAX, f64::MAX, f64::MIN, f64::MIN); glyph.entries.len()];
    for (stroke, &idx) in expanded.strokes.iter().zip(&expanded.source_entry_indices) {
        let bb = &mut boxes[idx];
        for p in stroke.all_points() {
            bb.0 = bb.0.min(p.x);
            bb.1 = bb.1.min(p.y);
            bb.2 = bb.2.max(p.x);
            bb.3 = bb.3.max(p.y);
        }
    }
    for (idx, (entry, bb)) in glyph.entries.iter().zip(boxes).enumerate() {
        if let KageEntry::Component(c) = entry
            && bb.2 > bb.0
            && bb.3 > bb.1
            && c.x2 > c.x1
            && c.y2 > c.y1
        {
            writeln!(
                text,
                "{name}\t{idx}\t{}\t{}\t{}\t{:.1}\t{:.1}\t{:.1}\t{:.1}",
                c.name,
                bb.role(),
                entry_to_string(entry),
                bb.0,
                bb.1,
                bb.2,
                bb.3
            )
            .unwrap();
        }
    }
    text
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut args = env::args_os().skip(1).map(PathBuf::from);
    let input = args
        .next()
        .ok_or("expected GlyphWiki dump and output directory")?;
    let out = args.next().ok_or("expected output directory")?;
    let mut data = load_glyphwiki_dump(&input)?;
    data.store.ignore_version = false;
    eprintln!(
        "{} latest, {} definitions with referenced history",
        data.names.len(),
        data.store.len()
    );
    let mut defs = BufWriter::new(File::create(out.join("definitions.tsv"))?);
    let mut names: Vec<_> = data.store.names().collect();
    names.sort_unstable();
    for name in names {
        let raw = data.store.get(name).unwrap();
        let related = data.related_of(name.split('@').next().unwrap());
        if [name, related, raw]
            .iter()
            .any(|s| s.contains(['\t', '\n', '\r']))
        {
            return Err("unsafe TSV cell".into());
        }
        writeln!(defs, "{name}\t{related}\t{raw}")?;
    }
    defs.flush()?;
    let mut uses = BufWriter::new(File::create(out.join("placements.tsv"))?);
    for batch in data.names.chunks(8192) {
        let rows: Vec<_> = batch
            .par_iter()
            .map(|n| placements(n, data.lookup(n).unwrap(), &data.store))
            .collect();
        for row in rows {
            uses.write_all(row.as_bytes())?;
        }
    }
    uses.flush()?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn padding_and_versions() {
        let mut store = MemoryGlyphStore::new();
        store.ignore_version = false;
        store.insert("a@1", "1:0:0:10:10:50:185");
        store.insert("a", "1:0:0:70:10:190:185");
        let uses = placements(
            "test",
            "99:0:0:0:0:200:200:a@1$99:0:0:0:0:200:200:a",
            &store,
        );
        assert!(uses.contains("\ta@1\tleft\t"));
        assert!(uses.contains("\ta\tright\t"));
        assert!(placements("alias", "99:0:0:0:0:200:200:a", &store).is_empty());
        assert!(
            placements(
                "unresolved",
                "99:0:0:0:0:200:200:a@2$99:0:0:0:0:200:200:a",
                &store
            )
            .is_empty()
        );
    }
}
