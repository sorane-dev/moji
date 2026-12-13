"""Select per glyph on its primary reference, then evaluate independent masks."""

import csv
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from align import normalize
from mincho import choose
from score import iou, topology

CHOICES = ("control", "guided", "g75", "g50", "g25")
MODES = ("original", "legacy", "standard", "brush", "selected")
CURSIVE = ("recorded", "visual", "kana")


def read(root, n):
    stem = f"{n:03}"
    folder = root / "renders"
    meta = json.loads((folder / (stem + ".json")).read_bytes())

    def masks(path, variants=1):
        return np.fromfile(path, dtype=np.uint8).reshape(len(meta), variants, 256, 256)

    data = {
        k: masks(folder / f"{stem}-{src}.bin")[:, 0]
        for k, src in (
            ("ipa", "primary"),
            ("noto", "noto"),
            ("standard", "standard"),
            ("brush", "fitted"),
        )
    }
    data.update(
        {k: masks(root / k / (stem + ".bin"))[:, 0] for k in ("original", "legacy")}
    )
    data.update(zip(CHOICES, masks(folder / f"{stem}-choices.bin", 5).swapaxes(0, 1)))
    return data, meta


def candidates(d, meta):
    ref = d["ipa"]
    stats = {}
    structure = np.array([topology(m) for m in ref])
    for k in ("standard", *CHOICES):
        err = np.abs(np.array([topology(m) for m in d[k]]) - structure)
        stats[k + "_holes"] = err[:, 1]
        stats[k + "_islands"] = err[:, 0]
        stats[k + "_ipa"] = iou(d[k] >= 128, ref >= 128)
    result = []
    for j, m in enumerate(meta):
        info = {k: v[j].item() for k, v in stats.items()}
        route = m["route"]
        if route == "blank":
            pick = "standard"
        elif m["approved"]:
            assert route in CURSIVE
            pick = "control"
        else:
            pick = choose(info)
        method = pick
        if m["approved"]:
            method = "approved"
        elif pick != "standard" and route in CURSIVE:
            method = "brush"
        elif pick != "standard" and route == "layout":
            method = "layout_" + pick
        result.append(
            {
                "slot": pick,
                "method": method,
                "route": route,
                "selected_islands": info[pick + "_islands"],
                "selected_holes": info[pick + "_holes"],
            }
        )
    d["selected"] = np.stack([d[r["slot"]][i] for i, r in enumerate(result)])
    return result


def reduced(masks, size):
    return np.stack(
        [cv2.resize(m, (size, size), interpolation=cv2.INTER_AREA) for m in masks]
    )


def soft(a, b):
    lo = np.minimum(a, b).sum((1, 2))
    hi = np.maximum(a, b).sum((1, 2))
    return lo / np.maximum(hi, 1)


def measure(root, old, n):
    d, meta = read(root, n)
    aux = candidates(d, meta)
    stem = f"{n:03}"
    d["selected"].tofile(root / "scores" / f"{stem}.bin")
    valid = [i for i, m in enumerate(meta) if "noto_gid" in m]
    metrics = {}
    for k in MODES:
        metrics[k + "_ipa"] = iou(d[k] >= 128, d["ipa"] >= 128)
        metrics[k + "_noto"] = iou(d[k] >= 128, d["noto"] >= 128)
    for size in (16, 24, 48):
        ref = reduced(d["ipa"], size)
        for k in MODES:
            metrics[f"{k}_s{size}"] = soft(reduced(d[k], size), ref)
    aa = np.zeros(len(meta))
    if valid:
        aa[valid] = iou(
            *[
                np.stack([normalize(d[k][i]) for i in valid])
                for k in ("selected", "noto")
            ]
        )
    metrics["selected_normalized"] = aa
    exceptions = json.loads((root / "original" / f"{stem}.json").read_bytes())
    rows = []
    assert len(old) == len(meta)
    for j, (m, r) in enumerate(zip(meta, old)):
        assert r["kage"] == m["id"] and int(r["index"]) == 256 * n + j
        rec = {
            k: r[k]
            for k in (
                "index",
                "source",
                "gid",
                "ref",
                "kage",
                "cp",
                "jis",
                "level",
                "kind",
                "strokes",
                "noto_gid",
                "active",
                "original_error",
            )
        }
        rec.update(aux[j])
        active = rec["active"] == "True"
        failed = m["id"] in exceptions
        assert failed == bool(rec["original_error"])
        assert (j in valid) == bool(r["noto_gid"])
        assert active == bool(d["ipa"][j].max() >= 128)
        assert all(
            (d[k][j].max() >= 128) == (active and not (k == "original" and failed))
            for k in MODES
        )
        for k, v in metrics.items():
            rec[k] = (
                None
                if (
                    not active
                    or (k.startswith("original_") and failed)
                    or (k.endswith(("_noto", "_normalized")) and j not in valid)
                )
                else float(v[j])
            )
        for key, oldkey in zip(MODES[:4], ("original", "legacy", "standard", "fitted")):
            for new, prior in (("ipa", "primary"), ("noto", "noto")):
                prev = r[oldkey + "_" + prior]
                assert rec[key + "_" + new] == (float(prev) if prev else None), (
                    m["id"],
                    key,
                    new,
                )
            rec[key + "_gap"] = (
                sum(
                    abs(int(r[oldkey + "_" + p]) - int(r["primary_" + p]))
                    for p in ("cc", "holes")
                )
                if rec[key + "_ipa"] is not None
                else None
            )
        rec["selected_gap"] = (
            rec["selected_islands"] + rec["selected_holes"] if active else None
        )
        if active and rec["method"] != "approved":
            assert (
                rec["selected_ipa"] >= rec["standard_ipa"]
                and rec["selected_gap"] <= rec["standard_gap"]
            )
        rows.append(rec)
    tmp = root / "scores" / f"{stem}.tmp"
    with tmp.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    tmp.rename(tmp.with_suffix(".csv"))
    print(stem, len(rows), flush=True)


def run(root, before, start=0, end=275):
    cv2.setNumThreads(1)
    (root / "scores").mkdir(exist_ok=True)
    with (before / "site/comparison.csv").open() as f:
        rows = list(csv.DictReader(f))
    for i in range(start, end):
        measure(root, rows[i * 256 : i * 256 + 256], i)


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]), *map(int, sys.argv[3:]))
