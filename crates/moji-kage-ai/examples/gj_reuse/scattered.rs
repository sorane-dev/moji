//! Ordered subsequences of explicit KAGE strokes. A gap can contain an
//! untouched reference. Never cross a transform, including a marker.
use super::{
    Hit, Index, KageEntry, KageGlyph, Key, MemoryGlyphStore, Pattern, Point, key, placement,
};
use std::collections::HashMap;

const MAX_SKIPS: usize = 8;

#[derive(Default)]
pub(super) struct Trie<'a> {
    children: HashMap<Key, Trie<'a>>,
    patterns: &'a [Pattern],
}

impl<'a> Trie<'a> {
    pub(super) fn new(index: &'a Index) -> Self {
        let mut root = Self::default();
        for (keys, patterns) in index {
            let mut node = &mut root;
            for k in keys {
                node = node.children.entry(*k).or_default();
            }
            node.patterns = patterns;
        }
        root
    }

    pub(super) fn find(&self, g: &KageGlyph, stretch: Option<&MemoryGlyphStore>) -> Vec<Hit> {
        let mut search = Search::default();
        self.visit(&g.entries, &mut search, stretch);
        search.hits.sort_by(|a, b| {
            a.rms
                .total_cmp(&b.rms)
                .then(b.count.cmp(&a.count))
                .then(a.indices.cmp(&b.indices))
        });
        search.hits
    }

    fn visit(
        &self,
        entries: &[KageEntry],
        search: &mut Search,
        stretch: Option<&MemoryGlyphStore>,
    ) {
        // On deeper calls the total number skipped, not the size of any
        // individual gap, bounds the search. The trie caps depth at 12.
        let next = search.indices.last().map_or(0, |&i| i + 1);
        let end = search.indices.first().map_or(entries.len(), |&i| {
            entries.len().min(i + search.indices.len() + MAX_SKIPS + 1)
        });
        for (i, entry) in entries.iter().enumerate().take(end).skip(next) {
            let stroke = match entry {
                KageEntry::Transform(_) if next != 0 => break,
                KageEntry::Stroke(s) => s,
                _ => continue,
            };
            let Some(node) = self.children.get(&key(stroke)) else {
                continue;
            };
            let len = search.points.len();
            search.points.extend_from_slice(&stroke.points);
            search.indices.push(i);
            for pattern in node.patterns {
                if let Some((c, rms)) = placement(pattern, &search.points, stretch) {
                    search.hits.push(Hit {
                        first: search.indices[0],
                        count: search.indices.len(),
                        indices: search.indices.clone(),
                        c,
                        rms,
                    });
                }
            }
            if !node.children.is_empty() {
                node.visit(entries, search, stretch);
            }
            search.indices.pop();
            search.points.truncate(len);
        }
    }
}

#[derive(Default)]
struct Search {
    indices: Vec<usize>,
    points: Vec<Point>,
    hits: Vec<Hit>,
}
