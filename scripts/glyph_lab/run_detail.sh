#!/usr/bin/env bash
# Run from a clean experiment root. Each stage can be run separately.
set -euo pipefail
cd "$(dirname "$0")/../.."
root=${1:?specify a new experiment directory}
shift
if (( $# == 0 )); then
    set -- prepare outline audit raster phase enhance reserve cross pinned voting variations scales adaptive collect precision lattice display grid confidence large-input identity bridge \
        train weights interpolate finish validate select test masters refine damage fault omission infill gallery package replay
fi
py=${PYTHON:-python3}
lab=scripts/glyph_lab
legacy=${LEGACY:-work/issue-133/lab}
inverse=${INVERSE:-work/issue-133/inverse}
parents=${PARENTS:-$inverse/parent-v1/frozen-split.json}
sources=work/type-lab/sources
radicals=${RADICALS:-$inverse/radicals.tsv}
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
if [[ -z ${VK_DRIVER_FILES:-} && -e /usr/share/vulkan/icd.d/radeon_icd.json ]]; then
    export VK_DRIVER_FILES=/usr/share/vulkan/icd.d/radeon_icd.json
fi
mkdir -p "$root"
corpus=(--previous "$legacy" --parents "$parents")
formats=(editor128 ft128 editor256)
finishes=(finish-{01500,04000,08000} surface-{01500,04000,08000,16000})
displacement=(--field --anchors 300 700 --side 256 --width 8 --context 13 --epochs 32 --count 4096 --patches 384 --hinge)
run_lab() {
    local script=$1
    shift
    "$py" "$lab/$script.py" "$@"
}
validate_family() {
    local where=$1 model=$2
    shift 2
    for epoch in 4 8; do run_lab detail_eval "$where" "$model" --epoch "$epoch" --precise "$@"; done
    run_lab detail_eval "$where" "$model" --epoch 8 --precise --phases 4 "$@"
    run_lab detail_eval "$where" "$model" --epoch 8 "$@"
}
weight_trial() {
    local checkpoint="$root/$1.npz"
    shift
    run_lab weight train "$root" "$checkpoint" "$@"
    run_lab weight audit "$root" "$checkpoint"
}
for step in "$@"; do
    case "$step" in
        prepare)
            cargo build --release --locked -p moji-kage-ai-cli --features moji-kage-ai/wgpu \
                --example mj_inverse --example glyph_transfer --example glyph_lab_otf --example glyph_polish
            cargo build --release --locked -p moji-kage-cli --example gj_grass_render
            target/release/examples/mj_inverse --data-only --outline-pairs --out "$root/full" \
                --dump "$sources/glyphwiki/dump_newest_only.txt" --radicals "$radicals" \
                --ipamj "$sources/ipamj-reference-font/ipamjm.ttf" --training-glyphs 50000 --evaluation-glyphs 10000
            run_lab highres "$root" "${corpus[@]}" --freeze
            run_lab emphasis "$root"
            run_lab natural "$root" "${corpus[@]}" --radicals "$radicals" --train noto biz ipa
            run_lab check_pairs "$root" --natural noto biz ipa
            ;;
        outline)
            run_lab subpixel train "$root" "$root/edge8-wide.npz" --side 256 --factor 8 --width 7 --count 3072 --epochs 24
            for s in 24 48; do run_lab raster_proxy "$root" --size "$s"; done
            run_lab projection "$root" validation
            run_lab qa_data "$root" "${corpus[@]}" --reserve
            run_lab critical "$root"
            run_lab gate "$root" validation
            run_lab qa_data "$root" "${corpus[@]}" --reserve --parts confirm
            run_lab repair "$root" validation
            ;;
        audit)
            run_lab check_direct "$root"
            for part in test gj; do
                run_lab projection "$root" "$part"
                run_lab fidelity "$root" --part "$part" --modes previous cubic8 direct-ttf --save-tiles
                run_lab comparison "$root" "$part" --previous "$legacy"
                run_lab gate "$root" "$part"
            done
            run_lab fidelity "$root/qa" --part confirm --modes previous cubic8 direct-ttf --save-tiles
            for part in confirm gj; do
                run_lab repair "$root" "$part"
                run_lab comparison "$root" "$part" --label repair --previous "$legacy"
                run_lab disagreements "$root" "$part"
            done
            run_lab reference_fonts "$root"
            run_lab proof "$root" "$root/proof-gj"
            run_lab robustness "$root"
            ;;
        raster)
            run_lab restore "$root" reserve "${corpus[@]}"
            run_lab check_direct "$root"
            for mode in "${formats[@]}"; do
                run_lab restore "$root" "$mode"
                side=${mode: -3}
                model="$root/edge-$mode.npz"
                extra=(--editor)
                if [[ $mode == ft128 ]]; then model="$root/edge16-wide.npz"; extra=(); fi
                run_lab subpixel train "$root" "$model" --side "$side" --factor "$((2048 / side))" \
                    --width 7 --count 3072 --epochs 30 "${extra[@]}"
                run_lab subpixel audit "$root" "$model" --side "$side" --alpha .1 .3 .6
            done
            for phase in validation select raster gj; do run_lab raster_study "$root" "$phase" "${formats[@]}"; done
            ;;
        phase)
            run_lab reserve_mj "$root" --previous "$legacy" --inverse "$inverse"
            run_lab check_direct "$root"
            run_lab qa_data "$root" --parts supplement novel
            run_lab repair "$root" supplement
            run_lab phase "$root" "$root/phase24.npz" 24 --threads 3
            run_lab phase "$root" "$root/phase48.npz" 48 --threads 2
            run_lab critical "$root" --phase
            for part in validation supplement select; do run_lab phase_study "$root" "$part"; done
            run_lab fidelity "$root/qa" --part novel --modes previous cubic8 direct-ttf --save-tiles
            run_lab repair "$root" novel
            for part in novel gj; do
                run_lab phase_study "$root" "$part"
                run_lab disagreements "$root" "$part" --label phase
            done
            run_lab proof "$root" "$root/proof-phase" --label phase
            ;;
        enhance)
            for mode in "${formats[@]}"; do run_lab coverage_net "$root" "$mode"; done
            for part in validation novel gj; do run_lab enhance_study "$root" "$part" "${formats[@]}"; done
            ;;
        reserve)
            run_lab reserve_mj "$root" --previous "$legacy" --inverse "$inverse" --holdout
            run_lab qa_data "$root" --parts other_mj other_gj refit
            run_lab check_direct "$root"
            ;;
        cross)
            run_lab cross_size "$root" validation supplement other_mj other_gj gj novel
            run_lab proof "$root" "$root/proof-cross" --label cross
            ;;
        pinned)
            run_lab pin_study "$root" gj other_mj novel validation supplement other_gj
            run_lab proof "$root" "$root/proof-pinned" --label pinned
            ;;
        voting)
            for size in 24 48 128; do
                if [[ $size == 128 ]]; then
                    run_lab pixel_vote "$root" "$size" --count 8192
                    run_lab pixel_net "$root" "$size" --threads 2 --epochs 24 --channels 16
                else
                    run_lab pixel_vote "$root" "$size"
                    run_lab pixel_net "$root" "$size" --threads 3
                fi
                run_lab pixel_stack "$root" "$size"
            done
            run_lab voting "$root"
            for part in validation supplement select other_mj other_gj novel gj; do
                run_lab vote_study "$root" "$part"
            done
            for part in novel gj; do run_lab disagreements "$root" "$part" --label voting; done
            run_lab proof "$root" "$root/proof-voting" --label voting
            ;;
        variations)
            run_lab variant_data "$root" --previous "$legacy" --inverse "$inverse"
            run_lab qa_data "$root" --parts ivs scale_gj
            run_lab check_direct "$root"
            ;;
        scales)
            run_lab scale_data "$root"
            run_lab scale_net "$root"
            run_lab detail512 "$root"
            for branch in detail adaptive; do run_lab scale_sensors "$root" "$branch"; done
            for mode in scale1 scale4; do
                for part in validation supplement select; do run_lab scale_study "$root" "$mode" "$part"; done
            done
            for part in ivs scale_gj; do run_lab vote_study "$root" "$part"; done
            for mode in scale1 scale4; do
                for part in ivs scale_gj gj; do run_lab scale_study "$root" "$mode" "$part"; done
                run_lab proof "$root" "$root/proof-$mode" --label "$mode"
            done
            run_lab variation "$root" voting scale1 scale4
            ;;
        adaptive)
            for part in select ivs scale_gj gj verify; do run_lab adaptive_study "$root" "$part"; done
            ;;
        collect)
            run_lab scale_requests "$root"
            for part in ivs scale_gj gj; do run_lab collect_study "$root" "$part"; done
            for mode in ten thirteen; do run_lab proof "$root" "$root/proof-$mode" --label "$mode"; done
            ;;
        precision)
            run_lab subpixel train "$root" "$root/edge512.npz" --side 512 --count 4096 --epochs 24 --width 7 --factor 4
            for task in prepare retry audit; do run_lab precision_study "$root" "$task"; done
            for mode in precise10 precise13; do run_lab proof "$root" "$root/proof-$mode" --label "$mode"; done
            ;;
        lattice)
            for task in prepare retry; do run_lab lattice_study "$root" "$task"; done
            run_lab lattice_study "$root" audit --profiles lattice13
            run_lab lattice_study "$root" audit --profiles signed13 signed10 --parts gj
            for mode in lattice13 signed13 signed10; do run_lab proof "$root" "$root/proof-$mode" --label "$mode"; done
            ;;
        display)
            run_lab display_study "$root" prepare
            for task in retry audit; do
                run_lab display_study "$root" "$task"
                run_lab display_study "$root" "$task" --profiles signedDisplay13 --parts gj
            done
            for mode in display13 signedDisplay13; do
                run_lab proof "$root" "$root/proof-$mode" --label "$mode"
                run_lab display_study "$root" verify --profiles "$mode"
            done
            ;;
        grid)
            # The fresh cohorts also exclude the paired weight controls.
            run_lab master_data "$root" reserve
            run_lab variant_data "$root" --previous "$legacy" --inverse "$inverse" --fresh
            run_lab qa_data "$root" --parts fresh_ivs fresh_gj
            run_lab check_direct "$root"
            run_lab grid_data "$root"
            run_lab grid_net "$root"
            run_lab grid_sensors "$root"
            for part in fresh_ivs fresh_gj; do run_lab adaptive_study "$root" "$part"; done
            for part in ivs scale_gj gj fresh_ivs fresh_gj; do run_lab adaptive_study "$root" "$part" --grid; done
            for mode in grid1 grid4; do
                for part in validation supplement select fresh_ivs fresh_gj gj; do run_lab scale_study "$root" "$mode" "$part"; done
                run_lab proof "$root" "$root/proof-$mode" --label "$mode"
            done
            run_lab variation "$root" grid1 grid4 --part fresh_ivs
            run_lab adaptive_study "$root" verify --grid
            ;;
        confidence)
            run_lab confidence_data "$root" --previous "$legacy" --inverse "$inverse"
            run_lab check_direct "$root"
            run_lab qa_data "$root" --parts cal_validation cal_train cal_test cal_gj
            for part in cal_validation cal_train train; do run_lab confidence_net "$root" "$part"; done
            run_lab confidence "$root"
            for part in cal_test cal_gj; do run_lab adaptive_study "$root" "$part" --grid; done
            for part in cal_test cal_gj gj ivs scale_gj; do run_lab adaptive_study "$root" "$part" --confidence; done
            ;;
        large-input)
            run_lab confidence_data "$root" --previous "$legacy" --inverse "$inverse" --additional
            run_lab check_direct "$root"
            run_lab qa_data "$root" --parts view_test view_gj
            for part in view_test view_gj; do
                for switch in --grid --confidence; do run_lab adaptive_study "$root" "$part" "$switch"; done
            done
            for part in cal_validation cal_train; do run_lab large_input_data "$root" "$part"; done
            run_lab large_input_net "$root" --threads 1
            for part in freeze cal_validation view_test view_gj cal_test cal_gj ivs gj scale_gj; do
                run_lab large_input_study "$root" "$part" --workers 1
            done
            for mode in fine1 fine2 fine5; do run_lab proof "$root" "$root/proof-$mode" --label "$mode"; done
            ;;
        identity)
            run_lab winding "$root" gj ivs scale_gj validation supplement
            for size in 24 48 128 256; do
                run_lab identity "$root" catalogue phase pinned voting scale1 scale4 grid1 grid4 --size "$size"
            done
            for mode in phase scale1 scale4 grid1 grid4; do run_lab identity_sheet "$root" --method "$mode"; done
            ;;
        bridge)
            run_lab raster_net "$root"
            for operation in prepare 24 48; do run_lab raster_low "$root" "$operation"; done
            for part in validation supplement select ivs scale_gj gj; do run_lab raster_bridge "$root" "$part" "${formats[@]}"; done
            ;;
        train)
            "$lab/train_detail.sh" "$root"
            run_lab coarse "$root"
            "$lab/train_more.sh" "$root" balanced256 cascade polish128 noto biz ipa external
            run_lab font_teacher "$root" gothic
            run_lab font_teacher "$root" weights
            "$lab/train_more.sh" "$root" cff128 conditional quad
            "$lab/train_more.sh" "$root" noto-quad wide-cff noto-wide
            run_lab post "$root" "$root/gap128" "$root/post13.npz" --width 13 --count 8192 --epochs 22
            run_lab post "$root" "$root/polish128" "$root/post_polish.npz" --offset 24576 --count 6144 --width 13 --epochs 20
            run_lab post "$root" "$root/cascade" "$root/post_native.npz" --offset 24576 --count 6144 --width 8 --context 11 --epochs 22
            run_lab post "$root" "$root/quad" "$root/post_quad.npz" --offset 16384 --count 8192 --width 8 --context 11 --epochs 22
            ;;
        weights)
            weight_trial weight11
            weight_trial weight16 --width 16 --side 256 --epochs 24
            weight_trial wide_weight --width 15 --hinge --epochs 28 --count 3072
            weight_trial multiscale --width 8 --side 256 --context 13 --hinge --epochs 26
            weight_trial residual --width 8 --side 256 --context 13 --hinge --epochs 26 --residual
            weight_trial field "${displacement[@]}"
            for epoch in 006 012; do run_lab weight audit "$root" "$root/conditional/epoch-$epoch.bpk"; done
            for variant in real128 real256; do
                params=(--width 15)
                if [[ $variant == real256 ]]; then params=(--side 256 --width 8 --context 13 --residual); fi
                run_lab weight train "$root/noto" "$root/noto/$variant.npz" "${params[@]}" \
                    --hinge --count 3072 --epochs 28 --anchors 300 400 700
                run_lab weight audit "$root/noto" "$root/noto/$variant.npz" --weights 300 500 700
            done
            ;;
        interpolate)
            run_lab weight_study "$root/noto" select "$root/noto"/real{128,256}.npz --weights 300 500 700
            run_lab weight_study "$root/noto" test --weights 300 500 700
            run_lab weight train "$root/noto" "$root/noto/field.npz" "${displacement[@]}"
            run_lab weight audit "$root/noto" "$root/noto/field.npz" --weights 300 500 700
            run_lab finish_data "$root" noto --radicals "$radicals"
            run_lab interpolation "$root/noto" select --previous "$legacy" --inverse "$inverse"
            run_lab interpolation "$root/noto" test
            ;;
        finish)
            for family in noto bunsen; do
                where="$root"
                options=(--geometry .20 --gradient .10 --strength .008)
                if [[ $family == noto ]]; then
                    where="$root/noto"
                    options=(--geometry .30 --strength .018)
                fi
                if [[ ! -f "$where/finish/train/manifest.json" ]]; then
                    run_lab finish_data "$root" "$family" --radicals "$radicals"
                fi
                run_lab finish "$where" train "$where/finish/local"
                run_lab finish_data "$root" "$family" --native --radicals "$radicals"
                run_lab finish "$where" train "$where/finish/surface" --native --steps 16000 "${options[@]}"
                for it in 01500 04000 08000; do run_lab finish "$where" audit "$where/finish/local/stage-$it.npz"; done
                for it in 01500 04000 08000 16000; do
                    run_lab finish "$where" audit "$where/finish/surface/stage-$it.npz" --label surface
                done
            done
            initial="$root/noto/finish/local/stage-08000.npz"
            for family in biz ipa; do
                where="$root/$family"
                run_lab finish_data "$root" "$family" --radicals "$radicals"
                run_lab finish "$where" audit "$initial" --transfer --label transfer
                run_lab finish "$where" train "$where/finish/adapt" --initial "$initial" --steps 4000 --threads 2 --geometry .2
                for it in 01500 04000; do run_lab finish "$where" audit "$where/finish/adapt/stage-$it.npz" --label adapt; done
            done
            ;;
        validate)
            run_lab study "$root" previous --previous "$legacy"
            run_lab study "$root" previous --previous "$legacy" --label external --view ref
            run_lab detail_eval "$root" "$legacy/mj-external" --label external --view ref
            run_lab detail_eval "$root" "$root/detail" --precise
            for name in plain128 gap128 plain256 gap256 balanced256; do
                run_lab detail_eval "$root" "$root/$name" --epoch 6 --precise
            done
            for item in cascade/2 cascade/5 cascade/10 polish128/4 polish128/8 cff128/4 quad/6 quad/12 wide-cff/5 wide-cff/10; do
                run_lab detail_eval "$root" "$root/${item%/*}" --epoch "${item#*/}" --precise
            done
            run_lab detail_eval "$root" "$root/cascade" --epoch 10 --precise --phases 4
            for name in post13 post_polish; do
                run_lab study "$root" ensemble "$name" cascade-010-precise
                run_lab study "$root" ensemble "$name" post_native
            done
            run_lab study "$root" ensemble polish128-004-precise post_native
            for name in post_quad quad-012-precise; do run_lab study "$root" ensemble post_polish "$name"; done
            for name in post13 post13_post_native_11 post_polish_post_native_11; do
                run_lab study "$root" refine "$name"
            done
            validate_family "$root" "$root/ipamj128" --label external --view ref
            for name in noto-quad noto-wide; do
                for epoch in 4 8; do run_lab detail_eval "$root/noto" "$root/$name" --epoch "$epoch" --precise; done
                run_lab detail_eval "$root/noto" "$root/$name" --epoch 8 --precise --phases 4
            done
            for family in noto biz ipa; do
                run_lab study "$root/$family" previous --previous "$legacy"
                validate_family "$root/$family" "$root/$family-detail"
                if [[ $family != noto ]]; then
                    read -r -a fixed < <("$py" -c "import json,sys; print(*json.load(open(sys.argv[1]))['spec']['tuning'])" \
                        "$root/noto/style/validation/noto-detail-008-precise.json")
                    run_lab detail_eval "$root/$family" "$root/noto-detail" --epoch 8 --precise --fixed "${fixed[@]}"
                fi
            done
            ;;
        select)
            run_lab study "$root" select detail-precise {plain128,gap128,plain256,gap256,balanced256}-006-precise \
                cascade-{002,005,010}-precise cascade-010-p4-precise polish128-{004,008}-precise \
                cff128-004-precise quad-{006,012}-precise post13 post_native post_polish \
                post_quad post_polish_{post_quad,quad-012-precise}_{11,13,31} wide-cff-{005,010}-precise "${finishes[@]}" \
                {post13,post_polish}_{post_native,cascade-010-precise}_{11,13,31} \
                polish128-004-precise_post_native_{11,13,31} \
                {post13,post13_post_native_11,post_polish_post_native_11}-{corner,fine,more,less,plain}
            run_lab study "$root" select mj-external ipamj128-{004-precise,008-precise,008-p4-precise,008} --label external --view ref
            for family in noto biz ipa; do
                extra=(noto-detail-008-precise transfer-08000 adapt-{01500,04000})
                if [[ $family == noto ]]; then
                    extra=(noto-{quad,wide}-{004-precise,008-precise,008-p4-precise} "${finishes[@]}")
                fi
                run_lab study "$root/$family" select "$family"-detail-{004-precise,008-precise,008-p4-precise,008} "${extra[@]}"
            done
            run_lab weight_study "$root" select "$root"/{weight11,weight16,wide_weight,multiscale,residual,field}.npz \
                "$root"/conditional/epoch-{006,012}.bpk
            ;;
        test)
            for part in test gj; do
                run_lab study "$root" "$part"
                run_lab study "$root" "$part" mj-external --view ref --label external
                run_lab weight_study "$root" "$part"
                for w in 300 550 700; do run_lab disagreements "$root" "$part" --label "weight-$w"; done
                for task in style external; do
                    run_lab comparison "$root" "$part" --label "$task"
                    run_lab geometry "$root" "$part" --label "$task"
                    run_lab disagreements "$root" "$part" --label "$task"
                done
            done
            for family in noto biz ipa; do
                extra=()
                if [[ $family != noto ]]; then extra=(noto-detail-008-precise); fi
                run_lab study "$root/$family" test "${extra[@]}"
                run_lab comparison "$root/$family" test --label style
                run_lab geometry "$root/$family" test
                run_lab disagreements "$root/$family" test --label style
            done
            ;;
        masters)
            run_lab master_data "$root" validation train
            run_lab master_net "$root"
            for s in 24 48; do run_lab master_low "$root" "$s"; done
            for task in validation select; do run_lab master_study "$root" "$task"; done
            for part in confirm gj; do
                run_lab master_data "$root" "$part"
                run_lab master_study "$root" "$part"
            done
            ;;
        refine)
            run_lab master_data "$root" extra reserve512
            run_lab master_study "$root" reserve512
            run_lab master_net "$root" --refine --steps 20000 --threads 2
            for s in 24 48; do run_lab master_low "$root" "$s" --refine --epochs 9 --threads 2; done
            for part in validation select reserve512 confirm gj; do run_lab master_fine "$root" "$part"; done
            ;;
        damage)
            run_lab damage_data "$root" validation train test gj
            run_lab damage_data "$root" --verify train validation test gj
            PYTHON="$py" "$lab/train_damage.sh" "$root"
            for part in blind ref warped aligned select test gj; do run_lab damage_study "$root" "$part"; done
            ;;
        fault)
            run_lab fault_audit "$root" omit
            for mode in paired blind; do run_lab fault_net "$root" "$mode"; done
            for stage in select test gj; do run_lab fault_audit "$root" "$stage"; done
            run_lab fault_review "$root"
            ;;
        omission)
            run_lab omission_data "$root"
            for mode in paired blind; do run_lab omission_net "$root" "$mode" --threads 1; done
            run_lab omission_audit "$root"
            run_lab fault_review "$root" --adapted
            ;;
        infill)
            run_lab infill_data "$root"
            PYTHON="$py" "$lab/train_infill.sh" "$root"
            run_lab infill_study "$root"
            ;;
        gallery)
            out="$root/gallery"
            run_lab gallery "$root" gj gj-accuracy 'GJ　輪郭復元と局所補正' "$out" --label repair
            run_lab gallery "$root" gj gj-correction 'GJ　6候補選択からの変化' "$out" --label repair --against projection
            run_lab gallery "$root" gj gj-catalogue 'GJ　文選明朝と原字復元' "$out" --label repair --against catalogue
            run_lab gallery "$root" confirm mj-confirm 'MJ　輪郭復元の独立再評価' "$out" --label repair
            run_lab gallery "$root" gj gj-phase 'GJ　画像からの復元・小サイズ改善版' "$out" --label phase
            run_lab gallery "$root" gj gj-phase-change 'GJ　小サイズ予測の更新前後' "$out" --label phase --against repair
            run_lab gallery "$root" gj gj-mincho 'GJ　現行の文選明朝と原字復元' "$out" --label phase --against catalogue
            run_lab gallery "$root" novel mj-novel 'MJ　追加MJ・輪郭復元' "$out" --label phase
            run_lab gallery "$root" gj gj-cross 'GJ　4枚の見本での輪郭補正' "$out" --label cross
            run_lab gallery "$root" gj gj-pinned 'GJ　4枚の見本での輪郭補正・再調整後' "$out" --label pinned
            run_lab gallery "$root" gj gj-voting 'GJ　1枚入力での構造予測の比較' "$out" --label voting
            run_lab gallery "$root" other_mj mj-voting 'MJ　追加512字の構造予測' "$out" --label voting
            run_lab gallery "$root" other_gj other-gj-voting 'GJ　追加2,048字の構造予測' "$out" --label voting
            for mode in scale1 scale4; do
                num=${mode#scale}
                run_lab gallery "$root" gj "gj-$mode" "GJ　2,709字　${num}枚入力" "$out" --label "$mode"
                run_lab gallery "$root" ivs "ivs-$mode" "MJ　異体字1,024字　${num}枚入力" "$out" --label "$mode"
                run_lab gallery "$root" scale_gj "scale-gj-$mode" "GJ　追加1,536字　${num}枚入力" "$out" --label "$mode"
            done
            for w in 300 550 700; do
                run_lab gallery "$root" gj "gj-master-$w" "GJ　文選明朝の太さ補正　$w" "$out" --label "master-$w"
                run_lab gallery "$root" confirm "mj-master-$w" "MJ　文選明朝の太さ補正　$w" "$out" --label "master-$w"
                run_lab gallery "$root" gj "gj-refined-$w" "GJ　文選明朝の接続と孤立点　$w" "$out" --label "refined-$w"
                run_lab gallery "$root" reserve512 "reserve-refined-$w" "MJ　追加512字　文選明朝　$w" "$out" --label "refined-$w"
            done
            for mode in grid1 grid4; do
                run_lab gallery "$root" gj "gj-$mode" "GJ　描画時の丸めと輪郭　${mode#grid}枚入力" "$out" --label "$mode"
            done
            for part in raster gj; do
                tag=mj; title=MJ; cohort=novel
                if [[ $part == gj ]]; then tag=gj; title=GJ; cohort=gj; fi
                for mode in "${formats[@]}"; do
                    run_lab gallery "$root" "$part" "$tag-input-$mode" "$title　入力別の復元　$mode" "$out" --label "restoration/$mode"
                    run_lab gallery "$root" "$cohort" "$tag-enhanced-$mode" "$title　入力補正の比較　$mode" "$out" --label "enhanced/$mode"
                    if [[ $part == gj ]]; then
                        run_lab gallery "$root" gj "gj-bridge-$mode" "GJ　入力画像別の再学習　$mode" "$out" --label "bridge/$mode"
                        run_lab gallery "$root" ivs "ivs-bridge-$mode" "MJ　異体字と入力画像　$mode" "$out" --label "bridge/$mode"
                    fi
                done
            done
            for part in gj test; do
                tag=gj; title=GJ; source=acgjm
                if [[ $part == test ]]; then tag=mj; title=MJ; source=IPAmj; fi
                run_lab gallery "$root" "$part" "$tag-style" "$title　文選明朝からゴシック" "$out" --label style
                run_lab gallery "$root" "$part" "$tag-external" "$title　$source 入力のゴシック" "$out" --label external
                for w in 300 550 700; do
                    run_lab gallery "$root" "$part" "$tag-weight-$w" "$title　文選明朝 400 → $w" "$out" --label "weight-$w"
                done
            done
            for family in noto biz ipa; do
                run_lab gallery "$root/$family" test "$family-style" "${family^^}　明朝からゴシック" "$out" --label style
            done
            for w in 300 500 700; do
                run_lab gallery "$root/noto" test "noto-weight-$w" "Noto 明朝　400 → $w" "$out" --label "weight-$w"
            done
            for w in 500 600; do
                run_lab gallery "$root/noto" test "noto-distance-$w" "Noto 明朝　距離場を使った補間　400 → $w" "$out" --label "interpolation/w$w"
            done
            ;;
        package)
            run_lab bundle "$root" "$root/runtime"
            ;;
        replay)
            run_lab replay_specimen "$root" "$root/runtime" "$root/replay"
            ;;
        *) echo "unknown stage $step" >&2; exit 2 ;;
    esac
done
