use moji_glyph_io::{GlyphWikiDataset, ScriptHint, is_non_empty_kage};
use moji_kage_ai::{GlyphCategory, GlyphIndex, classify_glyphwiki_name};
use std::collections::HashSet;

fn base(name: &str) -> &str {
    if name.starts_with('u') {
        name.split('-').next().unwrap_or(name)
    } else {
        name
    }
}

// A halfwidth or -var glyph can carry a different related code than its base.
// Reserve both keys so neither path can reintroduce the same glyph.
fn families<'a>(gw: &'a GlyphWikiDataset, name: &'a str) -> impl Iterator<Item = &'a str> {
    let related = gw.related_of(name);
    std::iter::once(base(name))
        .chain((related != "u3013" && related.starts_with('u')).then(|| base(related)))
}

type Sample = (String, String, ScriptHint, bool);

#[derive(Default)]
pub struct Holdout {
    families: HashSet<String>,
    definitions: HashSet<String>,
    samples: Vec<Sample>,
}

impl Holdout {
    /// Select from the original dump before inspecting the index or merging review data.
    pub fn select(gw: &GlyphWikiDataset, count: usize) -> Self {
        let mut result = Self::default();
        let mut kanji = Vec::new();
        let mut kana = Vec::new();
        let mut warped = Vec::new();
        for name in &gw.names {
            if kanji.len() == count && kana.len() == count && warped.len() == count {
                break;
            }
            let Some((category, _)) = classify_glyphwiki_name(name) else {
                continue;
            };
            let (group, hint, warp) = match category {
                GlyphCategory::WholeKanji | GlyphCategory::GjExisting if kanji.len() < count => {
                    (&mut kanji, ScriptHint::Kanji, false)
                }
                GlyphCategory::Kana | GlyphCategory::Hentaigana if kana.len() < count => {
                    (&mut kana, ScriptHint::Kana, false)
                }
                GlyphCategory::Kana | GlyphCategory::Hentaigana if warped.len() < count => {
                    (&mut warped, ScriptHint::Kuzushiji, true)
                }
                _ => continue,
            };
            let Some(raw) = gw.lookup(name) else { continue };
            if !is_non_empty_kage(raw)
                || result.includes(gw, name, raw)
                || !gw.resolves_non_empty(name)
            {
                continue;
            }
            result
                .families
                .extend(families(gw, name).map(str::to_owned));
            result.definitions.insert(raw.to_owned());
            let id = if warp {
                format!("{name}-kuzushiji")
            } else {
                name.clone()
            };
            group.push((id, raw.to_string(), hint, warp));
        }
        kanji.extend(kana);
        kanji.extend(warped);
        result.samples = kanji;
        result
    }

    fn includes(&self, gw: &GlyphWikiDataset, name: &str, kage: &str) -> bool {
        families(gw, name).any(|key| self.families.contains(key)) || self.definitions.contains(kage)
    }

    pub fn reserve(self, gw: &GlyphWikiDataset, index: &mut GlyphIndex) -> Vec<Sample> {
        index
            .entries
            .retain(|e| !self.includes(gw, &e.name, &e.kage));
        self.samples
    }

    pub fn exclude_training(&self, gw: &mut GlyphWikiDataset, priority: &mut Vec<String>) {
        let mut names = std::mem::take(&mut gw.names);
        let keep = |name: &String| !self.includes(gw, name, gw.lookup(name).unwrap_or_default());
        names.retain(keep);
        priority.retain(keep);
        gw.names = names;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_glyph_io::parse_glyphwiki_reader;

    #[test]
    fn exclude_warp_seeds_variants_and_exact_duplicates() {
        let dump = b"name | related | data
----+----+----
u3042 | u3042 | 1:0:0:25:40:175:40
u3042-j | u3049 | 1:0:0:25:45:175:45
u3048 | u3042 | 1:0:0:25:55:175:55
u3043 | u3043 | 1:0:0:25:70:175:70
u3044 | u3044 | 1:0:0:25:70:175:70
u3045 | u3045 | 1:0:0:25:100:175:100
";
        let mut gw = parse_glyphwiki_reader(dump.as_slice()).unwrap();
        let mut index = GlyphIndex::build_from_dataset(&gw, None, false);
        assert_eq!(index.entries.len(), 6);
        let training = Holdout::select(&gw, 1);
        let selected = Holdout::select(&gw, 1).reserve(&gw, &mut index);
        let mut priority = gw.names.clone();
        training.exclude_training(&mut gw, &mut priority);
        assert_eq!(priority, ["u3045"]);
        assert_eq!(gw.names, priority);
        assert_eq!(selected.len(), 2);
        assert!(selected[1].3);
        assert_eq!(index.entries.len(), 1);
        assert_eq!(index.entries[0].name, "u3045");
    }
}
