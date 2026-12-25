//! Check a saved GlyphEncoderNet on both backends and exercise FP16 autodiff.
//! Build with --features moji-kage-ai/wgpu. The actual training uses FP32.

use burn::{prelude::*, tensor::DType};
use moji_kage_ai::neural::{GlyphEncoderNet, load_module_bpk, resolve_burn_device};
use std::{hint::black_box, path::Path, time::Instant};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

fn embedding(device: &Device, checkpoint: &Path) -> Result<Vec<f32>> {
    let mut model = GlyphEncoderNet::new(device);
    load_module_bpk(&mut model, checkpoint)?;
    let input: Vec<f32> = (0..5 * 64 * 64).map(|i| (i % 113) as f32 / 112.).collect();
    let input = Tensor::<1>::from_floats(input.as_slice(), device).reshape([1, 5, 64, 64]);
    let output = model.embed_to_vec(input.clone());
    assert_eq!(output.len(), 128);
    assert!(output.iter().all(|v| v.is_finite()));
    let start = Instant::now();
    for _ in 0..20 {
        black_box(model.embed_to_vec(input.clone()));
    }
    println!(
        "{device:?}: {:.3} ms/embedding",
        start.elapsed().as_secs_f64() * 1000. / 20.
    );
    Ok(output)
}

fn main() -> Result<()> {
    let arg = std::env::args_os()
        .nth(1)
        .ok_or("expected an encoder .bpk path")?;
    let checkpoint = Path::new(&arg);
    let gpu = resolve_burn_device("wgpu");
    let cpu = resolve_burn_device("flex");
    if gpu == cpu {
        return Err("wgpu resolved to CPU. Build with --features moji-kage-ai/wgpu".into());
    }
    let a = embedding(&gpu, checkpoint)?;
    let b = embedding(&cpu, checkpoint)?;
    let difference = a
        .iter()
        .zip(&b)
        .map(|(x, y)| (x - y).abs())
        .fold(0_f32, f32::max);
    println!("CPU/GPU max embedding difference: {difference:.8}");
    assert!(difference < 1e-3);

    // For a 32x32 matrix X of ones, mean(X X) = 32 and each gradient is 2/32.
    let x = Tensor::<2>::ones([32, 32], &gpu.autodiff())
        .cast(DType::F16)
        .require_grad();
    let loss = x.clone().matmul(x.clone()).mean();
    assert_eq!(loss.clone().cast(DType::F32).into_scalar::<f32>(), 32.);
    let grad = x
        .grad(&loss.backward())
        .ok_or("missing gradient")?
        .cast(DType::F32);
    let values = grad
        .into_data()
        .try_to_vec::<f32>()
        .expect("converted to FP32");
    assert_eq!(values.len(), 32 * 32);
    assert!(values.iter().all(|v| (*v - 0.0625).abs() < 1e-4));
    println!("FP16 matrix multiplication and backward pass verified");
    Ok(())
}
