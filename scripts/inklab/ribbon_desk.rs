//! CPU and WebAssembly builds share the entire image-to-mark computation.
use std::cell::RefCell;
pub mod ribbon_dense;
mod ribbon_optics;
mod ribbon_read;
pub mod ribbon_search;
use ribbon_dense::{H, Section, W};

#[derive(Default)]
struct Desk {
    values: Vec<f32>,
    net: Option<Section>,
    image: Vec<u8>,
    output: Vec<f64>,
}

thread_local! {
    static DESK:RefCell<Desk>=RefCell::new(Desk::default());
}

#[unsafe(no_mangle)]
pub extern "C" fn values(n: usize) -> *mut f32 {
    if n > 1400000 {
        return std::ptr::null_mut();
    }
    DESK.with_borrow_mut(|s| {
        s.values.resize(n, 0.);
        s.values.as_mut_ptr()
    })
}
#[unsafe(no_mangle)]
pub extern "C" fn install() -> usize {
    DESK.with_borrow_mut(|s| {
        s.net = Section::parse(&s.values);
        s.values.clear();
        usize::from(s.net.is_some())
    })
}
#[unsafe(no_mangle)]
pub extern "C" fn lens() -> *const f32 {
    DESK.with_borrow_mut(|s| {
        let Some(net) = &s.net else {
            return std::ptr::null();
        };
        if s.values.len() != W * H || !s.values.iter().all(|v| (0.0..=1.).contains(v)) {
            return std::ptr::null();
        }
        s.values = net.predict(&s.values);
        s.values.as_ptr()
    })
}
#[unsafe(no_mangle)]
pub extern "C" fn page() -> *mut u8 {
    DESK.with_borrow_mut(|s| {
        s.image.resize(128 * 128, 0);
        s.image.as_mut_ptr()
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn traces() -> *const f64 {
    DESK.with_borrow(|s| s.output.as_ptr())
}

#[unsafe(no_mangle)]
pub extern "C" fn develop(axes: usize) -> usize {
    DESK.with_borrow_mut(|s| {
        s.output.clear();
        let Some(net) = &s.net else { return usize::MAX };
        if s.image.len() != 128 * 128 || !(1..=3).contains(&axes) {
            return usize::MAX;
        }
        let data: Vec<_> = s.image.iter().map(|x| (*x as f64) / 255.).collect();
        let mut count = 0;
        for i in 0..2 {
            if axes & (1 << i) == 0 {
                continue;
            }
            let vert = i == 1;
            for p in ribbon_search::search(&data, vert, 6) {
                if let Some(row) = ribbon_read::mark(&s.image, vert, &p, net) {
                    s.output.push(count as f64);
                    s.output.extend(row)
                }
                count += 1;
            }
        }
        s.output.len()
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn examine(axes: usize, num: usize, stage: usize) -> *const f32 {
    DESK.with_borrow_mut(|s| {
        if s.image.len() != 128 * 128 {
            return std::ptr::null();
        }
        let data: Vec<_> = s.image.iter().map(|x| (*x as f64) / 255.).collect();
        let mut ix = 0;
        for j in 0..2 {
            if axes & (1 << j) == 0 {
                continue;
            }
            let vert = j == 1;
            for p in ribbon_search::search(&data, vert, 6) {
                if ix == num {
                    let frame = ribbon_optics::Frame::new(&p, vert);
                    let window = frame.crop(&s.image);
                    if stage == 0 {
                        s.values = window;
                    } else {
                        let Some(net) = &s.net else {
                            return std::ptr::null();
                        };
                        let pred = net.predict(&window);
                        if stage == 1 {
                            s.values = pred;
                        } else {
                            s.values = vec![0.; 128 * 128];
                            frame.scan(&pred, |x, y, a, _| {
                                s.values[ribbon_optics::at(vert, x, y)] = a as f32
                            })
                        }
                    }
                    return s.values.as_ptr();
                }
                ix += 1;
            }
        }
        std::ptr::null()
    })
}
