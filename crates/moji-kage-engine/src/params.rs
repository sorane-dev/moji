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
pub struct ParamSpec<P: 'static = MinchoParams> {
    pub name: &'static str,
    pub min: f64,
    pub max: f64,
    pub step: f64,
    pub get: fn(&P) -> f64,
    pub set: fn(&mut P, f64),
}

pub type GothicParamSpec = ParamSpec<GothicParams>;

macro_rules! param_spec {
    ($ty:ty, $field:ident, $min:expr, $max:expr, $step:expr) => {
        ParamSpec {
            name: stringify!($field),
            min: $min,
            max: $max,
            step: $step,
            get: |p: &$ty| p.$field,
            set: |p: &mut $ty, v| p.$field = v.clamp($min, $max),
        }
    };
}

impl MinchoParams {
    /// Bounded parameter specifications exposed to the automated tuning loop.
    pub fn tunable_specs() -> &'static [ParamSpec<Self>] {
        &[
            param_spec!(Self, vert_half_w, 4.5, 10.5, 0.25),
            param_spec!(Self, curve_half_w, 4.5, 10.5, 0.25),
            param_spec!(Self, horiz_half_w, 1.6, 5.2, 0.20),
            param_spec!(Self, diag_contrast, 0.35, 1.00, 0.08),
            param_spec!(Self, density_strength, 0.0, 0.65, 0.06),
            param_spec!(Self, density_min_scale, 0.50, 0.90, 0.05),
            param_spec!(Self, density_global_thresh, 6.0, 16.0, 1.5),
            param_spec!(Self, uroko_w, 6.0, 22.0, 1.5),
            param_spec!(Self, uroko_h, 4.0, 15.0, 1.0),
            param_spec!(Self, uroko_curve, 0.0, 0.7, 0.12),
            param_spec!(Self, right_sweep_max_w, 5.0, 12.5, 0.6),
            param_spec!(Self, right_sweep_start_w, 0.7, 3.0, 0.3),
            param_spec!(Self, right_sweep_foot_len, 2.0, 24.0, 2.0),
            param_spec!(Self, dot_end_w, 4.5, 11.0, 0.5),
            param_spec!(Self, dot_start_w, 0.6, 2.8, 0.25),
            param_spec!(Self, sweep_head_ratio, 0.12, 0.60, 0.06),
            param_spec!(Self, sweep_taper_exp, 0.70, 2.80, 0.15),
            param_spec!(Self, vert_head_extra_x, 1.0, 7.0, 0.6),
            param_spec!(Self, vert_head_extra_y, 1.0, 7.0, 0.6),
            param_spec!(Self, vert_head_slant, 0.5, 6.0, 0.6),
            param_spec!(Self, corner_tr_extra_x, 1.5, 9.0, 0.8),
            param_spec!(Self, corner_tr_extra_y, 1.5, 8.5, 0.7),
            param_spec!(Self, box_bottom_overhang, 0.5, 10.5, 0.7),
            param_spec!(Self, hook_left_dx, 8.0, 26.0, 1.5),
            param_spec!(Self, hook_left_dy, 2.0, 14.0, 1.2),
            param_spec!(Self, hook_up_dx, -6.0, 10.0, 1.5),
            param_spec!(Self, hook_up_dy, 8.0, 30.0, 1.5),
            param_spec!(Self, bend_radius, 8.0, 26.0, 2.0),
            param_spec!(Self, bend_horiz_ratio, 0.45, 1.00, 0.07),
            param_spec!(Self, scale_x, 0.90, 1.12, 0.008),
            param_spec!(Self, scale_y, 0.90, 1.12, 0.008),
            param_spec!(Self, offset_x, -8.0, 8.0, 0.5),
            param_spec!(Self, offset_y, -8.0, 8.0, 0.5),
        ]
    }

    /// Focused subset of core density and stroke-weight parameters for rebalancing
    /// without distorting already-converged Mincho serif/head/framing geometry.
    pub fn tunable_weight_density_specs() -> &'static [ParamSpec<Self>] {
        &[
            param_spec!(Self, density_strength, 0.0, 0.65, 0.04),
            param_spec!(Self, density_min_scale, 0.50, 0.90, 0.04),
            param_spec!(Self, density_global_thresh, 6.0, 16.0, 1.0),
            param_spec!(Self, vert_half_w, 4.5, 10.5, 0.15),
            param_spec!(Self, curve_half_w, 4.5, 10.5, 0.15),
            param_spec!(Self, horiz_half_w, 1.6, 5.2, 0.10),
            param_spec!(Self, uroko_h, 4.0, 15.0, 0.5),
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
            scale_y: 1.0567140000000002,
            offset_x: 0.589253125,
            offset_y: -0.5,

            horiz_half_w: 6.227480187142704,
            vert_half_w: 7.904339234001779,
            curve_half_w: 7.012085303037997,
            diag_contrast: 0.2003105,
            modifier_thin_scale: 0.82,

            open_end_ext: 0.30849000000000004,
            connect_overlap: 0.8761970000000001,
            corner_overhang: 0.55,
            box_bottom_overhang: 6.680505000000001,

            hook_left_dx: 24.0,
            hook_left_dy: 1.0,
            hook_left_w: 0.9875,
            hook_up_dx: 0.40000000000000013,
            hook_up_dy: 17.792499999999997,
            hook_up_w: 0.8,

            sweep_taper_start: 0.293409,
            sweep_tip_w: 0.15,
            sweep_taper_exp: 3.4155,
            right_sweep_start_w: 0.70228,
            right_sweep_end_w: 1.01543,

            dot_start_w: 0.7420694999999996,
            dot_end_w: 1.02,
            kana_curve_ratio: 1.1569,

            bend_radius: 11.025,
            otsu_radius: 22.0,

            density_strength: 0.7973305000000005,
            density_min_scale: 0.54,
            density_global_thresh: 8.037965,
        }
    }
}

