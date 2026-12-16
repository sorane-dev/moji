//! The original and each proposed edit are given separate temporary cmap
//! entries. Inspect both compiled paths, including coordinate rounding.
use super::{Result, Setting};
use kurbo::BezPath;
use moji_kage_engine::{
    GothicRenderOptions, RenderOptions, raster::rasterize_layers, render_gothic_strokes,
    render_strokes,
};
use moji_kage_eval::{
    RefFont,
    audit::{catalog_gothic_mask, catalog_mask},
    metrics::{compute_ious, count_enclosed_counters, enclosed_counter_boxes},
    quality::{JunctionSite, TopologyRegion, junction_sites, topology_with_regions},
    rasterize_kage_path as raster,
};
use moji_kage_font::{FontBuildOptions, FontMetrics, GlyphEntry, build_otf, build_ttf};
use moji_kage_format::{ExpandedStroke, GlyphStore, MemoryGlyphStore, expand_kage};
use serde::Serialize;
use std::cmp::Reverse;

struct Local<'a> {
    name: &'a str,
    raw: &'a str,
    parts: &'a MemoryGlyphStore,
}
impl GlyphStore for Local<'_> {
    fn get(&self, name: &str) -> Option<&str> {
        if name == self.name {
            Some(self.raw)
        } else {
            self.parts.get(name)
        }
    }
}

#[derive(Default, Serialize)]
pub(super) struct Report {
    pub warnings: Vec<String>,
    pub bridges: std::collections::BTreeMap<String, Vec<JunctionSite>>,
    pub improvements: Vec<String>,
    pub regressions: Vec<String>,
    pub worst_iou128: f64,
    pub worst_iou24: f64,
    /// In a structural review the number of small white spaces may change
    /// for several reasons. Save reference, before and after at both sizes.
    #[serde(skip_serializing_if = "std::collections::BTreeMap::is_empty")]
    pub counts: std::collections::BTreeMap<String, [[usize; 3]; 2]>,
    #[serde(skip_serializing_if = "std::collections::BTreeMap::is_empty")]
    pub small_regions: std::collections::BTreeMap<String, [Vec<[usize; 5]>; 3]>,
}

impl Report {
    pub(super) fn outcome(&self) -> &'static str {
        if !self.regressions.is_empty() {
            "regression"
        } else if self.improvements.is_empty() {
            "no_gain"
        } else if ["regular", "book", "wide"].into_iter().all(|s| {
            ["editor", "ttf", "cff"]
                .into_iter()
                .all(|m| self.improvements.contains(&format!("{s}/{m}")))
        }) {
            "consistent"
        } else {
            "conditional"
        }
    }
    pub(super) fn rank(&self) -> (usize, usize, Reverse<usize>) {
        (
            match self.outcome() {
                "consistent" => 0,
                "conditional" => 1,
                "no_gain" => 2,
                _ => 3,
            },
            self.regressions.len(),
            Reverse(self.improvements.len()),
        )
    }
}

fn compatible(a: &TopologyRegion, b: &TopologyRegion) -> bool {
    let [x, y, u, v] = a.rect;
    let [i, j, p, q] = b.rect;
    let overlap = u.min(p).saturating_sub(x.max(i)) * v.min(q).saturating_sub(y.max(j));
    a.kind == b.kind && overlap > 0 && overlap * 2 >= ((u - x) * (v - y)).max((p - i) * (q - j))
}
fn covered(a: &[TopologyRegion], b: &[TopologyRegion]) -> bool {
    fn add(
        i: usize,
        a: &[TopologyRegion],
        b: &[TopologyRegion],
        taken: &mut [Option<usize>],
        seen: &mut [bool],
    ) -> bool {
        for j in 0..a.len() {
            if seen[j] || !compatible(&a[j], &b[i]) {
                continue;
            }
            seen[j] = true;
            if taken[j].is_none_or(|previous| add(previous, a, b, taken, seen)) {
                taken[j] = Some(i);
                return true;
            }
        }
        false
    }
    let mut taken = vec![None; a.len()];
    b.len() <= a.len() && (0..b.len()).all(|i| add(i, a, b, &mut taken, &mut vec![false; a.len()]))
}

