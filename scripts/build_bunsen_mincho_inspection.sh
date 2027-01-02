#!/usr/bin/env bash
# Inspect an existing OFL build. IPAmj and KAGE stay in the reference cache.
set -euo pipefail
cd "$(dirname "$0")/.."
usage() {
    echo "Usage: $0 [--jobs N] [--fresh] [--scan-only] [--study STUDY004] [--baseline RELEASE.otc] [--previous REVIEW.otc] INPUTS DIST REFERENCES OUTPUT" >&2
    echo "  INPUTS and DIST are the directories used by build_bunsen_mincho_ofl.sh." >&2
    echo "  REFERENCES caches pinned inspection materials. OUTPUT must be new." >&2
}
jobs=3
opts=()
coverage=()
site=1
while (($#)); do
    case $1 in
        --jobs) jobs=$2; shift ;;
        --scan-only) opts+=("$1"); site=0 ;;
        --fresh) opts+=("$1") ;;
        --study) coverage+=("$1" "$2"); shift ;;
        --baseline|--previous) opts+=("$1" "$2"); shift ;;
        -h|--help) usage; exit 0 ;;
        --*) usage; exit 2 ;;
        *) break ;;
    esac
    shift
done
if [[ $# != 4 || ! $jobs =~ ^[1-9][0-9]*$ ]]; then usage; exit 2; fi
inputs=$1
dist=$2
refs=$3
out=$4
if [[ -e "$out" || -L "$out" ]]; then echo "Choose a new output path: $out" >&2; exit 2; fi
if [[ ! -r "$inputs/acgjm.ttf" || ! -r "$inputs/IVD_Sequences.txt" ]]; then
    echo "Missing donor cache from build_bunsen_mincho_ofl.sh: $inputs" >&2
    exit 1
fi
mkdir -p "$refs" "$(dirname "$out")"
tmp=$(mktemp -d "$refs/.prepare.XXXXXXXX")
build=$(mktemp -d "$(dirname "$out")/.inspection.XXXXXXXX")
trap 'rm -rf -- "$tmp" "$build"' EXIT
if [[ -n ${BUNSEN_PYTHON:-} ]]; then
    py=$BUNSEN_PYTHON
elif command -v uv >/dev/null; then
    uv venv --python 3.12 "$tmp/venv"
    py=$tmp/venv/bin/python
    uv pip install --python "$py" -r scripts/glyph_lab/requirements-replay.txt
else
    python3.12 -m venv "$tmp/venv"
    py=$tmp/venv/bin/python
    "$py" -m pip install --disable-pip-version-check -r scripts/glyph_lab/requirements-replay.txt
fi
export OPENBLAS_NUM_THREADS=1
export PYTHONPATH="$PWD/scripts/glyph_lab"
pkg=noto_bunsen.mincho
folder="$dist/$("$py" -c 'from noto_bunsen.mincho.build import PACKAGE; print(PACKAGE)')"
test -s "$folder/QA.json" || { echo "Missing OFL build: $folder" >&2; exit 1; }
(cd "$folder" && sha256sum -c --quiet SHA256SUMS.txt)
python3 scripts/fetch_sources.py --out "$refs" ipamj-reference-font gj-repertoire mj-list mj-hentaigana
unzip -p "$refs/ipamj-reference-font/ipamjm00601.zip" '*ipamjm.ttf' > "$tmp/ipamjm.ttf"
zip=BunsenKAGEMincho-v0.14.0.zip
expected=2a1140c84ea1b34a034e412e2353cdd3c4ee10067a55adff09f9f9d5348445ad
if [[ ! -e "$refs/$zip" ]]; then
    curl -fsSL --retry 4 --retry-all-errors --connect-timeout 20 --max-time 360 \
        "https://github.com/sorane-dev/moji/releases/download/bunsen-v0.14.0/$zip" -o "$tmp/$zip"
    printf '%s  %s\n' "$expected" "$tmp/$zip" | sha256sum -c -
    mv -n -- "$tmp/$zip" "$refs/$zip"
fi
printf '%s  %s\n' "$expected" "$refs/$zip" | sha256sum -c -
unzip -p "$refs/$zip" '*/BunsenKAGEMincho-VF.otc' > "$tmp/kage.otc"

"$py" -u -m "$pkg.coverage" "$dist" "$inputs" "$refs" "${coverage[@]}" \
    --inventory "$build/registry.tsv" --output "$build/coverage.json"
"$py" -u -m "$pkg.inspection" "$folder" "$build/registry.tsv" "$tmp/ipamjm.ttf" \
    "$tmp/kage.otc" "$inputs" "$build/data" --cache "$refs/cache" --jobs "$jobs" "${opts[@]}"
if ((site)); then
    src=site/public/bunsen/mincho-ofl
    cp "$src"/*.{html,css,js} "$build/"
    cp site/public/bunsen/{book.css,mark.svg} "$build/"
    for file in "$build"/*.html; do
        sed -e 's|href="../book.css"|href="book.css"|g' \
            -e 's|href="../mark.svg"|href="mark.svg"|g' \
            -e 's|class="brand home" href="../"|class="brand home" href="index.html"|g' \
            "$file" > "$file.tmp"
        mv "$file.tmp" "$file"
    done
fi
mv -T -- "$build" "$out"
printf 'Inspection results: %s\n' "$out"
