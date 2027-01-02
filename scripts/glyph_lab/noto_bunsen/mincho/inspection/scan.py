"""Independent post-build structural screen, joined by character figure ID."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache

import cv2
import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont
from noto_parts import check

from ... import plates
from ...repertoire import mapping
from . import local
from .catalog import askey
from .structure import FIELDS, impression, measure, raster


def specimens(faces, inventory):
    assignments = {}
    for key in ["ipa", "ac", "km", "kg", "om", "og"]:
        path, member, _ = faces[key]
        with TTFont(path, fontNumber=member, lazy=True) as f:
            gid = f.getReverseGlyphMap()
            if key == "ipa":
                table = {name.upper(): j for name, j in gid.items()}
            elif key == "ac":
                table = {
                    label.upper(): gid[f.getBestCmap()[cp]]
                    for cp, label in plates.identities(f).items()
                }
            else:
                table = {code: gid[n] for code, n in mapping(f).items()}
            assignments[key] = table
    specs = []
    for row in plates.tsv(inventory):
        label = row["id"]
        suffix = "m" if label.startswith("MJ") else "g"
        key = askey(row["sequence"])
        actual = assignments["o" + suffix][key]
        check(int(row["gid"]) == actual, "Different registry font")
        code = "ipa" if suffix == "m" else "ac"
        specs.append(
            (
                label,
                key,
                assignments[code][label],
                assignments["k" + suffix][key],
                actual,
            )
        )
    check(
        len(specs) == len({v[0] for v in specs}) == 68549,
        "Missing or duplicate registry samples",
    )
    return specs


@lru_cache(maxsize=6)
def open_face(file, member):
    return ft.Face(str(file), index=member)


def images(faces, spec):
    label, _, a, k, b = spec
    suffix = "m" if label.startswith("MJ") else "g"
    source = "ipa" if suffix == "m" else "ac"
    order = ((source, a), ("k" + suffix, k), ("o" + suffix, b))
    return [raster(open_face(*faces[key][:2]), gid) for key, gid in order]


def scan(job):
    faces, chunk = job
    cv2.setNumThreads(1)
    out = []
    for spec in chunk:
        a, k, b = map(impression, images(faces, spec))
        first = measure(a, b)
        out.append(
            [
                *first,
                *measure(a, k)[:18],
                *measure(k, b)[:18],
                *local.measure(a, k, b),
                *a.box,
                *k.box,
                *b.box,
            ]
        )
    return np.asarray(out, dtype=np.float32)


def run(faces, specs, jobs):
    tasks = [(faces, specs[i : i + 192]) for i in range(0, len(specs), 192)]
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        full = []
        for n, scores in enumerate(pool.map(scan, tasks)):
            full.append(scores)
            if (n + 1) % 50 == 0:
                print("Checked impressions:", (n + 1) * 192, flush=True)
    result = np.concatenate(full)
    check(
        result.shape == (len(specs), len(FIELDS) + 48 + local.LENGTH),
        "Wrong quality screen shape",
    )
    return result
