//! Outline reader for references supplied locally. Only the numeric outline
//! programs of the requested glyphs cross the boundary, never font metadata.
use std::cell::RefCell;
use ttf_parser::{Face, OutlineBuilder, fonts_in_collection};

const DATA_CAP: usize = 96 * 1024 * 1024;
const LIMIT: usize = 60000;
const MAX_CURVES: usize = 4096;
thread_local! {
    static DATA:RefCell<Vec<u8>>=const{RefCell::new(Vec::new())};
    static PATH:RefCell<Vec<f64>>=const{RefCell::new(Vec::new())};
}

#[unsafe(no_mangle)]
pub extern "C" fn reserve(n: usize) -> *mut u8 {
    if n == 0 || n > DATA_CAP {
        return std::ptr::null_mut();
    }
    DATA.with_borrow_mut(|data| {
        data.resize(n, 0);
        data.as_mut_ptr()
    })
}
#[unsafe(no_mangle)]
pub extern "C" fn faces() -> u32 {
    DATA.with_borrow(|data| fonts_in_collection(data).unwrap_or(1))
}

struct Draw<'a> {
    buf: &'a mut Vec<f64>,
    scale: f64,
    baseline: f64,
    prev: [f64; 2],
    start: [f64; 2],
    count: usize,
    first: usize,
    open: bool,
    bad: bool,
}
impl Draw<'_> {
    fn point(&mut self, x: f32, y: f32) -> [f64; 2] {
        let p = [
            f64::from(x) * self.scale,
            self.baseline - f64::from(y) * self.scale,
        ];
        if !p.iter().all(|u| u.is_finite()) {
            self.bad = true
        }
        p
    }
    fn add(&mut self, v: &[f64]) {
        self.count += 1;
        self.bad |= self.buf.len() + v.len() > LIMIT || self.count > MAX_CURVES;
        if !self.bad {
            self.buf.extend(v)
        }
    }
    fn line(&mut self, p: [f64; 2]) {
        if !self.open {
            self.bad = true
        }
        if self.prev != p {
            self.add(&[1., p[0], p[1]]);
            self.prev = p;
        }
    }
    fn curve(&mut self, a: [f64; 2], b: [f64; 2], p: [f64; 2]) {
        if !self.open {
            self.bad = true
        }
        self.add(&[3., a[0], a[1], b[0], b[1], p[0], p[1]]);
        self.prev = p
    }
}
impl OutlineBuilder for Draw<'_> {
    fn move_to(&mut self, x: f32, y: f32) {
        if self.open {
            self.close()
        }
        let p = self.point(x, y);
        self.first = self.buf.len();
        self.start = p;
        self.prev = p;
        self.add(&[0., p[0], p[1]]);
        self.open = true;
    }
    fn line_to(&mut self, x: f32, y: f32) {
        let p = self.point(x, y);
        self.line(p);
    }
    fn quad_to(&mut self, x1: f32, y1: f32, x: f32, y: f32) {
        let c = self.point(x1, y1);
        let p = self.point(x, y);
        let up = |a: [f64; 2]| [(a[0] + 2. * c[0]) / 3., (a[1] + 2. * c[1]) / 3.];
        self.curve(up(self.prev), up(p), p);
    }
    fn curve_to(&mut self, x1: f32, y1: f32, x2: f32, y2: f32, x: f32, y: f32) {
        let a = self.point(x1, y1);
        let b = self.point(x2, y2);
        let p = self.point(x, y);
        self.curve(a, b, p)
    }
    fn close(&mut self) {
        if self.open {
            self.line(self.start);
            // TT control-only single points do not describe any ink.
            // Discard them before enforcing the visible coordinate limit.
            if self.buf.len() == self.first + 3 {
                self.buf.truncate(self.first);
            }
            self.open = false
        }
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn offset() -> *const f64 {
    PATH.with_borrow(|v| v.as_ptr())
}

/// Positive lengths are in f64 elements, zero for no ink coverage.
/// Negative values cover unsupported files and overly complex programs.
#[unsafe(no_mangle)]
pub extern "C" fn letter(cp: u32, index: u32) -> i32 {
    DATA.with_borrow(|data| {
        let Ok(face) = Face::parse(data, index) else {
            return -1;
        };
        let Some(id) = char::from_u32(cp).and_then(|c| face.glyph_index(c)) else {
            return 0;
        };
        if id.0 == 0 {
            return 0;
        }
        let em = f64::from(face.units_per_em());
        let baseline = match (face.typographic_ascender(), face.typographic_descender()) {
            (Some(a), Some(d))
                if ((f64::from(a) - f64::from(d)) / em - 1.).abs() < 0.05
                    && f64::from(a) > em * 0.7
                    && f64::from(a) <= em =>
            {
                f64::from(a) / em
            }
            _ => 0.88,
        };
        PATH.with_borrow_mut(|buf| {
            buf.clear();
            let mut p = Draw {
                buf,
                scale: 1000. / em,
                baseline: baseline * 1000.,
                prev: [0.; 2],
                start: [0.; 2],
                count: 0,
                first: 0,
                open: false,
                bad: false,
            };
            if face.outline_glyph(id, &mut p).is_none() {
                return 0;
            }
            if p.open {
                p.close()
            }
            if p.bad || p.buf.iter().any(|z| z.abs() > 4096.) {
                return -2;
            }
            p.buf.len() as i32
        })
    })
}
