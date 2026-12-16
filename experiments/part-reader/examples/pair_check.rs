//! A dictionary coverage check, independent of reading/ranking.
//! Read one [excluded scalar,axis,[exact name,exact name]] per input line,
//! then attempt each reference and its descendants on a standard split.
//! These labelled examples never participate in model inference.
use flate2::read::GzDecoder;
use moji_part_reader::Reader;
use serde_json::json;
use std::fs::File;
use std::io::{self, BufRead, Read, Write};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut bytes = Vec::new();
    GzDecoder::new(File::open(
        std::env::args().nth(1).ok_or("need a dictionary")?,
    )?)
    .take(48 * 1024 * 1024 + 1)
    .read_to_end(&mut bytes)?;
    let reader = Reader::load(&bytes)?;
    let mut out = io::BufWriter::new(io::stdout().lock());
    for line in io::stdin().lock().lines() {
        let (code, axis, labels): (u32, usize, [String; 2]) = serde_json::from_str(&line?)?;
        if axis > 1 || char::from_u32(code).is_none() {
            return Err("unknown layout or character".into());
        }
        let rects = if axis == 0 {
            [[6, 6, 55, 116], [67, 6, 55, 116]]
        } else {
            [[6, 6, 116, 55], [6, 67, 116, 55]]
        };
        let mut parts = Vec::new();
        let mut ok = [false, false];
        for (i, key) in labels.iter().enumerate() {
            let stem = key
                .split(['-', '@'])
                .next()
                .and_then(|s| s.strip_prefix('u'))
                .ok_or("not a labelled component")?;
            let name = u32::from_str_radix(stem, 16)?;
            if let Ok(choices) = reader.variants(name, 2 * axis + i, rects[i], Some(code))
                && let Some(p) = choices.into_iter().find(|p| p.name == *key)
            {
                parts.push(p);
                ok[i] = true;
            }
        }
        let mut printed = false;
        if parts.len() == 2 {
            let proof = reader.proof(parts, 0, Some(code))?;
            if labels.iter().any(|n| !proof["dependencies"][n].is_string())
                || proof["paths"].as_array().is_none_or(|a| {
                    a.len() != 3 || a.iter().any(|s| s.as_str().is_none_or(str::is_empty))
                })
            {
                return Err("the requested pair did not survive".into());
            }
            let p = reader.replay(proof["root"].as_str().ok_or("missing root")?, Some(code))?;
            printed = p.len() == 2 * 128 * 128
                && p.as_chunks::<{ 128 * 128 }>()
                    .0
                    .iter()
                    .all(|q| q.iter().any(|&v| v > 0));
        }
        writeln!(out, "{}", json!({"code":code,"found":ok,"printed":printed}))?;
    }
    out.flush()?;
    Ok(())
}
