"""Compare unmodified, uniform and local optical correction on real proof fonts.

At 96 dpi the 12, 18 and 48 pt instances are 16, 24 and 64 pixels per em.
Only test the retention of a feature of the large proof, not authenticity.
"""

import argparse
from pathlib import Path
from hashlib import sha256
import json
import time

import cv2
import numpy as np

from archive import ROOT
from metrics import topology
from optical import LIMIT
from recognize import make_reader
from sorts import Fount
from sorts_font import shape, font, verify, proof
from sorts_proof import groups
from sorts_score import per_type, boundaries, classify


def render(rows, n):
    dummy = np.zeros((64, 64), "uint8")
    dummy[8:56, 27:37] = 179
    extras = [
        dict(text=c, ink=dummy, body=1) for c in sorted(set("".join(v["text"] for v in rows)))
    ]
    items = rows + extras
    for r in items:
        r["_master"] = shape(r["ink"], r["body"])
    out = {}
    for mode in ("fine", "uniform", "balanced"):
        blob, _ = font(items, opsize=mode)
        verify(blob, items)

        def stamps(size, axis, phase=(0.0, 0.0)):
            values = []
            for r in rows:
                z = proof(blob, r["text"], size, True, r["set"], axis, phase=phase)
                assert z.shape == (r["body"] * size, size)
                values.append(cv2.resize(z, (64, 64 * n), interpolation=cv2.INTER_LINEAR))
            return np.stack(values)

        if mode == "fine":
            out["large"] = stamps(64, 48)
        else:
            assert np.array_equal(out["large"], stamps(64, 48))
        for size in (24, 16):
            for j, phase in enumerate([(0.0, 0.0), (0.5, 0.5)]):
                prefix = f"{size}_{j}_"
                if mode == "fine":
                    out[prefix + "base"] = stamps(size, 48, phase)
                out[prefix + mode] = stamps(size, 0.75 * size, phase)
    return out


def prepare(src, dest, n):
    with np.load(src / f"{n}-audit.npz") as z:
        words, y, b = z["text"], z["y"], z["b"]
    with np.load(src / f"{n}-joint.npz") as z:
        ink = z["ink"]
        assert np.array_equal(y, z["y"])
    items = [
        dict(ink=x, text=str(w), body=int(t + n - 2)) for w, t, x in zip(words, b, ink, strict=True)
    ]
    key = sha256(ink.tobytes() + b.tobytes() + words.tobytes())
    for name in ["optical.py", "sorts_font.py", "curves.py", "score_optical.py"]:
        key.update(Path(__file__).with_name(name).read_bytes())
    cache = dest / key.hexdigest()
    cache.mkdir(parents=True, exist_ok=True)
    parts = {}
    for j, group in enumerate(groups(items)):
        path = cache / f"{j}.npz"
        if not path.exists():
            images = render(group, n)
            tmp = path.with_suffix(".part.npz")
            np.savez(tmp, **images)
            tmp.replace(path)
        with np.load(path) as z:
            for k in z.files:
                parts.setdefault(k, []).append(z[k])
        if j % 4 == 0:
            print("cached", n, j, flush=True)
    return words, y, {k: np.concatenate(t) for k, t in parts.items()}


def grade(field, reference, n):
    a = field >= 128
    b = reference >= 128
    m = np.asarray([topology(x) for x in a])
    g = np.asarray([topology(x) for x in b])
    hit = boundaries(field, n)[:, :, :3].astype(bool)
    goal = boundaries(reference, n)[:, :, :3].astype(bool)
    values = dict(
        cross=hit[:, :, 0].mean(1),
        lost=(~hit & goal)[:, :, 0].mean(1),
        added=(hit & ~goal)[:, :, 0].mean(1),
        error=(hit != goal)[:, :, 0].mean(1),
        easy=(hit != goal)[:, :, 1].mean(1),
        strict=(hit != goal)[:, :, 2].mean(1),
        iou=(a & b).sum((1, 2)) / np.maximum(1, (a | b).sum((1, 2))),
        black=field.mean((1, 2)) / 255,
        missing=np.maximum(0, g[:, 1] - m[:, 1]),
        parts=m[:, 0],
        holes=m[:, 1],
        breaks=np.maximum(m[:, 0] - g[:, 0], 0),
    )
    values.update(
        {
            k + "_count": v
            for k, v in [
                ("truth", goal[:, :, 0].sum(1)),
                ("hit", hit[:, :, 0].sum(1)),
                ("tp", (hit & goal)[:, :, 0].sum(1)),
            ]
        }
    )
    return values


def run(root, split):
    src = root / ("sorts-" + split)
    dest = root / ("optical-" + split)
    dest.mkdir(exist_ok=True, parents=True)
    book = Fount(root / "sorts")
    reader, _ = make_reader(root / "flex-reader", "cpu")
    terms = {}
    keys = []
    start = time.monotonic()
    for n in (2, 3):
        words, y, renders = prepare(src, dest, n)
        ref = renders["large"]
        if split == "test":
            with np.load(root / f"sorts-proof-test/{n}-audit.npz") as z:
                for k, source_key in [("large", "input64_ink"), ("24_0_base", "input24_ink")]:
                    delta = np.abs(renders[k].astype("float32") - z[source_key])
                    print(k, "vs static prior", delta.max(), delta.mean(), flush=True)
                    if delta.mean() > 0.03:
                        raise ValueError("display masters changed")
        keys.extend(words)
        audit = dict(y=y, text=words, large=ref)
        for name, x in renders.items():
            print(n, name, round(time.monotonic() - start, 1), flush=True)
            if name != "large" and "_0_" in name:
                audit[name] = x
            token, phase, kind = name.split("_") if name != "large" else ("64", "0", "large")
            s = grade(x, ref, n)
            if phase == "0":
                pred, _ = classify(reader, book, x)
                s["full"] = (pred == y).all(1)
                audit[name + "_top"] = pred
            s["agrees"] = s["error"] == 0
            for k, v in s.items():
                terms.setdefault(name, {}).setdefault(k, []).extend(v)
                audit[name + "_" + k] = v
        np.savez_compressed(dest / f"{n}-audit.npz", **audit)
    report = dict(split=split, gain=LIMIT, all={}, vs={})
    for name, results in terms.items():
        row = {k: per_type(keys, v) for k, v in results.items()}
        tp, hit, truth = [sum(results[k + "_count"]) for k in ["tp", "hit", "truth"]]
        row["recall"] = float(tp / max(1, truth))
        row["precision"] = float(tp / max(1, hit))
        report["all"][name] = row
        print(
            name,
            " ".join(
                f"{k}={r['mean']:.4f}"
                for k, r in row.items()
                if k
                in ["full", "error", "lost", "added", "cross", "black", "iou", "breaks", "missing"]
            ),
            "recall",
            round(row["recall"], 4),
            "precision",
            round(row["precision"], 4),
            flush=True,
        )
        if name not in ("large",) and not name.endswith("_fine"):
            fine = terms[name.rsplit("_", 1)[0] + "_fine"]
            report["vs"][name] = {
                k: per_type(keys, np.asarray(fine[k], float) - np.asarray(v, float))
                for k, v in results.items()
            }
        if name.endswith("_balanced"):
            for other in ("base", "uniform", "fine"):
                ref = terms[name.rsplit("_", 1)[0] + "_" + other]
                report["vs"][name + "_" + other] = {
                    k: per_type(keys, np.asarray(results[k], float) - np.asarray(v, float))
                    for k, v in ref.items()
                }
    (dest / "summary.json").write_text(json.dumps(report, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test"], default="val")
    run(**vars(p.parse_args()))
