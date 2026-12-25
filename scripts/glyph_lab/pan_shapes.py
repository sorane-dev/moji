"""Store checked cubic contours from high-resolution raster input in GID order.

Compile the proposed curves and reopen them before accepting a trace. Retain
a per-glyph provenance record. Blank and unmapped glyphs cannot be confused.
"""

import argparse
import gzip
import json
from collections import Counter
from pathlib import Path
from time import monotonic

import freetype as ft
import numpy as np
from motion_data import curves
from motion_geometry import UPEM, ContourSet
from outline_health import valid
from pan_plan import FILES, GROUPS, digest, read, sources
from pan_trace import TRACER, compile_faces, photo

WIDTH = 192
TRIALS = (
    (2048, 0.6, 0.15, 128),
    (3072, 0.72, 0.22, 128),
    (1536, 0.88, 0.35, 128),
    (4096, 0.65, 0.15, 128),
    (2048, 0.5, 0.12, 135),
    (1600, 0.95, 0.35, 121),
    (1024, 0.76, 0.22, 128),
    (2048, 0.35, 0.06, 145),
    (1536, 0.45, 0.11, 185),
    (768, 0.8, 0.25, 164),
)


def pack(loops):
    return [
        [t.tolist(), np.rint((p - [0.0, 880.0]) * [UPEM / 1000.0, -UPEM / 1000.0]).astype(int).tolist()]
        for t, p in loops
    ]


def unpack(data):
    return [
        (
            np.array(t, np.uint8),
            np.array(xy, dtype=np.float64) * [1000.0 / UPEM, -1000.0 / UPEM] + [0.0, 880.0],
        )
        for t, xy in data
    ]


def chunk_write(file, meta, rows):
    tmp = file.with_suffix(".tmp")
    b = json.dumps(dict(config=meta, rows=rows), separators=(",", ":"), allow_nan=False).encode()
    tmp.write_bytes(gzip.compress(b, compresslevel=2, mtime=0))
    tmp.replace(file)


def chunk_read(file):
    return json.loads(gzip.decompress(file.read_bytes()))


def drawing(loops):
    item = ContourSet.read(loops)
    if not all(valid(item.health(item.base, n)) for n in (32, 96)):
        return None
    if np.max(np.abs(item.base)) > 32760:
        return None
    return pack(loops)


def trace_group(pending, inputs, trial):
    size, alpha, opt, cut = trial
    items = []
    for row in pending:
        face = inputs[row["source"]]
        try:
            path = photo(face, row["ref"], size, alpha=alpha, tolerance=opt, cut=cut)
        except ft.FT_Exception as e:
            # FreeType may run out of raster cells for a particularly dense
            # character. Retry that character on a smaller observation grid.
            if e.errcode != 98:
                raise
            continue
        except ValueError as e:
            if str(e) not in ("empty or unsupported bitmap", "empty image", "missing paths"):
                raise
            continue
        items.append((row, path))
    if not items:
        return
    try:
        f, gids = compile_faces([p for r, p in items], size)
    except Exception:
        if len(items) == 1:
            return
        pick = [r for r, p in items]
        k = len(pick) // 2
        yield from trace_group(pick[:k], inputs, trial)
        yield from trace_group(pick[k:], inputs, trial)
        return
    for (row, path), gid in zip(items, gids, strict=True):
        try:
            data = drawing(curves(f, gid))
        except (IndexError, ValueError):
            continue
        if data:
            yield row["gid"], data


def make(rows, inputs, style, group):
    completed = {}
    for row in rows:
        gid = row["gid"]
        # The only intentional blank glyphs have explicit assignments.
        if (row["source"] == "mj" and not row["audit"]) or (group == "GJ" and gid == 1):
            completed[gid] = dict(gid=gid, kind="space", loops=[])
        elif gid == 0:
            completed[gid] = dict(gid=gid, kind="notdef", loops=pack(curves(inputs["release"], 0)))
    plan = [
        *TRIALS,
        (900, 0.6, 0.15, 128),
        (888, 0.6, 0.15, 128),
        (625, 0.65, 0.15, 126),
        (512, 0.6, 0.15, 128),
    ]
    if group == "EX" or style == "Gothic":
        plan.insert(0, (2000, 0.6, 0.15, 128))
    for trial in plan:
        pending = [x for x in rows if x["gid"] not in completed]
        if not pending:
            break
        for gid, shape in trace_group(pending, inputs, trial):
            completed[gid] = dict(gid=gid, kind="bitmap", trace=list(trial), loops=shape)
    return [completed.get(row["gid"], dict(gid=row["gid"], kind="retry")) for row in rows]


def run(root, style, group, lane, lanes, start, stop, dest):
    if group == "GJ" and style == "Mincho":
        raise ValueError("the GJ edition uses pan_capture")
    pan = root / "pan"
    plan = pan / f"plan-{group}.json"
    spec = read(plan)
    paths = sources(root)
    path = paths[style]
    if digest(path) != FILES[style][1] or (group == "MJ" and digest(paths["mj"]) != FILES["mj"][1]):
        raise ValueError("changed sources")
    idx = spec["index"]
    folder = pan / (dest or style) / group / "regular"
    folder.mkdir(parents=True, exist_ok=True)
    fonts = {"release": ft.Face(str(path), index=idx)}
    if style == "Mincho" and group == "MJ":
        fonts["mj"] = ft.Face(str(paths["mj"]))
    cfg = dict(
        face=group,
        style=style,
        plan=digest(plan),
        compiler=digest(TRACER),
        width=WIDTH,
        recipe=1,
        options=list(map(list, TRIALS)),
    )
    if style == "Gothic":
        from pan_targets import noto, targets

        direct = targets(root, group)
        fonts["sans"] = ft.Face(str(noto(root)))
        cfg["target"] = digest(pan / "gothic-targets.json")
    entries = spec["rows"]
    began = monotonic()
    total = Counter()
    for j in range(start + lane * WIDTH, min(stop, len(entries)), WIDTH * lanes):
        file = folder / f"{j:05}.json.gz"
        rows = entries[j : j + WIDTH]
        made = None
        if file.exists():
            doc = chunk_read(file)
            if doc["config"] != cfg:
                raise ValueError("different tracing parameters")
            made = doc["rows"]
        if made is None or any(x["kind"] == "retry" for x in made):
            if style == "Gothic":
                rows = [
                    dict(x, source="sans", ref=direct[x["gid"]])
                    if x["gid"] in direct
                    else dict(x, source="release", ref=x["gid"])
                    if x["audit"] or x["source"] != "mj"
                    else x
                    for x in rows
                ]
            made = make(rows, fonts, style, group)
            if style == "Gothic":
                for x in made:
                    if x["gid"] in direct and x["kind"] == "bitmap":
                        x["kind"] = "sans"
            if [x["gid"] for x in made] != [x["gid"] for x in rows]:
                raise ValueError("lost a glyph")
            chunk_write(file, cfg, made)
        total.update(x["kind"] for x in made)
        print(style, group, lane, j, dict(total), "seconds", round(monotonic() - began, 1), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("style", choices=["Mincho", "Gothic"])
    p.add_argument("group", choices=GROUPS)
    p.add_argument("--lane", type=int, default=0)
    p.add_argument("--lanes", type=int, default=1)
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--stop", type=int, default=65536)
    p.add_argument("--dest")
    a = p.parse_args()
    if not 0 <= a.lane < a.lanes or a.start % WIDTH:
        p.error("invalid lane or slice")
    run(**vars(a))
