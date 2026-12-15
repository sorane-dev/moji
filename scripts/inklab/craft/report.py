"""Aggregate all three drawing methods without scoring the 64 support glyphs."""

from __future__ import annotations

import json
from argparse import ArgumentParser
from pathlib import Path

import numpy as np

from sources import ROOT, hash_of
from tip_practice_eval import ROLES, resample
from tip_wide import FONTS

from .held import sets
from .windows import ARMS, KINDS


def per_character(codes, values, repetitions=2000):
    """One weight per Unicode character, shared across styles and repeats."""
    unique, j = np.unique(codes.astype(int), return_inverse=True)
    n = len(unique)
    count = np.bincount(j)
    total = np.bincount(j, weights=values)
    rng = np.random.default_rng(586732)
    result = []
    for i in range(0, repetitions, 64):
        sample = rng.integers(0, n, size=(min(repetitions - i, 64), n))
        result.append(total[sample].sum(1) / count[sample].sum(1))
    return np.quantile(np.concatenate(result), [0.025, 0.975]).round(7).tolist()


def measure(codes, values, increase=False, interval=False):
    if not len(codes):
        return {"n": 0, "characters": 0, "values": None, "gain": None}
    diff = (values[:, 2] - values[:, 1]) * (1 if increase else -1)
    result = {
        "n": len(diff),
        "characters": len(np.unique(codes)),
        "values": values.mean(0).round(7).tolist(),
        "gain": round(float(diff.mean()), 7),
        "better": int((diff > 1.0e-6).sum()),
        "worse": int((diff < -1.0e-6).sum()),
    }
    if interval:
        result["gain95"] = per_character(codes, diff)
    return result


def quality(whole, partial, shape, interval):
    raw = shape[shape[:, 3] > 0]
    return {
        "mae128": measure(whole[:, 0], whole[:, 2:5], False, interval),
        "iou128": measure(whole[:, 0], whole[:, 5:8], True, interval),
        "mae24": measure(whole[:, 0], whole[:, 8:11], False, interval),
        "windows": {
            role: measure(t[:, 0], t[:, 3:6], False, interval)
            for k, role in enumerate(KINDS)
            if len(t := partial[partial[:, 2] == k])
        },
        "up": {
            "all": measure(shape[:, 0], shape[:, 5:8], True, interval),
            "placed": measure(shape[:, 0], shape[:, 8:11], True, interval),
            "sameStyle": measure(raw[:, 0], raw[:, 5:8], True, interval),
            "drawnMatched": int(shape[:, 4].sum()),
        },
    }


def tips(tags, values, interval):
    out = {}
    equal = []
    for k, role in enumerate(ROLES):
        selected = tags[:, 2] == k
        u = tags[selected, 0]
        v = values[selected]
        out[role] = {
            "arc": measure(u, v[:, :, 0], False, interval),
            "width": measure(u, v[:, :, 8]),
            "anchor": measure(u, v[:, :, 9]),
        }
        if k in [0, 3]:
            out[role]["feature"] = measure(u, v[:, :, 1], False, interval)
        equal.append(v.mean(0))
    out["balanced"] = np.mean(equal, 0)[:, 0].round(6).tolist()
    if interval:
        out["arcGain95"] = resample(tags, values[:, 1], values[:, 2])
    return out


def run(root=ROOT):
    folder = root / "nibs/craft"
    db = root / "nibs/press"
    pen = json.loads((folder / "pen.json").read_text())
    report = json.loads((db / "craft/report.json").read_text())
    old = np.load(db / "turn/metrics.npz")
    new = np.load(db / "craft/metrics.npz")
    assert np.array_equal(old["tags"], new["tags"])
    assert np.array_equal(old["original"], new["original"])
    tags = old["tags"]
    values = np.stack([old["original"], old["combined"], new["combined"]], axis=1)
    data = []
    scans = {}
    checks = {}
    for i, (name, _) in enumerate(FONTS[:4]):
        inspect = report["faces"][name]
        draft = inspect["traces"]["draft"]
        assert (
            draft["craft"] == hash_of(folder / "pen.json")
            and draft["script"] == pen["parser"]
        )
        assert inspect["traces"]["brush"]["edge"] == pen["edge"]
        audit = inspect["audit"]
        assert audit["count"] == 10049 and not draft["failures"]
        checks[name] = {
            k: audit[k]
            for k in (
                "count",
                "strokes",
                "attempts",
                "screen",
                "integer",
                "marginOTF",
                "manual",
            )
        }
        saved = json.loads((folder / (name + "-windows.json")).read_text())
        for stage, digest in saved["stages"].items():
            assert digest == hash_of(db / stage / (name + ".frame.json"))
        path = folder / (name + "-windows.npz")
        assert hash_of(path) == saved["sha"]
        with np.load(path) as a:
            data.append([a[k] for k in ("whole", "windows", "up")])
        scans[name] = saved
    whole, windows, shape = (np.concatenate(m) for m in zip(*data, strict=True))
    sections = {}
    for label, chars in sets(root).items():
        code = [ord(c) for c in chars]

        def take(table, codes=code):
            return table[np.isin(table[:, 0], codes)]

        w, t, z = map(take, [whole, windows, shape])
        assert len(w) == 4 * len(chars)
        index = np.isin(tags[:, 0], code)
        interval = label == "reserved"
        summary = quality(w, t, z, interval)
        if index.any():
            summary["tips"] = tips(tags[index], values[index], interval)
        summary["roles"] = dict(
            zip(KINDS, [int((t[:, 2] == k).sum()) for k in range(5)], strict=True)
        )
        summary["faces"] = {}
        for j, (name, _) in enumerate(FONTS[:4]):
            view = [a[a[:, 1] == j] for a in [w, t, z]]
            doc = quality(*view, False)
            mask = index & (tags[:, 1] == j)
            if mask.any():
                doc["tips"] = tips(tags[mask], values[mask], False)
            info = scans[name][label]
            doc["up"].update(info)
            doc["up"]["missed"] = info["candidates"] - doc["up"]["all"]["n"]
            summary["faces"][name] = doc
        summary["up"].update(
            {
                k: sum(a["up"][k] for a in summary["faces"].values())
                for k in ["candidates", "drawn", "missed"]
            }
        )
        sections[label] = summary
        print(
            label,
            summary.get("tips", {}).get("balanced"),
            summary["up"]["all"],
            summary["mae128"],
            flush=True,
        )
    return {
        "schema": 1,
        "arms": ARMS,
        "models": pen["runs"],
        "pen": hash_of(folder / "pen.json"),
        "splits": sets(root),
        "report": hash_of(db / "craft/report.json"),
        "checks": checks,
        "scans": scans,
        "results": sections,
    }


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--out", type=Path, default=ROOT / "nibs/craft/results.json")
    o = p.parse_args()
    o.out.write_text(
        json.dumps(run(), indent=1, ensure_ascii=False, allow_nan=False) + "\n"
    )
