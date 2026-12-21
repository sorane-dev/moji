use serde::{Deserialize, Serialize};

const fn default_mincho_global_tau() -> f64 {
    64.0
}

const fn default_gothic_global_tau() -> f64 {
    20.0
}

const fn default_gothic_cubic_width_ratio() -> f64 {
    1.0
}

const fn default_one() -> f64 {
    1.0
}

const fn default_zero() -> f64 {
    0.0
}

const fn default_mincho_cubic_width_ratio() -> f64 {
    0.92
}

const fn default_mincho_box_bottom_right_ratio() -> f64 {
    0.75
}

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
    #[serde(default = "default_mincho_global_tau")]
    pub density_global_tau: f64,
    #[serde(default = "default_one")]
    pub horiz_density_ratio: f64,
    #[serde(default = "default_one")]
    pub horiz_enclosed_ratio: f64,
    #[serde(default = "default_mincho_cubic_width_ratio")]
    pub cubic_width_ratio: f64,
    #[serde(default = "default_mincho_box_bottom_right_ratio")]
    pub box_bottom_right_ratio: f64,
    #[serde(default = "default_zero")]
    pub flat_sweep_head_boost: f64,

    // --- Calligraphic Kana Framing & Stroke Balance (v7; neutral defaults preserve v6) ---
    #[serde(default = "default_one")]
    pub kana_scale_x: f64,
    #[serde(default = "default_one")]
    pub kana_scale_y: f64,
    #[serde(default = "default_zero")]
    pub kana_offset_x: f64,
    #[serde(default = "default_zero")]
    pub kana_offset_y: f64,
    #[serde(default = "default_one")]
    pub kana_width_ratio: f64,
    #[serde(default = "default_one")]
    pub small_kana_scale: f64,

    // --- Calligraphic Kana Brush, Joined-Arch Floor & Latin Weight (v10; neutral defaults preserve v6) ---
    #[serde(default = "default_one")]
    pub kana_cubic_ratio: f64,
    #[serde(default = "default_zero")]
    pub kana_contrast_boost: f64,
    #[serde(default = "default_zero")]
    pub joined_sweep_tip_ratio: f64,
    #[serde(default = "default_one")]
    pub latin_width_ratio: f64,

    // --- Wave 2: Acute-Spike Guard & Sparse Kanji Optical Boost (neutral defaults preserve v6) ---
    #[serde(default = "default_zero")]
    pub min_tip_angle_ratio: f64,
    #[serde(default = "default_zero")]
    pub sparse_boost: f64,

    // --- Wave 3A: Multi-Weight Curve Calibration (neutral defaults preserve v6/legacy weights) ---
    #[serde(default = "default_zero")]
    pub light_horiz_protect: f64,
    #[serde(default = "default_zero")]
    pub bold_crowd_damp: f64,

    // --- v0.9.0 Wave 2: Calligraphic Kana / Hentaigana Brush Continuity & Curvature (neutral defaults preserve v6) ---
    #[serde(default = "default_zero")]
    pub kana_chain_smooth: f64,
    #[serde(default = "default_zero")]
    pub kana_curvature_thin: f64,
    #[serde(default = "default_zero")]
    pub kana_dense_damp: f64,
}

