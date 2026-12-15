//! Search alternative placements for a fixed component. Only that reference's
//! four box coordinates can vary. Every scored layout is round-tripped first.
use super::*;

#[derive(Deserialize)]
pub(crate) struct Layout {
    slot: usize,
    #[serde(default)]
    reset: bool,
    // An absent index requests a position-only control.
    index: Option<usize>,
    // Absent for a donor rejected by the previous initial-overlap filter.
    entry: Option<String>,
}

pub(super) struct Slot<'a> {
    pub root: &'a KageGlyph,
    pub store: &'a MemoryGlyphStore,
    pub slot: usize,
    pub role: &'a str,
    pub old: Bounds,
    pub source: Bounds,
}

pub(crate) fn around(g: &KageGlyph, slot: usize) -> Vec<KageGlyph> {
    let mut all = placements(g, slot);
    for step in [-16., -12., 12., 16.] {
        for side in 0..4 {
            let mut moved = g.clone();
            let KageEntry::Component(c) = &mut moved.entries[slot] else {
                continue;
            };
            match side {
                0 => c.x1 += step,
                1 => c.y1 += step,
                2 => c.x2 += step,
                _ => c.y2 += step,
            }
            if c.x1 < c.x2
                && c.y1 < c.y2
                && let Ok(parsed) = parse_kage_doc(&moved.to_kage_string())
            {
                all.push(parsed)
            }
        }
    }
    all.push(g.clone());
    all
}

fn compatible(q: &QualityReport, old: &QualityReport) -> bool {
    q.connectivity.joins <= old.connectivity.joins
        && q.connectivity.breaks <= old.connectivity.breaks
        && q.topology.missing_marks <= old.topology.missing_marks
        && q.topology.opened_counters <= old.topology.opened_counters
        && q.topology.new_counters <= old.topology.new_counters
}

impl Slot<'_> {
    fn start(
        &self,
        ctx: &Reference<'_>,
        store: &MemoryGlyphStore,
        donor: Option<&Donor>,
        job: &Layout,
    ) -> Option<KageGlyph> {
        if let Some(entry) = &job.entry {
            let trial = parse_kage_doc(entry).ok()?;
            let [KageEntry::Component(c)] = trial.entries.as_slice() else {
                return None;
            };
            let KageEntry::Component(original) = &self.root.entries[self.slot] else {
                return None;
            };
            if c.name != donor.map_or(&original.name, |d| &d.sample.name).as_str() {
                return None;
            }
            return Some(change(self.root, self.slot, c.clone()));
        }
        let d = donor?;
        if job.reset {
            // Fit the dictionary component from an unstretched canvas, using
            // only the ink bounds of the current draft as an anchor.
            let raw = format!("99:0:0:0:0:200:200:{}", d.sample.name);
            let g = parse_kage_doc(&raw).ok()?;
            let [x, y, right, bottom] =
                transfer::bounds(&rasterize_doc_glyph(&g, store, style(), 128))?;
            let [l, t, r, b] = self.old;
            let [KageEntry::Component(entry)] = g.entries.as_slice() else {
                return None;
            };
            let mut c = entry.clone();
            (c.x1, c.x2) = transfer::ink_axis([x, right], [l, r])?;
            (c.y1, c.y2) = transfer::ink_axis([y, bottom], [t, b])?;
            let trial = parse_kage_doc(&change(self.root, self.slot, c).to_kage_string()).ok()?;
            return fit_one(ctx.target, store, self.slot, &trial).map(|p| p.1);
        }
        let seed = [self.old, self.source]
            .into_iter()
            .filter_map(|b| {
                let g = change(self.root, self.slot, map(d, b)?);
                let ink = rasterize_doc_glyph(&g, store, style(), 128);
                Some((iou_masks(&ctx.target.features_128.ink, &ink, 0.4), g))
            })
            .max_by(|a, b| a.0.total_cmp(&b.0))?;
        fit_one(ctx.target, store, self.slot, &seed.1).map(|p| p.1)
    }

    pub(super) fn search(
        &self,
        ctx: &Reference<'_>,
        before: &QualityReport,
        catalog: &[Donor],
        jobs: &[Layout],
    ) -> Vec<Value> {
        let mut output = Vec::new();
        for (id, job) in jobs.iter().enumerate().filter(|(_, j)| j.slot == self.slot) {
            let donor = job.index.and_then(|idx| {
                catalog
                    .iter()
                    .find(|d| d.index == idx && d.sample.role == self.role)
            });
            if job.index.is_some() && donor.is_none() {
                continue;
            }
            let local;
            let store = if let Some(d) = donor {
                let Some(s) = merge(self.store, d) else {
                    continue;
                };
                local = s;
                &local
            } else {
                self.store
            };
            let Some(initial) = self.start(ctx, store, donor, job) else {
                continue;
            };
            let mut pool: Vec<_> = around(&initial, self.slot)
                .into_iter()
                .map(|g| {
                    let ink = rasterize_doc_glyph(&g, store, style(), 128);
                    let iou = iou_masks(&ctx.target.features_128.ink, &ink, 0.4);
                    (iou, g)
                })
                .collect();
            pool.sort_by(|a, b| b.0.total_cmp(&a.0));
            let mut fits = Vec::new();
            let mut usable = 0;
            for (rank, (score, g)) in pool.iter().enumerate() {
                if rank > 0 {
                    if donor.is_none() || *score < before.iou + 0.003 || usable >= 3 {
                        break;
                    }
                    let ink = rasterize_doc_glyph(g, store, style(), 128);
                    if !spacing::conflicts(&ctx.labels, &spacing::labels(&ink))
                        .is_subset(&ctx.links)
                    {
                        continue;
                    }
                }
                let (mut f, quality, safe, support) =
                    ctx.measure(g, store, self.slot, donor.is_some());
                let eligible = safe && compatible(&quality, before) && support >= 0.75;
                if eligible {
                    usable += 1
                }
                if rank == 0 || eligible {
                    f["rank"] = json!(rank + 1);
                    fits.push(f);
                }
            }
            output.push(json!({"id":id,"fits":fits,"searched":pool.len()}));
        }
        output
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_layout_preserves_crown_sibling_and_pinned_reference() {
        let raw =
            "99:0:0:0:0:200:70:u8279$99:0:0:0:55:90:200:u6728@7:0:0:0$99:0:0:95:55:200:200:u6728@7";
        let g = parse_kage_doc(raw).unwrap();
        let choices = around(&g, 1);
        assert_eq!(choices.len(), 65);
        let frozen = g.to_kage_string();
        let parts: Vec<_> = frozen.split('$').collect();
        let mut unique = BTreeSet::new();
        for c in choices {
            let text = c.to_kage_string();
            let items: Vec<_> = text.split('$').collect();
            assert_eq!(items[0], parts[0]);
            assert_eq!(items[2], parts[2]);
            assert!(items[1].ends_with(":u6728@7:0:0:0"));
            assert_eq!(parse_kage_doc(&text).unwrap().to_kage_string(), text);
            unique.insert(text);
        }
        assert_eq!(unique.len(), 65);
        assert!(unique.contains(&frozen));
    }

    #[test]
    fn small_component_never_inverts() {
        let g = parse_kage_doc("99:0:0:0:0:3:4:u4e00").unwrap();
        let options = around(&g, 0);
        assert!(options.len() < 65);
        for c in options {
            let KageEntry::Component(r) = &c.entries[0] else {
                panic!()
            };
            assert!(r.x1 < r.x2 && r.y1 < r.y2)
        }
    }
}
