use moji_kage_eval::metrics::{
    chamfer_and_hausdorff95, compute_ious, compute_ssim, count_enclosed_counters,
    distance_transform_2d,
};
use moji_kage_eval::raster::rasterize_kage_path;
use moji_kage_engine::{RenderOptions, render_glyph};
use moji_kage_format::MemoryGlyphStore;

#[test]
fn edt_and_chamfer_are_exact_on_known_squares() {
    let side = 32usize;
    let mut a = vec![0u8; side * side];
    let mut b = vec![0u8; side * side];

    for y in 8..24 {
        for x in 8..24 {
            a[y * side + x] = 255;
        }
    }
    for y in 10..26 {
        for x in 8..24 {
            b[y * side + x] = 255;
        }
    }

    let dt = distance_transform_2d(&[true, false, false, false], 2);
    assert!((dt[0] - 0.0).abs() < 1e-6);
    assert!((dt[1] - 1.0).abs() < 1e-6);
    assert!((dt[3] - std::f64::consts::SQRT_2).abs() < 1e-6);

    let (iou, _) = compute_ious(&a, &a);
    assert!((iou - 1.0).abs() < 1e-6);
    let ssim = compute_ssim(&a, &a, side);
    assert!((ssim - 1.0).abs() < 1e-6);

    let (chamfer_same, h95_same) = chamfer_and_hausdorff95(&a, &a, side);
    assert!(chamfer_same < 1e-6);
    assert!(h95_same < 1e-6);

    let (chamfer_shift, h95_shift) = chamfer_and_hausdorff95(&a, &b, side);
    assert!(chamfer_shift > 0.3 && chamfer_shift <= 2.0);
    assert!((h95_shift - 2.0).abs() < 1e-6);
}

#[test]
fn detects_enclosed_counters_in_mouth_and_sun() {
    let mut store = MemoryGlyphStore::new();
    store.insert(
        "u53e3-j",
        "1:12:13:42:46:42:154$1:2:2:42:46:158:46$1:22:23:158:46:158:154$1:2:2:42:154:158:154",
    );
    store.insert(
        "u65e5-j",
        "1:12:13:46:32:46:168$1:2:2:46:32:154:32$1:22:23:154:32:154:168$1:2:2:46:98:154:98$1:2:2:46:168:154:168",
    );

    let p_mouth = render_glyph(&store, "u53e3-j", &RenderOptions::default()).unwrap();
    let m_mouth = rasterize_kage_path(&p_mouth, 128);
    let (c_mouth, area_mouth) = count_enclosed_counters(&m_mouth, 128);
    assert_eq!(c_mouth, 1);
    assert!(area_mouth > 0.10);

    let p_sun = render_glyph(&store, "u65e5-j", &RenderOptions::default()).unwrap();
    let m_sun = rasterize_kage_path(&p_sun, 128);
    let (c_sun, _) = count_enclosed_counters(&m_sun, 128);
    assert_eq!(c_sun, 2);
}
