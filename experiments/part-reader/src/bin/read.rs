//! Read a black print on a white em square, or run a fixed set of ink masks.
//! The optional character is a deny-list entry. It never selects a glyph.
use flate2::read::GzDecoder;
use moji_part_reader::Reader;
use serde_json::{Value, json};
use std::{
    env,
    fs::File,
    io::{self, BufRead, BufReader, Read, Write},
    path::Path,
};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;
const SIDE: usize = 128;
const FRAME: usize = SIDE * SIDE;

fn mask(path: &Path) -> Result<Vec<u8>> {
    let mut decoder = png::Decoder::new(BufReader::new(File::open(path)?));
    decoder.set_transformations(png::Transformations::normalize_to_color8());
    let mut r = decoder.read_info()?;
    if r.info().width != SIDE as u32 || r.info().height != SIDE as u32 {
        return Err("expected a 128×128 dark impression".into());
    }
    let mut raw = vec![0u8; r.output_buffer_size().ok_or("png size")?];
    let frame = r.next_frame(&mut raw)?;
    let mut ink = Vec::with_capacity(FRAME);
    for p in raw[..frame.buffer_size()].chunks_exact(frame.color_type.samples()) {
        let (paper, alpha) = match *p {
            [gray] => (u32::from(gray), 255),
            [gray, a] => (u32::from(gray), u32::from(a)),
            [red, g, b] | [red, g, b, _] => (
                (299 * u32::from(red) + 587 * u32::from(g) + 114 * u32::from(b) + 500) / 1000,
                u32::from(p.get(3).copied().unwrap_or(255)),
            ),
            _ => return Err("png color".into()),
        };
        ink.push((((255 - paper) * alpha + 127) / 255) as u8);
    }
    if ink.len() != FRAME {
        return Err("png frame".into());
    }
    Ok(ink)
}

fn batch(
    reader: &Reader,
    raw: &str,
    codes: &str,
    mode: &str,
    limit: Option<usize>,
    replay: Option<&str>,
) -> Result<()> {
    let mut inputs = BufReader::new(File::open(raw)?);
    let mut pairs = replay
        .map(File::create_new)
        .transpose()?
        .map(io::BufWriter::new);
    let mut out = io::BufWriter::new(io::stdout().lock());
    let mut frame = [0; FRAME];
    for (i, code) in std::fs::read_to_string(codes)?.lines().enumerate() {
        if let Some(n) = limit
            && i >= n
        {
            return Ok(());
        }
        let code = code.parse::<u32>()?;
        char::from_u32(code).ok_or("invalid exclusion")?;
        inputs.read_exact(&mut frame)?;
        let row = if limit.is_some() {
            reader.fingerprint(&frame)?
        } else if mode == "--recover" {
            match reader.recover(&frame, Some(code)) {
                Ok(pairs) => json!({"omit":code,"pairs":pairs}),
                Err(e) => json!({"omit":code,"error":e}),
            }
        } else if mode == "--divisions" {
            match reader.divisions(&frame, Some(code)) {
                Ok((horizontal, entries)) => {
                    json!({"omit":code,"horizontal":horizontal,"entries":entries})
                }
                Err(e) => json!({"omit":code,"error":e}),
            }
        } else if mode == "--paper" {
            match reader.paper_features(&frame) {
                Ok(v) => json!({"code":code,"paper":v}),
                Err(e) => json!({"code":code,"error":e}),
            }
        } else {
            let scan = match mode {
                "--short" => Reader::recognize,
                "--spaced" => Reader::spaced,
                "--guarded" => Reader::guarded,
                "--adaptive" => Reader::adaptive,
                "--control" => Reader::control,
                _ => Reader::read,
            };
            match scan(reader, &frame, None, Some(code)) {
                Ok(mut v) => {
                    let choices = if matches!(mode, "--choices" | "--all-choices") {
                        Some(alternatives(
                            reader,
                            &frame,
                            &v,
                            Some(code),
                            mode == "--all-choices",
                            false,
                        )?)
                    } else {
                        None
                    };
                    v.ink.clear();
                    let mut result = serde_json::to_value(v)?;
                    if let Some(c) = choices {
                        result["alternatives"] = serde_json::to_value(c)?;
                    }
                    result["omit"] = json!(code);
                    result
                }
                Err(e) => json!({"omit":code,"error":e}),
            }
        };
        if mode == "--recover"
            && let Some(dst) = &mut pairs
        {
            for i in 0..3 {
                if let Some(text) = row["pairs"][i]["trial"]["kage"].as_str() {
                    dst.write_all(&reader.replay(text, Some(code))?)?;
                } else {
                    dst.write_all(&[0; FRAME * 2])?;
                }
            }
        } else if let Some(dst) = &mut pairs {
            if let Some(text) = row.pointer("/trials/0/kage").and_then(Value::as_str) {
                dst.write_all(&reader.replay(text, Some(code))?)?;
            } else {
                dst.write_all(&[0; FRAME * 2])?;
            }
        }
        if matches!(mode, "--choices" | "--all-choices")
            && let Some(dst) = &mut pairs
        {
            // Five pairs of Mincho/Gothic masks per input, including blank
            // slots. Only replay text actually returned by the trial.
            for j in 0..2 {
                for rank in 0..2 {
                    if let Some(kage) = row["alternatives"][j][rank]["trial"]["kage"].as_str() {
                        dst.write_all(&reader.replay(kage, Some(code))?)?;
                    } else {
                        dst.write_all(&[0; FRAME * 2])?;
                    }
                }
            }
        }
        serde_json::to_writer(&mut out, &row)?;
        writeln!(out)?;
        if (i + 1) % 64 == 0 {
            eprintln!("Read {} masks", i + 1);
        }
    }
    if inputs.read(&mut frame)? > 0 {
        return Err("unused inputs".into());
    }
    if let Some(mut dst) = pairs {
        dst.flush()?;
    }
    out.flush()?;
    Ok(())
}

