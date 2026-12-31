"""Build one on-demand FreeType specimen per changed glyph for the comparison page."""

from __future__ import annotations

import cv2
import freetype as ft
import numpy as np

from bunsen_gothic.gothic_quality import render
from noto_parts import check

from ..contacts.checks import offset
from ..spacing.screen import PAD

SIZES = (16, 20, 24, 25, 26, 27, 28, 32, 40)
SHIFTS = (0, 16, 32, 48)


def specimen(faces, cp):
    """Rows group sizes and y shifts. Columns group x shifts and the three faces."""
    step = max(SIZES) + 2 * PAD
    width = len(SHIFTS) * len(faces) * step
    height = len(SIZES) * len(SHIFTS) * step
    sheet = np.full((height, width), 255, dtype=np.uint8)
    for column, face in enumerate(faces):
        gid = face.get_char_index(cp)
        check(gid > 0, f"Missing pixel sample for U+{cp:X}")
        for y, dy in enumerate(SHIFTS):
            for x, dx in enumerate(SHIFTS):
                offset((face,), (dx, dy))
                left = (x * len(faces) + column) * step
                for i, size in enumerate(SIZES):
                    top = (i * len(SHIFTS) + y) * step
                    mask = render(face, gid, size, baseline=round(0.88 * size), pad=PAD)
                    side = size + 2 * PAD
                    sheet[top : top + side, left : left + side] = 255 - mask
    return sheet


def write_pixels(admin, before, after, sheets, edits, *, prefix=""):
    faces = (
        ft.Face(str(admin)),
        ft.Face(str(before), index=1),
        ft.Face(str(after), index=1),
    )
    for label, entry in edits.items():
        sheet = specimen(faces, entry["cp"])
        path = sheets / f"{prefix}{label}.png"
        check(
            cv2.imwrite(str(path), sheet, [cv2.IMWRITE_PNG_COMPRESSION, 9]),
            f"Could not write {path}",
        )
    samples = {"sizes": SIZES, "shifts": SHIFTS, "pad": PAD}
    if prefix:
        samples["prefix"] = prefix
    return samples
