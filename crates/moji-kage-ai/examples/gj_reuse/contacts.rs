//! Infer contact between top-level entries before consulting the template index.
//! Use the whole glyph for styling but keep each stroke's ink separate.
use super::{
    KageEntry, KageGlyph, MemoryGlyphStore, StyleParams, Value, json, rasterize_rendered_strokes,
    render_doc_glyph,
};

const SIDE: usize = 128;
type Mask = [u128; SIDE];

fn masks(g: &KageGlyph, store: &MemoryGlyphStore, style: StyleParams) -> Vec<Mask> {
    let mut entries = vec![[0; SIDE]; g.entries.len()];
    for s in render_doc_glyph(g, store, style).strokes {
        let mask = &mut entries[s.source_entry_idx];
        let alpha = rasterize_rendered_strokes(std::slice::from_ref(&s), SIDE as u32);
        for (row, values) in mask.iter_mut().zip(alpha.chunks_exact(SIDE)) {
            for (x, &v) in values.iter().enumerate() {
                if v >= 0.4 {
                    *row |= 1u128 << x;
                }
            }
        }
    }
    entries
}

fn bounds(rows: &Mask) -> Option<[usize; 4]> {
    let columns = rows.iter().fold(0u128, |acc, bits| acc | bits);
    let top = rows.iter().position(|&bits| bits != 0)?;
    let bottom = rows.iter().rposition(|&bits| bits != 0)?;
    Some([
        columns.trailing_zeros() as usize,
        top,
        SIDE - 1 - columns.leading_zeros() as usize,
        bottom,
    ])
}

fn intersection(a: &Mask, b: &Mask) -> u32 {
    a.iter().zip(b).map(|(x, y)| (x & y).count_ones()).sum()
}

pub(super) fn graph(id: &str, g: &KageGlyph, store: &MemoryGlyphStore) -> Value {
    let mincho = masks(g, store, StyleParams::mincho());
    let gothic = masks(g, store, StyleParams::gothic());
    let mut edges = Vec::new();
    let mut strokes = Vec::new();
    for (i, entry) in g.entries.iter().enumerate() {
        if matches!(entry, KageEntry::Stroke(_)) {
            strokes.push(i);
        }
        for j in 0..i {
            let m = intersection(&mincho[j], &mincho[i]);
            let k = intersection(&gothic[j], &gothic[i]);
            if m > 0 || k > 0 {
                edges.push([j, i, m as usize, k as usize]);
            }
        }
    }
    let boxes: Vec<_> = mincho
        .iter()
        .zip(&gothic)
        .map(|(a, b)| [bounds(a), bounds(b)])
        .collect();
    json!({"id":id,"strokes":strokes,"edges":edges,"boxes":boxes})
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_format::doc::parse_kage_doc;

    #[test]
    fn blank_and_edge_pixels() {
        let mut rows = [0; SIDE];
        assert_eq!(bounds(&rows), None);
        rows[3] = 1;
        rows[120] = 1u128 << 127;
        assert_eq!(bounds(&rows), Some([0, 3, 127, 120]));
        assert_eq!(intersection(&rows, &rows), 2);
    }

    #[test]
    fn group_siblings_by_source_but_keep_reference_out_of_search() {
        let mut store = MemoryGlyphStore::new();
        store.insert("pair", "1:0:0:45:20:45:180$1:0:0:145:20:145:180");
        let g = parse_kage_doc("1:0:0:15:80:185:80$99:0:0:0:0:200:200:pair$1:0:0:20:100:25:120")
            .unwrap();
        let data = graph("test", &g, &store);
        assert_eq!(data["strokes"], json!([0, 2]));
        let edges = data["edges"].as_array().unwrap();
        assert_eq!(edges.len(), 1);
        assert_eq!(edges[0][0], 0);
        assert_eq!(edges[0][1], 1);
        assert!(edges[0][2].as_u64().unwrap() > 0 && edges[0][3].as_u64().unwrap() > 0);
    }
}
