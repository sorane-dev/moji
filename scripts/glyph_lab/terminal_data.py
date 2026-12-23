"""Paired terminal counterfactuals from known, independently held-out glyphs.

Only the last type of one explicit stroke is altered. Both candidates are
rebuilt in the same order regardless of the original label. The classifier
receives two possible renderings, the surrounding strokes (without this
stroke), and an external font. No source identifiers or pen labels appear
in the input images. GJ catalogue labels are proxies, not verified truth.
"""

import argparse
from collections import Counter
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from fault_audit import reference
from fidelity import Master
from highres import ACGJM, IPAMJ
from metrics import save_json
from outline import compile_otf
from prepare import CATALOG, ROOT, digest, split
from scale_data import teach

PARTS = ("train", "validation", "test", "confirm", "reserve512", "gj")
NAMES = ("uroko", "hook", "sweep")
TYPES = (2, 4, 7)
SCALES = (128, 256)
SIDE = 48
CHANNELS = 8
SEED = 33017
CAP = 4
CHUNK = 128
DATA = "pairs.raw"
# The first threshold requires one pixel equivalent of changed ink in
# the local, higher-resolution patch. Keep invisible trials in the audit.
MIN_DELTA = 255


def kind(pen):
    tokens = pen.split(":")
    k = int(tokens[0]) % 100
    required = {1: 7, 2: 9, 6: 11, 7: 11}
    if k not in required or len(tokens) != required[k]:
        return None
    a, b, c, d = map(float, (tokens[3], tokens[4], tokens[-2], tokens[-1]))
    dx, dy = c - a, d - b
    if k == 1 and dx > 15 and abs(dy) < dx * 0.15:
        mode = 0
    elif k in (1, 2, 6) and dy > 20 and abs(dx) < dy * 0.35:
        mode = 1
    elif k in (2, 6, 7) and dy > 10 and dx < -10:
        mode = 2
    else:
        return None
    end = int(tokens[2])
    if end not in (0, TYPES[mode]):
        return None
    return mode, int(end != 0), c, d, dx, dy


def alternatives(program, index):
    pens = program.split("$")
    if len(pens) < 2 or not 0 <= index < len(pens):
        raise ValueError("need one stroke with context")
    variant = kind(pens[index])
    if variant is None:
        raise ValueError("non-terminal intervention")
    tokens = pens[index].split(":")
    choices = []
    for flag in (0, TYPES[variant[0]]):
        change = tokens.copy()
        change[2] = str(flag)
        choices.append("$".join([*pens[:index], ":".join(change), *pens[index + 1 :]]))
    choices.append("$".join(pens[:index] + pens[index + 1 :]))
    return choices


def select(programs, train):
    rng = np.random.default_rng(SEED)
    records = []
    for i, program in enumerate(programs):
        strokes = program.split("$")
        if len(strokes) < 2:
            continue
        choices = []
        for j, p in enumerate(strokes):
            info = kind(p)
            if info is not None:
                choices.append((i, j, *info))
        if train and len(choices) > CAP:
            # Stratify by operation but never use the label to sample.
            counts = Counter(x[2] for x in choices)
            score = rng.exponential(size=len(choices)) * [counts[x[2]] for x in choices]
            choices = [choices[j] for j in sorted(np.argsort(score)[:CAP])]
        records.extend(choices)
    return np.asarray(records, np.float64).reshape(-1, 8)


def crop(tiles, x, y):
    n, s, t = tiles.shape
    if (
        s != t
        or s not in SCALES
        or not n
        or tiles.dtype != np.uint8
        or len(x) != n
        or len(y) != n
    ):
        raise ValueError("incorrect endpoint tiles")
    u = np.arange(SIDE) - SIDE // 2
    yy = np.rint(y[:, None] * s / 200).astype(int) + u
    xx = np.rint(x[:, None] * s / 200).astype(int) + u
    valid = ((yy >= 0) & (yy < s))[:, :, None] & ((xx >= 0) & (xx < s))[:, None, :]
    return np.where(
        valid,
        tiles[
            np.arange(n)[:, None, None],
            yy.clip(0, s - 1)[:, :, None],
            xx.clip(0, s - 1)[:, None, :],
        ],
        np.uint8(0),
    )


def source(root, part):
    if part == "peer":
        from peer_data import load

        rows = load(root)
        return rows, [r["kage"] for r in rows], {}, ACGJM
    file = root / part / "manifest.json"
    meta = read(file)
    rows = meta["rows"]
    if part == "gj":
        labels, deps = reference(root)
        programs = [labels[r["id"]]["kage"] for r in rows]
        font = ACGJM
        path = CATALOG
    else:
        font = IPAMJ
        path = root / f"{part}.json"
        raw = read(path)
        expected = part if part in ("train", "validation") else "test"
        if [r["id"] for r in rows] != [r["id"] for r in raw] or any(
            split(r["radical"]) != expected for r in raw
        ):
            raise ValueError("unexpected master split")
        programs = [r["kage"] for r in raw]
        deps = {}
    if (
        meta["sources"][str(path)] != digest(path)
        or digest(font) != meta["sources"][str(font)]
    ):
        raise ValueError("source mismatch")
    return rows, programs, deps, font


