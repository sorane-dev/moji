"""Build the 0.006 trial and optionally append its changed GJ drawings to the site."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from ..harai.build import FILENAME
from . import ROOT, VERSION
from .build import build
from .checks import verify_masks
from .proof import append_sheets, save_proof, warnings


def run(folder, admin, parent, sheets=None):
    out = parent / ("BunsenStudySans-v" + VERSION)
    edits = build(folder, admin, out)
    file = out / FILENAME
    qa = verify_masks(folder / FILENAME, file, admin, edits)
    flags = warnings(admin, file, edits)
    shutil.copyfile(folder / "NOTICE.txt", out / "NOTICE.txt")
    with (out / "NOTICE.txt").open("a", encoding="utf8") as f:
        f.write(
            "\nStudy Sans 0.006. Corrected horizontal strokes and stem joins in the GJ face.\n"
            "See DATA/joins.tsv and DATA/redrawn.json for edits to Study Sans 0.005.\n"
        )
    if sheets is not None:
        append_sheets(file, sheets, edits, flags, "joins", VERSION)
        # The next GJ pass verifies the source of every glyph it touches.
        data = out / "DATA"
        data.mkdir()
        shutil.copyfile(folder / "DATA/base-0.004.tsv", data / "base-0.004.tsv")
        shutil.copyfile(ROOT / "joins.tsv", data / "joins.tsv")
    else:
        save_proof(
            folder, out, admin, qa, flags, ROOT, ("joins.tsv", "redrawn.json"), VERSION
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("folder", "admin", "parent"):
        parser.add_argument(arg, type=Path)
    parser.add_argument(
        "--sheets", type=Path, help="Add to 0.005 study sheets instead of packing a zip"
    )
    run(**vars(parser.parse_args()))
