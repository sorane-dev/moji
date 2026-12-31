use std::fs::{self, File, OpenOptions};
use std::io::{self, BufRead, BufReader, BufWriter, Read, Write};
use std::process::ExitCode;
use std::time::Instant;

use moji_handwriting::sources::{FontIds, add_font, add_kanjivg};
use moji_handwriting::{Index, IndexBuilder, Point, SearchOptions};
use serde::Deserialize;
use serde_json::json;

const USAGE: &str = "+handwriting build OUTPUT [--kanjivg XML | --font FONT | --figures FONT | --strokes NDJSON]...
handwriting search INDEX [DRAWING.json|-] [LIMIT] [MAX_DISTANCE]
handwriting eval INDEX LABELED.ndjson [MAX_DISTANCE]

DRAWING.json is an array of strokes, each an array of [x,y] points.
Each NDJSON line is {\"id\":\"漢\",\"strokes\":[...]} or uses a numeric \"codepoint\" instead of \"id\".";

const MAX_DRAWING_BYTES: usize = 1024 * 1024;
type CliResult<T> = Result<T, Box<dyn std::error::Error>>;

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("handwriting: {error}");
            ExitCode::FAILURE
        }
    }
}

fn run() -> CliResult<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    match args.first().map(String::as_str) {
        None | Some("-h" | "--help") => {
            println!("{USAGE}");
            #[cfg(feature = "handwriting-kage")]
            println!("handwriting build-cjk OUTPUT GLYPHWIKI_DUMP UNICODE_DATA [KANJIVG_XML]");
        }
        Some("build") if args.len() >= 4 => build(&args[1], &args[2..])?,
        Some("train-whitening") if (2..=4).contains(&args.len()) => {
            let lambda: f64 = args.get(2).map(|s| s.parse()).transpose()?.unwrap_or(1e-3);
            let glyphs: usize = args
                .get(3)
                .map(|s| s.parse())
                .transpose()?
                .unwrap_or(40_000);
            let t0 = Instant::now();
            let moments = moji_handwriting::ridge::Moments::from_synthetic(glyphs, 0x5EED_CAFE);
            let a_f64 = moments.invert_ridge(lambda)?;
            let bytes = moji_handwriting::ridge::save_sym_i16(&a_f64, &args[1])?;
            eprintln!(
                "saved synthetic ridge matrix ({} samples, lambda={lambda}, {bytes} bytes, {:.1}s) to {}",
                moments.count,
                t0.elapsed().as_secs_f64(),
                args[1]
            );
        }
        #[cfg(feature = "handwriting-kage")]
        Some("build-cjk") if (4..=5).contains(&args.len()) => build_cjk(&args[1..])?,
        Some("search") if (2..=5).contains(&args.len()) => {
            let index = open_index(&args[1])?;
            let source = args.get(2).map_or("-", String::as_str);
            let options = SearchOptions {
                limit: args.get(3).map(|n| n.parse()).transpose()?.unwrap_or(20),
                max_distance: args.get(4).map(|n| n.parse()).transpose()?,
            };
            let reader: Box<dyn Read> = if source == "-" {
                Box::new(io::stdin().lock())
            } else {
                Box::new(File::open(source)?)
            };
            let mut bytes = Vec::new();
            reader
                .take(MAX_DRAWING_BYTES as u64 + 1)
                .read_to_end(&mut bytes)?;
            if bytes.len() > MAX_DRAWING_BYTES {
                return Err("drawing exceeds 1 MiB".into());
            }
            let strokes: Vec<Vec<Point>> = serde_json::from_slice(&bytes)?;
            println!(
                "{}",
                serde_json::to_string(&index.search(&strokes, options)?)?
            );
        }
        Some("eval") if (3..=4).contains(&args.len()) => {
            let started = Instant::now();
            let index = open_index(&args[1])?;
            let load = started.elapsed();
            let mut report = evaluate(
                &index,
                &args[2],
                args.get(3).map(|n| n.parse()).transpose()?,
            )?;
            report["load_ms"] = json!(load.as_secs_f64() * 1000.0);
            report["index_bytes"] = json!(fs::metadata(&args[1])?.len());
            println!("{}", serde_json::to_string_pretty(&report)?);
        }
        _ => return Err(USAGE.into()),
    }
    Ok(())
}

fn open_index(path: &str) -> CliResult<Index> {
    Ok(Index::read(BufReader::new(File::open(path)?))?)
}

fn build(output: &str, sources: &[String]) -> CliResult<()> {
    let mut builder = IndexBuilder::default();
    let (sources, remainder) = sources.as_chunks::<2>();
    if !remainder.is_empty() {
        return Err("each source option takes one path".into());
    }
    for [option, path] in sources {
        let count = match option.as_str() {
            "--kanjivg" => add_kanjivg(&mut builder, &fs::read_to_string(path)?),
            "--font" => add_font(&mut builder, &fs::read(path)?, 0, FontIds::Unicode),
            "--figures" => add_font(&mut builder, &fs::read(path)?, 0, FontIds::FigureNames),
            "--strokes" => {
                visit_samples(path, |id, strokes| Ok(builder.add_strokes(id, &strokes)?))
            }
            option => return Err(format!("unknown source option {option}").into()),
        }
        .map_err(|error| format!("{path}: {error}"))?;
        if count == 0 {
            return Err(format!("{path} contains no matching glyphs").into());
        }
        eprintln!("{path}: {count} templates imported");
    }
    write_index(output, builder.build())
}

