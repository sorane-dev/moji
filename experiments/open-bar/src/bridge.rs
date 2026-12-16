#[cfg(target_arch = "wasm32")]
mod web {
    use super::{MAX_BYTES, probe};
    use std::cell::RefCell;

    thread_local! {
        static BYTES:RefCell<Vec<u8>>=const{RefCell::new(Vec::new())};
    }

    /// Allocate and return our own buffer. Never read a caller's pointer.
    #[unsafe(no_mangle)]
    pub extern "C" fn prepare(n: usize) -> *mut u8 {
        BYTES.with(|p| {
            let mut b = p.borrow_mut();
            b.clear();
            if !(1..=MAX_BYTES).contains(&n) {
                return std::ptr::null_mut();
            }
            b.resize(n, 0);
            b.as_mut_ptr()
        })
    }

    #[unsafe(no_mangle)]
    pub extern "C" fn run() -> usize {
        BYTES.with(|p| {
            let mut b = p.borrow_mut();
            *b = probe(&b).into_bytes();
            b.len()
        })
    }

    #[unsafe(no_mangle)]
    pub extern "C" fn output() -> *const u8 {
        BYTES.with(|p| p.borrow().as_ptr())
    }
}
