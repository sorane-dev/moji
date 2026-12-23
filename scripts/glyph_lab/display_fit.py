"""Check large CFF renders without feeding in any high-resolution references.

Small slopes on a nearly horizontal long edge can trigger FreeType's raster
overflow. Try exact horizontals, then restrict any new small-size change to
a local correction. Verify the entire result at both scales before export.
"""

import io
import json
import subprocess

import freetype as ft
import numpy as np
from cross_size import GRID
from outline import set_origin
from outline_lattice import coords, string
from polish import likeness
from precision import LIMIT, SIZE, measure, pieces, sites, solve
from prepare import ROOT

LARGE = (768, 960, 1024, 1152, 1280, 1440, 1536, 1600, 1792, 1920, 2000, 2047, 2048)
MAX_CHANGE = 0.00018
LENGTH = 24
HEIGHT = 8
STEPS = (28.0, 12.0, 6.0, 2.5)
MAX_ATTEMPTS = 8


def scan(font, n, sizes=LARGE, *, early=False):
    if n < 1 or not sizes or any(k < 1 for k in sizes):
        raise ValueError("empty raster test")
    face = ft.Face(font)
    gids = [face.get_char_index(0xF0000 + i) for i in range(n)]
    if not all(gids) or len(set(gids)) != n:
        raise ValueError("invalid test font")
    result = {}
    for s in sizes:
        set_origin(face, s)
        face.set_pixel_sizes(0, s)
        for j, gid in enumerate(gids):
            try:
                face.load_glyph(
                    gid,
                    ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP | ft.FT_LOAD_RENDER,
                )
                if not face.glyph.bitmap.width:
                    raise ValueError("blank display proof")
            except ft.FT_Exception as e:
                if e.errcode != 0x62:
                    raise
                result.setdefault(j, []).append(s)
                if early:
                    return result
    return result


def compiled(batch):
    if batch["side"] != SIZE or not batch["paths"]:
        raise ValueError("unexpected units")
    return io.BytesIO(
        subprocess.check_output(
            [
                ROOT / "target/release/examples/glyph_lab_otf",
                "--upem",
                str(GRID),
                "--no-simplify",
            ],
            input=json.dumps(batch).encode(),
        )
    )


def renders(path):
    return not scan(
        compiled({"side": SIZE, "paths": [path]}), 1, LARGE[::-1], early=True
    )


def flat_proposals(path):
    """Use endpoints and the nearest even coordinate on the double grid."""
    ops, u = coords(path)
    i = 0
    groups = []
    for op, k in ops:
        if op == "M":
            first = i
        else:
            keys = [i - 1, *(range(i, i + k) if k else [first])]
            dx, dy = np.ptp(u[keys], axis=0)
            if dx >= LENGTH and 0 < dy <= HEIGHT and dx >= 16 * dy:
                groups.append((dx, dy, keys))
        i += k
    ranked = sorted(groups, reverse=True)[:MAX_ATTEMPTS]
    seen = set()
    for end in (1, 2, 3, 4, 6, 8):
        for block in [ranked[:end], ranked[end - 1 : end]]:
            if not block:
                continue
            for mode in range(4):
                a = u.copy()
                for _, _, keys in block:
                    y = u[keys, 1]
                    a[keys, 1] = (
                        2 * round(np.mean(y) / 2),
                        round(np.mean(y)),
                        y[0],
                        y[-1],
                    )[mode]
                key = a.tobytes()
                if key in seen:
                    continue
                seen.add(key)
                yield string(ops, a)


def improve(path, targets, incoming, *, accepts=renders):
    masks, errors, native = measure(path, targets)
    previous = measure(incoming, targets)[2]
    floor = max(previous - LIMIT, native - MAX_CHANGE)
    best = None
    rejected = []

    def candidate(trial, origin):
        nonlocal best
        m, bad, level = measure(trial, targets)
        if level < floor:
            return
        if bad:
            if len(bad) <= 2:
                rejected.append((trial, sites(targets, m, bad)))
            return
        if best is not None and level <= best[0]:
            return
        if accepts(trial):
            best = (level, trial, origin, m)

    for k, trial in enumerate(flat_proposals(path)):
        candidate(trial, "flat")
        if best and (best[0] >= native - 1e-5 or k >= 8):
            break
    if not best:
        for trial, where in rejected[:4]:
            for span in STEPS:
                start = pieces(trial, SIZE, span, where)
                result, _ = solve(start, targets, floor, 0.20, rounds=12)
                if result:
                    candidate(result, "local")
                if best:
                    break
            if best:
                break
    if not best:
        return path, {"kind": "unresolved"}
    level, trial, kind, m = best
    return trial, {
        "kind": kind,
        "before": native,
        "after": level,
        "initial_errors": sorted(errors),
        "delta512": float(
            likeness(targets[512], m[512])[0] - likeness(targets[512], masks[512])[0]
        ),
    }


def retry(batch, incoming, fetch):
    if len(batch["paths"]) != len(incoming["paths"]) or incoming["side"] != SIZE:
        raise ValueError("changed geometry order")
    risks = scan(compiled(batch), len(batch["paths"]))
    paths = list(batch["paths"])
    events = {}
    for i, sizes in sorted(risks.items()):
        paths[i], info = improve(paths[i], fetch(i), incoming["paths"][i])
        events[i] = {"sizes": sizes, **info}
    return {"paths": paths, "side": SIZE}, events
