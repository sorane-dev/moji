//! CFF1 probe for Bunsen's upright 2048-unit proof volumes.
//! The source for every charstring is the renderer, never the quadratic
//! outline. Reuse the companion TTF's cmap (including UVS), metrics and names.
//! See Adobe Technical Notes 5176 and 5177. Unhinted, with one level of
//! callgsubr only for programs exceeding the Type 2 length limit.
use crate::{FontBuildOptions, GlyphEntry};
use kurbo::{BezPath, PathEl, Point};
use read_fonts::{FontRef, TableProvider};
use std::collections::HashSet;
use write_fonts::{FontBuilder, types::Tag};

type Result<T> = std::result::Result<T, String>;

fn index(parts: &[Vec<u8>]) -> Result<Vec<u8>> {
    let count = u16::try_from(parts.len()).map_err(|_| "CFF INDEX count")?;
    let mut out = count.to_be_bytes().to_vec();
    if count == 0 {
        return Ok(out);
    }
    let total = parts
        .iter()
        .try_fold(1u32, |pos, item| {
            pos.checked_add(u32::try_from(item.len()).ok()?)
        })
        .ok_or("CFF INDEX overflow")?;
    let size = if total <= 0xff {
        1
    } else if total <= 0xffff {
        2
    } else if total <= 0xffffff {
        3
    } else {
        4
    };
    out.push(size as u8);
    let mut offset = 1u32;
    out.extend_from_slice(&offset.to_be_bytes()[4 - size..]);
    for item in parts {
        offset += item.len() as u32;
        out.extend_from_slice(&offset.to_be_bytes()[4 - size..]);
    }
    for item in parts {
        out.extend_from_slice(item)
    }
    Ok(out)
}

fn number(out: &mut Vec<u8>, n: i32) -> Result<()> {
    match n {
        -107..=107 => out.push((n + 139) as u8),
        108..=1131 => out.extend([(247 + (n - 108) / 256) as u8, (n - 108) as u8]),
        -1131..=-108 => out.extend([(251 + (-n - 108) / 256) as u8, (-n - 108) as u8]),
        -32768..=32767 => {
            out.push(28);
            out.extend((n as i16).to_be_bytes())
        }
        _ => return Err(format!("Type 2 integer outside range {n}")),
    }
    Ok(())
}

fn delta(buf: &mut Vec<u8>, d: i64) -> Result<()> {
    let v = i32::try_from(d).map_err(|_| "unsupported coordinate delta")?;
    if v % 65536 == 0 {
        number(buf, v / 65536)
    } else {
        buf.push(255);
        buf.extend(v.to_be_bytes());
        Ok(())
    }
}

fn charstring(
    path: &BezPath,
    width: u16,
    options: &FontBuildOptions,
    fractional: bool,
) -> Result<Vec<u8>> {
    // Round absolute coordinates once. Rounding individual deltas instead
    // would accumulate a drift across contours in multi-stroke ideographs.
    let mut out = Vec::new();
    if width != options.metrics.default_advance_width {
        number(&mut out, width as i32)?;
    }
    let mut x = 0i64;
    let mut y = 0i64;
    let mut pos = Point::ZERO;
    let steps = if fractional { 64 } else { 1 };
    let snap = |value: f64| -> Result<i64> {
        if !value.is_finite() || value.abs() > 32760. {
            return Err("invalid design coordinate".into());
        }
        Ok((value * steps as f64).round() as i64 * (65536 / steps))
    };
    let mut write = |p: Point, out: &mut Vec<u8>| -> Result<()> {
        let pt = options.metrics.kage_to_em(p.x, p.y);
        let (nx, ny) = (snap(pt.x)?, snap(pt.y)?);
        delta(out, nx - x)?;
        delta(out, ny - y)?;
        (x, y) = (nx, ny);
        Ok(())
    };
    // The KAGE to font transform flips Y. Reverse all contours together
    // to preserve holes and use positive exterior winding in PostScript.
    let reversed = path.reverse_subpaths();
    for el in reversed.elements() {
        match *el {
            PathEl::MoveTo(p) => {
                write(p, &mut out)?;
                out.push(21);
                pos = p;
            }
            PathEl::LineTo(p) => {
                write(p, &mut out)?;
                out.push(5);
                pos = p;
            }
            PathEl::QuadTo(a, b) => {
                write(pos.lerp(a, 2. / 3.), &mut out)?;
                write(b.lerp(a, 2. / 3.), &mut out)?;
                write(b, &mut out)?;
                out.push(8);
                pos = b;
            }
            PathEl::CurveTo(a, b, c) => {
                write(a, &mut out)?;
                write(b, &mut out)?;
                write(c, &mut out)?;
                out.push(8);
                pos = c;
            }
            // Type 2 closes the shape without changing its current point.
            PathEl::ClosePath => {}
        }
    }
    out.push(14);
    Ok(out)
}

