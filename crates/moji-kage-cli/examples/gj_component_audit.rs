//! Offline affine component recovery pilot for the published GJ catalog.
//! Print at most one candidate per glyph. Never change the catalog or its dependencies.
//! See scripts/glyph_lab/INVERSE.md for inputs, reserved IDs and interpretation.
#[path = "gj_terminal_audit/topology.rs"]
mod topology;
use clap::Parser;
use moji_kage_engine::{
    FontStyle, StyleParams, rasterize_doc_glyph, variable::mincho_params_for_weight,
};
use moji_kage_eval::metrics::compute_ious;
use moji_kage_format::{
    MemoryGlyphStore, analyze_kage_doc,
    doc::{
        ComponentRef, KageEntry, KageGlyph, KageStroke, entry_to_string, expand_doc_glyph,
        parse_kage_doc,
    },
    read_latest_dump, visit_dump_rows,
};
use rayon::prelude::*;
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    error::Error,
    fs::File,
    io,
    path::PathBuf,
};

const SIZES: [u32; 3] = [24, 48, 128];
const THRESHOLDS: [u8; 2] = [102, 128];
const STYLES: [&str; 4] = ["mincho-400", "mincho-300", "mincho-700", "gothic-400"];

#[derive(Parser)]
struct Args {
    #[arg(long, default_value = "crates/moji-kage-editor/public/gj-catalog.json")]
    catalog: PathBuf,
    /// Include standalone named GlyphWiki positional components from a pinned dump.
    #[arg(long)]
    dump: Option<PathBuf>,
    /// GJ IDs reserved for the cursive lane or the reviewed existing glyphs.
    #[arg(long)]
    exclude: Option<PathBuf>,
    /// Maximum movement of an expanded control point, in KAGE units.
    #[arg(long, default_value_t = 0.15)]
    max_point_error: f64,
}

#[derive(Deserialize)]
struct Catalog {
    generated_phase: String,
    dependencies: BTreeMap<String, String>,
    items: Vec<Item>,
}

#[derive(Deserialize)]
struct Item {
    figure_name: String,
    kage: String,
}

type StrokeCode = [u32; 3];
type Bounds = [f64; 4];

struct Part {
    name: String,
    raw: String,
    bounds: Bounds,
    strokes: Vec<KageStroke>,
    known: bool,
}

fn stroke_code(stroke: &KageStroke) -> StrokeCode {
    [stroke.raw_kind(), stroke.head, stroke.tail]
}

fn direct_strokes(entries: &[KageEntry]) -> Option<Vec<&KageStroke>> {
    entries
        .iter()
        .map(|entry| match entry {
            KageEntry::Stroke(stroke) => Some(stroke),
            _ => None,
        })
        .collect()
}

fn bounds(strokes: &[&KageStroke]) -> Bounds {
    strokes.iter().flat_map(|s| &s.points).fold(
        [
            f64::INFINITY,
            f64::INFINITY,
            f64::NEG_INFINITY,
            f64::NEG_INFINITY,
        ],
        |[x1, y1, x2, y2], p| {
            let (x, y) = (f64::from(p.x), f64::from(p.y));
            [x1.min(x), y1.min(y), x2.max(x), y2.max(y)]
        },
    )
}

fn make_part(name: &str, raw: &str, known: bool) -> Option<(Vec<StrokeCode>, Part)> {
    let doc = parse_kage_doc(raw).ok()?;
    let strokes = direct_strokes(&doc.entries)?;
    if strokes.len() < 2 {
        return None;
    }
    let b = bounds(&strokes);
    if b[0] >= b[2] || b[1] >= b[3] {
        return None;
    }
    Some((
        strokes.iter().map(|s| stroke_code(s)).collect(),
        Part {
            name: name.into(),
            raw: raw.into(),
            bounds: b,
            strokes: strokes.into_iter().cloned().collect(),
            known,
        },
    ))
}

fn is_positional_part(name: &str) -> bool {
    let Some((base, suffix)) = name.split_once('-') else {
        return false;
    };
    let Some(hex) = base.strip_prefix('u') else {
        return false;
    };
    let position = suffix.split('-').next().unwrap_or("");
    (4..=6).contains(&hex.len())
        && hex.bytes().all(|byte| byte.is_ascii_hexdigit())
        && matches!(
            position,
            "01" | "02" | "03" | "04" | "05" | "06" | "07" | "08" | "09" | "10"
        )
        && (suffix == position || suffix.starts_with(&format!("{position}-var-")))
}

