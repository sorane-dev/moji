use moji_type_lab::{features::Structure, model::Designer};
use serde::Deserialize;
const WEIGHTS: &[u8] = include_bytes!("../../../presets/type-lab/optics.safetensors");

#[derive(Deserialize)]
struct TestCase {
    x: Vec<Vec<f32>>,
    rel: Vec<u8>,
    cond: Vec<f32>,
    local: Vec<[f32; 5]>,
    mean: [f32; 9],
    flow: [f32; 9],
}

#[test]
fn pytorch_and_native_predictions_agree() {
    let fixture: TestCase =
        serde_json::from_str(include_str!("../../../presets/type-lab/parity.json")).unwrap();
    let model = Designer::load(WEIGHTS).unwrap();
    let mut g = Structure::default();
    g.tokens = fixture.x;
    g.relations = fixture.rel;
    let output = model.predict(&g, &fixture.cond.try_into().unwrap(), 0);
    let mut worst = 0f32;
    for (a, b) in output
        .flow
        .iter()
        .zip(fixture.flow)
        .chain(output.mean.iter().zip(fixture.mean))
        .chain(
            output
                .local
                .iter()
                .flatten()
                .zip(fixture.local.into_iter().flatten()),
        )
    {
        assert!(a.is_finite());
        worst = worst.max((a - b).abs());
    }
    println!("max absolute difference: {worst}");
    assert!(worst < 0.0001);
}
