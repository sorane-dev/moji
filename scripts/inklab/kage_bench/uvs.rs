//! Resolve each audited MJ pair through the compiled base cmap and format 14.
//! Keep missing mappings visible. A base codepoint is never a substitute for
//! an absent sequence. Only unique reference glyphs are paired by the audit.
use moji_kage_eval::{RefFont, metrics::compute_ious, rasterize_kage_path};
use skrifa::GlyphId;
use std::{
    collections::{BTreeSet, HashMap},
    env,
    error::Error,
    fs::{File, read_to_string},
    io::{BufWriter, Write},
    path::PathBuf,
};

type Result<T> = std::result::Result<T, Box<dyn Error>>;
fn character(x: &str) -> Option<char> {
    char::from_u32(u32::from_str_radix(x.strip_prefix("U+")?, 16).ok()?)
}
fn resolve(font: &RefFont, base: &str, tag: &str) -> Option<GlyphId> {
    let c = character(base)?;
    if tag == "base" {
        return font.glyph_id_by_char(c);
    }
    let selector = character(tag)?;
    font.ivs_entries()
        .get(&c)?
        .iter()
        .find(|t| t.0 == selector)
        .map(|t| t.1)
}
fn read_pair(
    font: &RefFont,
    cache: &mut HashMap<u32, Vec<u8>>,
    a: GlyphId,
    b: GlyphId,
) -> Result<f64> {
    for id in [a, b] {
        if let std::collections::hash_map::Entry::Vacant(v) = cache.entry(id.to_u32()) {
            let z = font.extract_kage_outline(id)?;
            if z.is_empty() {
                return Err(format!("empty {id}").into());
            }
            v.insert(rasterize_kage_path(&z, 128));
        }
    }
    Ok(compute_ious(&cache[&a.to_u32()], &cache[&b.to_u32()]).0)
}
fn main() -> Result<()> {
    let args: Vec<PathBuf> = env::args_os().skip(1).map(PathBuf::from).collect();
    let [pairs, reference, output, tsv]: &[_; 4] = args
        .as_slice()
        .try_into()
        .map_err(|_| "uvs PAIRS_TSV IPAMJ FONT OUT")?;
    let refs = RefFont::load(reference, "IPAmj")?;
    let font = RefFont::load(output, "candidate")?;
    let mut out = BufWriter::new(File::create(tsv)?);
    writeln!(out, "base\ta\tb\tref\tink\tleft\tright\tcollapsed")?;
    let mut rc = HashMap::new();
    let mut oc = HashMap::new();
    let mut bases = BTreeSet::new();
    let (mut n, mut absent, mut flagged) = (0, 0, 0);
    for line in read_to_string(pairs)?.lines().skip(1) {
        let f: Vec<_> = line.split('\t').collect();
        let (c, a, b) = (f[0], f[1], f[4]);
        let u = resolve(&refs, c, a).ok_or("source A")?;
        let v = resolve(&refs, c, b).ok_or("source B")?;
        assert_eq!(u.to_u32(), f[2].parse::<u32>()?);
        assert_eq!(v.to_u32(), f[5].parse::<u32>()?);
        let x = read_pair(&refs, &mut rc, u, v)?;
        assert!((f[8].parse::<f64>()? - x).abs() < 0.000051);
        let (Some(l), Some(r)) = (resolve(&font, c, a), resolve(&font, c, b)) else {
            absent += 1;
            writeln!(out, "{c}\t{a}\t{b}\t{x}\t\t\t\tmissing")?;
            continue;
        };
        let y = read_pair(&font, &mut oc, l, r)?;
        let collapse = x < 0.92 && y >= 0.96;
        flagged += usize::from(collapse);
        bases.insert(c.to_string());
        writeln!(
            out,
            "{c}\t{a}\t{b}\t{x}\t{y}\t{}\t{}\t{collapse}",
            l.to_u32(),
            r.to_u32()
        )?;
        n += 1;
    }
    out.flush()?;
    println!(
        "{n} pairs ({} bases), {absent} unmapped, {flagged} collapsed",
        bases.len()
    );
    Ok(())
}
