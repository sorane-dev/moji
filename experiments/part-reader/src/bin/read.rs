//! Read a black print on a white em square, or run a fixed set of ink masks.
//! The optional character is a deny-list entry. It never selects a glyph.
use flate2::read::GzDecoder;
use moji_part_reader::Reader;
use serde_json::{Value, json};
use std::{
    env,
    fs::File,
    io::{self, BufReader, Read, Write},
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
        } else {
            let scan = match mode {
                "--short" => Reader::recognize,
                "--control" => Reader::control,
                _ => Reader::read,
            };
            match scan(reader, &frame, None, Some(code)) {
                Ok(mut v) => {
                    v.ink.clear();
                    let mut result = serde_json::to_value(v)?;
                    result["omit"] = json!(code);
                    result
                }
                Err(e) => json!({"omit":code,"error":e}),
            }
        };
        if let Some(dst) = &mut pairs {
            if let Some(text) = row.pointer("/trials/0/kage").and_then(Value::as_str) {
                dst.write_all(&reader.replay(text, Some(code))?)?;
            } else {
                dst.write_all(&[0; FRAME * 2])?;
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

fn single(reader: &Reader, src: &str, exclude: Option<&String>) -> Result<Value> {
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
    let hit = reader.read(&frame, None, omit)?;
    let t = &hit.trials[0];
    let proof = reader.proof(t.draft.parts.clone(), 0, omit)?;
    Ok(
        json!({"proof":proof,"trial":t,"layout":if hit.axis==0{"lr"}else{"tb"},"omit":omit,"review_only":true}),
    )
}

fn main() -> Result<()> {
    let args: Vec<_> = env::args().skip(1).collect();
    const USAGE: &str = "usage: read LIB.gz (--png GLYPH.png [EXCLUDE] | --batch/--short/--control RAW DECIMAL_CODES [PAIR_FILE] | --fingerprint RAW DECIMAL_CODES LIMIT)";
    let mut bytes = Vec::new();
    GzDecoder::new(File::open(args.first().ok_or(USAGE)?)?)
        .take(48 * 1024 * 1024 + 1)
        .read_to_end(&mut bytes)?;
    let reader = Reader::load(&bytes)?;
    drop(bytes);
    match &args[1..] {
        [op, p] | [op, p, _] if op == "--png" => {
            let proof = single(&reader, p, args.get(3))?;
            serde_json::to_writer(io::stdout().lock(), &proof)?;
            println!();
            Ok(())
        }
        [op, raw, codes] if op == "--short" => batch(&reader, raw, codes, op, None, None),
        [op, raw, codes] | [op, raw, codes, _] if op == "--batch" || op == "--control" => batch(
            &reader,
            raw,
            codes,
            op,
            None,
            args.get(4).map(String::as_str),
        ),
        [op, raw, codes, n] if op == "--fingerprint" => {
            batch(&reader, raw, codes, op, Some(n.parse()?), None)
        }
        _ => Err(USAGE.into()),
    }
}
