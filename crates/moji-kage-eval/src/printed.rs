//! Match a reference volume to a finished TTF or CFF. Never assume that
//! glyph IDs survive subsetting, that names survive CFF, or that the base
//! character can be substituted for a missing variation sequence.
use crate::{EvalError, RefFont, corpus::SourceSet};
use kurbo::BezPath;
use skrifa::GlyphId;
use std::collections::{HashMap, hash_map::Entry};

struct Volume {
    font: RefFont,
    mapping: HashMap<GlyphId, Option<GlyphId>>,
}
fn remember(map: &mut HashMap<GlyphId, Option<GlyphId>>, from: GlyphId, to: Option<GlyphId>) {
    match map.entry(from) {
        Entry::Vacant(e) => {
            e.insert(to);
        }
        Entry::Occupied(mut e) if e.get() != &to => {
            e.insert(None);
        }
        _ => {}
    }
}
impl Volume {
    fn new(reference: &RefFont, font: RefFont) -> Self {
        let mut mapping = HashMap::new();
        for (cp, id) in reference.codepoint_mappings() {
            remember(&mut mapping, id, font.glyph_id_by_char(cp));
        }
        for (base, seq) in reference.ivs_entries() {
            for &(vs, id) in seq {
                let actual = font
                    .ivs_entries()
                    .get(base)
                    .and_then(|l| l.iter().find(|p| p.0 == vs))
                    .map(|p| p.1);
                remember(&mut mapping, id, actual);
            }
        }
        Self { font, mapping }
    }
    fn get(&self, gid: GlyphId) -> Result<BezPath, EvalError> {
        let actual = self.mapping.get(&gid).copied().flatten().ok_or_else(|| {
            EvalError::FontRead(format!(
                "missing or inconsistent base/IVS mappings for reference gid {}",
                gid.to_u32()
            ))
        })?;
        let path = self.font.extract_kage_outline(actual)?;
        if path.is_empty() {
            return Err(EvalError::FontRead(format!(
                "empty test glyph for reference gid {}",
                gid.to_u32()
            )));
        }
        Ok(path)
    }
}

/// Built Mincho volumes indexed by reference glyph ID. Consumed by the
/// multi-size audit, pair test and contact sheets, not the KAGE renderer.
pub struct Compiled {
    mj: Volume,
    gj: Option<Volume>,
}
impl Compiled {
    pub fn new(mj: (&RefFont, RefFont), gj: Option<(&RefFont, RefFont)>) -> Self {
        Self {
            mj: Volume::new(mj.0, mj.1),
            gj: gj.map(|(r, f)| Volume::new(r, f)),
        }
    }
    pub(crate) fn path(&self, src: SourceSet, gid: GlyphId) -> Result<BezPath, EvalError> {
        match src {
            SourceSet::Ipamj => self.mj.get(gid),
            SourceSet::Acgjm => self
                .gj
                .as_ref()
                .ok_or_else(|| EvalError::FontRead("missing GJ volume".to_string()))?
                .get(gid),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn aliases_must_all_reach_the_same_output() {
        let a = GlyphId::new(41);
        let x = Some(GlyphId::new(7));
        let y = Some(GlyphId::new(8));
        for (arr, result) in [
            ([x, x, x], x),
            ([x, None, x], None),
            ([None, x, x], None),
            ([x, y, x], None),
        ] {
            let mut map = HashMap::new();
            for to in arr {
                remember(&mut map, a, to);
            }
            assert_eq!(map[&a], result);
        }
    }
}