// Re-open the proposed KAGE rather than trusting the cached measures.
// This audit also runs the full Book pen, unseen by the placement search.
fn inspect(reader: &Reader, path: &str) -> Result<()> {
    let mut out = io::BufWriter::new(io::stdout().lock());
    for line in BufReader::new(File::open(path)?).lines() {
        let row: Value = serde_json::from_str(&line?)?;
        let code = u32::try_from(row["omit"].as_u64().ok_or("invalid code")?)?;
        if row["error"].is_string() && row.get("trials").is_none() {
            serde_json::to_writer(&mut out, &json!({"code":code,"review":null}))?;
            writeln!(out)?;
            continue;
        }
        let parts = serde_json::from_value(row["trials"][0]["draft"]["parts"].clone())?;
        let proof = reader.proof(parts, 0, Some(code))?;
        if proof["root"] != row["trials"][0]["kage"] {
            return Err("wrong root".into());
        }
        serde_json::to_writer(&mut out, &json!({"code":code,"review":proof["review"]}))?;
        writeln!(out)?;
    }
    out.flush()?;
    Ok(())
}

fn proposal(reader: &Reader, path: &str) -> Result<()> {
    let mut out = io::BufWriter::new(io::stdout().lock());
    for line in BufReader::new(File::open(path)?).lines() {
        let row: Value = serde_json::from_str(&line?)?;
        let code = u32::try_from(row["omit"].as_u64().ok_or("invalid code")?)?;
        let result = if row["error"].is_string() {
            json!({"code":code,"error":row["error"]})
        } else {
            let axis = usize::try_from(row["axis"].as_u64().ok_or("missing axis")?)?;
            let d = serde_json::from_value(row["trials"][0]["draft"].clone())?;
            let x = reader.proposal_features(&d, axis, Some(code))?;
            json!({"code":code,"proposal":x})
        };
        serde_json::to_writer(&mut out, &result)?;
        writeln!(out)?;
    }
    out.flush()?;
    Ok(())
}