fn fit(
    part: &Part,
    target: &[&KageStroke],
    b: Bounds,
    max_error: f64,
) -> Option<(ComponentRef, f64)> {
    if part.strokes.len() != target.len() {
        return None;
    }
    let scale_x = (b[2] - b[0]) / (part.bounds[2] - part.bounds[0]);
    let scale_y = (b[3] - b[1]) / (part.bounds[3] - part.bounds[1]);
    if ![scale_x, scale_y]
        .iter()
        .all(|scale| (0.05..=2.).contains(scale))
    {
        return None;
    }
    let round = |value: f64| (value * 10.).round() / 10.;
    let left = b[0] - scale_x * part.bounds[0];
    let top = b[1] - scale_y * part.bounds[1];
    let [x1, y1, x2, y2] = [left, top, left + 200. * scale_x, top + 200. * scale_y].map(round);
    if x1 >= x2 || y1 >= y2 {
        return None;
    }
    let mut error = 0f64;
    for (source, dest) in part.strokes.iter().zip(target) {
        if source.points.len() != dest.points.len() || stroke_code(source) != stroke_code(dest) {
            return None;
        }
        for (p, q) in source.points.iter().zip(&dest.points) {
            let x = x1 + (x2 - x1) * f64::from(p.x) / 200.;
            let y = y1 + (y2 - y1) * f64::from(p.y) / 200.;
            error = error.max((x - f64::from(q.x)).hypot(y - f64::from(q.y)));
            if error > max_error {
                return None;
            }
        }
    }
    Some((
        ComponentRef {
            a1: 0,
            a2: 0,
            x1: x1 as f32,
            y1: y1 as f32,
            x2: x2 as f32,
            y2: y2 as f32,
            name: part.name.clone(),
            stretch: None,
        },
        error,
    ))
}

fn expanded_equivalent(
    before: &KageGlyph,
    after: &KageGlyph,
    store: &MemoryGlyphStore,
    max_error: f64,
) -> bool {
    let a = expand_doc_glyph(before, store, 12);
    let b = expand_doc_glyph(after, store, 12);
    if a.strokes.is_empty()
        || a.strokes.len() != b.strokes.len()
        || [&a, &b]
            .iter()
            .any(|e| e.truncated_depth || !e.missing_refs.is_empty() || !e.cycle_refs.is_empty())
    {
        return false;
    }
    a.strokes.iter().zip(&b.strokes).all(|(a, b)| {
        if a == b {
            return true;
        }
        let [Some(a), Some(b)] = [a, b].map(KageStroke::try_from_expanded_stroke) else {
            return false;
        };
        stroke_code(&a) == stroke_code(&b)
            && a.points.len() == b.points.len()
            && a.points
                .iter()
                .zip(&b.points)
                .all(|(p, q)| p.dist(*q) <= max_error as f32)
    })
}

fn style_params() -> Result<Vec<StyleParams>, serde_json::Error> {
    let mut base = StyleParams::mincho();
    let mincho: Value =
        serde_json::from_str(include_str!("../../../presets/mincho-v10-bunsen.json"))?;
    let gothic: Value =
        serde_json::from_str(include_str!("../../../presets/gothic-v7-bunsen.json"))?;
    base.mincho = serde_json::from_value(mincho["params"].clone())?;
    base.gothic = serde_json::from_value(gothic["params"].clone())?;
    let mut styles = vec![base];
    for weight in [300, 700] {
        let mut params = base;
        params.mincho = mincho_params_for_weight(&base.mincho, weight);
        styles.push(params);
    }
    base.style = FontStyle::Gothic;
    styles.push(base);
    Ok(styles)
}

struct RasterComparison {
    changed: [usize; SIZES.len()],
    failures: Vec<Value>,
    min_iou: f64,
}

