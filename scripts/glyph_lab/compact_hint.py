"""Compare neutral, native-instruction, and auto-hinted grayscale rasters.

Count lost counters and changes in ink area, not subjective legibility.
Use one integer pen origin for every mode. No embedded bitmap strikes.
"""

import argparse
import ctypes
from pathlib import Path

import cv2
import freetype as ft
import numpy as np

from check_fit_render import counters
from fit_roster import PIN, SPACES, require
from pan_plan import digest, store

MODES = {
    "none": ft.FT_LOAD_NO_HINTING,
    "native": ft.FT_LOAD_NO_AUTOHINT,
    "auto": ft.FT_LOAD_FORCE_AUTOHINT | ft.FT_LOAD_TARGET_NORMAL,
    "light": ft.FT_LOAD_FORCE_AUTOHINT | ft.FT_LOAD_TARGET_LIGHT,
}
SIZES = (12, 14, 16, 20, 24, 32, 48)


def bitmap(face, gid, flags):
    face.load_glyph(gid, flags | ft.FT_LOAD_RENDER | ft.FT_LOAD_NO_BITMAP)
    b = face.glyph.bitmap
    if not b.width or not b.rows:
        return np.zeros((1, 1), np.uint8)
    require(b.pixel_mode == ft.FT_PIXEL_MODE_GRAY and b.width == b.pitch, "wrong pixel format")
    data = ctypes.string_at(b._FT_Bitmap.buffer, b.pitch * b.rows)
    return np.frombuffer(data, np.uint8).reshape(b.rows, b.width)


def measure(face, ids, size, flags):
    face.set_pixel_sizes(0, size)
    result = np.empty((len(ids), 4))
    for ix, gid in enumerate(ids):
        image = bitmap(face, gid, flags)
        area = cv2.sumElems(image)[0] / 255
        result[ix] = (
            counters(image),
            area / size**2,
            cv2.countNonZero(cv2.compare(image, 128, cv2.CMP_GE)),
            area > 0,
        )
    return result


def run(root, group, output):
    cv2.setNumThreads(1)
    index = 0 if group == "MJ" else 1
    name = ("ipamjm.ttf", "acgjm.ttf")[index]
    path = root / name
    require(digest(path) == PIN[name], "wrong original")
    src = ft.Face(str(path))
    ids = [i for i in range(1, src.num_glyphs) if i not in SPACES[index]]
    baseline = measure(src, ids, 128, MODES["none"])
    report = {
        "source": PIN[name],
        "freetype": ft.version(),
        "count": len(ids),
        "with_counters": int((baseline[:, 0] > 0).sum()),
        "rows": [],
    }
    for size in SIZES:
        for mode, flags in MODES.items():
            image = measure(src, ids, size, flags)
            changes = image[:, 0] - baseline[:, 0]
            row = dict(
                px=size,
                mode=mode,
                different=int(np.count_nonzero(changes)),
                fewer=int((changes < 0).sum()),
                more=int((changes > 0).sum()),
                error=float(np.mean(abs(changes))),
                relative_ink=float(image[:, 1].sum() / baseline[:, 1].sum()),
                blank=int((image[:, 3] == 0).sum()),
                faint=int((image[:, 2] == 0).sum()),
            )
            print(
                group,
                size,
                mode,
                row["fewer"],
                row["different"],
                row["faint"],
                round(row["relative_ink"], 4),
                flush=True,
            )
            report["rows"].append(row)
    store(output, report)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("group", choices=["MJ", "GJ"])
    p.add_argument("output", type=Path)
    run(**vars(p.parse_args()))
