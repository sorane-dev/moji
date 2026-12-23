#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
root=${1:?specify an experiment directory}
shift
if (( $# == 0 )); then set -- detail plain128 gap128 plain256 gap256; fi
if [[ -z ${VK_DRIVER_FILES:-} && -e /usr/share/vulkan/icd.d/radeon_icd.json ]]; then
    export VK_DRIVER_FILES=/usr/share/vulkan/icd.d/radeon_icd.json
fi
"${PYTHON:-python3}" scripts/glyph_lab/check_pairs.py "$root"
for stage in "$@"; do
    extra=()
    side=128
    rate=.00075
    epochs=6
    limit=4096
    case "$stage" in
        detail) rate=.0015; epochs=10; limit=8192 ;;
        plain128|gap128|plain256|gap256)
            side=${stage: -3}
            extra=(--initial "$root/detail/epoch-010.bpk" --crop 128)
            if [[ $stage == gap* ]]; then
                extra+=(--edge .25 --coverage .05 --emphasis "$root/train/fragile$side.raw" --boost 3)
            fi
            ;;
        *) echo "unknown stage $stage" >&2; exit 2 ;;
    esac
    target/release/examples/glyph_transfer --detail --size "$side" \
        --input "$root/train/src$side.raw" --target "$root/train/dst$side.raw" \
        --batch 32 --limit "$limit" --epochs "$epochs" --lr "$rate" --out "$root/$stage" "${extra[@]}" | tee "$root/$stage.log"
done
