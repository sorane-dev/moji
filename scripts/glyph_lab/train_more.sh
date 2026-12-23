#!/usr/bin/env bash
# Fit the refinement and transfer experiments. The validation/test stages are separate.
set -euo pipefail
cd "$(dirname "$0")/../.."
root=${1:?experiment root required}
shift
lab=scripts/glyph_lab
py=${PYTHON:-python3}
if (( $# == 0 )); then set -- balanced256 cascade polish128 external noto biz ipa; fi
if [[ -z ${VK_DRIVER_FILES:-} && -e /usr/share/vulkan/icd.d/radeon_icd.json ]]; then
    export VK_DRIVER_FILES=/usr/share/vulkan/icd.d/radeon_icd.json
fi
"$py" "$lab/check_pairs.py" "$root"
for stage in "$@"; do
    data=$root/train
    initial=$root/detail/epoch-010.bpk
    side=128
    rate=.00075
    epochs=6
    count=4096
    view=src
    extra=()
    batch=32
    name=$stage
    seed=133
    case "$stage" in
        balanced256)
            side=256
            extra=(--crop 128 --balanced --edge .25 --coverage .05 --emphasis "$data/fragile256.raw" --boost 3)
            ;;
        cascade)
            side=256; count=16384; epochs=10; rate=.0015
            offset=$("$py" "$lab/coarse.py" "$root" --verify --count "$count")
            view=coarse
            initial=''
            extra=(--crop 128 --balanced --offset "$offset" --guide "$data/src256.raw" --edge .08 --extrema .10 --coverage .03 --emphasis "$data/fragile256.raw" --boost 2)
            ;;
        polish128)
            count=24576; epochs=8; rate=.0008
            extra=(--edge .08 --extrema .10 --coverage .03 --emphasis "$data/fragile128.raw" --boost 2)
            ;;
        cff128|quad|wide-cff)
            "$py" "$lab/font_teacher.py" "$root" gothic --verify
            initial=$root/polish128/epoch-008.bpk
            count=16384; epochs=4; rate=.00045
            if [[ $stage == quad ]]; then
                initial=''
                extra+=(--quad)
                side=256; epochs=12; rate=.0015
            elif [[ $stage == wide-cff ]]; then
                initial=''
                extra+=(--wide)
                epochs=10; rate=.0012
            fi
            extra+=(--edge .04 --coverage .02 --reduction .3)
            ;;
        conditional)
            "$py" "$lab/font_teacher.py" "$root" weights --verify
            initial=''
            view=input; side=256; count=16384; epochs=12; rate=.0015
            extra=(--quad --reduction .3 --guide "$data/condition256.raw")
            ;;
        wide128)
            count=12288; epochs=10; rate=.0012
            initial=''
            extra=(--wide --edge .08 --coverage .03 --emphasis "$data/fragile128.raw" --boost 2)
            ;;
        external)
            name=ipamj128
            view=ref; count=16384; epochs=8; rate=.0005
            extra=(--extrema .10)
            ;;
        noto|biz|ipa)
            "$py" "$lab/check_pairs.py" "$root" --natural "$stage"
            data=$root/$stage/train
            name=$stage-detail
            count=7168; epochs=8; rate=.0008
            if [[ $stage == noto ]]; then
                count=16384
            else
                initial=$root/noto-detail/epoch-008.bpk
            fi
            extra=(--extrema .1)
            ;;
        noto-wide|noto-quad)
            "$py" "$lab/check_pairs.py" "$root" --natural noto
            data=$root/noto/train
            count=16384; epochs=8; rate=.00075
            if [[ $stage == noto-wide ]]; then
                initial=$root/wide-cff/epoch-010.bpk
                extra=(--wide)
            else
                initial=$root/quad/epoch-012.bpk
                side=256; extra=(--quad)
            fi
            extra+=(--extrema .08 --reduction .3)
            ;;
        *) echo "unknown experiment $stage" >&2; exit 2 ;;
    esac
    target=dst
    case "$stage" in
        conditional) target=weights ;;
        cff128|quad|wide-cff) target=gothic ;;
    esac
    if [[ -n $initial ]]; then extra+=(--initial "$initial"); fi
    target/release/examples/glyph_transfer --detail --size "$side" --seed "$seed" \
        --input "$data/$view$side.raw" --target "$data/$target$side.raw" \
        --batch "$batch" --limit "$count" --epochs "$epochs" --lr "$rate" --out "$root/$name" \
        "${extra[@]}" | tee "$root/$name.log"
done
