"""Compare blind and guided detectors, and report GJ rankings without truth labels.

The real GJ catalogue is not a negative control. Its synthetic omission
test only asks if removing a known stroke increases the anomaly score,
and whether the highest scoring tile contains evidence of that change.
"""

import argparse
import csv
from pathlib import Path

import numpy as np
from comparison import read
from damage_data import dataset, length, register, storage
from fault_net import (
    AREA,
    CELL,
    MODELS,
    SIDE,
    labels,
    load,
    pairs,
    path_for,
    peak,
    predict,
    rates,
)
from metrics import save_json
from outline import compile_otf
from prepare import CATALOG, digest

ALL = ("residual", *MODELS)


def residual(inputs):
    candidate, _, warped = inputs
    diff = warped.astype(np.float32) - candidate
    energy = diff.reshape(len(diff), SIDE, CELL, SIDE, CELL)
    return np.stack(
        [np.maximum(0.0, sign * energy).sum(axis=(2, 4)) for sign in (1, -1)], axis=1
    )


def signals(root, key, batch):
    if key == "residual":
        return residual(batch)
    return predict(load(root, key), batch)


def coordinates(scores):
    i = np.argmax(scores.reshape(len(scores), -1), axis=1)
    return np.unravel_index(i, scores.shape[1:])


def reference(root):
    src = root / "gj/manifest.json"
    if digest(CATALOG) != read(src)["sources"][str(CATALOG)]:
        raise ValueError("changed catalogue")
    cat = read(CATALOG)
    return {item["figure_name"].lower(): item for item in cat["items"]}, cat[
        "dependencies"
    ]


def omit(kage, rng):
    strokes = kage.split("$")
    ids = [i for i, s in enumerate(strokes) if s.split(":")[0] not in ("0", "99")]
    if not ids or len(strokes) == 1:
        return kage, None
    by_size = sorted(ids, key=lambda i: length(strokes[i]))
    index = by_size[int(rng.random() ** 2.5 * len(ids))]
    return "$".join(strokes[:index] + strokes[index + 1 :]), index


def deletion_set(root):
    import cv2 as cv

    cv.setNumThreads(1)
    rows, existing, meta = dataset(root, "gj")
    if meta["cv"] != cv.__version__:
        raise ValueError("changed guide registration")
    catalog, deps = reference(root)
    folder = root / "fault/omissions"
    folder.mkdir(parents=True, exist_ok=False)
    rng = np.random.default_rng(554272)
    pairs = [omit(catalog[r["id"]]["kage"], rng) for r in rows]
    altered = np.empty_like(existing["edited"])
    clipped = []
    for i in range(0, len(rows), 128):
        batch = {
            "glyphs": [item[0] for item in pairs[i : i + 128]],
            "dependencies": deps,
            "weight": 400,
        }
        data, _, over = compile_otf(batch, (128,))
        altered[i : i + len(batch["glyphs"])] = data[128]
        clipped.extend(i + g - 1 for g in over[128])
    warped = register(altered, existing["ref"])
    changed = labels(existing["edited"], altered)
    stats = {}
    for key, value in (("edited", altered), ("warped", warped)):
        p = folder / f"{key}.raw"
        value.tofile(p)
        stats[key] = digest(p)
    count = changed.sum(axis=(1, 2, 3))
    save_json(
        folder / "dataset.json",
        {
            "source": digest(storage(root, "gj") / "dataset.json"),
            "catalogue": digest(CATALOG),
            "stroke": [item[1] for item in pairs],
            "files": stats,
            "clipped": clipped,
            "n": len(rows),
            "visible": int((count >= AREA).sum()),
            "raw_changed": int((count > 0).sum()),
        },
    )
    print(
        "omitted",
        sum(item[1] is not None for item in pairs),
        "visible",
        int((count >= AREA).sum()),
        "clipped",
        len(clipped),
        flush=True,
    )


def read_omissions(root, data):
    folder = root / "fault/omissions"
    d = read(folder / "dataset.json")
    if d["source"] != digest(storage(root, "gj") / "dataset.json") or d[
        "catalogue"
    ] != digest(CATALOG):
        raise ValueError("changed omission candidates")

    def plane(key):
        p = folder / f"{key}.raw"
        if digest(p) != d["files"][key]:
            raise ValueError("changed omission masks")
        return np.memmap(p, np.uint8, "r", shape=data["edited"].shape)

    return (plane("edited"), data["ref"], plane("warped")), d


def fingerprint(root):
    return {
        str(p.relative_to(root)): digest(p)
        for p in (
            storage(root, "validation") / "dataset.json",
            storage(root, "train") / "dataset.json",
            *[path_for(root, m) for m in MODELS],
        )
    }


def choose(root):
    _, clean, altered, target, names = pairs(root, "validation")
    results = {}
    for kind in ALL:
        a, b = [signals(root, kind, x) for x in (clean, altered)]
        result = rates(a, b, target, names)
        if kind in MODELS:
            model = read(path_for(root, kind).with_suffix(".json"))
            if model["cut"] != result["threshold"] or any(
                digest(storage(root, key) / "dataset.json") != expected
                for key, expected in model["sources"].items()
            ):
                raise ValueError("validation not reproducible")
        results[kind] = result
        print(
            "validation",
            kind,
            result["partial_auc"],
            result["cases"]["all"],
            flush=True,
        )
    choice = max(results, key=lambda k: results[k]["partial_auc"])
    d = {
        "validation": results,
        "winner": choice,
        "sources": fingerprint(root),
        "area": AREA,
    }
    path = root / "fault/selection.json"
    if path.exists() and read(path) != d:
        raise ValueError("changed classification plan")
    save_json(path, d)
    print("selected", choice, flush=True)


