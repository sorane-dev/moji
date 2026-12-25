"""Learn point motion from the same raster sampling grid as the full edition.

Use independent teachers by family. Evaluation characters and their radicals
are excluded. Only the teacher reads the reference VF's contours.
"""

import argparse
from functools import lru_cache
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from motion_data import SOURCE, WIDTH, curves, features
from motion_project import OFFSET, RIDGE, STEPS, projected
from motion_study import canonical
from motion_teacher import LICENSE_SHA, SPAN, checked, pack
from outline import set_origin
from pan_plan import digest
from pan_trace import compile_faces, photo
from prepare import render

SANS_SHA = "ab2728702f90d2ae900309f299dc3c2b075010888a1a8a67fbd5b4c6aff713a0"
SANS_BASE = "68a3fc98800b2a27b371f2fb79991daf3633bd89309d4ffaa6946fd587f375b5"
FAMILIES = {"Mincho": b"Noto Serif CJK JP", "Gothic": b"Noto Sans CJK JP"}


def variable(root, style):
    if style == "Mincho":
        return root.parent / "lab2/motion/teacher/NotoSerifCJKjp-VF.otf"
    file = root / "pan/sources/sans/NotoSansCJKjp-VF.otf"
    if digest(file) != SANS_SHA or digest(file.parent / "LICENSE") != LICENSE_SHA:
        raise ValueError("unexpected Noto Sans version")
    return file


@lru_cache(None)
def faces(vf, style):
    cv2.setNumThreads(1)
    result = {}
    for w in (300, 400, 500, 600, 700):
        f = ft.Face(str(vf))
        if f.family_name != FAMILIES[style] or f.units_per_EM != 1000:
            raise ValueError("unknown variable teacher")
        f.set_var_design_coords([w])
        if f.get_var_design_coords() != (float(w),):
            raise ValueError("unsupported weight")
        result[w] = f
    return result


def pictures(f, codes, size):
    paths = []
    ready = []
    for cp in codes:
        j = f.get_char_index(cp)
        if not j:
            continue
        try:
            path = photo(f, j, size)
        except ft.FT_Exception as e:
            if e.errcode != 98:
                raise
            continue
        paths.append(path)
        ready.append(cp)
    if not paths:
        return None, {}
    face, gids = compile_faces(paths, size)
    return face, dict(zip(ready, gids, strict=True))


def group(task):
    vf, style, codes, size = task
    fs = faces(vf, style)
    f, gids = pictures(fs[400], codes, size)
    counts = []
    xs = []
    ys = []
    for cp in codes:
        if cp not in gids:
            counts.append(0)
            continue
        j = gids[cp]
        loops = canonical(curves(f, j))
        try:
            data = projected(loops, fs, cp)
        except ValueError:
            # Some CFF2 masters collapse a zero-length segment. They cannot
            # supply a consistent motion label at the selected coordinates.
            data = None
        if data is None:
            counts.append(0)
            continue
        p, g, delta, cost = data
        valid = np.max(abs(delta), axis=-1) <= 120.0
        take = (np.min(cost, axis=1) < 31) & (np.max(cost, axis=1) < 89) & valid.any(1)
        if not take.any():
            counts.append(0)
            continue
        set_origin(f, SOURCE)
        ink = render(f, j, SOURCE, [])
        mask = np.where(valid[:, :, None], 128 + np.rint(delta), 0).astype(np.uint8)
        x = features(ink, p[take], g[take])
        xs.append(x)
        ys.append(mask[take].reshape(len(x), 6))
        counts.append(len(x))
    if not xs:
        return counts, np.empty((0, WIDTH), np.uint8), np.empty((0, 6), np.uint8)
    return counts, np.vstack(xs), np.vstack(ys)


def run(root, style, limit, workers):
    source = root.parent / "lab2"
    rows, training, _ = checked(source, limit)
    vf = variable(root, style)
    size = 2048 if style == "Mincho" else 2000
    tasks = [
        (vf, style, [q["codepoint"] for q in rows[i : i + SPAN]], size) for i in range(0, len(rows), SPAN)
    ]
    config = dict(via="projected", spacing=STEPS, ridge=RIDGE, offset=OFFSET, pixels=size, style=style)
    folder = root / "pan" / f"training-{style}-{len(rows)}"
    pack(folder, training, len(rows), tasks, group, config, workers, teacher_sha=digest(vf))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("style", choices=FAMILIES)
    p.add_argument("--limit", type=int, default=16384)
    p.add_argument("--workers", type=int, default=1)
    run(**vars(p.parse_args()))
