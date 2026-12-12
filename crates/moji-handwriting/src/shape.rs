use super::{Error, Point};

pub(super) const SIDE: usize = u32::BITS as usize;
const FEATURE_SIDE: usize = 8;
const DENSITY_SIZE: usize = FEATURE_SIDE * FEATURE_SIDE;
const DIRECTION_SIDE: usize = 4;
const DIRECTIONS: usize = 4;
pub(super) const FEATURE_SIZE: usize = DENSITY_SIZE + DIRECTION_SIDE * DIRECTION_SIDE * DIRECTIONS;
const FIELD_SIDE: usize = SIDE + 2;
const MAX_DISTANCE: u8 = 15;
const MAX_STROKES: usize = 128;
const MAX_POINTS: usize = 8192;

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub(super) struct Mask(pub [u32; SIDE]);

impl Mask {
    pub fn empty() -> Self {
        Self([0; SIDE])
    }

    pub fn is_empty(&self) -> bool {
        self.0.iter().all(|&row| row == 0)
    }

    pub fn from_strokes(strokes: &[impl AsRef<[Point]>]) -> Result<Self, Error> {
        let mut min = [f64::INFINITY; 2];
        let mut max = [f64::NEG_INFINITY; 2];
        let mut count = 0;
        if strokes.len() > MAX_STROKES {
            return Err(Error::TooManyPoints);
        }
        for stroke in strokes {
            let stroke = stroke.as_ref();
            if stroke.len() > MAX_POINTS - count {
                return Err(Error::TooManyPoints);
            }
            count += stroke.len();
            for &[x, y] in stroke {
                if !x.is_finite() || !y.is_finite() {
                    return Err(Error::InvalidPoint);
                }
                for (axis, value) in [f64::from(x), f64::from(y)].into_iter().enumerate() {
                    min[axis] = min[axis].min(value);
                    max[axis] = max[axis].max(value);
                }
            }
        }
        let mut mask = Self::empty();
        if count == 0 {
            return Ok(mask);
        }
        let map = fit(min, max);
        for stroke in strokes {
            if let Some((&first, rest)) = stroke.as_ref().split_first() {
                let mut from = map(first.map(f64::from));
                if rest.is_empty() {
                    mask.segment(from, from);
                }
                for &point in rest {
                    let to = map(point.map(f64::from));
                    mask.segment(from, to);
                    from = to;
                }
            }
        }
        Ok(mask)
    }

    fn segment(&mut self, mut a: [f64; 2], mut b: [f64; 2]) {
        // Evaluate both pen directions with identical floating-point operations.
        if b < a {
            std::mem::swap(&mut a, &mut b);
        }
        const RADIUS: f64 = 0.8;
        let [dx, dy] = [b[0] - a[0], b[1] - a[1]];
        let length_sq = dx * dx + dy * dy;
        let inverse = if length_sq == 0.0 {
            0.0
        } else {
            length_sq.recip()
        };
        let bounds = |axis: usize| {
            ((a[axis].min(b[axis]) - RADIUS).ceil() as usize)
                ..=((a[axis].max(b[axis]) + RADIUS).floor() as usize).min(SIDE - 1)
        };
        for y in bounds(1) {
            for x in bounds(0) {
                let [px, py] = [x as f64 - a[0], y as f64 - a[1]];
                let t = ((px * dx + py * dy) * inverse).clamp(0.0, 1.0);
                if (px - t * dx).powi(2) + (py - t * dy).powi(2) <= RADIUS * RADIUS {
                    self.0[y] |= 1 << x;
                }
            }
        }
    }

