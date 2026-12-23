"""Measure source fidelity, metrics and visibly identical Unicode variants.

Use the actual compiled font and the release/Noto sources. All ink is
included, even outside the em. A high reproduction score says nothing about
whether the chosen glyph was an accurate interpretation of an MJ identifier.
"""

import argparse
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from time import monotonic

import freetype as ft
import numpy as np
from pan_font import prefix
from pan_open import CANDIDATE, KAGE, verified
from pan_open_extra import effective
from pan_plan import digest, read, store
from pan_teacher import faces
from pan_trace import mask


def aligned(a, b):
    x = min(a[1], b[1])
    y = min(a[2], b[2])
    width = max(u + m.shape[1] for m, u, v in (a, b)) - x
    height = max(v + m.shape[0] for m, u, v in (a, b)) - y
    tiles = np.zeros((2, height, width), dtype=np.uint8)
    for i, (m, u, v) in enumerate((a, b)):
        tiles[i, v - y : v - y + m.shape[0], u - x : u - x + m.shape[1]] = m
    return tiles


def signature(sample):
    m, u, v = sample
    return (u, v, m.shape, sha256(m).digest())


def soft(a, b):
    left, right = aligned(a, b)
    common = int(np.minimum(left, right).sum())
    total = int(np.maximum(left, right).sum())
    if not total:
        raise ValueError("empty pair")
    return common / total


def counts(pairs, signatures):
    same = []
    for a, b in pairs:
        if signatures[a] == signatures[b]:
            same.append((a, b))
    return set(same)


def equivalent(groups, data):
    out = set()
    for ids in groups.values():
        sub = sorted(ids)
        if len(sub) > 1:
            out.update(counts(((a, b) for i, a in enumerate(sub) for b in sub[i + 1 :]), data))
    return out


def inspect(root, sample, variable):
    plan = root / "pan/plan-MJ.json"
    config = read(plan)
    paths = verified(root, config["edition"])
    name = prefix("Mincho", "MJ") + ("-VF" if variable else "")
    proof = root / "pan/Mincho" / ("smoke" if sample else "fonts") / (name + ".otf")
    info = read(proof.with_suffix(".json"))
    if (
        info["plan"] != digest(plan)
        or info["edition"] != config["edition"]
        or info["sha"] != digest(proof)
        or info["sample"] != sample
    ):
        raise ValueError("invalid proof")
    rows = effective(root, config, info["edits"])[: info["count"]]
    from pan_direct import sample as direct_sample
    from pan_direct import witness

    direct = witness(root, info["edits"])
    f = ft.Face(str(proof))
    if variable:
        f.set_var_design_coords([400])
    old = ft.Face(str(paths["release"]), index=0)
    cameras = {"release": old}
    if config["edition"] == CANDIDATE:
        cameras["serif"] = faces(paths["serif"], "Mincho")[400]
    if f.num_glyphs != len(rows):
        raise ValueError("glyph count")
    groups = defaultdict(set)
    signatures = defaultdict(dict)
    scores = {}
    changed = []
    stats = {}
    start = monotonic()
    for row in rows:
        gid = row["gid"]
        if not gid or row["source"] == "space":
            continue
        source = row["source"]
        camera = cameras[source]
        ref = row["ref"]
        if source == "release" and ref != gid:
            raise ValueError("KAGE GID changed")
        if config["edition"] == KAGE and source != "release":
            raise ValueError("non-KAGE source")
        f.load_glyph(gid, ft.FT_LOAD_NO_SCALE)
        camera.load_glyph(ref, ft.FT_LOAD_NO_SCALE)
        if f.glyph.advance.x != round(camera.glyph.advance.x * f.units_per_EM / camera.units_per_EM):
            changed.append(gid)
        for seq in row["codes"]:
            groups[seq[0]].add(gid)
        values = []
        for s in (24, 128):
            a = direct_sample(direct[gid], s) if gid in direct else mask(camera, ref, s)
            b = mask(f, gid, s)
            values.append(round(soft(a, b), 8))
            if s == 128:
                signatures["old"][gid] = signature(
                    a if source == "release" and gid not in direct else mask(old, gid, s)
                )
                signatures["source"][gid] = signature(a)
                signatures["proof"][gid] = signature(b)
        scores[gid] = values
        if gid % 8192 == 0:
            print(name, gid, round(monotonic() - start, 2), flush=True)
    for key in ("all", *cameras, "direct"):
        chosen = [
            i for i in scores if key == "all" or ("direct" if i in direct else rows[i]["source"]) == key
        ]
        if not chosen:
            continue
        v = np.array([scores[i] for i in chosen])
        stats[key] = dict(
            count=len(chosen),
            mean=v.mean(0).tolist(),
            p01=np.quantile(v, 0.01, axis=0).tolist(),
            worst=v.min(0).tolist(),
            below95=(v < 0.95).sum(0).tolist(),
            lowest=[chosen[j] for j in np.argsort(v[:, 1])[:25]],
        )
    same = {k: equivalent(groups, value) for k, value in signatures.items()}
    new = sorted(same["proof"] - same["old"])
    created = sorted(same["proof"] - same["source"])
    detail = dict(
        equal_pairs={k: len(v) for k, v in same.items()},
        new=new,
        introduced_by_trace=created,
        distinct_again=sorted(same["old"] - same["proof"]),
        groups=sum(len(v) > 1 for v in groups.values()),
    )
    store(
        proof.with_suffix(".fidelity.json"),
        dict(
            font=info["sha"],
            edition=info["edition"],
            plan=info["plan"],
            sizes=[24, 128],
            stats=stats,
            variants=detail,
            changed_advances=changed,
            scores=scores,
        ),
    )
    print(
        "source",
        name,
        stats["all"],
        "advances",
        len(changed),
        detail["equal_pairs"],
        "new identical pairs",
        len(new),
        flush=True,
    )
    if changed or len(scores) != info["count"] - 1 - sum(r["source"] == "space" for r in rows):
        raise ValueError("source metrics did not survive")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--sample", action="store_true")
    p.add_argument("--variable", action="store_true")
    inspect(**vars(p.parse_args()))
