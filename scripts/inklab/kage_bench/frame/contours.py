"""Compare complete font mappings and decoded outlines without extracting images.

The CFF comparisons expand the Type 2 programs and execute them with
fontTools on identical paths, including hint masks. Geometry, metrics,
glyph order and selector mappings are compared independently of bitmaps.
"""

import json
import logging
from argparse import ArgumentParser
from pathlib import Path

from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont
from sources import hash_of

from .atlas import check
from .sizes import LABELS, ROOT, files


def compatible(a, b, exact):
    bearings = set()
    for k in ("cmap", "hmtx", "vmtx", "OS/2", "post", "name"):
        if k in ("hmtx", "vmtx") and not exact:
            lmap, rmap = a[k].metrics, b[k].metrics
            for i, g in enumerate(a.getGlyphOrder()):
                check(lmap[g][0] == rmap[g][0], "advance changed")
                if lmap[g][1] != rmap[g][1]:
                    bearings.add(i)
        else:
            check(a.reader[k] == b.reader[k], "unmatched " + k)
    # A checksum or global bounding box can change.
    check(a["head"].unitsPerEm == b["head"].unitsPerEm, "inconsistent em square")
    check(a.getGlyphOrder() == b.getGlyphOrder(), "inconsistent glyph order")
    return sorted(bearings)


def programs(a, b, exact):
    count = 0
    changes = []
    order = a.getGlyphOrder()
    if "CFF " in a:
        left, right = [face["CFF "].cff.topDictIndex[0].CharStrings for face in (a, b)]
        for i, name in enumerate(order):
            p, q = left[name], right[name]
            if exact or p.bytecode != q.bytecode:
                l, r = RecordingPen(), RecordingPen()
                p.draw(l)
                q.draw(r)
                if l.value != r.value or p.width != q.width:
                    changes.append(i)
                if exact:
                    for c in (p, q):
                        c.decompile()

                    def hinted(c):
                        return any(
                            isinstance(op, str)
                            and op
                            in {
                                "hstem",
                                "vstem",
                                "hstemhm",
                                "vstemhm",
                                "cntrmask",
                                "hintmask",
                            }
                            for op in c.program
                        )

                    check(not hinted(p), f"unexpected control hints on {i}")
                    count += int(hinted(q))
                # These experiments use no subroutines. Discard the
                # expanded lists before reading more large characters.
                p.program = q.program = None
            if exact and i and i % 10000 == 0:
                print("checked", i, flush=True)
    else:
        check(not exact, "use sizes.verify for TTF hint programs")
        la, lb = [font["loca"].locations for font in (a, b)]
        ga, gb = a.reader["glyf"], b.reader["glyf"]
        changes = [
            i
            for i in range(len(order))
            if ga[la[i] : la[i + 1]] != gb[lb[i] : lb[i + 1]]
        ]
    if exact:
        check(not changes, f"outline mismatch at {changes[:5]}")
        check(count > 0, "no CFF instructions")
    return count, changes


def compare(left, right, exact=False):
    with TTFont(left) as a, TTFont(right) as b:
        bearings = compatible(a, b, exact)
        n, changes = programs(a, b, exact)
        gids = set(changes)
        check(set(bearings) <= gids, "bearing changed on identical outline")
        changed = {
            f"U+{u:04X}": a.getGlyphID(g)
            for u, g in a.getBestCmap().items()
            if a.getGlyphID(g) in gids
        }
        variants = [
            (f"U+{u:04X}", f"U+{v:04X}")
            for t in a["cmap"].tables
            if t.format == 14
            for v, lst in t.uvsDict.items()
            for u, g in lst
            if a.getGlyphID(g or a.getBestCmap()[u]) in gids
        ]
        return {
            "files": [hash_of(p) for p in (left, right)],
            "bytes": [p.stat().st_size for p in (left, right)],
            "glyphs": a["maxp"].numGlyphs,
            "em": a["head"].unitsPerEm,
            "hinted": n if exact else None,
            "bearings": bearings,
            "changes": changes,
            "codes": changed,
            "ivs": variants,
        }


def grid(root, stem, folder):
    out = root / "order" / folder
    out.mkdir(exist_ok=True, parents=True)
    result = {}
    for p in sorted((root / "fonts" / folder).glob("*.?tf")):
        other = root / "fonts" / stem / p.name
        values = compare(other, p)
        print(p.name, values["changes"][:30], values["codes"], flush=True)
        result[p.name] = values
    check(result, "no font files")
    (out / "changes.json").write_text(json.dumps(result, indent=1) + "\n")


def pair(root, name, volume):
    a, b = files(root, name, volume)
    return a.with_suffix(".otf"), b.parents[1] / "cff-guided" / b.with_suffix(
        ".otf"
    ).name


def audit(root, name):
    out = root / "small-cff" / name
    out.mkdir(parents=True, exist_ok=True)
    result = {}
    for vol in ("GJ", "MJ"):
        result[vol] = compare(*pair(root, name, vol), exact=True)
        print(name, vol, result[vol]["hinted"], flush=True)
    (out / "outlines.json").write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":
    logging.getLogger("fontTools").setLevel(logging.ERROR)
    p = ArgumentParser(description=__doc__)
    p.add_argument("--grid", nargs=2)
    p.add_argument("--audit", nargs="+", choices=list(LABELS))
    p.add_argument("--root", type=Path, default=ROOT)
    args = p.parse_args()
    if args.grid:
        grid(args.root, *args.grid)
    for name in args.audit or []:
        audit(args.root, name)
