"""Prepare the independent teaching targets for the native path decoder.

A span runs from one knot to the next. A knot can be a signed turn, a
smooth subdivision of a broad bend, or a seam. The predictor sees local
shape and context, the continuous proposal, and a practice-derived span
description. It does not see the identifiers or contours of the answers.
"""

import json
from pathlib import Path
from argparse import ArgumentParser
import numpy as np
from sources import ROOT, hash_of
from tip_edge_adapt import coaching
from tip_edge_model import restore, predict
from tip_edge_read import details, read
from tip_exchange import DEV, KNOWN
from tip_joint_fit import fit, project
from tip_matrix import Matrix
from tip_priors import ANGLE
from tip_serif import decode
from tip_wide import FONTS

SPANS = 7
WIDTH = 18


def rails(p, f, rule):
    """Undeformed locations and per-span evidence, in drawing order."""
    xy = project(p, f, rule)
    n, t = xy.shape[:2]
    e = t + 1
    out = np.zeros((n, SPANS, WIDTH), np.float32)
    q = out[:, :e]
    q[:, :t, 2:4] = xy
    q[:, t, 3] = -f[:, 3] * 0.5
    q[:, 0, 1] = f[:, 3] * 0.5
    q[:, 1:, :2] = xy
    q[:, :, 4:6] = rule["rotation"]
    q[:, :, 6:8] = rule["lengths"]
    q[:, :, 8] = rule["lines"]
    q[:, 0, 9] = 1
    q[:, t, 10] = 1
    q[:, :t, 11] = rule["signs"]
    q[:, :, 12] = 1
    q[:, :t, 13] = rule["side"]
    q[:, :t, 14:16] = rule["dev"]
    q[:, :, 16:18] = rule["mu"][:2] / [0.42, 0.5]
    return out


def marks(root, name):
    file = root / "nibs/edges" / (name + ".npz")
    record = json.loads(file.with_suffix(".json").read_text())
    src = root / "nibs" / ("dev" if name in DEV else "data") / (name + ".npz")
    if hash_of(file) != record["sha"] or hash_of(src) != record["input"]:
        raise ValueError("different native labels")
    with np.load(file) as z:
        idx = z["idx"]
        joints = z["joint"]
    valid = np.abs(joints[:, -1]) >= ANGLE
    pos = np.r_[0, valid.cumsum()][idx]
    return pos, joints[valid], record["sha"]


def observed(source, d, sel, rule):
    # The terminal program may legitimately differ, e.g. a rounded variant.
    # Supervise all rows with continuous loss; supervise signed events only
    # when the native order and signs agree with the practice programme.
    out = np.zeros((len(sel), SPANS, 8), np.float32)
    if source is None:
        return out
    index, joints, _ = source
    refs = d["tags"][sel, 5]
    events = np.flatnonzero(rule["signs"] != 0)
    signs = rule["signs"][events]
    ids = np.flatnonzero(index[refs + 1] - index[refs] == len(events))
    turns = joints[index[refs[ids], None] + np.arange(len(events))]
    same = np.all(np.sign(turns[:, :, -1]) == signs, 1)
    rows = ids[same]
    out[rows[:, None], events] = turns[same]
    return out


def prepare(root, name, m, reader, folder):
    base = root / "nibs/edge"
    d = read(base, name)
    sheet = read(base, name + "-control")
    offset = coaching(root, m, name, reader)
    code = predict(reader, m, d, sheet) + offset[d["kind"]]
    f = d["f"]
    p = decode(m, code, f)
    field = np.column_stack([d["x"], code, details(p, f)])
    native = marks(root, name) if name in KNOWN + DEV else None
    keys = []
    inputs = []
    answers = []
    stats = []
    for k in range(4):
        rule = fit(root, name, k, sheet)
        if rule is None:
            stats.append(None)
            continue
        take = np.flatnonzero(d["kind"] == k)
        if not len(take):
            stats.append(None)
            continue
        route = rails(p[take], f[take], rule)
        answer = observed(native, d, take, rule)
        keys.append(take)
        inputs.append(route)
        answers.append(answer)
        stats.append(
            [rule["signature"], len(take), int(np.count_nonzero(np.any(answer[:, :, -1], axis=1)))]
        )
    print(name, stats, flush=True)
    archive = folder / (name + ".npz")
    record = {
        "examples": stats,
        "name": name,
        "labels": native[-1] if native is not None else None,
        "raw": hash_of(base / (name + ".npz")),
        "control": hash_of(base / (name + "-control.npz")),
        "sample": hash_of(base / "panel" / (name + ".json")),
    }
    if keys:
        ordered = np.concatenate(keys)
        split = d.get("split", np.full(len(p), 2))
        np.savez(
            archive,
            ids=ordered,
            split=split[ordered],
            kind=d["kind"][ordered],
            field=field[ordered].astype(np.float32),
            rail=np.concatenate(inputs),
            target=np.concatenate(answers),
        )
        record["sha"] = hash_of(archive)
    archive.with_suffix(".json").write_text(json.dumps(record, allow_nan=False, indent=1) + "\n")


def run(o):
    m = Matrix(o.root)
    base = o.root / "nibs/edge"
    folder = base / "rails" / o.reader
    folder.mkdir(parents=True, exist_ok=True)
    reader = restore(base / o.reader, m)
    for name in o.faces or [*KNOWN, *DEV, *[v[0] for v in FONTS[:4]]]:
        prepare(o.root, name, m, reader, folder)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--reader", default="glance")
    p.add_argument("--faces", nargs="+")
    run(p.parse_args())
