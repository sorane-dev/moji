"""Repair outliers separately. Never alter the locked GJ subset.

An em-wide or em-tall rule must still connect to the next cell. Pin the
coordinate on the cell boundary and solve the other direction normally.
"""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np
from motion_geometry import ASCENT, SCALE, UPEM, ContourSet, quantize
from pan_axis import GRID, check, displacements, proposals_for
from pan_plan import digest, read, store
from pan_predict import load
from pan_shapes import chunk_read, unpack


def pin(item, moves):
    xy = item.base
    low = np.minimum(xy.min(0), [0, ASCENT - UPEM])
    high = np.maximum(xy.max(0), [UPEM, ASCENT])
    lo = np.full((len(moves), 2), -UPEM)
    hi = np.full((len(moves), 2), UPEM)
    np.maximum.at(lo, item.handles, low - xy)
    np.minimum.at(hi, item.handles, high - xy)
    # Grid rules and full em bars. Do not shorten the line when going
    # lighter. Do not let it grow past the neighbour when going bolder.
    locked = (np.abs(lo) <= SCALE) | (np.abs(hi) <= SCALE)
    lo[locked] = hi[locked] = 0
    return np.clip(moves, lo[:, None, :], hi[:, None, :])


def adjust(row, motion, *, steps=48, grid=GRID):
    loops = unpack(row["loops"])
    item = ContourSet.read(loops)
    for tag, shift in proposals_for(item, loops, motion):
        shifts = pin(item, quantize(shift))
        reason, result = check(item, shifts, grid, steps)
        if reason is None:
            corrected, areas = result
            return corrected, dict(gid=row["gid"], method="pinned-" + tag, area=areas)
    # Tiny gaps can sit between the normal samples used by the local
    # spacing solver. Preserve relative movements around those locations.
    from motion_local import restrict
    from motion_repair import group
    from pan_contact import collision_groups

    for name in ("aligned", "close", "protected"):
        field = restrict(item, loops, motion, name=name, limit=0.50, interval=5.0)
        for tag, grouped in collision_groups(item, quantize(field), 700):
            for limit in (0.0, 5.0, 12.0):
                changes = group(item, grouped, limit, cusps=bool(limit))
                shifts = pin(item, np.rint(changes).astype(np.int64))
                reason, result = check(item, shifts, grid, steps)
                if not reason:
                    corrected, areas = result
                    return corrected, dict(gid=row["gid"], method=f"{tag}-{name}-{limit}", area=areas)
    return None, None


def save_pair(path, offsets, meta):
    values = sorted(offsets)
    tmp = path.with_suffix(".tmp")
    steps = np.vstack([offsets[i] for i in values]) if values else np.empty((0, 3, 2))
    if steps.size and np.max(abs(steps)) > 32760:
        raise ValueError("invalid movement")
    with tmp.open("wb") as f:
        np.savez(
            f,
            gids=np.array(values, np.uint32),
            lengths=[len(offsets[i]) for i in values],
            moves=steps.astype(np.int16),
        )
    tmp.replace(path)
    meta["sha"] = digest(path)
    store(path.with_suffix(".json"), meta)


def fix(directory):
    changed = Counter()
    bad = []
    for file in sorted((directory / "axis").glob("*.json")):
        selected = [r for r in read(file)["rows"] if r["method"] == "retry"]
        if not selected:
            continue
        path = file.with_suffix(".npz")
        offsets, meta = displacements(path)
        sg = directory / "regular" / (file.stem + ".json.gz")
        pred, _ = load(directory / "prediction" / path.name, sg)
        rows = {x["gid"]: x for x in chunk_read(sg)["rows"]}
        updated = False
        for r in meta["rows"]:
            if r["method"] != "retry":
                continue
            i = r["gid"]
            if i not in pred:
                bad.append(i)
                continue
            gains = meta["input"].get("gains", [1, 1, 1])
            moves, summary = adjust(rows[i], pred[i] * np.array(gains)[None, :, None])
            if moves is None:
                bad.append(i)
                continue
            offsets[i] = moves
            r["prior"] = r["method"]
            r.update(summary)
            changed[r["method"]] += 1
            updated = True
        if updated:
            save_pair(path, offsets, meta)
    print(directory.name, dict(changed), "unresolved", len(bad), bad[:24], flush=True)
    return bad


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path)
    a = p.parse_args()
    if fix(a.directory):
        raise SystemExit(1)
