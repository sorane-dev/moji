//! Weak connectivity labels. Region numbers are local to a single image.
//! Zero is unknown and is excluded from the loss.
use moji_kage_engine::FontStyle;
use moji_type_lab::{
    contact::{self, Track},
    expand,
    features::Structure,
    measure::{Metrics, reference, regions},
    profile::{Profile, standard},
    proof::resolve,
    store,
};
use rayon::prelude::*;
use std::{fs, io::Write, path::Path};

fn votes(
    tracks: &[Track],
    img: &[u8],
    base: Metrics,
    p: Profile,
    search: &[(i32, i32)],
) -> Vec<u32> {
    let (_, labels) = regions(img);
    let m = Metrics::measure(img);
    let par = p.params();
    let (a, b) = (&par.mincho, &par.gothic);
    let (sx, sy, ox, oy) = if par.style == FontStyle::Mincho {
        (a.scale_x, a.scale_y, a.offset_x, a.offset_y)
    } else {
        (b.scale_x, b.scale_y, b.offset_x, b.offset_y)
    };
    let project = |z: f64, scale: f64, offset: f64, k: usize| {
        let v = ((z - 100.) * scale + 100. + offset) as f32;
        let ratio = (m.spread[k] / base.spread[k].max(10.)).clamp(0.88, 1.14);
        ((v - base.center[k]) * ratio + m.center[k]).floor() as i32
    };
    tracks
        .iter()
        .map(|t| {
            let mut ids = Vec::with_capacity(13);
            for pt in t.samples() {
                let x = project(pt.x, sx, ox, 0);
                let y = project(pt.y, sy, oy, 1);
                for &(dx, dy) in search {
                    let (x, y) = (x + dx, y + dy);
                    if !(0..200).contains(&x) || !(0..200).contains(&y) {
                        continue;
                    }
                    let id = labels[(y * 200 + x) as usize];
                    if id != 0 {
                        ids.push(id);
                        break;
                    }
                }
            }
            if ids.len() < 8 {
                return 0;
            }
            ids.sort_unstable();
            let key = ids[ids.len() / 2];
            if ids.iter().filter(|&&i| i == key).count() >= 8 {
                key
            } else {
                0
            }
        })
        .collect()
}

pub fn run(
    dict: &Path,
    chars: &Path,
    fonts: &[std::path::PathBuf],
    out: &Path,
) -> Result<(), Box<dyn std::error::Error>> {
    let db = store(&serde_json::from_slice(&fs::read(dict)?)?);
    fs::create_dir_all(out)?;
    let mut data = vec![];
    let mut writer = std::io::BufWriter::new(fs::File::create(out.join("links.jsonl"))?);
    for c in fs::read_to_string(chars)?
        .chars()
        .filter(|c| !c.is_whitespace())
    {
        let g = expand(&db, &resolve(&db, c)?.1)?;
        let (tracks, links) = contact::links(&g, &Structure::new(&g));
        serde_json::to_writer(&mut writer, &(c, links))?;
        writeln!(&mut writer)?;
        data.push((c, g, tracks));
    }
    writer.flush()?;
    let mut search: Vec<_> = (-10..=10)
        .flat_map(|x| (-10..=10).map(move |y| (x, y)))
        .filter(|(x, y)| x * x + y * y <= 100)
        .collect();
    search.sort_by_key(|(x, y)| x * x + y * y);
    for path in fonts {
        let name = path
            .file_stem()
            .unwrap()
            .to_str()
            .ok_or("expected UTF-8 filename")?;
        let bytes = fs::read(path)?;
        let face = super::font(&bytes, 0)?;
        let p = Profile::sample(
            &db,
            &face,
            name.contains("Serif") || name.contains("Mincho"),
        )?;
        let mut writer =
            std::io::BufWriter::new(fs::File::create(out.join(format!("{name}.jsonl")))?);
        writeln!(
            &mut writer,
            "{}",
            serde_json::to_string(&contact::style(p))?
        )?;
        let rows: Vec<_> = data
            .par_iter()
            .filter_map(|(c, g, t)| {
                let mask = reference(&face, *c)?;
                let base = Metrics::of(&standard(g, p.params()));
                Some((*c, votes(t, &mask, base, p, &search)))
            })
            .collect();
        for row in &rows {
            serde_json::to_writer(&mut writer, &row)?;
            writeln!(&mut writer)?;
        }
        writer.flush()?;
        eprintln!("{name} {}", rows.len());
    }
    Ok(())
}
