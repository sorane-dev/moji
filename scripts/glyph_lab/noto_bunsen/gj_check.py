"""Compare two rendered GJ faces to the administrative source by Unicode mapping."""

from __future__ import annotations

import csv
import sys
from collections import Counter
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont

from bunsen_gothic.gothic_quality import components, render, soft_iou
from bunsen_gothic.proof_metrics import losses
from noto_parts import check

from .supplements import ADMIN, identities

# Reuse the reviewed IDs. No dependency on the optional Fit-Gap site.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gj_cursive import RECORDED, VISUAL


def sample(label):
    value = int(label[2:])
    if value in RECORDED:
        return "recorded"
    if value in VISUAL:
        return "visual"
    return "other"


def counts(image):
    return tuple(
        int(np.count_nonzero(components(image, holes)[1] >= 10))
        for holes in (False, True)
    )


def compare_face(directory, file, style, output):
    cv2.setNumThreads(1)
    raw = ft.Face(str(directory / ADMIN))
    study = ft.Face(str(file), index=1)
    with TTFont(directory / ADMIN, lazy=True) as admin:
        ids = identities(admin)
    groups = Counter()
    results = Counter()
    with output.open("w", encoding="utf8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(
            (
                "id",
                "key",
                "sample",
                "ink_delta",
                "counter_delta",
                "ink_lost",
                "counter_lost",
                "counter_merged",
                "iou_256",
            )
        )
        for c, label in sorted(ids.items(), key=lambda item: item[1]):
            a, b = [face.get_char_index(c) for face in (raw, study)]
            check(a and b, f"Missing GJ member {label}")
            src = render(raw, a, 256, pad=64)
            dst = render(study, b, 256, pad=64)
            before = counts(src)
            after = counts(dst)
            ink, white = tuple(j - i for i, j in zip(before, after, strict=True))
            lost, opened, merged = losses(src, dst)
            kind = sample(label)
            w.writerow(
                (
                    label,
                    f"U+{c:06X}",
                    kind,
                    ink,
                    white,
                    lost,
                    opened,
                    merged,
                    f"{soft_iou(src, dst):.6f}",
                )
            )
            groups[kind] += 1
            for key, flag in {
                "shape_counts_changed": ink or white,
                "ink_warning": lost,
                "counter_warning": opened or merged,
                "both_warnings": lost and (opened or merged),
                "either_warning": lost or opened or merged,
                "sample_counts_changed": kind != "other" and (ink or white),
                "sample_either_warning": kind != "other" and (lost or opened or merged),
            }.items():
                results[key] += int(bool(flag))
    check(
        groups == {"recorded": 7, "visual": 154, "other": 9259},
        "GJ review population changed",
    )
    check(
        not results["sample_counts_changed"] and not results["sample_either_warning"],
        f"Cursive regression in {style}",
    )
    return {"counts": dict(groups), "size": 256, **results}
