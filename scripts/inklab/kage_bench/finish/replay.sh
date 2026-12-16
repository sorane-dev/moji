#!/usr/bin/env bash
# Run from the repository root, after kage_bench/replay.sh.
# All intermediates stay next to the KAGE audit. No edits to the source,
# production catalog or Git worktrees. The first stage needs the Rust cache.
set -euo pipefail
export INKLAB_KAGE_WORK="${INKLAB_KAGE_WORK:-work/inklab/kage-replay}"
lab="$INKLAB_KAGE_WORK"
dir="$lab/ends"
export INKLAB_FINISH_PORT="${INKLAB_FINISH_PORT:-$dir/replay/port}"
export INKLAB_FINISH_OUTPUT="${INKLAB_FINISH_OUTPUT:-$dir/replay/proof}"
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export RAYON_NUM_THREADS="${RAYON_NUM_THREADS:-3}"
export PYTHONPATH="scripts/inklab${PYTHONPATH:+:$PYTHONPATH}"
src=scripts/inklab/kage_bench/finish
bin="$lab/target/release/examples"
dump=work/type-lab/sources/glyphwiki/dump_newest_only.txt
node="${NODE:-node}"
faces=(noto300 noto400 noto500 biz)
module(){
    local part="$1"
    shift
    echo "== $part $*" >&2
    python -u -m "kage_bench.finish.$part" "$@"
}
mkdir -p "$dir"
stages=("$@")
if (( ! $# ));then stages=(strokes reference learn port scores font checks wasm studio);fi
for stage in "${stages[@]}";do
    case "$stage" in
    strokes)
        module build --offline scan render bank
        python -c 'from kage_bench.finish import build; build.scan()'
        "$bin/bank" "$dir" "$dump"
        ;;
    reference)
        module reference "${faces[@]}"
        module pairs "${faces[@]}"
        module reference --extra "${faces[@]}"
        module pairs --extra "${faces[@]}"
        ;;
    learn)
        if [[ "${TRAIN:-0}" == 1 ]];then
            module learn --device cpu book wide
        else
            cp presets/ink-lab/finish-weights/{book,book-log,wide,wide-log}.json "$dir/"
        fi
        ;;
    port)
        module port --offline --test
        ;;
    scores)
        a=$(python -c 'from sources import CHARS as c;print(c["val"]+c["show"]+c["probes"])')
        b=$(python -c 'from sources import CHARS as c;print(c["test"]+c["extra"])')
        INKLAB_ENDS="$a" "$bin/render" "$dir" "$dump"
        mv "$dir/specimen.jsonl" "$dir/dev.jsonl"
        module measure dev --jobs "$RAYON_NUM_THREADS" --file dev.jsonl
        INKLAB_ENDS="$b" "$bin/render" "$dir" "$dump"
        mv "$dir/specimen.jsonl" "$dir/held.jsonl"
        for split in test extra;do module measure "$split" --jobs "$RAYON_NUM_THREADS" --file held.jsonl;done
        module report
        ;;
    font)
        module fonts --audit book book-light book-medium wide
        module fonts default light medium gothic
        ;;
    checks)
        module check book book-light book-medium wide default light medium gothic order
        module grids --jobs "$RAYON_NUM_THREADS" --force
        module recheck
        ;;
    wasm)
        module wasm --offline
        for key in reader dev held; do
            extra=()
            if [[ "$key" != reader ]];then extra=("$dir/$key.jsonl");fi
            "$node" "$src/inspect.mjs" "$dir" "$INKLAB_FINISH_PORT/wasm" "${extra[@]}"
        done
        ;;
    studio)
        module page
        module test_page "$INKLAB_FINISH_PORT/finish.html" --screens "$INKLAB_FINISH_PORT/screens"
        ;;
    *)
        echo "Unknown stage $stage" >&2
        exit 2
        ;;
    esac
done