fn polish(reader: &Reader, strength: &str, raw: &str, path: &str, pairs: &str) -> Result<()> {
    let pressure = if strength == "adaptive" {
        None
    } else {
        Some(strength.parse::<f64>()?)
    };
    let mut inputs = BufReader::new(File::open(raw)?);
    let mut dst = io::BufWriter::new(File::create_new(pairs)?);
    let mut out = io::BufWriter::new(io::stdout().lock());
    let mut frame = [0; FRAME];
    for (i, line) in BufReader::new(File::open(path)?).lines().enumerate() {
        let mut row: Value = serde_json::from_str(&line?)?;
        let code = u32::try_from(row["omit"].as_u64().ok_or("missing code")?)?;
        inputs.read_exact(&mut frame)?;
        if row["error"].is_string() {
            dst.write_all(&[0; FRAME * 2])?;
        } else {
            let axis = usize::try_from(row["axis"].as_u64().ok_or("missing axis")?)?;
            let item = serde_json::from_value(row["trials"][0].clone())?;
            let result = if let Some(w) = pressure {
                reader
                    .polish(&frame, item, axis, Some(code), w)
                    .ok_or("failed to polish")?
            } else {
                let (trial, score) = reader.adapt(&frame, item, axis, Some(code))?;
                row["contact"] = json!(score);
                trial
            };
            dst.write_all(&reader.replay(&result.kage, Some(code))?)?;
            row["trials"][0] = serde_json::to_value(result)?;
        }
        serde_json::to_writer(&mut out, &row)?;
        writeln!(out)?;
        if (i + 1) % 128 == 0 {
            eprintln!("polished {}", i + 1)
        }
    }
    if inputs.read(&mut frame)? > 0 {
        return Err("unused inputs".into());
    }
    out.flush()?;
    dst.flush()?;
    Ok(())
}

fn alternatives(
    reader: &Reader,
    frame: &[u8],
    hit: &moji_part_reader::Readout,
    omit: Option<u32>,
    include_unflagged: bool,
    full: bool,
) -> Result<[Vec<Value>; 2]> {
    let t = &hit.trials[0];
    // Show up to two distinct other component classes per flagged
    // side. Refit both rectangles and keep only printable definitions.
    // Neither candidate replaces the reader's first proposal.
    let mut choices = [Vec::new(), Vec::new()];
    if let Some(note) = &hit.inspection {
        for (j, list) in choices.iter_mut().enumerate() {
            if !include_unflagged && !note.check[j] {
                continue;
            }
            let group = &hit.parts[j];
            let selected = group
                .iter()
                .find(|hit| hit.placement.name == t.draft.parts[j].name)
                .ok_or("missing selected component")?;
            let mut seen = vec![selected.scalar];
            for alternative in group {
                if seen.contains(&alternative.scalar) {
                    continue;
                }
                let mut parts = t.draft.parts.clone();
                parts[j] = alternative.placement.clone();
                let Ok(candidate) = reader.place_ink(frame, parts, hit.axis, omit) else {
                    continue;
                };
                let Ok(drawing) = reader.proof(candidate.draft.parts.clone(), 0, omit) else {
                    continue;
                };
                if drawing["root"] != candidate.kage {
                    return Err("wrong printed pair".into());
                }
                seen.push(alternative.scalar);
                list.push(if full {
                    json!({"trial":candidate,"proof":drawing})
                } else {
                    json!({"trial":candidate,"review":drawing["review"]})
                });
                if list.len() >= 2 {
                    break;
                }
            }
        }
    }
    Ok(choices)
}

