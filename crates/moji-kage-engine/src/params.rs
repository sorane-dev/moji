use serde::{Deserialize, Serialize};

/// Global typographic parameters for the clean-room Mincho synthesizer.
///
/// All linear dimensions are expressed in the 200x200 KAGE coordinate system
/// unless noted otherwise.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct MinchoParams {
    // --- EM Framing (around center (100, 100)) ---
    pub scale_x: f64,
    pub scale_y: f64,
    pub offset_x: f64,
    pub offset_y: f64,

    // --- Core Stroke Half-Widths ---
    pub horiz_half_w: f64,
    pub vert_half_w: f64,
    pub curve_half_w: f64,
    pub diag_contrast: f64,
    pub modifier_thin_scale: f64,

    // --- Horizontal Uroko (うろこ) ---
    pub uroko_w: f64,
    pub uroko_h: f64,
    pub uroko_curve: f64,
    pub uroko_short_threshold: f64,

    // --- Vertical Entry (打ち込み) & Enclosure Corners ---
    pub vert_head_extra_x: f64,
    pub vert_head_extra_y: f64,
    pub vert_head_slant: f64,
    pub corner_tr_extra_x: f64,
    pub corner_tr_extra_y: f64,
    pub corner_tl_overhang: f64,
    pub box_bottom_overhang: f64,
    pub vert_tail_bulge: f64,

    // --- Hooks (はね) ---
    pub hook_left_dx: f64,
    pub hook_left_dy: f64,
    pub hook_left_w: f64,
    pub hook_up_dx: f64,
    pub hook_up_dy: f64,
    pub hook_up_w: f64,

    // --- Sweeps (左払い / 右払い) ---
    pub sweep_head_ratio: f64,
    pub sweep_tip_w: f64,
    pub sweep_taper_exp: f64,
    pub right_sweep_start_w: f64,
    pub right_sweep_max_w: f64,
    pub right_sweep_foot_len: f64,
    pub right_sweep_foot_drop: f64,

    // --- Dots (点) ---
    pub dot_start_w: f64,
    pub dot_end_w: f64,
    pub dot_taper_exp: f64,

    // --- Bends (折れ / 乙) ---
    pub bend_radius: f64,
    pub bend_horiz_ratio: f64,

    // --- Optical Density Compensation ---
    pub density_strength: f64,
    pub density_min_scale: f64,
    pub density_global_thresh: f64,
}

impl Default for MinchoParams {
    fn default() -> Self {
        Self {
            scale_x: 1.0189,
            scale_y: 1.013219375,
            offset_x: -0.78875,
            offset_y: 0.1992,

            horiz_half_w: 2.824325,
            vert_half_w: 5.982245,
            curve_half_w: 6.965974999999999,
            diag_contrast: 0.35,
            modifier_thin_scale: 0.84,

            uroko_w: 21.683125,
            uroko_h: 10.81523125,
            uroko_curve: 0.152,
            uroko_short_threshold: 40.0,

            vert_head_extra_x: 1.12675,
            vert_head_extra_y: 3.0,
            vert_head_slant: 3.4635,
            corner_tr_extra_x: 7.44,
            corner_tr_extra_y: 8.5,
            corner_tl_overhang: 1.6,
            box_bottom_overhang: 10.5,
            vert_tail_bulge: 0.8,

            hook_left_dx: 26.0,
            hook_left_dy: 10.62,
            hook_left_w: 0.88,
            hook_up_dx: -4.396275,
            hook_up_dy: 30.0,
            hook_up_w: 0.88,

            sweep_head_ratio: 0.26,
            sweep_tip_w: 0.45,
            sweep_taper_exp: 2.8,
            right_sweep_start_w: 3.0,
            right_sweep_max_w: 6.789175,
            right_sweep_foot_len: 11.2,
            right_sweep_foot_drop: 3.4,

            dot_start_w: 1.86516875,
            dot_end_w: 6.153625,
            dot_taper_exp: 0.68,

            bend_radius: 9.40425,
            bend_horiz_ratio: 1.0,

            density_strength: 0.433,
            density_min_scale: 0.64,
            density_global_thresh: 10.641874999999999,
        }
    }
}

