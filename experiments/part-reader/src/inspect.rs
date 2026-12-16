//! Review the two-part boundary on a different grid from the 128px fitter.
//! An intentional connection is a reason to look, not necessarily a defect.
use kurbo::{BezPath, Shape};
use moji_kage_engine::raster::rasterize_layers;
use serde::Serialize;

const SIDE: usize = 192;

#[derive(Serialize)]
pub(crate) struct Review {
    // Number of dark pixels in A also dark in B, or next to B (8-way).
    overlap: u32,
    adjacent: u32,
    outside: bool,
    hidden: bool,
    near: Option<[usize; 2]>,
}

pub(crate) fn review(layers: &[BezPath], split: usize) -> Option<Review> {
    if split == 0 || split >= layers.len() {
        return None;
    }
    let (a, b) = layers.split_at(split);
    let x = rasterize_layers(a.iter(), SIDE as u32);
    let y = rasterize_layers(b.iter(), SIDE as u32);
    let mut overlap = 0;
    let mut adjacent = 0;
    let mut near = None;
    let mut strongest = 0;
    for (k, &v) in x.iter().enumerate() {
        if v < 128 {
            continue;
        }
        let i = k % SIDE;
        let j = k / SIDE;
        let mut hit = false;
        for r in j.saturating_sub(1)..=(j + 1).min(SIDE - 1) {
            for c in i.saturating_sub(1)..=(i + 1).min(SIDE - 1) {
                let other = y[r * SIDE + c];
                if other < 128 {
                    continue;
                }
                hit = true;
                let value = u32::from(v.min(other)) + if r == j && c == i { 256 } else { 0 };
                if value > strongest {
                    strongest = value;
                    near = Some([i, j].map(|x| (2 * x + 1) * 100 / SIDE));
                }
            }
        }
        if y[k] >= 128 {
            overlap += 1;
        } else if hit {
            adjacent += 1;
        }
    }
    let outside = layers.iter().filter(|q| !q.is_empty()).any(|p| {
        let r = p.bounding_box();
        r.x0 < 0. || r.x1 > 200. || r.y0 < 0. || r.y1 > 200.
    });
    let hidden = [&x, &y].into_iter().any(|z| !z.iter().any(|&v| v >= 128));
    Some(Review {
        overlap,
        adjacent,
        outside,
        hidden,
        near,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    fn bar(x: f64) -> BezPath {
        kurbo::Rect::new(x, 20., x + 10., 100.).to_path(0.01)
    }

    #[test]
    fn flags_do_not_depend_on_the_order_of_the_drawing() {
        let space = review(&[bar(4.), bar(20.)], 1).unwrap();
        assert!(space.near.is_none() && !space.outside);
        for pair in [[bar(5.), bar(12.)], [bar(12.), bar(5.)]] {
            let overlap = review(&pair, 1).unwrap();
            assert!(overlap.near.is_some() && overlap.overlap > 0);
        }
        let cropped = review(&[bar(27.), bar(-30.)], 1).unwrap();
        assert!(cropped.outside && cropped.hidden);
    }
}