fn single(reader: &Reader, mode: &str, src: &str, exclude: Option<&String>) -> Result<Value> {
    let omit = if let Some(code) = exclude {
        let mut chars = code.chars();
        let one = chars.next().ok_or("empty exclusion")?;
        if chars.next().is_some() {
            return Err("one character only".into());
        }
        Some(one as u32)
    } else {
        None
    };
    let frame = mask(Path::new(src))?;
    if mode == "--png-recover" {
        let proposals = reader.recover(&frame, omit)?;
        let mut drafts = vec![];
        for item in proposals.into_iter().take(3) {
            let proof = if let Some(t) = &item.trial {
                Some(reader.proof(t.draft.parts.clone(), 0, omit)?)
            } else {
                None
            };
            drafts.push(json!({"reading":item,"proof":proof}));
        }
        return Ok(json!({"mode":mode,"alternatives":drafts,"omit":omit,"review_only":true}));
    }
    let scan = match mode {
        "--png" => Reader::read,
        "--png-reread" => Reader::reread,
        "--png-control" => Reader::control,
        "--png-spaced" => Reader::spaced,
        "--png-guarded" => Reader::guarded,
        "--png-adaptive" => Reader::adaptive,
        _ => return Err("unknown PNG placement mode".into()),
    };
    let hit = scan(reader, &frame, None, omit)?;
    let t = &hit.trials[0];
    let proof = reader.proof(t.draft.parts.clone(), 0, omit)?;
    let choices = if mode == "--png" {
        alternatives(reader, &frame, &hit, omit, false, true)?
    } else {
        [vec![], vec![]]
    };
    let layout = if hit.axis == 0 { "lr" } else { "tb" };
    Ok(json!({
        "mode":mode,
        "contact":hit.contact,
        "proof":proof,
        "trial":t,
        "layout":layout,
        "inspection":hit.inspection,
        "alternatives":choices,
        "omit":omit,
        "review_only":true
    }))
}

fn main() -> Result<()> {
    let args: Vec<_> = env::args().skip(1).collect();
    const USAGE: &str = "usage: read LIB.gz (--png[-control|-reread|-recover|-spaced|-guarded|-adaptive] GLYPH.png [EXCLUDE] | --batch/--recover/--divisions/--choices/--all-choices/--short/--control/--spaced/--guarded/--adaptive RAW DECIMAL_CODES [PAIR_FILE] | --fingerprint RAW DECIMAL_CODES LIMIT | --polish STRENGTH_OR_adaptive RAW SPACED.jsonl PAIR_FILE | --proposal SPACED.jsonl | --paper RAW DECIMAL_CODES | --inspect RESULTS.jsonl | --reference DUMP DECIMAL_CODES)";
    let mut bytes = Vec::new();
    GzDecoder::new(File::open(args.first().ok_or(USAGE)?)?)
        .take(48 * 1024 * 1024 + 1)
        .read_to_end(&mut bytes)?;
    let reader = Reader::load(&bytes)?;
    drop(bytes);
    match &args[1..] {
        [op, dump, codes] if op == "--reference" => {
            let store = moji_kage_format::load_dump_with_history(Path::new(dump))?;
            let mut out = io::BufWriter::new(io::stdout().lock());
            for s in std::fs::read_to_string(codes)?.lines() {
                let code = s.parse::<u32>()?;
                let review = reader.reference(&store, code)?;
                serde_json::to_writer(&mut out, &json!({"code":code,"review":review}))?;
                writeln!(out)?;
            }
            out.flush()?;
            Ok(())
        }
        [op, w, input, trials, pairs] if op == "--polish" => {
            polish(&reader, w, input, trials, pairs)
        }
        [op, p] if op == "--proposal" => proposal(&reader, p),
        [op, p] if op == "--inspect" => inspect(&reader, p),
        [op, p] | [op, p, _] if op == "--png" || op.starts_with("--png-") => {
            let proof = single(&reader, op, p, args.get(3))?;
            serde_json::to_writer(io::stdout().lock(), &proof)?;
            println!();
            Ok(())
        }
        [op, raw, codes] if op == "--short" || op == "--paper" || op == "--divisions" => {
            batch(&reader, raw, codes, op, None, None)
        }
        [op, raw, codes] | [op, raw, codes, _]
            if op == "--batch"
                || op == "--recover"
                || op == "--choices"
                || op == "--all-choices"
                || op == "--control"
                || op == "--spaced"
                || op == "--guarded"
                || op == "--adaptive" =>
        {
            batch(
                &reader,
                raw,
                codes,
                op,
                None,
                args.get(4).map(String::as_str),
            )
        }
        [op, raw, codes, n] if op == "--fingerprint" => {
            batch(&reader, raw, codes, op, Some(n.parse()?), None)
        }
        _ => Err(USAGE.into()),
    }
}
