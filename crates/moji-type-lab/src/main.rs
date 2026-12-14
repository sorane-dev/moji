#[cfg(not(target_arch = "wasm32"))]
mod native;

#[cfg(not(target_arch = "wasm32"))]
fn main() -> Result<(), Box<dyn std::error::Error>> {
    native::run()
}

// The offline browser uses the cdylib entry points.
#[cfg(target_arch = "wasm32")]
fn main() {}