def params(root, part):
    return {
        "part": part,
        "source": digest(root / part / "manifest.json"),
        "seed": SEED,
        "train_cap": CAP,
        "sides": list(SCALES),
        "width": SIDE,
        "channels": CHANNELS,
        "operators": list(NAMES),
        "flags": list(TYPES),
        "visibility": MIN_DELTA,
        "renderer": digest(ROOT / "target/release/examples/glyph_lab_otf"),
    }


def render(programs, deps, guides, rows):
    n = len(rows)
    ids = rows[:, 0].astype(int)
    x, y = rows[:, 4], rows[:, 5]
    glyphs = [p for i, j, *_ in rows for p in alternatives(programs[int(i)], int(j))]
    out, _, over = compile_otf(
        {"glyphs": glyphs, "dependencies": deps, "weight": 400}, SCALES
    )
    valid = np.ones(n, bool)
    images = []
    for s in SCALES:
        for g in over[s]:
            valid[(g - 1) // 3] = False
        for k in range(3):
            images.append(crop(out[s][k::3], x, y))
        images.append(crop(guides[s][ids], x, y))
    tiles = np.stack(images, 1)
    diff = np.abs(tiles[:, 4].astype(np.int16) - tiles[:, 5]).sum((1, 2))
    return tiles, valid, diff


def build(root, part):
    start = monotonic()
    folder = root / "terminals" / part
    folder.mkdir(parents=True, exist_ok=True)
    if (folder / "data.json").exists():
        raise FileExistsError(folder)
    rows, programs, dependencies, font = source(root, part)
    meta = select(programs, part == "train")
    print(
        part,
        len(rows),
        "trials",
        len(meta),
        Counter((int(x[2]), int(x[3])) for x in meta),
        flush=True,
    )
    p = folder / DATA
    keep = np.empty(len(meta), bool)
    area = np.empty(len(meta), np.int64)
    ids = meta[:, 0].astype(int)
    with p.open("wb") as f:
        for start_id in range(0, len(rows), 1280):
            stop_id = min(len(rows), start_id + 1280)
            lo, hi = np.searchsorted(ids, [start_id, stop_id])
            teacher = Master(font, rows[start_id:stop_id])
            guides = {s: teach(teacher, s) for s in SCALES}
            for i in range(lo, hi, CHUNK):
                sl = slice(i, min(i + CHUNK, hi))
                block = meta[sl].copy()
                block[:, 0] -= start_id
                ink, keep[sl], area[sl] = render(
                    programs[start_id:stop_id], dependencies, guides, block
                )
                ink.tofile(f)
            print(part, stop_id, int(hi), round(monotonic() - start, 1), flush=True)
    if p.stat().st_size != len(meta) * SIDE * SIDE * CHANNELS:
        raise ValueError("incomplete patch set")
    m = folder / "rows.npz"
    np.savez(m, trials=meta, valid=keep, delta=area)
    valid = keep & (area >= MIN_DELTA)
    summary = {
        key: [
            int((valid & (meta[:, 2] == i) & (meta[:, 3] == flag)).sum())
            for flag in (0, 1)
        ]
        for i, key in enumerate(NAMES)
    }
    save_json(
        folder / "data.json",
        {
            "config": params(root, part),
            "rows": digest(m),
            "patches": digest(p),
            "n": len(meta),
            "counts": summary,
            "clipped": int((~keep).sum()),
            "faint": int((keep & ~valid).sum()),
        },
    )
    print(part, "visible", summary, flush=True)


def dataset(root, part):
    folder = root / "terminals" / part
    doc = read(folder / "data.json")
    p = folder / DATA
    m = folder / "rows.npz"
    if (
        doc["config"] != params(root, part)
        or doc["rows"] != digest(m)
        or doc["patches"] != digest(p)
    ):
        raise ValueError("different terminal challenge")
    image = np.memmap(p, np.uint8, "r", shape=(doc["n"], CHANNELS, SIDE, SIDE))
    with np.load(m, allow_pickle=False) as data:
        return (
            image,
            data["trials"],
            data["valid"] & (data["delta"] >= MIN_DELTA),
            data["delta"],
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("parts", choices=(*PARTS, "peer"), nargs="+")
    a = parser.parse_args()
    for part in a.parts:
        build(a.root, part)
