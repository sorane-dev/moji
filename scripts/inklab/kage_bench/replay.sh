#!/usr/bin/env bash
# Run from repository root with the ink-lab virtual environment activated.
# No write to the source checkout, reference inputs, presets or the network.
# A fresh working directory needs ~15 GiB beyond sources and Cargo cache.
set -euo pipefail
export INKLAB_KAGE_WORK="${INKLAB_KAGE_WORK:-work/inklab/kage-replay}"
export RAYON_NUM_THREADS="${RAYON_NUM_THREADS:-3}"
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export PYTHONPATH="scripts/inklab${PYTHONPATH:+:$PYTHONPATH}"
here="$INKLAB_KAGE_WORK"
source_tree=work/inklab-kage
catalog="$source_tree/crates/moji-kage-editor/public/gj-catalog.json"
gothic="$source_tree/presets/gothic-v4.json"
acgjm=work/inklab/sources/gj-reference-font/acgjm-20260818.zip
bin="$here/target/release/examples"
weights="$here/response"
module() {
    local name="$1"
    shift
    echo "== $name $*" >&2
    python -u -m "kage_bench.$name" "$@"
}
mkdir -p "$here"
stages=("$@")
if (( ! $# ));then stages=(base stock copies compare trials parts screen fit render guard release);fi
for stage in "${stages[@]}";do
    case "$stage" in
    base)
        module probe prepare
        module build --offline cli cross printed uvs seams parts_audit
        module probe regular light medium
        "$bin/cross" "$here" "$catalog" "$here/previous.json" "$gothic" "$acgjm" \
            "$here/regular/ai_gj_cross_style.tsv" "$here/gj"
        ;;
    stock)
        for style in mincho gothic;do
            preset=mincho-v6
            if [[ $style == gothic ]];then preset=gothic-v4;fi
            "$here/target/release/moji-kage" build-font \
                --dump work/type-lab/sources/glyphwiki/dump_newest_only.txt \
                --ipamj work/inklab/sources/ipamj-reference-font/ipamjm00601.zip \
                --acgjm "$acgjm" --ai-catalog "$catalog" \
                --overlay-kage "$source_tree/data/public-kage-patches.json" \
                --params "$source_tree/presets/$preset.json" --style "$style" \
                --set all --verify true --out "$here/fonts/$style"
        done
        ;;
    copies)
        module twins --offline build regular gothic light medium | tee "$here/pair.log"
        module twins --offline --inspect regular gothic light medium
        ;;
    compare)
        module sfnt --verify --build-log "$here/pair.log" regular gothic light medium
        module readback regular gothic light medium
        module signals
        ;;
    trials)
        module extension --offline suggest contours
        module propose check --groups weight-change
        module propose expand --groups regular export-only stress-only
        for name in check expand;do
            "$bin/suggest" "$here" "$catalog" "$gothic" "$acgjm" "$here/proposals/$name"
            "$bin/suggest" "$here" "$catalog" "$gothic" "$acgjm" "$here/proposals/$name" --native
            module choose "$name"
        done
        module rerank check stable --jobs "$RAYON_NUM_THREADS"
        module rerank expand selective --jobs "$RAYON_NUM_THREADS"
        for name in check expand stable selective;do
            module shadow "$name"
            module hires "$name"
            module hires "$name" --challenge
        done
        module review
        ;;
    parts)
        module component --offline build before stock
        module component --offline limited --labels gothic
        module part_report
        module context
        ;;
    screen)
        module hint_build --offline build off center guard compact
        module hint_verify regular gothic
        module hint_read regular gothic
        module hint_read regular gothic --pairs
        module hint_browser
        module hint_os
        module report
        ;;
    fit)
        module weight.teacher
        module weight.build --offline --run collect
        if [[ "${TRAIN:-0}" == 1 ]];then
            module weight.learn --device "${DEVICE:-cpu}"
        else
            cp presets/ink-lab/kage-weights/{model.json,*-log.json,*.safetensors} "$weights/"
        fi
        module weight.learn --check --device cpu
        unset INKLAB_GUARDED
        module weight.build --offline --run proof
        module weight.evaluate
        INKLAB_GUARDED=1 module weight.build --offline --run proof
        module weight.evaluate --guard
        INKLAB_GUARDED=balanced module weight.build --offline --run proof
        module weight.evaluate --balanced
        ;;
    render)
        module weight.cli --offline --model "$weights/model.json" build regular gothic
        for name in global stroke guarded balanced;do
            module weight.cli --response "$name" light medium
            module weight.read "$name" light medium
        done
        module weight.family uniform global stroke guarded balanced
        module weight.identity balanced
        ;;
    guard)
        module weight.challenge controls stock uniform global stroke --jobs "$RAYON_NUM_THREADS"
        module weight.challenge clear guarded --jobs "$RAYON_NUM_THREADS"
        module weight.challenge balanced balanced --jobs "$RAYON_NUM_THREADS"
        module weight.audit balanced
        module weight.gates balanced --files clear balanced
        ;;
    release)
        module book --data
        module book
        module test_book "$here/book/kage.html" --screens "$here/book"
        module weight.port --test --offline --model "$weights/model.json"
        module weight.port_check
        ;;
    *)
        echo "Unknown stage $stage" >&2
        exit 2
        ;;
    esac
done
