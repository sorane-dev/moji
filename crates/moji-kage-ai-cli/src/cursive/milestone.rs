//! Render the frozen Fit-Gap corpus. Reference-guided brush fitting is
//! isolated from both standard engines and never consults the Noto masks.
use super::*;
use std::path::PathBuf;

#[derive(clap::Args)]
pub(crate) struct Args {
    #[arg(long)]
    root: PathBuf,
    #[arg(long)]
    ipamj: PathBuf,
    #[arg(long)]
    acgjm: PathBuf,
    #[arg(long)]
    noto: PathBuf,
    #[arg(long)]
    hentaigana: PathBuf,
    #[arg(long, default_value_t = 0)]
    start: usize,
    #[arg(long, default_value_t = 275)]
    end: usize,
}
#[derive(Deserialize)]
struct Row {
    src: String,
    #[serde(flatten)]
    input: Input,
}
#[derive(Deserialize)]
struct Saved {
    paths: Vec<BrushPath>,
}
struct Fonts {
    ipa: RefFont,
    gj: RefFont,
    noto: RefFont,
    kana: RefFont,
}
fn outline(
    font: &RefFont,
    cp: char,
    vs: Option<char>,
) -> Result<Option<(u32, kurbo::BezPath)>, String> {
    let gid = match vs {
        Some(selector) => font
            .ivs_entries()
            .get(&cp)
            .and_then(|v| v.iter().find(|(s, _)| *s == selector).map(|p| p.1)),
        None => font.glyph_id_by_char(cp),
    };
    let Some(gid) = gid else {
        return Ok(None);
    };
    Ok(Some((
        gid.to_u32(),
        font.extract_kage_outline(gid).map_err(|e| e.to_string())?,
    )))
}

fn parse_sequence(s: &str) -> Result<(char, Option<char>), String> {
    let decode = |v: &str| {
        crate::parse_codepoint(v)
            .ok()
            .and_then(char::from_u32)
            .ok_or_else(|| format!("invalid code point {v}"))
    };
    let mut seq = s.split('_');
    let cp = decode(seq.next().unwrap())?;
    let vs = seq.next().map(decode).transpose()?;
    if seq.next().is_some()
        || vs.is_some_and(|c| !matches!(c as u32, 0xfe00..=0xfe0f | 0xe0100..=0xe01ef))
    {
        return Err(format!("unsupported sequence {s}"));
    }
    Ok((cp, vs))
}

fn within_limit(paths: &[BrushPath]) -> bool {
    !paths.is_empty()
        && paths.len() <= 64
        && paths.iter().map(|p| p.curves.len()).sum::<usize>() <= 128
}

fn fit_mj(
    id: &str,
    outline: &kurbo::BezPath,
    glyph: &KageGlyph,
    meta: &mut Value,
) -> Option<Vec<BrushPath>> {
    let reference = rasterize_kage_path(outline, 128);
    if !reference.iter().any(|&v| v >= 128) || glyph.entries.is_empty() {
        return None;
    }
    let target = build_target_glyph(id, floats(&reference), ScriptHint::Unknown, 0.95, 1, false);
    let mut paths = pen::infer(&target, glyph, &reference, false);
    if !within_limit(&paths) || paint(&paths, 128, &mut vec![0; 128 * 128]).is_err() {
        return None;
    }
    pen::fit(&mut paths, &reference);
    quantize(&mut paths);
    let high = rasterize_kage_path(outline, trim::SIZE as u32);
    let mut cut = trim::split(&paths, &high);
    if within_limit(&cut) {
        pen::adjust(&mut cut, &reference, false, &[1.2, 0.6, 0.3]);
        quantize(&mut cut);
        let a = pen::draw(&paths, 128);
        let b = pen::draw(&cut, 128);
        if select::preserves_fit(&target, &reference, &b, &a) {
            paths = cut;
            meta["cut"] = json!(true);
        }
    }
    if let Some(next) = hook::recover(&paths, &high, &reference, &target) {
        paths = next;
        meta["hook"] = json!(true);
    }
    if let Some((next, changes)) = terminal::fit(&paths, &high, &reference, &target) {
        paths = next;
        meta["terminals"] = json!(changes.len());
    }
    Some(paths)
}

