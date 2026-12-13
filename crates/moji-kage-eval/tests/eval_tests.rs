use moji_kage_engine::{RenderOptions, render_glyph};
use moji_kage_eval::metrics::{
    RefDistanceField, chamfer_and_hausdorff95, chamfer_and_hausdorff95_with_ref_dt,
    chamfer_with_ref_dt, compute_ious, compute_ssim, count_enclosed_counters,
    distance_transform_2d,
};
use moji_kage_eval::raster::rasterize_kage_path;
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
fn ref_distance_field_matches_chamfer_and_handles_empty_masks() {
    let side = 32usize;
    let mut a = vec![0u8; side * side];
    let mut b = vec![0u8; side * side];
    for y in 6..22 {
        for x in 7..23 {
            a[y * side + x] = 255;
        }
    }
    for y in 9..26 {
        for x in 10..27 {
            b[y * side + x] = 255;
        }
    }

    let rf_b = RefDistanceField::from_mask(&b, side);
    let (ref_ch, ref_h95) = chamfer_and_hausdorff95(&a, &b, side);
    let cached_ch = chamfer_with_ref_dt(&a, &rf_b);
    let (cached_ch2, cached_h95) = chamfer_and_hausdorff95_with_ref_dt(&a, &rf_b);
    assert!((cached_ch - ref_ch).abs() < 1e-12);
    assert!((cached_ch2 - ref_ch).abs() < 1e-12);
    assert!((cached_h95 - ref_h95).abs() < 1e-12);

    let empty = vec![0u8; side * side];
    let rf_empty = RefDistanceField::from_mask(&empty, side);
    assert!((chamfer_with_ref_dt(&a, &rf_empty) - side as f64).abs() < 1e-12);
    assert!((chamfer_with_ref_dt(&empty, &rf_b) - side as f64).abs() < 1e-12);
    let (e_ch, e_h95) = chamfer_and_hausdorff95_with_ref_dt(&empty, &rf_b);
    assert!((e_ch - side as f64).abs() < 1e-12);
    assert!((e_h95 - side as f64).abs() < 1e-12);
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

#[test]
fn png_gray4_roundtrips_even_and_odd_widths() {
    use moji_kage_eval::raster::encode_png_gray4;

    // Even width (4x2) and odd width (3x2)
    for (w, h, pixels) in [
        (4u32, 2u32, vec![0u8, 128, 255, 64, 255, 0, 128, 200]),
        (3u32, 2u32, vec![0u8, 128, 255, 255, 128, 0]),
    ] {
        let encoded = encode_png_gray4(w, h, &pixels).expect("encode gray4");
        let decoder = png::Decoder::new(std::io::Cursor::new(&encoded));
        let mut reader = decoder.read_info().expect("read png info");
        assert_eq!(reader.info().width, w);
        assert_eq!(reader.info().height, h);
        assert_eq!(reader.info().color_type, png::ColorType::Grayscale);
        assert_eq!(reader.info().bit_depth, png::BitDepth::Four);

        let mut buf = vec![0u8; reader.output_buffer_size().unwrap()];
        let frame = reader.next_frame(&mut buf).expect("decode frame");
        let row_bytes = (w as usize).div_ceil(2);
        let decoded = &buf[..frame.buffer_size()];
        let unpack = |x: usize, y: usize| -> u8 {
            let b = decoded[y * row_bytes + x / 2];
            if x.is_multiple_of(2) {
                b >> 4
            } else {
                b & 0x0F
            }
        };

        assert_eq!(unpack(0, 0), 0); // 0 -> 0
        assert_eq!(unpack(1, 0), 8); // 128 -> (128*15+127)/255 = 8
        assert_eq!(unpack(2, 0), 15); // 255 -> 15
        if w == 3 {
            assert_eq!(unpack(0, 1), 15);
            assert_eq!(unpack(1, 1), 8);
            assert_eq!(unpack(2, 1), 0);
        }
    }
}
