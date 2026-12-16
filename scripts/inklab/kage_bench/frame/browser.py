"""Check whether StemGrid and optical weights survive Chrome text rendering.

Runs offline on a program-preserving 16-character subset. Include an unrelated
Gothic as a positive control. An identical bitmap is a null result on this
host, not evidence about any other rasterizer.
"""

import argparse
import json
import logging
from pathlib import Path
from shutil import which

import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright
from sources import hash_of

from ..hint_browser import PRINT, SIDE, render, shrink
from ..hint_read import SIZES, paths
from .atlas import check
from .sizes import LABELS, ROOT, files

TAGS = ("original", "hint", "gothic")
PROFILES = {
    "default": [],
    "full": ["--font-render-hinting=full"],
    "none": ["--font-render-hinting=none"],
}


def summarize(ink):
    # Integer grayscale sums avoid round-off when all three faces match.
    delta = np.diff(ink.astype(np.int64), axis=0)
    check(len(delta) == 2, "three weights required")
    reversed_ = (delta < 0).any(axis=0)
    equal = (delta == 0).any(axis=0) & ~reversed_
    return {
        "ordered": int((~(reversed_ | equal)).sum()),
        "equal": int(equal.sum()),
        "reversed": int(reversed_.sum()),
    }


def data(p):
    img = np.asarray(Image.open(p).convert("L"))
    grid = 255 - img.reshape(len(SIZES), SIDE, len(PRINT), SIDE)
    return grid.sum(axis=(1, 3))


def shrink_cff(src, target):
    from fontTools import subset
    from fontTools.ttLib import TTFont

    def verify(font):
        codes = font.getBestCmap()
        cff = font["CFF "].cff.topDictIndex[0]
        # Match the stem widths and Blue zones as well as the
        # complete bytecode, so a subset can't drop the hints.
        # The subsetter may elide Private DICT entries equal to their
        # Type 2 defaults. Compare effective, not serialized, values.
        keys = set(cff.Private.rawDict) | set(cff.Private.defaults)
        priv = {k: getattr(cff.Private, k) for k in keys if k != "Subrs"}
        check(
            not getattr(cff.Private, "Subrs", []) and not font["CFF "].cff.GlobalSubrs,
            "unexpected CFF subroutines",
        )
        return [priv, *[cff.CharStrings[codes[ord(c)]].bytecode for c in PRINT]]

    params = subset.Options()
    params.hinting = True
    params.glyph_names = True
    params.recalc_timestamp = False
    with TTFont(src, recalcTimestamp=False) as face:
        prev = verify(face)
        ss = subset.Subsetter(options=params)
        ss.populate(unicodes=[ord(c) for c in PRINT])
        ss.subset(face)
        face.save(target)
    with TTFont(target) as face:
        check(prev == verify(face), "lost CFF geometry or hints during subset")


def order(root, bucket="small"):
    reports = {}
    for family, letters in [
        ("plain", ["light", "current", "medium"]),
        ("trial", ["book-light", "book", "book-medium"]),
    ]:
        sources = [root / bucket / name for name in letters]
        if not all(
            (f / "browser.json").exists() and (f / "samples.npz").exists()
            for f in sources
        ):
            continue
        weight = []
        codes = sizes = None
        for f, name in zip(sources, letters, strict=True):
            doc = json.loads((f / "report.json").read_bytes())
            ver = json.loads((f / "browser.json").read_bytes())
            check(
                doc["checks"]["MJ"]["files"] == ver["files"][:2], "stale report " + name
            )
            with np.load(f / "samples.npz", allow_pickle=False) as d:
                if weight:
                    check(
                        np.array_equal(codes, d["codes"])
                        and np.array_equal(sizes, d["sizes"]),
                        "different sample",
                    )
                else:
                    codes, sizes = d["codes"], d["sizes"]
                weight.append(np.rint(d["values"][:, :, 0] * 255 * sizes[:, None] ** 2))
        weight = np.stack(weight)
        values = {}
        from ..hint_read import GLYPHS

        for key, selected in [
            ("test", np.isin(codes, list(GLYPHS))),
            ("all", np.ones(len(codes), bool)),
        ]:
            values[key] = {
                method: summarize(weight[:, selected, j])
                for j, method in enumerate(doc["methods"])
            }
        for profile in PROFILES:
            for tag in ("", "-dom"):
                values[profile + tag] = {
                    t: summarize(
                        np.stack(
                            [
                                data(f / "browser" / (profile + tag + "-" + t + ".png"))
                                for f in sources
                            ]
                        )
                    )
                    for t in TAGS[:2]
                }
        reports[family] = values
        print(family, values["test"], values["default-dom"], flush=True)
    (root / bucket / "order.json").write_text(json.dumps(reports, indent=1) + "\n")


def run(root, labels, control, exe, cff=False):
    from .contours import pair

    bucket = "small-cff" if cff else "small"
    sheets = {}
    for name in labels:
        folder = root / bucket / name / "browser"
        folder.mkdir(exist_ok=True, parents=True)
        fonts = (*(pair(root, name, "MJ") if cff else files(root, name)), control)
        for source, tag in zip(fonts, TAGS, strict=True):
            if cff and tag in TAGS[:2]:
                shrink_cff(source, folder / (tag + ".otf"))
            else:
                shrink(source, folder / (tag + ".ttf"))
        sheets[name] = {
            "glyphs": PRINT,
            "sizes": SIZES,
            "dpr": 1,
            "methods": TAGS,
            "files": [hash_of(p) for p in fonts],
        }
    with sync_playwright() as p:
        for tag, opts in PROFILES.items():
            browser = p.chromium.launch(
                executable_path=exe, args=["--disable-gpu", *opts]
            )
            try:
                for label, sheet in sheets.items():
                    sheet["browser"] = browser.version
                    doc = render(
                        browser,
                        root / bucket / label / "browser",
                        label,
                        tag,
                        list(TAGS),
                        cff=TAGS[:2] if cff else (),
                    )
                    sheet[tag] = doc
                    print(
                        tag,
                        label,
                        doc["changed"],
                        doc["domChanged"],
                        doc["peak"],
                        flush=True,
                    )
            finally:
                browser.close()
    for name, sheet in sheets.items():
        (root / bucket / name / "browser.json").write_text(
            json.dumps(sheet, ensure_ascii=False) + "\n"
        )
    order(root, bucket)


if __name__ == "__main__":
    logging.getLogger("fontTools").setLevel(logging.ERROR)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cff", action="store_true")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--control", type=Path, default=paths("gothic")[0])
    parser.add_argument(
        "--browser", default=which("google-chrome") or which("chromium")
    )
    parser.add_argument("font", nargs="+", choices=list(LABELS))
    a = parser.parse_args()
    run(a.root, a.font, a.control, a.browser, a.cff)
