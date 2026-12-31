"""Rebuild Study Sans 0.010 and optionally extend the 0.009 comparison."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from noto_parts import check, sha

from .. import strokes
from ..harai.build import FILENAME
from ..joins.build import patch
from ..joins.proof import append_sheets, save_proof, warnings
from ..strokes.pixels import write_pixels
from . import FONT_SHA, ROOT, VERSION, recipes
from .checks import verify_masks


def run(folder, admin, parent, sheets=None):
    check(
        sha(folder / "DATA/strokes.tsv") == strokes.LEDGER_SHA
        and sha(folder / "DATA/strokes.json") == strokes.CURVES_SHA,
        "Unexpected 0.009 drawings",
    )
    out = parent / ("BunsenStudySans-v" + VERSION)
    edits = patch(
        folder,
        admin,
        out,
        recipes(),
        strokes.VERSION,
        strokes.FONT_SHA,
        VERSION,
        FONT_SHA,
    )
    file = out / FILENAME
    qa = verify_masks(folder / FILENAME, file, admin, edits)
    flags = warnings(admin, file, edits)
    check(not any(flags.values()), "New 256 px warnings")
    shutil.copyfile(folder / "NOTICE.txt", out / "NOTICE.txt")
    with (out / "NOTICE.txt").open("a", encoding="utf8") as f:
        f.write(
            "\nStudy Sans 0.010. Redrew 19 GJ glyphs identified by outline overlap,\n"
            "including components adapted from Noto Sans CJK JP Regular.\n"
            "See DATA/contours.tsv and DATA/contours.json for the drawings.\n"
        )
    if sheets is not None:
        pixels = write_pixels(
            admin, folder / FILENAME, file, sheets, edits, prefix="v-"
        )
        append_sheets(file, sheets, edits, flags, "contours", VERSION, pixels=pixels)
    else:
        save_proof(
            folder,
            out,
            admin,
            qa,
            flags,
            ROOT,
            ("contours.tsv", "contours.json"),
            VERSION,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("folder", "admin", "parent"):
        parser.add_argument(arg, type=Path)
    parser.add_argument(
        "--sheets", type=Path, help="Add to 0.009 study sheets instead of packing a zip"
    )
    run(**vars(parser.parse_args()))
