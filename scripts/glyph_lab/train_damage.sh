#!/usr/bin/env bash
# Train otherwise identical networks with and without a Mincho reference channel.
set -euo pipefail
cd "$(dirname "$0")/../.."
root=${1:?experiment root required}
shift
if (( $# == 0 )); then set -- blind ref warped aligned; fi
py=${PYTHON:-python3}
data="$root/damage/train"
"$py" scripts/glyph_lab/damage_data.py "$root" --verify train
if [[ -z ${VK_DRIVER_FILES:-} && -e /usr/share/vulkan/icd.d/radeon_icd.json ]]; then
    export VK_DRIVER_FILES=/usr/share/vulkan/icd.d/radeon_icd.json
fi
for name in "$@"; do
    case "$name" in
        blind) args=() ;;
        ref|warped|aligned) args=(--guide "$data/${name}128.raw") ;;
        *) echo "unsupported guide $name" >&2; exit 1 ;;
    esac
    out="$root/damage/net-$name"
    if [[ -e $out ]]; then echo "output exists at $out" >&2; exit 1; fi
    target/release/examples/glyph_transfer --detail --size 128 --batch 48 --epochs 12 --seed 1336 --lr .0015 \
        --input "$data/edited128.raw" --target "$data/clean128.raw" --out "$out" \
        --coverage .04 --edge .06 --extrema .06 --emphasis "$data/weighted128.raw" --boost 1.5 \
        "${args[@]}" | tee "$out.log"
done
