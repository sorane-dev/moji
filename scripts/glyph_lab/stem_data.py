"""Measure a suspected slope from independent image cross sections.

A stem is seen through short slices perpendicular to its major axis. The
original stroke is absent from the context. The model sees neither the
proposed slope, absolute location, terminal codes nor a compiled answer.
Training samples are from MJ. Peer GJ glyphs supply real oblique controls
and a separate set of injected slopes. No one control serves both roles.
"""

import argparse
import math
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
from scipy.ndimage import map_coordinates
from terminal_data import params, source

SIDE = 256
SEED = 153121
CAP = 2
PROBES = 9
WIDTH = 64
WINDOW = 7
CHUNK = 128
STEP = 200 / SIDE
FRACTIONS = np.linspace(0.09, 0.91, PROBES)
ROOT = "stems"


def geometry(pen):
    parts = pen.split(":")
    if len(parts) != 7 or int(parts[0]) % 100 != 1:
        return None
    x, y, u, v = map(float, parts[3:])
    vertical = abs(u - x) < abs(v - y)
    if vertical:
        x, y, u, v = y, x, v, u
    length = u - x
    if length <= 0 or math.hypot(u - x, v - y) < 25:
        return None
    angle = math.degrees(math.atan2(abs(v - y), length))
    if not (2.5 <= angle <= 11 or angle == 0):
        return None
    return int(vertical), x, u, y, v


def trials(programs, part):
    if part not in SETS:
        raise ValueError("unknown source")
    rng = np.random.default_rng(SEED + SETS.index(part))
    for i, program in enumerate(programs):
        lines = program.split("$")
        if len(lines) < 2:
            continue
        items = [
            (k, *info) for k, p in enumerate(lines) if (info := geometry(p)) is not None
        ]
        tilted = [r for r in items if r[-2] != r[-1]]
        options = [r for r in items if r[-2] == r[-1]]
        # Keep naturally oblique controls distinct, so high specificity
        # cannot be obtained by recovering other strokes of the same glyph.
        if part == "gj" or tilted:
            choices = tilted
        elif len(options) <= CAP:
            choices = options
        else:
            choices = [
                options[j] for j in sorted(rng.choice(len(options), CAP, replace=False))
            ]
        for k, axis, a, b, h, z in choices:
            positive = h == z
            if positive:
                # Tilt either way, moving one endpoint or both. The origin
                # never carries the known answer at inference.
                low = max(1.3, (b - a) * math.tan(math.radians(2.55)))
                high = min(28.0, (b - a) * math.tan(math.radians(10.95)))
                delta = min(high, max(low, rng.lognormal(1.98, 0.48))) * rng.choice(
                    (-1, 1)
                )
                fraction = rng.choice((0.0, 0.25, 0.5, 0.75, 1.0))
                u = h - delta * fraction
                v = h + delta * (1 - fraction)
            else:
                u, v = h, z
            yield [i, k, axis, a, b, u, v, h, z, int(positive)]


def profiles(guides, others, info, offsets=None):
    """Two strips in a common em grid. Label columns are never accessed."""
    n = len(info)
    if (
        info.shape != (n, 7)
        or not n
        or any(
            x.shape != (n, SIDE, SIDE) or x.dtype != np.uint8 for x in (guides, others)
        )
    ):
        raise ValueError("misaligned cross sections")
    if offsets is None:
        offsets = np.zeros((n, PROBES))
    if offsets.shape != (n, PROBES):
        raise ValueError("misaligned translation")
    vertical = info[:, 2, None, None, None] > 0
    a, b, u, v = info[:, 3:7].T
    axis = a[:, None] + (b - a)[:, None] * FRACTIONS
    middle = (u + v)[:, None] / 2 + offsets
    xp = axis[:, :, None, None] / STEP - 0.5 + (np.arange(WINDOW) - WINDOW // 2)
    yp = (
        middle[:, :, None, None] / STEP
        - 0.5
        + (np.arange(WIDTH) - (WIDTH - 1) / 2)[None, None, :, None]
    )
    x = np.where(vertical, yp, xp)
    y = np.where(vertical, xp, yp)
    ids = np.broadcast_to(np.arange(n)[:, None, None, None], x.shape)
    coords = np.stack([ids, y, x])
    ink = [
        map_coordinates(
            data, coords, order=1, mode="grid-constant", cval=0, prefilter=False
        )
        for data in (guides, others)
    ]
    return np.stack(ink, 2)


def config(root, part):
    return {
        "renderer": params(root, part)["renderer"],
        "source": digest(root / part / "manifest.json"),
        "seed": SEED,
        "count": CAP,
        "scales": [SIDE],
        "fractions": FRACTIONS.tolist(),
        "shape": [PROBES, 2, WIDTH, WINDOW],
        "part": part,
    }


def prepare(root, part):
    started = monotonic()
    rows, programs, deps, font = source(root, part)
    info = np.asarray(list(trials(programs, part)), float).reshape(-1, 10)
    dest = root / ROOT / part
    dest.mkdir(parents=True, exist_ok=False)
    keep = np.ones(len(info), bool)
    data = dest / "strips.raw"
    print(part, len(info), int(info[:, -1].sum()), flush=True)
    with data.open("xb") as handle:
        for k in range(0, len(info), CHUNK):
            batch = info[k : k + CHUNK, :7]
            teacher = Master(font, [rows[int(r[0])] for r in batch])
            guide = teach(teacher, SIDE)
            omit = []
            for i, j, *_ in batch:
                lines = programs[int(i)].split("$")
                del lines[int(j)]
                omit.append("$".join(lines))
            inputs, _, over = compile_otf(
                {"glyphs": omit, "dependencies": deps, "weight": 400}, (SIDE,)
            )
            for gid in over[SIDE]:
                keep[k + gid - 1] = False
            profiles(guide, inputs[SIDE], batch).tofile(handle)
            if k % (CHUNK * 24) == 0 or k + CHUNK >= len(info):
                print(
                    part,
                    k + len(batch),
                    len(info),
                    int(keep[: k + len(batch)].sum()),
                    round(monotonic() - started, 2),
                    flush=True,
                )
    table = dest / "trials.npz"
    np.savez_compressed(table, info=info, valid=keep)
    save_json(
        dest / "data.json",
        {
            "config": config(root, part),
            "n": len(info),
            "profiles": digest(data),
            "index": digest(table),
            "ids": [r["id"] for r in rows],
        },
    )


def dataset(root, part):
    dest = root / ROOT / part
    record = read(dest / "data.json")
    if (
        record["config"] != config(root, part)
        or record["index"] != digest(dest / "trials.npz")
        or record["profiles"] != digest(dest / "strips.raw")
    ):
        raise ValueError("changed trial set")
    with np.load(dest / "trials.npz", allow_pickle=False) as f:
        info, keep = f["info"], f["valid"]
    if len(info) != record["n"] or len(info) != len(keep) or info.shape[1] != 10:
        raise ValueError("misaligned trial labels")
    raw = np.memmap(
        dest / "strips.raw",
        dtype=np.uint8,
        mode="r",
        shape=(len(info), *record["config"]["shape"]),
    )
    return raw, info, keep, record["ids"]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("parts", choices=SETS, nargs="+")
    a = p.parse_args()
    for part in a.parts:
        prepare(a.root, part)
