"""Check all 4,096 FreeType placements per size on the saved 0.010 GJ face."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ..spacing.placements import verify_set
from . import FONT_SHA, VERSION, recipes
from .checks import BARS, check_bars


def run(folder, workers):
    result = verify_set(folder, workers, recipes(), VERSION, FONT_SHA, probe=check_bars)
    result["bars"] = BARS
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Study Sans 0.010 directory")
    parser.add_argument("--workers", type=int, default=1)
    print(json.dumps(run(**vars(parser.parse_args())), indent=2))
