#!/usr/bin/env bash
# Reproduce the municipal Regular pilot from the five-source OFL collection.
set -euo pipefail
cd "$(dirname "$0")/.."

usage() {
    cat >&2 <<EOF
Usage: $0 [--jobs N] [--groups N] [--decisions FILE] [--raster] [--offline]
       [--reuse PREVIOUS_OUTPUT] DIST INPUT_CACHE REFERENCE_CACHE OUTPUT

DIST should contain the unpacked output of build_bunsen_mincho_ofl.sh.
Use --reuse only to review a new decision sheet on unchanged component proofs.
EOF
}

jobs=1
groups=4
offline=0
reuse=
extra=()
decisions=scripts/glyph_lab/noto_bunsen/mincho/civic/gj-reviewed.tsv
while (($#)); do
    case $1 in
        --jobs|--groups|--decisions|--reuse)
            if (($# < 2)); then usage; exit 2; fi
            case $1 in
                --jobs) jobs=$2 ;;
                --groups) groups=$2 ;;
                --decisions) decisions=$2 ;;
                --reuse) reuse=$2 ;;
            esac
            shift ;;
        --offline) offline=1 ;;
        --raster) extra+=(--raster) ;;
        -h|--help) usage; exit 0 ;;
        --*) usage; exit 2 ;;
        *) break ;;
    esac
    shift
done
if [[ $# != 4 || ! $jobs =~ ^[1-9][0-9]*$ || ! $groups =~ ^[1-9][0-9]*$ ]]; then
    usage; exit 2
fi
dist=$1 cache=$2 refs=$3 out=$4
font=$cache/NotoSerifCJK-Regular.ttc
ref=$cache/acgjm.ttf
if [[ -e $out || -L $out ]]; then echo "Choose a new output path: $out" >&2; exit 2; fi
for item in "$decisions" "$font" "$ref"; do
    if [[ ! -s $item ]]; then echo "Missing input: $item" >&2; exit 2; fi
done

tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
if [[ -n ${BUNSEN_PYTHON:-} ]]; then
    py=$BUNSEN_PYTHON
elif command -v uv >/dev/null; then
    if ((offline)); then export UV_OFFLINE=1; fi
    uv venv --python 3.12 "$tmp/venv"
    py=$tmp/venv/bin/python
    uv pip install --python "$py" --require-hashes -r scripts/glyph_lab/requirements-replay.txt
else
    if ((offline)); then echo 'Set BUNSEN_PYTHON to an installed replay environment' >&2; exit 2; fi
    python3.12 -m venv "$tmp/venv"
    py=$tmp/venv/bin/python
    "$py" -m pip install --disable-pip-version-check --require-hashes -r scripts/glyph_lab/requirements-replay.txt
fi
export OPENBLAS_NUM_THREADS=1 OPENCV_FOR_THREADS_NUM=1
export PYTHONPATH="$PWD/scripts/glyph_lab${PYTHONPATH:+:$PYTHONPATH}"
base="$dist/$("$py" -c 'from noto_bunsen.mincho.build import PACKAGE; print(PACKAGE)')"
package=$("$py" -c 'from noto_bunsen.mincho.civic import PACKAGE; print(PACKAGE)')
(cd "$base" && sha256sum -c --quiet SHA256SUMS.txt)
if ((${#extra[@]})); then
    "$py" -c 'import freetype as ft; from noto_parts import check; check(ft.version() >= (2, 15, 0), "--raster needs FreeType >= 2.15 with OFF5 support")'
fi
if ((!offline)); then
    python3 scripts/fetch_sources.py --out "$refs" gj-repertoire mj-list mj-hentaigana
fi

mkdir -p "$(dirname "$out")"
mkdir -- "$out"
component() {
    "$py" -u -m noto_bunsen.components "$@"
}
if [[ -n $reuse ]]; then
    for dir in readings initial proof; do
        cp -R -- "$reuse/$dir" "$out/$dir"
    done
else
    component gj-match "$font" "$ref" "$out/readings"
    component gj-compose "$font" "$ref" "$out/readings" "$out/initial" --jobs "$jobs"
    component gj-refine "$font" "$ref" "$out/initial" "$out/proof" --jobs "$jobs" --refit
fi
cp -- "$decisions" "$out/decisions.tsv"
"$py" -u -m noto_bunsen.mincho.civic build "$base" "$cache" "$refs" "$out/dist" \
    --proof "$out/proof" --decisions "$out/decisions.tsv" "${extra[@]}"
component gj-review "$ref" "$out/initial" "$out/proof" "$out/dist/$package" \
    "$out/GJ-Review" --decisions "$out/decisions.tsv" --groups "$groups" --zip
printf 'Regular pilot: %s\nOffline review: %s\n' "$out/dist/$package.zip" "$out/GJ-Review.zip"