/// Metadata + accessor for bounded optimization over a single global parameter.
#[derive(Debug, Clone, Copy)]
pub struct ParamSpec {
    pub name: &'static str,
    pub min: f64,
    pub max: f64,
    pub step: f64,
    pub get: fn(&MinchoParams) -> f64,
    pub set: fn(&mut MinchoParams, f64),
}

macro_rules! pspec {
    ($field:ident, $min:expr, $max:expr, $step:expr) => {
        ParamSpec {
            name: stringify!($field),
            min: $min,
            max: $max,
            step: $step,
            get: |p| p.$field,
            set: |p, v| p.$field = v.clamp($min, $max),
        }
    };
}

impl MinchoParams {
    /// Bounded parameter specifications exposed to the automated tuning loop.
    pub fn tunable_specs() -> &'static [ParamSpec] {
        &[
            pspec!(vert_half_w, 4.5, 10.5, 0.25),
            pspec!(curve_half_w, 4.5, 10.5, 0.25),
            pspec!(horiz_half_w, 1.6, 5.2, 0.20),
            pspec!(diag_contrast, 0.35, 1.00, 0.08),
            pspec!(density_strength, 0.0, 0.65, 0.06),
            pspec!(density_min_scale, 0.50, 0.90, 0.05),
            pspec!(density_global_thresh, 6.0, 16.0, 1.5),
            pspec!(uroko_w, 6.0, 22.0, 1.5),
            pspec!(uroko_h, 4.0, 15.0, 1.0),
            pspec!(uroko_curve, 0.0, 0.7, 0.12),
            pspec!(right_sweep_max_w, 5.0, 12.5, 0.6),
            pspec!(right_sweep_start_w, 0.7, 3.0, 0.3),
            pspec!(right_sweep_foot_len, 2.0, 24.0, 2.0),
            pspec!(dot_end_w, 4.5, 11.0, 0.5),
            pspec!(dot_start_w, 0.6, 2.8, 0.25),
            pspec!(sweep_head_ratio, 0.12, 0.60, 0.06),
            pspec!(sweep_taper_exp, 0.70, 2.80, 0.15),
            pspec!(vert_head_extra_x, 1.0, 7.0, 0.6),
            pspec!(vert_head_extra_y, 1.0, 7.0, 0.6),
            pspec!(vert_head_slant, 0.5, 6.0, 0.6),
            pspec!(corner_tr_extra_x, 1.5, 9.0, 0.8),
            pspec!(corner_tr_extra_y, 1.5, 8.5, 0.7),
            pspec!(box_bottom_overhang, 0.5, 10.5, 0.7),
            pspec!(hook_left_dx, 8.0, 26.0, 1.5),
            pspec!(hook_left_dy, 2.0, 14.0, 1.2),
            pspec!(hook_up_dx, -6.0, 10.0, 1.5),
            pspec!(hook_up_dy, 8.0, 30.0, 1.5),
            pspec!(bend_radius, 8.0, 26.0, 2.0),
            pspec!(bend_horiz_ratio, 0.45, 1.00, 0.07),
            pspec!(scale_x, 0.90, 1.12, 0.008),
            pspec!(scale_y, 0.90, 1.12, 0.008),
            pspec!(offset_x, -8.0, 8.0, 0.5),
            pspec!(offset_y, -8.0, 8.0, 0.5),
        ]
    }

    /// Focused subset of core density and stroke-weight parameters for rebalancing
    /// without distorting already-converged Mincho serif/head/framing geometry.
    pub fn tunable_weight_density_specs() -> &'static [ParamSpec] {
        &[
            pspec!(density_strength, 0.0, 0.65, 0.04),
            pspec!(density_min_scale, 0.50, 0.90, 0.04),
            pspec!(density_global_thresh, 6.0, 16.0, 1.0),
            pspec!(vert_half_w, 4.5, 10.5, 0.15),
            pspec!(curve_half_w, 4.5, 10.5, 0.15),
            pspec!(horiz_half_w, 1.6, 5.2, 0.10),
            pspec!(uroko_h, 4.0, 15.0, 0.5),
        ]
    }
}

