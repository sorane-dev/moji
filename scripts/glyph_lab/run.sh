#!/usr/bin/env bash
# Usage: PYTHON=... scripts/glyph_lab/run.sh work/issue-133/new-run [prepare|train|select|test|audit ...]
set -euo pipefail
cd "$(dirname "$0")/../.."
root=${1:?specify a run directory}
shift
if (($# == 0)); then set -- prepare train select test audit; fi
py=${PYTHON:-python3}
bin=target/release/examples/glyph_transfer
lab=scripts/glyph_lab
export OPENBLAS_NUM_THREADS=1
mkdir -p "$root"
if [[ -z ${VK_DRIVER_FILES:-} && -e /usr/share/vulkan/icd.d/radeon_icd.json ]]; then
    export VK_DRIVER_FILES=/usr/share/vulkan/icd.d/radeon_icd.json
fi

train_pairs() {
    local name=$1 dataset=$2 input=$3 label=$4 epochs=$5
    shift 5
    "$bin" --input "$root/$dataset/train/$input.raw" --target "$root/$dataset/train/$label.raw" \
        --out "$root/$name" --batch 64 --epochs "$epochs" "$@" | tee "$root/$name.log"
}

for step in "$@"; do
    case "$step" in
        prepare)
            cargo build --release --locked -p moji-kage-cli --example gj_grass_render
            cargo build --release --locked -p moji-kage-ai-cli --features moji-kage-ai/wgpu \
                --example glyph_transfer --example glyph_lab_otf --example mj_inverse
            radicals=work/issue-133/inverse/radicals.tsv
            split=work/issue-133/inverse/paired-v1/frozen-split.json
            if [[ ! -f "$radicals" ]]; then
                radicals="$root/radicals.tsv"
                unzip -p work/issue-133/Unihan-17.0.0.zip Unihan_IRGSources.txt |
                    awk -F '\t' '$1 ~ /^U[+]/ && $2=="kRSUnicode" {match($3,/^[0-9]+/);print substr($1,3) "\t" substr($3,1,RLENGTH)}' > "$radicals"
            fi
            if [[ ! -f "$split" ]]; then
                sources=work/type-lab/sources
                target/release/examples/mj_inverse --data-only --out "$root/paired" \
                    --dump "$sources/glyphwiki/dump_newest_only.txt" --radicals "$radicals" \
                    --ipamj "$sources/ipamj-reference-font/ipamjm.ttf" \
                    --noto "$sources/fonts/NotoSerifCJK-Regular.ttc"
                split="$root/paired/split.json"
            fi
            "$py" "$lab/prepare.py" "$root" noto mj gj --split "$split" --radicals "$radicals"
            ;;
        train)
            "$py" "$lab/verify.py" "$root"
            for dataset in mj noto; do "$py" "$lab/distance.py" "$root/$dataset/train"; done
            train_pairs base noto src dst 6
            init="$root/base/epoch-006.bpk"
            train_pairs mj-ink mj src dst 10 --initial "$init" --lr .001
            train_pairs mj-sdf mj src sdf 10 --initial "$init" --lr .001
            train_pairs noto-sdf noto src sdf 3 --initial "$init" --lr .001
            train_pairs mj-external mj ref dst 8 --initial "$root/mj-ink/epoch-010.bpk" --lr .0005
            ;;
        select)
            "$py" "$lab/verify.py" "$root"
            "$py" "$lab/experiment.py" select "$root/mj" "$root/mj-eval" \
                "$root/base" "$root/mj-ink" "$root/mj-sdf" --phases
            "$py" "$lab/experiment.py" select "$root/noto" "$root/noto-eval" \
                "$root/base" "$root/noto-sdf" --phases
            "$py" "$lab/external.py" "$root"
            ;;
        test)
            "$py" "$lab/verify.py" "$root"
            for dataset in mj noto; do
                "$py" "$lab/experiment.py" test "$root/$dataset" "$root/$dataset-eval"
            done
            ;;
        audit)
            "$py" "$lab/transfer_audit.py" "$root"
            for size in 128 256; do "$py" "$lab/gj_audit.py" "$root/gj" --input-size "$size"; done
            "$py" "$lab/report.py" "$root"
            ;;
        *) echo "unknown stage: $step" >&2; exit 2 ;;
    esac
done
