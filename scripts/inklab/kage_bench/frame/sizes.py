"""Small-size crossover with the published StemGrid implementation.

Separate three questions: is the hint program operating on the identical
outline, does a native interpreter preserve more visible detail, and how
does this compare with automatic hint selection? Runs on the compiled
TTFs. No polygons, fonts or bitmap samples are exported in the results.
"""

import csv
import json
import logging
from argparse import ArgumentParser
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont
from sources import hash_of

from ..hint_read import (
    DENSE,
    FLAGS,
    GLYPHS,
    LEVELS,
    SIMPLE,
    SIZES,
    Native,
    Reference,
    aggregate,
    interpreter,
    measure,
)
from ..hint_verify import payload
from .atlas import check
from .teacher import HOME

ROOT = HOME.parent
LABELS = {
    "current": "",
    "light": "-Light",
    "medium": "-Medium",
    "book": "-Book",
    "book-light": "-Light-Book",
    "book-medium": "-Medium-Book",
}
AUTO = ft.FT_LOAD_NO_BITMAP | ft.FT_LOAD_PEDANTIC
COLUMNS = ("plainNative", "plainDefault", "stemNative", "stemDefault")


def files(root, name, volume="MJ"):
    suffix = LABELS[name]
    f = "BunsenMincho" + suffix + "-" + volume + ".ttf"
    baseline = "family" if name.startswith("book") else "next"
    # Older runs kept copies with the corrected legacy names separately.
    if baseline == "next" and (root / "fonts" / "family-next" / f).is_file():
        baseline = "family-next"
    return (root / "fonts" / folder / f for folder in (baseline, "guided"))


def verify(plain, hinted):
    with TTFont(plain) as a, TTFont(hinted) as b:
        for k in ("cmap", "hmtx", "vmtx", "OS/2", "post", "name"):
            check(a.reader[k] == b.reader[k], "unmatched " + k)
        check(
            a["maxp"].maxSizeOfInstructions == 0
            and b["maxp"].maxSizeOfInstructions > 0,
            "wrong default",
        )
        check(
            all(k in b for k in ["cvt ", "fpgm", "prep", "gasp"]), "absent hint setup"
        )
        ia, ib = a["loca"].locations, b["loca"].locations
        aa, bb = a.reader["glyf"], b.reader["glyf"]
        check(len(ia) == len(ib) == a["maxp"].numGlyphs + 1, "number of outlines")
        total = longest = count = 0
        for j in range(len(ia) - 1):
            v, c = payload(aa[ia[j] : ia[j + 1]])
            w, d = payload(bb[ib[j] : ib[j + 1]])
            check(v == w and not c, "changed glyph " + str(j))
            if d:
                count += 1
                total += len(d)
                longest = max(longest, len(d))
        check(
            longest == b["maxp"].maxSizeOfInstructions, "wrong instruction upper bound"
        )
    return {
        "glyphs": len(ia) - 1,
        "hinted": count,
        "codeBytes": total,
        "maximum": longest,
        "files": [hash_of(p) for p in (plain, hinted)],
        "bytes": [p.stat().st_size for p in (plain, hinted)],
    }


def sample(paths, native, *, darkened_control=None):
    fonts = [Native(q, 256) for q in paths]
    low = [[Native(q, s) for q in paths] for s in SIZES]
    characters = "".join(dict.fromkeys("".join(GLYPHS) + DENSE + SIMPLE))
    values = []
    parity = []
    for j, c in enumerate(characters):
        gid = fonts[0].font.get_char_index(ord(c))
        check(gid and gid == fonts[1].font.get_char_index(ord(c)), "missing " + c)
        high, _ = fonts[0].draw(gid, nohint=True)
        base = Reference(high, fonts[0].baseline, 256)
        for n, (plain, hint) in zip(SIZES, low, strict=True):
            maps = base.project(n, plain.baseline)
            imgs = []
            for face in (plain, hint):
                for flags in (FLAGS, AUTO):
                    im, adv = face.draw(gid, flags=flags)
                    check(adv == n * 64, "changed advance")
                    imgs.append(im)
            if j % 57 == 0:
                u = plain.draw(gid, nohint=True)
                v = hint.draw(gid, nohint=True)
                check(u[1] == v[1], "wrong unhinted advance")
                same = np.array_equal(u[0], v[0])
                if darkened_control is None:
                    check(same, "wrong unhinted control")
                else:
                    # FT_LOAD_NO_HINTING does not turn off CFF stem
                    # darkening. Face-specific private stem widths can
                    # change the pixels of the unhinted control too.
                    darkened_control["tested"] += 1
                    darkened_control["different"] += int(not same)
            parity.append(
                [
                    not np.array_equal(imgs[u], imgs[v])
                    for u, v in ((0, 1), (0, 2), (1, 3), (2, 3))
                ]
            )
            values.append([measure(im, base, maps, n) for im in imgs])
        if j % 160 == 0:
            print("samples", j, flush=True)
    codes = np.repeat(list(characters), len(SIZES))
    sizes = np.tile(SIZES, len(characters))
    arr = np.array(values)
    parity = np.array(parity)
    groups = {
        "test": np.isin(codes, list(GLYPHS)),
        "dense": np.isin(codes, list(DENSE)),
        "simple": np.isin(codes, list(SIMPLE)),
    }
    for k, label in enumerate(SIZES):
        groups[str(label)] = groups["test"] & (sizes == label)
    summary = {}
    for label, use in groups.items():
        d = aggregate(arr[use])
        d["differentRaster"] = parity[use].sum(0).tolist()
        summary[label] = d
    np.savez_compressed(native, values=arr, codes=codes, sizes=sizes, parity=parity)
    return summary