struct Record {
    masks: [Vec<u8>; 4],
    meta: Value,
}
fn render(row: &Row, fonts: &Fonts, saved: &BTreeMap<String, Saved>) -> Result<Record, String> {
    let r = &row.input;
    let (cp, vs) = parse_sequence(&r.cp)?;
    let gj = match row.src.as_str() {
        "0" => false,
        "1" => true,
        _ => return Err("unknown reference font".into()),
    };
    let font = if gj { &fonts.gj } else { &fonts.ipa };
    let (gid, path) = outline(font, cp, vs)?.ok_or("missing primary reference")?;
    if gid.to_string() != r.gid {
        return Err(format!("bad glyph id: {} vs {}", gid, r.gid));
    }
    let reference = rasterize_kage_path(&path, 256);
    let mut store = MemoryGlyphStore::new();
    for (name, value) in &r.deps {
        store.insert(name, value);
    }
    store.insert(&r.kage, &r.raw);
    let ex = expand_glyph(&store, &r.kage, 12);
    if !ex.missing_refs.is_empty() || ex.truncated_depth {
        return Err(format!("unresolved parts {:?}", ex.missing_refs));
    }
    let mut meta = json!({"id":r.kage,"gid":gid,"strokes":ex.strokes.len()});
    let standard = if ex.strokes.is_empty() {
        vec![0; 65536]
    } else {
        let path =
            render_strokes(&ex.strokes, &RenderOptions::default()).map_err(|e| e.to_string())?;
        rasterize_kage_path(&path, 256)
    };
    let kana = (0x1B001..=0x1B11E).contains(&(cp as u32));
    let mut noto = vec![0; 65536];
    if !gj
        && let Some((other, shape)) = outline(if kana { &fonts.kana } else { &fonts.noto }, cp, vs)?
    {
        noto = rasterize_kage_path(&shape, 256);
        if noto.iter().any(|&v| v >= 128) {
            meta["noto_gid"] = json!(other);
        }
    }
    let derived;
    let brush = if gj {
        saved.get(&r.gid).map(|s| &s.paths)
    } else {
        let glyph = KageGlyph {
            entries: ex
                .strokes
                .iter()
                .map(|s| KageEntry::Stroke(KageStroke::from_expanded_stroke(s)))
                .collect(),
        };
        derived = fit_mj(&r.kage, &path, &glyph, &mut meta);
        derived.as_ref()
    };
    let mut fitted = standard.clone();
    if let Some(paths) = brush {
        fitted.fill(0);
        paint(paths, 256, &mut fitted)?;
        meta["brush"] = json!(paths);
    } else if gj && cp != ' ' {
        return Err("missing GJ brush".into());
    }
    Ok(Record {
        masks: [reference, noto, standard, fitted],
        meta,
    })
}

pub(crate) fn run(args: Args) -> Result<(), String> {
    let load = |p: &Path, name: &str| RefFont::load(p, name).map_err(|e| e.to_string());
    let mut kana = load(&args.hentaigana, "Hentaigana")?;
    kana.ascender = kana.units_per_em() * 0.88;
    let fonts = Fonts {
        ipa: load(&args.ipamj, "IPAmj")?,
        gj: load(&args.acgjm, "GJ")?,
        noto: load(&args.noto, "Noto Serif JP")?,
        kana,
    };
    let out = args.root.join("renders");
    fs::create_dir_all(&out).map_err(|e| e.to_string())?;
    let mut start = std::time::Instant::now();
    for n in args.start..args.end {
        let input = |folder: &str| {
            fs::read(args.root.join(folder).join(format!("{n:03}.json"))).map_err(|e| e.to_string())
        };
        let rows: Vec<Row> =
            serde_json::from_slice(&input("chunks")?).map_err(|e| e.to_string())?;
        let saved: BTreeMap<String, Saved> = if rows.iter().any(|r| r.src == "1") {
            serde_json::from_slice(&input("saved")?).map_err(|e| e.to_string())?
        } else {
            BTreeMap::new()
        };
        let results = rows
            .par_iter()
            .map(|r| {
                render(r, &fonts, &saved)
                    .map_err(|e| format!("{} {}: {e}", r.input.cp, r.input.kage))
            })
            .collect::<Result<Vec<_>, _>>()?;
        for (i, name) in ["primary", "noto", "standard", "fitted"].iter().enumerate() {
            let masks = results
                .iter()
                .flat_map(|r| r.masks[i].iter().copied())
                .collect::<Vec<_>>();
            fs::write(out.join(format!("{n:03}-{name}.bin")), masks).map_err(|e| e.to_string())?;
        }
        let metadata = results.into_iter().map(|r| r.meta).collect::<Vec<_>>();
        fs::write(
            out.join(format!("{n:03}.json")),
            serde_json::to_vec(&metadata).map_err(|e| e.to_string())?,
        )
        .map_err(|e| e.to_string())?;
        eprintln!("{n:03} {} {:.2}", rows.len(), start.elapsed().as_secs_f32());
        start = std::time::Instant::now();
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exact_sequence_only() {
        assert_eq!(parse_sequence("U+4E00").unwrap(), ('一', None));
        assert_eq!(
            parse_sequence("U+4E00_U+E0102").unwrap(),
            ('一', char::from_u32(0xe0102))
        );
        for s in [
            "U+4E00_oops",
            "U+4E00_U+E0102_U+E0103",
            "U+304B_U+309A",
            "U+110000",
        ] {
            assert!(parse_sequence(s).is_err());
        }
    }
}
