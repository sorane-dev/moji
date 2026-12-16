"""Read all CFF glyphs at small sizes in FreeType with and without darkening.

Check the loaded control box *before* rendering. Flag a box that goes more
than a whole em beyond a padded type body. This deliberately loose bound
is an interoperability check, independent of aesthetic decisions. Do not
pass the outlier to a bitmap allocator. No font bytes are rewritten.
"""

import json
from argparse import ArgumentParser
from pathlib import Path

import freetype as ft
from sources import hash_of

from .atlas import check
from .cff_small import stem
from .contours import pair
from .sizes import AUTO, LABELS, ROOT, SIZES, Native


def inspect(path, darken, sizes):
    bad = []
    seen = empty = 0
    with stem(darken):
        for n in sizes:
            font = Native(path, n).font
            threshold = 64 * n
            for gid in range(1, font.num_glyphs):
                seen += 1
                font.load_glyph(gid, AUTO)
                outline = font.glyph.outline
                if not outline.n_points:
                    empty += 1
                    continue
                box = outline.get_cbox()
                if (
                    min(box.xMin, box.yMin) < -threshold
                    or max(box.xMax, box.yMax) > 2 * threshold
                ):
                    bad.append([gid, n])
    print(path.parent.name, path.name, darken, seen, empty, len(bad), flush=True)
    return {
        "font": path.name,
        "sha256": hash_of(path),
        "version": ft.version(),
        "stemDarkening": darken,
        "ppem": sizes,
        "tested": seen,
        "empty": empty,
        "outside": bad,
    }


def scan(root, name, mode, bucket):
    out = root / bucket
    out.mkdir(exist_ok=True, parents=True)
    result = {}
    for vol in ["GJ", "MJ"]:
        path = pair(root, name, vol)[int(mode == "auto")]
        result[vol] = [inspect(path, v, SIZES) for v in [False, True]]
        check(result[vol][0]["sha256"] == result[vol][1]["sha256"], "changed file")
    (out / (name + "-" + mode + ".json")).write_text(
        json.dumps(result, indent=1) + "\n"
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("name", nargs="+", choices=list(LABELS))
    p.add_argument("--mode", choices=["auto", "none"], default="auto")
    p.add_argument("--bucket", default="bounds")
    p.add_argument("--root", type=Path, default=ROOT)
    args = p.parse_args()
    for name in args.name:
        scan(args.root, name, args.mode, args.bucket)