struct Quality {
    marks: Vec<TopologyRegion>,
    gaps: [usize; 2],
    bridges: Vec<JunctionSite>,
    absolute: usize,
    counters: usize,
    small: Vec<[usize; 5]>,
    iou: f64,
    iou24: f64,
}
struct Reference<'a> {
    big: &'a [u8],
    small: Vec<u8>,
    counters: usize,
}
impl Reference<'_> {
    fn measure(&self, s: &[ExpandedStroke], big: &[u8], small: &[u8]) -> Quality {
        let (d, p, _, bridges) = junction_sites(s, big, self.big);
        let absolute = count_enclosed_counters(big, 128).0;
        Quality {
            absolute,
            marks: topology_with_regions(self.big, big).1,
            gaps: [d, p],
            bridges,
            counters: absolute.abs_diff(self.counters),
            small: enclosed_counter_boxes(small, 24),
            iou: compute_ious(big, self.big).0,
            iou24: compute_ious(small, &self.small).0,
        }
    }
    fn path(&self, s: &[ExpandedStroke], p: &BezPath) -> Quality {
        self.measure(s, &raster(p, 128), &raster(p, 24))
    }
}

impl Report {
    fn compare(&mut self, label: String, baseline: &Quality, cand: &Quality) {
        let diff = cand.iou - baseline.iou;
        let small = cand.iou24 - baseline.iou24;
        self.worst_iou128 = self.worst_iou128.min(diff);
        self.worst_iou24 = self.worst_iou24.min(small);
        if !baseline.marks.is_empty() || baseline.gaps != [0, 0] {
            self.warnings.push(label.clone());
        }
        if !covered(&baseline.marks, &cand.marks) {
            self.regressions.push(format!("{label}/topology"));
        }
        if !baseline.bridges.is_empty() {
            self.bridges.insert(label.clone(), baseline.bridges.clone());
        }
        // Moving a point changes the coordinates of its bridge. Do not let
        // a newly disconnected joint replace an old one of the same kind.
        if cand.gaps.iter().zip(baseline.gaps).any(|(&n, o)| n > o)
            || cand.bridges.iter().any(|n| {
                !baseline.bridges.iter().any(|old| {
                    let near =
                        |a: [f64; 2], b: [f64; 2]| (a[0] - b[0]).hypot(a[1] - b[1]) <= 1.50001;
                    old.declared == n.declared && near(old.start, n.start) && near(old.end, n.end)
                })
            })
        {
            self.regressions.push(format!("{label}/junction"));
        }
        if cand.counters > baseline.counters || cand.small.len() < baseline.small.len() {
            self.regressions.push(format!("{label}/counter"));
        }
        if diff < -0.005 || small < -0.025 {
            self.regressions.push(format!("{label}/iou"));
        }
        if cand.marks.len() < baseline.marks.len()
            || cand.gaps.iter().sum::<usize>() < baseline.gaps.iter().sum()
        {
            self.improvements.push(label);
        }
    }
}

fn open(font: &RefFont, index: usize) -> Result<BezPath> {
    let c = char::from_u32(0xe000 + index as u32).ok_or("cmap")?;
    let gid = font.glyph_id_by_char(c).ok_or("proof glyph missing")?;
    let outline = font.extract_kage_outline(gid)?;
    if outline.is_empty() {
        return Err("empty compiled glyph".into());
    }
    Ok(outline)
}

