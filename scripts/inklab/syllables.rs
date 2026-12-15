//! Combined kernel for independent proof and portable kana composition.
mod kana_eye;
pub mod kana_space;
mod kana_tips;
use std::cell::RefCell;

thread_local! {
    static TABLE:RefCell<Vec<f64>>=const{RefCell::new(Vec::new())};
}

#[unsafe(no_mangle)]
pub extern "C" fn tray(n: usize) -> *mut f64 {
    if n > 250000 {
        return std::ptr::null_mut();
    }
    TABLE.with_borrow_mut(|v| {
        v.resize(n, 0.);
        v.as_mut_ptr()
    })
}

#[unsafe(no_mangle)]
pub extern "C" fn study(mode: usize) -> *const f64 {
    TABLE.with_borrow_mut(|v| {
        let Some(y) = (match mode {
            0 => kana_eye::observe(v),
            1 | 2 => kana_tips::read(v, mode == 2),
            _ => None,
        }) else {
            return std::ptr::null();
        };
        if y.iter().any(|z| !z.is_finite()) {
            return std::ptr::null();
        }
        v.clear();
        v.push(y.len() as f64);
        v.extend(y);
        v.as_ptr()
    })
}
