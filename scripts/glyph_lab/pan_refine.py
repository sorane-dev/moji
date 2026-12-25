"""KAGE-to-Mincho transfer study. All training inputs are OFL.

One matched ideograph per KAGE and Noto GID. Hold out entire radical
families. The outputs are measurements, never edits to the study fonts.
"""

import argparse
import random
from collections import defaultdict
from pathlib import Path

import cv2
import freetype as ft
import numpy as np
from outline import set_origin
from pan_open import CANDIDATE, verified
from pan_open_extra import effective
from pan_package import check_policy
from pan_plan import digest, read, store
from pan_teacher import faces
from prepare import render, split

RADICALS = "280e832caad96d4940dcdf76196bc99b8aff1a3f06bcd464d4cc7b09d9abfede"
SIZES = {"train": 12288, "validation": 1024, "test": 1280}
SIDE = 128


def select(root, radicals):
    if digest(radicals) != RADICALS:
        raise ValueError("unexpected radical table")
    lookup = {
        int(line.split()[0], 16): int(line.split()[1]) for line in radicals.read_text().splitlines() if line
    }
    plan = root / "pan/plan-MJ.json"
    spec = read(plan)
    if check_policy(spec, digest(plan)) != CANDIDATE:
        raise ValueError("unrecognized mapping")
    data = effective(root, spec, ["separated"])
    out = defaultdict(list)
    for row in data:
        if row["source"] != "serif":
            continue
        bases = {q[0] for q in row["codes"]}
        if len(bases) != 1 or not any(len(q) == 1 for q in row["codes"]):
            continue
        (cp,) = bases
        if cp not in lookup or not (
            0x3400 <= cp < 0x4DC0 or 0x4E00 <= cp < 0xA000 or 0x20000 <= cp < 0x33480
        ):
            continue
        rad = lookup[cp]
        out[split(rad)].append(dict(cp=cp, radical=rad, gid=row["gid"], noto=row["ref"]))
    all_rows = [x for rows in out.values() for x in rows]
    if any(len({r[k] for r in all_rows}) != len(all_rows) for k in ("gid", "noto", "cp")):
        raise ValueError("non-unique match")
    print("available", {k: len(v) for k, v in out.items()}, flush=True)
    return out


def capture(root, radicals, out):
    cv2.setNumThreads(1)
    selected = select(root, radicals)
    files = verified(root, CANDIDATE)
    old = ft.Face(str(files["release"]), index=0)
    teacher = faces(files["serif"], "Mincho")[400]
    for f in (old, teacher):
        set_origin(f, SIDE)
    for part, n in SIZES.items():
        candidates = selected[part]
        random.Random(195131).shuffle(candidates)
        path = out / part
        path.mkdir(parents=True, exist_ok=True)
        src = path / "src.raw"
        dst = path / "dst.raw"
        rows = []
        with src.open("wb") as a, dst.open("wb") as b:
            for r in candidates:
                overflow = []
                x = render(old, r["gid"], SIDE, overflow)
                y = render(teacher, r["noto"], SIDE, overflow)
                if overflow or min(x.max(), y.max()) < 192:
                    continue
                rows.append(r)
                a.write(x.tobytes())
                b.write(y.tobytes())
                if len(rows) == n:
                    break
        if len(rows) != n:
            raise ValueError(f"{part} only {len(rows)} clean pairs")
        manifest = dict(
            source=digest(files["release"]),
            target=digest(files["serif"]),
            radicals=RADICALS,
            plan=digest(root / "pan/plan-MJ.json"),
            side=SIDE,
            records=rows,
            src=digest(src),
            dst=digest(dst),
        )
        store(path / "pairs.json", manifest)
        print(part, n, len({r["radical"] for r in rows}), flush=True)


def data(path, names=("src", "dst")):
    meta = read(path / "pairs.json")
    rows = meta["records"]
    size = (len(rows), meta["side"], meta["side"])
    if (
        len(rows) != SIZES[path.name]
        or meta["side"] != SIDE
        or any(split(r["radical"]) != path.name for r in rows)
    ):
        raise ValueError("invalid holdout")
    arrays = []
    for name in names:
        src = path / (name + ".raw")
        expected = meta.get(name) or read(src.with_suffix(".json"))["sha"]
        if digest(src) != expected or src.stat().st_size != np.prod(size):
            raise ValueError("stale masks")
        arrays.append(np.memmap(src, mode="r", dtype=np.uint8, shape=size))
    return rows, *arrays


def coordinate_grid():
    y, x = np.indices((SIDE, SIDE), dtype=np.float32)
    return np.dstack((x, y))


def register(x, y, grid):
    # Smooth changes in the layout of the Noto teacher. Do not transfer
    # a possibly wrong radical across a wide gap. This target is used
    # during training only. Raw KAGE is always the single model input.
    def guide(z):
        b = np.minimum(1, cv2.GaussianBlur(z.astype(np.float32) / 255, (0, 0), 1.1) * 1.45)
        return np.rint(b * 255).astype(np.uint8)

    delta = cv2.calcOpticalFlowFarneback(guide(x), guide(y), None, 0.5, 3, 15, 4, 5, 1.25, 0)
    delta = cv2.GaussianBlur(delta, (0, 0), 1.65)
    mag = np.linalg.norm(delta, axis=2, keepdims=True)
    delta *= np.minimum(1, 5.5 / np.maximum(0.01, mag))
    return cv2.remap(y, grid + delta, None, cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT)


def aligned(out):
    cv2.setNumThreads(1)
    path = out / "train"
    rows, x, y = data(path)
    grid = coordinate_grid()
    target = path / "registered.raw"
    with target.open("wb") as f:
        for i, (a, b) in enumerate(zip(x, y, strict=True), 1):
            f.write(register(a, b, grid).tobytes())
            if i % 2048 == 0:
                print(i, len(rows), flush=True)
    store(
        target.with_suffix(".json"),
        dict(
            pairs=digest(path / "pairs.json"), sha=digest(target), open_cv=cv2.__version__, rows=len(rows)
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="mode", required=True)
    a = sub.add_parser("capture")
    for key in ("root", "radicals", "out"):
        a.add_argument(key, type=Path)
    a = sub.add_parser("register")
    a.add_argument("out", type=Path)
    args = vars(p.parse_args())
    {"capture": capture, "register": aligned}[args.pop("mode")](**args)