#[cfg(feature = "handwriting-kage")]
fn build_cjk(args: &[String]) -> CliResult<()> {
    let mut builder = IndexBuilder::default();
    if let Some(kanjivg) = args.get(3) {
        add_kanjivg(&mut builder, &fs::read_to_string(kanjivg)?)?;
    }
    let dump = std::path::Path::new(&args[1]);
    let store = moji_kage_format::load_dump_file(dump)?;
    let coverage = moji_handwriting::sources::add_glyphwiki_cjk(
        &mut builder,
        &store,
        &fs::read_to_string(&args[2])?,
        (args[1].ends_with(".tar.gz") || args[1].ends_with(".tgz")).then_some(dump),
    )?;
    write_index(&args[0], builder.build())?;
    println!("{}", serde_json::to_string_pretty(&coverage)?);
    Ok(())
}

fn write_index(output: &str, index: Index) -> CliResult<()> {
    let file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(output)?;
    let mut writer = BufWriter::new(file);
    let result = index.write(&mut writer).and_then(|()| writer.flush());
    drop(writer);
    if let Err(error) = result {
        let _ = fs::remove_file(output);
        return Err(error.into());
    }
    eprintln!(
        "{} glyph IDs, {} distinct templates",
        index.len(),
        index.template_count()
    );
    Ok(())
}

#[derive(Deserialize)]
struct Sample {
    id: Option<String>,
    codepoint: Option<u32>,
    strokes: Vec<Vec<Point>>,
}

fn visit_samples(
    path: &str,
    mut visit: impl FnMut(String, Vec<Vec<Point>>) -> CliResult<()>,
) -> CliResult<usize> {
    let mut file = BufReader::new(File::open(path)?);
    let mut line = String::new();
    let mut number = 0;
    let mut count = 0;
    loop {
        line.clear();
        if file
            .by_ref()
            .take(MAX_DRAWING_BYTES as u64 + 1)
            .read_line(&mut line)?
            == 0
        {
            break;
        }
        number += 1;
        let handle = || -> CliResult<Option<Sample>> {
            if line.len() > MAX_DRAWING_BYTES {
                return Err("sample exceeds 1 MiB".into());
            }
            if line.trim().is_empty() {
                return Ok(None);
            }
            Ok(Some(serde_json::from_str(&line)?))
        };
        if let Some(sample) = handle().map_err(|error| format!("line {number}: {error}"))? {
            let id = match (sample.id, sample.codepoint) {
                (Some(id), None) if !id.is_empty() => Some(id),
                (None, Some(value)) => char::from_u32(value).map(|ch| ch.to_string()),
                _ => None,
            }
            .ok_or_else(|| format!("line {number}: expected id or Unicode codepoint"))?;
            visit(id, sample.strokes).map_err(|error| format!("line {number}: {error}"))?;
            count += 1;
        }
    }
    Ok(count)
}

fn evaluate(index: &Index, path: &str, max_distance: Option<f32>) -> CliResult<serde_json::Value> {
    let options = SearchOptions {
        limit: 20,
        max_distance,
    };
    let mut covered = 0;
    let mut shortlist_hits = 0;
    let mut hits = [0; 3];
    let mut wrong_first = 0;
    let mut empty = 0;
    let mut mrr = 0.0;
    let mut changed = 0;
    let mut times = Vec::new();
    let count = visit_samples(path, |id, mut strokes| {
        covered += usize::from(index.contains(&id));
        let started = Instant::now();
        let results = index.search(&strokes, options)?;
        times.push(started.elapsed().as_secs_f64() * 1000.0);
        shortlist_hits += usize::from(index.shortlist_contains(&strokes, &id)?);
        if let Some(rank) = results
            .iter()
            .position(|result| result.id == id)
            .map(|pos| pos + 1)
        {
            mrr += 1.0 / rank as f64;
            for (hits, end) in hits.iter_mut().zip([1, 5, 20]) {
                *hits += usize::from(rank <= end);
            }
        }
        match results.first() {
            None => empty += 1,
            Some(first) if first.id != id => wrong_first += 1,
            Some(_) => {}
        }
        strokes.reverse();
        for stroke in &mut strokes {
            stroke.reverse();
        }
        changed += usize::from(results != index.search(&strokes, options)?);
        Ok(())
    })
    .map_err(|error| format!("{path}: {error}"))?;
    if count == 0 {
        return Err("no evaluation samples".into());
    }
    times.sort_unstable_by(f64::total_cmp);
    Ok(json!({
        "glyph_ids": index.len(), "templates": index.template_count(),
        "samples": count, "covered_samples": covered, "max_distance": max_distance,
        "shortlist_recall": shortlist_hits,
        "top1": hits[0], "top5": hits[1], "top20": hits[2], "mrr_at_20": mrr / count as f64,
        "wrong_first": wrong_first, "no_candidates": empty,
        "changed_by_reversing_stroke_order_and_direction": changed,
        "p50_ms": times[(times.len() - 1) / 2],
        "p95_ms": times[(times.len() * 95).div_ceil(100) - 1],
    }))
}
