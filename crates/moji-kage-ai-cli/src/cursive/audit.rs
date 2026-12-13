//! Compare the same inferred brush before and after removing unsupported runs.
//! The regular fit-cursive experiment also changes the curve geometry and radii.
use super::*;
use std::io::{BufWriter, Write};

fn measure(t: &TargetGlyph, refs: &[Vec<u8>; 2], ink: &[Vec<u8>; 2]) -> Value {
    let q = quality(t, &ink[0]);
    let (iou, soft) = compute_ious(&ink[0], &refs[0]);
    json!({
        "iou":iou, "soft":soft, "iou256":compute_ious(&ink[1], &refs[1]).0,
        "cc_diff":q.cc_diff, "topology":q.topology, "connectivity":q.connectivity,
        "distant":distant_ink(t,&ink[0]),"holes":count_enclosed_counters(&ink[0],128).0,
    })
}

#[derive(Deserialize)]
struct Brush {
    version: u32,
    paths: Vec<BrushPath>,
}

#[derive(Deserialize)]
struct Selected {
    kage: String,
    cp: String,
    gid: String,
    standard: Value,
    selection: Value,
    brush: Option<Brush>,
}

fn compare(
    font: &RefFont,
    row: &Input,
    previews: Option<&Path>,
    selected: Option<&Selected>,
    recover_hooks: bool,
    fit_terminals: bool,
) -> Result<Value, String> {
    let Prepared {
        cp,
        path,
        refs,
        t,
        store,
        flat,
        ..
    } = prepare(font, row)?;
    let source = standard(&store, &row.raw)?;
    let inferred;
    let base = if let Some(item) = selected {
        if item.kage != row.kage
            || item.cp != row.cp
            || item.gid != row.gid
            || item.standard != json!({"raw":row.raw,"deps":row.deps})
        {
            return Err("stale or out-of-order selection".into());
        }
        match (&item.brush, item.selection["mode"].as_str()) {
            (None, Some("source")) => &[][..],
            (Some(b), Some(mode)) if mode != "source" && b.version == 1 && !b.paths.is_empty() => {
                &b.paths[..]
            }
            _ => return Err("invalid brush selection".into()),
        }
    } else {
        let glyph = parse_kage_doc(&flat.to_kage_string()).map_err(|e| format!("{e:?}"))?;
        let mut paths = pen::infer(&t, &glyph, &refs[0], false);
        if paths.is_empty() {
            return Err("empty pen inference".into());
        }
        paint(&paths, 128, &mut vec![0; 128 * 128])?;
        pen::fit(&mut paths, &refs[0]);
        quantize(&mut paths);
        inferred = paths;
        &inferred[..]
    };
    paint(base, 128, &mut vec![0; 128 * 128])?;
    let high = rasterize_kage_path(&path, trim::SIZE as u32);
    let cut = trim::split(base, &high);
    // Standard-only selections have no pen path to split. Retain both rasters.
    let masks = |paths: &[BrushPath]| {
        if base.is_empty() {
            source.clone()
        } else {
            [128, 256].map(|n| pen::draw(paths, n))
        }
    };
    let before = masks(base);
    let after = masks(&cut);
    let mut result = json!({"id":row.kage, "cp":row.cp,"holes":count_enclosed_counters(&refs[0],128).0,
        "source":measure(&t,&refs,&source), "before":measure(&t,&refs,&before), "cut":measure(&t,&refs,&after),
        "paths":cut.len(),"curves":cut.iter().map(|p|p.curves.len()).sum::<usize>()});
    let mut hook_image = None;
    let mut hooked = None;
    if recover_hooks && let Some(paths) = hook::recover(base, &high, &refs[0], &t) {
        let candidate = masks(&paths);
        result["hook"] = measure(&t, &refs, &candidate);
        result["hook_brush"] = json!({"version":1,"paths":paths});
        if previews.is_some() {
            hook_image = Some(image(&candidate[1]));
        }
        hooked = Some(paths);
    }
    let mut terminal_image = None;
    if fit_terminals
        && let Some((paths, changes)) =
            terminal::fit(hooked.as_deref().unwrap_or(base), &high, &refs[0], &t)
    {
        let candidate = masks(&paths);
        result["terminal"] = measure(&t, &refs, &candidate);
        result["terminal_brush"] = json!({"version":1,"paths":paths});
        result["changes"] = json!(changes);
        if previews.is_some() {
            terminal_image = Some(image(&candidate[1]));
        }
    }
    if let Some(folder) = previews {
        let mut images = json!({"reference":image(&refs[1]),"source":image(&source[1]),"before":image(&before[1]),"cut":image(&after[1])});
        if let Some(data) = hook_image {
            images["hook"] = json!(data);
        }
        if let Some(data) = terminal_image {
            images["terminal"] = json!(data);
        }
        fs::write(folder.join(format!("{cp:X}.json")), images.to_string())
            .map_err(|e| e.to_string())?;
        result["base_brush"] = json!({"version":1,"paths":base});
        result["cut_brush"] = json!({"version":1,"paths":cut});
    }
    Ok(result)
}

pub(crate) fn run(
    input: &Path,
    acgjm: &Path,
    out: &Path,
    previews: bool,
    selected: Option<&Path>,
    recover_hooks: bool,
    fit_terminals: bool,
) -> Result<(), String> {
    let font = RefFont::load(acgjm, "acgjm").map_err(|e| e.to_string())?;
    let rows = read_rows(input, &font, true)?;
    let picks: Option<Vec<Selected>> = match selected {
        Some(file) => Some(
            serde_json::from_slice(&fs::read(file).map_err(|e| e.to_string())?)
                .map_err(|e| e.to_string())?,
        ),
        None => None,
    };
    if picks.as_ref().is_some_and(|v| v.len() != rows.len()) {
        return Err("selection count mismatch".into());
    }
    fs::create_dir_all(out).map_err(|e| e.to_string())?;
    let folder = out.join("previews");
    if previews {
        fs::create_dir_all(&folder).map_err(|e| e.to_string())?;
    }
    let mut file =
        BufWriter::new(fs::File::create(out.join("audit.jsonl")).map_err(|e| e.to_string())?);
    let mut count = 0;
    for chunk in rows.chunks(64) {
        let records: Vec<_> = chunk
            .par_iter()
            .enumerate()
            .map(|(i, r)| {
                compare(
                    &font,
                    r,
                    previews.then_some(folder.as_path()),
                    picks.as_ref().map(|p| &p[count + i]),
                    recover_hooks,
                    fit_terminals,
                )
                .map_err(|e| format!("{}: {e}", r.kage))
            })
            .collect::<Result<_, _>>()?;
        for record in records {
            writeln!(file, "{record}").map_err(|e| e.to_string())?;
        }
        file.flush().map_err(|e| e.to_string())?;
        count += chunk.len();
        eprintln!("{count}/{}", rows.len());
    }
    Ok(())
}