// Every operator emitted above consumes the entire operand stack. Break
// unusually long programs only *after* such an operator. Keep the first
// rmoveto/width and the last endchar in the glyph, and never nest calls.
fn split_programs(codes: &mut [Vec<u8>]) -> Result<Vec<Vec<u8>>> {
    let mut global = Vec::new();
    let mut calls = Vec::new();
    for (idx, code) in codes.iter_mut().enumerate() {
        if code.len() <= 65535 {
            continue;
        }
        let n = code.len() - 1;
        if code[n] != 14 {
            return Err("endchar missing".into());
        }
        let mut first = 0;
        let mut start = 0;
        let mut i = 0;
        let offset = global.len();
        while i < n {
            let op = code[i];
            i += match op {
                32..=246 => 1,
                247..=254 => 2,
                28 => 3,
                255 => 5,
                5 | 8 | 21 => 1,
                _ => return Err("unexpected Type 2 opcode".into()),
            };
            if i > n {
                return Err("truncated Type 2 program".into());
            }
            if matches!(op, 5 | 8 | 21) && (i - start >= 16384 || i == n) {
                if start == 0 {
                    first = i;
                } else {
                    let mut sub = code[start..i].to_vec();
                    sub.push(11);
                    global.push(sub);
                }
                start = i;
            }
        }
        if start != n {
            return Err("trailing operands".into());
        }
        code.truncate(first);
        calls.push((idx, offset..global.len()));
    }
    let bias = match global.len() {
        0..1240 => 107,
        1240..33900 => 1131,
        33900..=65535 => 32768,
        _ => return Err("too many global subroutines".into()),
    };
    for (idx, range) in calls {
        let code = &mut codes[idx];
        for id in range {
            number(code, id as i32 - bias)?;
            code.push(29);
        }
        code.push(14);
        if code.len() > 65535 {
            return Err("Type 2 charstring length".into());
        }
    }
    Ok(global)
}

fn dict(
    charset: usize,
    strings: usize,
    private: usize,
    private_size: usize,
    bounds: [i16; 4],
) -> Result<Vec<u8>> {
    let mut out = vec![];
    for v in bounds {
        number(&mut out, v.into())?
    }
    out.push(5);
    number(&mut out, 2)?;
    out.extend([12, 6]);
    // Fixed 1 / 2048. CFF reals encode one decimal symbol per nibble.
    let unit = [30, 0x0a, 0x00, 0x04, 0x88, 0x28, 0x12, 0x5f];
    out.extend(unit);
    out.extend([139, 139]);
    out.extend(unit);
    out.extend([139, 139, 12, 7]);
    for (v, op) in [
        (charset, 15),
        (strings, 17),
        (private_size, 0),
        (private, 18),
    ] {
        out.push(29);
        out.extend(
            i32::try_from(v)
                .map_err(|_| "DICT offset overflow")?
                .to_be_bytes(),
        );
        if op != 0 {
            out.push(op)
        }
    }
    index(&[out])
}

fn notdef() -> BezPath {
    let mut p = BezPath::new();
    for pts in [
        [(24., 20.), (176., 20.), (176., 180.), (24., 180.)],
        [(36., 32.), (36., 168.), (164., 168.), (164., 32.)],
    ] {
        p.move_to(pts[0]);
        for pt in &pts[1..] {
            p.line_to(*pt);
        }
        p.close_path();
    }
    p
}

fn cff_table(
    entries: &[GlyphEntry],
    opts: &FontBuildOptions,
    fractional: bool,
    bounds: [i16; 4],
) -> Result<Vec<u8>> {
    if opts.metrics.units_per_em != 2048 {
        return Err("2048 UPM required".into());
    }
    if entries.len() + 390 >= 65000 {
        return Err("volume exceeds non-CID SID limit".into());
    }
    let name = format!("{} {}", opts.family_name, opts.style_name)
        .bytes()
        .filter(|c| c.is_ascii_alphanumeric() || b"-_".contains(c))
        .collect::<Vec<_>>();
    if name.is_empty() || name.len() > 63 {
        return Err("PostScript name".into());
    }
    let names = index(&[name])?;
    let mut labels = Vec::new();
    let mut seen = HashSet::from([".notdef".to_owned()]);
    let mut charset = vec![0];
    let width = opts.metrics.default_advance_width;
    let mut codes = vec![charstring(&notdef(), width, opts, fractional)?];
    for (i, g) in entries.iter().enumerate() {
        let mut label = g.name.clone();
        if label.is_empty()
            || label.len() > 63
            || !label
                .bytes()
                .all(|u| u.is_ascii_alphanumeric() || b"._-".contains(&u))
            || seen.contains(&label)
        {
            label = format!("glyph{}", i + 1);
            while seen.contains(&label) {
                label.push('_');
            }
        }
        seen.insert(label.clone());
        labels.push(label.into_bytes());
        charset.extend((391 + i as u16).to_be_bytes());
        let code = charstring(&g.path, g.advance_width.unwrap_or(width), opts, fractional)
            .map_err(|reason| format!("{}: {reason}", g.name))?;
        codes.push(code);
    }
    let subrs = split_programs(&mut codes)?;
    let charstrings = index(&codes)?;
    let strings = index(&labels)?;
    let global = index(&subrs)?;
    let mut private = Vec::new();
    number(&mut private, width.into())?;
    private.push(20);
    let header = [1, 0, 4, 4];
    let first = dict(0, 0, 0, 0, bounds)?;
    let off = 4 + names.len() + first.len() + strings.len() + global.len();
    let cs = off + charset.len();
    let top = dict(off, cs, cs + charstrings.len(), private.len(), bounds)?;
    assert_eq!(top.len(), first.len());
    let mut data = Vec::with_capacity(cs + charstrings.len() + private.len());
    data.extend(header);
    for section in [names, top, strings, global, charset, charstrings, private] {
        data.extend(section)
    }
    Ok(data)
}

