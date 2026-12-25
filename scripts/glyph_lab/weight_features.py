"""Features from the original GJ reference and two Bunsen CFF renderings.

The model gets the photometric effect of a possible change, not the quality
reports, character identities or style-specific topology labels. Evaluate a
complete glyph before selecting changed pixels to include context effects.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from fidelity import Master
from highres import ACGJM
from metrics import iou, save_json
from outline import compile_otf
from prepare import RECORDED, ROOT, VISUAL, digest
from scale_data import teach
from terminal_data import source
from weight_peers import population, selection, settings
from weight_trials import GROUP, replace, toggle

SCALES = (128, 256)
LIMIT = 160
TILE = 32
EXE = ROOT / "target/release/examples/glyph_lab_otf"
PARTS = ("peer", "gj")


def config(root, part):
    return {
        "part": part,
        "base": settings(root),
        "compiler": digest(EXE),
        "sizes": list(SCALES),
        "limit": LIMIT,
        "version": 1,
    }


def candidates(root, part):
    if part == "peer":
        return population(root), {}
    rows, lines, deps, _ = source(root, part)
    return [
        {"id": r["id"], "kage": line, "partition": "gj"}
        for r, line in zip(rows, lines, strict=True)
        if int(r["id"][2:]) not in RECORDED | VISUAL
    ], deps


def changes(r):
    if r["partition"] == "gj":
        return [i for i, p in enumerate(r["kage"].split("$")) if toggle(p) is not None]
    return selection(r)


def local(ref, before, after):
    if ref.shape != before.shape or ref.shape != after.shape or ref.ndim != 2:
        raise ValueError("unaligned image triplet")
    u, v = np.nonzero(before != after)
    x, y, z = (p[u, v].astype(np.float32) / 255.0 for p in (ref, before, after))
    d = z - y
    w = np.abs(d)
    n = float(w.sum())
    w /= max(n, 1.0e-6)
    # Unlike a bounding rectangle, this statistic ignores unchanged strokes
    # but includes every small change caused by a neighbouring ornament.
    gain = np.abs(x - y) - np.abs(x - z)
    base = [
        iou(ref, after) - iou(ref, before),
        n,
        float(np.sum(d)),
        len(u),
        float(np.sum(gain) / max(n, 1.0e-6)),
        float(np.sum(np.sign(gain) * w)),
    ]
    for a in (x, y, z, x - y, x - z, w, np.sign(d) * (x - y)):
        avg = np.sum(a * w)
        base.extend((float(avg), float(np.sum(w * (a - avg) ** 2))))
    for level in (0.20, 0.40, 0.50, 0.65, 0.80):
        original = (x >= level) != (y >= level)
        edited = (x >= level) != (z >= level)
        base.extend(
            (
                int(original.sum()),
                int(edited.sum()),
                int((original & ~edited).sum()),
                int((edited & ~original).sum()),
                float(w[original].sum() - w[edited].sum()),
            )
        )
    # Probe the near and far sides of the changed band. Supply directional
    # correlations without absolute x/y coordinates or glyph identifiers.
    for radius in (1, 2, 4):
        for du, dv in ((0, radius), (radius, 0)):
            a0 = (u - du).clip(0, len(ref) - 1)
            b0 = (v - dv).clip(0, len(ref) - 1)
            a1 = (u + du).clip(0, len(ref) - 1)
            b1 = (v + dv).clip(0, len(ref) - 1)
            for p in (ref, before):
                left = p[a0, b0].astype(np.float32) / 255.0
                right = p[a1, b1].astype(np.float32) / 255.0
                base.extend(
                    (
                        float(w @ np.minimum(left, right)),
                        float(w @ np.maximum(left, right)),
                    )
                )
    return base


def block(records, deps):
    names = [r["id"] for r in records]
    lines = [r["kage"] for r in records]
    teacher = Master(ACGJM, records)
    ref = {s: teach(teacher, s) for s in SCALES}
    old, _, outer = compile_otf(
        {"glyphs": lines, "dependencies": deps, "weight": 400}, SCALES
    )
    pairs = [(i, k) for i, r in enumerate(records) for k in changes(r)]
    for j in range(0, len(pairs), LIMIT):
        examples = pairs[j : j + LIMIT]
        trial = [replace(lines[i], k) for i, k in examples]
        new, _, over = compile_otf(
            {"glyphs": trial, "dependencies": deps, "weight": 400}, SCALES
        )
        for idx, (i, k) in enumerate(examples):
            features = []
            for s in SCALES:
                features.extend(local(ref[s][i], old[s][i], new[s][idx]))
            valid = all(
                idx + 1 not in over[s] and i + 1 not in outer[s] for s in SCALES
            )
            yield names[i], k, records[i]["partition"], features, valid


def build(root, part):
    start = monotonic()
    rows, deps = candidates(root, part)
    folder = root / GROUP / "features" / part
    folder.mkdir(exist_ok=True, parents=True)
    spec = config(root, part)
    count = 0
    files = []
    for j in range(0, len(rows), TILE):
        p = folder / f"{j:05d}.npz"
        meta = p.with_suffix(".json")
        if not meta.exists():
            items = list(block(rows[j : j + TILE], deps))
            keys, index, subset, v, ok = zip(*items)
            np.savez(
                p,
                ids=keys,
                index=index,
                subset=subset,
                x=np.asarray(v, np.float32),
                ok=ok,
            )
            save_json(
                meta, {"config": spec, "start": j, "file": digest(p), "n": len(items)}
            )
        doc = read(meta)
        if doc["config"] != spec or doc["start"] != j or doc["file"] != digest(p):
            raise ValueError("changed feature shard")
        count += doc["n"]
        files.append(digest(meta))
        if not j % (TILE * 10) or j + TILE >= len(rows):
            print(part, j, len(rows), count, round(monotonic() - start, 2), flush=True)
    save_json(folder / "data.json", {"config": spec, "count": count, "files": files})


def load(root, part):
    folder = root / GROUP / "features" / part
    meta = read(folder / "data.json")
    info = config(root, part)
    rows, _ = candidates(root, part)
    fields = ("ids", "index", "subset", "x", "ok")
    result = {k: [] for k in fields}
    for j, stamp in zip(range(0, len(rows), TILE), meta["files"], strict=True):
        p = folder / f"{j:05d}.npz"
        record = p.with_suffix(".json")
        if (
            digest(record) != stamp
            or read(record)["file"] != digest(p)
            or read(record)["config"] != info
        ):
            raise ValueError("stale stroke-level features")
        with np.load(p, allow_pickle=False) as f:
            for k in fields:
                result[k].append(f[k])
    data = {k: np.concatenate(v) for k, v in result.items()}
    if (
        meta["config"] != info
        or len(data["x"]) != meta["count"]
        or not np.isfinite(data["x"]).all()
        or list(zip(data["ids"], data["index"], data["subset"], strict=True))
        != [(r["id"], k, r["partition"]) for r in rows for k in changes(r)]
    ):
        raise ValueError("incomplete or misordered features")
    return data


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("part", choices=PARTS)
    a = p.parse_args()
    build(a.root, a.part)
