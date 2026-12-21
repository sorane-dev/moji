//! Sample the same normal sections on both renderings and the aligned reference.
use super::alignment::Fit;
use kurbo::{Point, Vec2};
use moji_kage_format::doc::KageStroke;
use serde::Serialize;

#[derive(Clone, Copy)]
struct Section {
    center: f64,
    width: f64,
}

fn ink(mask: &[u8], fit: Fit, point: Point) -> Option<f64> {
    let x = point.x - 0.5;
    let y = point.y - 0.5;
    if !(4.0..123.0).contains(&x) || !(4.0..123.0).contains(&y) {
        return None;
    }
    let i = y as usize * 128 + x as usize;
    let row = |j| {
        f64::from(fit.sample(mask, j)) * (1. - x.fract())
            + f64::from(fit.sample(mask, j + 1)) * x.fract()
    };
    Some(row(i) * (1. - y.fract()) + row(i + 128) * y.fract())
}

fn section(mask: &[u8], fit: Fit, origin: Point, normal: Vec2) -> Option<Section> {
    // Interpolate the two half-ink crossings. Discard clipped or ambiguous runs.
    let mut prev = ink(mask, fit, origin - normal * 10.)?;
    let mut start = None;
    let mut found = None;
    for step in -19..=20 {
        let offset = f64::from(step) * 0.5;
        let value = ink(mask, fit, origin + normal * offset)?;
        if (prev >= 127.5) != (value >= 127.5) {
            let edge = offset - 0.5 + 0.5 * (127.5 - prev) / (value - prev);
            if value > prev {
                start = Some(edge)
            } else if let Some(left) = start.take() {
                let center = (left + edge) * 0.5;
                if center.abs() <= 4. {
                    let width = edge - left;
                    if found.is_some() || !(1.0..=12.).contains(&width) {
                        return None;
                    }
                    found = Some(Section { center, width });
                }
            }
        }
        prev = value;
    }
    found
}

#[derive(Default, Serialize)]
struct Error {
    center_px: f64,
    tangent_deg: f64,
    width_px: f64,
    taper_px: f64,
}

fn errors(samples: &[[Section; 3]], index: usize) -> Error {
    let mut result = Error::default();
    for sample in samples {
        result.center_px += (sample[index].center - sample[2].center).abs();
        result.width_px += (sample[index].width - sample[2].width).abs();
    }
    let n = samples.len() as f64;
    result.center_px /= n;
    result.width_px /= n;
    for pair in samples.windows(2) {
        let angle = |i: usize| (pair[1][i].center - pair[0][i].center).atan2(2.);
        let taper = |i: usize| pair[1][i].width - pair[0][i].width;
        result.tangent_deg += (angle(index) - angle(2)).abs().to_degrees();
        result.taper_px += (taper(index) - taper(2)).abs();
    }
    result.tangent_deg /= n - 1.;
    result.taper_px /= n - 1.;
    result
}

#[derive(Serialize)]
pub(super) struct Profile {
    sections: usize,
    before: Error,
    after: Error,
    pub improved: bool,
}

pub(super) fn measure(
    a: &KageStroke,
    b: &KageStroke,
    before: &[u8],
    after: &[u8],
    target: &[u8],
    fit: Fit,
) -> Option<Profile> {
    let to_px =
        |p: moji_kage_format::doc::Point| Point::new(f64::from(p.x) * 0.64, f64::from(p.y) * 0.64);
    let end = to_px(*a.points.last()?);
    let start = to_px(b.points[0]);
    let incoming = end - to_px(a.points[a.points.len() - 2]);
    let outgoing = to_px(b.points[1]) - start;
    if incoming.hypot() < 0.5 || outgoing.hypot() < 0.5 {
        return None;
    }
    let direction = incoming.normalize() + outgoing.normalize();
    if direction.hypot() < 1.8 {
        return None;
    }
    let axis = direction.normalize();
    let normal = Vec2::new(-axis.y, axis.x);
    let joint = end.midpoint(start);
    // Stop at the projected outer endpoints, even if another bar continues
    // along the sampling axis on the other side of a short fragment.
    let lower = (to_px(a.points[0]) - joint).dot(axis);
    let upper = (to_px(*b.points.last()?) - joint).dot(axis);
    if lower > -2. || upper < 2. {
        return None;
    }
    let mut samples = Vec::new();
    for step in -4..=4 {
        let distance = f64::from(step) * 2.;
        if distance < lower || distance > upper {
            continue;
        }
        let origin = joint + axis * distance;
        let row = section(before, Fit::default(), origin, normal)
            .zip(section(after, Fit::default(), origin, normal))
            .zip(section(target, fit, origin, normal));
        if let Some(((old, new), reference)) = row {
            samples.push([old, new, reference]);
        } else if step <= -2 {
            samples.clear();
        } else if step >= 2 {
            break;
        } else {
            return None;
        }
    }
    if samples.len() < 5 {
        return None;
    }
    let before = errors(&samples, 0);
    let after = errors(&samples, 1);
    let improved = after.center_px <= before.center_px
        && after.width_px <= before.width_px
        && after.tangent_deg <= before.tangent_deg
        && after.taper_px <= before.taper_px
        && (before.tangent_deg - after.tangent_deg >= 2.
            || before.taper_px - after.taper_px >= 0.25);
    Some(Profile {
        sections: samples.len(),
        before,
        after,
        improved,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use moji_kage_format::doc::{KageEntry, parse_kage_doc};

    #[test]
    fn detects_a_bulge_and_rejects_the_reverse_change() {
        let glyph = parse_kage_doc("1:0:0:40:100:100:100$1:0:0:100:100:160:100").unwrap();
        let [KageEntry::Stroke(a), KageEntry::Stroke(b)] = &glyph.entries[..] else {
            panic!()
        };
        let mut bar = vec![0; 128 * 128];
        for y in 62..66 {
            bar[y * 128 + 24..y * 128 + 104].fill(255);
        }
        let mut bulge = bar.clone();
        for y in 60..62 {
            bulge[y * 128 + 62..y * 128 + 66].fill(255);
        }
        let result = measure(a, b, &bulge, &bar, &bar, Fit::default()).unwrap();
        assert_eq!(result.sections, 9);
        assert!(result.improved);
        assert!(result.before.tangent_deg > 0. && result.before.taper_px > 0.);
        assert_eq!(result.after.center_px, 0.);
        assert_eq!(result.after.width_px, 0.);
        assert!(
            !measure(a, b, &bar, &bulge, &bar, Fit::default())
                .unwrap()
                .improved
        );
    }

    #[test]
    fn does_not_sample_the_next_stroke_past_a_short_pair() {
        let glyph = parse_kage_doc("1:0:0:96:100:100:100$1:0:0:100:100:104:100").unwrap();
        let [KageEntry::Stroke(a), KageEntry::Stroke(b)] = &glyph.entries[..] else {
            panic!()
        };
        let mut mask = vec![0; 128 * 128];
        for y in 62..66 {
            mask[y * 128 + 24..y * 128 + 104].fill(255);
        }
        assert!(measure(a, b, &mask, &mask, &mask, Fit::default()).is_none());
    }

    #[test]
    fn an_ambiguous_double_line_has_no_profile() {
        let mut mask = vec![0; 128 * 128];
        for y in [60, 61, 66, 67] {
            mask[y * 128 + 64] = 255;
        }
        assert!(
            section(
                &mask,
                Fit::default(),
                Point::new(64.5, 64.),
                Vec2::new(0., 1.)
            )
            .is_none()
        );
    }
}