/// Global typographic parameters for the clean-room Kaku-Gothic synthesizer.
///
/// All linear dimensions are expressed in the 200x200 KAGE coordinate system
/// unless noted otherwise.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct GothicParams {
    // --- EM Framing (around center (100, 100)) ---
    pub scale_x: f64,
    pub scale_y: f64,
    pub offset_x: f64,
    pub offset_y: f64,

    // --- Core Stroke Half-Widths ---
    pub horiz_half_w: f64,
    pub vert_half_w: f64,
    pub curve_half_w: f64,
    pub diag_contrast: f64,
    pub modifier_thin_scale: f64,

    // --- Terminals & Enclosure Corners ---
    pub open_end_ext: f64,
    pub connect_overlap: f64,
    pub corner_overhang: f64,
    pub box_bottom_overhang: f64,

    // --- Hooks (はね) ---
    pub hook_left_dx: f64,
    pub hook_left_dy: f64,
    pub hook_left_w: f64,
    pub hook_up_dx: f64,
    pub hook_up_dy: f64,
    pub hook_up_w: f64,

    // --- Sweeps (左払い / 右払い) ---
    pub sweep_taper_start: f64,
    pub sweep_tip_w: f64,
    pub sweep_taper_exp: f64,
    pub right_sweep_start_w: f64,
    pub right_sweep_end_w: f64,

    // --- Dots (点) & Kana ---
    pub dot_start_w: f64,
    pub dot_end_w: f64,
    pub kana_curve_ratio: f64,

    // --- Bends (折れ / 乙) ---
    pub bend_radius: f64,
    pub otsu_radius: f64,

    // --- Optical Density Compensation ---
    pub density_strength: f64,
    pub density_min_scale: f64,
    pub density_global_thresh: f64,
}

impl Default for GothicParams {
    fn default() -> Self {
        Self {
            scale_x: 1.0483600000000002,
            scale_y: 1.043514,
            offset_x: 1.0,
            offset_y: -0.675,

            horiz_half_w: 5.636479495557051,
            vert_half_w: 6.904340776561758,
            curve_half_w: 6.5774911020253715,
            diag_contrast: 0.1,
            modifier_thin_scale: 0.82,

            open_end_ext: 0.40032000000000006,
            connect_overlap: 0.8225374999999999,
            corner_overhang: 0.55,
            box_bottom_overhang: 10.459999999999999,

            hook_left_dx: 19.0,
            hook_left_dy: 2.5,
            hook_left_w: 0.92,
            hook_up_dx: 0.40000000000000013,
            hook_up_dy: 16.525,
            hook_up_w: 0.8,

            sweep_taper_start: 0.57994,
            sweep_tip_w: 0.3885199999999998,
            sweep_taper_exp: 2.945075,
            right_sweep_start_w: 1.05,
            right_sweep_end_w: 1.2052300000000002,

            dot_start_w: 0.99763,
            dot_end_w: 1.02,
            kana_curve_ratio: 1.1,

            bend_radius: 15.0,
            otsu_radius: 22.0,

            density_strength: 0.7610800000000004,
            density_min_scale: 0.54,
            density_global_thresh: 12.732999999999999,
        }
    }
}

/// Metadata + accessor for bounded optimization over a single global `GothicParams` parameter.
#[derive(Debug, Clone, Copy)]
pub struct GothicParamSpec {
    pub name: &'static str,
    pub min: f64,
    pub max: f64,
    pub step: f64,
    pub get: fn(&GothicParams) -> f64,
    pub set: fn(&mut GothicParams, f64),
}