fn compare_rasters(
    before: &KageGlyph,
    after: &KageGlyph,
    store: &MemoryGlyphStore,
    styles: &[StyleParams],
) -> RasterComparison {
    let mut changed = [0; SIZES.len()];
    let mut failures = Vec::new();
    let mut min_iou = 1f64;
    for (name, &style) in STYLES.iter().zip(styles) {
        for (index, size) in SIZES.into_iter().enumerate() {
            let render = |glyph| {
                rasterize_doc_glyph(glyph, store, style, size)
                    .into_iter()
                    .map(|sample| (sample * 255.).round() as u8)
                    .collect::<Vec<_>>()
            };
            let a = render(before);
            let b = render(after);
            changed[index] += a.iter().zip(&b).filter(|(a, b)| a != b).count();
            min_iou = min_iou.min(compute_ious(&a, &b).1);
            // The pre-edit mask corroborates no changes. This uses the
            // terminal audit's position-aware check strictly as equivalence.
            for threshold in THRESHOLDS {
                if !topology::supported(&a, &b, &a, size as usize, threshold) {
                    let pixels: Vec<_> = a
                        .iter()
                        .zip(&b)
                        .enumerate()
                        .filter(|(_, (x, y))| (**x >= threshold) != (**y >= threshold))
                        .map(|(i, (x, y))| {
                            [
                                i as u32 % size,
                                i as u32 / size,
                                u32::from(*x),
                                u32::from(*y),
                            ]
                        })
                        .collect();
                    failures.push(json!({"style":name, "size":size, "threshold":threshold,
                        "x_y_before_after":pixels}));
                }
            }
        }
    }
    RasterComparison {
        changed,
        failures,
        min_iou,
    }
}

fn audit_item(
    item: &Item,
    parts: &BTreeMap<Vec<StrokeCode>, Vec<Part>>,
    lengths: &[usize],
    store: &MemoryGlyphStore,
    styles: &[StyleParams],
    max_error: f64,
) -> Result<Value, Box<dyn Error + Send + Sync>> {
    let before = parse_kage_doc(&item.kage)?;
    let mut attempts = Vec::new();
    for &len in lengths {
        for (first, window) in before.entries.windows(len).enumerate() {
            let Some(strokes) = direct_strokes(window) else {
                continue;
            };
            let codes: Vec<_> = strokes.iter().map(|s| stroke_code(s)).collect();
            let Some(choices) = parts.get(&codes) else {
                continue;
            };
            let b = bounds(&strokes);
            for part in choices {
                if let Some((reference, error)) = fit(part, &strokes, b, max_error) {
                    attempts.push((first, len, part, reference, error));
                }
            }
        }
    }
    attempts.sort_by(|a, b| {
        b.2.known
            .cmp(&a.2.known)
            .then_with(|| b.1.cmp(&a.1))
            .then_with(|| a.4.total_cmp(&b.4))
            .then_with(|| a.2.name.cmp(&b.2.name))
            .then_with(|| a.0.cmp(&b.0))
    });
    let mut row = json!({
        "id": item.figure_name, "attempts": attempts.len(),
        "strokes": before.stroke_count(), "refs": before.component_count(),
    });
    if attempts.is_empty() {
        return Ok(row);
    }
    let old = analyze_kage_doc(&before, store).summary;
    let mut best = None;
    for (first, len, part, reference, error) in attempts {
        // Keep every unaffected entry byte-for-byte as published.
        let mut entries: Vec<_> = item
            .kage
            .split(['$', '\n'])
            .filter(|line| !line.trim().is_empty())
            .map(str::to_owned)
            .collect();
        entries.splice(
            first..first + len,
            [entry_to_string(&KageEntry::Component(reference))],
        );
        let raw = entries.join("$");
        let after = parse_kage_doc(&raw)?;
        if !expanded_equivalent(&before, &after, store, max_error) {
            continue;
        }
        let new = analyze_kage_doc(&after, store).summary;
        if new.p0_count > old.p0_count || new.p1_count > old.p1_count {
            continue;
        }
        let RasterComparison {
            changed,
            failures,
            min_iou,
        } = compare_rasters(&before, &after, store, styles);
        let topology = failures.is_empty();
        let total: usize = changed.iter().sum();
        let rank = (!topology, total);
        if best.as_ref().is_none_or(|(prior, _)| rank < *prior) {
            best = Some((
                rank,
                json!({
                    "component": part.name, "catalog_component": part.known,
                    "component_kage": part.raw, "before": item.kage, "after": raw,
                    "first_entry": first + 1, "replaced_strokes": len,
                    "max_point_fit_error": error, "changed_samples": changed,
                    "topology_preserved": topology, "topology_failures": failures, "min_before_after_iou": min_iou,
                    "flatten_before": old.unnecessary_flatten, "flatten_after": new.unnecessary_flatten,
                    "p0_before": old.p0_count, "p0_after": new.p0_count,
                    "p1_before": old.p1_count, "p1_after": new.p1_count,
                }),
            ));
        }
        if total == 0 {
            break;
        }
    }
    if let Some(((topology_changed, total), candidate)) = best {
        row["verdict"] = json!(if total == 0 {
            "identical_raster"
        } else if topology_changed {
            "changed_topology"
        } else {
            "preserved_topology"
        });
        row["candidate"] = candidate;
    }
    Ok(row)
}

