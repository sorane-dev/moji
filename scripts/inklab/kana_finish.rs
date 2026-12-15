//! Match a plan of typographic measurements on an editable cubic outline.
//! One ABI is used for the local experiment and the standalone browser.
pub mod kana_lens;
pub mod kana_pressure;
mod kana_solve;
use std::cell::RefCell;

use kana_lens::{Film, Loops, properties};
thread_local! {
    static GLASS:RefCell<Vec<f64>>=const{RefCell::new(Vec::new())};
}

#[unsafe(no_mangle)]
pub extern "C" fn plate(length: usize) -> *mut f64 {
    if length > 160000 {
        return std::ptr::null_mut();
    }
    GLASS.with_borrow_mut(|v| {
        v.resize(length, 0.);
        v.as_mut_ptr()
    })
}

// input for 0: real alpha in [0,1], row-major. For the other modes:
// contour sizes followed by P0/handle1/handle2. Each point is two doubles.
fn dispatch(
    v: &[f64],
    rings: usize,
    method: usize,
    black: usize,
    steps: usize,
) -> Option<Vec<f64>> {
    if v.iter().any(|x| !x.is_finite() || x.abs() > 4096.) || steps > 12 || black > rings {
        return None;
    }
    if method == 0 {
        return Some(properties(v)?.to_vec());
    }
    let order = Loops::new(v.get(..rings)?)?;
    let n = order.next.len() * 6;
    let x = v.get(rings..rings + n)?;
    if method == 3 {
        return kana_solve::fit(&order, x, black, steps, &v[rings + n..]);
    }
    let mut out = vec![];
    if v.len() != rings + n {
        return None;
    }
    match method {
        1 => {
            let film = Film::paint(&order, x, false);
            out.extend(properties(&film.alpha)?);
            out.extend(film.alpha);
        }
        2 => {
            let (f, j) = Film::paint(&order, x, true).linearize(&order)?;
            out.extend(f);
            for row in j {
                out.extend(row);
            }
        }
        _ => return None,
    }
    Some(out)
}

#[unsafe(no_mangle)]
pub extern "C" fn develop(rings: usize, method: usize, black: usize, steps: usize) -> *const f64 {
    GLASS.with_borrow_mut(|v| {
        let Some(out) = dispatch(v, rings, method, black, steps) else {
            return std::ptr::null();
        };
        if !out.iter().all(|x| x.is_finite()) {
            return std::ptr::null();
        }
        *v = out;
        v.as_ptr()
    })
}