def frozen(root):
    plan = read(root / "fault/selection.json")
    if plan["sources"] != fingerprint(root) or plan["area"] != AREA:
        raise ValueError("changed damage protocol")
    return plan


def audit(root):
    plan = frozen(root)
    rows, clean, altered, target, names = pairs(root, "test")
    results = {}
    for kind in ALL:
        a, b = [signals(root, kind, x) for x in (clean, altered)]
        cut = plan["validation"][kind]["threshold"]
        result = rates(a, b, target, names, cut)
        result["negative_flags"] = [
            rows[i]["id"] for i in np.flatnonzero(peak(a) > cut)
        ]
        np.savez_compressed(root / f"fault/{kind}-test.npz", negative=a, positive=b)
        results[kind] = result
        print(
            "test",
            kind,
            result["false_positive"],
            result["partial_auc"],
            result["cases"]["all"],
            result["cases"]["loss"],
            flush=True,
        )
    save_json(
        root / "fault/test.json",
        {
            "scores": results,
            "winner": plan["winner"],
            "source": digest(storage(root, "test") / "dataset.json"),
        },
    )


def gj(root):
    plan = frozen(root)
    rows, data, meta = dataset(root, "gj")
    current = (data["edited"], data["ref"], data["warped"])
    altered, d = read_omissions(root, data)
    target = labels(current[0], altered[0])
    visible = target.sum(axis=(1, 2, 3)) >= AREA
    valid = np.ones(len(rows), bool)
    valid[d["clipped"]] = False
    cat, _ = reference(root)
    groups = {
        "all": valid,
        "regular": np.array([not r["cursive"] for r in rows]),
        "cursive": np.array([r["cursive"] for r in rows]),
        "skeleton_trace": np.array(
            [cat[r["id"]]["strategy"] == "skeleton_trace" for r in rows]
        ),
        "needs_review": np.array(
            [cat[r["id"]]["reviewer_status"] == "needs_review" for r in rows]
        ),
    }
    stats = {}
    entries = [
        {
            "id": r["id"],
            "cursive": r["cursive"],
            "strategy": cat[r["id"]]["strategy"],
            "status": cat[r["id"]]["reviewer_status"],
            "omitted_stroke": d["stroke"][i],
            "visible": bool(visible[i]),
            "valid": bool(valid[i]),
        }
        for i, r in enumerate(rows)
    ]
    for kind in ALL:
        a, b = [signals(root, kind, x) for x in (current, altered)]
        cut = plan["validation"][kind]["threshold"]
        orig, after = peak(a), peak(b)
        matched = target[(np.arange(len(b)), *coordinates(b))] > 0
        direction, y, x = coordinates(a)
        stats[kind] = {}
        for label, mask in groups.items():
            include = mask & valid & visible
            stats[kind][label] = {
                "n": int(mask.sum()),
                "flagged_on_catalogue": int((mask & (orig > cut)).sum()),
                "eligible": int(include.sum()),
                "score_increased": int((include & (after > orig)).sum()),
                "tied": int((include & (after == orig)).sum()),
                "localized": int((include & matched).sum()),
                "new_flags": int((include & (orig <= cut) & (after > cut)).sum()),
                "raised_and_localized": int((include & (after > orig) & matched).sum()),
            }
        for i, row in enumerate(entries):
            row[kind] = {
                "risk": float(orig[i]),
                "flagged": bool(orig[i] > cut),
                "x": int(CELL * x[i]),
                "y": int(CELL * y[i]),
                "polarity": "add" if not direction[i] else "remove",
                "omitted_score": float(after[i]),
                "omission_localized": bool(matched[i]),
            }
        np.savez_compressed(root / f"fault/{kind}-gj.npz", current=a, omitted=b)
        print("gj", kind, stats[kind]["all"], flush=True)
    key = plan["winner"]
    order = sorted(entries, key=lambda r: -r[key]["risk"])
    with (root / "fault/gj-order.csv").open(
        "w", encoding="utf-8", newline=""
    ) as output:
        writer = csv.writer(output)
        writer.writerow(
            [
                "rank",
                "id",
                "cursive",
                "strategy",
                "status",
                "model",
                "score",
                "alert",
                "x128",
                "y128",
                "proposal",
            ]
        )
        for i, row in enumerate(order):
            obs = row[key]
            writer.writerow(
                [
                    i + 1,
                    row["id"].upper(),
                    row["cursive"],
                    row["strategy"],
                    row["status"],
                    key,
                    obs["risk"],
                    obs["flagged"],
                    obs["x"],
                    obs["y"],
                    obs["polarity"],
                ]
            )
    save_json(
        root / "fault/gj.json",
        {"scores": stats, "source": meta["signature"], "winner": key, "rows": entries},
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    tasks = {"omit": deletion_set, "select": choose, "test": audit, "gj": gj}
    p.add_argument("stage", choices=tasks)
    a = p.parse_args()
    tasks[a.stage](a.root)
