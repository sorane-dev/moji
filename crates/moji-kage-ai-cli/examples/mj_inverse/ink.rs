pub const SIZE: u32 = 64;

// Normalize each input independently. Font ascenders can differ from
// the KAGE canvas even when the ink represents the same glyph.
pub fn normalize_ink(mask: &[u8]) -> Option<Vec<u8>> {
    let side = SIZE as usize;
    let [x0, y0, x1, y1] = mask.iter().enumerate().filter(|(_, v)| **v >= 64).fold(
        [side, side, 0, 0],
        |[x0, y0, x1, y1], (i, _)| {
            let (x, y) = (i % side, i / side);
            [x0.min(x), y0.min(y), x1.max(x), y1.max(y)]
        },
    );
    if x1 <= x0 || y1 <= y0 {
        return None;
    }
    let center = (side as f64 - 1.) * 0.5;
    let scale = (side as f64 - 10.) / ((x1 - x0).max(y1 - y0) as f64 + 1.);
    let (cx, cy) = ((x0 + x1) as f64 * 0.5, (y0 + y1) as f64 * 0.5);
    let sample = |x: i32, y: i32| {
        if x >= 0 && y >= 0 && x < side as i32 && y < side as i32 {
            f64::from(mask[y as usize * side + x as usize])
        } else {
            0.
        }
    };
    Some(
        (0..side * side)
            .map(|i| {
                let x = (i % side) as f64 / scale - center / scale + cx;
                let y = (i / side) as f64 / scale - center / scale + cy;
                let (x0, y0) = (x.floor() as i32, y.floor() as i32);
                let (dx, dy) = (x - f64::from(x0), y - f64::from(y0));
                let top = sample(x0, y0) * (1. - dx) + sample(x0 + 1, y0) * dx;
                let bottom = sample(x0, y0 + 1) * (1. - dx) + sample(x0 + 1, y0 + 1) * dx;
                (top * (1. - dy) + bottom * dy).round() as u8
            })
            .collect(),
    )
}