pub fn companion(
    ttf: &[u8],
    entries: &[GlyphEntry],
    opts: &FontBuildOptions,
    fractional: bool,
) -> Result<Vec<u8>> {
    let font = FontRef::new(ttf).map_err(|e| e.to_string())?;
    let table = |tag: &[u8; 4]| {
        font.data_for_tag(Tag::new(tag))
            .map(|d| d.as_bytes())
            .ok_or_else(|| format!("missing table {tag:?}"))
    };
    let mut out = FontBuilder::new();
    for id in [
        b"name", b"cmap", b"hhea", b"hmtx", b"vhea", b"vmtx", b"OS/2",
    ] {
        out.add_raw(Tag::new(id), table(id)?);
    }
    let mut head = table(b"head")?.to_vec();
    if head.len() != 54 {
        return Err("head length".into());
    }
    let bounds = std::array::from_fn(|i| i16::from_be_bytes([head[36 + 2 * i], head[37 + 2 * i]]));
    // No loca table and no grid-fitting instructions.
    head[50..54].fill(0);
    head[17] &= !0x1e;
    out.add_raw(Tag::new(b"head"), head);
    let mut post = table(b"post")?.get(..32).ok_or("post length")?.to_vec();
    post[0..4].copy_from_slice(&[0, 3, 0, 0]);
    out.add_raw(Tag::new(b"post"), post);
    let maxp = table(b"maxp")?;
    if maxp.len() < 6 || u16::from_be_bytes([maxp[4], maxp[5]]) as usize != entries.len() + 1 {
        return Err("size mismatch".into());
    }
    out.add_raw(Tag::new(b"maxp"), vec![0, 0, 0x50, 0, maxp[4], maxp[5]]);
    out.add_raw(
        Tag::new(b"CFF "),
        cff_table(entries, opts, fractional, bounds)?,
    );
    Ok(out.build())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn index_offsets_and_count() {
        assert_eq!(index(&[]).unwrap(), [0, 0]);
        assert_eq!(
            index(&[vec![1, 2], vec![]]).unwrap(),
            [0, 2, 1, 1, 3, 3, 1, 2]
        );
        assert_eq!(index(&[vec![1; 254]]).unwrap()[2], 1);
        assert_eq!(index(&[vec![1; 255]]).unwrap()[2], 2);
        assert!(index(&vec![vec![]; 65536]).is_err());
    }
    #[test]
    fn type2_limits() {
        for (v, n) in [
            (-32768, 3),
            (-1131, 2),
            (-108, 2),
            (-107, 1),
            (107, 1),
            (108, 2),
            (1131, 2),
            (1132, 3),
            (32767, 3),
        ] {
            let mut b = vec![];
            number(&mut b, v).unwrap();
            assert_eq!(b.len(), n);
        }
        assert!(number(&mut vec![], 32768).is_err());
        assert!(delta(&mut vec![], i64::MAX).is_err());
        let mut b = vec![];
        delta(&mut b, 32768).unwrap();
        assert_eq!(b, [255, 0, 0, 128, 0]);
    }
    #[test]
    fn program_splitting_respects_operators() {
        let mut a = vec![139, 139, 21];
        for _ in 0..24000 {
            a.extend_from_slice(&[139, 139, 5])
        }
        a.push(14);
        let mut inputs = [a, vec![14]];
        let subs = split_programs(&mut inputs).unwrap();
        assert!(!subs.is_empty());
        assert!(
            subs.iter()
                .all(|s| s.len() < 16500 && s.ends_with(&[5, 11]))
        );
        assert!(inputs[0].starts_with(&[139, 139, 21]));
        assert!(inputs[0].len() < 16500 && inputs[0].ends_with(&[29, 14]));
        assert_eq!(inputs[1], [14]);
        assert!(split_programs(&mut [vec![5; 65536]]).is_err());
    }
    #[test]
    fn invalid_font_is_rejected() {
        assert!(companion(&[], &[], &FontBuildOptions::default(), false).is_err());
        let mut p = BezPath::new();
        p.move_to((100000., 0.));
        p.line_to((100001., 0.));
        p.close_path();
        assert!(charstring(&p, 2048, &FontBuildOptions::default(), false).is_err());
    }
}
