#!/usr/bin/env bash
# Five out-of-fold reconstructions with two independent guide conventions.
set -euo pipefail
cd "$(dirname "$0")/../.."
root=${1:?experiment root required}
shift
if (( $# == 0 )); then set -- ref warped; fi
py=${PYTHON:-python3}
if [[ -z ${VK_DRIVER_FILES:-} && -e /usr/share/vulkan/icd.d/radeon_icd.json ]]; then
    export VK_DRIVER_FILES=/usr/share/vulkan/icd.d/radeon_icd.json
fi
"$py" scripts/glyph_lab/infill_data.py "$root" --verify
for name in "$@"; do
    case "$name" in ref|warped) ;; *) echo "unknown guide" >&2; exit 1;; esac
    for fold in 0 1 2 3 4; do
        data="$root/infill/fold-$fold"
        out="$data/net-$name"
        if [[ -e $out ]]; then echo "output already exists at $out" >&2; exit 1; fi
        target/release/examples/glyph_transfer --detail --size 128 --batch 48 --epochs 8 --seed $((2357+fold)) --lr .0007 \
            --initial "$root/damage/net-$name/epoch-012.bpk" \
            --input "$data/edited.raw" --target "$data/target.raw" --guide "$data/$name.raw" --out "$out" \
            --coverage .05 --edge .06 --extrema .06 --emphasis "$data/emphasis.raw" --boost 2.0 | tee "$out.log"
    done
done
