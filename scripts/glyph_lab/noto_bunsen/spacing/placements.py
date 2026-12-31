"""Optional full FreeType placement sweep on the saved proof, outside the site build."""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from itertools import product
from pathlib import Path

import cv2
import freetype as ft

from bunsen_gothic.gothic_quality import render
from noto_parts import check, sha

from .. import contacts
from ..contacts.checks import offset
from ..harai.build import FILENAME
from . import FONT_SHA, VERSION, recipes
from .screen import PAD, REFERENCE, REQUIRED, check_bar, corresponds, reference_for

# FT_Set_Transform takes a displacement in 26.6 pixel units.
POSITIONS = tuple(product(range(64), repeat=2))


def verify_one(task, *, sizes=REQUIRED, probe=None):
    path, label, entry = task
    cv2.setNumThreads(1)
    face = ft.Face(str(path), index=1)
    gid = face.get_char_index(entry["cp"])
    check(gid > 0, f"Missing {label}")
    reference = reference_for(face, gid, label, entry)
    for size in sizes:
        baseline = round(0.88 * size)
        for phase in POSITIONS:
            offset((face,), phase)
            mask = render(face, gid, size, pad=PAD, baseline=baseline)
            if label == "GJ003537":
                check_bar(mask, size, phase)
            if probe is not None:
                probe(label, mask, size, phase)
            if not corresponds(reference, mask, size, phase):
                raise ValueError(
                    f"Displaced or lost region in {label} {size}px {phase}"
                )
    return label


def verify_set(folder, workers, entries, version, digest, *, probe=None):
    path = folder / FILENAME
    check(sha(path) == digest, "Unexpected proof")
    tasks = [(path, label, entry) for label, entry in sorted(entries.items())]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        verified = []
        for label in pool.map(partial(verify_one, probe=probe), tasks):
            verified.append(label)
            print(f"{len(verified)} / {len(entries)} {label}", file=sys.stderr)
    return {
        "version": version,
        "sha256": digest,
        "freetype": ".".join(map(str, ft.version())),
        "verified": verified,
        "reference_size": REFERENCE,
        "sizes": list(REQUIRED),
        "positions_per_size": len(POSITIONS),
        "matches": len(verified) * len(REQUIRED) * len(POSITIONS),
    }


def run(folder, workers):
    return verify_set(
        folder, workers, contacts.recipes() | recipes(), VERSION, FONT_SHA
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Study Sans 0.008 directory")
    parser.add_argument("--workers", type=int, default=1)
    print(json.dumps(run(**vars(parser.parse_args())), indent=2))
