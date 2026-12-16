//! Measure against the KAGE renderer itself, before output-format conversion.
//! Every input GID is decoded. Round-trip the result through the same library
//! used for quality-audit. Independently save unrounded coordinates so the
//! Type 2 stream can be checked by a second reader, including its subrs.
use kurbo::{PathEl, Point};
use moji_kage_eval::{RefFont, metrics::compute_ious, rasterize_kage_path};
use moji_kage_font::{FontBuildOptions, GlyphEntry};
use rayon::prelude::*;
use skrifa::GlyphId;
use std::{
    error::Error,
    fs::File,
    io::{BufWriter, Write},
    path::Path,
};

fn commands(g: &GlyphEntry, opts: &FontBuildOptions) -> Vec<u8> {
    let mut raw = vec![];
    let mut last = Point::ZERO;
    let path = g.path.reverse_subpaths();
    for el in path.elements() {
        let (op, pts) = match *el {
            PathEl::MoveTo(a) => (1, vec![a]),
            PathEl::LineTo(a) => (2, vec![a]),
            PathEl::QuadTo(a, b) => (3, vec![last.lerp(a, 2. / 3.), b.lerp(a, 2. / 3.), b]),
            PathEl::CurveTo(a, b, c) => (3, vec![a, b, c]),
            PathEl::ClosePath => (4, vec![]),
        };
        raw.push(op);
        for pt in pts {
            last = pt;
            let x = opts.metrics.kage_to_em(pt.x, pt.y);
            raw.extend(x.x.to_le_bytes());
            raw.extend(x.y.to_le_bytes());
        }
    }
    raw
}

pub fn inspect(
    path: &Path,
    entries: &[GlyphEntry],
    opts: &FontBuildOptions,
) -> Result<(), Box<dyn Error>> {
    let mut log = BufWriter::new(File::create(path.with_extension("parity.tsv"))?);
    let mut curves = BufWriter::new(File::create(path.with_extension("curves"))?);
    let fonts = ["ttf", "otf", "fine.otf"]
        .into_iter()
        .map(|tag| RefFont::load(&path.with_extension(tag), tag))
        .collect::<Result<Vec<_>, _>>()?;
    writeln!(
        log,
        "gid\tname\tcubics\tside\tmode\tbinary\tsoft\tmae\tdecoded_cubics"
    )?;
    for (chunk, group) in entries.chunks(512).enumerate() {
        let stats: Vec<Result<_, String>> = group
            .par_iter()
            .enumerate()
            .map(|(index, item)| {
                let gid = GlyphId::new((chunk * 512 + index + 1) as u32);
                let n = item
                    .path
                    .elements()
                    .iter()
                    .filter(|e| matches!(e, PathEl::CurveTo(..)))
                    .count();
                let more = (gid.to_u32() % 97 == 1 || item.name == "aj8216" || n > 650) as usize;
                let mut lines = Vec::new();
                for side in [128, 512].into_iter().take(1 + more) {
                    let before = rasterize_kage_path(&item.path, side);
                    for font in &fonts {
                        let shape = font
                            .extract_kage_outline(gid)
                            .map_err(|e| format!("{} {gid}: {e}", font.label))?;
                        let ink = rasterize_kage_path(&shape, side);
                        let count = shape
                            .elements()
                            .iter()
                            .filter(|e| matches!(e, PathEl::CurveTo(..)))
                            .count();
                        let (a, b) = compute_ious(&before, &ink);
                        let mae = before
                            .iter()
                            .zip(&ink)
                            .map(|(x, y)| x.abs_diff(*y) as u32)
                            .sum::<u32>() as f64
                            / 255.
                            / ink.len() as f64;
                        lines.push(format!(
                            "{}\t{}\t{n}\t{side}\t{}\t{a:.9}\t{b:.9}\t{mae:.9}\t{count}",
                            gid.to_u32(),
                            item.name,
                            font.label
                        ));
                    }
                }
                Ok((lines, commands(item, opts)))
            })
            .collect();
        for row in stats {
            let (lines, points) = row?;
            for line in lines {
                writeln!(log, "{line}")?
            }
            curves.write_all(&u32::try_from(points.len())?.to_le_bytes())?;
            curves.write_all(&points)?;
        }
        if chunk % 20 == 0 {
            println!(
                "  Inspected {} of {}",
                chunk * 512 + group.len(),
                entries.len()
            )
        }
    }
    curves.flush()?;
    log.flush()?;
    Ok(())
}