impl Default for MinchoParams {
    fn default() -> Self {
        Self {
            scale_x: 1.016703,
            scale_y: 1.013219375,
            offset_x: -0.78875,
            offset_y: 0.1992,

            horiz_half_w: 3.0268249999999997,
            vert_half_w: 5.91662,
            curve_half_w: 6.9775046875,
            diag_contrast: 0.15168950000000003,
            modifier_thin_scale: 0.84,

            uroko_w: 24.250937500000003,
            uroko_h: 10.74335625,
            uroko_curve: 0.312,
            uroko_short_threshold: 46.5,

            vert_head_extra_x: 0.4832499999999999,
            vert_head_extra_y: 2.4,
            vert_head_slant: 1.9634999999999996,
            corner_tr_extra_x: 4.800000000000001,
            corner_tr_extra_y: 9.2,
            corner_tl_overhang: 2.4250000000000003,
            box_bottom_overhang: 15.0,
            vert_tail_bulge: 0.2773875,

            hook_left_dx: 36.0,
            hook_left_dy: 11.660000000000002,
            hook_left_w: 1.35,
            hook_up_dx: -4.8082125,
            hook_up_dy: 40.0,
            hook_up_w: 1.3440000000000003,

            sweep_head_ratio: 0.10795082812499998,
            sweep_tip_w: 0.45,
            sweep_taper_exp: 3.779564570312499,
            right_sweep_start_w: 3.6558374999999983,
            right_sweep_max_w: 6.524657500000001,
            right_sweep_foot_len: 7.4119375000000005,
            right_sweep_foot_drop: 2.82641875,

            dot_start_w: 2.1033875,
            dot_end_w: 6.256609375,
            dot_taper_exp: 0.6115225,

            bend_radius: 10.959249999999999,
            bend_horiz_ratio: 1.04027625,

            density_strength: 0.5142133281250001,
            density_min_scale: 0.64,
            density_global_thresh: 7.52983671875,
            density_global_tau: 81.03125000000001,
            horiz_density_ratio: 0.992,
            horiz_enclosed_ratio: 1.01,
            cubic_width_ratio: 0.8399672187500001,
            box_bottom_right_ratio: 0.8340000000000001,
            flat_sweep_head_boost: 0.18197000000000002,

            kana_scale_x: 1.0,
            kana_scale_y: 1.0,
            kana_offset_x: 0.0,
            kana_offset_y: 0.0,
            kana_width_ratio: 1.0,
            small_kana_scale: 1.0,

            kana_cubic_ratio: 1.0,
            kana_contrast_boost: 0.0,
            joined_sweep_tip_ratio: 0.0,
            latin_width_ratio: 1.0,

            min_tip_angle_ratio: 0.0,
            sparse_boost: 0.0,

            light_horiz_protect: 0.0,
            bold_crowd_damp: 0.0,

            kana_chain_smooth: 0.0,
            kana_curvature_thin: 0.0,
            kana_dense_damp: 0.0,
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
            param_spec!(Self, diag_contrast, 0.15, 1.00, 0.08),
            param_spec!(Self, density_strength, 0.0, 1.15, 0.06),
            param_spec!(Self, density_min_scale, 0.45, 0.90, 0.04),
            param_spec!(Self, density_global_thresh, 2.5, 16.0, 1.0),
            param_spec!(Self, density_global_tau, 12.0, 140.0, 8.0),
            param_spec!(Self, horiz_density_ratio, 0.0, 1.0, 0.08),
            param_spec!(Self, horiz_enclosed_ratio, 0.85, 1.40, 0.04),
            param_spec!(Self, uroko_w, 6.0, 28.0, 1.5),
            param_spec!(Self, uroko_h, 4.0, 15.0, 1.0),
            param_spec!(Self, uroko_curve, 0.0, 0.7, 0.12),
            param_spec!(Self, uroko_short_threshold, 20.0, 75.0, 5.0),
            param_spec!(Self, right_sweep_max_w, 5.0, 12.5, 0.6),
            param_spec!(Self, right_sweep_start_w, 0.7, 4.8, 0.3),
            param_spec!(Self, right_sweep_foot_len, 2.0, 24.0, 2.0),
            param_spec!(Self, right_sweep_foot_drop, 1.0, 8.0, 0.6),
            param_spec!(Self, dot_end_w, 4.5, 11.0, 0.5),
            param_spec!(Self, dot_start_w, 0.6, 2.8, 0.25),
            param_spec!(Self, dot_taper_exp, 0.35, 1.20, 0.08),
            param_spec!(Self, sweep_head_ratio, 0.08, 0.60, 0.06),
            param_spec!(Self, sweep_taper_exp, 0.70, 4.50, 0.15),
            param_spec!(Self, flat_sweep_head_boost, 0.0, 0.80, 0.08),
            param_spec!(Self, cubic_width_ratio, 0.78, 1.18, 0.03),
            param_spec!(Self, vert_head_extra_x, 0.3, 7.0, 0.6),
            param_spec!(Self, vert_head_extra_y, 1.0, 7.0, 0.6),
            param_spec!(Self, vert_head_slant, 0.5, 6.0, 0.6),
            param_spec!(Self, corner_tr_extra_x, 1.5, 9.0, 0.8),
            param_spec!(Self, corner_tr_extra_y, 1.5, 12.0, 0.7),
            param_spec!(Self, corner_tl_overhang, 0.0, 6.0, 0.5),
            param_spec!(Self, box_bottom_overhang, 0.5, 15.0, 0.7),
            param_spec!(Self, box_bottom_right_ratio, 0.35, 1.10, 0.06),
            param_spec!(Self, vert_tail_bulge, 0.0, 2.5, 0.3),
            param_spec!(Self, hook_left_dx, 8.0, 36.0, 1.5),
            param_spec!(Self, hook_left_dy, 2.0, 14.0, 1.2),
            param_spec!(Self, hook_left_w, 0.55, 1.35, 0.08),
            param_spec!(Self, hook_up_dx, -6.0, 10.0, 1.5),
            param_spec!(Self, hook_up_dy, 8.0, 40.0, 1.5),
            param_spec!(Self, hook_up_w, 0.55, 1.35, 0.08),
            param_spec!(Self, bend_radius, 8.0, 26.0, 2.0),
            param_spec!(Self, bend_horiz_ratio, 0.45, 1.25, 0.07),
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
            param_spec!(Self, density_strength, 0.0, 1.15, 0.04),
            param_spec!(Self, density_min_scale, 0.45, 0.90, 0.04),
            param_spec!(Self, density_global_thresh, 2.5, 16.0, 1.0),
            param_spec!(Self, density_global_tau, 12.0, 140.0, 6.0),
            param_spec!(Self, horiz_density_ratio, 0.0, 1.0, 0.08),
            param_spec!(Self, horiz_enclosed_ratio, 0.85, 1.40, 0.04),
            param_spec!(Self, vert_half_w, 4.5, 10.5, 0.15),
            param_spec!(Self, curve_half_w, 4.5, 10.5, 0.15),
            param_spec!(Self, horiz_half_w, 1.6, 5.2, 0.10),
            param_spec!(Self, cubic_width_ratio, 0.78, 1.18, 0.03),
            param_spec!(Self, flat_sweep_head_boost, 0.0, 0.80, 0.08),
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
    #[serde(default = "default_gothic_cubic_width_ratio")]
    pub cubic_width_ratio: f64,

    // --- Bends (折れ / 乙) ---
    pub bend_radius: f64,
    pub otsu_radius: f64,

    // --- Optical Density Compensation ---
    pub density_strength: f64,
    pub density_min_scale: f64,
    pub density_global_thresh: f64,
    #[serde(default = "default_gothic_global_tau")]
    pub density_global_tau: f64,

    // --- Calligraphic Kana Framing, Voiced Marks & Ornament Attenuation ---
    #[serde(default = "default_one")]
    pub kana_scale_x: f64,
    #[serde(default = "default_one")]
    pub kana_scale_y: f64,
    #[serde(default = "default_zero")]
    pub kana_offset_x: f64,
    #[serde(default = "default_zero")]
    pub kana_offset_y: f64,
    #[serde(default = "default_zero")]
    pub kana_short_y_boost: f64,
    #[serde(default = "default_zero")]
    pub kana_voiced_offset_x: f64,
    #[serde(default = "default_zero")]
    pub kana_voiced_offset_y: f64,
    #[serde(default = "default_one")]
    pub kana_ornament_scale: f64,
    #[serde(default = "default_one")]
    pub cursive_kana_scale: f64,
    #[serde(default = "default_zero")]
    pub cursive_kana_offset_x: f64,
    #[serde(default = "default_zero")]
    pub cursive_kana_offset_y: f64,
    #[serde(default = "default_one")]
    pub cursive_kana_width_ratio: f64,
    #[serde(default = "default_one")]
    pub small_kana_scale: f64,
    #[serde(default = "default_zero")]
    pub kana_dakuten_offset_x: f64,
    #[serde(default = "default_zero")]
    pub kana_dakuten_offset_y: f64,
    #[serde(default = "default_zero")]
    pub small_kana_offset_y: f64,
}

impl Default for GothicParams {
    fn default() -> Self {
        Self {
            scale_x: 1.0543600000000002,
            scale_y: 1.050714,
            offset_x: 0.589253125,
            offset_y: -0.5,

            horiz_half_w: 6.345980187142704,
            vert_half_w: 7.785839234001779,
            curve_half_w: 7.012085303037997,
            diag_contrast: 0.2951105,
            modifier_thin_scale: 0.82,

            open_end_ext: 0.22849000000000003,
            connect_overlap: 0.8241970000000001,
            corner_overhang: 0.55,
            box_bottom_overhang: 5.340205000000002,

            hook_left_dx: 32.0,
            hook_left_dy: 0.0,
            hook_left_w: 1.005,
            hook_up_dx: 2.0,
            hook_up_dy: 20.380562499999996,
            hook_up_w: 0.8316875000000001,

            sweep_taper_start: 0.542409,
            sweep_tip_w: 0.06,
            sweep_taper_exp: 3.2074999999999996,
            right_sweep_start_w: 0.78228,
            right_sweep_end_w: 1.01543,

            dot_start_w: 0.68,
            dot_end_w: 1.08,
            kana_curve_ratio: 1.0075,
            cubic_width_ratio: 1.065,

            bend_radius: 11.025,
            otsu_radius: 22.0,

            density_strength: 0.9563305000000004,
            density_min_scale: 0.54,
            density_global_thresh: 9.522965,
            density_global_tau: 16.25,

            kana_scale_x: 1.1118684375,
            kana_scale_y: 1.05791875,
            kana_offset_x: 1.5,
            kana_offset_y: -0.5499999999999999,
            kana_short_y_boost: 0.34148531249999997,
            kana_voiced_offset_x: -4.7465,
            kana_voiced_offset_y: 3.5662000000000007,
            kana_ornament_scale: 0.2,
            cursive_kana_scale: 1.0243312500000001,
            cursive_kana_offset_x: -0.00983609374999992,
            cursive_kana_offset_y: -1.64366390625,
            cursive_kana_width_ratio: 0.94700625,
            small_kana_scale: 1.03228546875,
            kana_dakuten_offset_x: 1.5575250000000007,
            kana_dakuten_offset_y: 4.7833375,
            small_kana_offset_y: -3.2116725,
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
            param_spec!(Self, density_global_thresh, 2.5, 16.0, 1.0),
            param_spec!(Self, density_global_tau, 8.0, 80.0, 5.0),
            param_spec!(Self, cubic_width_ratio, 0.65, 1.25, 0.04),
            param_spec!(Self, kana_curve_ratio, 0.78, 1.32, 0.04),
            param_spec!(Self, open_end_ext, 0.08, 0.80, 0.06),
            param_spec!(Self, connect_overlap, 0.20, 1.05, 0.08),
            param_spec!(Self, corner_overhang, 0.0, 1.80, 0.15),
            param_spec!(Self, box_bottom_overhang, 3.0, 13.0, 0.8),
            param_spec!(Self, hook_left_dx, 10.0, 36.0, 1.2),
            param_spec!(Self, hook_left_dy, 0.0, 10.0, 0.8),
            param_spec!(Self, hook_left_w, 0.55, 1.05, 0.05),
            param_spec!(Self, hook_up_dx, -6.0, 2.0, 0.8),
            param_spec!(Self, hook_up_dy, 10.0, 26.0, 1.5),
            param_spec!(Self, hook_up_w, 0.55, 1.05, 0.05),
            param_spec!(Self, sweep_taper_start, 0.05, 0.80, 0.08),
            param_spec!(Self, sweep_tip_w, 0.04, 0.95, 0.05),
            param_spec!(Self, sweep_taper_exp, 0.80, 3.50, 0.20),
            param_spec!(Self, right_sweep_start_w, 0.35, 1.25, 0.08),
            param_spec!(Self, right_sweep_end_w, 0.75, 1.55, 0.08),
            param_spec!(Self, dot_start_w, 0.58, 1.20, 0.08),
            param_spec!(Self, dot_end_w, 0.75, 1.20, 0.08),
            param_spec!(Self, bend_radius, 2.0, 24.0, 1.5),
            param_spec!(Self, otsu_radius, 8.0, 40.0, 2.0),
            param_spec!(Self, modifier_thin_scale, 0.65, 1.00, 0.05),
            param_spec!(Self, scale_x, 0.90, 1.14, 0.008),
            param_spec!(Self, scale_y, 0.90, 1.14, 0.008),
            param_spec!(Self, offset_x, -8.0, 8.0, 0.5),
            param_spec!(Self, offset_y, -8.0, 8.0, 0.5),
            param_spec!(Self, kana_scale_x, 0.92, 1.15, 0.012),
            param_spec!(Self, kana_scale_y, 0.92, 1.12, 0.012),
            param_spec!(Self, kana_offset_x, -8.0, 8.0, 0.8),
            param_spec!(Self, kana_offset_y, -8.0, 10.0, 0.8),
            param_spec!(Self, kana_short_y_boost, 0.0, 0.50, 0.03),
            param_spec!(Self, kana_voiced_offset_x, -12.0, 4.0, 1.0),
            param_spec!(Self, kana_voiced_offset_y, -4.0, 14.0, 1.0),
            param_spec!(Self, kana_ornament_scale, 0.0, 1.0, 0.08),
            param_spec!(Self, cursive_kana_scale, 0.92, 1.08, 0.012),
            param_spec!(Self, cursive_kana_offset_x, -8.0, 8.0, 0.8),
            param_spec!(Self, cursive_kana_offset_y, -6.0, 10.0, 0.8),
            param_spec!(Self, cursive_kana_width_ratio, 0.72, 1.15, 0.03),
            param_spec!(Self, small_kana_scale, 0.98, 1.14, 0.015),
            param_spec!(Self, kana_dakuten_offset_x, -6.0, 8.0, 0.8),
            param_spec!(Self, kana_dakuten_offset_y, -4.0, 18.0, 1.2),
            param_spec!(Self, small_kana_offset_y, -10.0, 6.0, 0.8),
        ]
    }

    /// Focused subset of core density and stroke-weight parameters for Gothic rebalancing.
    pub fn tunable_weight_density_specs() -> &'static [ParamSpec<Self>] {
        &[
            param_spec!(Self, density_strength, 0.20, 1.60, 0.05),
            param_spec!(Self, density_min_scale, 0.40, 0.82, 0.04),
            param_spec!(Self, density_global_thresh, 2.5, 16.0, 1.0),
            param_spec!(Self, density_global_tau, 8.0, 80.0, 4.0),
            param_spec!(Self, vert_half_w, 3.5, 10.5, 0.12),
            param_spec!(Self, horiz_half_w, 3.0, 9.5, 0.12),
            param_spec!(Self, curve_half_w, 3.5, 10.5, 0.12),
            param_spec!(Self, cubic_width_ratio, 0.65, 1.25, 0.03),
            param_spec!(Self, kana_curve_ratio, 0.78, 1.32, 0.03),
        ]
    }

    /// Focused subset optimizing Kana framing/voiced/cursive parameters plus safe global
    /// framing, density, and hook balance without drifting converged Kanji geometry.
    pub fn tunable_kana_balance_specs() -> &'static [ParamSpec<Self>] {
        &[
            param_spec!(Self, kana_scale_x, 0.92, 1.15, 0.012),
            param_spec!(Self, kana_scale_y, 0.92, 1.12, 0.012),
            param_spec!(Self, kana_offset_x, -8.0, 8.0, 0.8),
            param_spec!(Self, kana_offset_y, -8.0, 10.0, 0.8),
            param_spec!(Self, kana_short_y_boost, 0.0, 0.50, 0.03),
            param_spec!(Self, kana_voiced_offset_x, -12.0, 4.0, 1.0),
            param_spec!(Self, kana_voiced_offset_y, -4.0, 14.0, 1.0),
            param_spec!(Self, kana_ornament_scale, 0.0, 1.0, 0.08),
            param_spec!(Self, kana_curve_ratio, 0.78, 1.28, 0.04),
            param_spec!(Self, cursive_kana_scale, 0.92, 1.08, 0.012),
            param_spec!(Self, cursive_kana_offset_x, -8.0, 8.0, 0.8),
            param_spec!(Self, cursive_kana_offset_y, -6.0, 10.0, 0.8),
            param_spec!(Self, cursive_kana_width_ratio, 0.72, 1.15, 0.03),
            param_spec!(Self, scale_x, 1.03, 1.08, 0.006),
            param_spec!(Self, scale_y, 1.03, 1.08, 0.006),
            param_spec!(Self, offset_x, -1.5, 2.5, 0.4),
            param_spec!(Self, offset_y, -1.5, 3.0, 0.4),
            param_spec!(Self, vert_half_w, 7.3, 8.3, 0.12),
            param_spec!(Self, horiz_half_w, 5.9, 6.65, 0.10),
            param_spec!(Self, curve_half_w, 6.5, 7.5, 0.12),
            param_spec!(Self, cubic_width_ratio, 0.85, 1.18, 0.03),
            param_spec!(Self, density_strength, 0.75, 1.20, 0.05),
            param_spec!(Self, density_global_thresh, 6.5, 12.0, 0.8),
            param_spec!(Self, density_global_tau, 12.0, 30.0, 3.0),
            param_spec!(Self, hook_left_dx, 14.0, 36.0, 1.2),
            param_spec!(Self, hook_left_dy, 0.0, 8.0, 0.8),
            param_spec!(Self, sweep_tip_w, 0.04, 0.45, 0.05),
        ]
    }

