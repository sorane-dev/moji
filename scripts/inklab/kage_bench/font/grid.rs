//! Conservative translation of independent, near-horizontal bands in the
//! current stroke-separated export. Do not run after overlap removal.
//! No font outlines are changed. One anchor per band, Y only, no advance,
//! no functions or storage, no point references outside a real contour.
use write_fonts::tables::glyf::SimpleGlyph;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Method {
    Off,
    Center,
    Guard,
    Compact,
}
#[derive(Clone, Copy, Debug)]
struct Band {
    index: usize,
    opposite: usize,
    anchor: i32,
    y0: i32,
    y1: i32,
}
#[derive(Clone, Copy, Debug)]
struct Bounds {
    x0: i32,
    x1: i32,
    y0: i32,
    y1: i32,
}
fn y64(y: i32, size: u8, em: i32) -> i32 {
    ((y as f64 * f64::from(size) * 64.) / em as f64).round() as i32
}
fn bounds(p: &[(i32, i32, bool)]) -> Bounds {
    Bounds {
        x0: p.iter().map(|v| v.0).min().unwrap(),
        x1: p.iter().map(|v| v.0).max().unwrap(),
        y0: p.iter().map(|v| v.1).min().unwrap(),
        y1: p.iter().map(|v| v.1).max().unwrap(),
    }
}
fn bar(p: &[(i32, i32, bool)], b: Bounds, start: usize, em: i32) -> Option<Band> {
    let w = b.x1 - b.x0;
    if p.len() < 4
        || p.len() > 13
        || w * 10 < em
        || w < 2 * (b.y1 - b.y0)
        || 10 * (b.y1 - b.y0) > em
    {
        return None;
    }
    let mut edges = vec![];
    for (j, &(x, y, on)) in p.iter().enumerate() {
        let (u, v, other) = p[(j + 1) % p.len()];
        if on && other && y == v && 4 * (x - u).abs() >= w {
            edges.push((x.min(u), x.max(u), y, j));
        }
    }
    let mut hit = None;
    for (i, &(a, c, y, j)) in edges.iter().enumerate() {
        for &(u, v, t, k) in &edges[..i] {
            let width = (t - y).abs();
            if c.min(v) - a.max(u) < w / 3 || width < em / 100 || 14 * width > em || w < width * 3 {
                continue;
            }
            if hit.is_some() {
                return None;
            }
            hit = Some(Band {
                index: start + j,
                opposite: start + k,
                anchor: y,
                y0: t.min(y),
                y1: t.max(y),
            })
        }
    }
    hit
}
fn translate(
    idx: usize,
    band: Band,
    neighbors: &[Bounds],
    size: u8,
    em: i32,
    method: Method,
) -> i32 {
    let mid = (y64(band.y0, size, em) + y64(band.y1, size, em)).div_euclid(2);
    let raw = 32 - mid.rem_euclid(64);
    if method == Method::Center {
        return raw;
    }
    let (lo, hi) = limits(idx, neighbors, size, em);
    let d = raw.clamp(lo, hi);
    if d.abs() <= 3 { 0 } else { d }
}
fn limits(idx: usize, neighbors: &[Bounds], size: u8, em: i32) -> (i32, i32) {
    let mut lo = -16;
    let mut hi = 16;
    let here = neighbors[idx];
    // Each of two movable contours gets at most half its available margin.
    // Leave a little clearance or retain a little overlap as appropriate.
    for (j, r) in neighbors.iter().enumerate() {
        if j == idx || r.x1 < here.x0 || here.x1 < r.x0 {
            continue;
        }
        for (at, edge, top) in [(here.y1, r.y0, true), (here.y0, r.y1, false)] {
            let gap = if top { edge - at } else { at - edge };
            let room = ((y64(gap.abs(), size, em) - 4).max(0)) / 2;
            if (gap >= 0) == top {
                hi = hi.min(room)
            } else {
                lo = lo.max(-room)
            }
        }
    }
    (lo, hi)
}
fn push(index: usize, code: &mut Vec<u8>) {
    if let Ok(b) = u8::try_from(index) {
        code.extend_from_slice(&[0xb0, b]);
    } else {
        code.push(0xb8);
        code.extend_from_slice(&(index as i16).to_be_bytes());
    }
}
/// Read the two edge positions from the current scaler, round the midpoint
/// to a pixel center and move one anchor. Limit motion at the smallest ppem.
/// No size-specific contour coordinates. At most four values on the stack.
fn compact(bands: &[Option<Band>], boxes: &[Bounds], em: i32) -> Vec<u8> {
    let mut body = vec![];
    for (i, band) in bands.iter().enumerate() {
        let Some(b) = *band else { continue };
        let a = boxes[i];
        if (a.x1 - a.x0) * 6 < em || b.index.max(b.opposite) > 32767 {
            continue;
        }
        // Focus on a pair of nearby parallel strokes, not isolated hairlines.
        let nearby = bands.iter().enumerate().any(|(j, t)| {
            let Some(q) = *t else { return false };
            i != j
                && (a.x1.min(boxes[j].x1) - a.x0.max(boxes[j].x0)) * 7 >= em
                && (b.y0 + b.y1 - q.y0 - q.y1).abs() * 2 < em
        });
        if !nearby {
            continue;
        }
        let (lo, hi) = limits(i, boxes, 9, em);
        if hi.max(-lo) < 6 {
            continue;
        }
        push(b.index, &mut body);
        body.extend_from_slice(&[0x20, 0x46, 0x20]); // DUP GC[0] DUP -> p y y
        push(b.opposite, &mut body);
        body.extend_from_slice(&[0x46, 0x60, 0xb0, 128, 0x62]); // GC ADD PUSHB 2.0 DIV
        body.extend_from_slice(&[0x20, 0x68, 0x23, 0x61]); // DUP ROUND SWAP SUB -> p y delta
        body.extend_from_slice(&[0xb0, hi as u8, 0x8c, 0xb0, (-lo) as u8, 0x65, 0x8b]); // clamp
        body.extend_from_slice(&[0x60, 0x48]); // ADD SCFS
    }
    if body.is_empty() || body.len() + 14 > 4096 {
        return vec![];
    }
    // 9 <= MPPEM <= 18. Y-axis, round to half-grid, one interpolation.
    let mut code = vec![75, 176, 9, 83, 75, 176, 18, 81, 90, 88, 0, 25];
    code.extend_from_slice(&body);
    code.extend_from_slice(&[0x30, 0x59]);
    code
}
// OpenType TrueType instructions. Maximum stack depth is two for both
// the ppem comparison and the point/coordinate pair. Branches never nest.
fn program(bands: &[Option<Band>], boxes: &[Bounds], em: i32, method: Method) -> Vec<u8> {
    if method == Method::Off {
        return Vec::new();
    }
    if method == Method::Compact {
        return compact(bands, boxes, em);
    }
    let mut code = vec![];
    for size in 9..=18u8 {
        let mut body = vec![];
        for (idx, b) in bands.iter().enumerate() {
            let Some(b) = *b else { continue };
            let delta = translate(idx, b, boxes, size, em, method);
            if delta == 0 {
                continue;
            }
            let to = y64(b.anchor, size, em) + delta;
            let (Ok(point), Ok(coord)) = (i16::try_from(b.index), i16::try_from(to)) else {
                continue;
            };
            body.push(0xb9); // PUSHW[2]
            body.extend_from_slice(&point.to_be_bytes());
            body.extend_from_slice(&coord.to_be_bytes());
            body.push(0x48); // SCFS
        }
        if body.is_empty() {
            continue;
        }
        code.extend_from_slice(&[0x4b, 0xb0, size, 0x54, 0x58, 0x00]); // MPPEM PUSHB EQ IF SVTCA[y]
        code.extend_from_slice(&body);
        code.extend_from_slice(&[0x30, 0x59]); // IUP[y], EIF
    }
    if code.len() > 4096 {
        return vec![];
    }
    code
}
pub fn hint(glyph: &mut SimpleGlyph, em: u16, method: Method) -> usize {
    if method == Method::Off || !glyph.instructions.is_empty() || !glyph.overlaps {
        return 0;
    }
    let em = i32::from(em);
    let mut base = 0usize;
    let mut boxes = Vec::new();
    let mut bands = Vec::new();
    for contour in &glyph.contours {
        let p: Vec<_> = contour
            .iter()
            .map(|v| (i32::from(v.x), i32::from(v.y), v.on_curve))
            .collect();
        if p.is_empty() {
            return 0;
        }
        let b = bounds(&p);
        bands.push(bar(&p, b, base, em));
        boxes.push(b);
        base += p.len();
    }
    glyph.instructions = program(&bands, &boxes, em, method);
    glyph.instructions.len()
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn bar_translation_stays_inside_a_tight_join() {
        let rect = [
            (20, 200, true),
            (460, 200, true),
            (460, 235, true),
            (20, 235, true),
        ];
        let box0 = bounds(&rect);
        let edge = bar(&rect, box0, 17, 2048).unwrap();
        let limits = [
            box0,
            Bounds {
                x0: 60,
                x1: 80,
                y0: 201,
                y1: 1100,
            },
            Bounds {
                x0: 310,
                x1: 350,
                y0: 12,
                y1: 201,
            },
        ];
        let guarded = translate(0, edge, &limits, 13, 2048, Method::Guard);
        assert!(guarded <= 0 && guarded >= -16);
        assert!(program(&[Some(edge)], &limits, 2048, Method::Off).is_empty());
        assert!(bar(&rect[0..3], box0, 1, 2048).is_none())
    }
}