pub(super) fn check(
    set: &Setting,
    name: &str,
    texts: &[&str],
    reference: &[u8],
    ref_path: &BezPath,
    proof_files: &mut std::collections::BTreeMap<String, String>,
) -> Result<Vec<Report>> {
    let r = Reference {
        big: reference,
        small: raster(ref_path, 24),
        counters: count_enclosed_counters(reference, 128).0,
    };
    let all: Vec<_> = texts
        .iter()
        .map(|raw| expand_kage(&set.store, raw, 12).strokes)
        .collect();
    let mut reports: Vec<_> = (1..texts.len()).map(|_| Report::default()).collect();
    for (style, hand) in set
        .styles
        .iter()
        .map(|(label, hand)| (*label, Some(hand)))
        .chain([("gothic", None)])
    {
        let mut preview = Vec::new();
        let mut entries = Vec::new();
        for (i, (strokes, raw)) in all.iter().zip(texts).enumerate() {
            let local = Local {
                name,
                raw,
                parts: &set.store,
            };
            let drawing = hand.and_then(|p| p.named_proof(name, strokes, &set.mp, None));
            let mask = |size| {
                match &drawing {
                    Some(ink) => Some(rasterize_layers(ink.layers.iter(), size)),
                    None if hand.is_some() => catalog_mask(&local, name, set.mp, size),
                    None => catalog_gothic_mask(&local, name, set.gp, size),
                }
                .ok_or("could not render editor mask")
            };
            preview.push(r.measure(strokes, &mask(128)?, &mask(24)?));
            let path = match drawing {
                Some(ink) => ink.outline(),
                None if hand.is_some() => render_strokes(
                    strokes,
                    &RenderOptions {
                        params: set.mp,
                        max_depth: 12,
                        remove_overlaps: false,
                    },
                )?,
                None => render_gothic_strokes(
                    strokes,
                    &GothicRenderOptions {
                        params: set.gp,
                        max_depth: 12,
                        remove_overlaps: false,
                    },
                )?,
            };
            entries.push(GlyphEntry {
                name: format!("candidate{i}"),
                codepoints: vec![char::from_u32(0xe000 + i as u32).ok_or("cmap")?],
                path,
                advance_width: None,
                advance_height: None,
                has_overlaps: Some(true),
            });
        }
        let opts = FontBuildOptions {
            family_name: "KAGE Proof".into(),
            has_overlaps: true,
            ..Default::default()
        };
        let ttf = build_ttf(&entries, &[], &opts)?;
        let cff = build_otf(
            &entries,
            &[],
            &FontBuildOptions {
                metrics: FontMetrics::cff_default(),
                ..opts
            },
        )?;
        if let Some(folder) = &set.proofs_dir {
            for (extension, bytes) in [("ttf", &ttf), ("otf", &cff)] {
                let file = format!("{}-{style}.{extension}", super::hash(name));
                let mut f = std::fs::File::create_new(folder.join(&file))?;
                std::io::Write::write_all(&mut f, bytes)?;
                proof_files.insert(file, super::hash(bytes));
            }
        }
        let t = RefFont::from_bytes(ttf, "TTF")?;
        let c = RefFont::from_bytes(cff, "CFF")?;
        let baseline = [
            &preview[0],
            &r.path(&all[0], &entries[0].path),
            &r.path(&all[0], &open(&t, 0)?),
            &r.path(&all[0], &open(&c, 0)?),
        ];
        for (i, record) in reports.iter_mut().enumerate() {
            let j = i + 1;
            let candidate = [
                &preview[j],
                &r.path(&all[j], &entries[j].path),
                &r.path(&all[j], &open(&t, j)?),
                &r.path(&all[j], &open(&c, j)?),
            ];
            for ((mode, old), new) in ["editor", "outline", "ttf", "cff"]
                .into_iter()
                .zip(baseline)
                .zip(candidate)
            {
                let label = format!("{style}/{mode}");
                if set.search.is_some() {
                    record.counts.insert(
                        label.clone(),
                        [
                            [r.counters, old.absolute, new.absolute],
                            [
                                count_enclosed_counters(&r.small, 24).0,
                                old.small.len(),
                                new.small.len(),
                            ],
                        ],
                    );
                }
                if set.search.is_some() && set.proofs_dir.is_some() {
                    record.small_regions.insert(
                        label.clone(),
                        [
                            enclosed_counter_boxes(&r.small, 24),
                            old.small.clone(),
                            new.small.clone(),
                        ],
                    );
                }
                record.compare(label, old, new);
            }
        }
    }
    Ok(reports)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn area(x: usize) -> TopologyRegion {
        TopologyRegion {
            kind: "opened_counters".into(),
            rect: [x, 10, x + 10, 20],
            area: 90,
        }
    }
    #[test]
    fn balance_of_warning_counts_is_insufficient() {
        assert!(!covered(&[area(10)], &[area(21)]));
        assert!(!covered(&[area(10), area(30)], &[area(11), area(12)]));
        assert!(covered(&[area(10), area(18)], &[area(14), area(10)]));
    }
    #[test]
    fn smaller_counter_or_new_gap_vetoes_a_fix() {
        let old = Quality {
            absolute: 3,
            marks: vec![area(20)],
            gaps: [0, 0],
            bridges: vec![],
            counters: 1,
            small: vec![[0; 5]; 2],
            iou: 0.8,
            iou24: 0.7,
        };
        let next = Quality {
            absolute: 2,
            marks: vec![],
            gaps: [1, 0],
            bridges: vec![],
            counters: 0,
            small: vec![[0; 5]; 1],
            iou: 0.81,
            iou24: 0.72,
        };
        let mut r = Report::default();
        r.compare("book/cff".into(), &old, &next);
        assert_eq!(r.outcome(), "regression");
        assert_eq!(r.regressions, ["book/cff/junction", "book/cff/counter"]);
    }
}