    fn occupied(&self) -> impl Iterator<Item = (usize, usize)> + '_ {
        self.0.iter().enumerate().flat_map(|(y, &row)| {
            let mut remaining = row;
            std::iter::from_fn(move || {
                if remaining == 0 {
                    return None;
                }
                let x = remaining.trailing_zeros() as usize;
                remaining &= remaining - 1;
                Some((x, y))
            })
        })
    }

    pub fn feature(&self) -> [u8; FEATURE_SIZE] {
        let mut counts = [0u16; FEATURE_SIZE];
        let mut total = 0;
        for (x, y) in self.occupied() {
            total += 1;
            for (cy, wy) in bins(y, FEATURE_SIDE) {
                for (cx, wx) in bins(x, FEATURE_SIDE) {
                    counts[cy * FEATURE_SIDE + cx] += (wx * wy) as u16;
                }
            }
            // Infer four unsigned directions from the ink near each pixel.
            // This also works for font templates, which have no pen trajectory.
            let [x, y] = [x as isize, y as isize];
            let nearby = |cx, cy, px, py| {
                self.has_ink(cx, cy)
                    || self.has_ink(cx + px, cy + py)
                    || self.has_ink(cx - px, cy - py)
            };
            for (orientation, [dx, dy]) in [[3, 0], [0, 3], [2, 2], [2, -2]].into_iter().enumerate()
            {
                if nearby(x + dx, y + dy, -dy.signum(), dx.signum())
                    && nearby(x - dx, y - dy, -dy.signum(), dx.signum())
                {
                    let offset = DENSITY_SIZE + orientation * DIRECTION_SIDE * DIRECTION_SIDE;
                    for (cy, wy) in bins(y as usize, DIRECTION_SIDE) {
                        for (cx, wx) in bins(x as usize, DIRECTION_SIDE) {
                            counts[offset + cy * DIRECTION_SIDE + cx] += (wx * wy) as u16;
                        }
                    }
                }
            }
        }
        counts.map(|count| ((u32::from(count) * 16 + total / 2) / total.max(1)).min(255) as u8)
    }

    fn has_ink(&self, x: isize, y: isize) -> bool {
        (0..SIDE as isize).contains(&x)
            && self
                .0
                .get(y as usize)
                .is_some_and(|&row| row & (1 << x) != 0)
    }

    pub fn distance_field(&self) -> DistanceField {
        let mut values = [MAX_DISTANCE; FIELD_SIDE * FIELD_SIDE];
        for (x, y) in self.occupied() {
            values[(y + 1) * FIELD_SIDE + x + 1] = 0;
        }
        // The padding removes boundary checks from the two chamfer passes.
        for y in 1..=SIDE {
            for x in 1..=SIDE {
                let i = y * FIELD_SIDE + x;
                values[i] = values[i]
                    .min(values[i - 1] + 3)
                    .min(values[i - FIELD_SIDE] + 3)
                    .min(values[i - FIELD_SIDE - 1] + 4)
                    .min(values[i - FIELD_SIDE + 1] + 4);
            }
        }
        for y in (1..=SIDE).rev() {
            for x in (1..=SIDE).rev() {
                let i = y * FIELD_SIDE + x;
                values[i] = values[i]
                    .min(values[i + 1] + 3)
                    .min(values[i + FIELD_SIDE] + 3)
                    .min(values[i + FIELD_SIDE + 1] + 4)
                    .min(values[i + FIELD_SIDE - 1] + 4);
            }
        }
        DistanceField(values)
    }

    pub fn distance_to(&self, field: &DistanceField) -> f32 {
        let mut sum = 0u32;
        let mut count = 0u32;
        for (x, y) in self.occupied() {
            let distance = u32::from(field.0[(y + 1) * FIELD_SIDE + x + 1]);
            sum += distance * distance;
            count += 1;
        }
        sum as f32 / (count * u32::from(MAX_DISTANCE).pow(2)) as f32
    }
}

pub(super) struct DistanceField([u8; FIELD_SIDE * FIELD_SIDE]);

// Bilinear accumulation softens cell boundaries. The two weights add up to 8.
fn bins(pixel: usize, side: usize) -> [(usize, usize); 2] {
    let cell_width = SIDE / side;
    let scaled = ((2 * pixel + 1).saturating_sub(cell_width) * 4) / cell_width;
    let cell = (scaled / 8).min(side - 1);
    [
        (cell, 8 - scaled % 8),
        ((cell + 1).min(side - 1), scaled % 8),
    ]
}

// Allow moderate aspect-ratio variation while keeping narrow strokes narrow.
pub(super) fn fit(min: [f64; 2], max: [f64; 2]) -> impl Fn([f64; 2]) -> [f64; 2] {
    let width = max[0] - min[0];
    let height = max[1] - min[1];
    let longest = width.max(height);
    let scale = [width, height].map(|extent| {
        let denominator = extent.max(0.65 * longest);
        if denominator == 0.0 {
            0.0
        } else {
            (SIDE as f64 - 5.0) / denominator
        }
    });
    let center = [min[0] + width / 2.0, min[1] + height / 2.0];
    move |point| {
        std::array::from_fn(|axis| {
            (point[axis] - center[axis]) * scale[axis] + (SIDE as f64 - 1.0) / 2.0
        })
    }
}

pub(super) fn feature_distance(a: &[u8; FEATURE_SIZE], b: &[u8; FEATURE_SIZE]) -> u32 {
    let distance = |a: &[u8], b: &[u8]| {
        a.iter()
            .zip(b)
            .map(|(&x, &y)| {
                let delta = u32::from(x.abs_diff(y));
                delta * delta
            })
            .sum::<u32>()
    };
    let (shape_a, directions_a) = a.split_at(DENSITY_SIZE);
    let (shape_b, directions_b) = b.split_at(DENSITY_SIZE);
    2 * distance(shape_a, shape_b) + distance(directions_a, directions_b)
}
