"""Rebuild Study Sans 0.009 and optionally extend the 0.008 comparison."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from noto_parts import check, sha

from .. import spacing
from ..harai.build import FILENAME
from ..joins.build import patch
from ..joins.proof import append_sheets, save_proof, warnings
from . import FONT_SHA, ROOT, VERSION, recipes
from .checks import COUNTERS, verify_masks
from .pixels import write_pixels


def run(folder, admin, parent, sheets=None):
    check(
        sha(folder / "DATA/spacing.tsv") == spacing.LEDGER_SHA
        and sha(folder / "DATA/spacing.json") == spacing.CURVES_SHA,
        "Unexpected 0.008 drawings",
    )
    out = parent / ("BunsenStudySans-v" + VERSION)
    edits = patch(
        folder,
        admin,
        out,
        recipes(),
        spacing.VERSION,
        spacing.FONT_SHA,
        VERSION,
        FONT_SHA,
    )
    file = out / FILENAME
    qa = verify_masks(folder / FILENAME, file, admin, edits)
    flags = warnings(admin, file, edits)
    check(
        {k: v for k, v in flags.items() if v} == COUNTERS,
        "Recheck 256px warnings",
    )
    shutil.copyfile(folder / "NOTICE.txt", out / "NOTICE.txt")
    with (out / "NOTICE.txt").open("a", encoding="utf8") as f:
        f.write(
            "\nStudy Sans 0.009. Revised horizontal strokes, dots and counters in\n"
            "33 GJ glyphs, including parts adapted from Noto Sans CJK JP Regular.\n"
            "See DATA/strokes.tsv and DATA/strokes.json for the drawings.\n"
        )
    if sheets is not None:
        pixels = write_pixels(admin, folder / FILENAME, file, sheets, edits)
        append_sheets(file, sheets, edits, flags, "strokes", VERSION, pixels=pixels)
        # Keep the inputs required to verify and build the next proof.
        data = out / "DATA"
        data.mkdir()
        shutil.copyfile(folder / "DATA/base-0.004.tsv", data / "base-0.004.tsv")
        for name in ("strokes.tsv", "strokes.json"):
            shutil.copyfile(ROOT / name, data / name)
    else:
        save_proof(
            folder,
            out,
            admin,
            qa,
            flags,
            ROOT,
            ("strokes.tsv", "strokes.json"),
            VERSION,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("folder", "admin", "parent"):
        parser.add_argument(arg, type=Path)
    parser.add_argument(
        "--sheets", type=Path, help="Add to 0.008 study sheets instead of packing a zip"
    )
    run(**vars(parser.parse_args()))