impl GothicParams {
    /// Bounded parameter specifications exposed to the automated Gothic tuning loop.
    pub fn tunable_specs() -> &'static [ParamSpec<Self>] {
        &[
            param_spec!(Self, vert_half_w, 3.5, 10.5, 0.20),
            param_spec!(Self, horiz_half_w, 3.0, 9.5, 0.20),
            param_spec!(Self, curve_half_w, 3.5, 10.5, 0.20),
            param_spec!(Self, diag_contrast, 0.00, 1.00, 0.08),
            param_spec!(Self, density_strength, 0.20, 1.60, 0.08),
            param_spec!(Self, density_min_scale, 0.40, 0.82, 0.04),
            param_spec!(Self, density_global_thresh, 4.0, 16.0, 1.2),
            param_spec!(Self, kana_curve_ratio, 0.75, 1.25, 0.04),
            param_spec!(Self, open_end_ext, 0.0, 0.80, 0.08),
            param_spec!(Self, connect_overlap, 0.20, 1.05, 0.08),
            param_spec!(Self, corner_overhang, 0.0, 1.80, 0.15),
            param_spec!(Self, box_bottom_overhang, 3.0, 13.0, 0.8),
            param_spec!(Self, hook_left_dx, 10.0, 24.0, 1.2),
            param_spec!(Self, hook_left_dy, 1.0, 10.0, 0.8),
            param_spec!(Self, hook_left_w, 0.55, 1.05, 0.05),
            param_spec!(Self, hook_up_dx, -6.0, 2.0, 0.8),
            param_spec!(Self, hook_up_dy, 10.0, 26.0, 1.5),
            param_spec!(Self, hook_up_w, 0.55, 1.05, 0.05),
            param_spec!(Self, sweep_taper_start, 0.05, 0.80, 0.08),
            param_spec!(Self, sweep_tip_w, 0.15, 0.95, 0.08),
            param_spec!(Self, sweep_taper_exp, 0.80, 3.50, 0.20),
            param_spec!(Self, right_sweep_start_w, 0.35, 1.25, 0.08),
            param_spec!(Self, right_sweep_end_w, 0.75, 1.55, 0.08),
            param_spec!(Self, dot_start_w, 0.35, 1.20, 0.08),
            param_spec!(Self, dot_end_w, 0.75, 1.55, 0.08),
            param_spec!(Self, bend_radius, 2.0, 24.0, 1.5),
            param_spec!(Self, otsu_radius, 8.0, 40.0, 2.0),
            param_spec!(Self, modifier_thin_scale, 0.65, 1.00, 0.05),
            param_spec!(Self, scale_x, 0.90, 1.14, 0.008),
            param_spec!(Self, scale_y, 0.90, 1.14, 0.008),
            param_spec!(Self, offset_x, -8.0, 8.0, 0.5),
            param_spec!(Self, offset_y, -8.0, 8.0, 0.5),
        ]
    }

    /// Focused subset of core density and stroke-weight parameters for Gothic rebalancing.
    pub fn tunable_weight_density_specs() -> &'static [ParamSpec<Self>] {
        &[
            param_spec!(Self, density_strength, 0.20, 1.60, 0.05),
            param_spec!(Self, density_min_scale, 0.40, 0.82, 0.04),
            param_spec!(Self, density_global_thresh, 4.0, 16.0, 1.0),
            param_spec!(Self, vert_half_w, 3.5, 10.5, 0.12),
            param_spec!(Self, horiz_half_w, 3.0, 9.5, 0.12),
            param_spec!(Self, curve_half_w, 3.5, 10.5, 0.12),
            param_spec!(Self, kana_curve_ratio, 0.75, 1.25, 0.03),
        ]
    }
}
