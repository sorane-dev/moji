"""Check all 4,096 FreeType placements per size on the saved 0.009 GJ face."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import freetype as ft

from noto_parts import check, sha

from ..harai.build import FILENAME
from ..spacing.placements import POSITIONS, verify_one
from ..spacing.screen import REFERENCE, REQUIRED
from . import FONT_SHA, VERSION, recipes
from .checks import CAR, CAR_SIZES, check_anchor


def verify(task):
    sizes = CAR_SIZES if task[1] == CAR else REQUIRED
    label = verify_one(task, sizes=sizes, probe=check_anchor)
    return label, len(sizes) * len(POSITIONS)


def run(folder, workers):
    path = folder / FILENAME
    check(sha(path) == FONT_SHA, "Unexpected proof")
    tasks = [(path, label, row) for label, row in recipes().items()]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        verified = dict(pool.map(verify, tasks))
    return {
        "version": VERSION,
        "sha256": FONT_SHA,
        "freetype": ".".join(map(str, ft.version())),
        "verified": verified,
        "reference_size": REFERENCE,
        "sizes": list(REQUIRED),
        "size_overrides": {CAR: list(CAR_SIZES)},
        "positions_per_size": len(POSITIONS),
        "matches": sum(verified.values()),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Study Sans 0.009 directory")
    parser.add_argument("--workers", type=int, default=1)
    print(json.dumps(run(**vars(parser.parse_args())), indent=2))