macro_rules! gpspec {
    ($field:ident, $min:expr, $max:expr, $step:expr) => {
        GothicParamSpec {
            name: stringify!($field),
            min: $min,
            max: $max,
            step: $step,
            get: |p| p.$field,
            set: |p, v| p.$field = v.clamp($min, $max),
        }
    };
}

impl GothicParams {
    /// Bounded parameter specifications exposed to the automated Gothic tuning loop.
    pub fn tunable_specs() -> &'static [GothicParamSpec] {
        &[
            gpspec!(vert_half_w, 3.5, 9.0, 0.20),
            gpspec!(horiz_half_w, 3.0, 8.0, 0.20),
            gpspec!(curve_half_w, 3.5, 9.0, 0.20),
            gpspec!(diag_contrast, 0.10, 1.00, 0.08),
            gpspec!(density_strength, 0.20, 1.35, 0.08),
            gpspec!(density_min_scale, 0.48, 0.78, 0.04),
            gpspec!(density_global_thresh, 7.0, 15.0, 1.2),
            gpspec!(kana_curve_ratio, 0.75, 1.10, 0.04),
            gpspec!(open_end_ext, 0.0, 0.65, 0.08),
            gpspec!(connect_overlap, 0.0, 0.85, 0.10),
            gpspec!(corner_overhang, 0.0, 1.60, 0.15),
            gpspec!(box_bottom_overhang, 4.0, 10.5, 0.8),
            gpspec!(hook_left_dx, 11.0, 19.0, 1.2),
            gpspec!(hook_left_dy, 2.5, 8.0, 0.8),
            gpspec!(hook_left_w, 0.68, 0.92, 0.05),
            gpspec!(hook_up_dx, -5.0, 0.5, 0.8),
            gpspec!(hook_up_dy, 12.0, 24.0, 1.5),
            gpspec!(hook_up_w, 0.68, 0.92, 0.05),
            gpspec!(sweep_taper_start, 0.05, 0.65, 0.08),
            gpspec!(sweep_tip_w, 0.15, 0.85, 0.08),
            gpspec!(sweep_taper_exp, 0.80, 3.00, 0.20),
            gpspec!(right_sweep_start_w, 0.35, 1.05, 0.08),
            gpspec!(right_sweep_end_w, 0.75, 1.40, 0.08),
            gpspec!(dot_start_w, 0.35, 1.05, 0.08),
            gpspec!(dot_end_w, 0.75, 1.40, 0.08),
            gpspec!(bend_radius, 3.0, 20.0, 1.5),
            gpspec!(otsu_radius, 10.0, 36.0, 2.0),
            gpspec!(modifier_thin_scale, 0.65, 1.00, 0.05),
            gpspec!(scale_x, 0.90, 1.12, 0.008),
            gpspec!(scale_y, 0.90, 1.12, 0.008),
            gpspec!(offset_x, -8.0, 8.0, 0.5),
            gpspec!(offset_y, -8.0, 8.0, 0.5),
        ]
    }

    /// Focused subset of core density and stroke-weight parameters for Gothic rebalancing.
    pub fn tunable_weight_density_specs() -> &'static [GothicParamSpec] {
        &[
            gpspec!(density_strength, 0.20, 1.35, 0.05),
            gpspec!(density_min_scale, 0.48, 0.78, 0.04),
            gpspec!(density_global_thresh, 7.0, 15.0, 1.0),
            gpspec!(vert_half_w, 3.5, 9.0, 0.12),
            gpspec!(horiz_half_w, 3.0, 8.0, 0.12),
            gpspec!(curve_half_w, 3.5, 9.0, 0.12),
            gpspec!(kana_curve_ratio, 0.75, 1.10, 0.03),
        ]
    }
}