def pairs(paths, table, out):
    with table.open() as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    # gid_a/b in the TSV are *reference* IDs. Resolve both selectors
    # through the compiled cmap, including default UVS entries.
    with TTFont(paths[0]) as face:
        cmap = face.getBestCmap()
        uvs = {k: dict(v) for k, v in face["cmap"].getcmap(0, 5).uvsDict.items()}

        def actual(row, k):
            base = int(row["base"].removeprefix("U+"), 16)
            selector = row["var_" + k]
            glyph = cmap[base]
            if selector != "base":
                glyph = uvs[int(selector.removeprefix("U+"), 16)][base] or glyph
            return face.getGlyphID(glyph)

        codes = [[actual(q, k) for k in ("a", "b")] for q in rows]
        check(min(map(min, codes)) > 0, ".notdef in IVS checks")
    ids, lookup = np.unique(codes, return_inverse=True)
    lookup = lookup.reshape(-1, 2)
    use = np.array([float(q["ref_pair_iou"]) < 0.92 for q in rows])
    blocks = []
    failures = []
    masks = []
    for n in SIZES:
        unavailable = np.zeros(len(ids), dtype=bool)
        data = []
        for p in paths:
            render = Native(p, n)
            for mode in (FLAGS, AUTO):
                images = []
                for i, gid in enumerate(ids):
                    try:
                        images.append(render.draw(int(gid), flags=mode)[0].ravel())
                    except ft.FT_Exception as error:
                        if "raster overflow" not in str(error):
                            raise
                        # A failed raster is neither identical nor different.
                        # Drop every affected pair at this size across all
                        # methods, keeping machine-readable failure details.
                        item = {
                            "ppem": n,
                            "method": len(data),
                            "gid": int(gid),
                            "error": str(error),
                        }
                        print(item, flush=True)
                        failures.append(item)
                        unavailable[i] = True
                        images.append(None)
                empty = np.zeros_like(next(x for x in images if x is not None))
                tiles = np.stack([empty if x is None else x for x in images]).astype(
                    np.int16
                )
                d = np.abs(tiles[lookup[:, 0]] - tiles[lookup[:, 1]])
                data.append(np.stack([d.sum(1), d.max(1)], 1))
        masks.append(unavailable[lookup].any(1))
        blocks.append(np.stack(data, 1))
        print("ivs", n, flush=True)
    all_ = np.stack(blocks, 0)
    invalid = np.stack(masks, 0)
    all_[invalid] = -1
    np.savez_compressed(out, pairs=all_, eligible=use, invalid=invalid)
    valid = all_[use[None, :] & ~invalid].reshape(-1, len(COLUMNS), 2)
    result = {
        "pairs": len(rows),
        "measurable": int(use.sum()),
        "tiles": len(valid),
        "failures": failures,
        "unavailable": int(invalid[:, use].sum()),
        "pixels": (valid[:, :, 0].mean(0) / 255).tolist(),
    }
    for label, m in [
        ("identical", valid[:, :, 0] == 0),
        ("underHalfPixel", valid[:, :, 0] < 128),
        ("peakBelow32", valid[:, :, 1] < 32),
    ]:
        result[label] = {
            "count": m.sum(0).tolist(),
            "recovered": (m[:, 1] & ~m[:, 3]).sum().item(),
            "lost": (~m[:, 1] & m[:, 3]).sum().item(),
        }
    return result


def run(root, name, ivs):
    out = root / "small" / name
    out.mkdir(exist_ok=True, parents=True)
    doc = {
        "font": name,
        "checks": {},
        "methods": COLUMNS,
        "differentRasterPairs": [[0, 1], [0, 2], [1, 3], [2, 3]],
        "sizes": SIZES,
        "freetype": interpreter(),
        "levels": LEVELS,
    }
    for v in ("MJ", "GJ"):
        doc["checks"][v] = verify(*files(root, name, v))
        print(name, v, doc["checks"][v]["hinted"], flush=True)
    paths = list(files(root, name))
    doc["outcomes"] = sample(paths, out / "samples.npz")
    if ivs:
        doc["ivs"] = pairs(
            paths, root / "audit/next/current/ivs_audit.tsv", out / "pairs.npz"
        )
    (out / "report.json").write_text(json.dumps(doc, indent=1) + "\n")
    print(name, doc["outcomes"]["test"]["items"]["lostWhite"])


if __name__ == "__main__":
    logging.getLogger("fontTools").setLevel(logging.ERROR)
    cv2.setNumThreads(1)
    p = ArgumentParser(description=__doc__)
    p.add_argument("font", nargs="+", choices=list(LABELS))
    p.add_argument("--ivs", action="store_true")
    p.add_argument("--root", type=Path, default=ROOT)
    a = p.parse_args()
    for name in a.font:
        run(a.root, name, a.ivs)
