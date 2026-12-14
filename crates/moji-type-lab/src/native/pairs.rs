use moji_kage_format::{Stroke, parse_kage};
use moji_type_lab::{
    expand,
    layout::{Frame, Pair},
    store,
};
use std::{fs, io::Write, path::Path};

fn base(name: &str) -> Option<char> {
    let hex = name.strip_prefix('u')?.split(['-', '@']).next()?;
    char::from_u32(u32::from_str_radix(hex, 16).ok()?)
}

pub fn collect(dict: &Path, out: &Path) -> Result<(), Box<dyn std::error::Error>> {
    let db = store(&serde_json::from_slice(&fs::read(dict)?)?);
    let mut rows = vec![];
    for (key, raw) in db.iter() {
        let Some(hex) = key.strip_prefix('u').and_then(|k| k.strip_suffix("-j")) else {
            continue;
        };
        let Ok(cp) = u32::from_str_radix(hex, 16) else {
            continue;
        };
        let Some(ch) = char::from_u32(cp) else {
            continue;
        };
        let items = parse_kage(raw);
        let [
            Stroke::ComponentRef { name: a, .. },
            Stroke::ComponentRef { name: b, .. },
        ] = items.as_slice()
        else {
            continue;
        };
        let (Some(left), Some(right)) = (base(a), base(b)) else {
            continue;
        };
        let Ok(g) = expand(&db, raw) else {
            continue;
        };
        let frame = |id, vertical| {
            Frame::bounds(
                g.strokes
                    .iter()
                    .zip(&g.source_entry_indices)
                    .filter(|(_, i)| **i == id)
                    .map(|(s, _)| s),
                vertical,
            )
        };
        for vertical in [false, true] {
            let (x, y) = (frame(0, vertical), frame(1, vertical));
            if !x.separated(y) {
                continue;
            }
            let op = if vertical { '⿱' } else { '⿰' };
            let ids = format!("{op}{left}{right}");
            let Ok(parts) = Pair::new(&db, &ids) else {
                continue;
            };
            rows.push((
                ch,
                ids,
                parts.features(),
                parts.nominal(),
                [x.0, y.0].concat(),
            ));
            break;
        }
    }
    rows.sort_by_key(|r| r.0);
    eprintln!("{} component pairs", rows.len());
    let mut w = std::io::BufWriter::new(fs::File::create(out)?);
    for row in rows {
        serde_json::to_writer(&mut w, &row)?;
        writeln!(w)?;
    }
    w.flush()?;
    Ok(())
}

#[derive(clap::Args)]
pub struct Audit {
    #[arg(long, default_value = "work/type-lab/dictionary.json")]
    dict: std::path::PathBuf,
    #[arg(long, default_value = "presets/type-lab")]
    preset: std::path::PathBuf,
    #[arg(long)]
    ids: std::path::PathBuf,
    #[arg(long)]
    out: std::path::PathBuf,
    #[arg(required = true)]
    faces: Vec<String>,
}

pub fn verify(a: Audit) -> Result<(), Box<dyn std::error::Error>> {
    use moji_type_lab::{draft::Controls, layout::Layout, model::Designer, profile::Profile};
    use rayon::prelude::*;
    let db = store(&serde_json::from_slice(&fs::read(a.dict)?)?);
    let model = Designer::load(&fs::read(a.preset.join("optics.safetensors"))?)?;
    let layout = Layout::load(&fs::read(a.preset.join("layout.safetensors"))?)?;
    let styles: std::collections::BTreeMap<String, Profile> =
        serde_json::from_slice(&fs::read(a.preset.join("profiles.json"))?)?;
    let text = fs::read_to_string(a.ids)?;
    let mut writer = std::io::BufWriter::new(fs::File::create(a.out)?);
    for face in a.faces {
        let p = *styles.get(&face).ok_or("unknown face")?;
        let rows = text
            .par_lines()
            .map(|ids| {
                let result = layout.place(&db, ids, 0., &model, p, &Controls::default())?;
                let g = expand(&db, &result.kage)?;
                let split = moji_type_lab::layout::division(ids)?;
                let edges: Vec<_> = (0..2)
                    .flat_map(|k| {
                        Frame::bounds(
                            g.strokes
                                .iter()
                                .zip(&g.source_entry_indices)
                                .filter(|(_, j)| usize::from(**j >= split) == k)
                                .map(|(s, _)| s),
                            ids.starts_with('⿱'),
                        )
                        .0
                    })
                    .collect();
                Ok::<_, String>((edges, result.first_gap, result.last_gap))
            })
            .collect::<Vec<_>>();
        for (ids, result) in text.lines().zip(rows) {
            serde_json::to_writer(&mut writer, &(face.as_str(), ids, result))?;
            writeln!(&mut writer)?;
        }
        writer.flush()?;
    }
    Ok(())
}
