//! Compare source and profiled builds through cmap/UVS. The readback
//! compares each *compiled* mask with the same external reference.
use moji_kage_eval::{
    RefFont,
    metrics::{compute_ious, count_enclosed_counters},
    quality::{compute_topology_summary, detect_t_junction_gaps},
    rasterize_kage_path,
};
use moji_kage_format::ExpandedStroke;
use serde::Deserialize;
use serde_json::{Value, json};
use skrifa::GlyphId;
use std::{
    collections::{BTreeMap, BTreeSet},
    env,
    error::Error,
    fs::{File, read},
    io::{BufWriter, Write},
    path::PathBuf,
};

#[derive(Deserialize)]
struct Trace {
    parents: BTreeMap<String, Item>,
}
#[derive(Deserialize)]
struct Item {
    base: Vec<char>,
    ivs: Vec<(char, char)>,
    old_strokes: Vec<ExpandedStroke>,
    new_strokes: Vec<ExpandedStroke>,
}
fn resolve(f: &RefFont, item: &Item) -> Result<GlyphId, Box<dyn Error>> {
    let mut gids = BTreeSet::new();
    for &c in &item.base {
        gids.insert(f.glyph_id_by_char(c).ok_or("missing codepoint")?.to_u32());
    }
    for (base, sel) in &item.ivs {
        let p = f
            .ivs_entries()
            .get(base)
            .ok_or("no IVS base")?
            .iter()
            .find(|(s, _)| s == sel)
            .ok_or("missing variation selector")?;
        gids.insert(p.1.to_u32());
    }
    if gids.len() != 1 {
        return Err(format!("ambiguous or empty lookup {gids:?}").into());
    }
    Ok(GlyphId::new(*gids.first().unwrap()))
}
fn metric(
    f: &RefFont,
    id: GlyphId,
    reference: &[u8],
    strokes: &[ExpandedStroke],
) -> Result<Value, Box<dyn Error>> {
    let actual = rasterize_kage_path(&f.extract_kage_outline(id)?, 128);
    let topo = compute_topology_summary(reference, &actual);
    let (a, b, d) = detect_t_junction_gaps(strokes, &actual, reference);
    let (n, paper) = count_enclosed_counters(&actual, 128);
    let (iou, soft) = compute_ious(&actual, reference);
    Ok(
        json!({"topology":topo,"n":n,"paper":paper,"iou":iou,"soft":soft,"declared":a,"near":b,"max_gap":d}),
    )
}
fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<PathBuf> = env::args_os().skip(1).map(PathBuf::from).collect();
    let [manifest, ref_path, normal, variant, output]: &[_; 5] = args
        .as_slice()
        .try_into()
        .map_err(|_| "parts_audit TRACE REF CURRENT BEFORE OUT")?;
    let changes: Trace = serde_json::from_slice(&read(manifest)?)?;
    let a = RefFont::load(normal, "current")?;
    let b = RefFont::load(variant, "selected")?;
    let ground = RefFont::load(ref_path, "external")?;
    let mut lines = BufWriter::new(File::create(output)?);
    for (post, item) in changes.parents {
        let gid = resolve(&a, &item)?;
        if gid != resolve(&b, &item)? {
            return Err("glyph ids changed".into());
        }
        let source = resolve(&ground, &item)?;
        if ground.glyph_id_by_post_name(&post) != Some(source) {
            return Err(format!("reference post mismatch {post}").into());
        }
        let mask = rasterize_kage_path(&ground.extract_kage_outline(source)?, 128);
        let (n, paper) = count_enclosed_counters(&mask, 128);
        let current = metric(&a, gid, &mask, &item.old_strokes)?;
        let before = metric(&b, gid, &mask, &item.new_strokes)?;
        writeln!(
            lines,
            "{}",
            json!({"post":post,"gid":gid.to_u32(),"ref":source.to_u32(),"counters":n,"paper":paper,"reverted":before,"current":current})
        )?;
    }
    lines.flush()?;
    Ok(())
}