    /// Strict Kana-only subset leaving all Kanji parameters untouched.
    pub fn tunable_kana_only_specs() -> &'static [ParamSpec<Self>] {
        &[
            param_spec!(Self, kana_scale_x, 0.96, 1.12, 0.010),
            param_spec!(Self, kana_scale_y, 0.96, 1.10, 0.010),
            param_spec!(Self, kana_offset_x, -5.0, 6.0, 0.6),
            param_spec!(Self, kana_offset_y, -4.0, 6.0, 0.6),
            param_spec!(Self, kana_short_y_boost, 0.0, 0.50, 0.03),
            param_spec!(Self, kana_voiced_offset_x, -10.0, 2.0, 0.8),
            param_spec!(Self, kana_voiced_offset_y, -2.0, 10.0, 0.8),
            param_spec!(Self, kana_dakuten_offset_x, -6.0, 8.0, 0.8),
            param_spec!(Self, kana_dakuten_offset_y, -4.0, 18.0, 1.2),
            param_spec!(Self, kana_ornament_scale, 0.0, 1.0, 0.08),
            param_spec!(Self, kana_curve_ratio, 0.82, 1.28, 0.03),
            param_spec!(Self, cursive_kana_scale, 0.95, 1.06, 0.010),
            param_spec!(Self, cursive_kana_offset_x, -4.0, 6.0, 0.6),
            param_spec!(Self, cursive_kana_offset_y, -3.0, 7.0, 0.6),
            param_spec!(Self, cursive_kana_width_ratio, 0.80, 1.12, 0.03),
            param_spec!(Self, small_kana_scale, 0.98, 1.14, 0.015),
            param_spec!(Self, small_kana_offset_y, -10.0, 6.0, 0.8),
        ]
    }
}
