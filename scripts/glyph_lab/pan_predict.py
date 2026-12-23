"""Run the local motion CNN on the actual, recompiled raster-derived contours."""

import argparse
from pathlib import Path
from time import monotonic

import cv2
import numpy as np
from motion_data import SOURCE, curves, describe, features
from motion_select import native
from motion_study import BINARY, canonical, predict
from outline import set_origin
from pan_codec import mini
from pan_plan import GROUPS, SIZES, digest
from pan_shapes import WIDTH, chunk_read, pack
from prepare import render


def describe_rows(rows):
    regular = [x for x in rows if x["kind"] not in ("space", "notdef", "approved", "retry")]
    if not regular:
        return []
    face, gids = mini([x["loops"] for x in regular])
    images = []
    for r, gid in zip(regular, gids, strict=True):
        raw = curves(face, gid)
        if pack(raw) != r["loops"]:
            raise ValueError(f"regular changed during compilation {r['gid']}")
        loops = canonical(raw)
        points, guide, _ = describe(loops)
        set_origin(face, SOURCE)
        ink = render(face, gid, SOURCE, [])
        tile = features(ink, points[::4], guide[::4])
        images.append((r["gid"], loops, loops is not raw, tile))
    return images


def infer(rows, weights, *, binary=BINARY, device="wgpu"):
    images = describe_rows(rows)
    if not images:
        return {}
    x = np.vstack([v[3] for v in images])
    y = predict(x, weights, binary=binary, device=device)
    result = {}
    offset = 0
    for gid, loops, flip, tile in images:
        v = y[offset : offset + len(tile)]
        result[gid] = (native(loops, v)[1] if flip else v).astype(np.float32)
        offset += len(tile)
    if offset != len(y):
        raise ValueError("lost points")
    return result


def write(folder, raw, weights, token):
    result = folder / (raw.name[:5] + ".npz")
    version = digest(raw)
    if result.exists():
        with np.load(result, allow_pickle=False) as data:
            if str(data["source"]) != version or str(data["model"]) != token:
                raise ValueError("mismatched input to weight model")
            return len(data["gids"]), len(data["motion"])
    records = chunk_read(raw)["rows"]
    estimates = infer(records, weights)
    lengths = [len(x) for x in estimates.values()]
    vectors = np.vstack(list(estimates.values())) if lengths else np.empty((0, 3, 2), np.float32)
    tmp = result.with_suffix(".tmp")
    with tmp.open("wb") as stream:
        np.savez(
            stream,
            source=version,
            model=token,
            binary=digest(BINARY),
            gids=np.array(list(estimates), np.uint32),
            lengths=np.array(lengths, np.uint32),
            motion=vectors,
        )
    tmp.replace(result)
    return len(estimates), len(vectors)


def load(path, source):
    with np.load(path, allow_pickle=False) as f:
        if str(f["source"]) != digest(source):
            raise ValueError("changed shape")
        blocks = np.split(f["motion"], np.cumsum(f["lengths"])[:-1]) if len(f["gids"]) else []
        return dict(zip(f["gids"].tolist(), blocks, strict=True)), str(f["model"])


def run(root, style, group, checkpoint, start, stop, available):
    cv2.setNumThreads(1)
    directory = root / "pan" / style / group
    out = directory / "prediction"
    out.mkdir(exist_ok=True, parents=True)
    sha = digest(checkpoint)
    n = points = missing = 0
    t = monotonic()
    for i in range(start, min(stop, SIZES[GROUPS.index(group)]), WIDTH):
        raw = directory / "regular" / f"{i:05}.json.gz"
        if available and not raw.exists():
            missing += 1
            continue
        batch, p = write(out, raw, checkpoint, sha)
        n += batch
        points += p
        print(group, i, n, points, round(monotonic() - t, 2), flush=True)
    print("complete", style, group, n, points, "missing slices", missing, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("style", choices=("Mincho", "Gothic"))
    p.add_argument("group", choices=GROUPS)
    p.add_argument("checkpoint", type=Path)
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--stop", type=int, default=65536)
    p.add_argument("--available", action="store_true")
    run(**vars(p.parse_args()))
