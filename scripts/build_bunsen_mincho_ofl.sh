#!/usr/bin/env bash
# Rebuild the static, two-face OFL Mincho collection.
set -euo pipefail
cd "$(dirname "$0")/.."

usage() {
    echo "Usage: $0 [--fetch-only] INPUT_CACHE [OUTPUT]" >&2
}
fetch_only=0
while (($#)); do
    case $1 in
        --fetch-only) fetch_only=1 ;;
        -h|--help) usage; exit 0 ;;
        --*) usage; exit 2 ;;
        *) break ;;
    esac
    shift
done
if (( $# < 1 || $# > 2 )); then usage; exit 2; fi
mkdir -p "$1"
cache=$(cd "$1" && pwd)
out=${2:-work/bunsen-mincho-ofl/dist}
tmp=$(mktemp -d "$cache/.prepare.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT

fetch() {
    local file=$1 hash=$2 url=$3
    if [[ ! -e "$cache/$file" ]]; then
        curl -fsSL --retry 4 --retry-all-errors --connect-timeout 20 --max-time 300 \
            --output "$tmp/$file" "$url"
        printf '%s  %s\n' "$hash" "$tmp/$file" | sha256sum --check -
        mv -n -- "$tmp/$file" "$cache/$file"
    fi
    printf '%s  %s\n' "$hash" "$cache/$file" | sha256sum --check -
}
extract_verified() {
    local name=$1 hash=$2
    if [[ ! -e "$cache/$name" ]]; then
        printf '%s  %s\n' "$hash" "$tmp/$name" | sha256sum --check -
        mv -n -- "$tmp/$name" "$cache/$name"
    fi
    printf '%s  %s\n' "$hash" "$cache/$name" | sha256sum --check -
}

raw=https://raw.githubusercontent.com
fetch NotoSerifCJK-Regular.ttc 5d9c31a059600193c9d7968a998bde886ccdc77e934006ad243b41794c496a7d \
    "$raw/notofonts/noto-cjk/f8d157532fbfaeda587e826d4cd5b21a49186f7c/Serif/OTC/NotoSerifCJK-Regular.ttc"
fetch NotoSerifCJK-1.001-Regular.ttc fca4e00f179520aca910b246b70d6c9d388e219048281e5e5221860b42c93dab \
    "$raw/notofonts/noto-cjk/32a5844539f2e348ed36b44e990f9b06d7fb89fe/NotoSerifCJK-Regular.ttc"
fetch 'NotoSerifHentaigana[wght].ttf' 94d31f3669977a8464d7f4c6597a2c0bacab636e70548e1a3184ffc7e0a5abf1 \
    "$raw/google/fonts/d50d12f162efc7bde4ce60f64b03949c56c9f317/ofl/notoserifhentaigana/NotoSerifHentaigana%5Bwght%5D.ttf"
fetch OFL.txt 4061fdf96d90c8337d66506bbc240e0e1b5a58132967842ab831f6c76e821a28 \
    "$raw/notofonts/hentaigana/3aa4d30ee04254d3d0a69c500de7fda494e3b302/OFL.txt"
fetch IVD_Sequences.txt 2b466659c2bfde1c52e60bd9fc883ab14dfa5c583df024b80352420265d2cd87 \
    https://www.unicode.org/ivd/data/2026-08-03/IVD_Sequences.txt

if [[ ! -e "$cache/NotoSerif-Regular.ttf" ]]; then
    deb=fonts-noto-core_20201225-2build1_all.deb
    fetch "$deb" 25999af6e6665266b1f055d351fc5008534e65c9f7bdda1e7fb5a7574c42372f \
        "https://archive.ubuntu.com/ubuntu/pool/main/f/fonts-noto/$deb"
    dpkg-deb --fsys-tarfile "$cache/$deb" | \
        tar xO ./usr/share/fonts/truetype/noto/NotoSerif-Regular.ttf > "$tmp/NotoSerif-Regular.ttf"
fi
extract_verified NotoSerif-Regular.ttf 9d7583b7dc9e812afd32a14280c5cac3160012efe50c8d08938f4fea266ff67f
if [[ ! -e "$cache/acgjm.ttf" ]]; then
    python3 scripts/fetch_sources.py --out "$cache" gj-reference-font
    unzip -p "$cache/gj-reference-font/acgjm-20260818.zip" '*acgjm.ttf' > "$tmp/acgjm.ttf"
fi
extract_verified acgjm.ttf 8e660718fb4480a044f0848a83d718d16cd016b53ada4476e587f328ae39dd85

if ((fetch_only)); then exit 0; fi

if [[ -n ${BUNSEN_PYTHON:-} ]]; then
    py=$BUNSEN_PYTHON
else
    if command -v uv >/dev/null; then
        uv venv --python 3.12 "$tmp/venv"
        uv pip install --python "$tmp/venv/bin/python" -r scripts/glyph_lab/requirements-replay.txt
    else
        python3.12 -m venv "$tmp/venv"
        "$tmp/venv/bin/python" -m pip install --disable-pip-version-check -r scripts/glyph_lab/requirements-replay.txt
    fi
    py=$tmp/venv/bin/python
fi
export OPENBLAS_NUM_THREADS=1
PYTHONPATH="$PWD/scripts/glyph_lab" "$py" -m noto_bunsen.mincho "$cache" "$out"
