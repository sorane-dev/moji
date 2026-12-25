"""Whole-em strips for image-based localization of line endpoints.

Centre a fixed-width strip on an existing stroke's perpendicular coordinate.
Remove that stroke before drawing the neighbouring context. Neither the
longitudinal bounds nor the terminal styles enter these two image channels.
A long range strip permits restoring large truncations of the same stroke.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from fidelity import Master
from join_data import SETS
from metrics import save_json
from outline import compile_otf
from prepare import digest
from scale_data import teach
from terminal_data import params, source

EM = 200
SIDE = 256
WIDTH = 32
CAP = 3
MIN_LENGTH = 8.0
SEED = 29123
TRIAL_SEED = 503251
TRIALS = ("short", "long", "fine", "mixed")
GROUP = "extent"
CHUNK = 144
PIXEL = EM / SIDE


def experiment(part):
    name, sep, trial = part.partition("-")
    if name not in SETS or (sep and (trial not in TRIALS or name in ("train", "gj"))):
        raise ValueError("invalid strip experiment")
    return name, trial


def geometry(pen):
    v = pen.split(":")
    if len(v) != 7 or int(v[0]) % 100 != 1:
        return None
    x, y, u, w = map(float, v[3:])
    if x == u and y < w:
        axis, level, a, b = 1, x, y, w
    elif y == w and x < u:
        axis, level, a, b = 0, y, x, u
    else:
        return None
    if not 0 <= level <= EM or not 0 <= a <= b - MIN_LENGTH <= EM - MIN_LENGTH:
        return None
    return axis, level, a, b


def cases(programs, part):
    if part not in SETS:
        raise ValueError("wrong treatment")
    rng = np.random.default_rng(SEED + SETS.index(part))
    for gid, program in enumerate(programs):
        strokes = program.split("$")
        if len(strokes) < 2:
            continue
        items = [[gid, k, *g] for k, pen in enumerate(strokes) if (g := geometry(pen))]
        if part == "train" and len(items) > CAP:
            items = [
                items[k] for k in sorted(rng.choice(len(items), CAP, replace=False))
            ]
        yield from items


def replace(line, index, direction, value):
    """Move a single axial endpoint. All other coordinates are immutable."""
    pens = line.split("$")
    geo = geometry(pens[index])
    if geo is None or direction not in (0, 1) or not np.isfinite(value):
        raise ValueError("uneditable endpoint")
    axis, _level, _a, _b = geo
    t = pens[index].split(":")
    t[3 + axis + 2 * direction] = f"{value:g}"
    pen = ":".join(t)
    if geometry(pen) is None:
        raise ValueError("endpoint outside glyph or too short")
    pens[index] = pen
    return "$".join(pens)


def challenge(programs, trial):
    """Truncate or overextend one end. Re-render *all* affected contexts."""
    rng = np.random.default_rng(TRIAL_SEED + TRIALS.index(trial))
    edited = []
    keys = []
    for program in programs:
        usable = []
        pens = program.split("$")
        mode = rng.choice(TRIALS[:3]) if trial == "mixed" else trial
        lo, hi = (4, 11) if mode == "fine" else (12, 45)
        grow = mode == "long" or (mode == "fine" and rng.random() < 0.5)
        for j, pen in enumerate(pens):
            g = geometry(pen)
            if not g or len(pens) < 2:
                continue
            _axis, _level, a, b = g
            for k, p in enumerate((a, b)):
                room = (
                    (a - 4 if not k else EM - 4 - b) if grow else b - a - MIN_LENGTH - 2
                )
                if room >= lo:
                    usable.append((j, k, p, min(hi, int(room))))
        if not usable:
            edited.append(program)
            keys.append(None)
            continue
        # Integer offsets preserve the decimal part of the original coordinate.
        j, k, p, bound = usable[rng.integers(len(usable))]
        delta = int(rng.integers(lo, bound + 1)) * (1 - 2 * k) * (-1 if grow else 1)
        edited.append(replace(program, j, k, p + delta))
        keys.append([j, k, p, delta])
    return edited, keys


def population(root, part):
    original, trial = experiment(part)
    items, programs, deps, font = source(root, original)
    if trial:
        programs = challenge(programs, trial)[0]
    return items, programs, deps, font


def profiles(guide, context, axis, level):
    """Use the same spatial convention in both directions, positive to the right."""
    n = len(guide)
    if (
        any(t.dtype != np.uint8 or t.shape != (n, SIDE, SIDE) for t in (guide, context))
        or level.shape != (n,)
        or axis.shape != (n,)
        or not np.isin(axis, [0, 1]).all()
        or not np.isfinite(level).all()
    ):
        raise ValueError("misaligned extent inputs")
    index = np.arange(n)[:, None]
    band = level[:, None] / PIXEL + np.arange(WIDTH) - WIDTH / 2
    left = np.floor(band).astype(int)
    mix = (band - left).astype(np.float32)[:, :, None]

    def grab(img):
        x = np.where(axis[:, None, None] > 0, img.transpose(0, 2, 1), img)

        def read(y):
            valid = (y >= 0) & (y < SIDE)
            return x[index, y.clip(0, SIDE - 1)] * valid[:, :, None]

        return np.rint(read(left) * (1 - mix) + read(left + 1) * mix).astype(np.uint8)

    return np.stack([grab(v) for v in (guide, context)], 1)


def config(root, part):
    original, trial = experiment(part)
    extra = {"trial": trial, "seed_trial": TRIAL_SEED} if trial else {}
    return {
        **extra,
        "source": digest(root / original / "manifest.json"),
        "renderer": params(root, original)["renderer"],
        "part": part,
        "cap": CAP,
        "min_length": MIN_LENGTH,
        "shape": [2, WIDTH, SIDE],
        "seed": SEED,
    }


def prepare(root, part):
    directory = root / GROUP / part
    if (directory / "index.json").is_file():
        load(root, part)
        return
    started = monotonic()
    items, programs, deps, font = population(root, part)
    info = np.asarray(list(cases(programs, experiment(part)[0])), np.float64)
    if not len(info):
        raise ValueError("no axial strokes")
    directory.mkdir(parents=True, exist_ok=True)
    p = directory / "strips.raw"
    keep = np.ones(len(info), bool)
    # Render references by glyph only once. The learned context is always
    # compiled per omitted stroke, even for other copies of that identity.
    print(part, len(items), len(info), flush=True)
    with p.open("xb") as f:
        for j in range(0, len(info), CHUNK):
            sl = slice(j, j + CHUNK)
            gid, k, axis, level = info[sl, :4].T
            subset, order = np.unique(gid.astype(int), return_inverse=True)
            teacher = Master(font, [items[i] for i in subset])
            guide = teach(teacher, SIDE)[order]
            missing = []
            for a, b in zip(gid.astype(int), k.astype(int), strict=True):
                pens = programs[a].split("$")
                del pens[b]
                missing.append("$".join(pens))
            context, _, clip = compile_otf(
                {"weight": 400, "glyphs": missing, "dependencies": deps}, (SIDE,)
            )
            if clip[SIDE]:
                keep[j + np.asarray(clip[SIDE], int) - 1] = False
            profiles(guide, context[SIDE], axis, level).tofile(f)
            if j % (CHUNK * 20) == 0 or j + len(gid) == len(info):
                print(
                    part,
                    j + len(gid),
                    len(info),
                    round(monotonic() - started, 2),
                    flush=True,
                )
    data = directory / "records.npz"
    np.savez_compressed(data, info=info, keep=keep)
    save_json(
        directory / "index.json",
        {
            "config": config(root, part),
            "images": digest(p),
            "records": digest(data),
            "ids": [v["id"] for v in items],
            "n": len(info),
        },
    )


def load(root, part):
    folder = root / GROUP / part
    record = read(folder / "index.json")
    path = folder / "strips.raw"
    table = folder / "records.npz"
    if (
        record["config"] != config(root, part)
        or digest(table) != record["records"]
        or digest(path) != record["images"]
    ):
        raise ValueError("inconsistent endpoint observations")
    with np.load(table, allow_pickle=False) as data:
        info, valid = data["info"], data["keep"]
    n = record["n"]
    if info.shape != (n, 6) or valid.shape != (n,) or valid.dtype != bool:
        raise ValueError("invalid endpoint supervision")
    images = np.memmap(path, np.uint8, "r", shape=(n, 2, WIDTH, SIDE))
    return images, info, valid, record["ids"]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("parts", nargs="+")
    a = p.parse_args()
    for part in a.parts:
        prepare(a.root, part)
        load(a.root, part)