fn main() -> Result<(), Box<dyn Error + Send + Sync>> {
    let args = Args::parse();
    if !args.max_point_error.is_finite() || args.max_point_error < 0. {
        return Err("max-point-error must be finite and nonnegative".into());
    }
    let catalog: Catalog = serde_json::from_reader(File::open(args.catalog)?)?;
    let exclude: BTreeSet<String> = if let Some(path) = args.exclude {
        serde_json::from_reader::<_, Vec<String>>(File::open(path)?)?
            .into_iter()
            .map(|id| id.to_ascii_lowercase())
            .collect()
    } else {
        BTreeSet::new()
    };
    let mut store = MemoryGlyphStore::new();
    let mut parts = BTreeMap::<_, Vec<_>>::new();
    for (name, raw) in &catalog.dependencies {
        store.insert(name, raw);
        if let Some((codes, part)) = make_part(name, raw, true) {
            parts.entry(codes).or_default().push(part);
        }
    }
    let catalog_parts: usize = parts.values().map(Vec::len).sum();
    if let Some(path) = args.dump {
        read_latest_dump(&path, |reader| {
            visit_dump_rows(reader, |row| {
                if !catalog.dependencies.contains_key(row.name)
                    && is_positional_part(row.name)
                    && let Some((codes, part)) = make_part(row.name, row.data, false)
                {
                    store.insert(row.name, row.data);
                    parts.entry(codes).or_default().push(part);
                }
                true
            })
        })?;
    }
    let lengths: Vec<_> = parts
        .keys()
        .map(Vec::len)
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect();
    let styles = style_params()?;
    let rows = catalog
        .items
        .par_iter()
        .filter(|item| !exclude.contains(&item.figure_name.to_ascii_lowercase()))
        .map(|item| {
            audit_item(
                item,
                &parts,
                &lengths,
                &store,
                &styles,
                args.max_point_error,
            )
        })
        .collect::<Result<Vec<_>, _>>()?;
    serde_json::to_writer(
        io::stdout().lock(),
        &json!({
            "phase": catalog.generated_phase,
            "catalog_parts": catalog_parts,
            "parts": parts.values().map(Vec::len).sum::<usize>(),
            "sizes": SIZES, "max_point_error": args.max_point_error,
            "styles": STYLES, "thresholds": THRESHOLDS,
            "rows": rows,
        }),
    )?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    const BARS: &str = "1:0:0:50:40:150:40$1:0:0:20:160:180:160";

    #[test]
    fn recover_known_bars_without_moving_a_sample() {
        let (codes, part) = make_part("bars", BARS, true).unwrap();
        let mut store = MemoryGlyphStore::new();
        store.insert("bars", BARS);
        let item = Item {
            figure_name: "test".into(),
            // Empty separators are legal and do not count as entries.
            kage: format!("1:0:0:20:90:180:90$$\n{BARS}"),
        };
        let row = audit_item(
            &item,
            &BTreeMap::from([(codes, vec![part])]),
            &[2],
            &store,
            &style_params().unwrap(),
            0.,
        )
        .unwrap();
        assert_eq!(row["verdict"], "identical_raster");
        let candidate = &row["candidate"];
        assert_eq!(candidate["first_entry"], 2);
        assert_eq!(candidate["replaced_strokes"], 2);
        assert_eq!(candidate["changed_samples"], json!([0, 0, 0]));
        assert_eq!(candidate["topology_failures"], json!([]));
        let doc = parse_kage_doc(candidate["after"].as_str().unwrap()).unwrap();
        assert_eq!(doc.component_count(), 1);
        assert_eq!(doc.stroke_count(), 1);
    }

    #[test]
    fn an_equal_box_cannot_hide_a_moved_point_or_changed_terminal() {
        let (_, part) = make_part("bars", BARS, true).unwrap();
        for kage in [
            BARS.replace("150:40", "149:40"),
            BARS.replacen("1:0:0", "1:0:2", 1),
        ] {
            let doc = parse_kage_doc(&kage).unwrap();
            let target = direct_strokes(&doc.entries).unwrap();
            assert_eq!(bounds(&target), part.bounds);
            assert!(fit(&part, &target, part.bounds, 0.15).is_none());
        }
    }

    #[test]
    fn missing_dependencies_are_not_an_exact_match() {
        let doc = parse_kage_doc(&format!("{BARS}$99:0:0:0:0:200:200:missing")).unwrap();
        assert!(!expanded_equivalent(
            &doc,
            &doc,
            &MemoryGlyphStore::new(),
            0.
        ));
    }
}
