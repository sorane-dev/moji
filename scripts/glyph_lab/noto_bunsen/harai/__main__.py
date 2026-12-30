"""Build the optional Study Sans trial from the verified 0.004 proof."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from ..__main__ import archive
from . import VERSION
from .build import compile_sans
from .proof import append_sheets
from .verify import verify


def run(folder, dist, noto, parent, *, jobs, sheets=None):
    out = parent / ("BunsenStudySans-v" + VERSION)
    compile_sans(folder, dist, noto, out, jobs)
    changes = verify(folder, out)
    if sheets is not None:
        append_sheets(out, sheets, changes)
    else:
        shutil.copyfile(Path(__file__).with_name("README.txt"), out / "README.txt")
        archive(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("folder", "dist", "noto", "parent"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument(
        "--sheets", type=Path, help="Add to a 0.004 proof site instead of packing a zip"
    )
    run(**vars(parser.parse_args()))
