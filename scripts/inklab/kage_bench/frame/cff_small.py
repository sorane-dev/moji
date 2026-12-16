"""Repeat the 9–18 px probe with the Stage 16 CFF exporter.

Keep the outline test (contours --audit) separate. No native/system
rendering platform is inferred from FreeType's darkening option.
"""

import json
import logging
from argparse import ArgumentParser
from contextlib import contextmanager
from ctypes import byref, c_ubyte
from pathlib import Path

import cv2
import freetype as ft
from sources import hash_of

from .atlas import check
from .contours import pair
from .sizes import LABELS, LEVELS, ROOT, SIZES, interpreter, pairs, sample

COLUMNS = ("plainNative", "plainDefault", "autoNative", "autoDefault")


@contextmanager
def stem(darken):
    def property_(verb, value=0):
        q = c_ubyte(value)
        fn = getattr(ft.raw._lib, "FT_Property_" + verb)
        status = fn(ft.get_handle(), b"cff", b"no-stem-darkening", byref(q))
        check(status == 0, "CFF property unavailable")
        return q.value

    prev = property_("Get")
    try:
        property_("Set", int(not darken))
        check(property_("Get") == int(not darken), "CFF property not applied")
        yield
    finally:
        property_("Set", prev)


def run(root, name, darken, inspect):
    paths = pair(root, name, "MJ")
    folder = "small-cff" + ("-dark" if darken else "")
    out = root / folder / name
    out.mkdir(parents=True, exist_ok=True)
    doc = {
        "font": name,
        "checks": {
            v: {"files": [hash_of(p) for p in pair(root, name, v)]}
            for v in ("GJ", "MJ")
        },
        "methods": COLUMNS,
        "differentRasterPairs": [[0, 1], [0, 2], [1, 3], [2, 3]],
        "sizes": SIZES,
        "freetype": interpreter(),
        "stemDarkening": darken,
        "levels": LEVELS,
    }
    with stem(darken):
        control = {"tested": 0, "different": 0} if darken else None
        doc["outcomes"] = sample(paths, out / "samples.npz", darkened_control=control)
        doc["unhintedControl"] = control
        if inspect:
            doc["ivs"] = pairs(
                paths, root / "audit/next/current/ivs_audit.tsv", out / "pairs.npz"
            )
    (out / "report.json").write_text(json.dumps(doc, indent=1) + "\n")
    print(name, darken, doc["outcomes"]["test"]["items"]["lostWhite"], flush=True)


def verify(root, name, darken):
    report = json.loads(
        (
            root / ("small-cff-dark" if darken else "small-cff") / name / "report.json"
        ).read_bytes()
    )
    shapes = json.loads((root / "small-cff" / name / "outlines.json").read_bytes())
    for vol, info in shapes.items():
        check(
            info["files"]
            == report["checks"][vol]["files"]
            == [hash_of(p) for p in pair(root, name, vol)],
            "unmatched files",
        )
        check(
            info["hinted"] and not info["changes"] and info["em"] == 1000,
            "non-identical outlines",
        )
    check(report["stemDarkening"] == darken, "wrong darkening")
    print(name, darken, "matched", flush=True)


if __name__ == "__main__":
    logging.getLogger("fontTools").setLevel(logging.ERROR)
    cv2.setNumThreads(1)
    p = ArgumentParser(description=__doc__)
    p.add_argument("font", nargs="+", choices=list(LABELS))
    p.add_argument("--ivs", action="store_true")
    p.add_argument("--darken", action="store_true")
    p.add_argument("--verify", action="store_true")
    p.add_argument("--root", type=Path, default=ROOT)
    a = p.parse_args()
    for name in a.font:
        if a.verify:
            verify(a.root, name, a.darken)
        else:
            run(a.root, name, a.darken, a.ivs)
